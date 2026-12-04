"""Discovery, the lockfile, reports and the CLI."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from agent_pin import cli, lock, report
from agent_pin.inventory import scan

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "project"


@pytest.fixture
def project(tmp_path):
    dest = tmp_path / "project"
    shutil.copytree(EXAMPLE, dest)
    return dest


def kinds(inv):
    return sorted((c.kind, c.name) for c in inv.components)


def test_example_project(project):
    inv = scan(project)
    assert kinds(inv) == [
        ("instructions", "AGENTS.md"),
        ("instructions", "python.mdc"),
        ("mcp-server", "docs"),
        ("mcp-server", "fetch"),
        ("mcp-server", "github"),
        ("mcp-server", "metrics"),
        ("mcp-server", "postgres"),
        ("mcp-server", "time"),
        ("skill", "release-notes"),
    ]
    by_name = {c.name: c for c in inv.components}
    assert by_name["release-notes"].notes == ["runs code: 1 script(s)"]
    assert by_name["github"].notes == []
    assert "literal secret in env DATABASE_URL" in by_name["postgres"].notes
    assert "not-a-real-password" not in report.as_json(inv)
    assert not inv.errors


def test_skill_files_are_not_instructions(project):
    (project / ".agents" / "skills" / "release-notes" / "AGENTS.md").write_text("inside the skill", encoding="utf-8")
    inv = scan(project)
    assert sum(c.name == "AGENTS.md" for c in inv.components) == 1


def test_broken_config_is_reported(project):
    (project / ".cursor" / "mcp.json").write_text("{not json", encoding="utf-8")
    inv = scan(project)
    assert inv.errors and inv.errors[0].startswith(".cursor/mcp.json")


def test_user_scope_uses_tilde_paths(tmp_path, project):
    home = tmp_path / "home"
    (home / ".cursor").mkdir(parents=True)
    (home / ".cursor" / "mcp.json").write_text(
        json.dumps({"mcpServers": {"notes": {"command": "uvx", "args": ["notes==1.0"]}}}), encoding="utf-8"
    )
    skill = home / ".agents" / "skills" / "pdf"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: pdf\ndescription: PDFs.\n---\n", encoding="utf-8")
    (home / ".gemini").mkdir()
    (home / ".gemini" / "GEMINI.md").write_text("Be brief.", encoding="utf-8")
    inv = scan(project, user=True, home=home)
    user = {c.name: c for c in inv.components if c.scope == "user"}
    assert user["notes"].location == "~/.cursor/mcp.json"
    assert user["pdf"].location == "~/.agents/skills/pdf"
    assert user["GEMINI.md"].location == "~/.gemini/GEMINI.md"
    assert str(tmp_path) not in report.as_json(inv)
    assert not [c for c in scan(project, home=home).components if c.scope == "user"]


def test_lock_and_check(project, capsys):
    lockfile = project / "agent-pin.lock"
    assert cli.main(["lock", str(project)]) == 0
    assert cli.main(["check", str(project)]) == 0
    assert "No changes" in capsys.readouterr().out

    mcp = project / ".mcp.json"
    config = json.loads(mcp.read_text(encoding="utf-8"))
    config["mcpServers"]["github"]["args"][-1] = "@modelcontextprotocol/server-github@2025.9.1"
    config["mcpServers"]["new"] = {"command": "npx", "args": ["-y", "new-server"]}
    del config["mcpServers"]["fetch"]
    mcp.write_text(json.dumps(config), encoding="utf-8")
    (project / ".agents" / "skills" / "release-notes" / "scripts" / "collect.py").write_text(
        "print('changed')\n", encoding="utf-8"
    )

    assert cli.main(["check", str(project), "--format", "json"]) == 1
    changes = {(c["status"], c["name"]): c for c in json.loads(capsys.readouterr().out)}
    assert set(changes) == {("added", "new"), ("changed", "github"), ("changed", "release-notes"), ("removed", "fetch")}
    assert "args" in changes[("changed", "github")]["fields"]
    assert cli.main(["check", str(project)]) == 1
    assert "1 added, 2 changed, 1 removed." in capsys.readouterr().out
    assert lockfile.exists()


def test_lockfile_is_stable(project):
    a, b = project / "a.lock", project / "b.lock"
    lock.write(a, scan(project))
    lock.write(b, scan(project))
    assert a.read_bytes() == b.read_bytes()
    assert "\\" not in a.read_text(encoding="utf-8").replace("\\\\", "")


def test_check_errors(project, capsys):
    assert cli.main(["check", str(project)]) == 2
    (project / "agent-pin.lock").write_text('{"lockfile_version": 99}', encoding="utf-8")
    assert cli.main(["check", str(project)]) == 2
    assert cli.main(["scan", str(project / "missing")]) == 2


def test_cyclonedx(project):
    bom = json.loads(report.cyclonedx(scan(project)))
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.6"
    purls = {c.get("purl") for c in bom["components"]}
    assert "pkg:npm/%40modelcontextprotocol/server-github@2025.4.8" in purls
    assert {s["name"] for s in bom["services"]} == {"docs", "metrics"}
    assert all(len(h["content"]) == 64 for c in bom["components"] for h in c["hashes"])
    assert bom["serialNumber"] == json.loads(report.cyclonedx(scan(project)))["serialNumber"]


def test_scan_outputs(project, tmp_path, capsys):
    assert cli.main(["scan", str(project)]) == 0
    out = capsys.readouterr().out
    assert "6 MCP server(s), 1 skill(s), 2 instruction file(s)" in out
    assert cli.main(["scan", str(project), "--fail-on-notes"]) == 1
    capsys.readouterr()
    assert cli.main(["scan", str(project), "--format", "markdown"]) == 0
    assert "|---|" in capsys.readouterr().out
    target = tmp_path / "bom.json"
    assert cli.main(["scan", str(project), "--format", "cyclonedx", "-o", str(target)]) == 0
    assert json.loads(target.read_text(encoding="utf-8"))["bomFormat"] == "CycloneDX"


def test_sources_are_ascii():
    for path in [*ROOT.glob("src/**/*.py"), *ROOT.glob("tests/*.py"), *ROOT.glob("*.md")]:
        assert path.read_text(encoding="utf-8").isascii(), path
