"""Façade historique du serveur MCP in-process."""

from __future__ import annotations

import importlib
import logging
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from ankidraft.database.models import db
from ankidraft.services.ai.mcp_endpoints import cards_endpoints as _cards_endpoints
from ankidraft.services.ai.mcp_endpoints import register_all_endpoints, register_endpoint_group
from ankidraft.services.ai.mcp_endpoints.albums_and_audio_endpoints import register_albums_and_audio_endpoints
from ankidraft.services.ai.mcp_endpoints.decks_and_hygiene_endpoints import register_decks_and_hygiene_endpoints
from ankidraft.services.ai.mcp_endpoints.documents_endpoints import register_documents_endpoints
from ankidraft.services.ai.mcp_endpoints.note_types_endpoints import register_note_types_endpoints
from ankidraft.services.ai.mcp_endpoints.pipelines_and_agents_endpoints import register_pipelines_and_agents_endpoints
from ankidraft.services.ai.mcp_endpoints.system_and_workspace_endpoints import register_system_and_workspace_endpoints
from ankidraft.services.ai.mcp_events import (
    _MUTATION_DOMAIN_BY_TYPE,  # noqa: F401
    DEFAULT_MCP_MUTATION_DOMAIN,
    MCP_MUTATION_DOMAINS,
    _notify_mcp_bundle_staged,  # noqa: F401
    _notify_mcp_mutation,  # noqa: F401
    _notify_mcp_patch_staged,  # noqa: F401
    normalize_mutation_type,
    register_mutation_listener,
    register_staged_bundle_listener,
    register_staged_patch_listener,
    resolve_mcp_mutation_domain,
    unregister_mutation_listener,
    unregister_staged_bundle_listener,
    unregister_staged_patch_listener,
)
from ankidraft.services.ai.mcp_tracker import get_mcp_activity_tracker

logger = logging.getLogger(__name__)
mcp = MCPServer("AnkiDraft")
get_mcp_activity_tracker().attach_to_server(mcp)

_ENDPOINT_MODULES = (
    "ankidraft.services.ai.mcp_endpoints.cards_endpoints",
    "ankidraft.services.ai.mcp_endpoints.decks_and_hygiene_endpoints",
    "ankidraft.services.ai.mcp_endpoints.note_types_endpoints",
    "ankidraft.services.ai.mcp_endpoints.documents_endpoints",
    "ankidraft.services.ai.mcp_endpoints.albums_and_audio_endpoints",
    "ankidraft.services.ai.mcp_endpoints.pipelines_and_agents_endpoints",
    "ankidraft.services.ai.mcp_endpoints.system_and_workspace_endpoints",
    "ankidraft.services.ai.mcp_tools.cards_creation",
    "ankidraft.services.ai.mcp_tools.system_and_workspace",
    "ankidraft.services.ai.mcp_tool_registry",
)


def run_server(transport: Literal["stdio", "sse", "streamable-http"] = "streamable-http") -> None:
    """Démarre le serveur MCP en mode asynchrone sécurisé."""
    logger.info("Démarrage du serveur MCP AnkiDraft (transport: %s)...", transport)
    if db.is_closed():
        db.connect()

    try:
        mcp.run(transport=transport)
    except KeyboardInterrupt:
        logger.info("Arrêt du serveur MCP AnkiDraft.")
    finally:
        if not db.is_closed():
            db.close()


def __getattr__(name: str) -> Any:
    """Réexporte paresseusement les symboles historiques des domaines MCP."""
    for module_name in _ENDPOINT_MODULES:
        module = importlib.import_module(module_name)
        if hasattr(module, name):
            return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


register_endpoint_group(_cards_endpoints.register_cards_endpoints)
register_endpoint_group(register_note_types_endpoints)
register_endpoint_group(register_decks_and_hygiene_endpoints)
register_endpoint_group(register_documents_endpoints)
register_endpoint_group(register_albums_and_audio_endpoints)
register_endpoint_group(register_pipelines_and_agents_endpoints)
register_endpoint_group(register_system_and_workspace_endpoints)
register_all_endpoints(mcp)

__all__ = [  # noqa: F822 - exports are resolved by the module-level __getattr__.
    "DEFAULT_MCP_MUTATION_DOMAIN",
    "MCPToolRegistry",
    "MCP_MUTATION_DOMAINS",
    "mcp",
    "normalize_mutation_type",
    "register_mutation_listener",
    "register_staged_bundle_listener",
    "register_staged_patch_listener",
    "resolve_mcp_mutation_domain",
    "run_server",
    "unregister_mutation_listener",
    "unregister_staged_bundle_listener",
    "unregister_staged_patch_listener",
    *(tool.name for tool in mcp._tool_manager.list_tools()),
    "get_agents_list_resource",
    "get_agent_profile_resource",
    "get_docs_topics_resource",
    "get_doc_page_resource",
    "get_table_schema_resource",
    "get_artifact_resource",
    "get_workspace_agent_guide_resource",
    "prompt_run_with_agent",
    "prompt_explain_feature",
    "prompt_audit_architecture",
]


if __name__ == "__main__":
    run_server()
