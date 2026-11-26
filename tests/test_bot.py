import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import pytest

import autopost.bot as botmod
from autopost.bot import REAUTH, ApprovalBot, meta_text, token_warning
from autopost.linkedin_api import TokenExpired
from autopost.store import Store

from .test_draft import draft_dict

NOW = datetime(2026, 11, 26, tzinfo=UTC)


class FakeMessage:
    def __init__(self):
        self.replies = []

    async def reply_text(self, text, **kw):
        self.replies.append(text)


@pytest.fixture
def bot(cfg, tmp_path):
    store = Store(tmp_path / "db.sqlite")
    did = store.add_draft(run_id=None, draft=draft_dict("Hello #AI", claims=["c"]),
                          image_path=None, html_path=None, visibility="CONNECTIONS",
                          char_count=9)
    b = ApprovalBot(cfg, store)
    return b, did


def test_token_warning():
    assert "No LinkedIn token" in token_warning(None, NOW, 7)
    assert "EXPIRED" in token_warning(NOW - timedelta(days=1), NOW, 7)
    assert "expires in 3 day" in token_warning(NOW + timedelta(days=3, hours=1), NOW, 7)
    assert token_warning(NOW + timedelta(days=30), NOW, 7) is None


def test_meta_text_lists_fact_check(bot):
    b, did = bot
    text = meta_text(b.store.get_draft(did))
    assert f"Draft #{did}" in text and "c" in text and "Fact-check" in text


def test_only_configured_chat(bot):
    b, _ = bot
    assert b._mine(NS(effective_chat=NS(id=42)))
    assert not b._mine(NS(effective_chat=NS(id=999)))


def test_approve_publishes_once(bot, monkeypatch):
    b, did = bot
    calls = []
    monkeypatch.setattr(botmod, "_publish",
                        lambda cfg, row, vis: calls.append(vis) or "urn:li:share:9")
    msg = FakeMessage()
    asyncio.run(b._approve(msg, did, "CONNECTIONS"))
    asyncio.run(b._approve(msg, did, "CONNECTIONS"))
    assert calls == ["CONNECTIONS"]
    row = b.store.get_draft(did)
    assert row.status == "posted" and row.posted_urn == "urn:li:share:9"
    assert any("linkedin.com/feed/update/urn:li:share:9" in r for r in msg.replies)
    assert "not posting" in msg.replies[-1]


def test_approve_token_expired(bot, monkeypatch):
    b, did = bot

    def boom(*a):
        raise TokenExpired("401")

    monkeypatch.setattr(botmod, "_publish", boom)
    msg = FakeMessage()
    asyncio.run(b._approve(msg, did, "PUBLIC"))
    assert b.store.get_draft(did).status == "failed"
    assert msg.replies[-1] == REAUTH


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))


def add_planned(b, publish_at):
    return b.store.add_draft(run_id=None, draft=draft_dict("Sunday news #AI", claims=["c"]),
                             image_path=None, html_path=None, visibility="CONNECTIONS",
                             char_count=9, track="tech_news", publish_at=publish_at)


def test_publish_later_only_for_future_slot(bot):
    b, _ = bot
    future = add_planned(b, (datetime.now(UTC) + timedelta(hours=2)).isoformat())
    past = add_planned(b, (datetime.now(UTC) - timedelta(minutes=5)).isoformat())
    assert b.publish_later(b.store.get_draft(future)) is not None
    assert b.publish_later(b.store.get_draft(past)) is None
    assert "Planned slot" in meta_text(b.store.get_draft(future), b.cfg)


def test_schedule_then_publish_when_due(bot, monkeypatch):
    b, _ = bot
    slot = datetime.now(UTC) + timedelta(hours=2)
    did = add_planned(b, slot.isoformat())
    calls = []
    monkeypatch.setattr(botmod, "_publish",
                        lambda cfg, row, vis: calls.append((row.id, vis)) or "urn:li:share:77")
    msg = FakeMessage()
    asyncio.run(b._schedule(msg, did, "PUBLIC", slot))
    assert b.store.get_draft(did).status == "scheduled" and "Scheduled" in msg.replies[-1]

    fake = FakeBot()
    assert asyncio.run(b.publish_due(fake, now=slot - timedelta(minutes=1))) == 0
    assert calls == []
    assert asyncio.run(b.publish_due(fake, now=slot)) == 1
    assert asyncio.run(b.publish_due(fake, now=slot + timedelta(minutes=5))) == 0  # once only
    assert calls == [(did, "PUBLIC")]
    row = b.store.get_draft(did)
    assert row.status == "posted" and row.posted_urn == "urn:li:share:77"
    assert any("urn:li:share:77" in text and chat == 42 for chat, text in fake.sent)


def test_cancelled_schedule_never_publishes(bot, monkeypatch):
    b, _ = bot
    slot = datetime.now(UTC) + timedelta(hours=1)
    did = add_planned(b, slot.isoformat())
    asyncio.run(b._schedule(FakeMessage(), did, "CONNECTIONS", slot))
    b.store.reject(did)
    monkeypatch.setattr(botmod, "_publish", lambda *a: pytest.fail("must not publish"))
    assert asyncio.run(b.publish_due(FakeBot(), now=slot + timedelta(hours=1))) == 0


def test_draft_args_pick_track(bot, monkeypatch):
    b, _ = bot
    assert b.parse_draft_args(["ai_hacks", "prompt", "tips"]) == ("ai_hacks", "prompt tips")
    monkeypatch.setattr("autopost.schedule.track_for_now", lambda cfg: None)
    assert b.parse_draft_args(["just", "a", "topic"]) == (None, "just a topic")


def test_edit_flow_revalidates(bot):
    b, did = bot
    sent = []

    async def fake_preview(bot_, chat_id, row, cfg=None):
        sent.append(row)

    botmod_send = botmod.send_preview
    botmod.send_preview = fake_preview
    try:
        msg = FakeMessage()
        msg.text = "Totally new text"
        update = NS(effective_message=msg, effective_chat=NS(id=42))
        ctx = NS(chat_data={"editing": did}, bot=None)
        asyncio.run(b.on_text(update, ctx))
    finally:
        botmod.send_preview = botmod_send
    row = b.store.get_draft(did)
    assert row.post_text == "Totally new text"
    assert row.issues["validation_errors"]  # too short etc. is reported, not blocked
    assert sent and "editing" not in ctx.chat_data
