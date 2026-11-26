import pytest

from autopost.config import ImageCfg
from autopost.draft import Draft
from autopost.render import RenderMetrics, check_metrics, render_image, render_png

from .conftest import FakeLLM
from .test_draft import draft_dict

CFG = ImageCfg()


def metrics(**kw):
    base = dict(content_bottom=1300, content_right=1020, footer_visible=True, bottom_gap=30)
    base.update(kw)
    return RenderMetrics(**base)


def test_good_metrics_pass():
    assert check_metrics(metrics(), CFG) == []


def test_overflow_detected():
    errs = check_metrics(metrics(content_bottom=1500, content_right=1200), CFG)
    assert any("Vertical overflow" in e for e in errs)
    assert any("Horizontal overflow" in e for e in errs)


def test_footer_and_empty_gap_detected():
    errs = check_metrics(metrics(footer_visible=False, bottom_gap=400), CFG)
    assert any("Footer" in e for e in errs) and any("empty gap" in e for e in errs)


def test_fix_round_and_vision_issues(cfg, tmp_path, monkeypatch):
    seq = iter([metrics(content_bottom=1600), metrics()])
    monkeypatch.setattr("autopost.render.render_png", lambda html, out, c: (
        out.write_bytes(b"png"), next(seq))[1])
    llm = FakeLLM(structured=[{"html": "<html>v1</html>"}, {"html": "<html>v2</html>"},
                              {"ok": False, "issues": ["emoji shows as a box"]}])
    draft = Draft.model_validate(draft_dict("x", slug="my_topic"))
    res = render_image(cfg, llm, draft, out_dir=tmp_path)
    assert res.check_errors == []
    assert res.vision_issues == ["emoji shows as a box"]
    assert res.png_path.name == "my_topic_linkedin.png"
    assert res.html_path.read_text() == "<html>v2</html>"
    assert "Vertical overflow" in llm.calls[1]["user"]
    assert llm.calls[2]["model"] == cfg.llm.cheap_model
    assert "Colour themes" in llm.calls[0]["system"]  # POST_INSTRUCTIONS §4 loaded


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _chromium_available(), reason="playwright chromium not installed")
def test_real_render_of_template(cfg, tmp_path):
    html = cfg.path(cfg.image.template).read_text(encoding="utf-8")
    m = render_png(html, tmp_path / "t.png", cfg.image)
    assert (tmp_path / "t.png").read_bytes()[:4] == b"\x89PNG"
    # off-canvas glows (data-decor) must not count as overflow
    assert m.content_right <= 1080 and m.content_bottom <= 1350 and m.footer_visible
    assert any("empty gap" in e for e in check_metrics(m, cfg.image))  # starter is sparse

    tall = html.replace('<div class="cards">', '<div class="cards"><div class="card" '
                        'style="height:1400px"><b>tall</b></div>')
    assert any("overflow" in e.lower() for e in
               check_metrics(render_png(tall, tmp_path / "o.png", cfg.image), cfg.image))

    full = html.replace('<div class="cards">', '<div class="cards" style="flex:1">').replace(
        '.card{display:flex', '.card{flex:1;display:flex')
    assert check_metrics(render_png(full, tmp_path / "f.png", cfg.image), cfg.image) == []
