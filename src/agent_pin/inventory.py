"""Find everything that shapes what an agent can do in a project (and, if asked, in the user's home folder)."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_pin.mcp import Server, load_config, parse_server, server_tables

PROJECT_CONFIGS = [
    ".mcp.json",
    "mcp.json",
    ".cursor/mcp.json",
    ".vscode/mcp.json",
    ".gemini/settings.json",
    ".codex/config.toml",
    ".roo/mcp.json",
    ".kiro/settings/mcp.json",
    ".amazonq/mcp.json",
    ".zed/settings.json",
]
USER_CONFIGS = [
    ".cursor/mcp.json",
    ".codeium/windsurf/mcp_config.json",
    ".gemini/settings.json",
    ".codex/config.toml",
    ".kiro/settings/mcp.json",
    ".aws/amazonq/mcp.json",
    ".config/zed/settings.json",
]
INSTRUCTION_NAMES = {
    "agents.md",
    "agent.md",
    ".cursorrules",
    ".windsurfrules",
    ".clinerules",
    "gemini.md",
    ".goosehints",
}
INSTRUCTION_FILES = [".github/copilot-instructions.md", ".junie/guidelines.md"]
INSTRUCTION_DIRS = [
    ".cursor/rules",
    ".windsurf/rules",
    ".clinerules",
    ".roo/rules",
    ".github/instructions",
    ".github/prompts",
    ".continue/rules",
    ".amazonq/rules",
    ".kiro/steering",
]
USER_INSTRUCTIONS = [".gemini/GEMINI.md", ".codex/AGENTS.md"]
USER_SKILL_DIRS = [".agents/skills", ".codex/skills", ".gemini/skills"]
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", "dist", "build", ".mypy_cache"}
MAX_HASH = 50 * 1024 * 1024


@dataclass
class Component:
    kind: str  # mcp-server, skill, instructions
    name: str
    scope: str  # project or user
    location: str
    digest: str
    detail: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"{self.kind}:{self.scope}:{self.location}" + (f"#{self.name}" if self.kind == "mcp-server" else "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "scope": self.scope,
            "location": self.location,
            "digest": self.digest,
            "detail": self.detail,
            "notes": self.notes,
        }


@dataclass
class Inventory:
    components: list[Component]
    errors: list[str] = field(default_factory=list)

    def by_id(self) -> dict[str, Component]:
        return {c.id: c for c in self.components}


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def tree_digest(root: Path) -> tuple[str, int]:
    """Digest of a folder: every file's relative path and content, in a fixed order. Links are recorded, not followed."""
    h = hashlib.sha256()
    count = 0
    for path in sorted(_walk(root), key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            h.update(f"L {rel} -> {os.readlink(path)}\n".encode())
        elif path.stat().st_size > MAX_HASH:
            h.update(f"F {rel} size={path.stat().st_size}\n".encode())
        else:
            h.update(f"F {rel} {hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
        count += 1
    return "sha256:" + h.hexdigest(), count


def _walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not Path(dirpath, d).is_symlink())
        for name in filenames:
            yield Path(dirpath, name)
        for name in os.listdir(dirpath):
            p = Path(dirpath, name)
            if p.is_dir() and p.is_symlink():
                yield p


def display(path: Path, root: Path | None, home: Path | None) -> str:
    """Paths relative to the project, or under ~ for the home folder, so reports never carry personal paths."""
    for base, prefix in ((root, ""), (home, "~/")):
        if base is None:
            continue
        try:
            rel = path.resolve().relative_to(base.resolve()).as_posix()
        except ValueError:
            continue
        return prefix + rel if prefix else rel
    return path.name


def front_matter(text: str) -> dict[str, str]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*(\n|$)", text, re.S)
    out = {}
    if m:
        for line in m.group(1).splitlines():
            key, sep, value = line.partition(":")
            if sep and not line.startswith((" ", "\t")):
                out[key.strip()] = value.strip().strip("'\"")
    return out


def mcp_components(path: Path, shown: str, scope: str) -> tuple[list[Component], list[str]]:
    try:
        config = load_config(path.read_text(encoding="utf-8-sig"), path.name)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return [], [f"{shown}: could not read MCP config ({exc})"]
    out = []
    for name, raw in sorted(server_tables(config).items()):
        server: Server = parse_server(str(name), raw, shown)
        detail = server.fingerprint() | {
            "package": {
                "ecosystem": server.package.ecosystem,
                "name": server.package.name,
                "version": server.package.version,
                "pinned": server.package.pinned,
                "purl": server.package.purl,
            }
        }
        out.append(
            Component("mcp-server", str(name), scope, shown, sha256_json(server.fingerprint()), detail, server.notes)
        )
    return out, []


def skill_component(skill_md: Path, shown: str, scope: str) -> Component:
    root = skill_md.parent
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    fm = front_matter(text)
    digest, count = tree_digest(root)
    scripts = sorted(
        p.relative_to(root).as_posix()
        for p in _walk(root)
        if p.is_file() and p.suffix.lower() in (".py", ".sh", ".js", ".ts", ".ps1", ".bash", ".rb", ".mjs", ".cjs")
    )
    notes = [f"runs code: {len(scripts)} script(s)"] if scripts else []
    if "allowed-tools" in fm or "allowed_tools" in fm:
        notes.append("grants tools: " + (fm.get("allowed-tools") or fm.get("allowed_tools") or "")[:80])
    detail = {"description": fm.get("description", "")[:200], "files": count, "scripts": scripts[:20]}
    return Component("skill", fm.get("name") or root.name, scope, shown, digest, detail, notes)


def file_component(path: Path, shown: str, scope: str) -> Component:
    data = path.read_bytes()
    return Component("instructions", path.name, scope, shown, sha256_bytes(data), {"bytes": len(data)})


def _is_instruction(rel: str, extra: list[str]) -> bool:
    low = rel.lower()
    name = low.rsplit("/", 1)[-1]
    if name in INSTRUCTION_NAMES or low in INSTRUCTION_FILES:
        return True
    if any(low.startswith(d + "/") for d in INSTRUCTION_DIRS) and name.endswith((".md", ".mdc", ".txt")):
        return True
    if re.match(r"^\.roo/rules-[^/]+/", low):
        return True
    return any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(name, pat) for pat in extra)


