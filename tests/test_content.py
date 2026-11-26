import pytest

from autopost.content import (
    load_instructions,
    load_library_section,
    numbered_sections,
    parse_library,
)

LIB = """# Library

## 1. News
Intro line.
### A. Live feeds
- [Feed One](https://one.example/river) — headlines
### B. Briefs
- [Brief](https://two.example/brief-nov-18) — Model ML raised $250M
## 2. Hacks
- [Tips](https://tips.example/x)
## LinkedIn post angles
- not a numbered section [x](https://ignored.example)
"""


def test_numbered_sections_stop_at_any_h2():
    secs = numbered_sections(LIB)
    assert set(secs) == {1, 2}
    assert "ignored.example" not in secs[2][1]


def test_parse_library_groups_and_notes():
    lib = parse_library(LIB)
    s1 = lib[1]
    assert s1.title == "News" and s1.intro == "Intro line."
    assert [(link.group, link.url) for link in s1.links] == [
        ("A. Live feeds", "https://one.example/river"),
        ("B. Briefs", "https://two.example/brief-nov-18")]
    assert s1.links[1].note == "Model ML raised $250M"
    prompt = s1.as_prompt()
    assert "A. Live feeds:" in prompt and "https://one.example/river" in prompt


def test_real_library_has_three_track_sections(cfg):
    for key, track in cfg.tracks.items():
        section = load_library_section(cfg, track.library_section)
        assert section.links, key
    assert "techmeme.com" in load_library_section(cfg, 1).as_prompt()
    assert "jeffsu.org" in load_library_section(cfg, 2).as_prompt()
    assert "upwork.com" in load_library_section(cfg, 3).as_prompt()


def test_real_instructions_sections(cfg):
    text = load_instructions(cfg)
    assert "## 1. Author profile" in text and "## 3. Post writing rules" in text
    assert "## 10. Reference" in text
    assert "## 5. Publishing workflow" not in text  # Chrome steps are not for the API flow
    img = load_instructions(cfg, cfg.content.image_sections)
    assert "#f4f5f8" in img and "## 3." not in img


def test_missing_section_raises(cfg):
    with pytest.raises(ValueError):
        load_instructions(cfg, [99])
