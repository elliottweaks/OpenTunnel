"""Unit tests for ConnectionManager tracking sessions, SSE streams, HTTP requests, and history."""

from __future__ import annotations

from opentunnel.core.connection_manager import ConnectionManager, sanitize_user_agent


def test_connection_manager_tracks_four_distinct_concepts() -> None:
    """Active sessions, SSE streams, discrete HTTP requests, and history are tracked separately."""
    mgr = ConnectionManager(max_history=5)
    notifications = 0

    def on_update() -> None:
        nonlocal notifications
        notifications += 1

    mgr.on_changed(on_update)

    # A standalone HTTP request (e.g. /health or rejected 401) is NOT an active MCP session
    mgr.begin_http_request()
    mgr.finish_http_request(status_code=401, error_message="unauthorized")
    snap = mgr.snapshot()
    assert snap.active_sessions == ()
    assert snap.active_sse_streams == 0
    assert snap.http_metrics.total_requests == 1
    assert snap.http_metrics.rejected_requests == 1
    assert snap.http_metrics.in_flight_requests == 0

    # Register an active MCP session
    mgr.register_session(
        "session-abcdef1234567890",
        client_address="127.0.0.1:54321",
        user_agent="MCP-Client/2.0",
        associated_target="/mcp",
    )
    assert mgr.active_session_count == 1
    assert mgr.active_sse_stream_count == 0

    # Open an SSE stream on that session -> state transitions to active_sse
    mgr.open_sse_stream("session-abcdef1234567890")
    snap = mgr.snapshot()
    assert snap.active_sse_streams == 1
    assert snap.active_sessions[0].state == "active_sse"
    assert snap.active_sessions[0].opaque_id == "session-abcd..."

    # Unexpected SSE disconnect decrements active_sse_streams back to 0 without dropping session
    mgr.close_sse_stream("session-abcdef1234567890", error_message="client disconnected")
    snap = mgr.snapshot()
    assert snap.active_sse_streams == 0
    assert snap.active_sessions[0].state == "active"
    assert snap.active_sessions[0].error_count == 1

    # Explicit session close archives it into historical_sessions
    archived = mgr.close_session("session-abcdef1234567890", state="closed", reason="client_closed")
    assert archived is not None
    assert archived.close_reason == "client_closed"
    snap = mgr.snapshot()
    assert snap.active_sessions == ()
    assert len(snap.historical_sessions) == 1
    assert snap.historical_sessions[0].state == "closed"
    assert notifications > 0


def test_close_all_sessions_clears_active_sessions_and_sse_streams() -> None:
    """Gateway shutdown or token rotation archives all active sessions and zeros SSE count."""
    mgr = ConnectionManager()
    mgr.register_session(
        "s1-aaaa", client_address="127.0.0.1", user_agent=None, associated_target="/mcp"
    )
    mgr.register_session(
        "s2-bbbb", client_address="127.0.0.1", user_agent=None, associated_target="/mcp"
    )
    mgr.open_sse_stream("s1-aaaa")
    mgr.open_sse_stream("s2-bbbb")
    assert mgr.active_sse_stream_count == 2

    archived = mgr.close_all_sessions(state="terminated", reason="token_rotated")
    assert len(archived) == 2
    assert mgr.active_session_count == 0
    assert mgr.active_sse_stream_count == 0
    assert len(mgr.snapshot().historical_sessions) == 2


def test_sanitize_user_agent_redacts_secrets_and_control_chars() -> None:
    """User-Agent sanitization strips control characters and redacts embedded tokens."""
    sanitized = sanitize_user_agent("Client/1.0\r\nBearer ot_AbCdEfGhIjKlMnOpQrStUvWxYz1234")
    assert "\r" not in sanitized
    assert "\n" not in sanitized
    assert "ot_AbCdEfGhIjKlMnOpQrStUvWxYz1234" not in sanitized
    assert "[REDACTED]" in sanitized


def test_sse_stream_closure_is_idempotent_and_isolated_across_clients() -> None:
    """Closing Client A's session + SSE stream never decrements Client B's active SSE count."""
    mgr = ConnectionManager()
    mgr.register_session(
        "sess-client-A", client_address="127.0.0.1:1001", user_agent="A", associated_target="/mcp"
    )
    mgr.register_session(
        "sess-client-B", client_address="127.0.0.1:1002", user_agent="B", associated_target="/mcp"
    )

    # 1. Client A opens an SSE stream
    stream_a = mgr.open_sse_stream("sess-client-A")
    # 2. Client B opens an SSE stream
    stream_b = mgr.open_sse_stream("sess-client-B")
    assert mgr.active_sse_stream_count == 2

    # 3. Client A closes its session while its SSE stream coroutine is still unwinding
    mgr.close_session("sess-client-A", state="closed", reason="client_terminated")
    assert mgr.active_session_count == 1
    assert mgr.active_sse_stream_count == 1

    # 4. Client A's SSE coroutine exits and calls close_sse_stream (must be an idempotent no-op)
    assert mgr.close_sse_stream("sess-client-A", stream_id=stream_a) is False
    # Duplicate close call is also a no-op
    assert mgr.close_sse_stream("sess-client-A", stream_id=stream_a) is False

    # 5. Client B's stream MUST still be counted accurately
    assert mgr.active_sse_stream_count == 1
    assert mgr.has_active_streams("sess-client-B") is True

    # 6. Client B finishes -> all counters reach zero cleanly
    assert mgr.close_sse_stream("sess-client-B", stream_id=stream_b) is True
    assert mgr.close_sse_stream("sess-client-B", stream_id=stream_b) is False
    mgr.close_session("sess-client-B", state="closed", reason="client_terminated")
    assert mgr.active_session_count == 0
    assert mgr.active_sse_stream_count == 0


def test_sse_and_session_counters_remain_consistent_under_concurrency() -> None:
    """Concurrent multi-threaded session/SSE open and close calls never drift or go negative."""
    from concurrent.futures import ThreadPoolExecutor

    mgr = ConnectionManager(max_history=200)

    def _client_lifecycle(idx: int) -> None:
        sid = f"concurrent-sess-{idx:04d}"
        mgr.register_session(
            sid, client_address="127.0.0.1", user_agent="Stress", associated_target="/mcp"
        )
        s1 = mgr.open_sse_stream(sid)
        s2 = mgr.open_sse_stream(sid)
        if idx % 2 == 0:
            # Session DELETE races ahead of SSE coroutine cleanup
            mgr.close_session(sid, state="closed", reason="client_terminated")
            mgr.close_sse_stream(sid, stream_id=s1)
            mgr.close_sse_stream(sid, stream_id=s2)
        else:
            # SSE streams close before session DELETE
            mgr.close_sse_stream(sid, stream_id=s1)
            mgr.close_sse_stream(sid, stream_id=s2)
            mgr.close_sse_stream(sid, stream_id=s2)  # duplicate close
            mgr.close_session(sid, state="closed", reason="client_terminated")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_client_lifecycle, range(60)))

    assert mgr.active_session_count == 0
    assert mgr.active_sse_stream_count == 0
