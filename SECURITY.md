# Security Policy

> **Important Notice:** OpenTunnel (`v0.1.0-alpha.1` / `0.1.0a1`) is an **early-stage open-source developer preview**. It has **not** undergone an independent external security audit and is **not** production-ready.

---

## 1. Implemented Security Controls

- **Localhost-Only Gateway Policy:** The Streamable HTTP gateway only allows binding to `127.0.0.1` or DNS-verified loopback `localhost`, using exclusive socket binding (`SO_EXCLUSIVEADDRUSE` on Windows). Wildcard (`0.0.0.0`, `::`), LAN, and public bindings are refused at both the configuration layer and the gateway engine layer.
- **Mandatory Bearer Authentication:** Every gateway endpoint—including `/health`—requires a valid `Authorization: Bearer <token>` header.
- **Windows Credential Manager Token Storage:**
  - Tokens use 256 bits of OS cryptographic randomness (`secrets.token_urlsafe(32)` with `ot_` prefix).
  - Plaintext tokens are revealed once in `TokenRevealDialog` and scrubbed from widget memory on close.
  - Only a 16-byte randomly salted SHA-256 digest is persisted in **Windows Credential Manager** via `keyring` (verified with post-write and post-delete read-back).
  - Verification uses constant-time `hmac.compare_digest`.
  - If OS credential storage is unavailable or resolves to a non-secure `FailKeyring`/`NullKeyring` backend, OpenTunnel **fails closed** (refuses gateway startup and credential mutations with zero plaintext fallback).
  - Token rotation and revocation actively terminate existing MCP sessions and open SSE streams before restarting or stopping the gateway.
- **Explicit Session Isolation & Resource Limits:**
  - Every `Mcp-Session-Id` is bound in `SessionRegistry` to its originating endpoint, routing scope (`/mcp` vs `/servers/{server_id}/mcp`), and active token generation, and validated on every `GET`, `POST`, and `DELETE`.
  - Concurrent active sessions are bounded (`128` by default, returning `HTTP 503` when exhausted), and idle non-streaming sessions are expired in coordination with the official MCP SDK.
- **HTTP, DNS Rebinding & Log-Flooding Protections:**
  - Exact port-bound `Host` and `Origin` validation, foreign `OPTIONS` preflight rejection, and ASGI rejection of conflicting `Content-Length` + `Transfer-Encoding` and duplicate framing headers.
  - Streaming request-body size enforcement (`1 MiB` default, `4 MiB` max) across both `Content-Length` and chunked bodies.
  - Malformed `Host`/`Origin` values are sanitized (control characters escaped, capped at `128` printable characters) and repetitive rejection logs are rate-limited with bounded memory (`max_buckets=64`) without weakening HTTP rejections.
- **Subprocess Safety & Protected Runtime Stderr Files:**
  - Upstream MCP servers are executed with `shell=False`, validated executable/working-directory paths, allowlisted environment inheritance, and Windows Job Object process-tree cleanup via the official MCP SDK.
  - Temporary subprocess stderr logs live in `%LOCALAPPDATA%\OpenTunnel\runtime\` with a **verified protected current-user-only Windows NTFS DACL** (`SetNamedSecurityInfo` + `PROTECTED_DACL_SECURITY_INFORMATION` + `GetFileSecurity` read-back verification). If restrictive ACL setup or verification fails, server startup **fails closed** and immediately unlinks any created temp file. Abandoned stderr logs from crashes are cleaned up at application startup.
- **Configuration & Backup Safety:**
  - `config.json` and backup imports enforce a `2 MiB` file-size ceiling before reading into memory.
  - **Default configuration backups exclude all upstream server `env_vars` values**, preserving variable names only so exporting or sharing backups does not leak third-party API keys.
- **Pinned MCP SDK Compatibility:** OpenTunnel pins `mcp>=2.3.0,<2.4.0` and performs fail-closed startup verification (`verify_sdk_compatibility()`) in `src/opentunnel/mcp/sdk_compat.py` so unsupported SDK versions or renamed internal session attributes cannot silently break session isolation, expiry, or transport termination.
- **Secret Redaction:** Activity logs, stderr diagnostics, error banners, diagnostics summaries, and connection monitoring records redact bearer tokens, `ot_` tokens, passwords, and configured server environment values.

---

## 2. Threat Model & Known Limitations

Be aware of the following honest security boundaries in the current release:

1. **Upstream MCP Server `env_vars` in Local `config.json`:** While OpenTunnel's gateway bearer token is stored only as a salted digest in Windows Credential Manager, configured upstream server `env_vars` (which may contain third-party API keys) are currently persisted locally in `%LOCALAPPDATA%\OpenTunnel\config.json`. Those values are **excluded** from default configuration backups, and users must re-enter them manually after restoring a backup.
2. **Windows Clipboard Retention:** Copying a newly generated bearer token from `TokenRevealDialog` places it into the Windows clipboard. If Windows Clipboard History or cloud clipboard sync is enabled on your machine, the copied token may persist there until manually cleared or overwritten.
3. **Untrusted Local MCP Subprocesses:** Each configured MCP server executes locally with your Windows user privileges. OpenTunnel does not OS-sandbox or containerize MCP server subprocesses; only configure MCP servers you trust.
4. **Same-User / Elevated Local Processes:** Localhost binding (`127.0.0.1`), bearer tokens, and current-user-only NTFS DACLs protect against network attackers and other non-privileged local Windows accounts, but cannot defend against malicious code already running under your own Windows user account or elevated `Administrator`/`SYSTEM` privileges.
5. **No Remote Exposure or TLS Gateway:** Public internet exposure, TLS termination, remote tunnelling, NAT traversal, and internet-facing rate limiting are **not** supported. Do not reverse-proxy or port-forward OpenTunnel onto untrusted networks.
6. **No Independent External Audit Yet:** Security controls have been verified through internal code reviews and automated tests, not an independent third-party audit.

---

## 3. Reporting a Security Vulnerability

- **Do not** disclose potential security vulnerabilities in public issues, pull requests, or discussions before a fix is available.
- Once a public repository and private reporting channel are configured, report vulnerabilities privately via GitHub's **Private Vulnerability Reporting** (*Security* tab -> *Report a vulnerability*) or the designated maintainer security contact published with the repository.
- Please include:
  - OpenTunnel version / commit hash, OS version, and Python version
  - Clear reproduction steps and affected component
  - Impact assessment and any suggested remediation

Maintainers aim to acknowledge private reports promptly, investigate root causes transparently, and publish fixes with regression tests.
