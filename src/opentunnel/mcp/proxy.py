"""Official MCP low-level proxy server routing aggregated and per-server upstream tools."""

from __future__ import annotations

import asyncio
import copy
import re
from collections.abc import Mapping, Sequence
from threading import RLock
from typing import Any

from mcp import types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions

from opentunnel import APP_NAME, __version__
from opentunnel.application.events import AppState
from opentunnel.configuration.settings import ServerConfig
from opentunnel.core.server_manager import ServerManager
from opentunnel.gateway.session_registry import (
    RoutingScope,
    SessionOwnershipError,
    SessionRegistry,
    current_validated_session,
)
from opentunnel.logging.logger import redact_sensitive_text
from opentunnel.mcp.client import McpClientError, ToolInvocationResult
from opentunnel.mcp.discovery import DiscoveredTool
from opentunnel.mcp.sdk_compat import extract_connection_session_id

TOOL_NAMESPACE_SEPARATOR = "__"
_NON_SLUG_PATTERN = re.compile(r"[^a-z0-9]+")


def slugify_server_name(name: str) -> str:
    """Convert a human-readable server name into a deterministic lowercase slug."""
    cleaned = _NON_SLUG_PATTERN.sub("_", name.strip().lower()).strip("_")
    return cleaned or "server"


def build_server_slug_map(servers: Sequence[ServerConfig]) -> dict[str, str]:
    """Build deterministic collision-safe routing slugs keyed by server_id."""
    by_base: dict[str, list[ServerConfig]] = {}
    for server in servers:
        base = slugify_server_name(server.name)
        by_base.setdefault(base, []).append(server)

    slug_map: dict[str, str] = {}
    for base, group in by_base.items():
        if len(group) == 1:
            slug_map[group[0].server_id] = base
            continue

        # Collision: deterministically disambiguate using sorted server_id suffixes.
        ordered = sorted(group, key=lambda srv: srv.server_id)
        short_candidates = [f"{base}_{srv.server_id[:6]}" for srv in ordered]
        use_full_id = len(set(short_candidates)) != len(ordered)
        for srv, short_slug in zip(ordered, short_candidates, strict=True):
            slug_map[srv.server_id] = f"{base}_{srv.server_id}" if use_full_id else short_slug

    return slug_map


def build_mcp_tool(discovered: DiscoveredTool, *, exposed_name: str) -> types.Tool:
    """Build an official MCP Tool preserving supported metadata and schemas verbatim."""
    annotations = (
        types.ToolAnnotations.model_validate(discovered.annotations)
        if discovered.annotations is not None
        else None
    )
    return types.Tool(
        name=exposed_name,
        title=discovered.title,
        description=discovered.description or None,
        input_schema=copy.deepcopy(discovered.input_schema),
        output_schema=(
            copy.deepcopy(discovered.output_schema)
            if discovered.output_schema is not None
            else None
        ),
        annotations=annotations,
    )


def _invocation_to_call_tool_result(result: ToolInvocationResult) -> types.CallToolResult:
    """Convert internal ToolInvocationResult back to official MCP CallToolResult."""
    blocks: list[types.ContentBlock] = []
    for raw_block in result.content:
        block_type = raw_block.get("type")
        if block_type == "text":
            blocks.append(types.TextContent.model_validate(raw_block))
        elif block_type == "image":
            blocks.append(types.ImageContent.model_validate(raw_block))
        elif block_type == "audio":
            blocks.append(types.AudioContent.model_validate(raw_block))
        elif block_type == "resource":
            blocks.append(types.EmbeddedResource.model_validate(raw_block))
        elif block_type == "resource_link":
            blocks.append(types.ResourceLink.model_validate(raw_block))
        else:
            blocks.append(types.TextContent(type="text", text=str(raw_block)))

    if not blocks and result.text_output:
        blocks.append(types.TextContent(type="text", text=result.text_output))

    return types.CallToolResult(
        content=blocks,
        structured_content=(
            copy.deepcopy(result.structured_content)
            if result.structured_content is not None
            else None
        ),
        is_error=result.is_error,
    )


class OpenTunnelMcpServer(Server[None]):
    """Official MCP low-level Server subclass advertising only genuinely supported capabilities."""

    def create_initialization_options(
        self,
        notification_options: NotificationOptions | None = None,
        experimental_capabilities: dict[str, dict[str, Any]] | None = None,
        extensions: dict[str, dict[str, Any]] | None = None,
    ) -> InitializationOptions:
        """Advertise tools.listChanged=True without advertising unimplemented capabilities."""
        effective_notifications = notification_options or NotificationOptions(
            tools_changed=True,
            resources_changed=False,
            prompts_changed=False,
        )
        return super().create_initialization_options(
            notification_options=effective_notifications,
            experimental_capabilities=experimental_capabilities,
            extensions=extensions,
        )


