#!/usr/bin/env python3
"""Build data/feed.json from the ward newsletters (Google Docs).

Reads each doc's plain-text export, keeps only the sections listed for that
source, turns each bullet into an event, and merges them (duplicates removed).
Standard library only, so it runs in GitHub Actions with no installs.

Usage:
  python3 scripts/sync.py                       # fetch the docs in data/sources.json
  python3 scripts/sync.py --file rs=path.txt    # use a local text file (testing)
  python3 scripts/sync.py --today 2026-12-13    # pretend today's date (testing)
"""
import argparse
import datetime as dt
import json
import pathlib
import re
import sys
import urllib.parse
import urllib.request
from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources.json"
OUT = ROOT / "data" / "feed.json"
RS_OUT = ROOT / "rs" / "newsletter.json"

MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], 1)}
for name, i in list(MONTHS.items()):
    MONTHS[name[:3]] = i
MONTHS["sept"] = 9

MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
DAYNAME = r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?"
# "Thursday Dec 17", "Feb 6-7", "December 10 - January 1", "Jan 31-"
DATE_RE = re.compile(
    rf"^{DAYNAME}(?P<m1>{MON})\s+(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?"
    rf"(?:\s*[-–]\s*(?:(?P<m2>{MON})\s+)?(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?)?"
    rf"\s*(?:[-–:;,]\s*|\s+)(?P<rest>.*)$",
    re.I,
)
BULLET_RE = re.compile(r"^\s*(?:[*●•▪◦❖➔\-]\s*)+")
# Items aimed only at sisters stay on the Relief Society page.
RS_ONLY_RE = re.compile(r"\b(RS|Relief Society|sisters?)\b", re.I)


def month_num(token):
    return MONTHS[token.lower().rstrip(".")]


def pick_year(month, day, today):
    """Newsletters omit years: choose the year that puts the date nearest today."""
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            d = dt.date(year, month, day)
        except ValueError:
            continue
        if -120 <= (d - today).days <= 245:
            return d
    return dt.date(today.year, month, day)


def clean(text):
    text = re.sub(r"\s+", " ", text).strip(" -–;,")
    return text


def split_title(rest):
    """'Ward Christmas Event @ 6 PM at Pepper Creek' -> title, details."""
    rest = clean(rest)
    parts = re.split(r"\s+[-–]\s+|\s*;\s*|[.!]\s+|\s+@\s+|\s+\(", rest, maxsplit=1)
    title = clean(parts[0].replace("(", "").replace(")", ""))
    details = clean(parts[1].replace("(", "").replace(")", "")) if len(parts) > 1 else ""
    if "@" in rest and details:
        details = "@ " + details if not details.startswith("@") else details
    return title, details


def parse(text, sections, source, today):
    wanted = [s.upper() for s in sections]
    current = None
    items = []
    for raw in text.splitlines():
        line = raw.replace("﻿", "").strip()
        if not line:
            continue
        upper = line.upper()
        # A heading is a short all-caps line, or any line matching a section name.
        is_heading = (line == upper and len(line) < 60 and re.search(r"[A-Z]", line)) \
            or upper.rstrip("!:") in wanted
        if is_heading and not BULLET_RE.match(raw):
            current = upper.rstrip("!:")
            continue
        if current not in wanted or not BULLET_RE.match(raw):
            continue
        body = clean(BULLET_RE.sub("", line))
        if not body or line.startswith("**") or not re.match(r"[A-Za-z0-9]", body):
            continue
        item = {"source": source, "section": current.title()}
        m = DATE_RE.match(body)
        if m:
            start = pick_year(month_num(m["m1"]), int(m["d1"]), today)
            item["date"] = start.isoformat()
            if m["d2"]:
                end_month = month_num(m["m2"]) if m["m2"] else start.month
                end = dt.date(start.year, end_month, int(m["d2"]))
                if end < start:
                    end = dt.date(start.year + 1, end_month, int(m["d2"]))
                item["endDate"] = end.isoformat()
            item["title"], item["details"] = split_title(m["rest"])
        else:
            # Ongoing items: "Spanish Sacrament Meeting: every Sunday ..."
            name, _, more = body.partition(":")
            if more and len(name) < 60:
                item["title"], item["details"] = clean(name), clean(more)
            else:
                item["title"], item["details"] = split_title(body)
            item["ongoing"] = True
        # Judge by the title only: "in the RS room" is not a sisters-only event.
        item["rsOnly"] = bool(RS_ONLY_RE.search(item["title"]))
        items.append(item)
    return items


def key(item):
    words = re.sub(r"[^a-z0-9 ]", "", item["title"].lower()).split()
    return (item.get("date", "ongoing"), " ".join(words[:4]))


