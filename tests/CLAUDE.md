# tests/: conventions

- Run: `python -m pytest -q` (Windows venv: `.venv/Scripts/python.exe -m pytest -q`).
- **Never hit real services.** LinkedIn → `respx`; Claude → `FakeLLM` (conftest.py);
  SSM/S3 → fake clients (`FakeSSM` in test_config.py, `FakeS3` in test_storage.py);
  RSS → `httpx.MockTransport`; Telegram → fake bot/message objects (test_bot.py).
- Fixtures: `cfg` loads the real config.yaml, POST_INSTRUCTIONS.md and link library with
  fake secrets and `data_dir` in tmp_path. `make_post()` builds a post that passes every
  validation rule; `draft_dict()` (test_draft.py) builds a Draft payload.
- Fake secrets: build them at runtime (`"sk-" + "ant-" + "x" * 30`) so the
  `guard_edit` hook doesn't block test files.
- Times: use explicit IST datetimes (2026-11-29 is a Sunday) instead of `now()`.
- The real-Chromium render test auto-skips when Playwright's browser isn't installed.
- Guard tests: test_guardrails.py (source scan) and test_claude_hooks.py (hook scripts)
  must stay green; they are the enforcement layer for the hard rules.
