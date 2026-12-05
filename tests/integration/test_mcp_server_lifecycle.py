"""Real end-to-end integration tests launching examples/example_mcp_server.py over stdio."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import ServerConfig
from opentunnel.core.server_manager import ServerManager
from opentunnel.mcp.client import McpClientError

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_SERVER = REPO_ROOT / "examples" / "example_mcp_server.py"


def _example_server_config(
    *,
    name: str = "Example MCP",
    extra_args: tuple[str, ...] = (),
    env_vars: dict[str, str] | None = None,
) -> ServerConfig:
    assert EXAMPLE_SERVER.exists(), f"Missing real test server: {EXAMPLE_SERVER}"
    return ServerConfig(
        name=name,
        executable=sys.executable,
        arguments=(str(EXAMPLE_SERVER), *extra_args),
        working_directory=str(REPO_ROOT),
        env_vars=env_vars or {},
    )


async def test_launch_discover_invoke_health_restart_and_stop() -> None:
    """Launch real stdio MCP server, discover tools, invoke tools, restart, and shut down."""
    state = AppState()
    manager = ServerManager(state, health_interval_seconds=60.0)
    server = state.add_server(
        _example_server_config(env_vars={"OPENTUNNEL_DEMO_TAG": "integration-ok"})
    )

    try:
        info = await manager.start_server(server.server_id, timeout_seconds=15.0)
        assert info.state == "running"
        assert info.healthy is True
        assert info.discovery is not None
        assert info.discovery.protocol_version != ""
        assert info.discovery.server_name == "OpenTunnel Example MCP Server"
        assert info.discovery.capabilities.tools is True

        tools_by_name = {tool.name: tool for tool in info.discovery.tools}
        assert {"echo", "add_numbers", "server_info", "failing_tool"} <= set(tools_by_name)

        # Verify schemas are preserved verbatim
        add_schema = tools_by_name["add_numbers"].input_schema
        assert add_schema.get("type") == "object"
        assert "a" in add_schema.get("properties", {})
        assert "b" in add_schema.get("properties", {})

        # Invoke echo
        echo_res = await manager.call_tool(
            server.server_id, "echo", {"message": "hello from OpenTunnel"}
        )
        assert echo_res.is_error is False
        assert "hello from OpenTunnel" in echo_res.text_output

        # Invoke add_numbers
        add_res = await manager.call_tool(server.server_id, "add_numbers", {"a": 19, "b": 23})
        assert add_res.is_error is False
        assert "42" in add_res.text_output

        # Verify approved environment variable was passed to the subprocess
        info_res = await manager.call_tool(server.server_id, "server_info", {})
        assert info_res.is_error is False
        parsed = info_res.structured_content or json.loads(info_res.text_output)
        assert parsed["demo_tag"] == "integration-ok"

        # Verify protocol error response is handled cleanly without breaking the session
        err_res = await manager.call_tool(
            server.server_id, "failing_tool", {"reason": "expected test error"}
        )
        assert err_res.is_error is True
        assert "expected test error" in err_res.text_output

        # Verify health check ping passes
        assert await manager.check_health(server.server_id) is True

        # Verify restart cleanly replaces the session
        restarted = await manager.restart_server(server.server_id, timeout_seconds=15.0)
        assert restarted.state == "running"
        echo_after = await manager.call_tool(server.server_id, "echo", {"message": "after restart"})
        assert "after restart" in echo_after.text_output

        # Verify graceful stop
        stopped = await manager.stop_server(server.server_id)
        assert stopped.state == "stopped"
        assert state.running_server_count == 0

        # Calling a tool on a stopped server raises explicitly
        with pytest.raises(McpClientError, match="not running"):
            await manager.call_tool(server.server_id, "echo", {"message": "fail"})
    finally:
        await manager.stop_all()


async def test_unexpected_process_termination_is_detected() -> None:
    """When a real MCP subprocess crashes unexpectedly, OpenTunnel reports error state."""
    state = AppState()
    manager = ServerManager(
        state,
        health_interval_seconds=60.0,
        session_poll_interval_seconds=0.3,
    )
    server = state.add_server(
        _example_server_config(
            name="Crashing MCP",
            extra_args=("--crash-after-ms", "600"),
        )
    )

    try:
        info = await manager.start_server(server.server_id, timeout_seconds=15.0)
        assert info.state == "running"

        # Wait for the subprocess to crash and the monitor to detect it
        for _ in range(40):
            await asyncio.sleep(0.2)
            current = state.runtime_info(server.server_id)
            if current.state == "error":
                break

        final_info = state.runtime_info(server.server_id)
        assert final_info.state == "error"
        assert final_info.healthy is False
        assert final_info.last_error is not None
        assert "terminated unexpectedly" in final_info.last_error.lower()
    finally:
        await manager.stop_all()
