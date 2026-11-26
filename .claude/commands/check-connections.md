---
description: Read-only check that LinkedIn, Telegram and Anthropic credentials work
allowed-tools: Bash(python scripts/check_connections.py), Bash(.venv/Scripts/python.exe scripts/check_connections.py)
---

Run `python scripts/check_connections.py` (Windows: `.venv/Scripts/python.exe`).
It posts nothing, sends no message and uses no tokens.

Report each service as OK / FAILED in a short table. For failures, explain the likely cause:
- `CERTIFICATE_VERIFY_FAILED`: the OS trust store isn't used; check `truststore` is installed.
- LinkedIn 401: token expired; the user re-runs `python -m autopost.oauth_helper`.
- Anthropic "credit balance is too low": add credits under Plans & Billing.
- Telegram "Conflict": another bot process is polling with the same token.
Never print or read the values in `.env`.
