# Contributing to OpenTunnel

Thank you for your interest in contributing to OpenTunnel! OpenTunnel is a security-minded, modular open-source desktop application for managing and exposing local Model Context Protocol (MCP) servers.

---

## 1. Development Environment Setup

### Prerequisites

- Windows 11 (current target platform)
- Python 3.12+
- Git

### Setup

```powershell
git clone https://github.com/<owner>/OpenTunnel.git
cd OpenTunnel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

---

## 2. Coding & Architectural Standards

- **Strict Type Hints:** All source code under `src/opentunnel/` must pass `mypy` in strict mode (`python_version = "3.12"`).
- **Formatting & Linting:** All code must pass `ruff check .` and `ruff format --check .` (line length 100, target Python 3.12).
- **Real Implementations Only:** Never commit fake statuses, simulated MCP responses, or mocked integration tests. Integration tests must launch real MCP servers and communicate using the official MCP Python SDK.
- **Responsive GUI:** Never block the Qt main thread with network I/O, subprocess waits, or long-running coroutines. Dispatch asynchronous work via `AsyncRuntimeBridge` and update widgets via Qt signals.
- **Security First:**
  - Never use `shell=True` for subprocesses.
  - Never bind the HTTP gateway to `0.0.0.0` or external interfaces.
  - Never store plaintext tokens, passwords, or secrets in `config.json`, backups, logs, or repository files.
  - Never weaken or disable security checks or test assertions to make CI pass.
- **Minimal Dependencies:** Justify any new dependency in your pull request description and verify wheel compatibility across Python 3.12+.

---

## 3. Running Tests & Checks

Before opening a pull request, run all checks locally:

```powershell
ruff check .
ruff format --check .
mypy
pytest -v
```

To verify headless GUI behavior matching GitHub Actions CI:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
pytest -v
```

Test layout:
- `tests/unit/` — Isolated unit tests for configuration, credentials, authentication, permissions, session registry, proxy logic, and connection tracking.
- `tests/integration/` — End-to-end tests launching real stdio MCP servers and real Streamable HTTP MCP clients.
- `tests/security/` — Security regressions covering env allowlisting, secret redaction, external bind refusal, Host/Origin/CORS hardening, and streamed body limits.
- `tests/gui/` — PySide6 GUI tests using `pytest-qt`.

---

## 4. Pull Request Requirements

1. Keep pull requests focused on one logical change.
2. Add or update automated tests covering new behavior and edge cases.
3. Update documentation (`README.md`, `docs/ARCHITECTURE.md`, `SECURITY.md`, or `CHANGELOG.md`) when behavior or architecture changes.
4. Confirm `git diff` contains no secrets, local virtual environments, temporary artifacts, or unintended changes.
5. Ensure all GitHub Actions CI checks pass cleanly.

---

## 5. Reporting Issues

When opening an issue, please include:
- OpenTunnel version / commit hash
- OS and Python version (`python --version`)
- Exact reproduction steps and expected vs. actual behavior
- Redacted activity log excerpts (ensure no tokens or sensitive environment values are included)
