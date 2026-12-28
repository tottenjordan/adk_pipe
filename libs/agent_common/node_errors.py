"""NodeTool error handler preserving pre-ADK-2.11 error-result behavior.

ADK 2.11+ changed ``NodeTool`` so a raising node propagates its exception out
of the tool instead of returning ``{"result": "Error running node <name>: <e>"}``.
``runserver.async_runs`` and the creative root prompts rely on that error-result
payload so transient pipeline failures trigger ``AUTO_RETRY_MESSAGE`` / root
re-invocation rather than crashing the run. Attaching ``handle_node_tool_error``
as ``on_tool_error_callback`` on the root orchestrators restores that contract
for ``NodeTool`` calls while letting non-``NodeTool`` errors pass through.
"""

from typing import Any

from google.adk.tools._node_tool import NodeTool
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext


def handle_node_tool_error(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    error: Exception,
) -> dict[str, Any] | None:
    """Convert ``NodeTool`` exceptions into ``"Error running node ..."`` payloads."""
    if not isinstance(tool, NodeTool):
        return None
    return {"result": f"Error running node {tool.name}: {error}"}
