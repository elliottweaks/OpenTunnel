# OpenTunnel

OpenTunnel is an open-source desktop application for managing, connecting, and securely exposing Model Context Protocol (MCP) servers.

> **Project status:** Early development (`v0.1.0.dev0` — Phase 2: GUI Foundation).
> The desktop GUI architecture, navigation sidebar, all seven section views (Dashboard, Servers, Connections, Security, Activity Logs, Settings, About OpenTunnel), validated in-memory configuration models, and secret-safe activity logging are implemented. MCP subprocess execution (Phase 3), Streamable HTTP gateway hosting & OS keyring authentication (Phase 4), and persistent disk configuration are scheduled for upcoming phases.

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
├── application/     # Decoupled application state and event observer hub
├── configuration/   # Typed configuration models and validation rules
├── core/            # Server, process, connection, and health management (Phase 3)
├── gateway/         # Authenticated Streamable HTTP gateway (Phase 4)
├── gui/             # PySide6 desktop interface (Dashboard, Servers, Connections, Security, Logs, Settings, About)
│   └── widgets/     # Reusable sidebar, status cards, server cards, and modal dialogs
├── logging/         # Structured, secret-safe activity log store
├── mcp/             # Official MCP SDK client, transports, discovery, proxy (Phase 3)
├── security/        # Authentication, OS keyring credentials, permissions (Phase 4)
└── main.py          # Application entry point
```

## Security Notice

OpenTunnel is under active initial development and is **not** ready for production use. Do not expose any local development builds to untrusted networks.

## Licence

Released under the [MIT Licence](LICENSE).
