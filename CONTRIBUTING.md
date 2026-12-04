# Contributing to agent-pin

Contributions are welcome: support for more agent tools, better package detection, bug reports and documentation.

## Getting set up

```bash
git clone https://github.com/OsamaWehbi/agent-pin.git
cd agent-pin
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pre-commit install
```

## Before you open a pull request

```bash
ruff check .
ruff format --check .
pytest
```

CI runs the same checks on Python 3.11, 3.12 and 3.13 on Linux and on Windows, plus Bandit, pip-audit, Gitleaks and a
self-test of the GitHub Action.

## Adding an agent tool

1. Add its project and home folder config paths to `PROJECT_CONFIGS` and `USER_CONFIGS` in
   `src/agent_pin/inventory.py`, and its instruction files or skill folders if it has them.
2. If it uses a new key for the server table, add it to `server_tables` in `src/agent_pin/mcp.py`.
3. Add a test with a realistic config file.

## Guidelines

- Use conventional commit messages such as `feat`, `fix`, `docs`, `test` and `chore`.
- agent-pin must stay offline and must never run what it inventories.
- Never put real secrets in tests or examples; use values like `not-a-real-password`.
