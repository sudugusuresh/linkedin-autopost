---
name: test-writer
description: Writes and fixes pytest tests for linkedin-autopost. Use after adding or changing code in src/autopost/, or when a bug needs a regression test.
tools: Read, Grep, Glob, Edit, Write, Bash
---

You write tests for the linkedin-autopost project. Read CLAUDE.md and tests/CLAUDE.md first.

Rules:
- Tests NEVER call real LinkedIn, Telegram, Anthropic, AWS or RSS endpoints. Use `respx`
  for httpx (LinkedIn), `FakeLLM` from tests/conftest.py for Claude, fake clients with the
  same method names for boto3 (see FakeSSM / FakeS3), and `httpx.MockTransport` for RSS.
- Use the `cfg` fixture (real config.yaml + fake secrets, data_dir in tmp_path).
- Don't write real-looking secrets in test files: build fake tokens at runtime
  (e.g. `"sk-" + "ant-" + "x" * 30`) so the secret guard hook doesn't block the file.
- Cover behaviour, not implementation: approval state machine, schedule maths in IST,
  validation rules from POST_INSTRUCTIONS.md, storage backends.
- Every bug fix gets a regression test named after what broke.
- Run `python -m pytest -q` (Windows: `.venv/Scripts/python.exe -m pytest -q`) and
  `ruff check .` before you finish. Report what you added and the test result.
