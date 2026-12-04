"""The lockfile: an approved snapshot of the agent setup, and the difference between it and what is there now."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_pin import __version__
from agent_pin.inventory import Component, Inventory

LOCK_VERSION = 1


def snapshot(inv: Inventory) -> dict[str, Any]:
    return {
        "lockfile_version": LOCK_VERSION,
        "generator": f"agent-pin {__version__}",
        "components": {
            c.id: {"kind": c.kind, "name": c.name, "digest": c.digest, "detail": c.detail} for c in inv.components
        },
    }


def write(path: Path, inv: Inventory) -> None:
    path.write_text(json.dumps(snapshot(inv), indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def read(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("lockfile_version") != LOCK_VERSION:
        raise ValueError(f"{path} is not an agent-pin lockfile (version {LOCK_VERSION})")
    return data["components"]


@dataclass
class Change:
    status: str  # added, removed, changed
    id: str
    kind: str
    name: str
    fields: list[str] = field(default_factory=list)


def _changed_fields(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    keys = sorted(set(old) | set(new))
    out = [k for k in keys if old.get(k) != new.get(k)]
    return out or ["content"]


def diff(locked: dict[str, Any], inv: Inventory) -> list[Change]:
    current: dict[str, Component] = inv.by_id()
    out = []
    for cid, comp in current.items():
        if cid not in locked:
            out.append(Change("added", cid, comp.kind, comp.name))
        elif locked[cid]["digest"] != comp.digest:
            fields = _changed_fields(locked[cid].get("detail", {}), comp.detail)
            out.append(Change("changed", cid, comp.kind, comp.name, fields))
    for cid, entry in locked.items():
        if cid not in current:
            out.append(Change("removed", cid, entry.get("kind", ""), entry.get("name", "")))
    order = {"added": 0, "changed": 1, "removed": 2}
    return sorted(out, key=lambda c: (order[c.status], c.id))
