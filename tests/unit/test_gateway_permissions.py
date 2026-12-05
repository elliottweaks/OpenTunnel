"""Unit tests for strict localhost-only gateway bind policy and Host/Origin allowlists."""

from __future__ import annotations

import socket

import pytest

from opentunnel.security.permissions import (
    GatewayBindPolicyError,
    build_allowed_hosts,
    build_allowed_origins,
    validate_gateway_bind_host,
    validate_gateway_port,
)


def test_validate_gateway_bind_host_allows_loopback() -> None:
    """127.0.0.1 and loopback-verified localhost are accepted and normalized to 127.0.0.1."""
    assert validate_gateway_bind_host("127.0.0.1") == "127.0.0.1"
    assert validate_gateway_bind_host("localhost") == "127.0.0.1"
    assert validate_gateway_bind_host("LOCALHOST") == "127.0.0.1"


@pytest.mark.parametrize(
    "forbidden_host",
    [
        "",
        "   ",
        " 127.0.0.1",
        "127.0.0.1\n",
        "0.0.0.0",
        "::",
        "192.168.1.50",
        "10.0.0.5",
        "8.8.8.8",
        "example.com",
        "127.0.0.1.evil.com",
    ],
)
def test_validate_gateway_bind_host_rejects_non_loopback(forbidden_host: str) -> None:
    """Wildcard, LAN, public, malformed, and arbitrary hostnames are explicitly refused."""
    with pytest.raises(GatewayBindPolicyError):
        validate_gateway_bind_host(forbidden_host)


def test_validate_localhost_rejects_poisoned_non_loopback_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If 'localhost' ever resolves to a non-loopback IP, binding is refused."""

    def fake_getaddrinfo(*_args: object, **_kwargs: object) -> list[object]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.10", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(GatewayBindPolicyError, match="non-loopback"):
        validate_gateway_bind_host("localhost")


def test_allowed_hosts_and_origins_are_exact_port_bound() -> None:
    """Allowed Host and Origin sets strictly bind to the configured localhost port."""
    assert validate_gateway_port(8765) == 8765
    assert build_allowed_hosts(8765) == frozenset({"127.0.0.1:8765", "localhost:8765"})
    assert build_allowed_origins(8765) == frozenset(
        {"http://127.0.0.1:8765", "http://localhost:8765"}
    )

    with pytest.raises(GatewayBindPolicyError):
        validate_gateway_port(80)
    with pytest.raises(GatewayBindPolicyError):
        validate_gateway_port(70000)


def test_gui_import_defers_heavy_gateway_dependencies() -> None:
    """Importing MainWindow and GatewayServer does not eagerly import mcp, starlette, or uvicorn."""
    import subprocess
    import sys

    probe = (
        "import sys; "
        "import opentunnel.gui.main_window; "
        "loaded = [m for m in ('mcp', 'starlette', 'uvicorn') if m in sys.modules]; "
        "assert not loaded, f'Unexpected eager imports: {loaded}'"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
