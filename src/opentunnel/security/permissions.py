"""Strict localhost-only network policy enforcement for the OpenTunnel gateway."""

from __future__ import annotations

import ipaddress
import socket

from opentunnel.configuration.settings import MAX_GATEWAY_PORT, MIN_GATEWAY_PORT

DEFAULT_MAX_REQUEST_BODY_SIZE = 1 * 1024 * 1024  # 1 MiB
MAX_CONFIGURABLE_REQUEST_BODY_SIZE = 4 * 1024 * 1024  # 4 MiB


class GatewayBindPolicyError(ValueError):
    """Raised when a requested gateway bind address violates localhost-only MVP policy."""


def validate_gateway_bind_host(host: str) -> str:
    """Validate that host is strictly local loopback ('127.0.0.1' or verified 'localhost').

    Explicitly rejects '0.0.0.0', '::', LAN addresses, public IPs, and arbitrary hostnames.
    """
    if not isinstance(host, str) or not host.strip():
        raise GatewayBindPolicyError("Gateway bind host must be a non-empty loopback address.")

    if host != host.strip() or any(ch.isspace() or ord(ch) < 32 for ch in host):
        raise GatewayBindPolicyError(
            "Gateway bind host contains invalid whitespace or control chars."
        )

    normalized = host.lower()
    if normalized == "127.0.0.1":
        return "127.0.0.1"

    if normalized == "localhost":
        try:
            infos = socket.getaddrinfo("localhost", None, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise GatewayBindPolicyError(
                f"Failed to resolve 'localhost' to verify loopback binding: {exc}"
            ) from exc

        if not infos:
            raise GatewayBindPolicyError("Failed to resolve 'localhost' to a loopback address.")

        for info in infos:
            sockaddr = info[4]
            ip_str = str(sockaddr[0])
            try:
                ip_obj = ipaddress.ip_address(ip_str)
            except ValueError as exc:
                raise GatewayBindPolicyError(
                    f"Unexpected non-IP resolution for 'localhost': {ip_str!r}"
                ) from exc
            if not ip_obj.is_loopback:
                raise GatewayBindPolicyError(
                    f"'localhost' resolved to non-loopback address {ip_str!r}; binding refused."
                )
        return "127.0.0.1"

    raise GatewayBindPolicyError(
        f"Gateway bind host {host!r} is not permitted. Only '127.0.0.1' or loopback-verified "
        "'localhost' are allowed; external, wildcard ('0.0.0.0', '::'), and LAN binds are blocked."
    )


def validate_gateway_port(port: int) -> int:
    """Validate that gateway port is within the permitted non-privileged local range."""
    if isinstance(port, bool) or not isinstance(port, int):
        raise GatewayBindPolicyError("Gateway port must be an integer.")
    if not (MIN_GATEWAY_PORT <= port <= MAX_GATEWAY_PORT):
        raise GatewayBindPolicyError(
            f"Gateway port must be between {MIN_GATEWAY_PORT} and {MAX_GATEWAY_PORT}."
        )
    return port


def build_allowed_hosts(port: int) -> frozenset[str]:
    """Return exact allowed HTTP Host header values for the active localhost port."""
    valid_port = validate_gateway_port(port)
    return frozenset({f"127.0.0.1:{valid_port}", f"localhost:{valid_port}"})


def build_allowed_origins(port: int) -> frozenset[str]:
    """Return exact allowed HTTP Origin header values for the active localhost port."""
    valid_port = validate_gateway_port(port)
    return frozenset({f"http://127.0.0.1:{valid_port}", f"http://localhost:{valid_port}"})
