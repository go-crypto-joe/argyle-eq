# Argyle Ward: Elders Quorum and Relief Society

Two pages for the Argyle Ward, linked by a Relief Society / Elders Quorum switch in each header:

- `/` the Elders Quorum page
- `/rs/` the Relief Society page, originally built by kmahoney08 (github.com/kmahoney08/argyle-rs-preview) and copied here on Dec 14, 2026 so both can be maintained together. Its README is in `rs/README.md`.

## Where the content comes from

- **Ward and stake activities** come from the Relief Society newsletter (a Google Doc). Once a day a GitHub Action reads only its *Upcoming Activities*, *Further Into the Future* and *From the Alliance Stake* sections and writes `data/feed.json`. Birthdays and lessons are never read. Items aimed only at sisters (the title mentions RS, Relief Society or sisters) are left off this page.
- **Elders Quorum content** (EQ activities, lessons, links) is in `data/eq.json`. Edit it on GitHub until an EQ newsletter doc exists.

## How the pages stay current

A GitHub Action (`.github/workflows/sync.yml`) runs `scripts/sync.py` every morning. It reads:

- **The Relief Society newsletter doc**: ward and stake items for both pages; birthdays, lessons and everything else for the Relief Society page (`rs/newsletter.json`).
- **The ward activity bot** (argylewardactivities@gmail.com): approved announcements. Subjects tagged `[EQ]` show only on the Elders Quorum page, `[RS]` only on the Relief Society page, untagged on both. Bot setup is in `bot/Feed.gs`.

## Common tasks

- **Refresh now:** Actions → Sync newsletters → Run workflow.
- **Add the EQ newsletter doc:** share it as "Anyone with the link can view", copy the ID from its URL (the part after `/d/`) into the `eq` entry in `data/sources.json`, and set `"enabled": true`. Use the same section headings as the RS newsletter.
- **Hide an item from the RS newsletter:** add the start of its title to `hide` in `data/sources.json`.
- **Test the parser locally:** `python3 scripts/sync.py --file rs=tests/rs-newsletter-sample.txt --today 2026-12-13`

The newsletters don't include years, so each date is placed in the year that puts it closest to today.
