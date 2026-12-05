# OpenTunnel

OpenTunnel is an open-source desktop application for managing, connecting, and securely exposing local [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) servers through an authenticated localhost Streamable HTTP gateway.

> **Project status:** Early development (`v0.1.0.dev0` — Phase 4: Authenticated MCP Streamable HTTP Gateway).
> OpenTunnel is under active development and is **not** yet ready for production deployment. Standalone packaging (Phase 6) and public release polish (Phase 7) are still ahead.

---

## Key Features

- **Native Dark-Mode Desktop GUI (PySide6):** Persistent sidebar navigation across Dashboard, Servers, Connections, Security, Activity Logs, Settings, and About sections backed exclusively by real application state.
- **Local Stdio MCP Server Management:** Add, edit, remove, start, stop, and restart local stdio MCP servers built with the official MCP Python SDK (`mcp>=2.0.0,<3.0.0`).
- **Safe Subprocess Lifecycle:** Validates executables and working directories, executes commands without shell interpolation (`shell=False`), restricts subprocess environments to explicitly approved variables, detects unexpected crashes, performs periodic health checks, and cleans up Windows process trees on shutdown.
- **Verbatim Tool Discovery & Live Change Notifications:** Initializes real MCP sessions, preserves tool descriptions, annotations, and JSON schemas verbatim, and emits `notifications/tools/list_changed` to connected HTTP clients when upstream servers start, stop, crash, or restart.
- **Authenticated Streamable HTTP Gateway:** Runs an embedded Starlette + Uvicorn gateway using the official MCP SDK `StreamableHTTPSessionManager` with both aggregated (`/mcp`) and per-server (`/servers/{server_id}/mcp`) endpoints plus authenticated `/health`.
- **Windows Credential Manager Authentication:** Generates 256-bit cryptographically random `ot_` bearer tokens, stores only salted SHA-256 digests in the OS keyring (never in `config.json`, backups, or logs), reveals newly created tokens once in a scrubbed modal dialog, and terminates all active sessions and SSE streams on token rotation or revocation.
- **Explicit Session Isolation & Local Security Hardening:** Enforces loopback-only binding (`127.0.0.1` or loopback-verified `localhost`), exact `Host` and `Origin` header validation, streaming request-body size limits (1 MiB default, 4 MiB max), and strict cross-route / cross-server session ownership validation on every `GET`, `POST`, and `DELETE` request.
- **Live Connection Monitoring & Activity Logs:** Tracks active MCP sessions, active SSE streams, discrete HTTP request metrics, and bounded historical sessions separately, alongside searchable secret-redacted activity logs and non-secret configuration backup/restore.

---

## Architecture Overview

OpenTunnel separates desktop presentation, application state, subprocess lifecycle, official MCP protocol handling, HTTP gateway security, and credential storage into independent layers:

```text
src/opentunnel/
├── application/     # Decoupled AppState, observers, and AsyncRuntimeBridge worker loop
├── configuration/   # Typed settings schemas, validation, atomic JSON storage, backup/restore
├── core/            # ServerManager, HealthMonitor, ConnectionManager, runtime models
├── gateway/         # Starlette/Uvicorn server, pure-ASGI security middleware, SessionRegistry, routes
├── gui/             # PySide6 MainWindow, Dashboard, Servers, Connections, Security, Logs, Settings, About
│   └── widgets/     # Sidebar, status cards, server cards, token reveal & configuration dialogs
├── logging/         # Structured, secret-redacted Activity Log store
├── mcp/             # Official MCP SDK stdio client, tool discovery, McpProxy, SDK compat layer
├── security/        # KeyringCredentialStore, TokenAuthenticator, localhost network policy
└── main.py          # Desktop application entry point
```

For full module responsibilities, ASGI middleware ordering, and lifecycle details, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Supported Platforms & Python Versions

- **Operating System:** Windows 11 (initial target platform; Linux and macOS support is planned for a future phase).
- **Python:** Python `3.12+` (`requires-python = ">=3.12"`).
  - **CI Matrix:** Configured in [.github/workflows/ci.yml](.github/workflows/ci.yml) to install and run Ruff, strict Mypy, and the complete pytest suite on Windows across Python `3.12`, `3.13`, `3.14`, and `3.15`.
  - **Dependency Compatibility:** All direct and transitive runtime and dev dependencies (`PySide6>=6.12.0,<7.0.0`, `mcp>=2.0.0,<3.0.0`, `keyring>=25.0.0,<26.0.0`, `starlette>=0.48.0,<2.0.0`, `uvicorn>=0.31.1,<1.0.0`) publish official `win_amd64` / `py3-none-any` wheels for Python `3.12`–`3.15`.
