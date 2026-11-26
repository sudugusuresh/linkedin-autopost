"""Read the two human-edited source files at run time.

- POST_INSTRUCTIONS.md: numbered "## N. Title" sections (profile, post types, writing
  rules, image rules, post log, reference posts ...). We pick sections by number.
- "AI & Tech Link Library.md": numbered "## N. Title" sections, one per track, each with
  markdown links "- [title](url) — note", optionally grouped under "### X. Sub" headings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from autopost.config import AppConfig

_SECTION = re.compile(r"^##\s+(\d+)\.\s+(.+?)\s*$", re.MULTILINE)
_ANY_H2 = re.compile(r"^##\s+", re.MULTILINE)
_SUB = re.compile(r"^###\s+(.+?)\s*$")
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)\s*(?:[—–-]\s*(.*))?")


def numbered_sections(markdown: str) -> dict[int, tuple[str, str]]:
    """{number: (title, body)} for every '## N. Title' section (body ends at next '## ')."""
    out: dict[int, tuple[str, str]] = {}
    for m in _SECTION.finditer(markdown):
        start = m.end()
        nxt = _ANY_H2.search(markdown, start)
        body = markdown[start : nxt.start() if nxt else len(markdown)]
        out[int(m.group(1))] = (m.group(2), body.strip())
    return out


def load_instructions(cfg: AppConfig, sections: list[int] | None = None) -> str:
    """Selected sections of POST_INSTRUCTIONS.md, in order, as one markdown string."""
    path = cfg.path(cfg.content.instructions_file)
    text = path.read_text(encoding="utf-8")
    found = numbered_sections(text)
    wanted = sections or cfg.content.instructions_sections
    missing = [n for n in wanted if n not in found]
    if missing:
        raise ValueError(f"{path.name} has no section(s) {missing}")
    parts = [f"## {n}. {found[n][0]}\n\n{found[n][1]}" for n in wanted]
    return f"# Author instructions (from {path.name})\n\n" + "\n\n---\n\n".join(parts)


@dataclass
class LibraryLink:
    title: str
    url: str
    note: str = ""
    group: str = ""


@dataclass
class LibrarySection:
    number: int
    title: str
    intro: str = ""
    links: list[LibraryLink] = field(default_factory=list)

    def as_prompt(self) -> str:
        lines = [f"Source library section {self.number}: {self.title}"]
        if self.intro:
            lines.append(self.intro)
        group = None
        for link in self.links:
            if link.group != group:
                group = link.group
                if group:
                    lines.append(f"\n{group}:")
            lines.append(f"- {link.title} | {link.url}" + (f" | {link.note}" if link.note else ""))
        return "\n".join(lines)


def parse_library(markdown: str) -> dict[int, LibrarySection]:
    out: dict[int, LibrarySection] = {}
    for number, (title, body) in numbered_sections(markdown).items():
        section = LibrarySection(number, title)
        group = ""
        intro: list[str] = []
        for line in body.splitlines():
            line = line.strip()
            if not line:
                continue
            if sub := _SUB.match(line):
                group = sub.group(1)
                continue
            if m := _LINK.search(line):
                section.links.append(LibraryLink(m.group(1).strip(), m.group(2).strip(),
                                                 (m.group(3) or "").strip(), group))
            elif not section.links and not group:
                intro.append(line)
        section.intro = " ".join(intro)
        out[number] = section
    return out


def load_library_section(cfg: AppConfig, number: int) -> LibrarySection:
    path = cfg.path(cfg.content.library_file)
    sections = parse_library(Path(path).read_text(encoding="utf-8"))
    if number not in sections:
        raise ValueError(f"{path.name} has no '## {number}.' section")
    if not sections[number].links:
        raise ValueError(f"{path.name} section {number} has no links")
    return sections[number]
