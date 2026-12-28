"""Unit tests for ``agent_common.handle_node_tool_error``."""

from types import SimpleNamespace

from google.adk.tools._node_tool import NodeTool
from google.adk.tools.function_tool import FunctionTool
from google.adk.workflow import Workflow

from agent_common import PipelineRequest, handle_node_tool_error


def _noop() -> dict[str, str]:
    return {"status": "ok"}


def test_handle_node_tool_error_formats_nodetool_error():
    wf = Workflow(name="wf", edges=[("START", _noop)], input_schema=PipelineRequest)
    tool = NodeTool(node=wf)

    result = handle_node_tool_error(
        tool=tool,
        args={"request": "go"},
        tool_context=SimpleNamespace(),  # type: ignore[arg-type]
        error=RuntimeError("boom"),
    )

    assert result == {"result": "Error running node wf: boom"}


def test_handle_node_tool_error_ignores_non_nodetool():
    tool = FunctionTool(_noop)

    result = handle_node_tool_error(
        tool=tool,
        args={},
        tool_context=SimpleNamespace(),  # type: ignore[arg-type]
        error=RuntimeError("boom"),
    )

    assert result is None


def test_root_agents_wire_handle_node_tool_error():
    from creative_agent.agent import root_agent as creative_root
    from interactive_creative.agent import root_agent as interactive_root
    from trend_scout.agent import root_agent as scout_root

    for root in (creative_root, interactive_root, scout_root):
        assert handle_node_tool_error in root.canonical_on_tool_error_callbacks