def scan_project(root: Path, extra_configs: list[str], extra_instructions: list[str], home: Path | None) -> Inventory:
    comps: list[Component] = []
    errors: list[str] = []
    seen: set[Path] = set()
    for rel in [*PROJECT_CONFIGS, *extra_configs]:
        path = root / rel
        if path.is_file() and path.resolve() not in seen:
            seen.add(path.resolve())
            found, errs = mcp_components(path, display(path, root, home), "project")
            comps += found
            errors += errs
    files = sorted(p for p in _walk(root) if not p.is_symlink() and p.is_file())
    skill_roots = {p.parent for p in files if p.name == "SKILL.md"}
    for path in files:
        rel = path.relative_to(root).as_posix()
        if path.name == "SKILL.md":
            comps.append(skill_component(path, display(path.parent, root, home), "project"))
        elif _is_instruction(rel, extra_instructions) and not skill_roots.intersection(path.parents):
            comps.append(file_component(path, rel, "project"))
    return Inventory(comps, errors)


def user_config_paths(home: Path) -> list[Path]:
    paths = [home / rel for rel in USER_CONFIGS]
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        paths.append(appdata / "Code" / "User" / "mcp.json")
    elif sys.platform == "darwin":
        paths.append(home / "Library" / "Application Support" / "Code" / "User" / "mcp.json")
    else:
        paths.append(home / ".config" / "Code" / "User" / "mcp.json")
    return paths


def scan_user(home: Path, extra_configs: list[Path], extra_skill_dirs: list[Path]) -> Inventory:
    comps: list[Component] = []
    errors: list[str] = []
    for path in [*user_config_paths(home), *extra_configs]:
        if path.is_file():
            found, errs = mcp_components(path, display(path, None, home), "user")
            comps += found
            errors += errs
    for rel in USER_INSTRUCTIONS:
        path = home / rel
        if path.is_file():
            comps.append(file_component(path, "~/" + rel, "user"))
    for base in [*(home / d for d in USER_SKILL_DIRS), *extra_skill_dirs]:
        if not base.is_dir():
            continue
        for skill_md in sorted(base.glob("*/SKILL.md")):
            comps.append(skill_component(skill_md, display(skill_md.parent, None, home), "user"))
    return Inventory(comps, errors)


def scan(
    root: Path,
    *,
    user: bool = False,
    home: Path | None = None,
    configs: list[str] | None = None,
    instructions: list[str] | None = None,
    user_configs: list[Path] | None = None,
    skill_dirs: list[Path] | None = None,
) -> Inventory:
    home = home or Path.home()
    inv = scan_project(root, configs or [], instructions or [], home if user else None)
    if user:
        more = scan_user(home, user_configs or [], skill_dirs or [])
        inv.components += more.components
        inv.errors += more.errors
    order = {"mcp-server": 0, "skill": 1, "instructions": 2}
    inv.components.sort(key=lambda c: (c.scope != "project", order[c.kind], c.location, c.name))
    return inv
