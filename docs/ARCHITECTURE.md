# OpenTunnel Architecture

This document describes the implemented architecture of OpenTunnel (`v0.1.0.dev0`, Phases 1–4).

---

## 1. Layered Module Structure

OpenTunnel enforces clean boundaries between presentation, application state, upstream MCP execution, HTTP gateway routing/security, and persistence:

```text
PySide6 GUI (Main thread)
   │  Qt queued signals / non-blocking Future callbacks
   ▼
Application Layer (AppState, AsyncRuntimeBridge)
   ├── Core Layer (ServerManager, HealthMonitor, ConnectionManager)
   ├── Configuration Layer (AppSettings, ServerConfig, ConfigStorage)
   ├── Security Layer (KeyringCredentialStore, TokenAuthenticator, permissions)
   ├── Logging Layer (LogStore + secret redaction)
   ├── MCP Layer (McpStdioClient, discovery, McpProxy, sdk_compat)
   └── Gateway Layer (GatewayServer, routes, pure-ASGI middleware, SessionRegistry)
```

### Module Responsibilities

- **`opentunnel.application`**:
  - `events.py`: Thread-safe `AppState` holding settings, configured servers, live server runtime state, gateway status, auth token state, and observer hooks.
  - `lifecycle.py`: `AsyncRuntimeBridge` owning a single dedicated background `asyncio` event loop thread and enforcing strict ordered shutdown (`GatewayServer.stop()` -> `ServerManager.stop_all()` -> loop teardown).
- **`opentunnel.configuration`**:
  - `settings.py`: Frozen dataclasses (`GatewaySettings`, `ServerConfig`, `AppSettings`) with strict schema validation (loopback-only gateway host, non-privileged port bounds, control-character checks, non-empty executable validation).
  - `storage.py`: Atomic JSON persistence (`temp file -> flush/fsync -> os.replace`), automatic timestamped quarantine backup on corrupt JSON, and non-secret export/restore backups.
- **`opentunnel.core`**:
  - `server_manager.py`: Manages stdio MCP server lifecycle (start, stop, restart, aborting in-progress startups, concurrent health checks, crash notifications, and per-server isolation).
  - `health_monitor.py`: Periodic background health check scheduler.
  - `connection_manager.py`: Thread-safe telemetry tracking active MCP sessions, active SSE streams, discrete HTTP request counts (`total`, `completed`, `rejected`, `failed`), and bounded historical sessions (without recording tokens, hashes, or request payloads).
- **`opentunnel.mcp`**:
  - `transports.py`: Validated stdio launch parameters, `shell=False`, strict environment variable allowlisting, and Windows process-tree termination (`taskkill /T /F` fallback after graceful shutdown).
  - `client.py`: Official MCP SDK `stdio_client` + `ClientSession` wrapper with isolated stderr capture, cancellation cleanup, tool discovery, and tool invocation.
  - `discovery.py`: Verbatim preservation of `DiscoveredTool` metadata (`title`, `description`, `input_schema`, `output_schema`, `annotations`) and explicit schema warning inspection.
  - `proxy.py`: `OpenTunnelMcpServer` (subclass of `mcp.server.lowlevel.server.Server` advertising only `tools.listChanged=True`) and `McpProxy` handling deterministic collision-safe aggregated namespacing (`<server_slug>__<tool_name>`), per-server unmodified tool routing, and live `notifications/tools/list_changed` delivery.
  - `sdk_compat.py`: Dedicated adapter isolating internal MCP Python SDK `2.3.x` attribute access (`Connection.session_id` extraction and active transport termination).
- **`opentunnel.gateway`**:
  - `session_registry.py`: Explicit ownership ledger mapping `Mcp-Session-Id -> BoundSession(endpoint, RoutingScope, token_generation, timestamps)` validated on every `GET`, `POST`, and `DELETE`.
  - `middleware.py`: Pure-ASGI middleware stack (no `BaseHTTPMiddleware`, preserving unbuffered SSE streams and streaming body limits).
  - `routes.py`: Constructs a fresh Starlette app, `OpenTunnelMcpServer`, `StreamableHTTPSessionManager`, and `StreamableHTTPASGIApp` mounting `/mcp`, `/servers/{server_id}/mcp`, and `/health`.
  - `server.py`: `GatewayServer` managing exclusive loopback socket pre-binding (`SO_EXCLUSIVEADDRUSE`), deferred heavy imports (`mcp`/`starlette`/`uvicorn`) until gateway start, embedded Uvicorn lifecycle on `AsyncRuntimeBridge`, and fail-closed token rotation/revocation transitions.
