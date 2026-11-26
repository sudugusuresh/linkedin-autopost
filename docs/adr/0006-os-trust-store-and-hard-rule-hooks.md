# ADR-0006: OS certificate store for TLS, and hard rules enforced by hooks

- Status: accepted
- Date: 2026-11-26

## Context
1. On the owner's Windows laptop, HTTPS inspection (antivirus/proxy) made LinkedIn and
   Telegram calls fail with CERTIFICATE_VERIFY_FAILED; Python's bundled CA list doesn't
   include the inspector's root certificate, while Windows trusts it.
2. CLAUDE.md is context for Claude, not enforcement. Rules like "never publish outside the
   Approve button" need a mechanism that actually blocks (the owner's "CLAUDE.md vs hooks"
   lesson, POST_INSTRUCTIONS.md §8).

## Decision
1. `autopost/__init__.py` calls `truststore.inject_into_ssl()`: TLS is verified against the
   OS store (Windows store / Ubuntu ca-certificates). Verification stays on.
2. `.claude/settings.json` registers PreToolUse hooks (`guard_bash.py`, `guard_edit.py`)
   that block publishing/deleting commands, status changes by SQL, printing `.env`, secrets
   in files, new create_post call sites and delete code; a PostToolUse hook runs ruff.
   CI-style tests (tests/test_guardrails.py, tests/test_claude_hooks.py) enforce the same
   rules for humans.

## Consequences
- Corporate/AV root certificates are trusted wherever the OS trusts them.
- Hooks run on every Claude Code tool call in this repo; keep them fast and stdlib-only.
- Three layers: CLAUDE.md = conventions, hooks/permissions = hard rules, tests = enforcement for everyone.
