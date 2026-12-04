"""Render an inventory as a table, Markdown, JSON or a CycloneDX 1.6 BOM, and a lockfile diff as text."""

from __future__ import annotations

import json
import uuid
from typing import Any

from agent_pin import __version__
from agent_pin.inventory import Component, Inventory
from agent_pin.lock import Change

KIND_LABEL = {"mcp-server": "MCP server", "skill": "Skill", "instructions": "Instructions"}


def _what(c: Component) -> str:
    if c.kind == "mcp-server":
        d = c.detail
        pkg = d.get("package", {})
        if d.get("transport") == "http":
            return d.get("url", "")
        if pkg.get("ecosystem") in ("npm", "pypi", "docker") and pkg.get("name"):
            sep = ":" if pkg["ecosystem"] == "docker" and not pkg.get("pinned") else "@"
            return f"{pkg['ecosystem']}:{pkg['name']}" + (f"{sep}{pkg['version']}" if pkg.get("version") else "")
        return " ".join([d.get("command", ""), *d.get("args", [])])[:60]
    if c.kind == "skill":
        return f"{c.detail.get('files', 0)} file(s)"
    return f"{c.detail.get('bytes', 0)} bytes"


def _cell(text: str, markdown: bool) -> str:
    text = text.replace("\n", " ")
    return text.replace("|", "\\|").replace("`", "'") if markdown else text


def table(inv: Inventory, markdown: bool = False) -> str:
    headers = ["Kind", "Name", "Scope", "Where", "Runs / size", "Notes"]
    rows = [
        [KIND_LABEL[c.kind], c.name, c.scope, c.location, _what(c), "; ".join(c.notes) or "-"] for c in inv.components
    ]
    rows = [[_cell(x, markdown) for x in r] for r in rows]
    if markdown:
        lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
        lines += ["| " + " | ".join(r) + " |" for r in rows]
    else:
        widths = [max([len(h)] + [len(r[i]) for r in rows]) for i, h in enumerate(headers)]
        widths[-1] = len(headers[-1])
        fmt = "  ".join(f"{{:<{w}}}" for w in widths)
        lines = [fmt.format(*headers), fmt.format(*("-" * w for w in widths))] + [fmt.format(*r) for r in rows]
        lines = [line.rstrip() for line in lines]
    counts = {k: sum(c.kind == k for c in inv.components) for k in KIND_LABEL}
    noted = sum(bool(c.notes) for c in inv.components)
    lines += [
        "",
        f"{counts['mcp-server']} MCP server(s), {counts['skill']} skill(s), {counts['instructions']} instruction "
        f"file(s). {noted} with notes.",
    ]
    lines += [f"error: {e}" for e in inv.errors]
    return "\n".join(lines)


def as_json(inv: Inventory) -> str:
    return json.dumps(
        {
            "generator": f"agent-pin {__version__}",
            "components": [c.to_dict() for c in inv.components],
            "errors": inv.errors,
        },
        indent=2,
    )


def _props(pairs: dict[str, Any]) -> list[dict[str, str]]:
    return [{"name": f"agent-pin:{k}", "value": str(v)} for k, v in pairs.items() if v not in ("", None, [], {})]


def cyclonedx(inv: Inventory) -> str:
    """A CycloneDX 1.6 BOM. The serial number is derived from the content, so the same setup gives the same file."""
    components, services = [], []
    for c in inv.components:
        notes = {"note": "; ".join(c.notes)} if c.notes else {}
        if c.kind == "mcp-server" and c.detail.get("transport") == "http":
            services.append(
                {
                    "bom-ref": c.id,
                    "name": c.name,
                    "endpoints": [c.detail.get("url", "")],
                    "properties": _props({"kind": c.kind, "scope": c.scope, "location": c.location, **notes}),
                }
            )
            continue
        comp: dict[str, Any] = {
            "bom-ref": c.id,
            "type": "application" if c.kind == "mcp-server" else "file",
            "name": c.name,
            "hashes": [{"alg": "SHA-256", "content": c.digest.split(":", 1)[1]}],
        }
        if c.kind == "mcp-server":
            pkg = c.detail.get("package", {})
            if pkg.get("version"):
                comp["version"] = pkg["version"]
            if pkg.get("purl"):
                comp["purl"] = pkg["purl"]
            comp["description"] = " ".join([c.detail.get("command", ""), *c.detail.get("args", [])])
        elif c.detail.get("description"):
            comp["description"] = c.detail["description"]
        comp["properties"] = _props({"kind": c.kind, "scope": c.scope, "location": c.location, **notes})
        components.append(comp)
    body = {"components": components, "services": services}
    serial = uuid.uuid5(uuid.NAMESPACE_URL, "agent-pin:" + json.dumps(body, sort_keys=True))
    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        "metadata": {"tools": {"components": [{"type": "application", "name": "agent-pin", "version": __version__}]}},
        **{k: v for k, v in body.items() if v},
    }
    return json.dumps(bom, indent=2)


def changes(items: list[Change]) -> str:
    if not items:
        return "No changes: the agent setup matches the lockfile."
    lines = []
    for ch in items:
        extra = f" ({', '.join(ch.fields)})" if ch.fields else ""
        lines.append(f"{ch.status:<8} {KIND_LABEL.get(ch.kind, ch.kind):<12} {ch.id}{extra}")
    counts = {s: sum(c.status == s for c in items) for s in ("added", "changed", "removed")}
    lines += ["", f"{counts['added']} added, {counts['changed']} changed, {counts['removed']} removed."]
    lines.append("Review the changes, then run `agent-pin lock` to approve them.")
    return "\n".join(lines)
