import json

from autopost.draft import Draft, make_draft, slugify
from autopost.research import ResearchBundle

from .conftest import FakeLLM, make_post

URL = "https://www.anthropic.com/news/new-model"

BUNDLE = ResearchBundle.model_validate({
    "generated_at": "2026-11-26T08:00:00+05:30",
    "candidates": [{"title": "New model", "summary": "s", "why_it_matters": "w",
                    "sources": [{"title": "t", "url": URL, "published": "2026-11-24"}],
                    "suggested_post_type": "deep_dive", "freshness_days": 2}],
})


def draft_dict(text: str, claims: list[str] | None = None, slug="New Model Launch!") -> dict:
    return {
        "post_type": "deep_dive",
        "topic_slug": slug,
        "post_text": text,
        "fact_check": [{"claim": c, "source_url": URL} for c in (claims or [])],
        "image_brief": {"tag_line": "AI news", "headline": "Agents grow up",
                        "gradient_phrase": "grow up", "subtitle": "What changed",
                        "blocks": [{"icon": "⚡", "title": "Fast", "text": "Quicker"}],
                        "footer_cta": "Follow for more ⚡"},
        "alt_text": "Card about agents",
        "date_hook": None,
    }


def test_slugify():
    assert slugify("New Model Launch!") == "new_model_launch"
    assert slugify("!!!") == "post"


def test_valid_draft_first_try(cfg, tmp_path):
    llm = FakeLLM(structured=[draft_dict(make_post())])
    res = make_draft(cfg, llm, BUNDLE, ["old-topic"], out_dir=tmp_path)
    assert res.validation.ok and res.attempts == 1
    assert res.draft.topic_slug == "new_model_launch"
    saved = json.loads((tmp_path / "draft.json").read_text(encoding="utf-8"))
    assert saved["draft"]["post_type"] == "deep_dive" and saved["errors"] == []
    system = llm.calls[0]["system"]
    assert "Author instructions" in system and "Automation addendum" in system
    assert "Sample Author" in system  # POST_INSTRUCTIONS.md §1 is loaded (fixture)
    assert "old-topic" in llm.calls[0]["user"]


def test_repair_attempt_sends_errors_back(cfg, tmp_path):
    bad = draft_dict(make_post(1300, numbers="62%"))  # number without a claim
    good = draft_dict(make_post(1300, numbers="62%"), claims=["62% of teams run agents"])
    llm = FakeLLM(structured=[bad, good])
    res = make_draft(cfg, llm, BUNDLE, [], out_dir=tmp_path)
    assert res.attempts == 2 and res.validation.ok
    repair = llm.calls[1]
    assert "62" in repair["user"] and repair["history"][1]["role"] == "assistant"


def test_unfixable_draft_reports_errors(cfg, tmp_path):
    bad = draft_dict("too short")
    llm = FakeLLM(structured=[bad, bad])
    res = make_draft(cfg, llm, BUNDLE, [], out_dir=tmp_path)
    assert not res.validation.ok and res.attempts == 2


def test_fact_url_outside_research_is_an_error(cfg, tmp_path):
    d = draft_dict(make_post(), claims=["x"])
    d["fact_check"][0]["source_url"] = "https://invented.example"
    llm = FakeLLM(structured=[d, d])
    res = make_draft(cfg, llm, BUNDLE, [], out_dir=tmp_path)
    assert any("not found in research" in e for e in res.validation.errors)


def test_draft_schema_has_required_fields():
    fields = set(Draft.model_fields)
    assert {"post_type", "topic_slug", "post_text", "fact_check", "image_brief", "alt_text",
            "date_hook"} <= fields
