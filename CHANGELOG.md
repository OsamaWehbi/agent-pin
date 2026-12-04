# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-04

### Added

- `agent-pin scan`: inventory of the MCP servers, agent skills and instruction files in a project, and with `--user`
  in the home folder, as a table, Markdown, JSON or a CycloneDX 1.6 BOM.
- MCP config readers for the JSON, JSON with comments and TOML formats agent tools use, with package and version
  detection for npx, uvx, pipx and docker, and package URLs in the BOM.
- Notes for unpinned packages, literal secrets in env, headers, arguments or URLs, and remote servers over plain http.
  Secret values are never written to reports or the lockfile.
- `agent-pin lock` and `agent-pin check`: approve the current setup in a lockfile, then list added, changed and
  removed components and exit 1 when anything differs.
- A GitHub Action that runs `agent-pin check`.

[Unreleased]: https://github.com/OsamaWehbi/agent-pin/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/OsamaWehbi/agent-pin/releases/tag/v0.1.0
