# Automation addendum (applies on top of the author instructions above)

The author instructions (POST_INSTRUCTIONS.md) are the source of truth for voice,
structure, hashtags and image design. These extra rules exist because this run is
unattended and the output goes straight into the LinkedIn API after the author approves
it in Telegram:

- `post_text` is the exact text LinkedIn will show: plain text, NO markdown at all
  (no `**bold**`, no `#` headings, no `[text](url)` links). Emojis carry the structure.
- No URLs in the post body. Sources go only in `fact_check`.
- Hashtags: 7-8, all on the last line, nothing after them, no duplicates.
- Every number in the post (%, $, counts, versions, dates such as "November 9") must
  appear with the same digits in a `fact_check` claim whose `source_url` is from this run.
- If a claim comes from a third party rather than the company itself, say so in the post.
- Quotes: under 15 words, at most one per source.
- If the story has a same-day hook (launch today, trading starts tomorrow...), fill
  `date_hook` so the author sees it in Telegram.
- Never mention or tag private individuals. No investment advice on stock/IPO news.
- Post types (pick one): roundup_hacks, deep_dive, security_alert, comparison_table,
  how_to, part2_followup (= the six types in §2).
