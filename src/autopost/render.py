"""Render the post image: model writes HTML from templates/light_base.html + image_brief
following POST_INSTRUCTIONS.md §4, Playwright (bundled Chromium) screenshots it at 1080x1350.

Automated checks on the real layout (one HTML fix round if any fail):
  (a) no content overflows the canvas (bottom > 1350 or right > 1080)
  (b) the footer ([data-role=footer], <footer> or .foot) is fully visible
  (c) no large empty band between the last content and the footer
Decorative elements (.glow, [data-decor], [aria-hidden=true]) are ignored, so off-canvas
background glows don't count as overflow. Then a cheap vision model looks for
overlapping/cut-off text or broken emoji (reported as warnings).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from autopost.config import AppConfig, ImageCfg
from autopost.content import load_instructions
from autopost.draft import Draft
from autopost.llm import LLM, LLMError, dumps, image_block

log = logging.getLogger(__name__)


class HtmlOut(BaseModel):
    html: str


class VisionCheck(BaseModel):
    ok: bool
    issues: list[str]


@dataclass
class RenderMetrics:
    content_bottom: float
    content_right: float
    footer_visible: bool
    bottom_gap: float


@dataclass
class RenderResult:
    png_path: Path
    html_path: Path
    check_errors: list[str] = field(default_factory=list)
    vision_issues: list[str] = field(default_factory=list)


_METRICS_JS = """
() => {
  const decor = el => el.closest('.glow,[data-decor],[aria-hidden="true"]');
  const f = document.querySelector('[data-role="footer"]') || document.querySelector('footer')
    || document.querySelector('.foot');
  let footerVisible = false, footerTop = window.innerHeight, footerBottom = 0;
  if (f) {
    const r = f.getBoundingClientRect(), s = getComputedStyle(f);
    footerTop = r.top; footerBottom = r.bottom;
    footerVisible = r.width > 0 && r.height > 0 && r.top >= 0
      && r.bottom <= window.innerHeight + 1 && r.right <= window.innerWidth + 1
      && s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity) > 0;
  }
  let bottom = 0, right = 0;
  for (const el of document.body.querySelectorAll('*')) {
    if (decor(el) || (f && (f.contains(el) || el.contains(f)))) continue;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const text = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    const media = ['IMG', 'SVG', 'CANVAS', 'VIDEO'].includes(el.tagName.toUpperCase());
    const painted = s.backgroundImage !== 'none'
      || !['rgba(0, 0, 0, 0)', 'transparent'].includes(s.backgroundColor)
      || parseFloat(s.borderTopWidth) > 0 || parseFloat(s.borderBottomWidth) > 0;
    if (!(text || media || painted)) continue;
    bottom = Math.max(bottom, r.bottom);
    right = Math.max(right, r.right);
  }
  return {
    content_bottom: Math.max(bottom, footerBottom),
    content_right: right,
    footer_visible: footerVisible,
    bottom_gap: f ? footerTop - bottom : 0,
  };
}
"""


def check_metrics(m: RenderMetrics, cfg: ImageCfg) -> list[str]:
    errors: list[str] = []
    if m.content_bottom > cfg.height + 1:
        errors.append(f"Vertical overflow: content reaches {m.content_bottom:.0f}px, canvas is "
                      f"{cfg.height}px. Tighten spacing or shorten text.")
    if m.content_right > cfg.width + 1:
        errors.append(f"Horizontal overflow: content reaches {m.content_right:.0f}px, canvas is "
                      f"{cfg.width}px.")
    if not m.footer_visible:
        errors.append("Footer (data-role=footer) is missing or not fully visible at the bottom.")
    if m.bottom_gap > cfg.max_bottom_gap_px:
        errors.append(f"Large empty gap ({m.bottom_gap:.0f}px) above the footer. Fill the canvas: "
                      "add a takeaway banner or a 'What goes in…' box, or enlarge the blocks.")
    return errors


def render_png(html: str, out_path: Path, cfg: ImageCfg) -> RenderMetrics:
    from playwright.sync_api import sync_playwright

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()  # bundled Chromium, not /usr/bin/google-chrome
        try:
            page = browser.new_page(viewport={"width": cfg.width, "height": cfg.height},
                                    device_scale_factor=1)
            # Offline render: no external fonts, images or scripts.
            page.route("**/*", lambda route: route.abort()
                       if route.request.url.startswith(("http:", "https:")) else route.continue_())
            page.set_content(html, wait_until="load")
            page.evaluate("document.fonts.ready.then(() => true)")
            page.wait_for_timeout(300)
            metrics = page.evaluate(_METRICS_JS)
            page.screenshot(path=str(out_path), clip={"x": 0, "y": 0, "width": cfg.width,
                                                      "height": cfg.height})
        finally:
            browser.close()
    return RenderMetrics(**metrics)


def _system(cfg: AppConfig) -> str:
    rules = load_instructions(cfg, cfg.content.image_sections)
    task = cfg.path("prompts", "image_prompt.md").read_text(encoding="utf-8")
    return f"{rules}\n\n---\n\n{task}"


def generate_html(cfg: AppConfig, llm: LLM, draft: Draft, *, previous_html: str | None = None,
                  problems: list[str] | None = None, variation: str | None = None) -> str:
    template = cfg.path(cfg.image.template).read_text(encoding="utf-8")
    if previous_html and problems:
        user = ("This HTML failed the automated layout checks. Fix ONLY these problems and "
                "return the full corrected page:\n- " + "\n- ".join(problems)
                + f"\n\nHTML:\n{previous_html}")
    else:
        user = (f"Canvas: {cfg.image.width}x{cfg.image.height}, theme: {cfg.image.theme}.\n"
                f"Post type: {draft.post_type}. File: {cfg.image_name(draft.topic_slug)}\n"
                f"Date for the tag line: {cfg.now():%b %Y}\n"
                + (f"Variation request: {variation}\n" if variation else "")
                + f"image_brief:\n{dumps(draft.image_brief)}\n\nStarter template:\n{template}")
    return llm.structured(HtmlOut, system=_system(cfg), user=user).html


def vision_check(cfg: AppConfig, llm: LLM, png_path: Path) -> list[str]:
    try:
        result = llm.structured(
            VisionCheck,
            model=cfg.llm.cheap_model,
            system="You are a meticulous QA reviewer of social media graphics.",
            user=[image_block(png_path),
                  {"type": "text", "text": "List any overlapping text, cut-off text, or broken "
                   "emoji (boxes/tofu) in this image. ok=true only if there are none."}],
        )
    except LLMError as exc:
        log.warning("vision check failed: %s", exc)
        return [f"vision check unavailable: {exc}"]
    return [] if result.ok else result.issues


def render_image(cfg: AppConfig, llm: LLM, draft: Draft, out_dir: Path | None = None,
                 variation: str | None = None, suffix: str = "") -> RenderResult:
    out_dir = out_dir or cfg.run_dir()
    stem = f"{draft.topic_slug}{suffix}"
    png = out_dir / cfg.image_name(stem)       # storage.image_name_pattern
    html_path = out_dir / cfg.html_name(stem)  # storage.html_name_pattern

    html = generate_html(cfg, llm, draft, variation=variation)
    errors = check_metrics(render_png(html, png, cfg.image), cfg.image)
    if errors:
        log.info("render checks failed, asking for one fix: %s", errors)
        html = generate_html(cfg, llm, draft, previous_html=html, problems=errors)
        errors = check_metrics(render_png(html, png, cfg.image), cfg.image)
    html_path.write_text(html, encoding="utf-8")
    return RenderResult(png, html_path, errors, vision_check(cfg, llm, png))
