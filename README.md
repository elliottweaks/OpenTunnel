# OpenTunnel

OpenTunnel is an open-source desktop application for managing, connecting, and securely exposing Model Context Protocol (MCP) servers.

> **Project status:** Early development (`v0.1.0.dev0` — Phase 1: Project Foundation).
> Only the project foundation, modular package structure, and initial PySide6 desktop shell (main window and navigation sidebar) are currently implemented. MCP server management, gateway hosting, authentication, and persistent configuration will be implemented in subsequent development phases.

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
├── application/     # Application lifecycle and event coordination (planned)
├── configuration/   # Persistent configuration and validation (planned)
├── core/            # Server, process, connection, and health management (planned)
├── gateway/         # Authenticated Streamable HTTP gateway (planned)
├── gui/             # PySide6 desktop interface
│   └── widgets/     # Reusable UI components
├── logging/         # Structured, secret-safe logging (planned)
├── mcp/             # Official MCP SDK client, transports, discovery, proxy (planned)
├── security/        # Authentication, OS keyring credentials, permissions (planned)
└── main.py          # Application entry point
```

## Security Notice

OpenTunnel is under active initial development and is **not** ready for production use. Do not expose any local development builds to untrusted networks.

## Licence

Released under the [MIT Licence](LICENSE).
