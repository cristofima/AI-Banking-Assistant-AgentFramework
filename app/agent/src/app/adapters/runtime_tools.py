"""Build direct MCP tools and experimental Foundry-only Toolbox tools."""

from __future__ import annotations

import os
from typing import Any

from agent_framework import MCPStreamableHTTPTool
from agent_framework.foundry import FoundryToolbox
from azure.ai.agentserver.core import get_request_context
from azure.core.credentials import TokenCredential
from azure.core.credentials_async import AsyncTokenCredential
from mcp import Client

from app.common.internal_identity import mcp_header_provider


ACCOUNT_TOOLS = (
    "getAccountsByUserName", "getAccountDetails", "getRegisteredBeneficiary",
    "getCreditCards", "discoverCardsBySuffix", "getCardDetails",
)
TRANSACTION_TOOLS = (
    "getTransactionsByRecipientName", "getCardTransactions", "getLastTransactions",
    "getTransactionRecognitionContext", "previewTransactionDispute",
    "reportTransactionDispute", "recoverTransactionDispute", "respondToDisputeApproval",
    "listSupportCases", "getSupportCase", "getSupportCaseTimeline",
)
# The Toolbox definitions carry no require_approval metadata, which the SDK treats as
# "always require". Reads are exempt locally; dispute mutations keep requiring approval.
READ_ONLY_TOOLS = frozenset(ACCOUNT_TOOLS) | {
    "getTransactionsByRecipientName", "getCardTransactions", "getLastTransactions",
    "getTransactionRecognitionContext", "previewTransactionDispute",
    "listSupportCases", "getSupportCase", "getSupportCaseTimeline",
}


def build_mcp_tool(
    name: str,
    url: str,
    identity_secret: str,
    mcp_client: Client | None = None,
) -> MCPStreamableHTTPTool:
    """Build a direct MCP tool, or wrap a caller-supplied session without dynamic headers."""
    # The SDK rejects dynamic header providers for caller-supplied MCP sessions.
    return MCPStreamableHTTPTool(
        name=name,
        url=url if mcp_client is None else None,
        mcp_client=mcp_client,
        header_provider=mcp_header_provider(identity_secret) if mcp_client is None else None,
    )


def build_toolbox_tools(
    runtime: str,
    project_endpoint: str,
    credential: TokenCredential | AsyncTokenCredential,
    identity_secret: str,
) -> tuple[MCPStreamableHTTPTool, MCPStreamableHTTPTool]:
    """Build hosted Toolbox tools; local execution uses direct MCP instead."""
    native_oauth = os.environ.get("MCP_IDENTITY_MODE", "hmac") == "oauth"
    if runtime != "foundry":
        raise ValueError("AGENT_RUNTIME must be foundry for Toolbox")
    if not project_endpoint.strip():
        raise ValueError("FOUNDRY_PROJECT_ENDPOINT is required for Toolbox")
    base = project_endpoint.rstrip("/")
    identity_headers = None if native_oauth else mcp_header_provider(identity_secret)

    def header_provider(runtime_kwargs: dict[str, Any]) -> dict[str, str]:
        if identity_headers is None:
            # The platform's per-user OAuth connection supplies the MCP bearer;
            # no banking grant or signer is forwarded, and a platform caller is required.
            if not get_request_context().call_id:
                raise ValueError("Native OAuth Toolbox requires a platform request call ID")
            return {}
        # Azure owns Authorization on this hop. Forwarding this separate header
        # downstream is experimental; banking MCP authentication stays fail-closed.
        headers = identity_headers(runtime_kwargs)
        return {"x-banking-mcp-authorization": headers["Authorization"]}

    def toolbox(service: str, names: tuple[str, ...]) -> FoundryToolbox:
        # Each Toolbox lists only its own connection, so a user is asked to consent to
        # the connections of the Toolboxes an agent opens, not to every banking one.
        return FoundryToolbox(
            credential,
            url=f"{base}/toolboxes/{service}-tools/mcp?api-version=v1",
            name=f"{service} Toolbox",
            allowed_tools=[f"{service}___{name}" for name in names],
            approval_mode={
                "never_require_approval": [
                    f"{service}___{name}" for name in names if name in READ_ONLY_TOOLS
                ],
                "default": "always_require",
            },
            header_provider=header_provider,
        )

    return toolbox("account", ACCOUNT_TOOLS), toolbox("transaction", TRANSACTION_TOOLS)
