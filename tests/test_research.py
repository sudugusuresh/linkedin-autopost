import json
from datetime import UTC, datetime

import httpx
import pytest

from autopost.llm import SearchHit
from autopost.research import (
    ResearchOut,
    fetch_rss,
    ground,
    parse_feed,
    run_research,
)

from .conftest import FakeLLM

RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>New model</title><link>https://www.anthropic.com/news/new-model</link>
<pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>Old</title><link>https://www.anthropic.com/news/old</link>
<pubDate>Mon, 01 Jun 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Atom post</title><link rel="alternate" href="https://blog.example/a"/>
<updated>2026-11-25T08:00:00Z</updated></entry></feed>"""


def candidate(url: str, title: str = "T") -> dict:
    return {"title": title, "summary": "s", "why_it_matters": "w",
            "sources": [{"title": "src", "url": url, "published": "2026-11-24"}],
            "suggested_post_type": "deep_dive", "freshness_days": 2}


def test_parse_rss_and_atom():
    rss = parse_feed(RSS)
    assert [h.url for h in rss][0] == "https://www.anthropic.com/news/new-model"
    atom = parse_feed(ATOM)
    assert atom[0].url == "https://blog.example/a" and atom[0].title == "Atom post"


def test_parse_feed_rejects_entity_bombs():
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss>&a;</rss>'
    with pytest.raises(ValueError):  # defusedxml.EntitiesForbidden
        parse_feed(bomb)


def test_fetch_rss_filters_by_lookback():
    def handler(request):
        return httpx.Response(200, text=RSS)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    hits = fetch_rss(["https://feed"], 7, http=http, now=datetime(2026, 11, 26, tzinfo=UTC))
    assert [h.title for h in hits] == ["New model"]


def test_fetch_rss_survives_bad_feed():
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert fetch_rss(["https://feed"], 7, http=http) == []


def test_ground_drops_unseen_urls():
    out = ResearchOut.model_validate({"candidates": [
        candidate("https://real.example/a/", "keep"),
        candidate("https://invented.example/x", "drop"),
    ]})
    kept = ground(out, [SearchHit("https://real.example/a")], 8)
    assert [c.title for c in kept] == ["keep"]


def test_run_research_writes_json(cfg, tmp_path):
    hits = [SearchHit("https://www.anthropic.com/news/new-model", "New model")]
    llm = FakeLLM(structured=[{"candidates": [
        candidate("https://www.anthropic.com/news/new-model"),
        candidate("https://hallucinated.example/"),
    ]}], hits=hits)
    cfg.research.rss_feeds = []
    bundle = run_research(cfg, llm, ["old-topic"], "tech_news", topic_hint="agents",
                          out_dir=tmp_path,
                          rss_http=httpx.Client(transport=httpx.MockTransport(
                              lambda r: httpx.Response(200, text=RSS))))
    assert len(bundle.candidates) == 1
    saved = json.loads((tmp_path / "research.json").read_text(encoding="utf-8"))
    assert saved["candidates"][0]["sources"][0]["url"].endswith("new-model")
    gather = llm.calls[0]
    assert gather["web_research"] and "old-topic" in gather["user"] and "agents" in gather["user"]
    assert "https://www.anthropic.com/news/new-model" in llm.calls[1]["user"]


def test_run_research_fails_when_nothing_grounded(cfg, tmp_path):
    cfg.research.rss_feeds = []
    llm = FakeLLM(structured=[{"candidates": [candidate("https://nowhere.example/")]}])
    with pytest.raises(RuntimeError):
        run_research(cfg, llm, [], "tech_news", out_dir=tmp_path)