def fetch(doc_id, fmt="txt"):
    url = f"https://docs.google.com/document/d/{doc_id}/export?format={fmt}"
    return fetch_url(url)


def fetch_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "argyle-eq-sync"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8-sig")


# ---------- Activity bot (Apps Script web app) ----------

def parse_bot(data, today):
    """The bot's doGet() returns {"items": [{id, title, date, time, location, group, details}]}."""
    items = []
    for b in data.get("items", []):
        try:
            d = dt.date.fromisoformat(b["date"])
        except (KeyError, ValueError):
            continue
        if d < today:
            continue
        group = (b.get("group") or "ward").lower()
        details = " · ".join(x for x in [b.get("time", ""), b.get("location", "")] if x)
        items.append({"source": "bot", "section": "Activity bot", "date": d.isoformat(),
                      "title": clean(b.get("title", ""))[:120], "details": details,
                      "time": b.get("time", ""), "location": b.get("location", ""),
                      "group": group, "rsOnly": group == "rs"})
    return items


# ---------- Relief Society page (rs/newsletter.json) ----------

class _Tables(HTMLParser):
    """Collects every table in a Google Docs HTML export as rows of (text, first link)."""
    def __init__(self):
        super().__init__()
        self.tables, self._row, self._cell, self._href = [], None, None, None
    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell, self._href = [], None
        elif tag == "a" and self._cell is not None and self._href is None:
            href = dict(attrs).get("href") or ""
            q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("q")
            self._href = q[0] if q and "google.com/url" in href else href
    def handle_endtag(self, tag):
        if tag == "td" and self._cell is not None:
            self._row.append((clean("".join(self._cell)), self._href or ""))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.tables[-1].append(self._row)
            self._row = None
    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def parse_lessons(html, today):
    t = _Tables()
    t.feed(html)
    sessions, links = [], []
    for table in t.tables:
        if not table:
            continue
        head = [c[0].lower() for c in table[0]]
        if "date" not in head or "title" not in head:
            continue
        col = {name: head.index(name) for name in ("date", "teacher", "title", "by") if name in head}
        for row in table[1:]:
            cell = lambda n: row[col[n]] if n in col and col[n] < len(row) else ("", "")
            m = DATE_RE.match(cell("date")[0] + " -")
            if not m:
                continue
            date = pick_year(month_num(m["m1"]), int(m["d1"]), today)
            if date < today - dt.timedelta(days=7):
                continue
            title, url = cell("title")
            sessions.append({"date": date.isoformat(), "teacher": cell("teacher")[0],
                             "title": title, "speaker": cell("by")[0]})
            if url.startswith("http"):
                links.append({"id": f"doc-lesson-{date.isoformat()}", "date": date.isoformat(),
                              "title": title, "url": url})
    return sessions, links


def parse_birthdays(text, today):
    sisters, current = [], None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith("HAPPY BIRTHDAY"):
            current = "bday"
            continue
        if current == "bday" and not BULLET_RE.match(raw):
            if line == line.upper() and re.search(r"[A-Z]", line):
                break
            continue
        if current != "bday":
            continue
        body = clean(BULLET_RE.sub("", line))
        m = re.match(rf"({MON})\s+(\d{{1,2}})\s*[-–:]\s*(.+)$", body, re.I)
        if not m:
            continue
        name = m.group(3).split()
        if len(name) < 2:
            continue
        first, last = name[0], " ".join(name[1:])
        sisters.append({"id": "doc-sister-" + re.sub(r"[^a-z]+", "-", (first + " " + last).lower()).strip("-"),
                        "first": first, "last": last,
                        "birthday": f"{month_num(m.group(1)):02d}-{int(m.group(2)):02d}"})
    return sisters


