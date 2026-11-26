---
name: renew-linkedin-token
description: Renew the 60-day LinkedIn access token, or recover from TokenExpired / 401 errors when publishing. Use when the bot warns the token is expiring or a publish fails with TokenExpired.
---

# Renew the LinkedIn token

LinkedIn tokens last 60 days and self-serve apps get no refresh token, so the user
re-authorises in a browser. Claude cannot do the browser step; guide the user.

1. Check status: `python scripts/check_connections.py` (shows expiry, no secrets printed).
2. The user runs **on their laptop** (needs a browser and port 8765 free):
   - local dev: `python -m autopost.oauth_helper --store env` (writes .env)
   - production: `python -m autopost.oauth_helper --store ssm` (writes SSM /autopost/*;
     needs AWS CLI credentials with ssm:PutParameter)
   They approve in LinkedIn; the helper prints only a masked token.
3. Re-check with `python scripts/check_connections.py`.
4. The bot re-reads secrets on every publish, so no restart is needed. Drafts that failed
   with TokenExpired are in status `failed`; the user taps Approve again in Telegram
   (`/last` shows the latest draft).

Never read or print `.env` or SSM values, and never paste tokens into files other than
`.env` (the guard_edit hook blocks it).