- **Credential Storage:** Windows Credential Manager (via `keyring`). OpenTunnel fails closed if the OS keyring backend is unavailable and never falls back to plaintext files.

---

## Installation & Development Setup

Clone the repository, create a local virtual environment, and install OpenTunnel in editable mode:

```powershell
git clone https://github.com/<owner>/OpenTunnel.git
cd OpenTunnel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

For runtime-only installation (without test/lint tools):

```powershell
python -m pip install -e .
```

### Launching OpenTunnel

With `.venv` activated:

```powershell
python -m opentunnel
```

Or via the installed GUI entry point:

```powershell
opentunnel
```

---

## Quick Start Guide

### 1. Add and Start a Local MCP Server

OpenTunnel includes a real stdio MCP server built with the official MCP Python SDK at [examples/example_mcp_server.py](examples/example_mcp_server.py).

1. Open **Servers** in the sidebar and click **Add Server**.
2. Enter a server name (for example, `Example MCP`).
3. Set **Executable** to your virtual environment Python binary (for example, `C:\path\to\OpenTunnel\.venv\Scripts\python.exe`).
4. Add `examples/example_mcp_server.py` under **Arguments** (one argument per line).
5. Set **Working Directory** to the root of your `OpenTunnel` checkout.
6. Optionally add an approved environment variable such as `OPENTUNNEL_DEMO_TAG=local-dev`.
7. Click **Save**, then click **Start** on the server card.

OpenTunnel launches the server with `shell=False`, initializes an MCP session, and discovers its four real tools: `echo`, `add_numbers`, `server_info`, and `failing_tool`.

### 2. Generate a Gateway Bearer Token

1. Open **Security** in the sidebar.
2. Confirm **Credential Storage: Available (OS keyring)** shows a green indicator.
3. Click **Generate Token**.
4. Copy the generated `ot_...` token from the one-time **Gateway Token Generated** dialog and click **Done**.

OpenTunnel stores only a salted SHA-256 digest in Windows Credential Manager. Once the dialog closes, the plaintext token is scrubbed from memory and cannot be displayed again. Use **Rotate Token** to issue a new token (which immediately terminates active sessions and SSE streams) or **Revoke Token** to stop the gateway and delete the stored credential.

### 3. Start and Stop the HTTP Gateway

1. Open **Dashboard** in the sidebar.
2. Click **Start Gateway**.
3. Confirm **Gateway Status** changes to `Running` and note the **Listening Address** (default `127.0.0.1:8765`, configurable under **Settings**).
4. Monitor active MCP sessions, active SSE streams, and HTTP request totals in real time on **Dashboard** and **Connections**.
5. Click **Stop Gateway** at any time to stop accepting requests, terminate active sessions and SSE streams, and release the listening socket.

---

## Connecting an MCP Client

### Endpoints

All gateway endpoints bind exclusively to localhost and require `Authorization: Bearer <token>` on every request:

| Endpoint | Purpose | Tool Naming |
|---|---|---|
| `http://127.0.0.1:8765/mcp` | Aggregated Streamable HTTP MCP endpoint exposing all running upstream servers | Deterministic namespacing: `<server_slug>__<tool_name>` (e.g., `example_mcp__echo`) |
| `http://127.0.0.1:8765/servers/{server_id}/mcp` | Per-server Streamable HTTP MCP endpoint scoped to a single upstream server | Original unmodified tool names (e.g., `echo`) |
| `http://127.0.0.1:8765/health` | Authenticated JSON health endpoint (`GET`) | N/A |

Every initialized MCP session is strictly bound to its originating endpoint, routing scope, and token generation. Attempting to reuse a `Mcp-Session-Id` across `/mcp` and `/servers/{server_id}/mcp` or across different server routes is rejected with `404`.

### Example: Official MCP Python SDK Client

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
        print("Discovered tools:", [tool.name for tool in tools.tools])

        result = await session.call_tool("example_mcp__echo", {"message": "Hello from OpenTunnel"})
        print("Echo result:", result.content)


if __name__ == "__main__":
    asyncio.run(main())
