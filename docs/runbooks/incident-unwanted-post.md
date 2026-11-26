# Runbook: a post went out that shouldn't have

The system never deletes posts, by design. Handle it by hand.

1. **Contain**
   - Stop new publishing: `sudo systemctl stop autopost-bot` (scheduled posts stay in SQLite;
     nothing is published while the bot is stopped).
   - Stop new drafts: `sudo systemctl stop autopost-draft-*.timer`.
2. **Fix the post on LinkedIn** (web or app): edit the text, or delete it yourself. An image
   can't be added or swapped after publishing; delete and repost by hand if needed.
3. **Find out how it happened**
   - `journalctl -u autopost-bot --since "2 hours ago"`: look for "Posted to" and the
     button that triggered it.
   - In SQLite: `SELECT id, status, track, publish_at, updated_at, posted_urn FROM drafts ORDER BY id DESC LIMIT 5;`
   - Was it approved by your chat id? Was it a scheduled approval reaching its slot?
4. **If credentials may be compromised**
   - Revoke the app's access: LinkedIn → Settings → Data privacy → Permitted services.
   - Re-run `python -m autopost.oauth_helper --store ssm` for a new token.
   - Revoke the Telegram bot token in @BotFather (`/revoke`) and store the new one in SSM.
   - Rotate the Anthropic key in the console and update SSM.
5. **Restart** the bot and timers once the cause is fixed, and add an ADR or test so it
   can't recur.
