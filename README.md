# linkedin-autopost

Research → draft → render image → approve on your phone (Telegram) → publish to LinkedIn
on a weekly schedule, running on an EC2 VM. Built from `LINKEDIN_AUTOMATION_BUILD_GUIDE.md`.

## What it posts, and when

| Track (`--track`) | Library section | Publishes (IST) | Draft arrives |
|---|---|---|---|
| `tech_news` | 1. Tech news: live and current | **Sunday 21:00** | Sun 18:00 |
| `ai_hacks` | 2. AI tech hacks and productivity tips | **Wednesday 21:00** | Wed 18:00 |
| `smb_ai_tools` | 3. Building AI tools that fill small business gaps | **Friday 21:00** | Fri 18:00 |

- **Sources:** each run reads its section of [`AI & Tech Link Library.md`](AI%20&%20Tech%20Link%20Library.md)
  at run time, opens those pages with Claude's web fetch to find their **newest** posts,
  and web-searches for newer coverage and primary sources. Update the library any time;
  no code change needed. Only URLs actually seen during the run can be cited.
- **How to write:** [`POST_INSTRUCTIONS.md`](POST_INSTRUCTIONS.md) §1–4, §9, §10 (profile,
  post types, writing rules, light-theme image design, post log, reference posts) is loaded
  into every draft; §1 and §4 into every image. `prompts/content_rules.md` only adds the
  rules an unattended API run needs (plain text, numbers ↔ fact-check, …).
- **Schedule:** tracks, days, times and lead hours live in `config.yaml` (`tracks:`).
  `python -m autopost.schedule show` prints the next slots.
- **Where files go:** `config.yaml` → `storage:`. Flag `backend: local` keeps each run's
  PNG, HTML, research.json and draft.json in `data_dir/<run_dir_pattern>` (default
  `data/runs/{date}/{track}/<slug>_linkedin.png`). `backend: s3` uploads them to
  `s3://<bucket>/<prefix><same layout>` and the database stores the `s3://` reference;
  the bot downloads the image back when it previews or publishes. Folder and file name
  patterns are configurable (`{date} {year} {month} {day} {weekday} {track}`, `{slug}`).
  The SQLite database always stays on local disk.

```
 timer (slot − 3 h) ─► python -m autopost.pipeline run --track <track>
        research.py   library section + web fetch/search → research.json (newest first)
        draft.py      POST_INSTRUCTIONS + research → post, fact-check, image brief (+1 repair)
        validate.py   length, hook, CTAs, 7-8 hashtags, no markdown, numbers ↔ fact-check
        render.py     model HTML → Playwright Chromium 1080×1350 PNG → layout + vision checks
        store.py      SQLite (data/autopost.db), planned slot = Sun/Wed/Fri 21:00
        → Telegram preview with buttons
 autopost-bot (always on)
   ✅ Approve (Connections) · 🌍 Approve (Public) · ✏️ Edit · 🔁 Redo image · ❌ Reject
   Approve before 21:00 → "⏰ Scheduled" (⚡ Post now / ❌ Cancel still possible)
   at 21:00 → Images API upload → Posts API → link sent to you
   Approve after 21:00 → publishes immediately
```

**Nothing is published without your explicit tap on Approve + Yes.** If you don't approve,
nothing goes out. Nothing is ever deleted: no delete code exists, and
`tests/test_guardrails.py` keeps it that way.

## Setup (laptop)

Prerequisites (by hand, once; see guide §1): Anthropic API key, a LinkedIn developer app
with **Share on LinkedIn** + **Sign In with LinkedIn using OpenID Connect** and redirect URL
`http://localhost:8765/callback`, a Telegram bot from @BotFather and your chat id from
@userinfobot.

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]" && playwright install chromium
cp .env.example .env                               # fill in keys, ids and tokens
python -m autopost.oauth_helper                    # LinkedIn login → token into .env
pytest -q
```

## Commands

| What | Command |
|---|---|
| Tests / lint | `pytest -q` · `ruff check . && ruff format .` |
| Show schedule | `python -m autopost.schedule show` |
| Research only | `python -m autopost.pipeline research --track ai_hacks` |
| Full dry run (no Telegram, no LinkedIn) | `python -m autopost.pipeline run --track tech_news --dry-run` |
| Full run → Telegram | `python -m autopost.pipeline run --track smb_ai_tools [--topic "..."]` |
| Approval bot | `python -m autopost.bot` |
| Re-authorise LinkedIn (~60 days) | `python -m autopost.oauth_helper [--store ssm]` |
| One manual test post | `python scripts/smoke_post.py` (`--check` = userinfo only) |

Telegram: `/draft <track> [topic]`, `/status` (drafts, scheduled posts, next slots, token
expiry), `/last`, `/help`.

## Build phases (guide §4) and how to verify each

1. **Scaffold, config, secrets**: `pytest -q`;
   `python -c "from autopost.config import load; print(load())"` (secrets print masked).
2. **OAuth and API client**: `python -m autopost.oauth_helper`, then
   `python scripts/smoke_post.py` posts once to *Connections only* after you type `YES`.
3. **Research**: `python -m autopost.pipeline research --track tech_news` writes
   `data/runs/<date>/tech_news/research.json` with real, recent URLs.
4. **Draft and validate**: a `run --dry-run` pass per track produces drafts that pass validation.
5. **Image**: the PNG appears in `data/runs/<date>/<track>/<slug>_linkedin.png`, and emoji render.
6. **Bot**: `python -m autopost.bot`, then `/draft tech_news` in Telegram. Check that Edit
   works and that Approve publishes to Connections.
7. **EC2**: see [DEPLOY.md](DEPLOY.md).

## Operations runbook

| Situation | What to do |
|---|---|
| Change the schedule or add a track | Edit `tracks:` in config.yaml (and the library if it's a new section), then on the server re-run `setup_ec2.sh` to regenerate the timers |
| Token expiring / `TokenExpired` | Laptop: `python -m autopost.oauth_helper --store ssm` → approve. The bot re-reads SSM on every publish, so tap Approve again on the failed draft |
| LinkedIn version error | Set `linkedin.version` in config.yaml to a current month (versions live ≥ 1 year), `git pull && systemctl restart autopost-bot` |
| Emoji show as boxes | `sudo apt install fonts-noto-color-emoji && fc-cache -f` |
| Chromium crash / OOM | t3.medium, or the 2 GB swap that setup_ec2.sh adds |
| Bad draft | ❌ Reject, then `/draft <track> <your topic>` |
| Changed your mind after scheduling | ❌ Cancel post (before 21:00) or ⚡ Post now |
| Pause one track | `systemctl stop autopost-draft-<track>.timer` |
| Change a published post | Edit it on LinkedIn by hand |

## Security checklist

- [x] `.env`, `data/`, `*.png` are gitignored. Secrets come from SSM or `.env` only
- [x] EC2 uses an IAM role (`deploy/iam-policy.json`), SSM SecureString for all secrets
- [x] No inbound ports needed (outbound polling); prefer Session Manager
- [x] Bot ignores every chat id except yours
- [x] Tokens masked in logs; httpx URL logging (which contains the Telegram token) is off
- [x] Only the Approve path in bot.py calls `create_post`; no delete code (test-enforced)
- [x] Images render offline (external requests blocked) with no logos and no real people
- [ ] `unattended-upgrades` on the instance (setup_ec2.sh enables it), AWS Budget alert set
