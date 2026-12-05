# Installing and Using OpenTunnel

> **Release status:** Early developer preview (`v0.1.0-alpha.1` / package version `0.1.0a1`). Standalone Windows installers and PyInstaller executables are **not yet available**. OpenTunnel is currently installed and run from source using Python 3.12+.

---

## 1. Requirements & Prerequisites

- **Operating System:** Windows 11 (initial target platform; Linux and macOS are planned for future releases).
- **Python:** Python `3.12` or later (`requires-python = ">=3.12"`).
  - Direct and transitive dependencies resolve official Windows wheels across Python `3.12`, `3.13`, `3.14`, and `3.15`.
  - Automated tests have been verified locally on Windows 11 with Python `3.15.2`, with CI matrix testing configured for Python `3.12`–`3.15`.
- **Git:** Required to clone the repository.
- **Windows Credential Manager:** Must be accessible for your Windows user session (`VaultSvc`). OpenTunnel refuses to start the HTTP gateway if OS credential storage is unavailable.

---

## 2. Installation From Source

Clone the repository and open a PowerShell terminal in the repository root:

```powershell
git clone https://github.com/elliottweaks/OpenTunnel.git
cd OpenTunnel
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

If you also plan to run the test suite or code-quality tools, install the development extras instead:

```powershell
python -m pip install -e ".[dev]"
```

Verify installed package dependencies are consistent:

```powershell
python -m pip check
```

---

## 3. Launching OpenTunnel

With the virtual environment activated:

```powershell
python -m opentunnel
```

Or using the installed GUI entry point:

```powershell
opentunnel
```

---

## 4. Initial Configuration

On first launch, OpenTunnel creates its non-secret settings file on save at:

```text
%LOCALAPPDATA%\OpenTunnel\config.json
```

Temporary MCP subprocess stderr logs are placed in a protected per-user runtime directory at:

```text
%LOCALAPPDATA%\OpenTunnel\runtime\
```

Under **Settings**, you can configure:
- Local gateway port (default `8765`, range `1024`–`65535`; bind host is locked to `127.0.0.1`).
- Startup behaviour (`Start window minimized`, `Auto-start enabled MCP servers`).
- In-app activity log severity level and retention count.
- Configuration backup export and restore (default backups exclude upstream server `env_vars` values and preserve only variable names).

> If you change the gateway port while the gateway is running, OpenTunnel saves the new port without interrupting active sessions—stop and restart the gateway manually from the **Dashboard** for the new port to take effect.

---

## 5. Adding a Local Stdio MCP Server

OpenTunnel includes a real stdio MCP server built with the official MCP Python SDK at `examples/example_mcp_server.py`.

1. Click **Servers** in the sidebar, then click **Add Server**.
2. Set **Server Name** to `Example MCP Server`.
3. Set **Executable** to the full path of your virtual environment Python binary (for example, `.\.venv\Scripts\python.exe`, or `python` when `.venv` is activated).
4. Under **Arguments**, enter `examples/example_mcp_server.py`.
5. Set **Working Directory** to the root folder of your OpenTunnel checkout.
6. Optionally add an approved environment variable such as `OPENTUNNEL_DEMO_TAG=local-dev`.
7. Click **Save**, then click **Start**.

OpenTunnel validates the executable and working directory, spawns the server with `shell=False`, initializes the MCP session, and displays the 4 discovered tools (`echo`, `add_numbers`, `server_info`, `failing_tool`). Click **Inspect** on the server card to view preserved tool schemas and descriptions.

---

## 6. Generating and Managing Gateway Tokens

1. Click **Security** in the sidebar.
2. Confirm **Credential Storage: Available (OS keyring)** shows a green indicator.
3. Click **Generate Token**.
4. Copy the `ot_...` bearer token from the one-time **Gateway Token Generated** dialog and click **Done**.

Notes:
- OpenTunnel stores only a salted SHA-256 digest in Windows Credential Manager. After closing the dialog, the plaintext token cannot be viewed again.
- **Rotate Token** immediately terminates active MCP sessions and SSE streams, stores a new digest, and reveals the new token once.
- **Revoke Token** stops the gateway, terminates active sessions and SSE streams, and deletes the stored digest from Windows Credential Manager.
- Copied tokens remain in the Windows clipboard (and Windows Clipboard History if enabled) until overwritten.

---

## 7. Starting the Gateway and Connecting an MCP Client

1. Click **Dashboard** and click **Start Gateway**.
2. Confirm **Gateway Status** shows `Running` and **Listening Address** shows `127.0.0.1:8765` (or your configured port).
3. Connect any Streamable HTTP MCP client using `Authorization: Bearer <your-token>`:
   - **Aggregated endpoint (all running servers):** `http://127.0.0.1:8765/mcp` (tools exposed as `<server_slug>__<tool_name>`, e.g. `example_mcp_server__echo`).
   - **Per-server endpoint (single server):** `http://127.0.0.1:8765/servers/{server_id}/mcp` (tools exposed under original names, e.g. `echo`).
   - **Health endpoint:** `GET http://127.0.0.1:8765/health` (requires bearer authentication).

Example Python client using the official MCP SDK (`mcp>=2.3.0,<2.4.0`):

```python
import asyncio
import os
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main() -> None:
    token = os.environ["OPENTUNNEL_TOKEN"]
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http_client,
        streamable_http_client("http://127.0.0.1:8765/mcp", http_client=http_client) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        res = await session.call_tool("example_mcp_server__echo", {"message": "hello"})
        print(res.content)


if __name__ == "__main__":
    asyncio.run(main())
```

---

## 8. Troubleshooting

| Symptom | Likely Cause & Resolution |
|---|---|
| `Gateway authentication token is not configured` | Open **Security** and click **Generate Token** before starting the gateway. |
| `Failed to bind 127.0.0.1:8765` | Another process is already listening on port `8765`. Pick an unused port (`1024`–`65535`) under **Settings** and save. |
| Keyring unavailable error on **Security** | Ensure Windows Credential Manager (`VaultSvc`) is running and accessible for your user account, then click **Retry Keyring Check**. |
| Server fails to start with ACL error | Ensure your user account has write/ACL permissions on `%LOCALAPPDATA%\OpenTunnel\runtime\` and `pywin32` is installed in `.venv`. |
| `401 Unauthorized` from MCP client | Verify `Authorization: Bearer ot_...` matches the latest active token (update clients after token rotation). |
| `404 Session not found` from MCP client | `Mcp-Session-Id` values are bound to their originating endpoint (`/mcp` vs `/servers/{id}/mcp`) and expire when idle or after gateway restart/token rotation. Re-initialize the client session. |
| `503 Service Unavailable` on session init | Active session capacity limit (`128` by default) reached or gateway is shutting down. Close unused client sessions or wait for idle expiry. |

---

## 9. Current Limitations

- Windows 11 only; Python 3.12+ source installation required (no standalone `.exe` or installer yet).
- Localhost-only gateway; no public network binding, remote TLS, or NAT traversal.
- Stdio upstream MCP servers and `tools` proxying only (`resources` and `prompts` proxying not yet implemented).
- Upstream server `env_vars` are persisted locally in `%LOCALAPPDATA%\OpenTunnel\config.json` (excluded from default backups and must be re-entered manually after restore).
