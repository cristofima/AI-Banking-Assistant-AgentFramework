"""Offline contract checks for the declarative banking Toolbox services."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
import yaml


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def manifest() -> dict[str, Any]:
    manifest_path = REPOSITORY_ROOT / "app" / "agent" / "azure.yaml"
    return yaml.safe_load(manifest_path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("service", ["account", "transaction"])
def test_toolbox_approval_policy_targets_active_mcp_tools(
    manifest: dict[str, Any], service: str,
) -> None:
    source_path = (
        REPOSITORY_ROOT / "app" / "business-api" / service / "src"
        / f"banking_{service}" / "mcp_tools.py"
    )
    module = ast.parse(source_path.read_text(encoding="utf-8"))
    active_tools: set[str] = set()
    for node in module.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if (
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and isinstance(decorator.func.value, ast.Name)
                and decorator.func.value.id == "mcp"
                and decorator.func.attr == "tool"
            ):
                exported_name = next(
                    (keyword.value for keyword in decorator.keywords if keyword.arg == "name"),
                    None,
                )
                if exported_name is None:
                    active_tools.add(node.name)
                else:
                    assert isinstance(exported_name, ast.Constant)
                    assert isinstance(exported_name.value, str)
                    active_tools.add(exported_name.value)
    server = manifest["services"][f"{service}-tools"]["tools"][0]
    assert active_tools
    approval = server["require_approval"]
    if service == "account":
        assert approval == "never"
        return
    exempt = set(approval["never"]["tool_names"])
    assert set(approval) == {"never"}
    assert len(approval["never"]["tool_names"]) == len(exempt)
    assert exempt <= active_tools
    assert not exempt & {
        "reportTransactionDispute", "recoverTransactionDispute", "respondToDisputeApproval",
    }


@pytest.mark.parametrize("service", ["account", "transaction"])
def test_each_toolbox_contains_only_its_connection_backed_server(
    manifest: dict[str, Any], service: str,
) -> None:
    toolbox = manifest["services"][f"{service}-tools"]
    assert toolbox["host"] == "azure.ai.toolbox"
    assert len(toolbox["tools"]) == 1
    server = toolbox["tools"][0]
    assert server["server_label"] == service
    assert server["server_url"] == f"${{{service.upper()}_MCP_URL}}"
    assert server["type"] == "mcp"
    assert server["project_connection_id"] == f"{service}-mcp"
    assert set(server) == {
        "type", "server_label", "server_url", "project_connection_id", "require_approval",
    }
    assert f"{service}-tools" in manifest["services"]["home-banking-agent"]["uses"]
    assert "banking-tools" not in manifest["services"]
    assert manifest["services"]["home-banking-agent"]["env"]["AGENT_RUNTIME"] == "foundry"
