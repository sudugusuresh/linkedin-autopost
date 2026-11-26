from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from autopost.llm import SearchHit
from autopost.pipeline import planned_slot, resolve_track, run_pipeline
from autopost.render import RenderResult
from autopost.store import Store

from .conftest import FakeLLM, make_post
from .test_draft import URL, draft_dict

IST = ZoneInfo("Asia/Calcutta")


def test_dry_run_pipeline_end_to_end(cfg, monkeypatch):
    cfg.research.rss_feeds = []
    llm = FakeLLM(
        structured=[
            {"candidates": [{"title": "New model", "summary": "s", "why_it_matters": "w",
                             "sources": [{"title": "t", "url": URL, "published": None}],
                             "suggested_post_type": "deep_dive", "freshness_days": 1}]},
            draft_dict(make_post(), slug="new-model"),
        ],
        hits=[SearchHit(URL)],
    )

    def fake_render(cfg_, llm_, draft, out_dir=None, **kw):
        png = Path(out_dir) / f"{draft.topic_slug}_linkedin.png"
        png.write_bytes(b"\x89PNG")
        return RenderResult(png, Path(out_dir) / "x.html", [], [])

    monkeypatch.setattr("autopost.pipeline.render_image", fake_render)
    notified = []
    monkeypatch.setattr("autopost.pipeline._notify_draft", lambda *a: notified.append(a))

    store = Store(cfg.db_path)
    did = run_pipeline(cfg, "agents", track="ai_hacks", dry_run=True, notify=True, llm=llm,
                       store=store)
    row = store.get_draft(did)
    assert row.dry_run and row.status == "pending" and row.topic_slug == "new_model"
    assert row.track == "ai_hacks"
    assert row.image_path.endswith("new_model_linkedin.png")
    assert Path(row.image_path).parent.name == "ai_hacks"
    assert notified == []  # dry run never touches Telegram
    run_dir = Path(row.image_path).parent
    assert (run_dir / "research.json").exists() and (run_dir / "draft.json").exists()
    # research was seeded with the track's library section (section 2: AI hacks)
    assert "jeffsu.org" in llm.calls[0]["user"]


def test_planned_slot_only_inside_draft_window(cfg):
    sunday_6pm = datetime(2026, 11, 29, 18, 0, tzinfo=IST)  # 2026-11-29 is a Sunday
    assert planned_slot(cfg, "tech_news", sunday_6pm) == datetime(2026, 11, 29, 21, 0,
                                                                   tzinfo=IST)
    monday = datetime(2026, 11, 30, 10, 0, tzinfo=IST)
    assert planned_slot(cfg, "tech_news", monday) is None  # ad-hoc: publish on approval


def test_resolve_track(cfg, monkeypatch):
    assert resolve_track(cfg, "smb_ai_tools") == "smb_ai_tools"
    with pytest.raises(KeyError):
        resolve_track(cfg, "nope")
    monkeypatch.setattr("autopost.pipeline.track_for_now", lambda c: None)
    with pytest.raises(SystemExit):
        resolve_track(cfg, None)
