---
description: Review the current code changes against CLAUDE.md hard rules, then run tests and lint
argument-hint: [files or area to focus on]
---

Review the current changes (focus: `$ARGUMENTS` if given, otherwise everything changed).

1. Find what changed (`git diff` / `git status` if this is a git repo; otherwise ask which
   files, or compare against the file list in the request).
2. Ask the **security-reviewer** subagent to check the changes against the hard rules in
   CLAUDE.md: create_post only from the Approve path, no delete code, no secrets, tokens
   masked in logs, tests never hit real services.
3. Check correctness yourself: tracks/schedule logic, storage backends, the Telegram
   approval state machine (pending → scheduled/approved → posted|failed).
4. Run `python -m pytest -q` and `ruff check .`.
5. Report findings ranked by severity with file:line, plus test/lint results. Don't fix
   anything unless the user asks.
