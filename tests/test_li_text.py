from autopost.li_text import escape_plain, to_little


def test_escapes_every_reserved_char():
    assert escape_plain("a|b{c}d@e[f]g(h)i<j>k#l\\m*n_o~p") == (
        "a\\|b\\{c\\}d\\@e\\[f\\]g\\(h\\)i\\<j\\>k\\#l\\\\m\\*n\\_o\\~p"
    )


def test_plain_text_unchanged():
    text = "🚀 Hello world, 42% faster! Isn't it great?\n\nYes."
    assert to_little(text) == text


def test_hashtags_stay_live():
    assert to_little("Tips #AI #CloudComputing") == "Tips #AI #CloudComputing"
    assert to_little("#AI first") == "#AI first"


def test_hash_not_a_hashtag_is_escaped():
    assert to_little("C# and issue#12 and # alone") == "C\\# and issue\\#12 and \\# alone"


def test_hashtag_with_underscore_uses_template():
    assert to_little("x #dev_ops") == "x {hashtag|\\#|dev\\_ops}"


def test_parentheses_and_mentions_escaped():
    assert to_little("Call me (maybe) @home") == "Call me \\(maybe\\) \\@home"
