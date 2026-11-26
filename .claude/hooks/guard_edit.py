"""PreToolUse hook for Edit / Write / MultiEdit: keep secrets and forbidden code out.

Exit 2 blocks the edit and shows the reason to Claude. Exit 0 allows it.
Blocks:
  - writing anything that looks like a live secret into any file except .env
    (Anthropic key, LinkedIn token/secret, Telegram bot token, AWS access key)
  - adding a create_post(...) call outside src/autopost/bot.py and scripts/smoke_post.py
  - adding delete code (def delete..., HTTP DELETE, .delete(...)) under src/ or scripts/
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import PurePath

SECRETS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), "an Anthropic API key"),
    (re.compile(r"\bAQ[A-Za-z0-9_-]{100,}"), "a LinkedIn access token"),
    (re.compile(r"WPL_AP\d\.[A-Za-z0-9.=+/_-]{10,}"), "a LinkedIn client secret"),
    (re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}\b"), "a Telegram bot token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS access key"),
]
CREATE_POST_ALLOWED = {"src/autopost/bot.py", "scripts/smoke_post.py"}
DELETE_CODE = re.compile(r"\bdef\s+delete\w*\s*\(|[\"']DELETE[\"']|\.delete\s*\(")


def new_text(tool_input: dict) -> str:
    parts = [tool_input.get("content") or "", tool_input.get("new_string") or ""]
    for edit in tool_input.get("edits") or []:
        parts.append(edit.get("new_string") or "")
    return "\n".join(parts)


def rel_posix(path: str) -> str:
    p = PurePath(path.replace("\\", "/")).as_posix()
    for marker in ("/src/", "/scripts/", "/tests/"):
        if marker in p:
            return p[p.index(marker) + 1:]
    return p.lstrip("./")


def check(file_path: str, text: str) -> str | None:
    name = PurePath(file_path.replace("\\", "/")).name
    if name != ".env":
        for pattern, what in SECRETS:
            if pattern.search(text):
                return (f"This edit would write {what} into {name}. Secrets live only in "
                        ".env (local) or SSM /autopost/* (AWS).")
    rel = rel_posix(file_path)
    if rel.endswith(".py") and not rel.startswith("tests/"):
        if ".create_post(" in text and rel not in CREATE_POST_ALLOWED:
            return ("create_post may only be called from the Approve path in "
                    "src/autopost/bot.py (and the manual scripts/smoke_post.py).")
        if rel.startswith(("src/", "scripts/")) and DELETE_CODE.search(text):
            return "No delete code: this project never deletes LinkedIn posts (CLAUDE.md)."
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    tool_input = payload.get("tool_input") or {}
    reason = check(tool_input.get("file_path") or "", new_text(tool_input))
    if reason:
        print(f"Blocked by .claude/hooks/guard_edit.py: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
