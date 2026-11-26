---
description: Review a stored draft against POST_INSTRUCTIONS.md and fact-check its sources
argument-hint: [draft id, default = latest]
---

Review draft `$ARGUMENTS` (if empty, the latest non-dry-run draft).

1. Load it read-only:
   `python -c "from autopost.config import load; from autopost.store import Store; import json; c=load(with_secrets=False); s=Store(c.db_path); r=s.get_draft(ID) if ID else s.last_draft(); print(json.dumps({'id': r.id, 'status': r.status, 'track': r.track, 'publish_at': r.publish_at, 'post': r.post_text, 'fact_check': r.fact_check, 'issues': r.issues, 'image': r.image_path}, ensure_ascii=False, indent=2))"`
2. Hand the draft to the **post-reviewer** subagent. It checks the text against
   POST_INSTRUCTIONS.md §3 and verifies each fact-check claim at its source URL.
3. Look at the image (Read the PNG; for an `s3://` path use `autopost.storage.Storage.fetch`).
4. Report: must-fix issues, nice-to-have edits, and a suggested replacement text the user
   can paste into Telegram's ✏️ Edit. Do not change the database or publish anything.
