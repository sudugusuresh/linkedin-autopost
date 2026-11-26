"""The Claude Code structure: hooks block what CLAUDE.md forbids, and everything is wired."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"


def run_hook(name: str, payload: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOKS / name)], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=30,
                          env={"CLAUDE_PROJECT_DIR": str(ROOT), "SYSTEMROOT": "C:\\Windows",
                               "PATH": ""})


def bash(cmd: str) -> int:
    return run_hook("guard_bash.py", {"tool_name": "Bash", "tool_input": {"command": cmd}})\
        .returncode


def edit(path: str, text: str) -> subprocess.CompletedProcess:
    return run_hook("guard_edit.py", {"tool_name": "Write",
                                      "tool_input": {"file_path": path, "content": text}})


# Fake secrets assembled at runtime so this file itself never contains one.
FAKE_ANTHROPIC = "sk-" + "ant-" + "api03-" + "x" * 40
FAKE_LINKEDIN = "AQ" + "V" * 120
FAKE_TELEGRAM = "9062715994" + ":AA" + "E" * 33


@pytest.mark.parametrize("cmd", [
    "python scripts/smoke_post.py",
    ".venv/Scripts/python.exe scripts/smoke_post.py && echo done",
    "curl -X POST https://api.linkedin.com/rest/posts -d @body.json",
    "curl -X DELETE 'https://api.linkedin.com/rest/posts/urn%3Ali%3Ashare%3A1'",
    "sqlite3 data/autopost.db \"UPDATE drafts SET status='scheduled' WHERE id=1\"",
    "cat .env",
    "Get-Content .env",
    "type .env | findstr KEY",
])
def test_guard_bash_blocks(cmd):
    assert bash(cmd) == 2


@pytest.mark.parametrize("cmd", [
    "python scripts/smoke_post.py --check",
    "python -m pytest -q",
    "cat .env.example",
    "python -m autopost.pipeline run --track ai_hacks --dry-run",
    "sqlite3 data/autopost.db \"SELECT id, status FROM drafts\"",
    "curl https://api.linkedin.com/v2/userinfo -H 'Authorization: Bearer x'",
    "ruff check .",
])
def test_guard_bash_allows(cmd):
    assert bash(cmd) == 0


def test_guard_bash_reason_reaches_claude():
    proc = run_hook("guard_bash.py", {"tool_input": {"command": "cat .env"}})
    assert proc.returncode == 2 and "guard_bash.py" in proc.stderr


@pytest.mark.parametrize("secret", [FAKE_ANTHROPIC, FAKE_LINKEDIN, FAKE_TELEGRAM,
                                    "WPL_AP1." + "abcDEF123456=="])
def test_guard_edit_blocks_secrets_outside_env(secret):
    assert edit(str(ROOT / ".env.example"), f"KEY={secret}\n").returncode == 2
    assert edit(str(ROOT / "config.yaml"), f"key: {secret}\n").returncode == 2
    assert edit(str(ROOT / ".env"), f"KEY={secret}\n").returncode == 0


def test_guard_edit_blocks_new_publish_paths_and_delete_code():
    call = "li." + "create_post(text, None, None, 'PUBLIC')"
    assert edit(str(ROOT / "src/autopost/pipeline.py"), call).returncode == 2
    assert edit(str(ROOT / "src/autopost/bot.py"), call).returncode == 0
    assert edit(str(ROOT / "tests/test_x.py"), call).returncode == 0
    delete_fn = "def " + "delete_post(urn):\n    pass\n"
    assert edit(str(ROOT / "src/autopost/linkedin_api.py"), delete_fn).returncode == 2
    assert edit(str(ROOT / "src/autopost/store.py"), "x = 1\n").returncode == 0


def test_guard_edit_handles_windows_paths_and_multiedit():
    payload = {"tool_name": "MultiEdit", "tool_input": {
        "file_path": "D:\\repo\\src\\autopost\\draft.py",
        "edits": [{"old_string": "a", "new_string": "b"},
                  {"old_string": "c", "new_string": "client." + "create_post(t, i, a, v)"}]}}
    assert run_hook("guard_edit.py", payload).returncode == 2


def test_lint_hook_reports_ruff_issues(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import os\n", encoding="utf-8")  # F401 unused import
    proc = run_hook("lint_after_edit.py", {"tool_input": {"file_path": str(bad)}})
    if "ruff found issues" not in proc.stderr and proc.returncode == 0:
        pytest.skip("ruff not available to the hook")
    assert proc.returncode == 2 and "F401" in proc.stderr
    good = tmp_path / "good.py"
    good.write_text("x = 1\n", encoding="utf-8")
    assert run_hook("lint_after_edit.py", {"tool_input": {"file_path": str(good)}})\
        .returncode == 0


def test_settings_wire_existing_hooks_and_deny_rules():
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for groups in settings["hooks"].values()
                for g in groups for h in g["hooks"]]
    for cmd in commands:
        script = re.search(r"\.claude/hooks/(\w+\.py)", cmd).group(1)
        assert (HOOKS / script).exists(), script
    matchers = {g["matcher"] for g in settings["hooks"]["PreToolUse"]}
    assert "Bash|PowerShell" in matchers and "Edit|Write|MultiEdit" in matchers
    deny = settings["permissions"]["deny"]
    assert "Read(./.env)" in deny and "mcp__autopost-db__write_query" in deny


def test_mcp_config_has_no_inline_secrets():
    text = (ROOT / ".mcp.json").read_text(encoding="utf-8")
    servers = json.loads(text)["mcpServers"]
    assert {"autopost-db", "github"} <= set(servers)
    assert "${GITHUB_PERSONAL_ACCESS_TOKEN}" in text
    assert not re.search(r"(ghp_|github_pat_)[A-Za-z0-9_]{20,}", text)


def test_claude_structure_present():
    expected = [
        "CLAUDE.md", "src/autopost/CLAUDE.md", "tests/CLAUDE.md", "deploy/CLAUDE.md",
        "docs/README.md", "docs/specs/product-spec.md", "docs/specs/architecture.md",
        "docs/adr/template.md", "docs/runbooks/operations.md",
        ".claude/settings.json", ".mcp.json",
    ]
    for rel in expected:
        assert (ROOT / rel).exists(), rel
    assert len(list((ROOT / "docs/adr").glob("0*.md"))) >= 6
    for folder, minimum in (("commands", 7), ("agents", 3)):
        files = list((ROOT / ".claude" / folder).glob("*.md"))
        assert len(files) >= minimum, folder
        for f in files:
            head = f.read_text(encoding="utf-8").split("---")[1]
            assert "description:" in head, f.name
            if folder == "agents":
                assert re.search(r"^name: [\w-]+$", head, re.M), f.name
    skills = list((ROOT / ".claude" / "skills").glob("*/SKILL.md"))
    assert len(skills) >= 4
    for s in skills:
        head = s.read_text(encoding="utf-8").split("---")[1]
        assert f"name: {s.parent.name}" in head and "description:" in head
