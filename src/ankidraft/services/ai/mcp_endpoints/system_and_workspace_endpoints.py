"""Wrappers FastMCP du domaine system and workspace."""

import json
import logging
from typing import Any

from mcp.server.mcpserver import MCPServer

from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry
from ankidraft.utils.jinja_sandbox import create_prompt_environment

logger = logging.getLogger(__name__)
_PROMPT_ENV = create_prompt_environment()


def search_app_documentation(query: str, category: str = "", limit: int = 5, scope: str = "user") -> str:
    """Recherche des explications, guides et références d'architecture dans la documentation officielle d'AnkiDraft via SQLite FTS5 BM25."""
    return MCPToolRegistry.search_app_documentation(query, category, limit, scope=scope)


def read_app_doc_page(doc_path: str, section_anchor: str = "", scope: str = "user") -> str:
    """Consulte le contenu intégral ou une section d'une page de documentation officielle d'AnkiDraft (ex: 'features/consultant_mcp.md')."""
    return MCPToolRegistry.read_app_doc_page(doc_path, section_anchor, scope=scope)


def list_app_doc_topics(category: str = "", scope: str = "user") -> str:
    """Consulte le sommaire exhaustif de la documentation officielle d'AnkiDraft classé par thématiques."""
    return MCPToolRegistry.list_app_doc_topics(category, scope=scope)


def get_feature_quick_help(feature_name: str, scope: str = "user") -> str:
    """Obtient une synthèse immédiate d'une fonctionnalité clé (Ollama, KaTeX, DAG, RAG, Wozniak, Nuitka, Smart Merge, MCP)."""
    return MCPToolRegistry.get_feature_quick_help(feature_name, scope=scope)


def init_agent_workspace(
    agent_type: str = "generic",
    workspace_path: str = "",
    include_catalogue: bool = True,
    force: bool = False,
) -> str:
    """Amorce un workspace commun avec une destination, ou renvoie le guide adapté sans écriture."""
    return MCPToolRegistry.init_agent_workspace(
        agent_type,
        workspace_path,
        include_catalogue,
        force,
        tools=_all_tool_functions(),
    )


def export_deck_apkg(
    deck_name: str,
    output_path: str = "",
    include_media: bool = True,
) -> str:
    """Exporte un paquet de cartes au format Anki .apkg autonome à IDs stables (préservant flags et suspension)."""
    return MCPToolRegistry.export_deck_apkg(
        deck_name=deck_name,
        output_path=output_path,
        include_media=include_media,
    )


def trigger_manual_backup(reason: str = "") -> str:
    """Déclenche un instantané de sécurité atomique SQLite horodaté de la collection dans le profil actif."""
    return MCPToolRegistry.trigger_manual_backup(reason=reason)


def check_guide_version(
    workspace_path: str = "",
    file_path: str = "",
    guide_path: str = "",
    path: str = "",
    agent_type: str = "generic",
) -> str:
    """Compare le hash de version d'un guide sur disque avec la version courante du serveur."""
    return MCPToolRegistry.check_guide_version(workspace_path, file_path, guide_path, path, agent_type)


def audit_workspace_drift(workspace_path: str = "") -> str:
    """Audite le dérive d'un workspace agentique et retourne le rapport JSON complet.

    Permet à un agent externe (Antigravity, Claude Code) de s'auto-auditer au démarrage.
    L'audit est en lecture seule : aucun fichier n'est altéré.
    """
    return MCPToolRegistry.audit_workspace_drift(workspace_path)


def sync_agent_workspace(workspace_path: str = "", align_active_profile: bool = True) -> str:
    """Resynchronise un workspace agentique selon la politique 3-Way non destructive.

    Met à jour exclusivement les fichiers système en dérive (OUTDATED, DESYNC) et
    préserve 100% des fichiers utilisateur (profils, modèles partagés, symlinks).
    """
    return MCPToolRegistry.sync_agent_workspace(workspace_path, align_active_profile)