```

### Example: Authenticated Health Check

```powershell
$env:OPENTUNNEL_TOKEN = "<your-generated-token>"
Invoke-RestMethod -Uri "http://127.0.0.1:8765/health" -Headers @{ Authorization = "Bearer $env:OPENTUNNEL_TOKEN" }
```

### Configuration File Location & Non-Secret Format

OpenTunnel stores non-secret JSON configuration in `%APPDATA%\OpenTunnel\config.json` (on Windows) using atomic writes. Bearer tokens and credential hashes are **never** written to `config.json` or configuration backups. Example structure:

```json
{
  "schema_version": 1,
  "gateway": {
    "host": "127.0.0.1",
    "port": 8765
  },
  "log_level": "INFO",
  "max_log_entries": 500,
  "auto_start_servers": false,
  "theme": "dark",
  "servers": [
    {
      "server_id": "srv_example01",
      "name": "Example MCP",
      "transport": "stdio",
      "executable": "C:\\path\\to\\OpenTunnel\\.venv\\Scripts\\python.exe",
      "arguments": ["examples/example_mcp_server.py"],
      "working_directory": "C:\\path\\to\\OpenTunnel",
      "environment": {
        "OPENTUNNEL_DEMO_TAG": "local-dev"
      },
      "enabled": true
    }
  ]
}
```

---

## Security Policy & Windows Credential Manager

- **Localhost-Only Binding:** The gateway only permits `127.0.0.1` or loopback-verified `localhost`. Binding to `0.0.0.0`, `::`, LAN IPs, or external hostnames is refused at both the configuration layer and the gateway engine layer.
- **Mandatory Authentication:** Every endpoint—including `/health`—requires a valid bearer token verified via constant-time `hmac.compare_digest` against a salted SHA-256 digest stored in Windows Credential Manager.
- **DNS Rebinding & Local Request Hardening:** Exact `Host` and `Origin` header validation (port-bound to the active localhost port), CORS preflight rejection for foreign origins, and streaming request-body size enforcement protect against cross-origin browser attacks.
- **Untrusted Subprocess Awareness:** Each configured MCP server executes locally with your Windows user privileges. Only configure MCP servers you trust, and grant only the specific environment variables each server needs.
- **Windows Credential Manager Requirement:** Ensure the Windows Credential Manager service (`VaultSvc`) is accessible for your user session. If credential storage becomes unavailable, OpenTunnel blocks token changes and refuses gateway startup until storage is healthy again (**Security -> Retry Keyring Check**).

For the full threat model and vulnerability reporting instructions, see [SECURITY.md](SECURITY.md).

---

## Troubleshooting

- **Gateway refuses to start ("Gateway authentication token is not configured"):** Open **Security** and click **Generate Token** first.
- **Gateway refuses to start ("Failed to bind 127.0.0.1:8765"):** Another local process is using that port. Change the port under **Settings -> Gateway Configuration** (range `1024`–`65535`) and save.
- **Keyring unavailable banner on Security page:** Verify Windows Credential Manager is unlocked and accessible for your Windows account, then click **Retry Keyring Check**.
- **`401 Unauthorized` from MCP client:** Confirm you are sending `Authorization: Bearer ot_...` with the current token. If you rotated or revoked the token, update your client with the newly generated token.
- **`404 Session not found` on MCP client requests:** A `Mcp-Session-Id` is bound to the exact endpoint (`/mcp` or `/servers/{server_id}/mcp`) and token generation where it was initialized. Re-initialize the MCP session after a gateway restart or token rotation.
- **Upstream server fails to start:** Open **Activity Logs** (or click **View Logs** on the server card) to inspect redacted stderr/validation diagnostics, and verify the executable path and working directory exist.

---

## Testing & Contributing

Run the full quality and test suite locally:

```powershell
ruff check .
ruff format --check .
mypy
pytest -v
```

To run GUI tests headlessly (matching CI):

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
pytest -v
```

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

---

## Current Project Limitations

- **Localhost-only MVP:** Public internet exposure, TLS termination, NAT traversal, and remote tunnelling are intentionally not implemented.
- **Tools-only MCP proxying:** The gateway currently advertises and proxies MCP `tools` (including `tools.listChanged` notifications). Upstream `resources` and `prompts` proxying is not yet implemented and is intentionally not advertised in server capabilities.
- **Stdio upstreams only:** Configured upstream MCP servers currently use stdio transport; additional upstream transports are planned for future releases.
- **Windows 11 focus:** Current development and CI target Windows 11 with Windows Credential Manager. Linux and macOS support is planned for later releases.
- **Standalone packaging pending:** PyInstaller executable/installer packaging is scheduled for Phase 6.

---

## Licence

OpenTunnel is released under the [MIT Licence](LICENSE).
