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
