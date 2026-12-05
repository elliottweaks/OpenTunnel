# OpenTunnel Architecture

This document describes the **actual implemented architecture** of OpenTunnel (`v0.1.0-alpha.1` / `0.1.0a1`).

---

## 1. Layered Module Structure

OpenTunnel separates desktop presentation, application state, upstream stdio MCP execution, HTTP gateway routing and security, credential storage, and configuration persistence into independent packages:

```text
PySide6 Desktop GUI (Qt Main Thread)
   │  Qt queued signals / non-blocking concurrent.futures callbacks
   ▼
Application Layer (AppState, AsyncRuntimeBridge)
   ├── Configuration Layer (settings.py, storage.py)
   ├── Security Layer (credentials.py, authentication.py, permissions.py)
   ├── Core Layer (server_manager.py, health_monitor.py, process_manager.py, connection_manager.py)
   ├── Logging Layer (logger.py)
   ├── MCP Layer (transports.py, client.py, discovery.py, proxy.py, sdk_compat.py)
   └── Gateway Layer (session_registry.py, middleware.py, routes.py, server.py)
```

### Module Responsibilities

- **`opentunnel.application`**
  - `events.py`: Thread-safe `AppState` holding settings, configured servers, live server runtime snapshots, gateway status, auth token state, and observer listeners.
  - `lifecycle.py`: `AsyncRuntimeBridge` running a single dedicated background `asyncio` event loop thread and enforcing strict ordered shutdown (`GatewayServer.stop()` -> `ServerManager.stop_all()` -> event-loop teardown).
- **`opentunnel.configuration`**
  - `settings.py`: Frozen dataclasses (`GatewaySettings`, `LoggingSettings`, `ServerConfig`, `AppSettings`), schema validation (loopback-only host, port `1024`–`65535`, mandatory authentication, control-character checks), and platform config directory resolution (`%LOCALAPPDATA%\OpenTunnel` on Windows).
  - `storage.py`: Atomic JSON writes (`tempfile.mkstemp` in target directory + `flush`/`fsync` + `os.replace`), bounded `2 MiB` file-size reads (`MAX_CONFIG_FILE_BYTES`, `ConfigurationSizeError`), corrupt/oversized live-config quarantine (`.corrupt.<timestamp>.bak`) without touching valid `config.json` on failed backup imports, and default backup export (`export_backup()`) that excludes all server `env_vars` values while preserving variable names under `excluded_env_var_names` and surfacing them via `BackupImportReport`.
- **`opentunnel.core`**
  - `server_manager.py`: Orchestrates local stdio MCP server lifecycles (start, stop, restart, aborting in-progress startups, concurrent health checks, unexpected crash detection, and fault isolation across servers).
  - `health_monitor.py`: Periodic background health check scheduler.
  - `process_manager.py`: Frozen `ServerRuntimeInfo` snapshots.
  - `connection_manager.py`: Thread-safe real-time telemetry tracking active MCP sessions, individual active SSE streams keyed by unique `stream_id` (idempotent close semantics preventing cross-client counter races), discrete HTTP request metrics (`total`, `in_flight`, `completed`, `rejected`, `failed`), and bounded historical sessions (max 100) without storing tokens, hashes, or request payloads.
