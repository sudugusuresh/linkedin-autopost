---
description: Refresh "AI & Tech Link Library.md" with current links for each track
argument-hint: [section number 1-3, default all]
---

Refresh the link library for section(s) `$ARGUMENTS` (default: all numbered sections).

1. Read `AI & Tech Link Library.md` and keep its structure: `## N. Title` per track,
   optional `### A. Subgroup` headings, and lines `- [Title](https://url) — one-line note`
   (the parser in src/autopost/content.py depends on this format).
2. For each section, web-search for the newest high-quality sources (primary sources
   first). Open each candidate to confirm it exists and note its publish date.
3. Propose changes as a diff: links to add (with dates), links that are stale or dead to
   remove, and an updated header date line. Keep live feeds/blog indexes even if old.
4. Only edit the file after the user agrees. Then run
   `python -m pytest -q tests/test_content.py` to confirm the parser still finds links.