def get_docs_topics_resource() -> str:
    """Retourne la liste hiérarchique complète des chapitres et pages de la documentation officielle."""
    return MCPToolRegistry.list_app_doc_topics()


def get_doc_page_resource(doc_path: str) -> str:
    """Fournit le contenu brut Markdown d'une page de documentation officielle."""
    return MCPToolRegistry.read_app_doc_page(doc_path)


def get_table_schema_resource(table_name: str) -> str:
    """Fournit le schéma complet d'une table métier (colonnes, index, FK, contraintes) au format JSON.

    Cette resource MCP expose l'introspection de schéma de manière sécurisée (application-driven),
    sans autoriser l'accès direct à sqlite_master ni aux tables système/sensibles.
    """

    try:
        schema_data = MCPToolRegistry._get_table_schema_data(table_name)
        return json.dumps(schema_data, ensure_ascii=False, indent=2)
    except PermissionError as e:
        return json.dumps({"status": "error", "error_code": "FORBIDDEN", "message": str(e)}, ensure_ascii=False)
    except ValueError as e:
        return json.dumps({"status": "error", "error_code": "NOT_FOUND", "message": str(e)}, ensure_ascii=False)
    except Exception as e:
        logger.error("Erreur get_table_schema_resource pour '%s' : %s", table_name, e)
        return json.dumps({"status": "error", "error_code": "INTERNAL_ERROR", "message": f"Erreur interne : {e}"}, ensure_ascii=False)


def get_artifact_resource(filename: str) -> str:
    """Fournit le contenu brut d'un artefact d'échange agent via une ressource MCP standardisée."""
    return MCPToolRegistry.read_mcp_artifact(filename)


def get_workspace_agent_guide_resource() -> str:
    """Sert le contenu du guide d'amorçage (version generic) en lecture temps réel."""
    return MCPToolRegistry.render_workspace_guide("generic", True, _all_tool_functions())


def prompt_explain_feature(feature_name: str) -> str:
    """Prompt guidé pour expliquer pas à pas une fonctionnalité d'AnkiDraft avec extraits officiels."""
    doc_summary = MCPToolRegistry.get_feature_quick_help(feature_name)
    return _PROMPT_ENV.from_string(
        "Tu es un expert d'AnkiDraft. Explique la fonctionnalité '{{ feature_name }}' en t'appuyant sur la documentation officielle ci-dessous :\n\n"
        "<<< CONTENU UTILISATEUR (FONCTIONNALITÉ) >>>\n{{ feature_name }}\n<<< FIN >>>\n\n"
        "<<< CONTENU DOCUMENTATION OFFICIELLE >>>\n{{ doc_summary }}\n<<< FIN >>>\n\n"
        "Donne des exemples concrets d'utilisation et les bonnes pratiques recommandées."
    ).render(feature_name=feature_name, doc_summary=doc_summary)


def prompt_audit_architecture(target_code_or_rule: str) -> str:
    """Prompt guidé pour vérifier la conformité d'un code ou d'une conception avec les 9 dossiers d'architecture AnkiDraft."""
    arch_doc = MCPToolRegistry.read_app_doc_page("Dossier_architecture/02_architecture_technique.md")
    return _PROMPT_ENV.from_string(
        "Tu es l'architecte en chef d'AnkiDraft. Vérifie que le code ou la proposition suivante respecte les principes architecturaux "
        "décrits dans la documentation :\n\n"
        "<<< CONTENU DOCUMENTATION ARCHITECTURE >>>\n{{ arch_doc }}...\n<<< FIN >>>\n\n"
        "Élément à auditer :\n<<< CONTENU UTILISATEUR >>>\n{{ target_code_or_rule }}\n<<< FIN >>>"
    ).render(arch_doc=arch_doc[:2500], target_code_or_rule=target_code_or_rule)


