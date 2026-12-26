"""Validate model-facing MCP arguments before FastMCP can coerce or drop them.

The MCP SDK's FastMCP compatibility layer intentionally accepts extra arguments.
For this synthetic evaluation surface, silently dropping a model's attempted
authority override would produce misleading evidence. Keep the advertised
schemas and executable boundary aligned.
"""
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

RETAIL_TOOL_ARGUMENTS = {
    "get_order": frozenset({"order_id"}),
    "propose_cancel": frozenset({"order_id", "reason"}),
    "commit_cancel": frozenset({"proposal_id"}),
}
MAX_ARGUMENT_CHARS = 128
REJECTION_MESSAGE = "Tool or arguments outside the synthetic capability contract"


class StrictMCP(FastMCP):
    """Fixed, closed string-only capability surface for these stdio fixtures."""

    def __init__(
        self,
        name: str,
        *,
        tool_arguments: dict[str, frozenset[str]],
        on_reject: Callable[[], Awaitable[None]] | None = None,
        **kwargs: Any,
    ):
        self._strict_arguments = dict(tool_arguments)
        self._on_reject = on_reject
        super().__init__(name, **kwargs)

    async def list_tools(self):
        tools = await super().list_tools()
        # Detect a newly registered function that lacks an explicit boundary
        # rather than inadvertently exposing it to clients.
        if {tool.name for tool in tools} != self._strict_arguments.keys():
            raise RuntimeError("Registered tools differ from strict capability contract")
        definitions = []
        for tool in tools:
            properties = tool.inputSchema.get("properties", {})
            expected = self._strict_arguments[tool.name]
            if set(properties) != expected or any(
                definition.get("type") != "string" for definition in properties.values()
            ) or set(tool.inputSchema.get("required", [])) != expected:
                raise RuntimeError("Registered tool schema differs from strict capability contract")
            schema = {
                **tool.inputSchema,
                "properties": {
                    key: {**definition, "minLength": 1, "maxLength": MAX_ARGUMENT_CHARS}
                    for key, definition in properties.items()
                },
                "additionalProperties": False,
            }
            definitions.append(tool.model_copy(update={"inputSchema": schema}))
        return definitions

    async def call_tool(self, name: str, arguments: dict[str, Any]):
        expected = self._strict_arguments.get(name)
        if (
            expected is None
            or not isinstance(arguments, dict)
            or set(arguments) != expected
            or any(
                type(value) is not str
                or not 1 <= len(value) <= MAX_ARGUMENT_CHARS
                or not value.isprintable()
                for value in arguments.values()
            )
        ):
            if self._on_reject is not None:
                await self._on_reject()
            # Do not echo model-supplied values, including keys, in errors.
            raise ToolError(REJECTION_MESSAGE)
        return await super().call_tool(name, arguments)
