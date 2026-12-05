"""Real local stdio MCP server using the official MCP Python SDK.

Used both as a developer example and as a genuine MCP server subprocess for
OpenTunnel's automated integration and GUI tests.
"""

from __future__ import annotations

import argparse
import os
import platform
import threading
import time

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer(
    name="OpenTunnel Example MCP Server",
    instructions="Example stdio MCP server demonstrating tool discovery and invocation.",
)


@mcp.tool()
def echo(message: str) -> str:
    """Return the provided message unchanged."""
    return message


@mcp.tool()
def add_numbers(a: float, b: float) -> float:
    """Return the arithmetic sum of two numbers."""
    return a + b


@mcp.tool()
def server_info() -> dict[str, str]:
    """Return runtime server metadata and the optional approved OPENTUNNEL_DEMO_TAG variable."""
    return {
        "server": "OpenTunnel Example MCP Server",
        "python_version": platform.python_version(),
        "demo_tag": os.environ.get("OPENTUNNEL_DEMO_TAG", ""),
    }


@mcp.tool()
def failing_tool(reason: str = "Simulated tool failure") -> str:
    """Intentionally raise an MCP ToolError to verify protocol error handling."""
    raise ToolError(reason)


def _schedule_crash(delay_ms: int) -> None:
    def _terminate() -> None:
        time.sleep(delay_ms / 1000.0)
        os._exit(42)

    thread = threading.Thread(target=_terminate, daemon=True)
    thread.start()


def main() -> None:
    """Run the example MCP server over stdio transport."""
    parser = argparse.ArgumentParser(description="OpenTunnel Example stdio MCP Server")
    parser.add_argument(
        "--crash-after-ms",
        type=int,
        default=0,
        help="Optional delay in milliseconds before simulating an unexpected crash (for testing).",
    )
    args = parser.parse_args()
    if args.crash_after_ms > 0:
        _schedule_crash(args.crash_after_ms)

    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
