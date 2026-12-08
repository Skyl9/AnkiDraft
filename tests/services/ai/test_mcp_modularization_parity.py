"""Contrats de parité du socle modulaire MCP."""

from __future__ import annotations

import subprocess
import sys

from mcp.server.mcpserver import MCPServer

from ankidraft.services.ai import mcp_endpoints, mcp_events, mcp_server
from ankidraft.services.ai.mcp_server import mcp
from ankidraft.services.ai.mcp_tool_registry import (
    DEFAULT_CONSULTANT_TOOLS,
    ConsultantToolRegistry,
    MCPToolRegistry,
)


def test_mcp_endpoint_catalogue_and_consultant_schemas_keep_parity() -> None:
    assert len(mcp._tool_manager.list_tools()) == 94
    assert len(mcp._resource_manager.list_resources()) + len(mcp._resource_manager.list_templates()) == 7
    assert len(mcp._prompt_manager.list_prompts()) == 3
    assert len(DEFAULT_CONSULTANT_TOOLS) == 74
    assert ConsultantToolRegistry is MCPToolRegistry
    assert mcp_server.MCP_MUTATION_DOMAINS is mcp_events.MCP_MUTATION_DOMAINS
    assert mcp_server._MUTATION_DOMAIN_BY_TYPE is mcp_events._MUTATION_DOMAIN_BY_TYPE
    assert mcp_server._notify_mcp_mutation is mcp_events._notify_mcp_mutation
    assert mcp_server._notify_mcp_patch_staged is mcp_events._notify_mcp_patch_staged
    assert mcp_server._notify_mcp_bundle_staged is mcp_events._notify_mcp_bundle_staged


def test_mcp_events_and_common_import_without_server() -> None:
    code = "import sys; import ankidraft.services.ai.mcp_events; import ankidraft.services.ai.mcp_tools.common; assert 'ankidraft.services.ai.mcp_server' not in sys.modules"
    completed = subprocess.run(
        [sys.executable, "-c", code],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr


def test_register_all_endpoints_is_idempotent_for_each_server() -> None:
    server = MCPServer("MCP parity probe")

    mcp_endpoints.register_all_endpoints(server)
    mcp_endpoints.register_all_endpoints(server)

    source_tools = mcp._tool_manager.list_tools()
    copied_tools = server._tool_manager.list_tools()
    assert len(copied_tools) == len(source_tools) == 94
    assert [(tool.name, tool.parameters) for tool in copied_tools] == [(tool.name, tool.parameters) for tool in source_tools]
    assert len(server._resource_manager.list_resources()) == 3
    assert len(server._resource_manager.list_templates()) == 4
    assert len(server._prompt_manager.list_prompts()) == 3
    assert [resource.uri for resource in server._resource_manager.list_resources()] == [resource.uri for resource in mcp._resource_manager.list_resources()]
    assert [template.uri_template for template in server._resource_manager.list_templates()] == [template.uri_template for template in mcp._resource_manager.list_templates()]
    assert [prompt.name for prompt in server._prompt_manager.list_prompts()] == [prompt.name for prompt in mcp._prompt_manager.list_prompts()]
