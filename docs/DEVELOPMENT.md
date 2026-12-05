# OpenTunnel Development Guide

This guide covers setting up a local development environment, running tests and static checks, and following OpenTunnel's security and architecture standards.

---

## 1. Prerequisites

- Windows 11
- Python `3.12` or later (`3.12`–`3.15`)
- Git

---

## 2. Repository Structure

```text
OpenTunnel/
├── .github/workflows/ci.yml      # Windows CI matrix (Python 3.12–3.15)
├── docs/                         # Architecture, installation, development guides, screenshots
├── examples/
│   └── example_mcp_server.py     # Genuine stdio MCP server (official MCP Python SDK)
├── src/opentunnel/
│   ├── application/              # AppState, observers, AsyncRuntimeBridge
│   ├── configuration/            # Settings schemas, validation, atomic JSON storage & backups
│   ├── core/                     # ServerManager, HealthMonitor, ConnectionManager, runtime models
│   ├── gateway/                  # GatewayServer, routes, pure-ASGI middleware, SessionRegistry
│   ├── gui/                      # PySide6 MainWindow, section pages, theme, icons, widgets/
│   ├── logging/                  # Secret-redacted ActivityLogStore
│   ├── mcp/                      # Stdio client, transports, discovery, McpProxy, sdk_compat
│   ├── security/                 # KeyringCredentialStore, TokenAuthenticator, network permissions
│   └── main.py                   # Desktop entry point
├── tests/
│   ├── unit/                     # Isolated unit tests (config, auth, ACLs, SDK compat, proxy, SSE)
│   ├── integration/              # Real stdio MCP server & Streamable HTTP gateway tests
│   ├── security/                 # Subprocess isolation, Host/Origin/CORS, framing, secret redaction
│   └── gui/                      # PySide6 pytest-qt GUI lifecycle and monitoring tests
└── pyproject.toml                # Package metadata, dependencies, Ruff, Mypy, pytest config
```

---

## 3. Development Environment Setup

Clone the repository, create an isolated local virtual environment inside it, and install OpenTunnel in editable mode with development dependencies:

```powershell
git clone https://github.com/elliottweaks/OpenTunnel.git
cd OpenTunnel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Launch the desktop application from your checkout:

```powershell
python -m opentunnel
```

---

## 4. Running Tests & Quality Checks

Run the complete test suite:

```powershell
pytest -v
```

Run individual test categories:

```powershell
pytest tests/unit/ -v
pytest tests/integration/ -v
pytest tests/security/ -v
pytest tests/gui/ -v
```

Run GUI tests headlessly using offscreen Qt (matching GitHub Actions CI):

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
pytest tests/gui/ -v
```

Run Ruff lint, Ruff format check, strict Mypy, and dependency consistency checks:

```powershell
ruff check .
ruff format --check .
mypy
python -m pip check
```

To auto-format code with Ruff:

```powershell
ruff format .
```

---

## 5. Test Organisation & Testing Rules

- **Unit tests (`tests/unit/`):** Fast, isolated tests covering configuration validation/storage/size bounds, backup env-value exclusion, keyring error paths, token hashing/rotation, loopback permissions, session registry capacity/expiry, connection/SSE stream tracking, Windows runtime stderr ACLs, and `sdk_compat` contract enforcement.
- **Integration tests (`tests/integration/`):** Launch the real `examples/example_mcp_server.py` stdio subprocess and connect genuine official MCP Python SDK `streamable_http_client` + `ClientSession` clients over loopback HTTP. Never replace integration tests with mocked HTTP or mocked MCP protocol responses.
- **Security tests (`tests/security/`):** Verify parent environment isolation, secret redaction, external bind refusal, Host/Origin/CORS enforcement, streaming chunked body-size limits, header log truncation/coalescing, and Uvicorn/`h11` + ASGI request-smuggling defense.
- **GUI tests (`tests/gui/`):** Drive real `MainWindow` widgets via `pytest-qt`, using `InMemoryCredentialStore` so tests never mutate the developer's real Windows Credential Manager entries.

---

## 6. Security-Sensitive Development Guidelines

When modifying OpenTunnel, preserve these invariants:

1. **No shell interpolation:** Never pass `shell=True` to subprocesses; validate executable and working-directory paths first.
2. **Localhost-only policy:** Never bind the gateway to `0.0.0.0`, `::`, or LAN interfaces.
3. **Fail-closed credentials & ACLs:** Never fall back to plaintext token files when OS keyring is unavailable, and never silently continue when Windows NTFS ACL protection on `%LOCALAPPDATA%\OpenTunnel\runtime\` fails.
4. **Isolate MCP SDK private internals:** All private `mcp` attribute access (`_connection`, `_server_instances`, `_session_owners`) must stay isolated inside `src/opentunnel/mcp/sdk_compat.py` with explicit fail-closed checks and tests in `tests/unit/test_sdk_compat.py`. Update `pyproject.toml`'s `mcp>=2.3.0,<2.4.0` bound only after verifying a newer SDK release end-to-end.
5. **Preserve pure-ASGI middleware:** Never replace raw ASGI middleware in `src/opentunnel/gateway/middleware.py` with Starlette `BaseHTTPMiddleware`, which breaks unbuffered SSE streaming and streamed body enforcement.
6. **Keep the GUI responsive:** Never perform network I/O, subprocess waits, or blocking awaits on the Qt main thread—dispatch async work on `AsyncRuntimeBridge` and update widgets via Qt signals.
7. **Zero secret leakage:** Never write gateway tokens or hashes to `config.json`, backups, logs, diagnostics, or tests; keep upstream server `env_vars` values excluded from default backups.

---

## 7. Contribution Workflow

1. Create a focused branch from `main`.
2. Implement one logical change with strict type hints (`mypy`) and automated tests.
3. Update relevant documentation (`README.md`, `docs/`, `SECURITY.md`, `CHANGELOG.md`) when behaviour changes.
4. Run `ruff check .`, `ruff format --check .`, `mypy`, `python -m pip check`, and `pytest -v` (including `QT_QPA_PLATFORM=offscreen`) before submitting your change.
5. See [CONTRIBUTING.md](../CONTRIBUTING.md) for full contribution guidelines.
