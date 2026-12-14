/**
 * CHANNEL TAGS
 * Leaders choose where an announcement goes by putting hashtags in the
 * subject or body of their email:
 *   #Email   -> the ward email list
 *   #GroupMe -> the GroupMe group
 *   #Slack   -> Slack
 *   #Text    -> text message (#SMS also works)
 *   #EQ      -> Elders Quorum web page
 *   #RS      -> Relief Society web page
 *   #Web     -> both web pages
 *   #All     -> every channel and both web pages
 * Tags are removed before posting. An email with no tags is not posted;
 * the sender gets a reply explaining how to add them.
 * Items queued before this change (no tags) still go to every channel.
 */

var CHANNEL_TAGS_ = {
  email: 'email', 'e-mail': 'email',
  groupme: 'groupme', 'group-me': 'groupme',
  slack: 'slack',
  text: 'sms', texts: 'sms', sms: 'sms',
  eq: 'eq', rs: 'rs', web: 'web', site: 'web', website: 'web',
  all: 'all'
};
var CHANNEL_LABELS_ = { email: '#Email', groupme: '#GroupMe', slack: '#Slack', sms: '#Text', eq: '#EQ (EQ page)', rs: '#RS (RS page)' };
var CHANNEL_TAG_RE_ = /(^|[\s(\[,;])#(e-mail|email|group-me|groupme|slack|texts|text|sms|website|web|site|eq|rs|all)\b/gi;
var CHANNEL_NOTE_ = '';

function parseChannelTags_(text) {
  return parseTags_(text).channels;
}

/** Returns { channels: [email|groupme|slack|sms], pages: [eq|rs] } from the tags in text. */
function parseTags_(text) {
  var found = {};
  String(text || '').replace(CHANNEL_TAG_RE_, function (m, pre, tag) {
    found[CHANNEL_TAGS_[tag.toLowerCase()]] = true;
    return m;
  });
  var all = !!found.all;
  return {
    channels: ['email', 'groupme', 'slack', 'sms'].filter(function (c) { return all || found[c]; }),
    pages: ['eq', 'rs'].filter(function (g) { return all || found.web || found[g]; }),
  };
}

function stripChannelTags_(text) {
  return String(text || '')
    .replace(CHANNEL_TAG_RE_, '$1')
    .replace(/(^|\s)#(?=\s|$)/g, '$1')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/[ \t]+$/gm, '')
    .trim();
}

/**
 * Called from handleSubmission_ right after buildItem_. Sets item.channels.
 * Returns false (and replies to the sender) when the email has no channel tag.
 */
function applyChannelTags_(item, msg, thread) {
  CHANNEL_NOTE_ = '';
  var tags = parseTags_(msg.getSubject() + '\n' + cleanBody(msg.getPlainBody()));
  var channels = tags.channels;
  item.pages = tags.pages;
  item.subject = stripChannelTags_(item.subject) || '(no subject)';
  item.body = stripChannelTags_(item.body);
  if (item.location) item.location = stripChannelTags_(item.location);
  if (item.time) item.time = stripChannelTags_(item.time);
  if (!channels.length && !item.pages.length) {
    thread.addLabel(getOrCreateLabel_(LABELS.needsDate));
    confirm_(msg, 'Thanks! Nothing was sent yet because I couldn\'t tell where to send it.\n\n' +
      'Please send it again with one or more of these tags in the subject or body:\n' +
      '  #Email   - ward email list\n' +
      '  #GroupMe - the GroupMe group\n' +
      '  #Slack   - Slack\n' +
      '  #Text    - text message\n' +
      '  #EQ      - Elders Quorum web page\n' +
      '  #RS      - Relief Society web page\n' +
      '  #Web     - both web pages\n' +
      '  #All     - all of the above\n\n' +
      'Example subject: Trunk or Treat #Email #GroupMe #Web');
    return false;
  }
  item.channels = channels;
  item.sms = channels.indexOf('sms') !== -1; /* Sms.gs only texts items with item.sms */
  var on = channels.filter(function (c) { return CONFIG.CHANNELS[c]; });
  var off = channels.filter(function (c) { return !CONFIG.CHANNELS[c]; });
  var shown = on.concat(item.pages);
  CHANNEL_NOTE_ = '\n\nChannels: ' + (shown.length ? shown.map(function (c) { return CHANNEL_LABELS_[c]; }).join(', ') : 'none that are set up') +
    (off.length ? '\nNot set up yet, so skipped: ' + off.map(function (c) { return CHANNEL_LABELS_[c]; }).join(', ') : '');
  return true;
}

/** True if payload p should go to channel name. Payloads without channels go everywhere. */
function channelWanted_(p, name) {
  return !p || !p.channels || p.channels.indexOf(name) !== -1;
}

/** In test mode, mark the channels that would be skipped. */
function channelPreview_(p) {
  if (!p || !p.channels) return p;
  var skip = '(not sent here: no tag for this channel)';
  var q = {};
  Object.keys(p).forEach(function (k) { q[k] = p[k]; });
  if (!channelWanted_(p, 'email')) q.emailText = skip;
  if (!channelWanted_(p, 'groupme')) q.chatText = skip;
  if (!channelWanted_(p, 'slack')) q.slackText = skip;
  if (!channelWanted_(p, 'sms')) q.smsText = skip;
  q.emailSubject = p.emailSubject + '  [tags: ' + p.channels.map(function (c) { return CHANNEL_LABELS_[c]; }).join(' ') + ']';
  return q;
}

/**
 * Sunday roundup, split by channel: each channel gets only the items tagged
 * for it. Channels that would get the same list share one send.
 */
function deliverDigestByChannel_(items, attachments) {
  var groups = {};
  ['email', 'groupme', 'slack', 'sms'].forEach(function (c) {
    var mine = items.filter(function (it) { return !it.channels || it.channels.indexOf(c) !== -1; });
    if (!mine.length) return;
    var key = mine.map(function (it) { return it.id; }).join(',');
    if (!groups[key]) groups[key] = { items: mine, channels: [] };
    groups[key].channels.push(c);
  });
  Object.keys(groups).forEach(function (key) {
    var g = groups[key];
    var payload = buildDigestPayload(g.items, CONFIG.WARD_NAME);
    payload.attachments = g.channels.indexOf('email') !== -1 ? attachments : [];
    payload.channels = g.channels;
    deliver_(payload);
  });
}

/** Quick check in the editor: Run -> testChannelTags, then View -> Logs. */
function testChannelTags() {
  [
    'Trunk or Treat #Email #GroupMe',
    'Service project #all',
    'Reminder #text',
    'No tags here',
    'Email me at joe@x.com about #slack',
    'Service Saturday #EQ',
    'Ward party #Web #GroupMe'
  ].forEach(function (s) {
    var t = parseTags_(s);
    Logger.log(s + '  ->  send [' + t.channels.join(', ') + '] pages [' + t.pages.join(', ') + ']  "' + stripChannelTags_(s) + '"');
  });
}
