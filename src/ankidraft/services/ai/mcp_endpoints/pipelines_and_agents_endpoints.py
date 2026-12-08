"""Wrappers FastMCP du domaine pipelines and agents."""

import logging

from mcp.server.mcpserver import MCPServer

from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry
from ankidraft.utils.jinja_sandbox import create_prompt_environment

logger = logging.getLogger(__name__)
_PROMPT_ENV = create_prompt_environment()


def list_pipelines(limit: int = 50, offset: int = 0) -> str:
    """Liste les pipelines DAG configurés dans AnkiDraft (id, nom, description, étapes ordonnées, branchements, statut du dernier run)."""
    return MCPToolRegistry.list_pipelines(limit=limit, offset=offset)


def get_pipeline_run(run_id: int = 0, pipeline_id: int = 0) -> str:
    """Consulte l'état détaillé d'une exécution de pipeline DAG (statut, étape courante, tokens consommés, erreurs, variables de sortie)."""
    return MCPToolRegistry.get_pipeline_run(run_id=run_id, pipeline_id=pipeline_id)


def trigger_pipeline_run(
    pipeline_id: int,
    deck_name: str = "",
    cards_json: str = "",
    note_type_name: str = "",
    document_id: int | None = None,
    variables_json: str = "{}",
    execution_mode: str = "local",
    timeout_per_step_seconds: int = 300,
) -> str:
    """Déclenche l'exécution asynchrone d'un pipeline DAG (voie locale inchangée ou déléguée à un agent externe MCP)."""
    return MCPToolRegistry.trigger_pipeline_run(
        pipeline_id=pipeline_id,
        deck_name=deck_name,
        cards_json=cards_json,
        note_type_name=note_type_name,
        document_id=document_id,
        variables_json=variables_json,
        execution_mode=execution_mode,
        timeout_per_step_seconds=timeout_per_step_seconds,
    )


def provide_pipeline_step_content(
    run_id: int,
    step_order: int,
    generated_content: str = "",
    status: str = "completed",
    error_message: str = "",
) -> str:
    """Délivre le contenu généré par l'agent externe pour une étape de pipeline déléguée en attente."""
    return MCPToolRegistry.provide_pipeline_step_content(
        run_id=run_id,
        step_order=step_order,
        generated_content=generated_content,
        status=status,
        error_message=error_message,
    )


def abort_pipeline_run(run_id: int, reason: str = "") -> str:
    """Annule une exécution de pipeline DAG en cours (mode délégué ou local)."""
    return MCPToolRegistry.abort_pipeline_run(run_id=run_id, reason=reason)


def list_mcp_agents(scope: str = "mcp") -> str:
    """Liste tous les agents dédiés enregistrés (Auditeur Wozniak, Architecte CSS, Analyste SRS...) avec leurs outils."""
    return MCPToolRegistry.list_mcp_agents(scope)


def get_mcp_agent_details(agent_name: str) -> str:
    """Consulte la configuration détaillée d'un agent dédié (prompt système Jinja2, modèle assigné, liste des outils)."""
    return MCPToolRegistry.get_mcp_agent_details(agent_name)


def invoke_mcp_agent(agent_name: str, message: str, conversation_history_json: str = "[]") -> str:
    """Délègue une tâche ou une question à un agent dédié spécifique selon ses autorisations d'outils et son prompt."""
    return MCPToolRegistry.invoke_mcp_agent(agent_name, message, conversation_history_json)


def create_or_update_mcp_agent(
    name: str,
    description: str,
    system_prompt: str,
    allowed_tools_json: str = "[]",
    persona_type: str = "mcp",
) -> str:
    """Crée ou met à jour la configuration d'un agent dédié dans la collection."""
    return MCPToolRegistry.create_or_update_mcp_agent(name, description, system_prompt, allowed_tools_json, persona_type)


def write_mcp_artifact(filename: str, content: str, mime_type: str = "text/plain") -> str:
    """Écrit un artefact d'échange agent et retourne une référence vérifiée (file_path, file_uri, sha256, taille)."""
    return MCPToolRegistry.write_mcp_artifact(filename, content, mime_type)


def read_mcp_artifact(filename: str, max_bytes: int = 100_000) -> str:
    """Lit de manière sécurisée un artefact d'échange agent avec plafonnement de la taille lue."""
    return MCPToolRegistry.read_mcp_artifact(filename, max_bytes)


def get_agents_list_resource() -> str:
    """Retourne la liste hiérarchique de tous les agents dédiés au format texte/JSON."""
    return MCPToolRegistry.list_mcp_agents(scope="all")


def get_agent_profile_resource(agent_name: str) -> str:
    """Fournit le profil et la consigne système d'un agent dédié spécifique."""
    return MCPToolRegistry.get_mcp_agent_details(agent_name)


def prompt_run_with_agent(agent_name: str, task: str) -> str:
    """Prompt guidé pour exécuter une tâche en adoptant la posture et les outils d'un agent dédié."""
    agent_info = MCPToolRegistry.get_mcp_agent_details(agent_name)
    return _PROMPT_ENV.from_string(
        "Tu incarnes l'agent spécialisé '{{ agent_name }}'. Voici ton profil et tes consignes strictes :\n\n"
        "<<< CONTENU BDD (PROFIL AGENT) >>>\n{{ agent_info }}\n<<< FIN >>>\n\n"
        "### Mission à accomplir :\n<<< CONTENU UTILISATEUR >>>\n{{ task }}\n<<< FIN >>>\n\n"
        "Respecte strictement tes compétences et ton périmètre d'action."
    ).render(agent_name=agent_name, agent_info=agent_info, task=task)


PIPELINES_AND_AGENTS_ENDPOINTS_TOOL_NAMES = (
    "list_pipelines",
    "get_pipeline_run",
    "trigger_pipeline_run",
    "provide_pipeline_step_content",
    "abort_pipeline_run",
    "list_mcp_agents",
    "get_mcp_agent_details",
    "invoke_mcp_agent",
    "create_or_update_mcp_agent",
    "write_mcp_artifact",
    "read_mcp_artifact",
)
PIPELINES_AND_AGENTS_ENDPOINTS = {name: globals()[name] for name in PIPELINES_AND_AGENTS_ENDPOINTS_TOOL_NAMES}


def register_pipelines_and_agents_endpoints(server: MCPServer) -> None:
    """Enregistre les endpoints du domaine de façon idempotente."""
    existing_tools = {tool.name for tool in server._tool_manager.list_tools()}
    for name in PIPELINES_AND_AGENTS_ENDPOINTS_TOOL_NAMES:
        if name not in existing_tools:
            server.add_tool(PIPELINES_AND_AGENTS_ENDPOINTS[name])

    existing_resources = {resource.uri for resource in server._resource_manager.list_resources()}
    existing_templates = {template.uri_template for template in server._resource_manager.list_templates()}
    if "agents://list" not in existing_resources:
        server.resource("agents://list")(get_agents_list_resource)
    if "agents://{agent_name}" not in existing_templates:
        server.resource("agents://{agent_name}")(get_agent_profile_resource)

    existing_prompts = {prompt.name for prompt in server._prompt_manager.list_prompts()}
    if "run_with_agent" not in existing_prompts:
        server.prompt("run_with_agent")(prompt_run_with_agent)