SYSTEM_AND_WORKSPACE_ENDPOINTS_TOOL_NAMES = (
    "search_app_documentation",
    "read_app_doc_page",
    "list_app_doc_topics",
    "get_feature_quick_help",
    "init_agent_workspace",
    "export_deck_apkg",
    "trigger_manual_backup",
    "check_guide_version",
    "audit_workspace_drift",
    "sync_agent_workspace",
)
SYSTEM_AND_WORKSPACE_ENDPOINTS = {name: globals()[name] for name in SYSTEM_AND_WORKSPACE_ENDPOINTS_TOOL_NAMES}


def register_system_and_workspace_endpoints(server: MCPServer) -> None:
    """Enregistre les endpoints du domaine de façon idempotente."""
    existing_tools = {tool.name for tool in server._tool_manager.list_tools()}
    for name in SYSTEM_AND_WORKSPACE_ENDPOINTS_TOOL_NAMES:
        if name not in existing_tools:
            server.add_tool(SYSTEM_AND_WORKSPACE_ENDPOINTS[name])

    existing_resources = {resource.uri for resource in server._resource_manager.list_resources()}
    existing_templates = {template.uri_template for template in server._resource_manager.list_templates()}
    if "docs://topics" not in existing_resources:
        server.resource("docs://topics")(get_docs_topics_resource)
    if "docs://page/{doc_path}" not in existing_templates:
        server.resource("docs://page/{doc_path}")(get_doc_page_resource)
    if "ankidraft://schema/{table_name}" not in existing_templates:
        server.resource("ankidraft://schema/{table_name}")(get_table_schema_resource)
    if "artifact://{filename}" not in existing_templates:
        server.resource("artifact://{filename}")(get_artifact_resource)
    if "workspace://agent-guide" not in existing_resources:
        _register_workspace_agent_guide_resource(server)

    existing_prompts = {prompt.name for prompt in server._prompt_manager.list_prompts()}
    if "explain_ankiforge_feature" not in existing_prompts:
        server.prompt("explain_ankiforge_feature")(prompt_explain_feature)
    if "audit_architecture_compliance" not in existing_prompts:
        server.prompt("audit_architecture_compliance")(prompt_audit_architecture)


def _register_workspace_agent_guide_resource(server: MCPServer) -> None:
    """Lie la ressource guide au catalogue de l'instance concernée."""

    def resource() -> str:
        return MCPToolRegistry.render_workspace_guide(
            "generic",
            True,
            server._tool_manager.list_tools(),
        )

    resource.__name__ = get_workspace_agent_guide_resource.__name__
    resource.__doc__ = get_workspace_agent_guide_resource.__doc__
    server.resource("workspace://agent-guide")(resource)


def _all_tool_functions() -> tuple[Any, ...]:
    """Retourne les wrappers des 94 outils sans importer la façade serveur."""
    from ankidraft.services.ai.mcp_endpoints.albums_and_audio_endpoints import ALBUMS_AND_AUDIO_ENDPOINTS
    from ankidraft.services.ai.mcp_endpoints.cards_endpoints import CARD_ENDPOINTS
    from ankidraft.services.ai.mcp_endpoints.decks_and_hygiene_endpoints import DECKS_AND_HYGIENE_ENDPOINTS
    from ankidraft.services.ai.mcp_endpoints.documents_endpoints import DOCUMENTS_ENDPOINTS
    from ankidraft.services.ai.mcp_endpoints.note_types_endpoints import NOTE_TYPES_ENDPOINTS
    from ankidraft.services.ai.mcp_endpoints.pipelines_and_agents_endpoints import PIPELINES_AND_AGENTS_ENDPOINTS
    from ankidraft.services.ai.mcp_endpoints.system_and_workspace_endpoints import SYSTEM_AND_WORKSPACE_ENDPOINTS

    return tuple(
        function
        for group in (
            CARD_ENDPOINTS,
            DECKS_AND_HYGIENE_ENDPOINTS,
            NOTE_TYPES_ENDPOINTS,
            DOCUMENTS_ENDPOINTS,
            ALBUMS_AND_AUDIO_ENDPOINTS,
            PIPELINES_AND_AGENTS_ENDPOINTS,
            SYSTEM_AND_WORKSPACE_ENDPOINTS,
        )
        for function in group.values()
    )
