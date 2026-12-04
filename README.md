# agent-pin

[![CI](https://github.com/OsamaWehbi/agent-pin/actions/workflows/ci.yml/badge.svg)](https://github.com/OsamaWehbi/agent-pin/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

A lockfile for your AI agent setup.

Coding agents now pick up MCP servers, skills and instruction files from the repository they work in. A one-line
change to `.mcp.json`, a new skill folder or an edited `AGENTS.md` changes what the agent can run and what it is told
to do, and it is easy to miss in review. agent-pin lists all of it, records an approved snapshot in `agent-pin.lock`,
and fails CI when anything changes without the lockfile being updated, the same way a package lockfile works for
dependencies.

- **One inventory** of MCP servers, agent skills and instruction files, for the project and, with `--user`, your home
  folder.
- **Knows what runs.** Reads npx, uvx, pipx and docker commands, finds the package and version, and notes servers
  that are not pinned to an exact version.
- **Catches leaks.** Notes literal secrets in env, headers, arguments and URLs, and never writes their values anywhere.
- **Drift detection.** `agent-pin check` lists added, changed and removed components and exits 1.
- **CycloneDX 1.6 BOM** with package URLs and hashes, for tools that already read SBOMs.
- **No dependencies**, no network access, and it never runs what it lists.

## Quick start

```bash
pip install git+https://github.com/OsamaWehbi/agent-pin.git
agent-pin scan                    # what is in this project
agent-pin lock                    # approve it: writes agent-pin.lock, commit this file
agent-pin check                   # later, or in CI: exit 1 if anything changed
```

`agent-pin scan examples/project` on the example project in this repository:

| Kind | Name | Scope | Where | Runs / size | Notes |
|---|---|---|---|---|---|
| MCP server | docs | project | .mcp.json | https://mcp.docs.example.com/mcp | - |
| MCP server | fetch | project | .mcp.json | pypi:mcp-server-fetch | pypi package not pinned to an exact version (uses latest) |
| MCP server | github | project | .mcp.json | npm:@modelcontextprotocol/server-github@2025.4.8 | - |
| MCP server | postgres | project | .mcp.json | docker:mcp/postgres:latest | docker package not pinned to an exact version (uses latest); literal secret in env DATABASE_URL |
| MCP server | metrics | project | .vscode/mcp.json | http://metrics.example.com/mcp | remote server over plain http |
| MCP server | time | project | .vscode/mcp.json | pypi:mcp-server-time@2026.1.26 | - |
| Skill | release-notes | project | .agents/skills/release-notes | 2 file(s) | runs code: 1 script(s) |
| Instructions | python.mdc | project | .cursor/rules/python.mdc | 110 bytes | - |
| Instructions | AGENTS.md | project | AGENTS.md | 141 bytes | - |

After someone bumps the GitHub server's version:

```
$ agent-pin check examples/project
changed  MCP server   mcp-server:project:.mcp.json#github (args, package)

0 added, 1 changed, 0 removed.
Review the changes, then run `agent-pin lock` to approve them.
```

## What it finds

| | Project | Home folder (`--user`) |
|---|---|---|
| MCP servers | `.mcp.json`, `mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`, `.gemini/settings.json`, `.codex/config.toml`, `.roo/mcp.json`, `.kiro/settings/mcp.json`, `.amazonq/mcp.json`, `.zed/settings.json` | Cursor, Windsurf, Gemini CLI, Codex, Kiro, Amazon Q, Zed and VS Code user config |
| Skills | every folder with a `SKILL.md` | `~/.agents/skills`, `~/.codex/skills`, `~/.gemini/skills` |
| Instruction files | `AGENTS.md`, `GEMINI.md`, `.cursorrules`, `.windsurfrules`, `.clinerules`, `.github/copilot-instructions.md`, and rule folders such as `.cursor/rules` and `.github/instructions` | `~/.gemini/GEMINI.md`, `~/.codex/AGENTS.md` |

Other tools: add config files with `--config REL` (project) or `--user-config FILE`, skill folders with
`--skills-dir`, and instruction file names or globs with `--instructions`.

## What the lockfile records

For each MCP server: transport, command, arguments, URL and the *names* of its environment variables and headers. For
skills: a hash over every file. For instruction files: a hash of the file. Values of secrets are never stored, so the
lockfile is safe to commit, and paths are relative to the project (or `~`), so it is the same on every machine.

## Outputs

```bash
agent-pin scan --format json
agent-pin scan --format markdown          # for pull request comments
agent-pin scan --format cyclonedx -o agent-bom.json
agent-pin scan --fail-on-notes            # exit 1 if any component has a note
agent-pin check --format json
```

## GitHub Action

```yaml
- uses: actions/checkout@v7
- uses: OsamaWehbi/agent-pin@v0.1.0
  with:
    path: .                       # optional
    lockfile: agent-pin.lock      # optional
```

The job fails when the agent setup no longer matches the committed lockfile.

## Related

agent-pin records *what* is configured. To check whether an MCP server or a skill is safe, use a content scanner such
as [mcp-vet](https://github.com/OsamaWehbi/mcp-vet) or [skill-vet](https://github.com/OsamaWehbi/skill-vet).

## Development

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check . && pytest
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
