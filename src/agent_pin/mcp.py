"""Read MCP server definitions from the config formats agent tools use, and describe what each server runs."""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from typing import Any

SECRET_NAME = re.compile(r"(key|token|secret|passw|pwd|auth|credential|cookie|session)", re.I)
SECRET_VALUE = re.compile(
    r"(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}"
    r"|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"
)
REFERENCE = re.compile(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*|\{\{[^}]+\}\}")
URL_CREDENTIAL = re.compile(r"://[^/\s:@]+:[^/\s@]+@")
NPM_RUNNERS = {"npx", "bunx", "pnpx"}
PY_RUNNERS = {"uvx", "pipx"}
EXACT_NPM = re.compile(r"^\d+\.\d+\.\d+([-+][0-9A-Za-z.-]+)?$")
EXACT_PY = re.compile(r"^\d+(\.\d+)*([abrc]+\d+|\.post\d+|\.dev\d+)?$")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")


@dataclass
class Package:
    ecosystem: str  # npm, pypi, docker, local, remote, unknown
    name: str = ""
    version: str = ""
    pinned: bool = False

    @property
    def purl(self) -> str:
        if self.ecosystem == "npm" and self.name:
            name = self.name.replace("@", "%40", 1) if self.name.startswith("@") else self.name
            return f"pkg:npm/{name}" + (f"@{self.version}" if self.version else "")
        if self.ecosystem == "pypi" and self.name:
            return f"pkg:pypi/{self.name.lower()}" + (f"@{self.version}" if self.version else "")
        if self.ecosystem == "docker" and self.name:
            return f"pkg:docker/{self.name}" + (f"@{self.version}" if self.version else "")
        return ""


@dataclass
class Server:
    name: str
    source: str
    transport: str  # stdio or http
    command: str = ""
    args: list[str] = field(default_factory=list)
    url: str = ""
    env: list[str] = field(default_factory=list)
    headers: list[str] = field(default_factory=list)
    package: Package = field(default_factory=lambda: Package("unknown"))
    notes: list[str] = field(default_factory=list)

    def fingerprint(self) -> dict[str, Any]:
        """What the lockfile records: everything that changes what runs, with secrets removed."""
        return {
            "transport": self.transport,
            "command": self.command,
            "args": self.args,
            "url": self.url,
            "env": sorted(self.env),
            "headers": sorted(self.headers),
        }


def strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments and trailing commas, as VS Code style config files allow."""
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        else:
            out.append(c)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def load_config(text: str, filename: str) -> dict[str, Any]:
    if filename.endswith(".toml"):
        return tomllib.loads(text)
    data = json.loads(strip_jsonc(text))
    if not isinstance(data, dict):
        raise ValueError("top level is not an object")
    return data


def server_tables(config: dict[str, Any]) -> dict[str, Any]:
    """Find the server table whichever key the tool uses: mcpServers, servers, mcp_servers or mcp.servers."""
    for key in ("mcpServers", "servers", "mcp_servers", "context_servers"):
        if isinstance(config.get(key), dict):
            return config[key]
    mcp = config.get("mcp")
    if isinstance(mcp, dict):
        return server_tables(mcp)
    return {}


def redact_args(args: list[str]) -> tuple[list[str], list[str]]:
    out, notes, hide_next = [], [], False
    for arg in args:
        if hide_next:
            out.append("<redacted>")
            notes.append("secret passed as a command-line argument")
            hide_next = False
            continue
        flag, eq, _ = arg.partition("=")
        if flag.startswith("-") and SECRET_NAME.search(flag):
            if eq:
                out.append(f"{flag}=<redacted>")
                notes.append("secret passed as a command-line argument")
            else:
                out.append(arg)
                hide_next = True
            continue
        if SECRET_VALUE.search(arg):
            out.append(SECRET_VALUE.sub("<redacted>", arg))
            notes.append("secret passed as a command-line argument")
            continue
        out.append(arg)
    return out, notes


def _literal_secrets(values: dict[str, Any], what: str) -> list[str]:
    notes = []
    for key, value in values.items():
        if not isinstance(value, str) or not value or REFERENCE.search(value):
            continue
        if SECRET_VALUE.search(value) or URL_CREDENTIAL.search(value) or SECRET_NAME.search(key):
            notes.append(f"literal secret in {what} {key}")
    return notes


def _npm(args: list[str]) -> Package:
    spec = ""
    rest = iter(args)
    for arg in rest:
        if arg in ("-p", "--package"):
            spec = next(rest, "")
            break
        if arg.startswith("--package="):
            spec = arg.split("=", 1)[1]
            break
        if arg in ("dlx", "exec"):
            continue
        if not arg.startswith("-"):
            spec = arg
            break
    if not spec:
        return Package("npm")
    at = spec.rfind("@")
    if at > 0:
        name, version = spec[:at], spec[at + 1 :]
    else:
        name, version = spec, ""
    return Package("npm", name, version, bool(EXACT_NPM.match(version)))


def _pypi(args: list[str]) -> Package:
    spec = ""
    rest = iter(args)
    for arg in rest:
        if arg == "--from":
            spec = next(rest, "")
            break
        if arg.startswith("--from="):
            spec = arg.split("=", 1)[1]
            break
        if arg == "run":
            continue
        if arg.startswith("-"):
            if arg in ("--python", "--with", "-p", "--index-url", "--spec"):
                next(rest, "")
            continue
        spec = arg
        break
    if not spec:
        return Package("pypi")
    if spec.startswith(("git+", "http://", "https://", ".", "/")):
        return Package("pypi", spec, "", False)
    m = re.match(r"^([A-Za-z0-9_.\-\[\]]+)\s*(?:(==|@)\s*([^\s,;]+)|([<>=!~].*))?$", spec)
    if not m:
        return Package("pypi", spec)
    name = re.sub(r"\[.*\]", "", m.group(1))
    version = m.group(3) or ""
    return Package("pypi", name, version, bool(version and EXACT_PY.match(version)))


def _docker(args: list[str]) -> Package:
    takes_value = {"-e", "--env", "-v", "--volume", "--name", "--network", "-p", "--publish", "-u", "--user", "-w"}
    rest = iter(args)
    for arg in rest:
        if arg in ("run", "container"):
            continue
        if arg in takes_value or arg in ("--env-file", "--mount", "--entrypoint", "--platform"):
            next(rest, "")
            continue
        if arg.startswith("-"):
            continue
        image = arg
        if "@sha256:" in image:
            name, digest = image.split("@", 1)
            return Package("docker", name, digest, True)
        last = image.rsplit("/", 1)[-1]
        if ":" in last:
            name, tag = image.rsplit(":", 1)
            return Package("docker", name, tag, False)
        return Package("docker", image, "", False)
    return Package("docker")


def classify(command: str, args: list[str]) -> Package:
    base = re.split(r"[\\/]", command)[-1].lower().removesuffix(".exe").removesuffix(".cmd")
    if base in NPM_RUNNERS or (base in ("pnpm", "yarn", "bun") and args[:1] in (["dlx"], ["x"])):
        return _npm(args[1:] if base in ("pnpm", "yarn", "bun") else args)
    if base in PY_RUNNERS:
        return _pypi(args)
    if base in ("docker", "podman"):
        return _docker(args)
    if base in ("node", "python", "python3", "deno", "bun", "uv", "go", "java", "dotnet") or "/" in command:
        return Package("local", command)
    return Package("unknown", command)


def parse_server(name: str, raw: Any, source: str) -> Server:
    if not isinstance(raw, dict):
        return Server(name, source, "unknown", notes=["entry is not an object"])
    env = raw.get("env") if isinstance(raw.get("env"), dict) else {}
    headers = raw.get("headers") if isinstance(raw.get("headers"), dict) else {}
    url = str(raw.get("url") or raw.get("serverUrl") or raw.get("httpUrl") or "")
    notes = _literal_secrets(env, "env") + _literal_secrets(headers, "header")
    if url:
        server = Server(
            name, source, "http", url=SECRET_VALUE.sub("<redacted>", url), env=list(env), headers=list(headers)
        )
        server.package = Package("remote", url.split("?", 1)[0])
        host = re.sub(r"^[a-z]+://", "", url).split("/", 1)[0].split("@")[-1]
        if url.startswith("http://") and not host.startswith(LOCAL_HOSTS):
            notes.append("remote server over plain http")
        if "?" in url and SECRET_NAME.search(url.split("?", 1)[1]):
            notes.append("credential in the URL query string")
    else:
        command = str(raw.get("command") or "")
        args = [str(a) for a in raw.get("args", []) if isinstance(a, str | int | float)]
        if not raw.get("args") and " " in command:
            command, *args = command.split()
        shown, arg_notes = redact_args(args)
        notes += arg_notes
        server = Server(name, source, "stdio", command=command, args=shown, env=list(env), headers=list(headers))
        server.package = classify(command, args)
        pkg = server.package
        if pkg.ecosystem in ("npm", "pypi", "docker") and not pkg.pinned:
            notes.append(
                f"{pkg.ecosystem} package not pinned to an exact version"
                + (" (uses latest)" if pkg.version in ("", "latest") else "")
            )
    if raw.get("disabled") is True:
        notes.append("disabled")
    server.notes = sorted(set(notes))
    return server
