# OpenTunnel

[![CI](https://github.com/elliottweaks/OpenTunnel/actions/workflows/ci.yml/badge.svg)](https://github.com/elliottweaks/OpenTunnel/actions/workflows/ci.yml)

OpenTunnel is an open-source Windows desktop application for managing local [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) stdio servers and exposing their tools through an authenticated, localhost-only Streamable HTTP gateway.

> **Early Developer Preview (`v0.1.0-alpha.1` / package version `0.1.0a1`):**
> OpenTunnel is under active development, has **not** undergone an independent external security audit, and is **not** recommended for production use. Standalone Windows executables/installers (PyInstaller) are **not yet available**; installation currently requires Python 3.12+ from source.

---

## Current Limitations (Read First)

- **Localhost-only gateway:** Binds exclusively to `127.0.0.1` (or DNS-verified loopback `localhost`). Public internet exposure, TLS termination, NAT traversal, and remote tunnelling are **not** implemented.
- **Tools-only MCP proxying:** Only MCP `tools` (and `notifications/tools/list_changed`) are proxied and advertised. Upstream `resources` and `prompts` proxying is planned for a future release.
- **Stdio upstream servers only:** Managed upstream MCP servers currently use local stdio transport.
- **Windows 11 initial target:** Built and tested on Windows 11 with Windows Credential Manager and Windows NTFS ACLs. Linux and macOS support is planned for later releases.
- **No standalone executable yet:** Running OpenTunnel currently requires a local Python 3.12+ environment; PyInstaller packaging is planned for a future phase.
- **Pinned MCP SDK series:** OpenTunnel currently requires `mcp>=2.3.0,<2.4.0` because gateway session coordination verifies `2.3.x` transport lifecycle internals at startup.

---

## Screenshots

All screenshots below are captured from the running OpenTunnel desktop application with the bundled stdio example server (`examples/example_mcp_server.py`), the live Streamable HTTP gateway on `127.0.0.1:8765`, and an active authenticated MCP client session.

### Dashboard
Live gateway controls, server health, active MCP sessions, active SSE streams, listening address, and recent activity events:

![OpenTunnel Dashboard](docs/images/dashboard.png)

### Servers
Local stdio MCP server configuration, lifecycle controls, discovered tool count, and inspection:

![OpenTunnel Servers](docs/images/servers.png)

### Security
Windows Credential Manager health, salted SHA-256 bearer-token lifecycle, localhost access policy, and security guidance:

![OpenTunnel Security](docs/images/security.png)

### Connections
Real-time authenticated MCP sessions, active SSE streams, discrete HTTP request metrics, and historical session view:

![OpenTunnel Connections](docs/images/connections.png)

---

## Implemented Features vs. Future Roadmap

### Implemented Today
- **Native PySide6 Dark-Mode Desktop UI:** Persistent sidebar across Dashboard, Servers, Connections, Security, Activity Logs, Settings, and About OpenTunnel.
- **Local Stdio MCP Server Management:** Add, edit, remove, start, stop, and restart stdio MCP servers without shell interpolation (`shell=False`), with path validation, allowlisted environment variables, periodic health checks, unexpected termination detection, and Windows Job Object process-tree cleanup via the official MCP SDK.
- **Protected Subprocess Stderr Capture:** Subprocess stderr logs are stored under `%LOCALAPPDATA%\OpenTunnel\runtime\` with verified current-user-only protected Windows NTFS DACLs (fail-closed if ACL setup or verification fails) and abandoned log cleanup on startup.
- **Verbatim Tool Discovery & Live Notifications:** Preserves tool titles, descriptions, annotations, and JSON input/output schemas verbatim, and delivers `notifications/tools/list_changed` when upstream servers start, stop, crash, or restart.
- **Authenticated Streamable HTTP Gateway:** Embedded Starlette + Uvicorn gateway built on the official MCP SDK `StreamableHTTPSessionManager` exposing `/mcp`, `/servers/{server_id}/mcp`, and `/health`.
- **Windows Credential Manager Authentication:** 256-bit `ot_` bearer tokens stored exclusively as salted SHA-256 digests in Windows Credential Manager via `keyring`, with fail-closed startup, one-time token reveal (`TokenRevealDialog`), and immediate termination of active sessions and SSE streams on token rotation or revocation.
- **Local Security Hardening & Resource Limits:** Exact port-bound `Host`/`Origin` validation, foreign CORS preflight rejection, conflicting `Content-Length` + `Transfer-Encoding` rejection, streaming request-body limits (1 MiB default, 4 MiB max), explicit cross-route `SessionRegistry` isolation, configurable active session cap (default `128`), SDK-coordinated idle-session expiry, and bounded rejection log coalescing.
- **Atomic Configuration & Safe Backups:** Atomic JSON writes to `%LOCALAPPDATA%\OpenTunnel\config.json`, `2 MiB` file-size ceiling, corrupt-file quarantine recovery, and configuration backup export that excludes server `env_vars` values by default.

### Planned Future Features (Not Yet Implemented)
- Standalone Windows executable / installer packaging (PyInstaller).
- Upstream MCP `resources` and `prompts` proxying.
- Additional upstream MCP transports beyond stdio.
- Keyring-backed secret storage for sensitive upstream server environment variables.
- Linux and macOS platform support.
- Separate security-reviewed design before any future remote/TLS access.

---

## Requirements & Compatibility

- **Operating System:** Windows 11.
- **Python:** Python `3.12` or later (`requires-python = ">=3.12"`).
  - **Locally verified:** Full automated test suite (122 tests) executed on Windows 11 with Python `3.15.2`; static Python `3.12` compatibility enforced via `mypy` (`python_version = "3.12"`) and `ruff` (`target-version = "py312"`); full transitive `win_amd64` wheel resolution verified for Python `3.12`, `3.13`, `3.14`, and `3.15`.
  - **CI coverage:** [.github/workflows/ci.yml](.github/workflows/ci.yml) is configured to run Ruff, strict Mypy, and pytest on `windows-latest` across Python `3.12`, `3.13`, `3.14`, and `3.15`.
- **Core Runtime Dependencies:** `PySide6>=6.12.0,<7.0.0`, `mcp>=2.3.0,<2.4.0`, `keyring>=25.0.0,<26.0.0`, `starlette>=0.48.0,<2.0.0`, `uvicorn>=0.31.1,<1.0.0`.
- **Credential Storage:** Windows Credential Manager (`VaultSvc`) accessible for the current Windows user session.

---

## Quick Start

For full setup and troubleshooting instructions, see [docs/INSTALLATION.md](docs/INSTALLATION.md).

### 1. Clone and Install From Source

```powershell
git clone https://github.com/elliottweaks/OpenTunnel.git
cd OpenTunnel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

To include test, lint, and type-checking tools:

```powershell
python -m pip install -e ".[dev]"
```

### 2. Launch OpenTunnel

```powershell
python -m opentunnel
```

Or using the installed GUI entry point:

```powershell
opentunnel
```

### 3. Add a Local Stdio MCP Server

OpenTunnel bundles a real stdio MCP server at [examples/example_mcp_server.py](examples/example_mcp_server.py):

1. Open **Servers** -> **Add Server**.
2. Name the server (for example, `Example MCP Server`).
3. Set **Executable** to your `.venv\Scripts\python.exe` path (or `python` when `.venv` is activated).
4. Add `examples/example_mcp_server.py` under **Arguments**.
5. Set **Working Directory** to the root of your OpenTunnel checkout.
6. Click **Save**, then click **Start** to initialize the MCP session and discover its tools (`echo`, `add_numbers`, `server_info`, `failing_tool`).

### 4. Generate a Gateway Bearer Token

1. Open **Security** and verify **Credential Storage: Available (OS keyring)** is green.
2. Click **Generate Token**, copy the `ot_...` token from the one-time reveal dialog, and click **Done**.
3. Open **Dashboard** and click **Start Gateway**.

> **Clipboard notice:** OpenTunnel scrubs the plaintext token from its dialog when closed, but copying a token places it in the Windows clipboard (and Windows Clipboard History if enabled by Windows) until overwritten.

---

## Gateway Endpoints & Connecting an MCP Client

All endpoints bind exclusively to localhost (default `127.0.0.1:8765`, configurable under **Settings**; changing the port while running requires a manual gateway restart) and require `Authorization: Bearer <token>` on every request:

| Endpoint | HTTP Methods | Behaviour | Tool Naming |
|---|---|---|---|
| `http://127.0.0.1:8765/mcp` | `GET`, `POST`, `DELETE` | Aggregated Streamable HTTP MCP endpoint across all running upstream servers | Deterministic `<server_slug>__<tool_name>` (e.g. `example_mcp_server__echo`) |
| `http://127.0.0.1:8765/servers/{server_id}/mcp` | `GET`, `POST`, `DELETE` | Per-server Streamable HTTP MCP endpoint scoped to one upstream server | Original unmodified tool names (e.g. `echo`) |
| `http://127.0.0.1:8765/health` | `GET` | Authenticated JSON health status (`status`, `running_servers`, `active_sessions`, `active_sse_streams`) | N/A |

Every initialized `Mcp-Session-Id` is strictly bound to its originating endpoint, routing scope, and active token generation; cross-route or post-rotation reuse returns `404` or `401`.

### Python MCP Client Example

```python
import asyncio
import os
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

GATEWAY_URL = "http://127.0.0.1:8765/mcp"
TOKEN = os.environ["OPENTUNNEL_TOKEN"]


async def main() -> None:
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with (
        httpx2.AsyncClient(headers=headers) as http_client,
        streamable_http_client(GATEWAY_URL, http_client=http_client) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        print("Tools:", [tool.name for tool in tools.tools])

        result = await session.call_tool(
            "example_mcp_server__echo",
            {"message": "Hello from OpenTunnel"},
        )
        print("Result:", result.content)


if __name__ == "__main__":
    asyncio.run(main())
```

### Authenticated Health Check Example

```powershell
$env:OPENTUNNEL_TOKEN = "<your-generated-token>"
Invoke-RestMethod -Uri "http://127.0.0.1:8765/health" -Headers @{ Authorization = "Bearer $env:OPENTUNNEL_TOKEN" }
```

---

## Configuration & Safe Backups

- **Live configuration location (Windows):** `%LOCALAPPDATA%\OpenTunnel\config.json` (written atomically via temp file + `os.replace`, capped at `2 MiB` on load, with automatic `.corrupt.<timestamp>.bak` quarantine on invalid JSON).
- **Gateway tokens:** Stored **only** as salted SHA-256 digests in Windows Credential Manager—never written to `config.json`, backups, diagnostics, or logs.
- **Upstream server environment variables (`env_vars`):**
  - Live `config.json` stores each configured server's approved `env_vars` locally on disk so servers can launch with their configured variables.
  - **Default configuration backups exclude all `env_vars` values**, writing `"env_vars": {}` and preserving only variable names under `"excluded_env_var_names"` so exporting or sharing a backup does not leak third-party API keys.
  - When restoring a backup that excluded environment variables, OpenTunnel warns you explicitly and lists the affected servers and variable names so you can re-enter those values manually.

### Valid `config.json` Schema Example

<!-- opentunnel:config-example -->
```json
{
  "schema_version": 1,
  "settings": {
    "gateway": {
      "host": "127.0.0.1",
      "port": 8765,
      "require_authentication": true
    },
    "logging": {
      "level": "INFO",
      "max_entries": 1000
    },
    "start_minimized": false,
    "auto_start_servers": false,
    "theme": "dark"
  },
  "servers": [
    {
      "server_id": "srv_example01",
      "name": "Example MCP Server",
      "executable": "python",
      "arguments": ["examples/example_mcp_server.py"],
      "working_directory": null,
      "env_vars": {
        "OPENTUNNEL_DEMO_TAG": "local-dev"
      },
      "transport": "stdio",
      "enabled": true
    }
  ]
}
```

---

## Documentation

- [Installation & Usage Guide](docs/INSTALLATION.md) — Prerequisites, setup, token lifecycle, client connection, and troubleshooting.
- [Architecture Reference](docs/ARCHITECTURE.md) — Module layers, ASGI middleware pipeline, session coordination, and shutdown lifecycle.
- [Security Policy](SECURITY.md) — Implemented controls, threat model, known limitations, and disclosure guidance.
- [Development Guide](docs/DEVELOPMENT.md) — Dev environment, test suites, offscreen GUI testing, Ruff, strict Mypy, and security rules.
- [Contributing Guidelines](CONTRIBUTING.md) — Coding standards and contribution checklist.
- [Changelog](CHANGELOG.md) — Release history.

---

## Licence

OpenTunnel is released under the [MIT Licence](LICENSE).
