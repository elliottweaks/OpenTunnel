# Changelog

All notable changes to OpenTunnel are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) once `v0.1.0` is released.

## [Unreleased]

### Phase 4 — Authenticated MCP Streamable HTTP Gateway
- Added OS keyring credential storage (`KeyringCredentialStore` for Windows Credential Manager, fail-closed on unavailable/null backends) and `TokenAuthenticator` with 256-bit `ot_` tokens and salted SHA-256 digests.
- Added strict localhost-only gateway network policy (`127.0.0.1` / loopback-verified `localhost`) and exact port-bound `Host`/`Origin` allowlists.
- Added `SessionRegistry` binding every `Mcp-Session-Id` to its originating endpoint, routing scope, and token generation across `GET`, `POST`, and `DELETE`.
- Added `OpenTunnelMcpServer` and `McpProxy` built on the official MCP Python SDK (`mcp>=2.0.0,<3.0.0`) supporting aggregated (`/mcp` with deterministic `<server_slug>__<tool_name>` namespacing), per-server (`/servers/{server_id}/mcp` with unmodified tool names), verbatim schema/annotation preservation, and live `notifications/tools/list_changed` notifications.
- Added pure-ASGI security, bearer auth, session ownership, and connection monitoring middleware with streaming request-body size limits (1 MiB default, 4 MiB max).
- Added embedded Starlette + Uvicorn `GatewayServer` with exclusive loopback socket pre-binding, deferred gateway imports for fast desktop startup, fail-closed token rotation/revocation terminating active sessions and SSE streams, and ordered shutdown (`Gateway -> MCP upstreams -> Async runtime`).
- Integrated real `TokenRevealDialog` (one-time copy & memory scrub), Security page credential management, Dashboard Start/Stop Gateway controls, and real-time Connections monitoring (active sessions, SSE streams, HTTP request counts, historical sessions).
- Added GitHub Actions CI workflow (`.github/workflows/ci.yml`) across Python 3.12–3.15 on Windows, plus updated `README.md`, `docs/ARCHITECTURE.md`, `SECURITY.md`, and `CONTRIBUTING.md`.

### Phase 3 — MCP Server Management
- Implemented persistent atomic JSON configuration storage (`config.json`) with corrupt-file quarantine recovery and non-secret backup/restore.
- Implemented safe stdio MCP subprocess management (`shell=False`, path validation, strict env allowlisting, Windows process-tree cleanup, cancellation safety, and per-server fault isolation).
- Implemented official MCP SDK stdio session lifecycle, verbatim tool discovery, tool invocation, periodic health checks, and unexpected crash detection.
- Added genuine example stdio MCP server (`examples/example_mcp_server.py`) and comprehensive unit, integration, security, and GUI tests.

### Phase 2 — GUI Foundation
- Implemented complete PySide6 dark-mode views for Dashboard, Servers, Connections, Security, Activity Logs, Settings, and About, along with reusable status cards, server cards, and modal dialogs.
- Added secret-redacted `LogStore` and decoupled `AppState` observer updates.

### Phase 1 — Project Foundation
- Established repository layout, `pyproject.toml`, MIT licence, Ruff/Mypy/pytest configuration, dark purple desktop theme, and initial PySide6 `MainWindow` with persistent sidebar navigation.
