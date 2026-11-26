"""PostToolUse hook for Edit / Write / MultiEdit: run ruff on the Python file just edited.

Exit 2 shows ruff's findings to Claude so it fixes them right away; exit 0 when clean,
when the file isn't Python, or when ruff isn't installed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_ruff(project: Path) -> str | None:
    for candidate in (project / ".venv" / "Scripts" / "ruff.exe",
                      project / ".venv" / "bin" / "ruff"):
        if candidate.exists():
            return str(candidate)
    return shutil.which("ruff")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    file_path = (payload.get("tool_input") or {}).get("file_path") or ""
    if not file_path.endswith(".py") or not Path(file_path).exists():
        return 0
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".")
    ruff = find_ruff(project)
    if not ruff:
        return 0
    proc = subprocess.run([ruff, "check", "--quiet", file_path], cwd=project,
                          capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        print(f"ruff found issues in {file_path}:\n{proc.stdout}{proc.stderr}",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
