"""Enforce CLAUDE.md hard rules by scanning the source tree."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = [p for d in ("src", "scripts") for p in (ROOT / d).rglob("*.py")]
ALLOWED_CREATE_POST = {"src/autopost/bot.py", "scripts/smoke_post.py"}


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def test_create_post_only_called_from_approve_paths():
    offenders = []
    for p in CODE:
        for line in p.read_text(encoding="utf-8").splitlines():
            if re.search(r"\.create_post\(", line) and rel(p) not in ALLOWED_CREATE_POST:
                offenders.append(f"{rel(p)}: {line.strip()}")
    assert not offenders, offenders


def test_bot_calls_create_post_only_inside_publish():
    src = (ROOT / "src/autopost/bot.py").read_text(encoding="utf-8")
    assert src.count(".create_post(") == 1
    publish = src.split("def _publish", 1)[1].split("\ndef ", 1)[0].split("\nclass ", 1)[0]
    assert ".create_post(" in publish


def test_no_delete_code():
    for p in CODE:
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"\.delete\(|\"DELETE\"|'DELETE'|def delete", text), rel(p)


def test_no_secrets_in_repo_files():
    pattern = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}|AQ[A-Za-z0-9_-]{100,}")
    for p in ROOT.rglob("*"):
        if p.is_file() and ".venv" not in p.parts and "tests" not in p.parts \
                and p.suffix in {".py", ".md", ".yaml", ".yml", ".json", ".sh", ".toml"}:
            assert not pattern.search(p.read_text(encoding="utf-8", errors="ignore")), rel(p)
