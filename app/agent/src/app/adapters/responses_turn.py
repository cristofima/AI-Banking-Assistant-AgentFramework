"""Map one Responses request to a native workflow turn."""

from agent_framework.foundry import ResponsesRequest, WorkflowTurn

_REPLY_ITEM_TYPES = frozenset({"mcp_approval_response", "function_call_output"})


def parse_input(request: ResponsesRequest) -> WorkflowTurn:
    """Resume a pending approval from replies, otherwise start from this turn's messages."""
    items = request.get_input_items()
    if items and all(item.get("type") in _REPLY_ITEM_TYPES for item in items):
        return WorkflowTurn(responses=request.get_workflow_responses())
    return WorkflowTurn(input=request.get_input_messages())
