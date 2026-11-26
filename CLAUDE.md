# linkedin-autopost

Python 3.11+ service that drafts LinkedIn posts + images for Suresh Kumar Sudugu,
sends them to Telegram for approval, and publishes approved posts via the LinkedIn API.
Three weekly tracks (config.yaml `tracks:`): tech_news Sun 21:00, ai_hacks Wed 21:00,
smb_ai_tools Fri 21:00 IST. Drafts are made 3 h earlier; approved drafts are held and
published by the bot at the slot.

## Commands
- Install: `pip install -e ".[dev]" && playwright install chromium`
- Tests: `pytest -q`
- Lint/format: `ruff check . && ruff format .`
- Dry run (no LinkedIn calls): `python -m autopost.pipeline run --track tech_news --dry-run`
- Research only: `python -m autopost.pipeline research --track ai_hacks`
- Schedule / timers: `python -m autopost.schedule show` · `... systemd --out deploy/systemd`
- Bot: `python -m autopost.bot`
- OAuth (laptop, every ~60 days): `python -m autopost.oauth_helper --store ssm`

- Connection check (read-only): `python scripts/check_connections.py`

## Repo map (the repo is the memory)
| Path | Purpose |
|---|---|
| `CLAUDE.md` + `src/autopost/CLAUDE.md`, `tests/CLAUDE.md`, `deploy/CLAUDE.md` | Rules and conventions per area |
| `docs/specs/` | Product spec (requirement IDs) and architecture / state machine |
| `docs/adr/` | Why things are the way they are (0001-0006); add new ADRs, don't rewrite old ones |
| `docs/runbooks/` | Operations, token renewal, unwanted-post incident |
| `.claude/commands/` | `/dry-run`, `/draft`, `/review-draft`, `/check-connections`, `/review`, `/release-notes`, `/update-library` |
| `.claude/agents/` | `test-writer`, `security-reviewer`, `post-reviewer` |
| `.claude/skills/` | `add-track`, `renew-linkedin-token`, `linkedin-post-style`, `deploy-update` |
| `.claude/settings.json` | Permissions + hooks: `guard_bash.py`, `guard_edit.py` (hard rules), `lint_after_edit.py` (ruff) |
| `.mcp.json` | `autopost-db` (SQLite, read-only by permission), `github` (needs `GITHUB_PERSONAL_ACCESS_TOKEN`) |

## Hard rules
Enforced three ways: this file (guidance), `.claude/hooks/` (blocks the tool call) and
`tests/test_guardrails.py` + `tests/test_claude_hooks.py` (enforcement for everyone).
- NEVER call the LinkedIn create-post endpoint except from the Approve handler in bot.py
  (and the interactive `scripts/smoke_post.py`, which asks `Type YES to post:`).
- NEVER approve, schedule or publish on Suresh's behalf, and never change a draft's status
  in the database by hand or SQL: only his Telegram taps may do that.
- NEVER read or print `.env`.
- NEVER delete LinkedIn posts. No delete function exists in this codebase. Don't add one.
- NEVER commit secrets. Secrets come from SSM (`/autopost/*`) or a local `.env`.
- NEVER log access tokens or API keys (mask them with `autopost.config.mask`).
- Tests must never hit real LinkedIn/Telegram/Anthropic. Mock HTTP.
- Before writing LinkedIn or Anthropic API code, read the current official docs
  (learn.microsoft.com/linkedin, docs.claude.com). Don't rely on memory for endpoints,
  headers, versions or model names.

## Content rules
- POST_INSTRUCTIONS.md is the source of truth for voice, post types, structure,
  hashtags and image design; `autopost.content.load_instructions` loads the sections
  listed in config `content:` into every draft/image prompt. prompts/content_rules.md
  only adds automation rules. Don't copy POST_INSTRUCTIONS text into code or prompts.
- "AI & Tech Link Library.md" holds the sources: one `## N.` section per track.
  Research may only cite URLs seen in that run (library + fetched/searched pages).
- Every number in a post must come from a source found in that run; the
  fact-check list goes to Telegram, not into the post.

## Conventions
- Typed Python, small pure functions, `httpx` for HTTP, `pydantic` for models.
- Config in config.yaml; anything that changes monthly (LinkedIn-Version) lives there.
- Times are Asia/Calcutta (IST).
- API facts verified 2026-11-26: LinkedIn-Version latest `202611` (versions live >= 1 year);
  `w_member_social`-only tokens cannot GET `/rest/images` (403), so image polling tolerates 403;
  plain `#tag` in commentary is a hashtag, all other little-format reserved chars are escaped.
