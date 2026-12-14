/**
 * Ward Activity Bot: feed for the ward web pages (go-crypto-joe/argyle-eq).
 *
 * Keeps a short list of upcoming approved announcements and saves it to the
 * private GitHub repo as data/bot.json. The repo's sync then updates the Elders
 * Quorum and Relief Society pages within a few minutes. Nothing is made public.
 *
 * Only announcements tagged for the site are saved (tags are read in Channels.gs):
 *   #EQ  -> Elders Quorum page    #RS -> Relief Society page
 *   #Web or #All -> both pages    no site tag -> not on the site
 *
 * Only title, date, time, location and group are saved. Sender addresses and
 * message bodies never leave the bot.
 *
 * Needs Script Property GITHUB_TOKEN: a fine-grained GitHub token limited to
 * go-crypto-joe/argyle-eq with Contents: Read and write. Without it the feed
 * is still kept here, just not sent.
 */

const FEED_KEY = 'FEED_ITEMS';
const FEED_MAX = 40;

/** Reads [EQ] / [RS] / [Ward] at the start of a subject. */
function feedGroup_(subject) {
  const m = String(subject || '').match(/^\s*\[\s*(EQ|RS|WARD|ELDERS QUORUM|RELIEF SOCIETY)\s*\]\s*/i);
  if (!m) return { group: 'ward', title: String(subject || '').trim() };
  const tag = m[1].toUpperCase();
  const group = tag === 'EQ' || tag === 'ELDERS QUORUM' ? 'eq' : tag === 'RS' || tag === 'RELIEF SOCIETY' ? 'rs' : 'ward';
  return { group: group, title: String(subject).slice(m[0].length).trim() };
}

function feedRead_() {
  try {
    return JSON.parse(PropertiesService.getScriptProperties().getProperty(FEED_KEY) || '[]');
  } catch (e) {
    return [];
  }
}

/** Adds an approved announcement to the feed. Never throws, so it can't break the bot. */
function logForFeed_(item) {
  try {
    if (!item || !item.date) return;
    if (!item.pages || !item.pages.length) return; // only #EQ, #RS, #Web or #All go on the site
    const g = feedGroup_(item.subject);
    g.group = item.pages.length > 1 ? 'ward' : item.pages[0];
    const entry = {
      id: String(item.id),
      title: g.title.slice(0, 120),
      date: isoKey(item.date),
      time: String(item.time || '').slice(0, 40),
      location: String(item.location || '').slice(0, 100),
      group: g.group,
    };
    const todayIso = isoKey(todayParts_());
    const list = feedRead_().filter(x => x.id !== entry.id && x.date >= todayIso);
    list.push(entry);
    list.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
    PropertiesService.getScriptProperties().setProperty(FEED_KEY, JSON.stringify(list.slice(0, FEED_MAX)));
    pushFeedToGitHub_();
  } catch (e) {
    Logger.log('Feed: could not log item: ' + e.message);
  }
}

/** Run once after setup: copies anything queued for Sunday's roundup into the feed. */
function seedFeedFromQueue() {
  const all = PropertiesService.getScriptProperties().getProperties();
  let n = 0;
  Object.keys(all).filter(k => k.indexOf('Q_') === 0).forEach(k => {
    try { logForFeed_(JSON.parse(all[k])); n++; } catch (e) {}
  });
  pushFeedToGitHub_();
  Logger.log('Feed: added ' + n + ' queued item(s). Feed now has ' + feedRead_().length + ' item(s).');
}

/** Removes one item from the feed by its title (for a canceled event). */
function removeFromFeed(title) {
  const t = String(title || '').toLowerCase().trim();
  const list = feedRead_().filter(x => x.title.toLowerCase() !== t);
  PropertiesService.getScriptProperties().setProperty(FEED_KEY, JSON.stringify(list));
  pushFeedToGitHub_();
  Logger.log('Feed now has ' + list.length + ' item(s).');
}

const FEED_REPO = 'go-crypto-joe/argyle-eq';
const FEED_PATH = 'data/bot.json';

/** Saves the upcoming feed to the private repo. Never throws. */
function pushFeedToGitHub_() {
  try {
    const token = PropertiesService.getScriptProperties().getProperty('GITHUB_TOKEN');
    if (!token) return;
    const todayIso = isoKey(todayParts_());
    const items = feedRead_().filter(x => x.date >= todayIso);
    const body = JSON.stringify({ generated: todayIso, items: items }, null, 2) + '\n';
    const url = 'https://api.github.com/repos/' + FEED_REPO + '/contents/' + FEED_PATH;
    const headers = { Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json' };
    const cur = UrlFetchApp.fetch(url, { headers: headers, muteHttpExceptions: true });
    let sha;
    if (cur.getResponseCode() === 200) {
      const j = JSON.parse(cur.getContentText());
      sha = j.sha;
      const old = Utilities.newBlob(Utilities.base64Decode(j.content.replace(/\n/g, ''))).getDataAsString();
      if (old === body) return;
    }
    const r = UrlFetchApp.fetch(url, {
      method: 'put', headers: headers, contentType: 'application/json', muteHttpExceptions: true,
      payload: JSON.stringify({
        message: 'Activity bot: update feed',
        content: Utilities.base64Encode(body, Utilities.Charset.UTF_8),
        sha: sha,
      }),
    });
    if (r.getResponseCode() >= 300) Logger.log('Feed: GitHub ' + r.getResponseCode() + ' ' + r.getContentText().slice(0, 200));
  } catch (e) {
    Logger.log('Feed: could not send to GitHub: ' + e.message);
  }
}

/** Run once after adding GITHUB_TOKEN to check it works. */
function testFeedToGitHub() {
  pushFeedToGitHub_();
  Logger.log('Done. If no error was logged above, data/bot.json is in the repo.');
}
