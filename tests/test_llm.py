from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel

from autopost.llm import LLM, LLMRefusal, strict_json_schema


class Inner(BaseModel):
    a: str
    b: int | None = None


class Outer(BaseModel):
    items: list[Inner]
    note: str = "x"


def test_strict_schema_closes_objects_and_requires_all():
    s = strict_json_schema(Outer)
    assert s["additionalProperties"] is False
    assert set(s["required"]) == {"items", "note"}
    inner = s["$defs"]["Inner"]
    assert inner["additionalProperties"] is False and set(inner["required"]) == {"a", "b"}
    assert "default" not in str(s)


def test_strict_schema_keeps_fields_named_title_and_default():
    """Regression: the live run lost Candidate.title / Source.title."""
    from autopost.draft import Draft
    from autopost.research import ResearchOut

    class Odd(BaseModel):
        title: str
        default: int = 3

    s = strict_json_schema(Odd)
    assert set(s["properties"]) == {"title", "default"}
    assert set(s["required"]) == {"title", "default"}
    assert "title" not in s  # metadata title still stripped

    r = strict_json_schema(ResearchOut)
    assert "title" in r["$defs"]["Candidate"]["properties"]
    assert "title" in r["$defs"]["Candidate"]["required"]
    assert "title" in r["$defs"]["Source"]["required"]
    d = strict_json_schema(Draft)
    assert "title" in d["$defs"]["ImageBlock"]["required"]


def msg(text="", stop="end_turn", content=None):
    return NS(stop_reason=stop, stop_details=NS(category="cyber"),
              content=content if content is not None else [NS(type="text", text=text)])


class Stream:
    def __init__(self, m):
        self.m = m

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.m


class FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.kwargs = []

    def stream(self, **kwargs):
        self.kwargs.append(kwargs)
        return Stream(self.replies.pop(0))


def fake_client(replies):
    plain, beta = FakeMessages(replies), FakeMessages(replies)
    return NS(messages=plain, beta=NS(messages=beta)), plain, beta


def test_structured_uses_fallback_and_effort_on_draft_model(cfg):
    client, plain, beta = fake_client([msg('{"items": [{"a": "x", "b": null}], "note": "n"}')])
    out = LLM(cfg, client=client).structured(Outer, system="s", user="u")
    assert out.items[0].a == "x"
    kw = beta.kwargs[0]
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"]["effort"] == "high"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert "temperature" not in kw and "thinking" not in kw


def test_cheap_model_has_no_fallback(cfg):
    client, plain, beta = fake_client([msg('{"items": [], "note": "n"}')])
    LLM(cfg, client=client).structured(Outer, system="s", user="u", model="claude-haiku-5-5")
    assert plain.kwargs and not beta.kwargs
    assert "fallbacks" not in plain.kwargs[0]


def test_web_research_handles_pause_turn_and_collects_hits(cfg):
    hit = NS(url="https://a.example/x", title="A", page_age="2 days")
    fetched = NS(type="web_fetch_tool_result", content=NS(
        url="https://c.example/blog", content=NS(title="Blog index")))
    first = msg(stop="pause_turn", content=[NS(type="web_search_tool_result", content=[hit]),
                                            fetched])
    second = msg(content=[NS(type="text", text="notes", citations=[
        NS(url="https://b.example/y", title="B")])])
    client, plain, beta = fake_client([first, second])
    res = LLM(cfg, client=client).web_research(system="s", user="u")
    assert res.text == "notes"
    assert [h.url for h in res.hits] == ["https://a.example/x", "https://c.example/blog",
                                         "https://b.example/y"]
    search, fetch = beta.kwargs[0]["tools"]
    assert search["type"] == "web_search_20260209" and search["name"] == "web_search"
    assert fetch["type"] == "web_fetch_20260209" and fetch["name"] == "web_fetch"
    assert beta.kwargs[1]["messages"][-1]["role"] == "assistant"


def test_refusal_raises(cfg):
    client, *_ = fake_client([msg(stop="refusal")])
    with pytest.raises(LLMRefusal):
        LLM(cfg, client=client).structured(Outer, system="s", user="u")
