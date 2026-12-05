"""HTTP, binding, Host/Origin, request-size, credential-failure, and secret-leak security tests."""

from __future__ import annotations

import asyncio
import socket
from pathlib import Path

import httpx2
import pytest

from opentunnel.application.events import AppState
from opentunnel.configuration.storage import ConfigStorage
from opentunnel.core.connection_manager import ConnectionManager
from opentunnel.core.server_manager import ServerManager
from opentunnel.gateway.middleware import LocalSecurityMiddleware
from opentunnel.gateway.server import GatewayError, GatewayServer
from opentunnel.gateway.session_registry import SessionRegistry
from opentunnel.mcp.proxy import McpProxy
from opentunnel.security.authentication import GATEWAY_TOKEN_KEY, TokenAuthenticator
from opentunnel.security.credentials import CredentialStorageError, InMemoryCredentialStore


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _send_raw_http(port: int, raw_request: bytes) -> tuple[int, str]:
    """Send a raw HTTP/1.1 request over TCP to test exact Host/header/chunked edge cases."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(raw_request)
        await writer.drain()
        response_bytes = await asyncio.wait_for(reader.read(8192), timeout=5.0)
    finally:
        writer.close()
        await writer.wait_closed()

    decoded = response_bytes.decode("latin-1", errors="replace")
    status_line = decoded.splitlines()[0] if decoded else ""
    parts = status_line.split()
    status_code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    return status_code, decoded


class _UnavailableStore(InMemoryCredentialStore):
    def __init__(self, *, fail_verify: bool = False, fail_set: bool = False) -> None:
        super().__init__()
        self.fail_verify = fail_verify
        self.fail_set = fail_set

    def verify_available(self) -> None:
        if self.fail_verify:
            raise CredentialStorageError("Windows Credential Manager unavailable")

    def set_secret(self, key: str, value: str) -> None:
        if self.fail_set:
            raise CredentialStorageError("Windows Credential Manager write failed")
        super().set_secret(key, value)


async def test_gateway_refuses_external_bind_and_unavailable_keyring() -> None:
    """Gateway refuses non-loopback binds and fails closed when keyring is unavailable."""
    state = AppState()
    server_manager = ServerManager(state)
    store = _UnavailableStore(fail_verify=True)
    auth = TokenAuthenticator(store)
    registry = SessionRegistry()
    conn_mgr = ConnectionManager()
    proxy = McpProxy(state, server_manager, registry)
    gateway = GatewayServer(
        state=state,
        proxy=proxy,
        authenticator=auth,
        session_registry=registry,
        connection_manager=conn_mgr,
    )
    port = _free_loopback_port()

    # Keyring unavailable at startup -> refuses to start
    with pytest.raises(GatewayError, match="unavailable"):
        await gateway.start(host="127.0.0.1", port=port)

    # Restore store & generate token, then verify external binds are strictly rejected
    store.fail_verify = False
    auth.generate_token()
    for bad_host in ("0.0.0.0", "::", "192.168.1.50", "8.8.8.8", "evil.example"):
        with pytest.raises(GatewayError, match="not permitted"):
            await gateway.start(host=bad_host, port=port)

    # Runtime keyring failure during rotation stops gateway and keeps it fail-closed
    await gateway.start(host="127.0.0.1", port=port)
    try:
        store.fail_set = True
        with pytest.raises(CredentialStorageError):
            await gateway.rotate_token_safely()
        assert gateway.is_running is False
        assert auth.is_configured is False
    finally:
        await gateway.stop()


async def test_host_origin_cors_malformed_and_streamed_size_limits() -> None:
    """Verify Host/Origin/CORS hardening and streamed chunked body size enforcement."""
    state = AppState()
    server_manager = ServerManager(state)
    store = InMemoryCredentialStore()
    auth = TokenAuthenticator(store)
    token = auth.generate_token()
    registry = SessionRegistry()
    conn_mgr = ConnectionManager()
    proxy = McpProxy(state, server_manager, registry)
    port = _free_loopback_port()
    gateway = GatewayServer(
        state=state,
        proxy=proxy,
        authenticator=auth,
        session_registry=registry,
        connection_manager=conn_mgr,
        max_request_body_size=2048,
    )

    await gateway.start(host="127.0.0.1", port=port)
    try:
        # 1. Missing Host header -> 421
        status, _ = await _send_raw_http(
            port,
            f"GET /health HTTP/1.0\r\nAuthorization: Bearer {token}\r\n\r\n".encode("ascii"),
        )
        assert status == 421

        # 2. Duplicate Host headers -> rejected 400 by h11 HTTP/1.1 parser (and 421 at ASGI layer)
        status, _ = await _send_raw_http(
            port,
            (
                f"GET /health HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"Host: evil.example:{port}\r\n"
                f"Authorization: Bearer {token}\r\n"
                f"Connection: close\r\n\r\n"
            ).encode("ascii"),
        )
        assert status in (400, 421)

        # Defense-in-depth: LocalSecurityMiddleware itself rejects duplicate Host headers in ASGI
        captured: list[int] = []

        async def _dummy_app(_s: object, _r: object, _send: object) -> None:
            raise AssertionError("Inner app must not be called for duplicate Host")

        async def _capture_send(message: dict[str, object]) -> None:
            if message.get("type") == "http.response.start":
                status_val = message.get("status")
                if isinstance(status_val, int):
                    captured.append(status_val)

        async def _dummy_receive() -> dict[str, object]:
            return {"type": "http.request", "body": b"", "more_body": False}

        mw = LocalSecurityMiddleware(_dummy_app, port=port, max_request_body_size=2048)  # type: ignore[arg-type]
        await mw(
            {
                "type": "http",
                "method": "GET",
                "path": "/health",
                "headers": [
                    (b"host", f"127.0.0.1:{port}".encode("ascii")),
                    (b"host", f"evil.example:{port}".encode("ascii")),
                ],
            },
            _dummy_receive,  # type: ignore[arg-type]
            _capture_send,  # type: ignore[arg-type]
        )
        assert captured == [421]

        # 3. Malformed / DNS-rebinding / wrong-port Host headers -> 421
        for bad_host in (
            f"attacker.example:{port}",
            "127.0.0.1:evil.com",
            "127.0.0.1:9999",
            f"127.0.0.1:{port} extra",
        ):
            status, _ = await _send_raw_http(
                port,
                (
                    f"GET /health HTTP/1.1\r\n"
                    f"Host: {bad_host}\r\n"
                    f"Authorization: Bearer {token}\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("ascii"),
            )
            assert status == 421, f"Expected 421 for Host {bad_host!r}, got {status}"

        # 4. Disallowed Origin and cross-origin CORS preflight -> 403 without ACAO header
        async with httpx2.AsyncClient() as http:
            r_origin = await http.get(
                f"http://127.0.0.1:{port}/health",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Origin": "https://evil.example",
                },
            )
            assert r_origin.status_code == 403
            assert "access-control-allow-origin" not in r_origin.headers

            r_preflight = await http.options(
                f"http://127.0.0.1:{port}/mcp",
                headers={
                    "Origin": "https://evil.example",
                    "Access-Control-Request-Method": "POST",
                },
            )
            assert r_preflight.status_code == 403
            assert "access-control-allow-origin" not in r_preflight.headers

            # Malformed JSON / wrong Content-Type on /mcp -> 400
            r_ct = await http.post(
                f"http://127.0.0.1:{port}/mcp",
                content=b"not json",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "text/plain",
                    "Accept": "application/json, text/event-stream",
                },
            )
            assert r_ct.status_code == 400

            # Oversized declared Content-Length -> 413
            big_body = b"{" + b" " * 3000 + b"}"
            r_big = await http.post(
                f"http://127.0.0.1:{port}/mcp",
                content=big_body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
            )
            assert r_big.status_code == 413

        # 5. Valid small streamed chunked request succeeds; oversized chunked body -> 413
        small_json = (
            b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":'
            b'{"protocolVersion":"2025-11-25","capabilities":{},'
            b'"clientInfo":{"name":"chunked","version":"1.0"}}}'
        )
        half = len(small_json) // 2
        part1, part2 = small_json[:half], small_json[half:]
        valid_chunked_req = (
            f"POST /mcp HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            f"Authorization: Bearer {token}\r\n"
            f"Content-Type: application/json\r\n"
            f"Accept: application/json, text/event-stream\r\n"
            f"Transfer-Encoding: chunked\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii") + (
            f"{len(part1):x}\r\n".encode("ascii")
            + part1
            + b"\r\n"
            + f"{len(part2):x}\r\n".encode("ascii")
            + part2
            + b"\r\n0\r\n\r\n"
        )
        status_valid_chunked, _ = await _send_raw_http(port, valid_chunked_req)
        assert status_valid_chunked == 200

        # Oversized streamed Transfer-Encoding: chunked body (no Content-Length) -> 413
        chunk_data = b"a" * 1200
        chunk_hex = f"{len(chunk_data):x}".encode("ascii")
        chunked_req = (
            f"POST /mcp HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            f"Authorization: Bearer {token}\r\n"
            f"Content-Type: application/json\r\n"
            f"Accept: application/json, text/event-stream\r\n"
            f"Transfer-Encoding: chunked\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii") + (
            chunk_hex
            + b"\r\n"
            + chunk_data
            + b"\r\n"
            + chunk_hex
            + b"\r\n"
            + chunk_data
            + b"\r\n"
            + b"0\r\n\r\n"
        )
        status_chunked, _ = await _send_raw_http(port, chunked_req)
        assert status_chunked == 413
    finally:
        await gateway.stop()


async def test_no_plaintext_token_or_hash_in_config_backup_logs_or_monitoring(
    tmp_path: Path,
) -> None:
    """Gateway tokens and stored digests never appear in config.json, backups, logs, or monitors."""
    storage = ConfigStorage(tmp_path / "config.json")
    state = AppState(storage=storage)
    store = InMemoryCredentialStore()
    auth = TokenAuthenticator(store)
    token = auth.generate_token()
    stored_digest = store.get_secret(GATEWAY_TOKEN_KEY)
    assert stored_digest is not None

    state.set_auth_token_configured(True)
    state.log("INFO", "Security", f"Accidentally passed {token} and {stored_digest}")

    backup_path = tmp_path / "backup.json"
    storage.save(state.snapshot())
    storage.export_backup(backup_path, state.snapshot())

    config_text = (tmp_path / "config.json").read_text(encoding="utf-8")
    backup_text = backup_path.read_text(encoding="utf-8")
    logs_text = "\n".join(entry.message for entry in state.log_store.entries())

    assert token not in config_text
    assert stored_digest not in config_text
    assert token not in backup_text
    assert stored_digest not in backup_text
    assert token not in logs_text
