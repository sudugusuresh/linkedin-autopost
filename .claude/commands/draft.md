---
description: Make a real draft for a track and send it to Telegram for approval
argument-hint: <tech_news|ai_hacks|smb_ai_tools> [topic words]
allowed-tools: Bash(python -m autopost.pipeline:*), Bash(.venv/Scripts/python.exe -m autopost.pipeline:*), Read
---

Create a live draft for: `$ARGUMENTS`

1. First word = track, rest = optional topic. Ask if the track is missing or unknown.
2. Check the approval bot is running (it handles the Telegram buttons). If it isn't, tell
   the user to start it (`python -m autopost.bot`) before they tap anything.
3. Run `python -m autopost.pipeline run --track <track> [--topic "<topic>"]`. This sends the
   draft to Telegram. It does NOT publish: only Suresh's Approve + Yes in Telegram does.
4. Report the draft id, the planned slot (or "publishes on approval"), the char count and
   any issues, and review the PNG with the Read tool.
5. Never approve, schedule or publish on the user's behalf. Never change draft status in
   the database.
