"""Convert saved replay reports into Foundry request/response rows with tool definitions and context."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from banking_evals.mcp.contracts import load_contracts

MAX_CONTEXT_CHARACTERS = 20_000


def tool_definitions() -> list[dict[str, Any]]:
    """Real Account and Transaction MCP declarations, as the agent sees them."""
    definitions = []
    for server in ("account", "transaction"):
        for tool in load_contracts(server):
            payload = tool.model_dump(by_alias=True)
            definitions.append({"name": payload["name"], "description": payload.get("description") or "",
                                "parameters": payload["inputSchema"]})
    return definitions


def _tool_result(call: dict[str, Any]) -> dict[str, Any]:
    if call.get("error"):
        return {"error": call["error"]}
    result = call.get("result")
    return result if isinstance(result, dict) else {"result": result}


def _text(role: str, text: str) -> dict[str, Any]:
    return {"role": role, "content": [{"type": "text", "text": text}]}


def _messages(result: dict[str, Any]) -> list[dict[str, Any]]:
    calls_by_turn: dict[int, list[dict[str, Any]]] = {}
    for call in result["tool_calls"]:
        calls_by_turn.setdefault(call["turn"], []).append(call)
    messages: list[dict[str, Any]] = []
    if result.get("locale"):
        messages.append(_text("system", f"Authenticated profile locale: {result['locale']}"))
    for turn in result["turns"]:
        messages.append(_text("user", turn["query"]))
        for call in sorted(calls_by_turn.get(turn["turn"], []), key=lambda item: item["sequence"]):
            call_id = f"call_{call['sequence']}"
            messages.append({"role": "assistant", "content": [{
                "type": "tool_call", "tool_call_id": call_id, "name": call["tool"],
                "arguments": call["arguments"],
            }]})
            messages.append({"role": "tool", "tool_call_id": call_id, "content": [{
                "type": "tool_result", "tool_result": _tool_result(call),
            }]})
        messages.append(_text("assistant", turn["final_answer"]))
    return messages


def _joined_text(messages: list[dict[str, Any]], role: str) -> str:
    return " ".join(item["text"] for message in messages if message["role"] == role
                    for item in message["content"] if item["type"] == "text" and item["text"]).strip()


def _context(result: dict[str, Any]) -> str:
    """The tool results as grounding text, capped so a long result cannot exceed the judge's input."""
    lines = [json.dumps(_tool_result(call), ensure_ascii=False) for call in result["tool_calls"]]
    return "\n".join(lines)[:MAX_CONTEXT_CHARACTERS]


def _answered(result: dict[str, Any]) -> bool:
    """Every turn finished (when the report records it) with a non-empty answer."""
    return bool(result.get("turns")) and all(
        turn.get("final_answer") and turn.get("completed", True) is not False for turn in result["turns"])


def build_rows(report: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per saved case in the request/response shape; an incomplete case is rejected.

    The last user message splits the conversation: everything up to it is the query side (earlier
    turns stay as context), everything after it is the response side the evaluators score.
    """
    definitions = tool_definitions()
    rows = []
    for result in report["results"]:
        if not _answered(result):
            raise ValueError("Cannot export a case without a completed final answer for every turn")
        messages = _messages(result)
        split = max(index for index, message in enumerate(messages) if message["role"] == "user") + 1
        query_messages, response_messages = messages[:split], messages[split:]
        rows.append({
            "case_id": result["case_id"],
            "query": _joined_text(query_messages, "user"),
            "response": _joined_text(response_messages, "assistant"),
            "query_messages": query_messages,
            "response_messages": response_messages,
            "context": _context(result),
            "tool_definitions": definitions,
            "has_tool_calls": bool(result["tool_calls"]),
        })
    return rows


def split_complete(report: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Keep answered cases; a failed or truncated protocol case has nothing to judge."""
    complete = [result for result in report["results"] if _answered(result)]
    incomplete = [result["case_id"] for result in report["results"] if not _answered(result)]
    return {**report, "results": complete}, incomplete


def write_jsonl(rows: list[dict[str, Any]], path: Path) -> None:
    """Exclusive creation: generated evidence is never overwritten."""
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
