# LinkedIn Post Automation: Build Guide (Python + Claude Code + AWS EC2)

**Owner:** Suresh Kumar Sudugu
**Goal:** Research → draft → render image → approve on phone → publish to LinkedIn, automatically on a schedule, running on an EC2 VM.
**How to use this file:** Open the new repo in VS Code, start Claude Code, and work through the phases in order. Each phase has a **prompt to paste into Claude Code** and a **done-when checklist**. Don't start a phase until the previous one passes.

---

## 0. Architecture at a glance

```
            ┌──────────── EC2 (Ubuntu, t3.small+) ───────────────┐
 systemd    │                                                     │
 timer ───► │ 1. research.py   Claude API + web search / RSS     │
 (8 AM IST) │ 2. draft.py      Claude API, CLAUDE.md rules        │
            │ 3. render.py     HTML → Playwright → 1080×1350 PNG │
            │ 4. approve_bot   Telegram: ✅ Approve ✏️ Edit ❌ Reject │◄──► Suresh's phone
            │ 5. linkedin_api  Images API → Posts API            │───► LinkedIn
            │ 6. store.py      SQLite post log + topic history   │
            └─────────────────────────────────────────────────────┘
   Secrets: AWS SSM Parameter Store (via EC2 IAM role), never in git
```

**Golden rule (from the project's CLAUDE.md):** nothing is published without Suresh's explicit approval. The bot only publishes when ✅ Approve is tapped. Nothing is ever deleted automatically.

**Why the API and not browser automation:** Posting through a scripted browser from a server IP goes against LinkedIn's terms and runs into CAPTCHAs and account checks. The official Posts API is the supported route for personal profiles.

---

## 1. Prerequisites (do these by hand, once)

### 1.1 Local machine
- VS Code + Claude Code extension (signed in)
- Python 3.11+, `git`, AWS CLI v2 (`aws configure`)
- A GitHub repo: `linkedin-autopost` (private)

### 1.2 Accounts and keys
| What | Where | Notes |
|---|---|---|
| Anthropic API key | console.anthropic.com | Billing separate from your Claude subscription |
| LinkedIn developer app | linkedin.com/developers → Create app | Must be linked to a LinkedIn Company Page (theskact.com page works) |
| LinkedIn products | App → **Products** tab | Add **Share on LinkedIn** (`w_member_social`) and **Sign In with LinkedIn using OpenID Connect** (`openid profile`). Both are self-serve |
| Redirect URL | App → **Auth** tab | `http://localhost:8765/callback` (the OAuth step runs on your laptop) |
| Telegram bot | Chat with **@BotFather** → `/newbot` | Save the bot token; get your chat ID from **@userinfobot** |
| Search API (optional) | Tavily or Brave Search | Only if you don't use Claude's built-in web search tool |

### 1.3 Facts to keep in mind
- LinkedIn access tokens last **60 days**. Most self-serve apps get no refresh token, so you re-authorise every ~60 days (the bot reminds you 7 days before).
- Every `/rest/` call needs a `LinkedIn-Version: YYYYMM` header. Keep it in config and update it now and then.
- The API publishes immediately and has no scheduling parameter. Your timer and the bot decide when a post goes out.
- Check current details at learn.microsoft.com/linkedin (Posts API, Images API, Little Text Format) and docs.claude.com (models, web search tool version) before you build. **Don't let Claude Code guess API shapes from memory.**

---

## 2. Repo layout (target)

```
linkedin-autopost/
├── CLAUDE.md                    # instructions for Claude Code (section 3 below)
├── README.md
├── pyproject.toml               # or requirements.txt
├── config.yaml                  # non-secret settings
├── .env.example                 # local dev only, never commit .env
├── prompts/
│   ├── content_rules.md         # copy of the Project CLAUDE.md §1–4 (voice, structure, hashtags, design)
│   ├── research_prompt.md
│   ├── draft_prompt.md
│   └── image_prompt.md
├── templates/
│   └── light_base.html          # light-theme starter from Project CLAUDE.md §6
├── src/autopost/
│   ├── __init__.py
│   ├── config.py                # loads config.yaml + secrets (SSM or .env)
│   ├── secrets.py               # SSM Parameter Store get/put
│   ├── llm.py                   # Anthropic client wrapper (retries, model choice, web search tool)
│   ├── research.py              # gather news → structured candidates JSON
│   ├── draft.py                 # pick angle, write post + fact-check list
│   ├── validate.py              # length, hashtags, structure, banned names
│   ├── render.py                # HTML → PNG with Playwright, checks
│   ├── linkedin_api.py          # userinfo, image upload, create post
│   ├── li_text.py               # Little Text Format escaping
│   ├── oauth_helper.py          # one-time local OAuth → stores token in SSM
│   ├── store.py                 # SQLite: drafts, posts, topics
│   ├── bot.py                   # Telegram approval bot (long-running)
│   └── pipeline.py              # CLI: `python -m autopost.pipeline run`
├── tests/
│   ├── test_validate.py
│   ├── test_li_text.py
│   ├── test_linkedin_api.py     # uses `responses` / `respx` mocks, never the real API
│   └── test_render.py
├── deploy/
│   ├── setup_ec2.sh             # apt packages, fonts, venv, playwright
│   ├── autopost-draft.service
│   ├── autopost-draft.timer
│   ├── autopost-bot.service
│   └── iam-policy.json          # SSM read/write for /autopost/*
└── data/                        # sqlite db + outputs (gitignored)
```

---

## 3. CLAUDE.md for the new repo (create this first)

Paste this into `CLAUDE.md` at the repo root so every Claude Code session follows the same rules.

```markdown
# linkedin-autopost

Python 3.11 service that drafts LinkedIn posts + images for Suresh Kumar Sudugu,
sends them to Telegram for approval, and publishes approved posts via the LinkedIn API.

## Commands
- Install: `pip install -e ".[dev]" && playwright install chromium`
- Tests: `pytest -q`
- Lint/format: `ruff check . && ruff format .`
- Dry run (no LinkedIn calls): `python -m autopost.pipeline run --dry-run`
- Bot: `python -m autopost.bot`

## Hard rules
- NEVER call the LinkedIn create-post endpoint except from the Approve handler in bot.py.
- NEVER delete LinkedIn posts. No delete function exists in this codebase. Don't add one.
- NEVER commit secrets. Secrets come from SSM (`/autopost/*`) or a local `.env`.
- NEVER log access tokens or API keys (mask them).
- Tests must never hit real LinkedIn/Telegram/Anthropic. Mock HTTP.
- Before writing LinkedIn or Anthropic API code, read the current official docs
  (learn.microsoft.com/linkedin, docs.claude.com). Don't rely on memory for endpoints,
  headers, versions or model names.

## Content rules
- prompts/content_rules.md is the source of truth for voice, post structure,
  hashtags, image design system and fact-checking. Load it into every draft prompt.
- Every number in a post must come from a source found in that run; the
  fact-check list goes to Telegram, not into the post.

## Conventions
- Typed Python, small pure functions, `httpx` for HTTP, `pydantic` for models.
- Config in config.yaml; anything that changes monthly (LinkedIn-Version) lives there.
- Times are Asia/Calcutta (IST).
```

> Also copy the Project's existing CLAUDE.md sections 1–4 (author profile, post types, writing rules, image rules) into `prompts/content_rules.md`, and the HTML starter from §6 into `templates/light_base.html`.

---

## 4. Build phases (paste each prompt into Claude Code)

### Phase 1: Scaffold + config + secrets

**Prompt:**
> Read CLAUDE.md. Scaffold the repo exactly as in the layout in LINKEDIN_AUTOMATION_BUILD_GUIDE.md §2. Use pyproject.toml with deps: anthropic, httpx, pydantic, pyyaml, python-dotenv, boto3, playwright, python-telegram-bot (v21+), apscheduler is NOT needed. Dev deps: pytest, respx, ruff. Implement config.py (loads config.yaml, then secrets from SSM when `AUTOPOST_ENV=aws`, else from .env) and secrets.py (get/put SecureString under `/autopost/`). Create .env.example, .gitignore (data/, .env, *.png outputs). Add a minimal pytest that loads config.

**config.yaml starting point:**
```yaml
timezone: Asia/Calcutta
schedule:
  draft_time: "08:00"          # IST, weekdays
  days: [Mon, Tue, Wed, Thu, Fri]
llm:
  draft_model: claude-opus-5-5     # verify current model names on docs.claude.com
  cheap_model: claude-haiku-5-5    # for validation / small tasks
  max_tokens: 4000
research:
  use_claude_web_search: true
  rss_feeds:
    - https://www.anthropic.com/news/rss.xml      # verify feed URLs
    - https://blog.google/technology/ai/rss/
  lookback_days: 7
post:
  min_chars: 1200
  max_chars: 1800
  hard_limit: 3000
  default_visibility: CONNECTIONS   # CONNECTIONS = "Connections only"; or PUBLIC
linkedin:
  api_base: https://api.linkedin.com
  version: "YYYYMM"                 # set to a current supported version
image:
  width: 1080
  height: 1350
  theme: light
```

**SSM parameters (SecureString):**
```
/autopost/anthropic_api_key
/autopost/linkedin_client_id
/autopost/linkedin_client_secret
/autopost/linkedin_access_token
/autopost/linkedin_token_expires_at     # ISO date
/autopost/linkedin_person_urn           # urn:li:person:<sub>
/autopost/telegram_bot_token
/autopost/telegram_chat_id
```

**Done when:** `pytest -q` passes; `python -c "from autopost.config import load; print(load())"` works with a local `.env`.

---

### Phase 2: LinkedIn OAuth + API client

**Prompt:**
> Read the current LinkedIn docs for: OAuth 2.0 authorization code flow, `/v2/userinfo`, Images API (`initializeUpload`), Posts API (`/rest/posts`) and Little Text Format. Then implement:
> 1. `oauth_helper.py`: a local CLI that opens the browser to the LinkedIn auth URL (scopes `openid profile w_member_social`, random `state`), runs a tiny HTTP server on localhost:8765/callback, checks `state`, exchanges the code for a token, calls userinfo to get `sub`, and stores token, expiry and `urn:li:person:<sub>` in SSM. Print only a masked token.
> 2. `linkedin_api.py`: `upload_image(png_path) -> image_urn` (initializeUpload → PUT bytes → poll the image status until AVAILABLE) and `create_post(text, image_urn, alt_text, visibility) -> post_urn`. Headers: Bearer token, `LinkedIn-Version` from config, `X-Restli-Protocol-Version: 2.0.0`. Raise a clear `TokenExpired` error on 401.
> 3. `li_text.py`: escape commentary text for Little Text Format while keeping hashtags working. Follow the doc exactly.
> 4. Unit tests with respx mocks for all of the above. NO delete function.

**Done when:** tests pass; you run `python -m autopost.oauth_helper` on your laptop, approve in the browser, and the SSM parameters are filled. Then do **one manual test post** to *Connections only* with a throwaway image via a `scripts/smoke_post.py` that asks `Type YES to post:` before posting.

---

### Phase 3: Research

**Prompt:**
> Implement `research.py`. Inputs: config + the list of topics from the last 30 days in store.py (to avoid repeats). Use the Anthropic Messages API with the server-side web search tool (check docs.claude.com for the current tool type string) plus the RSS feeds in config. Output a pydantic `ResearchBundle`: list of `Candidate {title, summary (own words), why_it_matters, sources: [{title, url, published}], suggested_post_type (one of the 6 types in content_rules.md), freshness_days}`. Prefer primary sources. Keep max ~8 candidates. Save the JSON to data/runs/<date>/research.json. Add a test with a mocked LLM response.

**Done when:** `python -m autopost.pipeline research --dry-run` writes a sensible research.json with real URLs.

---

### Phase 4: Draft + validate

**Prompt:**
> Implement `draft.py` and `validate.py`. draft.py: send content_rules.md as the system prompt plus research.json, ask the model to pick ONE angle (avoid recent topics) and return JSON `{post_type, topic_slug, post_text, fact_check: [{claim, source_url}], image_brief: {tag_line, headline, gradient_phrase, subtitle, blocks[], footer_cta}, alt_text, date_hook (nullable)}`. validate.py: check char count (1200–1800 target, 3000 hard), structure (hook emoji first line, question CTA, share CTA, 7–8 hashtags on last line), no markdown `**` in post_text, every number in post_text appears in a fact_check claim, quotes under 15 words. On failure, send the errors back to the model for one repair attempt. Save draft.json.

**Done when:** three dry runs produce drafts that pass validation and read like the reference posts in content_rules.md.

---

### Phase 5: Image render

**Prompt:**
> Implement `render.py`. Ask the model to produce a full HTML page from templates/light_base.html + image_brief, following the design system in content_rules.md (1080×1350, light theme, footer "Suresh Kumar Sudugu" + CTA, no logos, no real people). Render with Playwright Chromium (bundled, not /usr/bin/google-chrome), viewport 1080×1350, wait for fonts, screenshot to data/runs/<date>/<topic_slug>_linkedin.png. Automated checks: (a) page has no vertical overflow (scrollHeight ≤ 1350), (b) footer element is visible, (c) the bottom 200px isn't mostly empty background. If a check fails, send the issue back for one HTML fix. Then send the PNG to a cheap vision-capable model with "list any overlapping text, cut-off text, or broken emoji" as a final check.

**Done when:** rendered PNGs match the style of your earlier light-theme images, with emojis showing (needs the emoji font on the server, see §5).

---

### Phase 6: Telegram approval bot + pipeline

**Prompt:**
> Implement `store.py` (SQLite tables: runs, drafts{id, status: pending|approved|rejected|posted|failed, post_text, image_path, visibility, created_at, posted_urn}, topics) and `bot.py` with python-telegram-bot v21:
> - Only respond to the configured chat_id; ignore everyone else.
> - When pipeline.py finishes a draft, send: the image, the post text, the fact-check list, the character count, any date hook ("post today"), and inline buttons: ✅ Approve (Connections) · 🌍 Approve (Public) · ✏️ Edit · 🔁 Redo image · ❌ Reject.
> - ✏️ Edit: the next text message from Suresh replaces post_text (re-validate, show again).
> - Approve: confirm once ("Post to Connections only? Yes / Cancel"), then upload image → create post → reply with the post link and save to store. On TokenExpired, reply with re-auth instructions.
> - Daily 09:00 IST check: if the token expires within 7 days, send a reminder.
> - Commands: /draft (run the pipeline now, optional topic text), /status, /last.
> `pipeline.py` CLI: `run [--dry-run] [--topic "..."]` = research → draft → validate → render → store → notify bot. `--dry-run` skips Telegram and LinkedIn.

**Done when:** on your laptop, `/draft` in Telegram produces a draft, Edit works, and Approve publishes a real post to Connections only.

---

### Phase 7: Deploy to EC2

**Prompt:**
> Create deploy/setup_ec2.sh for Ubuntu 24.04: apt install python3.11+ venv, git, fonts-noto-color-emoji, fonts-inter (or download Inter), fonts-jetbrains-mono; create user `autopost`; clone the repo to /opt/autopost; create a venv; `pip install -e .`; `playwright install --with-deps chromium`; set TZ=Asia/Kolkata. Create systemd units: autopost-bot.service (always on, Restart=always, Environment=AUTOPOST_ENV=aws), autopost-draft.service (oneshot: `python -m autopost.pipeline run`) and autopost-draft.timer (`OnCalendar=Mon..Fri 08:00 Asia/Kolkata`, Persistent=true). Create deploy/iam-policy.json allowing ssm:GetParameter(s)/PutParameter on `arn:aws:ssm:*:*:parameter/autopost/*` and kms:Decrypt for the SSM key. Write a DEPLOY.md with the exact steps.

**EC2 checklist (by hand):**
1. Launch **Ubuntu 24.04, t3.small** (2 GB RAM minimum for Chromium), 20 GB gp3, region **ap-south-1 (Mumbai)**.
2. Attach an **IAM role** with `iam-policy.json` (no access keys on the box).
3. Security group: **no inbound ports needed** (the Telegram bot uses outbound polling). Use **SSM Session Manager** instead of opening SSH, or limit port 22 to your IP.
4. Run `setup_ec2.sh`, then `systemctl enable --now autopost-bot.service autopost-draft.timer`.
5. Check: `systemctl list-timers | grep autopost`, `journalctl -u autopost-bot -f`.
6. Optional: CloudWatch agent for logs, an AWS Budget alert, and a weekly backup of `data/autopost.db` to S3.

**Done when:** the timer fires at 08:00 IST, the draft arrives on Telegram, and Approve posts successfully from the server.

---

### Phase 8 (later): Videos, comments, analytics

- **Short explainer videos:** Manim or MoviePy renders a 20–40 s MP4 of a flow (for example, an SMS through a CPaaS platform), published via LinkedIn's Video API. Same approval gate.
- **Comment helper:** reading comments on member posts needs restricted permissions, so for now paste a comment into Telegram with `/reply` and get a suggested reply back (follow §8 of content_rules.md). Never auto-reply.
- **Weekly report:** posts made, topics covered, ideas for "Part 2" posts.

---

## 5. Operations runbook

| Situation | What to do |
|---|---|
| Token expiring / `TokenExpired` | On your laptop: `python -m autopost.oauth_helper` → approve → SSM updated. The bot picks it up automatically |
| LinkedIn returns a version error | Update `linkedin.version` in config.yaml to a currently supported month, redeploy (`git pull && systemctl restart autopost-bot`) |
| Emojis show as boxes in images | `sudo apt install fonts-noto-color-emoji && fc-cache -f` |
| Chromium crashes / out of memory | Move to t3.medium, or add a 2 GB swap file |
| Bad draft | ❌ Reject, then `/draft <your topic>` |
| Want to pause | `systemctl stop autopost-draft.timer` |
| Want to change a post after publishing | Edit it on LinkedIn by hand. LinkedIn doesn't allow adding an image after publishing, so delete and repost by hand if needed |

---

## 6. Security checklist

- [ ] No secrets in git (`git log -p | grep -i "sk-ant\|AQ"` returns nothing); `.env` in `.gitignore`
- [ ] EC2 uses an IAM role, not stored AWS keys; SSM SecureString for all secrets
- [ ] No inbound ports, or SSH locked to your IP; Session Manager preferred
- [ ] Bot ignores every chat ID except yours
- [ ] Tokens masked in logs
- [ ] Only the Approve handler can call create_post; no delete code exists
- [ ] `unattended-upgrades` enabled on the instance
- [ ] AWS Budget alert set

---

## 7. Quick-start order (TL;DR)

1. Create the LinkedIn app + products, the Telegram bot and the Anthropic key (§1)
2. `mkdir linkedin-autopost && code .` → add CLAUDE.md (§3) + prompts/content_rules.md
3. Run Phases 1 → 6 in Claude Code on your laptop, testing each with `--dry-run`
4. One real test post to **Connections only**
5. Phase 7: deploy to EC2, enable the timer
6. Every ~60 days: re-run `oauth_helper` when the bot reminds you
