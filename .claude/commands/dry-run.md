---
description: Make a full test draft + image for a track without Telegram or LinkedIn
argument-hint: <tech_news|ai_hacks|smb_ai_tools> [topic words]
allowed-tools: Bash(python -m autopost.pipeline:*), Bash(.venv/Scripts/python.exe -m autopost.pipeline:*), Read
---

Run a dry-run draft for this request: `$ARGUMENTS`

1. The first word is the track (`tech_news`, `ai_hacks` or `smb_ai_tools`; see `tracks:` in
   config.yaml). Any remaining words are the topic. If no valid track is given, ask which.
2. Tell the user this makes paid Anthropic calls (roughly $1-2) and takes a few minutes, then run:
   `python -m autopost.pipeline run --track <track> --dry-run [--topic "<topic>"]`
   (use `.venv/Scripts/python.exe` on Windows if `python` is not the venv).
3. Show the post text, character count, fact-check list and any validation / render /
   vision issues from the output.
4. Open the PNG it reports with the Read tool and check it against POST_INSTRUCTIONS.md §4
   (light theme, footer, no overflow, no empty band, emoji render).
5. Summarise what you'd change before this goes live. Dry-run drafts can never be published.
