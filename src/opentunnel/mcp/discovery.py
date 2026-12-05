"""MCP capability, tool, resource, and prompt discovery with verbatim schema preservation."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mcp import ClientSession, types


@dataclass(frozen=True, slots=True)
class DiscoveredTool:
    """Discovered MCP tool preserving its original metadata and schemas verbatim."""

    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None = None
    title: str | None = None
    annotations: dict[str, Any] | None = None
    schema_warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DiscoveredResource:
    """Discovered MCP resource metadata (designed into architecture for Phase 4+)."""

    uri: str
    name: str
    description: str = ""
    mime_type: str | None = None


@dataclass(frozen=True, slots=True)
class DiscoveredPrompt:
    """Discovered MCP prompt metadata (designed into architecture for Phase 4+)."""

    name: str
    description: str = ""
    arguments: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ServerCapabilitiesSummary:
    """Boolean summary of capabilities negotiated during MCP initialization."""

    tools: bool = False
    resources: bool = False
    prompts: bool = False
    logging: bool = False


@dataclass(frozen=True, slots=True)
class DiscoverySnapshot:
    """Complete immutable capability and tool snapshot from a live MCP session."""

    protocol_version: str
    server_name: str
    server_version: str
    capabilities: ServerCapabilitiesSummary
    tools: tuple[DiscoveredTool, ...] = ()
    resources: tuple[DiscoveredResource, ...] = ()
    prompts: tuple[DiscoveredPrompt, ...] = ()
    instructions: str | None = None


def inspect_input_schema_warnings(schema: Mapping[str, Any]) -> tuple[str, ...]:
    """Inspect a JSON Schema for unsupported or advanced features without altering it."""
    warnings: list[str] = []

    root_type = schema.get("type")
    if root_type is not None and root_type != "object":
        warnings.append(f"Root input schema type is {root_type!r} (expected 'object').")

    def _walk(node: Any, path: str) -> None:
        if isinstance(node, Mapping):
            ref = node.get("$ref")
            if isinstance(ref, str) and not ref.startswith("#"):
                warnings.append(f"External $ref at '{path}' ({ref!r}) is not resolved locally.")
            if "$dynamicRef" in node:
                warnings.append(f"Dynamic schema reference ($dynamicRef) at '{path}'.")
            if "patternProperties" in node:
                warnings.append(f"patternProperties at '{path}' may have limited UI support.")
            for key, value in node.items():
                _walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f"{path}[{idx}]")

    _walk(schema, "$")
    return tuple(dict.fromkeys(warnings))


async def discover_capabilities(
    session: ClientSession,
    init_result: types.InitializeResult,
) -> DiscoverySnapshot:
    """Discover tools (and advertised resources/prompts) over an initialized MCP session."""
    from mcp import types

    caps = init_result.capabilities
    summary = ServerCapabilitiesSummary(
        tools=caps.tools is not None,
        resources=caps.resources is not None,
        prompts=caps.prompts is not None,
        logging=caps.logging is not None,
    )

    discovered_tools: list[DiscoveredTool] = []
    if summary.tools:
        cursor: str | None = None
        while True:
            params = types.PaginatedRequestParams(cursor=cursor) if cursor else None
            tools_result = await session.list_tools(params=params)
            for tool in tools_result.tools:
                preserved_input = copy.deepcopy(dict(tool.input_schema))
                preserved_output = (
                    copy.deepcopy(dict(tool.output_schema))
                    if tool.output_schema is not None
                    else None
                )
                preserved_annotations = (
                    tool.annotations.model_dump(mode="json", by_alias=True, exclude_none=True)
                    if tool.annotations is not None
                    else None
                )
                discovered_tools.append(
                    DiscoveredTool(
                        name=tool.name,
                        title=tool.title,
                        description=tool.description or "",
                        input_schema=preserved_input,
                        output_schema=preserved_output,
                        annotations=preserved_annotations,
                        schema_warnings=inspect_input_schema_warnings(preserved_input),
                    )
                )
            cursor = tools_result.next_cursor
            if not cursor:
                break

    discovered_resources: list[DiscoveredResource] = []
    if summary.resources:
        res_cursor: str | None = None
        while True:
            params = types.PaginatedRequestParams(cursor=res_cursor) if res_cursor else None
            resources_result = await session.list_resources(params=params)
            for res in resources_result.resources:
                discovered_resources.append(
                    DiscoveredResource(
                        uri=str(res.uri),
                        name=res.name,
                        description=res.description or "",
                        mime_type=res.mime_type,
                    )
                )
            res_cursor = resources_result.next_cursor
            if not res_cursor:
                break

    discovered_prompts: list[DiscoveredPrompt] = []
    if summary.prompts:
        prompt_cursor: str | None = None
        while True:
            params = types.PaginatedRequestParams(cursor=prompt_cursor) if prompt_cursor else None
            prompts_result = await session.list_prompts(params=params)
            for prompt in prompts_result.prompts:
                arg_names = tuple(arg.name for arg in (prompt.arguments or ()))
                discovered_prompts.append(
                    DiscoveredPrompt(
                        name=prompt.name,
                        description=prompt.description or "",
                        arguments=arg_names,
                    )
                )
            prompt_cursor = prompts_result.next_cursor
            if not prompt_cursor:
                break

    return DiscoverySnapshot(
        protocol_version=init_result.protocol_version,
        server_name=init_result.server_info.name,
        server_version=init_result.server_info.version,
        capabilities=summary,
        tools=tuple(discovered_tools),
        resources=tuple(discovered_resources),
        prompts=tuple(discovered_prompts),
        instructions=init_result.instructions,
    )
