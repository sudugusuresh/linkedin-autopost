"""Escape post commentary for LinkedIn's Little Text Format.

Per learn.microsoft.com/linkedin/.../little-text-format (checked 2026-11-26):
every reserved character must be backslash-escaped to be plain text, even when it
is not part of an element:  | { } @ [ ] ( ) < > # \\ * _ ~

Hashtags stay live: a ``#word`` that starts a token is emitted as-is (HashtagElement).
A tag containing ``_`` cannot be a bare HashtagElement, so it is emitted with the
HashtagTemplate ``{hashtag|\\#|tag\\_name}``.
"""

from __future__ import annotations

import re

RESERVED = set("|{}@[]()<>#\\*_~")

# '#' at the start of the text or after whitespace, followed by a word.
_HASHTAG = re.compile(r"(?<!\S)#(\w+)")


def escape_plain(text: str) -> str:
    """Escape every reserved character (no hashtag handling)."""
    return "".join("\\" + ch if ch in RESERVED else ch for ch in text)


def _hashtag(tag: str) -> str:
    if "_" in tag:
        return "{hashtag|\\#|" + escape_plain(tag) + "}"
    return "#" + tag


def to_little(text: str) -> str:
    """Convert plain post text to Little Text Format, keeping hashtags clickable."""
    out: list[str] = []
    pos = 0
    for m in _HASHTAG.finditer(text):
        out.append(escape_plain(text[pos : m.start()]))
        out.append(_hashtag(m.group(1)))
        pos = m.end()
    out.append(escape_plain(text[pos:]))
    return "".join(out)
