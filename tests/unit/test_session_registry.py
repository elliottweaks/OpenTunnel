"""Unit tests for explicit MCP session ownership and cross-route isolation."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest
from mcp.server.session import ServerSession

from opentunnel.gateway.session_registry import (
    RoutingScope,
    SessionOwnershipError,
    SessionRegistry,
    bind_validated_session,
    current_validated_session,
)


def test_routing_scope_parsing_and_validation() -> None:
    """RoutingScope parses /mcp and /servers/{id}/mcp and rejects unsupported paths."""
    agg = RoutingScope.from_path("/mcp")
    assert agg == RoutingScope.aggregated()
    assert agg.is_aggregated is True
    assert agg.server_id is None

    scoped = RoutingScope.from_path("/servers/srv_123/mcp")
    assert scoped == RoutingScope.for_server("srv_123")
    assert scoped.is_aggregated is False
    assert scoped.server_id == "srv_123"

    with pytest.raises(ValueError, match="Unsupported MCP endpoint"):
        RoutingScope.from_path("/servers/srv_123/other")
    with pytest.raises(ValueError, match="Invalid server_id"):
        RoutingScope.for_server("../escape")


def test_session_ownership_validates_get_post_delete_and_blocks_cross_route() -> None:
    """Sessions validate across GET/POST/DELETE and reject cross-route and cross-server reuse."""
    registry = SessionRegistry(session_idle_timeout_seconds=60.0)
    scope_a = RoutingScope.for_server("server-a")
    scope_agg = RoutingScope.aggregated()

    registry.register_session("sess-a-1234", scope=scope_a, token_generation=1)
    registry.register_session("sess-agg-5678", scope=scope_agg, token_generation=1)

    for method in ("GET", "POST", "DELETE"):
        bound = registry.validate_request(
            "sess-a-1234",
            endpoint="/servers/server-a/mcp",
            method=method,
            token_generation=1,
        )
        assert bound.scope == scope_a

        # Cross-route: /servers/server-a/mcp session sent to /mcp -> rejected
        with pytest.raises(SessionOwnershipError) as exc_cross_route:
            registry.validate_request(
                "sess-a-1234",
                endpoint="/mcp",
                method=method,
                token_generation=1,
            )
        assert exc_cross_route.value.reason == "route_mismatch"

        # Cross-server: /servers/server-a/mcp session sent to /servers/server-b/mcp -> rejected
        with pytest.raises(SessionOwnershipError) as exc_cross_srv:
            registry.validate_request(
                "sess-a-1234",
                endpoint="/servers/server-b/mcp",
                method=method,
                token_generation=1,
            )
        assert exc_cross_srv.value.reason == "route_mismatch"

        # Reverse cross-route: /mcp session sent to /servers/server-a/mcp -> rejected
        with pytest.raises(SessionOwnershipError) as exc_rev:
            registry.validate_request(
                "sess-agg-5678",
                endpoint="/servers/server-a/mcp",
                method=method,
                token_generation=1,
            )
        assert exc_rev.value.reason == "route_mismatch"


def test_unknown_expired_and_token_generation_mismatch_are_rejected() -> None:
    """Unknown, expired, and stale token-generation sessions fail closed explicitly."""
    registry = SessionRegistry(session_idle_timeout_seconds=30.0)
    t0 = datetime(2026, 12, 5, 10, 0, 0, tzinfo=UTC)
    registry.register_session(
        "sess-valid-1",
        scope=RoutingScope.aggregated(),
        token_generation=2,
        now=t0,
    )

    with pytest.raises(SessionOwnershipError) as exc_unknown:
        registry.validate_request(
            "sess-does-not-exist",
            endpoint="/mcp",
            method="POST",
            token_generation=2,
            now=t0,
        )
    assert exc_unknown.value.reason == "unknown_session"

    with pytest.raises(SessionOwnershipError) as exc_gen:
        registry.validate_request(
            "sess-valid-1",
            endpoint="/mcp",
            method="POST",
            token_generation=3,
            now=t0 + timedelta(seconds=5),
        )
    assert exc_gen.value.reason == "token_generation_mismatch"

    with pytest.raises(SessionOwnershipError) as exc_expired:
        registry.validate_request(
            "sess-valid-1",
            endpoint="/mcp",
            method="POST",
            token_generation=2,
            now=t0 + timedelta(seconds=31),
        )
    assert exc_expired.value.reason == "expired_session"
    assert registry.get_session("sess-valid-1") is None


def test_session_removal_and_generation_invalidation() -> None:
    """Removing or invalidating a generation immediately revokes session ownership."""
    registry = SessionRegistry()
    registry.register_session("sess-gen1-a", scope=RoutingScope.aggregated(), token_generation=1)
    registry.register_session(
        "sess-gen1-b", scope=RoutingScope.for_server("s1"), token_generation=1
    )
    registry.register_session("sess-gen2-a", scope=RoutingScope.aggregated(), token_generation=2)

    removed = registry.invalidate_generation(1)
    assert {s.session_id for s in removed} == {"sess-gen1-a", "sess-gen1-b"}
    assert registry.get_session("sess-gen1-a") is None
    assert registry.get_session("sess-gen2-a") is not None

    all_removed = registry.invalidate_all()
    assert [s.session_id for s in all_removed] == ["sess-gen2-a"]
    assert registry.active_sessions() == ()


def test_affected_live_sessions_targets_only_relevant_endpoints() -> None:
    """Upstream changes target aggregated sessions plus only the matching scoped server."""
    registry = SessionRegistry()
    fake_agg = cast(ServerSession, object())
    fake_a = cast(ServerSession, object())
    fake_b = cast(ServerSession, object())

    registry.register_session(
        "sess-agg-live",
        scope=RoutingScope.aggregated(),
        token_generation=1,
        server_session=fake_agg,
    )
    registry.register_session(
        "sess-a-live",
        scope=RoutingScope.for_server("srv-a"),
        token_generation=1,
        server_session=fake_a,
    )
    registry.register_session(
        "sess-b-live",
        scope=RoutingScope.for_server("srv-b"),
        token_generation=1,
        server_session=fake_b,
    )

    targets_a = registry.affected_live_sessions("srv-a")
    assert {bound.session_id for bound, _ in targets_a} == {"sess-agg-live", "sess-a-live"}

    targets_b = registry.affected_live_sessions("srv-b")
    assert {bound.session_id for bound, _ in targets_b} == {"sess-agg-live", "sess-b-live"}


async def test_concurrent_requests_preserve_independent_session_isolation() -> None:
    """Concurrent async tasks validating distinct sessions never cross-contaminate scopes."""
    registry = SessionRegistry()
    registry.register_session("sess-c-1", scope=RoutingScope.for_server("srv1"), token_generation=1)
    registry.register_session("sess-c-2", scope=RoutingScope.for_server("srv2"), token_generation=1)
    registry.register_session("sess-c-3", scope=RoutingScope.aggregated(), token_generation=1)

    async def _worker(sid: str, endpoint: str, expected_server: str | None) -> None:
        for _ in range(25):
            bound = registry.validate_request(
                sid, endpoint=endpoint, method="POST", token_generation=1
            )
            with bind_validated_session(bound):
                await asyncio.sleep(0)
                active = current_validated_session()
                assert active is not None
                assert active.session_id == sid
                assert active.scope.server_id == expected_server
                resolved = registry.resolve_scope(sid, expected_token_generation=1)
                assert resolved.server_id == expected_server

    await asyncio.gather(
        _worker("sess-c-1", "/servers/srv1/mcp", "srv1"),
        _worker("sess-c-2", "/servers/srv2/mcp", "srv2"),
        _worker("sess-c-3", "/mcp", None),
    )
    assert current_validated_session() is None


def test_session_registry_enforces_capacity_and_preserves_touched_sessions() -> None:
    """SessionRegistry enforces max_sessions, reclaims expired slots, and honors touch_session."""
    t0 = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    registry = SessionRegistry(session_idle_timeout_seconds=10.0, max_sessions=2)

    registry.register_session(
        "sess-cap-1", scope=RoutingScope.aggregated(), token_generation=1, now=t0
    )
    registry.register_session(
        "sess-cap-2", scope=RoutingScope.aggregated(), token_generation=1, now=t0
    )

    # Third session while both are active fails with capacity_exceeded
    with pytest.raises(SessionOwnershipError) as exc_info:
        registry.register_session(
            "sess-cap-3",
            scope=RoutingScope.aggregated(),
            token_generation=1,
            now=t0 + timedelta(seconds=5),
        )
    assert exc_info.value.reason == "capacity_exceeded"

    # Touch sess-cap-1 at t+8s so it stays alive while sess-cap-2 expires at t+12s
    assert registry.touch_session("sess-cap-1", now=t0 + timedelta(seconds=8)) is True
    t_later = t0 + timedelta(seconds=12)
    assert registry.expired_session_ids(now=t_later) == ("sess-cap-2",)

    # Registering sess-cap-3 at t+12s purges expired sess-cap-2 while preserving touched sess-cap-1
    registry.register_session(
        "sess-cap-3", scope=RoutingScope.aggregated(), token_generation=1, now=t_later
    )
    assert registry.session_ids() == frozenset({"sess-cap-1", "sess-cap-3"})
