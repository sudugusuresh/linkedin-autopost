# Runbook: renew the LinkedIn token (every ~60 days)

Trigger: the bot's 09:00 reminder, `/status` shows < 7 days, or a publish failed with
"🔑 LinkedIn token expired".

1. On your laptop (browser + port 8765 free), in the repo with the venv active:
   - production (EC2 reads SSM): `python -m autopost.oauth_helper --store ssm`
   - local dev: `python -m autopost.oauth_helper --store env`
2. Approve in the LinkedIn page that opens. The helper prints a masked token, the new
   expiry date and your person URN.
3. Verify: `python scripts/check_connections.py` (locally) or on the server
   `sudo -u autopost env AUTOPOST_ENV=aws .venv/bin/python scripts/check_connections.py`.
4. No restart needed: the bot re-reads secrets before every publish.
5. Drafts that failed with TokenExpired are `failed`: open them with `/last` and tap Approve again.

If the helper says "State mismatch", start again (an old browser tab answered). If LinkedIn
shows "redirect_uri does not match", the app's Auth tab must list
`http://localhost:8765/callback`.