- **`opentunnel.mcp`**
  - `transports.py`: Pre-launch executable and working-directory validation (`validate_launch_configuration`) and `StdioServerParameters` construction (`shell=False`, allowlisted environment variables).
  - `client.py`: Official MCP SDK `stdio_client` + `ClientSession` lifecycle owner (`McpStdioClient`). Windows process-tree management and cleanup are delegated to the official MCP SDK's `mcp.client.stdio` Windows Job Object implementation (`create_windows_process` / `terminate_windows_process_tree` / `close_process_job`). Captures subprocess stderr into `%LOCALAPPDATA%\OpenTunnel\runtime\opentunnel-stderr-<server_id>-*.log`, enforcing fail-closed protected current-user-only Windows NTFS DACLs (`SetNamedSecurityInfo` + `PROTECTED_DACL_SECURITY_INFORMATION` + `GetFileSecurity` read-back verification via `pywin32`), unlinking on error or normal stop, and cleaning abandoned stderr logs at startup (`cleanup_abandoned_stderr_logs()`).
  - `discovery.py`: Verbatim preservation of `DiscoveredTool` metadata (`title`, `description`, `input_schema`, `output_schema`, `annotations`) and explicit schema warning inspection.
  - `proxy.py`: `OpenTunnelMcpServer` (`mcp.server.lowlevel.server.Server` subclass advertising only `tools.listChanged=True`) and `McpProxy` implementing deterministic collision-safe aggregated tool namespacing (`<server_slug>__<tool_name>`), unmodified per-server tool routing, and live `notifications/tools/list_changed` delivery.
  - `sdk_compat.py`: Dedicated adapter isolating all private MCP Python SDK `2.3.x` attribute accesses (`ServerSession._connection.session_id`, `StreamableHTTPSessionManager._server_instances`, `StreamableHTTPSessionManager._session_owners`). Enforces fail-closed startup verification (`verify_sdk_compatibility()`) pinned to `mcp>=2.3.0,<2.4.0` so unsupported SDK versions or missing private internals fail explicitly rather than degrading session isolation, expiry, or transport termination.
- **`opentunnel.security`**
  - `credentials.py`: `CredentialStore` protocol, `KeyringCredentialStore` (Windows Credential Manager; rejects `FailKeyring`/`NullKeyring` with no plaintext fallback), and `InMemoryCredentialStore` for isolated tests.
  - `authentication.py`: `TokenAuthenticator` generating 256-bit `ot_` tokens, storing 16-byte random salted SHA-256 digests with post-write/post-delete read-back verification, and verifying requests with constant-time `hmac.compare_digest`.
  - `permissions.py`: Loopback-only bind policy (`127.0.0.1` or DNS-verified loopback `localhost`), exact port-bound `Host`/`Origin` allowlists, and request body size constants (`1 MiB` default, `4 MiB` max).
- **`opentunnel.gateway`**
  - `session_registry.py`: Authoritative thread-safe ownership registry mapping `Mcp-Session-Id -> BoundSession(endpoint, RoutingScope, token_generation, timestamps)` with configurable `max_sessions` (default `128`) and idle timeout tracking, validated on every `GET`, `POST`, and `DELETE`.
  - `middleware.py`: Five-layer pure-ASGI stack (no `BaseHTTPMiddleware`) with header log sanitization (`128` printable characters, control-character escaping), bounded `RejectionLogLimiter` (`max_buckets=64`), HTTP framing/smuggling checks (rejecting conflicting `Content-Length` + `Transfer-Encoding` and duplicate framing headers), and idempotent stream-ID SSE tracking.
  - `routes.py`: Builds a fresh Starlette app (`debug=False`), `OpenTunnelMcpServer`, `StreamableHTTPSessionManager` (configured with `max_sessions`, `session_idle_timeout`, `max_request_body_size`, and `TransportSecuritySettings`), verifies SDK compatibility via `verify_sdk_compatibility()`, and mounts `/mcp`, `/servers/{server_id}/mcp`, and `/health`.
  - `server.py`: `GatewayServer` managing exclusive loopback socket pre-binding (`SO_EXCLUSIVEADDRUSE`), deferred imports of `mcp`/`starlette`/`uvicorn` until `start()`, embedded Uvicorn lifecycle on `AsyncRuntimeBridge`, periodic session reconciliation sweeper, and fail-closed `rotate_token_safely()` / `revoke_token_safely()`.
- **`opentunnel.gui`**
  - PySide6 desktop interface (`MainWindow` + 7 section views + reusable widgets/dialogs). All async operations execute on `AsyncRuntimeBridge` and update widgets via queued Qt signals.

---

## 2. Gateway ASGI Middleware Pipeline

Every incoming HTTP request traverses five layers in strict order:

