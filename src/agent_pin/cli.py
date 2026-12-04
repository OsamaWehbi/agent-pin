"""Command line interface: agent-pin scan | lock | check."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from agent_pin import __version__, lock, report
from agent_pin.inventory import Inventory, scan

DEFAULT_LOCK = "agent-pin.lock"


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("path", nargs="?", type=Path, default=Path("."), help="project folder (default: .)")
    p.add_argument("--user", action="store_true", help="also include the agent setup in your home folder")
    p.add_argument("--config", action="append", default=[], metavar="REL", help="extra MCP config, relative to path")
    p.add_argument("--user-config", action="append", default=[], type=Path, metavar="FILE", help="extra MCP config")
    p.add_argument("--skills-dir", action="append", default=[], type=Path, metavar="DIR", help="extra skills folder")
    p.add_argument("--instructions", action="append", default=[], metavar="GLOB", help="extra instruction file names")
    p.add_argument("--home", type=Path, help=argparse.SUPPRESS)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="agent-pin", description="A lockfile for your AI agent setup.")
    ap.add_argument("--version", action="version", version=f"agent-pin {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scan", help="list MCP servers, skills and instruction files")
    _common(p)
    p.add_argument("--format", choices=["table", "markdown", "json", "cyclonedx"], default="table")
    p.add_argument("--output", "-o", type=Path, help="write to a file instead of standard output")
    p.add_argument("--fail-on-notes", action="store_true", help="exit 1 if any component has notes")

    p = sub.add_parser("lock", help="approve the current setup by writing the lockfile")
    _common(p)
    p.add_argument("--lockfile", type=Path, help=f"default: PATH/{DEFAULT_LOCK}")

    p = sub.add_parser("check", help="compare the current setup with the lockfile; exit 1 on any change")
    _common(p)
    p.add_argument("--lockfile", type=Path, help=f"default: PATH/{DEFAULT_LOCK}")
    p.add_argument("--format", choices=["text", "json"], default="text")
    return ap


def _scan(args: argparse.Namespace) -> Inventory:
    return scan(
        args.path,
        user=args.user,
        home=args.home,
        configs=args.config,
        instructions=args.instructions,
        user_configs=args.user_config,
        skill_dirs=args.skills_dir,
    )


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if not args.path.is_dir():
        print(f"error: {args.path} is not a folder", file=sys.stderr)
        return 2
    inv = _scan(args)
    if args.command == "scan":
        render = {"table": report.table, "json": report.as_json, "cyclonedx": report.cyclonedx}
        text = report.table(inv, markdown=True) if args.format == "markdown" else render[args.format](inv)
        if args.output:
            args.output.write_text(text + "\n", encoding="utf-8", newline="\n")
            print(f"Wrote {len(inv.components)} component(s) to {args.output}")
        else:
            print(text)
        return 1 if args.fail_on_notes and any(c.notes for c in inv.components) else 0
    lockfile = args.lockfile or args.path / DEFAULT_LOCK
    if args.command == "lock":
        lock.write(lockfile, inv)
        print(f"Locked {len(inv.components)} component(s) in {lockfile}")
        return 0
    try:
        locked = lock.read(lockfile)
    except FileNotFoundError:
        print(f"error: no lockfile at {lockfile}; run `agent-pin lock` first", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    changes = lock.diff(locked, inv)
    if args.format == "json":
        print(json.dumps([c.__dict__ for c in changes], indent=2))
    else:
        print(report.changes(changes))
    return 1 if changes else 0


if __name__ == "__main__":
    sys.exit(main())
