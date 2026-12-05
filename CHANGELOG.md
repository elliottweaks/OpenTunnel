# Changelog

All notable changes to OpenTunnel are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) once `v0.1.0` is released.

## [Unreleased]

## [0.1.0-alpha.1] - 2026-12-05

First public developer preview (PEP 440 package version `0.1.0a1`) for Windows 11 (`Python 3.12+`).

### Added
- **PySide6 Dark-Mode Desktop GUI:** Persistent sidebar navigation across Dashboard, Servers, Connections, Security, Activity Logs, Settings, and About OpenTunnel, with reusable status/server cards and modal dialogs.
- **Local Stdio MCP Server Management:** Add, edit, remove, start, stop, and restart stdio MCP servers using the official MCP Python SDK (`mcp>=2.3.0,<2.4.0`), with `shell=False` execution, executable/working-directory validation, strict environment variable allowlisting, periodic health checks, unexpected termination detection, Windows Job Object process-tree cleanup, verbatim tool schema/annotation discovery, and tool invocation.
- **Authenticated Localhost Streamable HTTP Gateway:** Embedded Starlette + Uvicorn gateway built on `StreamableHTTPSessionManager` with aggregated (`/mcp` using deterministic `<server_slug>__<tool_name>` namespacing), per-server (`/servers/{server_id}/mcp` using unmodified tool names), and authenticated `/health` endpoints, plus live `notifications/tools/list_changed` delivery.
- **Windows Credential Manager Authentication:** Cryptographically random 256-bit `ot_` bearer tokens stored solely as salted SHA-256 digests in Windows Credential Manager via `keyring`, one-time `TokenRevealDialog` with memory scrubbing on close, fail-closed keyring handling, and immediate active session + SSE stream termination on token rotation or revocation.
- **Explicit Session Isolation & Resource Limits:** `SessionRegistry` binding every `Mcp-Session-Id` to its originating endpoint, routing scope, and token generation across `GET`, `POST`, and `DELETE`; atomic `max_sessions` capacity limit (`128` default, returning `503`); SDK-coordinated idle-session expiry with periodic reconciliation sweeper; and idempotent stream-ID SSE connection monitoring.
- **Local HTTP & Runtime Security Hardening:** Exclusive loopback socket binding (`127.0.0.1` or loopback-verified `localhost`), exact port-bound `Host`/`Origin` validation, foreign `OPTIONS` preflight rejection, ASGI rejection of conflicting `Content-Length` + `Transfer-Encoding` and duplicate framing headers, streaming chunked body-size limits (`1 MiB` default, `4 MiB` max), bounded rejection log coalescing (`128`-char header truncation), protected `%LOCALAPPDATA%\OpenTunnel\runtime\` stderr directory with fail-closed verified current-user-only Windows NTFS DACLs and startup cleanup, and fail-closed `sdk_compat.py` runtime SDK verification.
- **Atomic Configuration & Safe Backups:** Atomic JSON persistence at `%LOCALAPPDATA%\OpenTunnel\config.json` with `2 MiB` file-size ceiling, corrupt-file quarantine recovery, and default configuration backups that exclude upstream server `env_vars` values while preserving variable names and warning on restore.
- **Documentation, Examples & Open-Source Infrastructure:** Bundled stdio example server (`examples/example_mcp_server.py`), `README.md` with live screenshots and automated config-schema test, `docs/INSTALLATION.md`, `docs/DEVELOPMENT.md`, `docs/ARCHITECTURE.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, GitHub issue/PR templates, Dependabot config, and Windows CI matrix (`.github/workflows/ci.yml` for Python `3.12–3.15`).

### Known Limitations
- Localhost-only developer preview; no public internet exposure, remote TLS gateway, or NAT traversal.
- Proxies MCP `tools` (and `tools.listChanged`) only; upstream `resources` and `prompts` proxying is not yet implemented.
- Stdio upstream MCP servers only; Windows 11 source installation required (PyInstaller standalone packaging is planned for a future phase).
- Live `%LOCALAPPDATA%\OpenTunnel\config.json` stores approved upstream server `env_vars` locally (excluded from default backups); copied bearer tokens may persist in the Windows clipboard until overwritten.
- Not independently externally audited and not recommended for production use.