1. **`LocalSecurityMiddleware`**:
   - Rejects requests during shutdown or credential transition (`503`).
   - Validates missing, duplicate, malformed, or disallowed `Host` headers (`421`).
   - Validates `Origin` against exact port-bound loopback origins (`403`) and rejects `OPTIONS` preflights (`405`).
   - Rejects conflicting `Content-Length` + `Transfer-Encoding`, duplicate `Transfer-Encoding`, and duplicate/malformed `Content-Length` (`400`) as ASGI defense-in-depth alongside Uvicorn/`h11`.
   - Enforces streaming request-body size limits across both declared `Content-Length` and chunked bodies (`413`), and attaches `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
2. **`BearerAuthMiddleware`**:
   - Requires a single valid `Authorization: Bearer <token>` header on **every** endpoint including `/health` (`401` on failure) and binds `opentunnel_token_generation` to the ASGI scope.
3. **`SessionOwnershipMiddleware`**:
   - Resolves `RoutingScope` (`/mcp` or `/servers/{server_id}/mcp`), verifies per-server targets exist (`404`), validates existing `Mcp-Session-Id` ownership/route/generation across `GET`, `POST`, and `DELETE` (`404` on mismatch), registers newly admitted sessions on opening `POST`, and closes sessions on `DELETE`.
4. **`ConnectionMonitoringMiddleware`**:
   - Tracks discrete HTTP request totals and registers/closes individual `text/event-stream` SSE streams using unique `stream_id` handles in `finally:`.
5. **Starlette Router -> Official MCP `StreamableHTTPASGIApp` / authenticated `/health`**.

---

## 3. Session Capacity, Idle Expiry & Coordinated Cleanup

- **Session Capacity (`DEFAULT_MAX_ACTIVE_SESSIONS = 128`):** Passed directly to `StreamableHTTPSessionManager(max_sessions=...)`, which serializes opening `POST` admission under `anyio.Lock` and returns `HTTP 503 Service Unavailable` when full without creating excess transports. `SessionRegistry` enforces the matching limit for standalone usage.
- **SDK-Managed Idle Expiry & Reconciliation Sweeper:**
  - `StreamableHTTPSessionManager` runs an `idle_scope` per stateful transport (`session_idle_timeout`, default `1800s`) that fires when no HTTP request or open `GET` SSE stream is in flight, terminating the transport and removing it from `_server_instances`.
  - While the gateway is running, `GatewayServer` runs an async reconciliation sweeper task (`_run_session_sweeper`) that coordinates with `sdk_compat`:
    1. Any session discarded by the SDK is removed from `SessionRegistry` and archived in `ConnectionManager` (`state="closed"`, `reason="idle_timeout"`).
    2. Any session still live in the SDK with an open SSE stream has its `SessionRegistry` activity timestamp refreshed so active streaming clients are never prematurely invalidated.
    3. Any idle non-streaming session past `session_idle_timeout + 0.15s` grace is terminated through `terminate_session_transport()` first, then removed from both registries.
  - On `GatewayServer.stop()` or startup failure cleanup, `_stop_sweeper()` cancels and awaits the sweeper task before terminating transports and unwinding Uvicorn. Every restart constructs a fresh `StreamableHTTPSessionManager` and sweeper task.

---

## 4. Application Startup & Shutdown Lifecycle

1. **Startup:** `main.py` cleans up abandoned `opentunnel-stderr-*.log` files in `%LOCALAPPDATA%\OpenTunnel\runtime\`, loads validated `config.json`, initializes `KeyringCredentialStore`, and shows `MainWindow` without eagerly importing `mcp`, `starlette`, or `uvicorn` (keeping cold desktop startup ~`2–3s`).
2. **Token Rotation / Revocation:** Stops accepting requests, cancels the sweeper, actively terminates all live SDK session transports and SSE streams, invalidates `SessionRegistry` and `ConnectionManager`, performs verified OS keyring mutation (staying stopped on keyring failure), and restarts with a fresh session manager only if rotation succeeded and the gateway was previously running.
3. **Application Close:** `MainWindow.closeEvent()` runs `AsyncRuntimeBridge.shutdown()` in strict order:
   1. `GatewayServer.stop()` (cancel sweeper, terminate transports/SSE streams, shut down Uvicorn, close exclusive loopback socket).
   2. `ServerManager.stop_all()` (gracefully close all stdio MCP sessions; MCP SDK Job Object terminates child process trees on Windows; stderr temp files unlinked).
   3. Stop and join the background `asyncio` event loop thread.
