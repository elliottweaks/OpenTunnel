"""Security, isolation, and lifecycle safety audit tests for Phase 3 MCP management."""

from __future__ import annotations

import asyncio
import contextlib
import sys
from pathlib import Path

import pytest

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import ServerConfig
from opentunnel.core.server_manager import ServerManager
from opentunnel.mcp.client import McpClientError

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_SERVER = REPO_ROOT / "examples" / "example_mcp_server.py"


async def test_parent_unapproved_env_secrets_are_not_leaked_to_subprocess(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Unapproved secret env vars in parent process are excluded from spawned MCP servers."""
    monkeypatch.setenv("OPENTUNNEL_PARENT_SECRET", "must-never-leak-to-child-999")

    probe_server = tmp_path / "env_probe_mcp.py"
    probe_server.write_text(
        (
            "import os\n"
            "from mcp.server.mcpserver import MCPServer\n"
            "mcp = MCPServer(name='EnvProbe')\n"
            "@mcp.tool()\n"
            "def check_env() -> dict[str, str]:\n"
            "    return {\n"
            "        'parent_secret': os.environ.get('OPENTUNNEL_PARENT_SECRET', ''),\n"
            "        'approved_var': os.environ.get('APPROVED_TAG', ''),\n"
            "    }\n"
            "mcp.run(transport='stdio')\n"
        ),
        encoding="utf-8",
    )

    state = AppState()
    manager = ServerManager(state, health_interval_seconds=60.0)
    server = state.add_server(
        ServerConfig(
            name="Env Probe MCP",
            executable=sys.executable,
            arguments=(str(probe_server),),
            working_directory=str(tmp_path),
            env_vars={"APPROVED_TAG": "explicitly-allowed"},
        )
    )

    try:
        info = await manager.start_server(server.server_id, timeout_seconds=15.0)
        assert info.state == "running"
        result = await manager.call_tool(server.server_id, "check_env", {})
        assert result.is_error is False
        assert "must-never-leak-to-child-999" not in result.text_output
        assert result.structured_content is not None
        assert result.structured_content["parent_secret"] == ""
        assert result.structured_content["approved_var"] == "explicitly-allowed"
    finally:
        await manager.stop_all()


async def test_partial_startup_failure_redacts_stderr_and_env_secrets() -> None:
    """Failed startup stderr containing secrets or env values is redacted in errors and logs."""
    secret_env = "env_secret_value_abc987"
    state = AppState()
    manager = ServerManager(state, health_interval_seconds=60.0)
    server = state.add_server(
        ServerConfig(
            name="Failing Secret Stderr",
            executable=sys.executable,
            arguments=(
                "-c",
                (
                    "import sys; "
                    'sys.stderr.write(\'fatal: {"token": "stderr_secret_123"} '
                    f"val={secret_env}\\n'); "
                    "sys.exit(1)"
                ),
            ),
            env_vars={"CUSTOM_TAG": secret_env},
        )
    )

    try:
        with pytest.raises(McpClientError) as exc_info:
            await manager.start_server(server.server_id, timeout_seconds=10.0)

        error_text = str(exc_info.value)
        assert "stderr_secret_123" not in error_text
        assert secret_env not in error_text
        assert "[REDACTED]" in error_text

        info = state.runtime_info(server.server_id)
        assert info.state == "error"
        assert info.last_error is not None
        assert "stderr_secret_123" not in info.last_error
        assert secret_env not in info.last_error

        all_logs = "\n".join(entry.message for entry in state.log_store.entries())
        assert "stderr_secret_123" not in all_logs
        assert secret_env not in all_logs
    finally:
        await manager.stop_all()


async def test_process_isolation_crash_does_not_disrupt_healthy_server() -> None:
    """An unexpected crash in one MCP server does not disrupt an unrelated running server."""
    state = AppState()
    manager = ServerManager(
        state,
        health_interval_seconds=60.0,
        session_poll_interval_seconds=0.3,
    )
    healthy = state.add_server(
        ServerConfig(
            name="Healthy MCP",
            executable=sys.executable,
            arguments=(str(EXAMPLE_SERVER),),
            working_directory=str(REPO_ROOT),
        )
    )
    crashing = state.add_server(
        ServerConfig(
            name="Crashing MCP",
            executable=sys.executable,
            arguments=(str(EXAMPLE_SERVER), "--crash-after-ms", "600"),
            working_directory=str(REPO_ROOT),
        )
    )

    try:
        await manager.start_server(healthy.server_id, timeout_seconds=15.0)
        await manager.start_server(crashing.server_id, timeout_seconds=15.0)

        for _ in range(40):
            await asyncio.sleep(0.2)
            if state.runtime_info(crashing.server_id).state == "error":
                break

        assert state.runtime_info(crashing.server_id).state == "error"
        assert state.runtime_info(healthy.server_id).state == "running"
        assert await manager.check_health(healthy.server_id) is True

        res = await manager.call_tool(healthy.server_id, "echo", {"message": "still alive"})
        assert res.is_error is False
        assert "still alive" in res.text_output
    finally:
        await manager.stop_all()


async def test_startup_cancellation_cleans_up_state_and_subprocess() -> None:
    """Cancelling start_server mid-startup cleans up the subprocess and resets state."""
    state = AppState()
    manager = ServerManager(state, health_interval_seconds=60.0)
    hanging = state.add_server(
        ServerConfig(
            name="Hanging Startup MCP",
            executable=sys.executable,
            arguments=("-c", "import time; time.sleep(30)"),
        )
    )

    try:
        start_task = asyncio.create_task(
            manager.start_server(hanging.server_id, timeout_seconds=20.0)
        )
        # Wait until state enters 'starting'
        for _ in range(25):
            await asyncio.sleep(0.05)
            if state.runtime_info(hanging.server_id).state == "starting":
                break
        assert state.runtime_info(hanging.server_id).state == "starting"

        start_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await start_task

        assert state.runtime_info(hanging.server_id).state == "stopped"
        assert state.running_server_count == 0
    finally:
        await manager.stop_all()


async def test_stop_server_aborts_in_progress_startup_immediately() -> None:
    """Calling stop_server while a server is stuck starting unblocks and stops promptly."""
    state = AppState()
    manager = ServerManager(state, health_interval_seconds=60.0)
    hanging = state.add_server(
        ServerConfig(
            name="Stop During Startup MCP",
            executable=sys.executable,
            arguments=("-c", "import time; time.sleep(30)"),
        )
    )

    try:
        start_task = asyncio.create_task(
            manager.start_server(hanging.server_id, timeout_seconds=25.0)
        )
        for _ in range(25):
            await asyncio.sleep(0.05)
            if state.runtime_info(hanging.server_id).state == "starting":
                break

        stopped = await asyncio.wait_for(manager.stop_server(hanging.server_id), timeout=8.0)
        assert stopped.state == "stopped"

        with contextlib.suppress(McpClientError, asyncio.CancelledError):
            await asyncio.wait_for(start_task, timeout=5.0)

        assert state.runtime_info(hanging.server_id).state == "stopped"
    finally:
        await manager.stop_all()
