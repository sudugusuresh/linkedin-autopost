from __future__ import annotations

from collections import deque
from typing import Any

import pytest

from autopost.config import AppConfig, load
from autopost.llm import LLMResult, SearchHit


class FakeStore:
    def __init__(self, values: dict[str, str] | None = None):
        self.values = dict(values or {})

    def get(self, key):
        return self.values.get(key)

    def get_many(self, keys):
        return {k: self.values.get(k) for k in keys}

    def put(self, key, value):
        self.values[key] = value


SECRETS = {
    "anthropic_api_key": "sk-ant-test-0000000000",
    "linkedin_client_id": "cid",
    "linkedin_client_secret": "csecret",
    "linkedin_access_token": "AQ-test-token-1234567890",
    "linkedin_token_expires_at": "2027-01-25T08:00:00+00:00",
    "linkedin_person_urn": "urn:li:person:abc123",
    "telegram_bot_token": "123:telegram-test",
    "telegram_chat_id": "42",
}


@pytest.fixture
def fake_store() -> FakeStore:
    return FakeStore(SECRETS)


@pytest.fixture
def cfg(tmp_path, monkeypatch, fake_store) -> AppConfig:
    monkeypatch.delenv("AUTOPOST_ENV", raising=False)
    c = load(store=fake_store)
    c.data_dir = str(tmp_path / "data")
    # The owner's POST_INSTRUCTIONS.md and link library are private (not in git); tests use
    # generic copies with the same section format.
    c.content.instructions_file = "tests/fixtures/POST_INSTRUCTIONS.md"
    c.content.library_file = "tests/fixtures/link_library.md"
    return c


class FakeLLM:
    """Stands in for autopost.llm.LLM: returns queued structured outputs."""

    def __init__(self, structured: list[Any] | None = None, notes: str = "notes",
                 hits: list[SearchHit] | None = None):
        self.queue = deque(structured or [])
        self.calls: list[dict] = []
        self.notes = notes
        self.hits = hits or []

    def structured(self, model_cls, **kwargs):
        self.calls.append({"model_cls": model_cls, **kwargs})
        item = self.queue.popleft()
        return item if isinstance(item, model_cls) else model_cls.model_validate(item)

    def web_research(self, **kwargs):
        self.calls.append({"web_research": True, **kwargs})
        return LLMResult(self.notes, None, list(self.hits))


def make_post(chars: int = 1300, numbers: str = "") -> str:
    """A post that satisfies every rule in content_rules.md / validate.py."""
    head = "🚀 Agents are moving from demos to production this month.\n\n"
    body = ("🔹 Teams wire tools, memory and evals together before they ship anything.\n"
            + (f"🔹 One report says {numbers} of teams now run agents weekly.\n" if numbers
               else ""))
    tail = ("\n💡 Start small, measure, then widen the blast radius.\n\n"
            "What is the first workflow you would hand to an agent?\n\n"
            "♻️ Repost if this helps someone on your team.\n\n"
            "#AI #Agents #LLM #Engineering #SoftwareArchitecture #DevOps #CloudComputing")
    filler_line = "✅ Keep humans in the loop for anything that touches customers.\n"
    text = head + body + tail
    while len(text) < chars:
        body += filler_line
        text = head + body + tail
    return text
