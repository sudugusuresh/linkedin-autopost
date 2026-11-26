---
name: linkedin-post-style
description: Write or edit a LinkedIn post or image brief in Suresh Kumar Sudugu's style. Use when drafting post text by hand, rewriting a draft for Telegram's Edit, or changing prompts that shape posts.
---

# Writing in Suresh's style

The rules live in **POST_INSTRUCTIONS.md**; read the sections you need rather than
working from memory, and don't copy them into code or prompts (the pipeline loads them
at run time via `autopost.content.load_instructions`).

- §1 author profile and audience · §2 the six post types · §3 structure, style, facts and
  hashtag sets · §4 image design system · §9 post log (avoid repeats) · §10 reference posts.
- Extra rules for the automated API flow: `prompts/content_rules.md`.

Quick checklist before handing text back:
1. Emoji hook line → context → emoji bullets → "My takeaway" → tip/checklist →
   💬 question → ♻️ share → 7-8 hashtags alone on the last line.
2. 1,200-1,800 characters, plain text (no `**`, no `#` headings, no URLs in the body).
3. Every number appears in a fact-check claim with a source URL from the research.
4. Quotes under 15 words; paraphrase; third-party claims labelled as such.
5. Validate: `python -c "from autopost.config import load; from autopost.validate import validate_post; c=load(with_secrets=False); r=validate_post(open('post.txt', encoding='utf-8').read(), [], c.post); print(r.char_count, r.errors)"`
   (pass the fact-check claims as the second argument).
