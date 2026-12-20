"""How each evaluator reads an exported row, mirroring the agent-framework Foundry pipeline.

Foundry accepts either the unified `messages` shape or the request/response shape on one
evaluation, never both. Rows use request/response: quality evaluators read the `query` and
`response` strings, agent and rubric evaluators read the message arrays, and the portal shows
exactly the columns an evaluator maps.
"""

from __future__ import annotations

from typing import Any

from banking_evals.foundry.config import JudgeEvaluator

MESSAGE_EVALUATORS = frozenset({
    "builtin.intent_resolution", "builtin.task_adherence", "builtin.task_completion",
    "builtin.task_navigation_efficiency", "builtin.tool_call_accuracy", "builtin.tool_selection",
    "builtin.tool_input_accuracy", "builtin.tool_output_utilization", "builtin.tool_call_success",
    "builtin.output_quality", "builtin.tool_use_quality",
})
TOOL_DEFINITION_EVALUATORS = frozenset({
    "builtin.intent_resolution", "builtin.task_adherence", "builtin.task_completion",
    "builtin.tool_call_accuracy", "builtin.tool_selection", "builtin.tool_input_accuracy",
    "builtin.tool_output_utilization", "builtin.tool_call_success", "builtin.output_quality",
    "builtin.tool_use_quality",
})


def uses_tool_definitions(evaluator: JudgeEvaluator) -> bool:
    """Foundry rejects a row that carries tool definitions unless every evaluator of the evaluation maps them."""
    return evaluator.rubric is not None or evaluator.builtin in TOOL_DEFINITION_EVALUATORS


def data_mapping(evaluator: JudgeEvaluator) -> dict[str, str]:
    if evaluator.rubric is not None or evaluator.builtin in MESSAGE_EVALUATORS:
        mapping = {"query": "{{item.query_messages}}", "response": "{{item.response_messages}}"}
    else:
        mapping = {"query": "{{item.query}}", "response": "{{item.response}}"}
    if evaluator.builtin == "builtin.groundedness":
        mapping["context"] = "{{item.context}}"
    if uses_tool_definitions(evaluator):
        mapping["tool_definitions"] = "{{item.tool_definitions}}"
    return mapping


def item_schema(with_tools: bool) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "case_id": {"type": "string"},
        "query": {"type": "string"},
        "response": {"type": "string"},
        "query_messages": {"type": "array"},
        "response_messages": {"type": "array"},
        "context": {"type": "string"},
    }
    if with_tools:
        properties["tool_definitions"] = {"type": "array"}
    return {"type": "object", "properties": properties, "required": ["case_id", "query", "response"]}


def item_for(row: dict[str, Any], with_tools: bool) -> dict[str, Any]:
    """The row as one evaluation item: tool definitions only when the evaluation declares them."""
    fields = ("case_id", "query", "response", "query_messages", "response_messages", "context")
    item = {field: row[field] for field in fields}
    if with_tools:
        item["tool_definitions"] = row["tool_definitions"]
    return item
