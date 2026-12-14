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
    assert len(mcp._tool_manager.list_tools()) == 97
    assert len(mcp._resource_manager.list_resources()) + len(mcp._resource_manager.list_templates()) == 7
    assert len(mcp._prompt_manager.list_prompts()) == 3
    assert len(DEFAULT_CONSULTANT_TOOLS) == 77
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


def test_mcp_server_star_import_keeps_historical_exports() -> None:
    code = (
        "namespace = {}; exec('from ankidraft.services.ai.mcp_server import *', namespace); "
        "assert 'MCPToolRegistry' in namespace; "
        "assert 'prompt_run_with_agent' in namespace; "
        "assert 'get_workspace_agent_guide_resource' in namespace"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr


def test_registry_inherits_card_domain_mixins() -> None:
    from ankidraft.services.ai.mcp_tools.cards_audit import CardsAuditMixin
    from ankidraft.services.ai.mcp_tools.cards_creation import CardsCreationMixin
    from ankidraft.services.ai.mcp_tools.cards_proposals import CardsProposalsMixin
    from ankidraft.services.ai.mcp_tools.cards_query import CardsQueryMixin

    assert issubclass(MCPToolRegistry, CardsAuditMixin)
    assert issubclass(MCPToolRegistry, CardsQueryMixin)
    assert issubclass(MCPToolRegistry, CardsProposalsMixin)
    assert issubclass(MCPToolRegistry, CardsCreationMixin)


def test_register_all_endpoints_is_idempotent_for_each_server() -> None:
    server = MCPServer("MCP parity probe")

    mcp_endpoints.register_all_endpoints(server)
    mcp_endpoints.register_all_endpoints(server)

    source_tools = mcp._tool_manager.list_tools()
    copied_tools = server._tool_manager.list_tools()
    assert len(copied_tools) == len(source_tools) == 97
    assert [(tool.name, tool.parameters) for tool in copied_tools] == [(tool.name, tool.parameters) for tool in source_tools]
    assert len(server._resource_manager.list_resources()) == 3
    assert len(server._resource_manager.list_templates()) == 4
    assert len(server._prompt_manager.list_prompts()) == 3
    assert [resource.uri for resource in server._resource_manager.list_resources()] == [resource.uri for resource in mcp._resource_manager.list_resources()]
    assert [template.uri_template for template in server._resource_manager.list_templates()] == [template.uri_template for template in mcp._resource_manager.list_templates()]
    assert [prompt.name for prompt in server._prompt_manager.list_prompts()] == [prompt.name for prompt in mcp._prompt_manager.list_prompts()]


def test_workspace_guide_resource_uses_the_target_server_catalogue() -> None:
    server = MCPServer("MCP workspace guide probe")
    mcp_endpoints.register_all_endpoints(server)

    def probe_workspace_tool() -> str:
        """Outil disponible seulement sur le serveur de test."""
        return "ok"

    server.add_tool(probe_workspace_tool)
    resource = next(resource for resource in server._resource_manager.list_resources() if resource.uri == "workspace://agent-guide")

    guide = resource.fn()

    assert "probe_workspace_tool" in guide
    assert "init_agent_workspace" in mcp_endpoints.system_and_workspace_endpoints.get_workspace_agent_guide_resource()


def test_cards_endpoint_module_declares_and_registers_its_24_tools() -> None:
    from ankidraft.services.ai.mcp_endpoints.cards_endpoints import (
        CARD_ENDPOINTS,
        register_cards_endpoints,
    )

    server = MCPServer("MCP cards endpoints probe")
    register_cards_endpoints(server)
    register_cards_endpoints(server)

    tools = server._tool_manager.list_tools()
    expected_names = {
        "audit_deck_wozniak",
        "audit_card_wozniak",
        "find_duplicate_cards",
        "check_card_exists",
        "find_cards_by_content",
        "propose_card_refactor",
        "propose_cards_batch_refactor",
        "propose_card_split",
        "propose_card_deletion",
        "propose_batch_card_deletion",
        "get_deck_stats",
        "get_collection_panorama_360",
        "inspect_deck_deep_scan",
        "diagnose_deck_weaknesses",
        "refactor_cards_by_criteria",
        "get_note_full_profile_360",
        "get_cards_by_deck_or_tag",
        "get_notes_by_model",
        "create_note",
        "create_notes_batch",
        "set_card_flag",
        "get_flagged_cards",
        "suspend_card",
        "unsuspend_card",
    }
    assert len(CARD_ENDPOINTS) == len(tools) == 24
    assert set(CARD_ENDPOINTS) == {tool.name for tool in tools} == expected_names
    assert all(tool.fn.__module__.endswith("mcp_endpoints.cards_endpoints") for tool in tools)


def test_decks_and_note_type_endpoint_modules_declare_28_tools() -> None:
    from ankidraft.services.ai.mcp_endpoints.decks_and_hygiene_endpoints import (
        DECKS_AND_HYGIENE_ENDPOINTS,
        register_decks_and_hygiene_endpoints,
    )
    from ankidraft.services.ai.mcp_endpoints.note_types_endpoints import (
        NOTE_TYPES_ENDPOINTS,
        register_note_types_endpoints,
    )

    server = MCPServer("MCP Lot 3 endpoints probe")
    register_decks_and_hygiene_endpoints(server)
    register_note_types_endpoints(server)

    tools = server._tool_manager.list_tools()
    expected_names = set(DECKS_AND_HYGIENE_ENDPOINTS) | set(NOTE_TYPES_ENDPOINTS)
    assert len(DECKS_AND_HYGIENE_ENDPOINTS) == 18
    assert len(NOTE_TYPES_ENDPOINTS) == 10
    assert len(tools) == 28
    assert {tool.name for tool in tools} == expected_names
    assert all(tool.fn.__module__.startswith("ankidraft.services.ai.mcp_endpoints.") for tool in tools)


def test_documents_endpoint_module_declares_17_tools() -> None:
    from ankidraft.services.ai.mcp_endpoints.documents_endpoints import (
        DOCUMENTS_ENDPOINTS,
        register_documents_endpoints,
    )

    server = MCPServer("MCP Lot 4 endpoints probe")
    register_documents_endpoints(server)

    tools = server._tool_manager.list_tools()
    expected_names = {
        "propose_anchor_correction",
        "search_knowledge_context",
        "search_document",
        "get_pdf_page_inventory",
        "get_pdf_page",
        "format_markdown_document",
        "render_anki_html",
        "get_document_outline",
        "structure_document_sections",
        "structure_transcript_for_ai",
        "exclude_document_region",
        "neutralize_document_region",
        "update_document_content",
        "reindex_document",
        "diagnose_domain_knowledge_gaps",
        "ingest_authority_source",
        "query_peewee",
    }
    assert len(DOCUMENTS_ENDPOINTS) == len(tools) == 17
    assert {tool.name for tool in tools} == set(DOCUMENTS_ENDPOINTS) == expected_names
    assert all(tool.fn.__module__.endswith("mcp_endpoints.documents_endpoints") for tool in tools)


def test_remaining_endpoint_modules_register_tools_resources_and_prompts() -> None:
    from ankidraft.services.ai.mcp_endpoints.albums_and_audio_endpoints import (
        ALBUMS_AND_AUDIO_ENDPOINTS,
        register_albums_and_audio_endpoints,
    )
    from ankidraft.services.ai.mcp_endpoints.pipelines_and_agents_endpoints import (
        PIPELINES_AND_AGENTS_ENDPOINTS,
        register_pipelines_and_agents_endpoints,
    )
    from ankidraft.services.ai.mcp_endpoints.system_and_workspace_endpoints import (
        SYSTEM_AND_WORKSPACE_ENDPOINTS,
        register_system_and_workspace_endpoints,
    )

    server = MCPServer("MCP Lot 5 endpoints probe")
    register_albums_and_audio_endpoints(server)
    register_pipelines_and_agents_endpoints(server)
    register_system_and_workspace_endpoints(server)

    tools = server._tool_manager.list_tools()
    assert len(ALBUMS_AND_AUDIO_ENDPOINTS) == 7
    assert len(PIPELINES_AND_AGENTS_ENDPOINTS) == 11
    assert len(SYSTEM_AND_WORKSPACE_ENDPOINTS) == 10
    assert len(tools) == 28
    assert all(tool.fn.__module__.startswith("ankidraft.services.ai.mcp_endpoints.") for tool in tools)
    assert {resource.uri for resource in server._resource_manager.list_resources()} == {
        "agents://list",
        "docs://topics",
        "workspace://agent-guide",
    }
    assert {template.uri_template for template in server._resource_manager.list_templates()} == {
        "agents://{agent_name}",
        "docs://page/{doc_path}",
        "ankidraft://schema/{table_name}",
        "artifact://{filename}",
    }
    assert {prompt.name for prompt in server._prompt_manager.list_prompts()} == {
        "run_with_agent",
        "explain_ankiforge_feature",
        "audit_architecture_compliance",
    }


def test_note_type_migration_mixin_has_a_dedicated_module() -> None:
    from ankidraft.services.ai.mcp_tools.note_type_migration import NoteTypeMigrationMixin

    assert NoteTypeMigrationMixin.__module__ == "ankidraft.services.ai.mcp_tools.note_type_migration"
    assert issubclass(MCPToolRegistry, NoteTypeMigrationMixin)


def test_registry_inherits_a_dedicated_pdf_tools_mixin() -> None:
    from ankidraft.services.ai.mcp_tools.documents_pdf import DocumentsPdfMixin

    assert DocumentsPdfMixin.__module__ == "ankidraft.services.ai.mcp_tools.documents_pdf"
    assert issubclass(MCPToolRegistry, DocumentsPdfMixin)
