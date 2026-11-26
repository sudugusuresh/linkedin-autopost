from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from autopost.config import StorageCfg
from autopost.storage import Storage, is_s3, split_s3

IST = ZoneInfo("Asia/Calcutta")
SUN = datetime(2026, 11, 29, 18, 0, tzinfo=IST)


class FakeS3:
    def __init__(self):
        self.objects: dict[tuple[str, str], bytes] = {}
        self.uploads = []
        self.downloads = 0

    def upload_file(self, filename, bucket, key, ExtraArgs=None):  # noqa: N803
        self.objects[(bucket, key)] = Path(filename).read_bytes()
        self.uploads.append((bucket, key, ExtraArgs))

    def download_file(self, bucket, key, filename):
        self.downloads += 1
        Path(filename).write_bytes(self.objects[(bucket, key)])


def use_s3(cfg, keep=False):
    cfg.storage = StorageCfg(backend="s3", s3={"bucket": "my-bucket", "prefix": "autopost",
                                               "keep_local_copy": keep})
    return cfg


def test_default_layout(cfg):
    d = cfg.run_dir("tech_news", SUN)
    assert d == cfg.data_path / "runs" / "2026-11-29" / "tech_news" and d.is_dir()
    assert cfg.image_name("claude_fable_5_2") == "claude_fable_5_2_linkedin.png"
    assert cfg.html_name("x") == "x.html"


def test_custom_layout(cfg):
    cfg.storage = StorageCfg(run_dir_pattern="{track}/{year}/{month}/{day}-{weekday}",
                             image_name_pattern="{slug}.png", html_name_pattern="{slug}.htm")
    assert cfg.run_dir("ai_hacks", SUN) == cfg.data_path / "ai_hacks" / "2026" / "11" / "29-Sun"
    assert cfg.image_name("tip") == "tip.png"


@pytest.mark.parametrize("bad", [
    {"run_dir_pattern": "runs/{nope}"},
    {"run_dir_pattern": "../outside/{date}"},
    {"run_dir_pattern": "/abs/{date}"},
    {"image_name_pattern": "sub/{slug}.png"},
    {"image_name_pattern": "{slug}.jpg"},
    {"image_name_pattern": "{title}.png"},
    {"backend": "s3"},  # no bucket
])
def test_bad_storage_config_rejected(bad):
    with pytest.raises(ValidationError):
        StorageCfg(**bad)


def test_local_backend_keeps_files(cfg):
    f = cfg.run_dir("tech_news", SUN) / "a_linkedin.png"
    f.write_bytes(b"png")
    storage = Storage(cfg, s3_client=FakeS3())
    ref = storage.persist(f)
    assert ref == str(f) and f.exists()
    assert storage.fetch(ref) == f


def test_s3_backend_uploads_with_same_layout_and_removes_local(cfg):
    use_s3(cfg)
    s3 = FakeS3()
    storage = Storage(cfg, s3_client=s3)
    f = cfg.run_dir("tech_news", SUN) / "a_linkedin.png"
    f.write_bytes(b"png-bytes")
    ref = storage.persist(f)
    assert ref == "s3://my-bucket/autopost/runs/2026-11-29/tech_news/a_linkedin.png"
    assert s3.uploads[0][2] == {"ContentType": "image/png"}
    assert not f.exists()  # keep_local_copy: false

    local = storage.fetch(ref)
    assert local.read_bytes() == b"png-bytes" and "cache" in local.parts
    storage.fetch(ref)
    assert s3.downloads == 1  # cached


def test_s3_keep_local_copy(cfg):
    use_s3(cfg, keep=True)
    f = cfg.run_dir("ai_hacks", SUN) / "b.html"
    f.write_text("<html>")
    Storage(cfg, s3_client=FakeS3()).persist(f)
    assert f.exists()


def test_ref_helpers():
    assert is_s3("s3://b/k") and not is_s3("/tmp/x") and not is_s3(None)
    assert split_s3("s3://bucket/a/b.png") == ("bucket", "a/b.png")
    with pytest.raises(ValueError):
        split_s3("s3://bucket-only")


def test_pipeline_with_s3_backend(cfg, monkeypatch):
    from autopost.llm import SearchHit
    from autopost.pipeline import run_pipeline
    from autopost.render import RenderResult
    from autopost.store import Store

    from .conftest import FakeLLM, make_post
    from .test_draft import URL, draft_dict

    use_s3(cfg)
    s3 = FakeS3()
    monkeypatch.setattr("autopost.pipeline.Storage", lambda c: Storage(c, s3_client=s3))
    cfg.research.rss_feeds = []
    llm = FakeLLM(structured=[
        {"candidates": [{"title": "N", "summary": "s", "why_it_matters": "w",
                         "sources": [{"title": "t", "url": URL, "published": None}],
                         "suggested_post_type": "deep_dive", "freshness_days": 1}]},
        draft_dict(make_post(), slug="s3_topic")], hits=[SearchHit(URL)])

    def fake_render(cfg_, llm_, draft, out_dir=None, **kw):
        png = Path(out_dir) / cfg_.image_name(draft.topic_slug)
        png.write_bytes(b"\x89PNG")
        html = Path(out_dir) / cfg_.html_name(draft.topic_slug)
        html.write_text("<html>")
        return RenderResult(png, html, [], [])

    monkeypatch.setattr("autopost.pipeline.render_image", fake_render)
    store = Store(cfg.db_path)
    did = run_pipeline(cfg, None, track="tech_news", dry_run=True, llm=llm, store=store)
    row = store.get_draft(did)
    assert row.image_path.startswith("s3://my-bucket/autopost/runs/")
    assert row.image_path.endswith("/tech_news/s3_topic_linkedin.png")
    keys = {k for _, k in s3.objects}
    assert any(k.endswith("/tech_news/research.json") for k in keys)
    assert any(k.endswith("/tech_news/draft.json") for k in keys)
    # the bot can still get the image back for Telegram / LinkedIn
    assert Storage(cfg, s3_client=s3).fetch(row.image_path).read_bytes() == b"\x89PNG"
