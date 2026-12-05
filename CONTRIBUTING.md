# Contributing to OpenTunnel

Thank you for your interest in contributing to **OpenTunnel**! OpenTunnel is an open-source desktop application (released under the [MIT Licence](LICENSE)) for managing local Model Context Protocol (MCP) servers and exposing them via an authenticated localhost Streamable HTTP gateway.

All participants are expected to follow our [Code of Conduct](CODE_OF_CONDUCT.md).

---

## 1. Getting Started

For complete prerequisites, repository layout, virtual environment setup, and test commands, see the [Development Guide](docs/DEVELOPMENT.md).

Clone the repository and set up a local development environment:

```powershell
git clone https://github.com/elliottweaks/OpenTunnel.git
cd OpenTunnel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

---

## 2. Reporting Bugs & Requesting Features

- **Bug reports:** Use the **Bug Report** issue form (`.github/ISSUE_TEMPLATE/bug_report.yml`) and include your OpenTunnel version or commit hash, Windows version, Python version, installation method, minimal reproduction steps, expected vs. actual behaviour, and redacted diagnostics.
- **Feature requests:** Use the **Feature Request** issue form (`.github/ISSUE_TEMPLATE/feature_request.yml`) to describe the problem, proposed solution, alternatives considered, and expected benefit.
- **Security vulnerabilities:** **Never** open a public issue or pull request for a security vulnerability. Follow the private reporting guidance in [SECURITY.md](SECURITY.md).
- **Never share secrets:** Contributors and reporters must never include bearer tokens (`ot_...`), API keys, upstream server `env_vars` values, private certificates, or personal `config.json` files in issues, pull requests, logs, or tests.

---

## 3. Coding, Testing & Quality Requirements

Before opening a pull request, ensure all checks pass cleanly:

```powershell
ruff check .
ruff format --check .
mypy
python -m pip check
pytest -v
```

Verify headless GUI tests matching CI:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
pytest tests/gui/ -v
```

Core standards (see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for full details):
- **Strict typing:** All code under `src/opentunnel/` must pass `mypy` in strict mode (`python_version = "3.12"`).
- **Formatting & linting:** All code must satisfy `ruff check .` and `ruff format --check .` (line length 100, target Python 3.12).
- **Genuine implementations and tests:** Do not commit mocked protocol behaviour as substitutes for real MCP integration tests or fake UI statuses.
- **Responsive desktop UI:** Keep network I/O and subprocess lifecycle work on `AsyncRuntimeBridge` and update Qt widgets via signals.
- **Minimal dependencies:** Justify any new dependency and confirm wheel compatibility across Python 3.12+.

---

## 4. Security-Sensitive Contributions

Changes touching authentication, Windows Credential Manager, localhost network policy, ASGI middleware, session ownership, subprocess launching, stderr runtime files, or configuration backups require extra care:

- Never use `shell=True` for subprocesses.
- Never allow binding to `0.0.0.0`, `::`, LAN, or public interfaces.
- Keep credential storage and Windows NTFS runtime ACL handling strictly fail-closed (no plaintext fallbacks).
- Keep all private MCP SDK attribute accesses isolated in `src/opentunnel/mcp/sdk_compat.py` with fail-closed checks and tests; do not loosen `mcp>=2.3.0,<2.4.0` without verifying full SDK compatibility.
- Preserve pure-ASGI middleware ordering and never weaken existing security checks or assertions to make tests pass.
- Include targeted unit and security regression tests for any security-relevant change.

---

## 5. Pull Request Workflow

1. Create a focused branch from `main` for one logical change.
2. Add or update automated tests and relevant documentation (`README.md`, `docs/`, `SECURITY.md`, or `CHANGELOG.md`).
3. Confirm `git diff` contains no secrets, local configs, virtual environments, or generated artifacts.
4. Complete the checklist in `.github/PULL_REQUEST_TEMPLATE.md` and ensure all CI checks pass.
