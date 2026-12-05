# Security Policy

> **Important Notice:** OpenTunnel (`v0.1.0.dev0`) is an early-development pre-alpha application. It has undergone focused internal security testing across Phases 1–4, but it has **not** yet completed an independent external security audit and should not be deployed in high-risk production environments.

---

## 1. Security Architecture & Implemented Controls

OpenTunnel is designed around defense-in-depth for local MCP server management:

- **Localhost-Only Gateway Policy:** The Streamable HTTP gateway only permits binding to `127.0.0.1` or DNS-verified loopback `localhost`. Wildcard (`0.0.0.0`, `::`), LAN, and public bindings are rejected at both configuration validation and gateway startup.
- **Mandatory Bearer Authentication:** Every HTTP endpoint—including `/health`—requires a valid `Authorization: Bearer <token>` header.
- **Cryptographic Token & Keyring Storage:**
  - Tokens use 256 bits of OS cryptographic randomness (`secrets.token_urlsafe(32)` with `ot_` prefix).
  - Plaintext tokens are revealed once in `TokenRevealDialog` and scrubbed from widget memory on close.
  - Only a fresh 16-byte random salted SHA-256 digest is persisted in **Windows Credential Manager** via `keyring`.
  - Verification uses constant-time `hmac.compare_digest`.
  - If OS credential storage is unavailable or uses a non-secure Fail/Null backend, OpenTunnel **fails closed** (refuses gateway startup and token mutations without falling back to plaintext files).
  - Token rotation and revocation actively terminate existing MCP sessions and open SSE streams so previous tokens cannot continue accessing upstream tools.
- **Explicit Session Isolation:** Every `Mcp-Session-Id` is bound in `SessionRegistry` to its originating endpoint, routing scope (`/mcp` vs `/servers/{server_id}/mcp`), and active token generation, and validated on every `GET`, `POST`, and `DELETE` request.
- **HTTP & DNS Rebinding Protections:**
  - Strict port-bound `Host` and `Origin` header validation.
  - Duplicate/malformed `Host` header rejection and foreign CORS preflight rejection.
  - Streaming request-body size enforcement (1 MiB default, 4 MiB maximum) across both `Content-Length` and chunked requests.
- **Subprocess Safety:**
  - Commands are executed with `shell=False` and validated executable/working-directory paths.
  - Subprocess environments use a strict allowlist (only safe Windows runtime baseline variables plus user-approved server variables).
  - One failing or crashing MCP server is isolated and cannot crash OpenTunnel or disrupt unrelated servers.
- **Secret Redaction:** Activity logs, stderr capture, error banners, diagnostics exports, and connection monitoring records redact bearer tokens, `ot_` tokens, passwords, and configured server environment values.

---

## 2. Threat Model & Known Limitations

- **Local Untrusted MCP Servers:** Every configured MCP server runs locally under your Windows user account. OpenTunnel does not sandbox MCP server processes at the OS/container level; only add servers you trust.
- **Same-User Local Processes:** Binding to `127.0.0.1` restricts network reachability to the local machine, and bearer tokens prevent unauthenticated local access. However, another malicious process running with the same Windows user privileges may access Windows Credential Manager or process memory.
- **No Remote / Public Exposure:** TLS termination, public network binding, rate limiting for untrusted networks, and remote tunnelling are intentionally out of scope for the current release. Do not reverse-proxy or port-forward OpenTunnel onto the public internet.
- **Tools-Only Scope:** Only MCP `tools` are currently proxied by the gateway; `resources` and `prompts` proxying is not implemented.

---

## 3. Reporting a Vulnerability

If you discover a security vulnerability in OpenTunnel:

1. **Do not** disclose the vulnerability in a public GitHub issue before a fix is available.
2. Use GitHub's **Private Vulnerability Reporting** ("Security" tab -> "Report a vulnerability") on the repository, or contact the project maintainers privately.
3. Include clear reproduction steps, affected version/commit, impact assessment, and any suggested remediation.

We aim to acknowledge reports promptly, investigate root causes transparently, and release fixes with clear advisories and regression tests.
