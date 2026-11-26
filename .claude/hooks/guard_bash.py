"""PreToolUse hook for Bash / PowerShell: block commands that break the hard rules.

Exit 2 blocks the command and shows the reason to Claude. Exit 0 allows it.
Blocks:
  - publishing outside Telegram Approve: smoke_post.py without --check, raw HTTP calls to
    LinkedIn's API (anything except /v2/userinfo), and SQL that changes a draft's status
    (setting status='scheduled' would make the bot publish without approval)
  - deleting LinkedIn posts (any DELETE aimed at linkedin.com)
  - printing secrets: reading .env (not .env.example) with cat/type/Get-Content/...
"""

from __future__ import annotations

import json
import re
import sys

RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"smoke_post\.py(?![^\n;|&]*--check)"),
     "smoke_post.py publishes a real post. Only Suresh runs it by hand. Use --check for a "
     "read-only test."),
    (re.compile(r"api\.linkedin\.com/(?!v2/userinfo)", re.I),
     "Direct LinkedIn API calls are blocked. Publishing happens only via the Telegram "
     "Approve button (src/autopost/bot.py)."),
    (re.compile(r"linkedin\.com\S*.*\bDELETE\b|\bDELETE\b.*linkedin\.com", re.I),
     "Deleting LinkedIn posts is never allowed from this repo."),
    (re.compile(r"update\s+drafts\s+set\s+[^;]*\bstatus\b", re.I),
     "Changing a draft's status by SQL bypasses Telegram approval. Use the bot buttons."),
    (re.compile(r"(\bcat|\btype|\bmore|\bless|\bhead|\btail|Get-Content|\bgc)\s+[^|;&\n]*"
                r"(?<![\w.])\.env(?![\w.])", re.I),
     "Don't print .env: it holds live secrets. Use scripts/check_connections.py or "
     "`load()` with masked output instead."),
]


def check(command: str) -> str | None:
    for pattern, reason in RULES:
        if pattern.search(command):
            return reason
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    command = (payload.get("tool_input") or {}).get("command") or ""
    reason = check(command)
    if reason:
        print(f"Blocked by .claude/hooks/guard_bash.py: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