TIME_RE = re.compile(r"\b\d{1,2}(?::\d{2})?\s*(?:-\s*\d{1,2}(?::\d{2})?\s*)?(?:a\.?m\.?|p\.?m\.?)", re.I)


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def build_rs(doc_items, bot_items, sisters, sessions, links, source, today):
    def schedule(i):
        d = dt.date.fromisoformat(i["date"])
        text = d.strftime("%A, %B ") + str(d.day) + d.strftime(", %Y")
        if i.get("endDate"):
            e = dt.date.fromisoformat(i["endDate"])
            text = d.strftime("%B ") + str(d.day) + "–" + (e.strftime("%B ") if e.month != d.month else "") + str(e.day) + e.strftime(", %Y")
        return text
    acts = []
    for i in doc_items + [b for b in bot_items if b["group"] != "eq"]:
        if not i.get("date"):
            continue
        blob = i["title"] + " " + i.get("details", "")
        t = i.get("time") or (TIME_RE.search(blob).group(0) if TIME_RE.search(blob) else "See details")
        service = bool(re.search(r"\bservice\b|\bserve\b|volunteer", blob, re.I))
        a = {"id": "doc-" + _slug(i["date"] + "-" + i["title"]), "title": i["title"],
             "kind": "service" if service else "one-time", "gatheringDate": i["date"],
             "schedule": schedule(i), "time": t,
             "location": i.get("location") or "See details",
             "description": (i.get("details") or i["title"]).strip()}
        if i.get("endDate"):
            a["endDate"] = i["endDate"]
        if service:
            a["icon"] = "♡"
            a["why"] = i["title"]
            a["serviceInstructions"] = a["description"]
        acts.append(a)
    resources = [{"id": "doc-res-" + _slug(i["title"]), "title": i["title"], "description": i.get("details") or i["title"]}
                 for i in doc_items if i.get("ongoing")]
    return {"generated": today.isoformat(), "source": source, "sisters": [],  # birthdays stay off the public page
           
            "lessonSessions": sessions, "lessonLinks": links,
            "activities": acts, "communityResources": resources}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", action="append", default=[], help="name=path to a local text export")
    ap.add_argument("--html", action="append", default=[], help="name=path to a local HTML export")
    ap.add_argument("--bot-file", help="path to a saved bot feed (testing)")
    ap.add_argument("--today")
    args = ap.parse_args()
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    local = dict(f.split("=", 1) for f in args.file)
    local_html = dict(f.split("=", 1) for f in args.html)

    config = json.loads(SOURCES.read_text())
    sources = config["sources"]
    hide = [h.lower() for h in config.get("hide", [])]
    merged, seen, errors = [], set(), []
    texts, htmls = {}, {}
    for src in sources:
        name = src["name"]
        if not src.get("enabled", True) or src.get("type") == "bot":
            continue
        try:
            if name in local:
                text = pathlib.Path(local[name]).read_text()
            elif src.get("docId"):
                text = fetch(src["docId"])
            else:
                continue
        except Exception as e:  # keep the last good feed if a doc can't be read
            errors.append(f"{name}: {e}")
            continue
        texts[name] = text
        for item in parse(text, src["sections"], name, today):
            if any(item["title"].lower().startswith(h) for h in hide):
                continue
            item["group"] = "rs" if item["rsOnly"] else ("eq" if name == "eq" else "ward")
            k = key(item)
            if k in seen:
                continue
            seen.add(k)
            merged.append(item)

    bot_items = []
    bot = next((s for s in sources if s.get("type") == "bot"), None)
    bot_path = args.bot_file or (bot and bot.get("enabled") and bot.get("file"))
    if bot_path and not pathlib.Path(bot_path).exists():
        bot_path = None  # the bot hasn't saved its feed yet
    if bot_path or (bot and bot.get("enabled") and bot.get("url")):
        try:
            data = json.loads(pathlib.Path(bot_path).read_text() if bot_path else fetch_url(bot["url"]))
            for item in parse_bot(data, today):
                k = key(item)
                if k in seen:
                    continue
                seen.add(k)
                bot_items.append(item)
        except Exception as e:
            errors.append(f"bot: {e}")
    merged += bot_items

    if errors and not merged:
        print("No sources could be read; feed left unchanged:", *errors, sep="\n  ", file=sys.stderr)
        return 1
    merged.sort(key=lambda i: (i.get("ongoing", False), i.get("date", "9999")))
    feed = {"generated": today.isoformat(), "errors": errors, "items": merged}
    OUT.write_text(json.dumps(feed, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {len(merged)} items to {OUT.relative_to(ROOT)}")

    # The Relief Society page reads its whole newsletter from the RS doc, plus the bot's non-EQ events.
    rs = next((s for s in sources if s["name"] == "rs"), None)
    if rs and "rs" in texts:
        try:
            html = pathlib.Path(local_html["rs"]).read_text() if "rs" in local_html else fetch(rs["docId"], "html")
            sessions, links = parse_lessons(html, today)
        except Exception as e:
            errors.append(f"rs lessons: {e}")
            sessions, links = [], []
        rs_doc = [i for i in merged if i["source"] == "rs"]
        news = build_rs(rs_doc, bot_items, parse_birthdays(texts["rs"], today), sessions, links,
                        "https://docs.google.com/document/d/" + rs["docId"], today)
        RS_OUT.write_text(json.dumps(news, indent=2, ensure_ascii=False) + "\n")
        print(f"Wrote {RS_OUT.relative_to(ROOT)}: {len(news['activities'])} activities, "
              f"{len(news['sisters'])} birthdays, {len(sessions)} lessons")
    return 0


if __name__ == "__main__":
    sys.exit(main())
