"""Parsing MCP server entries: packages, pinning, transports and secrets."""

from __future__ import annotations

import json

import pytest

from agent_pin.mcp import classify, load_config, parse_server, redact_args, server_tables, strip_jsonc


@pytest.mark.parametrize(
    ("command", "args", "ecosystem", "name", "version", "pinned"),
    [
        ("npx", ["-y", "@scope/server@1.2.3"], "npm", "@scope/server", "1.2.3", True),
        ("npx", ["-y", "@scope/server"], "npm", "@scope/server", "", False),
        ("npx", ["some-server@latest"], "npm", "some-server", "latest", False),
        ("npx", ["some-server@^1.2.0"], "npm", "some-server", "^1.2.0", False),
        ("npx.cmd", ["-y", "-p", "tool@2.0.0", "tool-mcp"], "npm", "tool", "2.0.0", True),
        ("pnpm", ["dlx", "tool@3.1.4"], "npm", "tool", "3.1.4", True),
        ("uvx", ["mcp-server-fetch"], "pypi", "mcp-server-fetch", "", False),
        ("uvx", ["mcp-server-time==2026.1.26"], "pypi", "mcp-server-time", "2026.1.26", True),
        ("uvx", ["--from", "pkg[extra]==1.0", "pkg-cli"], "pypi", "pkg", "1.0", True),
        ("uvx", ["pkg>=1.0"], "pypi", "pkg", "", False),
        ("pipx", ["run", "tool@0.4.1"], "pypi", "tool", "0.4.1", True),
        ("docker", ["run", "-i", "--rm", "-e", "X", "mcp/fs:1.0"], "docker", "mcp/fs", "1.0", False),
        (
            "docker",
            ["run", "-i", "ghcr.io/o/img@sha256:" + "a" * 64],
            "docker",
            "ghcr.io/o/img",
            "sha256:" + "a" * 64,
            True,
        ),
        ("docker", ["run", "localhost:5000/img"], "docker", "localhost:5000/img", "", False),
        ("node", ["server.js"], "local", "node", "", False),
        ("my-server", [], "unknown", "my-server", "", False),
    ],
)
def test_classify(command, args, ecosystem, name, version, pinned):
    pkg = classify(command, args)
    assert (pkg.ecosystem, pkg.name, pkg.version, pkg.pinned) == (ecosystem, name, version, pinned)


def test_purl():
    assert classify("npx", ["@scope/s@1.0.0"]).purl == "pkg:npm/%40scope/s@1.0.0"
    assert classify("uvx", ["Mcp_Tool==2.0"]).purl == "pkg:pypi/mcp_tool@2.0"
    assert classify("node", ["x.js"]).purl == ""


def test_redact_args():
    token = "ghp_" + "A1b2C3d4" * 4
    shown, notes = redact_args(["--api-key", "abc", "--token=xyz", token, "--verbose", "path"])
    assert shown == ["--api-key", "<redacted>", "--token=<redacted>", "<redacted>", "--verbose", "path"]
    assert notes
    assert redact_args(["--port", "8080"]) == (["--port", "8080"], [])


def test_secrets_never_reach_the_record():
    raw = {
        "command": "npx",
        "args": ["-y", "srv@1.0.0", "--password", "hunter2"],
        "env": {"API_KEY": "plain-value", "REGION": "eu-west-1", "TOKEN": "${env:TOKEN}"},
    }
    server = parse_server("s", raw, ".mcp.json")
    dumped = json.dumps(server.fingerprint())
    assert "hunter2" not in dumped and "plain-value" not in dumped
    assert "literal secret in env API_KEY" in server.notes
    assert not any("TOKEN" in n for n in server.notes)
    assert server.env == ["API_KEY", "REGION", "TOKEN"]


def test_remote_servers():
    plain = parse_server("m", {"url": "http://metrics.example.com/mcp"}, "x")
    assert plain.transport == "http" and "remote server over plain http" in plain.notes
    assert not parse_server("l", {"url": "http://localhost:3000/mcp"}, "x").notes
    query = parse_server("q", {"serverUrl": "https://h.example.com/mcp?api_key=abc"}, "x")
    assert "credential in the URL query string" in query.notes
    hdr = parse_server("h", {"url": "https://h.example.com", "headers": {"Authorization": "Bearer ${T}"}}, "x")
    assert hdr.notes == [] and hdr.headers == ["Authorization"]


def test_command_string_is_split():
    server = parse_server("s", {"command": "npx -y srv@1.2.3"}, "x")
    assert server.command == "npx" and server.package.pinned


def test_config_formats():
    jsonc = '{\n  // comment\n  "servers": {"a": {"command": "x", "args": ["http://u/v"],}, /* c */ },\n}'
    assert server_tables(load_config(jsonc, "mcp.json")) == {"a": {"command": "x", "args": ["http://u/v"]}}
    toml = '[mcp_servers.docs]\ncommand = "npx"\nargs = ["-y", "docs@1.0.0"]\n'
    assert "docs" in server_tables(load_config(toml, "config.toml"))
    assert server_tables({"mcp": {"servers": {"z": {}}}}) == {"z": {}}
    assert server_tables({"context_servers": {"y": {}}}) == {"y": {}}
    assert strip_jsonc('{"a": "// not a comment"}') == '{"a": "// not a comment"}'
    with pytest.raises(ValueError):
        load_config("[1, 2]", "mcp.json")