class McpProxy:
    """Routes downstream MCP requests across local stdio upstream servers with session isolation."""

    def __init__(
        self,
        state: AppState,
        server_manager: ServerManager,
        session_registry: SessionRegistry,
        *,
        tool_call_timeout_seconds: float = 30.0,
    ) -> None:
        if tool_call_timeout_seconds <= 0:
            raise ValueError("tool_call_timeout_seconds must be positive.")
        self._state = state
        self._server_manager = server_manager
        self._session_registry = session_registry
        self._tool_call_timeout = tool_call_timeout_seconds

        self._lock = RLock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribed = False
        self._catalog_signatures: dict[str, tuple[str, tuple[str, ...]]] = self._capture_catalog()

    def attach_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Attach asyncio loop and subscribe to upstream runtime changes for notifications."""
        with self._lock:
            self._loop = loop
            self._catalog_signatures = self._capture_catalog()
            if not self._subscribed:
                self._state.on_runtime_changed(self._on_runtime_changed)
                self._state.on_servers_changed(self._on_runtime_changed)
                self._subscribed = True

    def detach_event_loop(self) -> None:
        """Detach asyncio loop and unsubscribe runtime change observers."""
        with self._lock:
            if self._subscribed:
                self._state.remove_listeners(self._on_runtime_changed)
                self._subscribed = False
            self._loop = None

    def create_mcp_server(self) -> OpenTunnelMcpServer:
        """Create a fresh official low-level MCP Server wired to this proxy."""
        server = OpenTunnelMcpServer(
            name=f"{APP_NAME} MCP Gateway",
            version=__version__,
            on_list_tools=self._handle_list_tools,
            on_call_tool=self._handle_call_tool,
            on_ping=self._handle_ping,
        )
        server.add_notification_handler(
            "notifications/initialized",
            types.NotificationParams,
            self._handle_initialized,
        )
        return server

    def list_tools_for_scope(self, scope: RoutingScope) -> list[types.Tool]:
        """Return MCP tools visible within the validated RoutingScope."""
        servers = self._state.servers()
        if scope.server_id is not None:
            return self._list_scoped_server_tools(scope.server_id)

        slug_map = build_server_slug_map(servers)
        tools: list[types.Tool] = []
        for server in servers:
            runtime = self._state.runtime_info(server.server_id)
            if runtime.state != "running" or runtime.discovery is None:
                continue
            slug = slug_map[server.server_id]
            for discovered in runtime.discovery.tools:
                exposed_name = f"{slug}{TOOL_NAMESPACE_SEPARATOR}{discovered.name}"
                tools.append(build_mcp_tool(discovered, exposed_name=exposed_name))
        return tools

    def _list_scoped_server_tools(self, server_id: str) -> list[types.Tool]:
        try:
            self._state.get_server(server_id)
        except KeyError:
            return []
        runtime = self._state.runtime_info(server_id)
        if runtime.state != "running" or runtime.discovery is None:
            return []
        return [
            build_mcp_tool(discovered, exposed_name=discovered.name)
            for discovered in runtime.discovery.tools
        ]

    def resolve_tool_target(
        self,
        scope: RoutingScope,
        exposed_tool_name: str,
    ) -> tuple[str, str]:
        """Resolve an exposed tool name within scope to (upstream_server_id, upstream_tool_name)."""
        if scope.server_id is not None:
            try:
                self._state.get_server(scope.server_id)
            except KeyError as exc:
                raise McpClientError(
                    f"Upstream server '{scope.server_id}' does not exist."
                ) from exc
            runtime = self._state.runtime_info(scope.server_id)
            if runtime.state != "running" or runtime.discovery is None:
                raise McpClientError(f"Upstream server '{scope.server_id}' is not running.")
            for discovered in runtime.discovery.tools:
                if discovered.name == exposed_tool_name:
                    return (scope.server_id, discovered.name)
            raise McpClientError(
                f"Tool '{exposed_tool_name}' was not found on server '{scope.server_id}'."
            )

        if TOOL_NAMESPACE_SEPARATOR not in exposed_tool_name:
            raise McpClientError(
                f"Unknown tool '{exposed_tool_name}'. Aggregated tools use '<server>__<tool>'."
            )

        target_slug, upstream_tool = exposed_tool_name.split(TOOL_NAMESPACE_SEPARATOR, 1)
        servers = self._state.servers()
        slug_map = build_server_slug_map(servers)

        matched_server_id: str | None = None
        for server in servers:
            if slug_map[server.server_id] == target_slug:
                matched_server_id = server.server_id
                break

        if matched_server_id is None:
            raise McpClientError(
                f"No configured upstream server matches tool '{exposed_tool_name}'."
            )

        runtime = self._state.runtime_info(matched_server_id)
        if runtime.state != "running" or runtime.discovery is None:
            raise McpClientError(f"Upstream server '{target_slug}' is currently unavailable.")

        for discovered in runtime.discovery.tools:
            if discovered.name == upstream_tool:
                return (matched_server_id, upstream_tool)

        raise McpClientError(
            f"Tool '{upstream_tool}' is not available on upstream server '{target_slug}'."
        )

    async def call_tool_for_scope(
        self,
        scope: RoutingScope,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
    ) -> types.CallToolResult:
        """Invoke a routed tool with bounded timeout and upstream fault isolation."""
        try:
            server_id, upstream_tool = self.resolve_tool_target(scope, tool_name)
            result = await self._server_manager.call_tool(
                server_id,
                upstream_tool,
                arguments=dict(arguments) if arguments is not None else {},
                timeout_seconds=self._tool_call_timeout,
            )
            return _invocation_to_call_tool_result(result)
        except Exception as exc:
            safe_error = redact_sensitive_text(str(exc))
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=safe_error)],
                is_error=True,
            )

    async def notify_tool_list_changed(self, server_id: str | None = None) -> int:
        """Push MCP tools/list_changed notifications to affected live sessions.

        Returns the number of sessions successfully notified.
        """
        targets = self._session_registry.affected_live_sessions(server_id)
        if not targets:
            return 0

        async def _send_one(session_id: str, server_session: Any) -> bool:
            try:
                await server_session.send_tool_list_changed()
                return True
            except Exception as exc:
                self._state.log(
                    "DEBUG",
                    "Gateway",
                    f"Skipped tool-list notification for closed session {session_id[:12]}: {exc}",
                )
                return False

        results = await asyncio.gather(
            *(_send_one(bound.session_id, server_session) for bound, server_session in targets),
            return_exceptions=False,
        )
        return sum(1 for ok in results if ok)

    def _capture_catalog(self) -> dict[str, tuple[str, tuple[str, ...]]]:
        catalog: dict[str, tuple[str, tuple[str, ...]]] = {}
        for server in self._state.servers():
            runtime = self._state.runtime_info(server.server_id)
            effective_state = "running" if runtime.state == "running" else "unavailable"
            tool_names = (
                tuple(tool.name for tool in runtime.discovery.tools)
                if runtime.state == "running" and runtime.discovery is not None
                else ()
            )
            catalog[server.server_id] = (effective_state, tool_names)
        return catalog

    def _on_runtime_changed(self) -> None:
        with self._lock:
            new_catalog = self._capture_catalog()
            old_catalog = self._catalog_signatures
            self._catalog_signatures = new_catalog
            loop = self._loop

        changed_ids: list[str] = []
        for sid in set(old_catalog.keys()) | set(new_catalog.keys()):
            if old_catalog.get(sid) != new_catalog.get(sid):
                changed_ids.append(sid)

        if not changed_ids or loop is None or not loop.is_running():
            return

        for server_id in changed_ids:
            asyncio.run_coroutine_threadsafe(self.notify_tool_list_changed(server_id), loop)

    def _resolve_request_scope(self, ctx: ServerRequestContext[None, Any]) -> RoutingScope:
        """Authoritatively resolve and cross-verify session ownership from SessionRegistry."""
        session_id = self._extract_session_id(ctx)
        if session_id is not None:
            self._session_registry.attach_server_session(session_id, ctx.session)
            validated = current_validated_session()
            expected_gen = validated.token_generation if validated is not None else None
            return self._session_registry.resolve_scope(
                session_id,
                expected_token_generation=expected_gen,
            )

        validated = current_validated_session()
        if validated is not None:
            self._session_registry.attach_server_session(validated.session_id, ctx.session)
            return self._session_registry.resolve_scope(
                validated.session_id,
                expected_token_generation=validated.token_generation,
            )

        raise SessionOwnershipError(
            "unknown_session",
            "Request lacks a validated MCP session binding.",
        )

    @staticmethod
    def _extract_session_id(ctx: ServerRequestContext[None, Any]) -> str | None:
        header_sid: str | None = None
        request = ctx.request
        if request is not None:
            headers = getattr(request, "headers", None)
            if headers is not None:
                raw_sid = headers.get("mcp-session-id")
                if isinstance(raw_sid, str) and raw_sid.strip():
                    header_sid = raw_sid.strip()

        conn_sid = extract_connection_session_id(ctx.session)

        if header_sid is not None and conn_sid is not None and header_sid != conn_sid:
            raise SessionOwnershipError(
                "route_mismatch",
                "HTTP Mcp-Session-Id header does not match active MCP connection session ID.",
            )
        return header_sid or conn_sid

    async def _handle_initialized(
        self,
        ctx: ServerRequestContext[None, Any],
        params: types.NotificationParams,
    ) -> None:
        del params
        session_id = self._extract_session_id(ctx)
        if session_id is None:
            validated = current_validated_session()
            session_id = validated.session_id if validated is not None else None
        if session_id is not None:
            self._session_registry.attach_server_session(session_id, ctx.session)

    async def _handle_ping(
        self,
        ctx: ServerRequestContext[None, Any],
        params: types.RequestParams | None,
    ) -> types.EmptyResult:
        del params
        self._resolve_request_scope(ctx)
        return types.EmptyResult()

    async def _handle_list_tools(
        self,
        ctx: ServerRequestContext[None, Any],
        params: types.PaginatedRequestParams | None,
    ) -> types.ListToolsResult:
        del params
        scope = self._resolve_request_scope(ctx)
        return types.ListToolsResult(tools=self.list_tools_for_scope(scope))

    async def _handle_call_tool(
        self,
        ctx: ServerRequestContext[None, Any],
        params: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        scope = self._resolve_request_scope(ctx)
        return await self.call_tool_for_scope(scope, params.name, params.arguments)
