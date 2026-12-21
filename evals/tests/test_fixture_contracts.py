"""Keeps the synthetic MCP reply fixtures aligned with the real Account/Transaction tool contracts."""

import json

import pytest

from banking_evals.mcp_replay import load_contracts
from banking_evals.resources import repository_root

DATASETS = repository_root() / "evals" / "datasets"
SERVERS = ("account", "transaction")


def _replies() -> list[tuple[str, str, dict]]:
    found = []
    for name in ("replay_cases.json", "judged_cases.json", "semantic_cases.json"):
        data = json.loads((DATASETS / name).read_text(encoding="utf-8"))
        for case in data["cases"] if isinstance(data, dict) else data:
            for server in SERVERS:
                for reply in case.get(server, []):
                    found.append((f"{name}:{case['id']}", server, reply))
    return found


REPLIES = _replies()


def test_fixtures_cover_replies() -> None:
    assert REPLIES


@pytest.mark.parametrize(("case", "server", "reply"), REPLIES, ids=lambda v: v if isinstance(v, str) else "")
def test_reply_matches_tool_contract(case: str, server: str, reply: dict) -> None:
    schemas = {tool.name: tool.input_schema for tool in load_contracts(server)}
    assert reply["tool"] in schemas, f"{case}: {server} has no tool {reply['tool']}"
    schema = schemas[reply["tool"]]
    arguments = set(reply["arguments"])
    assert arguments <= set(schema.get("properties", {})), f"{case}: unknown arguments {arguments}"
    assert set(schema.get("required", [])) <= arguments, f"{case}: missing required arguments"
