---
name: deploy-update
description: Ship a code or config change to the EC2 server (git pull, reinstall, regenerate timers, restart the bot) and verify it. Use when the user wants changes live on the server.
---

# Deploy an update to EC2

Full first-time setup is in DEPLOY.md. For an update:

1. Locally: `python -m pytest -q` and `ruff check .` must pass. If `tracks:` changed,
   refresh `deploy/systemd/` with `python -m autopost.schedule systemd --out deploy/systemd`.
2. Commit and push (ask the user first).
3. On the server (Session Manager): `aws ssm start-session --target <id> --region ap-south-1`
   ```bash
   cd /opt/autopost && sudo -u autopost git pull --ff-only
   sudo -u autopost .venv/bin/pip install -q -e .
   # only if tracks, schedule or unit files changed:
   sudo REPO_URL=<repo> bash deploy/setup_ec2.sh
   sudo systemctl restart autopost-bot
   ```
4. Verify: `systemctl list-timers | grep autopost`,
   `journalctl -u autopost-bot -n 50`, `sudo -u autopost env AUTOPOST_ENV=aws
   .venv/bin/python scripts/check_connections.py`, and `/status` in Telegram.
5. Restarting the bot is safe: scheduled posts live in SQLite and are published by the
   next check after restart. Don't run a second bot with the same token elsewhere.
