"""Pure validation of a post draft against content_rules.md / config.yaml `post:`.

Checks: length (target + hard limit), hook emoji on line 1, a question CTA, a share CTA,
7-8 hashtags alone on the last line, no markdown (**, # headings), every number backed by
a fact-check claim, quotes under 15 words, banned terms, fact-check URLs from research.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from autopost.config import PostCfg

_HASHTAG = re.compile(r"(?<!\S)#\w+")
_NUMBER = re.compile(r"(?<![\w.#])\d+(?:[,.]\d+)*")
_LIST_MARKER = re.compile(r"^\s*\d+[.)]\s")
_KEYCAP = "️⃣"
_QUOTE = re.compile(r"[\"“”]([^\"“”]{1,600})[\"“”]")
_SHARE = re.compile(r"\b(re-?post|re-?share|share)\b|♻", re.IGNORECASE)


@dataclass
class ValidationResult:
    char_count: int
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def is_emoji(ch: str) -> bool:
    if not ch:
        return False
    cp = ord(ch)
    return (
        0x1F000 <= cp <= 0x1FAFF
        or 0x2600 <= cp <= 0x27BF
        or 0x2B00 <= cp <= 0x2BFF
        or 0x2190 <= cp <= 0x21FF
        or 0x2300 <= cp <= 0x23FF
        or cp in (0x00A9, 0x00AE, 0x203C, 0x2049, 0x2122, 0x2139, 0x3030, 0x303D)
        or unicodedata.category(ch) == "So"
    )


def _lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.strip()]


def _norm_num(s: str) -> str:
    return s.replace(",", "")


def numbers_in(text: str) -> list[str]:
    """Numbers that state facts (skips list markers, keycap emojis and hashtags)."""
    found: list[str] = []
    for line in text.splitlines():
        if _HASHTAG.sub("", line).strip() == "" and "#" in line:
            continue  # hashtag line
        body = _LIST_MARKER.sub("", line, count=1)
        body = _HASHTAG.sub(" ", body)
        for m in _NUMBER.finditer(body):
            if body[m.end() : m.end() + 2] == _KEYCAP or body[m.end() : m.end() + 1] == "⃣":
                continue
            found.append(_norm_num(m.group(0)))
    return found


def validate_post(
    text: str,
    fact_claims: list[str],
    cfg: PostCfg,
    *,
    fact_urls: list[str] | None = None,
    allowed_urls: set[str] | None = None,
) -> ValidationResult:
    n = len(text)
    res = ValidationResult(char_count=n)
    lines = _lines(text)
    if not lines:
        res.errors.append("Post is empty")
        return res

    # length
    if n > cfg.hard_limit:
        res.errors.append(f"{n} chars exceeds LinkedIn hard limit {cfg.hard_limit}")
    elif n < cfg.min_chars or n > cfg.max_chars:
        res.errors.append(f"{n} chars is outside the target {cfg.min_chars}-{cfg.max_chars}")

    # hook
    first = lines[0].lstrip()
    if not is_emoji(first[:1]):
        res.errors.append("First line must start with a hook emoji")

    # hashtags: last line only, 7-8 of them
    last = lines[-1].strip()
    tags_last = _HASHTAG.findall(last)
    if not tags_last or _HASHTAG.sub("", last).strip():
        res.errors.append("Last line must contain only hashtags")
    elif not cfg.hashtags_min <= len(tags_last) <= cfg.hashtags_max:
        res.errors.append(f"Use {cfg.hashtags_min}-{cfg.hashtags_max} hashtags on the last "
                          f"line (found {len(tags_last)})")
    elif len({t.lower() for t in tags_last}) != len(tags_last):
        res.errors.append("Duplicate hashtags on the last line")
    body_lines = lines[:-1]
    if any(_HASHTAG.search(ln) for ln in body_lines):
        res.warnings.append("Hashtags found outside the last line")

    # CTAs (look at the closing part of the body)
    tail = body_lines[-6:]
    if not any("?" in ln for ln in tail):
        res.errors.append("Missing a question CTA near the end (a line with '?')")
    if not any(_SHARE.search(ln) for ln in tail):
        res.errors.append("Missing a share/repost CTA near the end (e.g. '♻️ Repost ...')")

    # markdown
    if "**" in text or "__" in text:
        res.errors.append("No markdown bold (** or __) - LinkedIn shows it literally")
    if any(re.match(r"^\s*#{1,6}\s", ln) for ln in lines):
        res.errors.append("No markdown headings ('# ...')")

    # numbers must be fact-checked
    claims = " ".join(_norm_num(c) for c in fact_claims)
    missing = sorted({num for num in numbers_in(text) if num not in claims})
    if missing:
        res.errors.append("Numbers without a fact-check claim: " + ", ".join(missing))

    # quotes
    for m in _QUOTE.finditer(text):
        words = len(m.group(1).split())
        if words > cfg.max_quote_words:
            res.errors.append(f"Quote too long ({words} words, max {cfg.max_quote_words}): "
                              f"\"{m.group(1)[:40]}...\"")

    # banned terms
    lower = text.lower()
    for term in cfg.banned_terms:
        if term and term.lower() in lower:
            res.errors.append(f"Banned term present: {term}")

    # fact-check URLs must come from this run's research
    if allowed_urls is not None and fact_urls is not None:
        norm = {u.rstrip("/").lower() for u in allowed_urls}
        bad = [u for u in fact_urls if u.rstrip("/").lower() not in norm]
        if bad:
            res.errors.append("Fact-check URLs not found in research: " + ", ".join(bad))
    return res
