"""Unit tests for MCP proxy routing, collision-safe namespacing, schemas, and capabilities."""

from __future__ import annotations

import copy

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import ServerConfig
from opentunnel.core.process_manager import ServerRuntimeInfo
from opentunnel.core.server_manager import ServerManager
from opentunnel.gateway.session_registry import RoutingScope, SessionRegistry
from opentunnel.mcp.discovery import (
    DiscoveredTool,
    DiscoverySnapshot,
    ServerCapabilitiesSummary,
)
from opentunnel.mcp.proxy import (
    McpProxy,
    build_server_slug_map,
    slugify_server_name,
)


def _make_runtime(server_id: str, tools: tuple[DiscoveredTool, ...]) -> ServerRuntimeInfo:
    return ServerRuntimeInfo(
        server_id=server_id,
        state="running",
        healthy=True,
        discovery=DiscoverySnapshot(
            protocol_version="2025-11-25",
            server_name="TestServer",
            server_version="1.0.0",
            capabilities=ServerCapabilitiesSummary(tools=True),
            tools=tools,
        ),
    )


def test_deterministic_collision_safe_slug_generation() -> None:
    """Servers whose names normalize to the same slug get deterministic unique suffixes."""
    assert slugify_server_name("Local Example MCP!") == "local_example_mcp"
    assert slugify_server_name("   ") == "server"

    srv1 = ServerConfig(server_id="aaa111000001", name="Demo MCP", executable="python")
    srv2 = ServerConfig(server_id="bbb222000002", name="Demo-MCP", executable="python")
    srv3 = ServerConfig(server_id="ccc333000003", name="Unique Tool", executable="python")

    slugs_ab = build_server_slug_map([srv1, srv2, srv3])
    slugs_ba = build_server_slug_map([srv2, srv1, srv3])

    assert slugs_ab == slugs_ba
    assert slugs_ab[srv1.server_id] == "demo_mcp_aaa111"
    assert slugs_ab[srv2.server_id] == "demo_mcp_bbb222"
    assert slugs_ab[srv3.server_id] == "unique_tool"
    assert len(set(slugs_ab.values())) == 3


def test_proxy_preserves_schemas_metadata_and_handles_tool_collisions() -> None:
    """Aggregated routing namespaces colliding tools while preserving all metadata verbatim."""
    state = AppState()
    manager = ServerManager(state)
    registry = SessionRegistry()
    proxy = McpProxy(state, manager, registry)

    srv_a = state.add_server(
        ServerConfig(server_id="id_alpha01", name="Alpha MCP", executable="python")
    )
    srv_b = state.add_server(
        ServerConfig(server_id="id_beta002", name="Beta MCP", executable="python")
    )

    rich_schema = {
        "type": "object",
        "properties": {"query": {"type": "string", "minLength": 1}},
        "required": ["query"],
        "additionalProperties": False,
    }
    output_schema = {
        "type": "object",
        "properties": {"matches": {"type": "array", "items": {"type": "string"}}},
    }
    annotations = {"title": "Read-Only Search", "readOnlyHint": True, "destructiveHint": False}

    tool_a = DiscoveredTool(
        name="search",
        title="Alpha Search",
        description="Search alpha index",
        input_schema=copy.deepcopy(rich_schema),
        output_schema=copy.deepcopy(output_schema),
        annotations=copy.deepcopy(annotations),
    )
    tool_b = DiscoveredTool(
        name="search",
        title="Beta Search",
        description="Search beta index",
        input_schema={"type": "object", "properties": {"term": {"type": "string"}}},
    )

    state.set_runtime_info(_make_runtime(srv_a.server_id, (tool_a,)))
    state.set_runtime_info(_make_runtime(srv_b.server_id, (tool_b,)))

    # Aggregated /mcp lists both with distinct collision-safe names
    agg_tools = {t.name: t for t in proxy.list_tools_for_scope(RoutingScope.aggregated())}
    assert set(agg_tools.keys()) == {"alpha_mcp__search", "beta_mcp__search"}

    exposed_a = agg_tools["alpha_mcp__search"]
    assert exposed_a.title == "Alpha Search"
    assert exposed_a.description == "Search alpha index"
    assert exposed_a.input_schema == rich_schema
    assert exposed_a.output_schema == output_schema
    assert exposed_a.annotations is not None
    assert exposed_a.annotations.read_only_hint is True
    assert exposed_a.annotations.destructive_hint is False

    # Per-server /servers/{id}/mcp lists ONLY that server's unmodified tool names
    scoped_a = proxy.list_tools_for_scope(RoutingScope.for_server(srv_a.server_id))
    assert [t.name for t in scoped_a] == ["search"]
    assert scoped_a[0].input_schema == rich_schema

    scoped_b = proxy.list_tools_for_scope(RoutingScope.for_server(srv_b.server_id))
    assert [t.name for t in scoped_b] == ["search"]
    assert scoped_b[0].description == "Search beta index"


def test_mcp_server_advertises_only_implemented_capabilities() -> None:
    """OpenTunnelMcpServer advertises tools.listChanged=True and never unimplemented features."""
    state = AppState()
    proxy = McpProxy(state, ServerManager(state), SessionRegistry())
    server = proxy.create_mcp_server()

    init_options = server.create_initialization_options()
    caps = init_options.capabilities
    assert caps.tools is not None
    assert caps.tools.list_changed is True
    assert caps.resources is None
    assert caps.prompts is None


async def test_proxy_returns_controlled_errors_for_unavailable_or_out_of_scope_tools() -> None:
    """Calling stopped, unknown, or out-of-scope tools returns clean MCP CallToolResult errors."""
    state = AppState()
    manager = ServerManager(state)
    registry = SessionRegistry()
    proxy = McpProxy(state, manager, registry)

    srv_a = state.add_server(ServerConfig(server_id="srv_a_01", name="Alpha", executable="python"))
    srv_b = state.add_server(ServerConfig(server_id="srv_b_02", name="Beta", executable="python"))
    state.set_runtime_info(
        _make_runtime(
            srv_b.server_id,
            (DiscoveredTool(name="beta_only", description="", input_schema={"type": "object"}),),
        )
    )

    # Stopped server on aggregated scope
    res_stopped = await proxy.call_tool_for_scope(RoutingScope.aggregated(), "alpha__echo", {})
    assert res_stopped.is_error is True

    # Server B tool cannot be called via Server A's scoped endpoint
    res_cross = await proxy.call_tool_for_scope(
        RoutingScope.for_server(srv_a.server_id), "beta_only", {}
    )
    assert res_cross.is_error is True
