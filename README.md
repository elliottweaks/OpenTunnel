# OpenTunnel

OpenTunnel is an open-source desktop application for managing, connecting, and securely exposing Model Context Protocol (MCP) servers.

> **Project status:** Early development (`v0.1.0.dev0` — Phase 3: MCP Server Management).
> OpenTunnel currently implements the PySide6 desktop GUI, persistent atomic JSON configuration storage with backup/restore, local stdio MCP server lifecycle management (start, stop, restart, health checks, unexpected termination detection), official MCP Python SDK session initialization, verbatim tool discovery, and tool invocation. The authenticated Streamable HTTP gateway and OS keyring credential storage are scheduled for Phase 4.

## Requirements

- Windows 11 (initial target platform; Linux and macOS planned)
- Python 3.12 or later
- Git

## Development Setup

Create a local virtual environment and install OpenTunnel in editable mode with development tools:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Running OpenTunnel

With the virtual environment activated:

```powershell
python -m opentunnel
```

Or using the installed GUI entry point:

```powershell
opentunnel
```

## Trying the Example MCP Server

A genuine stdio MCP server built with the official MCP Python SDK is included at `examples/example_mcp_server.py`. To register it in OpenTunnel:

1. Open the **Servers** section and click **Add Server**.
2. Set **Executable** to your virtual environment Python path (e.g. `.\.venv\Scripts\python.exe`).
3. Add `examples/example_mcp_server.py` under **Arguments** and set **Working Directory** to your repository folder.
4. Save and click **Start** to initialize the MCP session and inspect discovered tools (`echo`, `add_numbers`, `server_info`, `failing_tool`).

## Running Quality Checks

```powershell
pytest
ruff check .
ruff format --check .
mypy
```

## Project Structure

```text
src/opentunnel/
├── application/     # Decoupled application state, observers, and background asyncio runtime
├── configuration/   # Typed configuration models, validation, atomic JSON storage, backup/restore
├── core/            # Server lifecycle manager, runtime state models, periodic health monitor
├── gateway/         # Authenticated Streamable HTTP gateway (Phase 4)
├── gui/             # PySide6 desktop interface (Dashboard, Servers, Connections, Security, Logs, Settings, About)
│   └── widgets/     # Reusable sidebar, status cards, server cards, and modal dialogs
├── logging/         # Structured, secret-safe activity log store
├── mcp/             # Official MCP SDK stdio transport, session client, and tool discovery
├── security/        # Authentication, OS keyring credentials, permissions (Phase 4)
└── main.py          # Application entry point
```

## Security Notice

OpenTunnel is under active development and is **not** ready for production use. Every configured MCP server runs as a local subprocess with your OS user permissions; only configure servers you trust.

## Licence

Released under the [MIT Licence](LICENSE).