- **`opentunnel.security`**:
  - `credentials.py`: `CredentialStore` protocol, `KeyringCredentialStore` (Windows Credential Manager, rejects Fail/Null backends, no plaintext fallback), and `InMemoryCredentialStore` (tests).
  - `authentication.py`: `TokenAuthenticator` generating 256-bit `ot_` tokens, storing 16-byte random salted SHA-256 digests with read-back verification, and validating tokens with `hmac.compare_digest`.
  - `permissions.py`: Loopback-only bind policy validation, exact port-bound allowed `Host` / `Origin` sets, and request body size constants.
- **`opentunnel.gui`**:
  - PySide6 dark-mode desktop interface. All background mutations run on `AsyncRuntimeBridge` and update widgets via Qt queued signals so the GUI thread never blocks.

---

## 2. Gateway ASGI Middleware Order

Every HTTP request entering Uvicorn passes through four pure-ASGI middleware layers in strict order:

1. **`LocalSecurityMiddleware`**: Rejects requests during shutdown (`503`), validates missing/malformed/duplicate `Host` headers against exact `127.0.0.1:<port>` / `localhost:<port>`, validates `Origin` and rejects foreign CORS preflights (`403`), and enforces streaming request-body size limits (default `1 MiB`, max `4 MiB`, returning `413` on both `Content-Length` and chunked bodies).
2. **`BearerAuthMiddleware`**: Requires a single valid `Authorization: Bearer <token>` header on **every** route including `/health`, verified in constant time against the active salted SHA-256 digest (`401` on failure). Attaches the verified `token_generation` to the ASGI scope.
3. **`SessionOwnershipMiddleware`**: Parses `RoutingScope` (`/mcp` or `/servers/{server_id}/mcp`), verifies the target server exists (`404` if unknown), enforces explicit `Mcp-Session-Id` ownership and token-generation matching on every `GET`, `POST`, and `DELETE` via `SessionRegistry`, registers newly initialized sessions on opening `POST`, and closes sessions on `DELETE`.
4. **`ConnectionMonitoringMiddleware`**: Records discrete HTTP request totals, tracks live `text/event-stream` SSE stream opens/closes, and updates `ConnectionManager` on completion or error.
5. **Starlette Router -> Official MCP `StreamableHTTPASGIApp` / `/health`**.

---

## 3. Process & Shutdown Lifecycle

1. **Startup:** `MainWindow` loads validated JSON settings, verifies OS keyring availability without importing `mcp`/`starlette`/`uvicorn` (keeping cold desktop startup fast), and starts `AsyncRuntimeBridge` on demand.
2. **Gateway Start:** `GatewayServer.start()` validates bind policy and credential status (fail-closed), pre-binds an exclusive loopback TCP socket, lazily initializes `McpProxy` and the Starlette/Uvicorn stack, and transitions to `running` once Uvicorn signals ready.
3. **Token Rotation / Revocation:** `GatewayServer.rotate_token_safely()` and `revoke_token_safely()` stop accepting new requests, actively terminate live `StreamableHTTPSessionManager` transports and open SSE streams, invalidate `SessionRegistry` entries, perform verified keyring updates (staying stopped on keyring failure), and restart with a fresh session manager only if rotation succeeded and the gateway was previously running.
4. **Application Close:** `MainWindow.closeEvent()` triggers `AsyncRuntimeBridge.shutdown()` in strict order:
   1. Stop `GatewayServer` (terminate active sessions/SSE streams, unwind Uvicorn lifespan, close socket).
   2. Stop all running stdio MCP servers via `ServerManager.stop_all()` (graceful shutdown + Windows process-tree cleanup).
   3. Stop and join the background `asyncio` event loop thread.
