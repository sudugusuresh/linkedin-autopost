from autopost.config import PostCfg
from autopost.validate import is_emoji, numbers_in, validate_post

from .conftest import make_post

CFG = PostCfg(banned_terms=["Acme Secret"])


def test_valid_post_passes():
    text = make_post(1300)
    res = validate_post(text, [], CFG)
    assert res.ok, res.errors
    assert 1200 <= res.char_count <= 1800


def test_too_short_and_too_long():
    assert any("outside the target" in e for e in validate_post(make_post(400), [], CFG).errors)
    long = make_post(3100)
    assert any("hard limit" in e for e in validate_post(long, [], CFG).errors)


def test_hook_emoji_required():
    text = make_post().replace("🚀 ", "", 1)
    assert any("hook emoji" in e for e in validate_post(text, [], CFG).errors)


def test_hashtag_count_and_position():
    text = make_post().replace(" #CloudComputing", "").replace(" #DevOps", "")
    assert any("7-8 hashtags" in e for e in validate_post(text, [], CFG).errors)
    text2 = make_post() + "\nThanks!"
    assert any("only hashtags" in e for e in validate_post(text2, [], CFG).errors)


def test_ctas_required():
    no_q = make_post().replace("What is the first workflow you would hand to an agent?",
                               "Tell me the first workflow.")
    assert any("question CTA" in e for e in validate_post(no_q, [], CFG).errors)
    no_share = make_post().replace("♻️ Repost if this helps someone on your team.",
                                   "Thanks for reading.")
    assert any("share/repost" in e for e in validate_post(no_share, [], CFG).errors)


def test_no_markdown():
    text = make_post().replace("Start small", "**Start small**")
    assert any("markdown" in e for e in validate_post(text, [], CFG).errors)


def test_numbers_need_fact_check():
    text = make_post(1300, numbers="62%")
    res = validate_post(text, [], CFG)
    assert any("62" in e for e in res.errors)
    ok = validate_post(text, ["62% of teams run agents weekly (survey)"], CFG)
    assert ok.ok, ok.errors


def test_numbers_ignore_list_markers_keycaps_and_hashtags():
    text = "1. First\n2) Second\n1️⃣ third\nVersion #Web3 here\n#AI #Web3"
    assert numbers_in(text) == []
    assert numbers_in("We grew 1,200 users and 3.5x speed") == ["1200", "3.5"]


def test_long_quote_rejected():
    quote = '"' + " ".join(["word"] * 20) + '"'
    text = make_post().replace("Start small, measure", f"As they said {quote} measure")
    assert any("Quote too long" in e for e in validate_post(text, [], CFG).errors)


def test_banned_terms():
    text = make_post().replace("Start small", "Acme Secret says start small")
    assert any("Banned" in e for e in validate_post(text, [], CFG).errors)


def test_fact_urls_must_come_from_research():
    res = validate_post(make_post(), [], CFG, fact_urls=["https://made.up/x"],
                        allowed_urls={"https://real.example/a"})
    assert any("not found in research" in e for e in res.errors)


def test_is_emoji():
    assert is_emoji("🚀") and is_emoji("♻") and is_emoji("✅")
    assert not is_emoji("A") and not is_emoji("") and not is_emoji("1")
