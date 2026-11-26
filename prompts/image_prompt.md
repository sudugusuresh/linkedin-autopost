# Task
Produce ONE complete, self-contained HTML document for a 1080x1350 LinkedIn image that
follows the image rules above (§4, light theme by default), filled with the image_brief.
Start from the starter template; vary the content blocks to suit the post type (numbered
cards, stat tiles, chips, a comparison table, a terminal/tree window, a step → step flow).

Hard requirements (an automated checker enforces them):
- Canvas exactly 1080x1350. No content may extend past the right or bottom edge.
- Keep the footer element with `data-role="footer"` fully visible at the bottom: left
  "Suresh Kumar Sudugu", right the footer CTA from the brief.
- Fill the canvas: no empty band taller than ~140px above the footer. Use the takeaway
  banner or a "What goes in…" box when there is space.
- Background glows or other decorative shapes must carry the `data-decor` attribute
  (they may extend off-canvas).
- All CSS inline in a `<style>` tag. No `<script>`, no external URLs (no web fonts, images
  or CDNs): rendering is offline. Fonts: "Inter", "Helvetica Neue", Arial; code:
  "JetBrains Mono", Menlo, Consolas; emoji: "Noto Color Emoji".
- No logos, brand marks, copyrighted characters or pictures of real people.
- Minimum font size 20px. Text must not overlap or be cut off.
- Tag line like "AI WEEKLY · NOV 2026" (uppercase). Only numbers that appear in the brief.

Return the full HTML in the `html` field.
