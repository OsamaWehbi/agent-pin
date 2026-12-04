# Security Policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's
[private vulnerability reporting](https://github.com/OsamaWehbi/agent-pin/security/advisories/new) on this repository.
You can expect an acknowledgement within 72 hours.

## What agent-pin does

- It reads config files, skill folders and instruction files. It never runs an MCP server, installs a package, executes
  a skill script or makes a network connection.
- Secret values are never stored. Reports and the lockfile keep the names of environment variables and headers, not
  their values, and arguments or URLs that look like credentials are replaced with `<redacted>`.
- Paths are shown relative to the project, or under `~` for the home folder, so reports and lockfiles do not reveal
  user names or folder layouts.
- Symbolic links are recorded with their targets and never followed.
- The home folder is only read with `--user`.

## Known limitations

- agent-pin records what is configured, not whether it is safe. Use a scanner such as an MCP or skill scanner for the
  content itself.
- A package pinned to an exact version can still change if the registry allows it; docker images are only treated as
  pinned with a `@sha256:` digest.
- Tools that keep MCP config somewhere agent-pin does not know can be added with `--config` or `--user-config`.

## Supported versions

Only the latest release receives security fixes during the 0.x series.
