"""Mixin du domaine MCP : agents and artifacts."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    LLMConfigModel,
    Path,
    PersonaModel,
    hashlib,
    json,
    resolve_artifacts_dir,
)

logger = logging.getLogger(__name__)


class AgentsAndArtifactsMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def list_mcp_agents(scope: str = "mcp") -> str:
        """Liste tous les agents dédiés enregistrés avec leurs outils autorisés et leur description."""
        try:
            query = PersonaModel.select()
            if scope != "all":
                query = query.where(PersonaModel.persona_type.in_([scope, "universal"]))
            agents = list(query.order_by(PersonaModel.name.asc()))
            if not agents:
                return "Aucun agent dédié trouvé dans la collection."

            lines = [f"🤖 **Agents Dédiés AnkiDraft Disponibles ({len(agents)}) :**\n"]
            for ag in agents:
                raw_tools = ag.allowed_tools or "[]"
                try:
                    tools = json.loads(raw_tools) if isinstance(raw_tools, str) else raw_tools
                except Exception:
                    tools = []
                tools_str = "Accès Universel (Tous les outils)" if not tools or "*" in tools else f"{len(tools)} outils autorisés ({', '.join(tools[:3])}...)"
                model_name = ag.llm_config.display_name if ag.llm_config else "Moteur par défaut"
                lines.append(f"- **{ag.name}** `[{ag.persona_type.upper()}]` (Modèle: *{model_name}*)\n  - Description : {ag.description or 'Aucune description'}\n  - Outils autorisés : {tools_str}")
            return "\n".join(lines)
        except Exception as e:
            logger.error("Erreur list_mcp_agents : %s", e)
            return f"Erreur lors de la consultation des agents : {e}"

    @staticmethod
    def get_mcp_agent_details(agent_name: str) -> str:
        """Consulte la configuration détaillée d'un agent dédié (prompt système, outils autorisés)."""
        try:
            agent = PersonaModel.get_or_none(PersonaModel.name == agent_name.strip())
            if not agent:
                return f"Erreur : L'agent '{agent_name}' n'existe pas."

            raw_tools = agent.allowed_tools or "[]"
            try:
                tools = json.loads(raw_tools) if isinstance(raw_tools, str) else raw_tools
            except Exception:
                tools = []

            tools_list = "Tous les outils (Universel)" if not tools or "*" in tools else "\n".join(f"  • {t}" for t in tools)
            model_str = agent.llm_config.display_name if agent.llm_config else "Moteur global par défaut"

            return (
                f"🤖 **Fiche Profil Agent : {agent.name}**\n"
                f"- **Portée :** {agent.persona_type}\n"
                f"- **Modèle Assigné :** {model_str}\n"
                f"- **Description :** {agent.description or 'N/A'}\n"
                f"- **Outils Autorisés :**\n{tools_list}\n\n"
                f"### 📜 Consigne Système (System Prompt) :\n```jinja2\n{agent.system_prompt}\n```"
            )
        except Exception as e:
            logger.error("Erreur get_mcp_agent_details : %s", e)
            return f"Erreur lors de la récupération des détails de l'agent : {e}"

    @staticmethod
    def invoke_mcp_agent(agent_name: str, message: str, conversation_history_json: str = "[]") -> str:
        """Exécute une requête via un agent dédié (exécuteur à un seul tour, sans état de session).

        Le moteur de chat ReAct in-app a été retiré au profit du découplage MCP
        (ADR 0034 / ADR 0043). Cette exécution est stateless : pas de mémoire de
        conversation, pas de boucle d'outils multi-tours. L'historique est accepté
        pour la compatibilité d'appel mais n'est pas réinjecté.
        """
        agent = PersonaModel.get_or_none(PersonaModel.name == agent_name.strip())
        if not agent:
            return f"Erreur : L'agent dédié '{agent_name}' n'existe pas."

        if getattr(agent, "persona_type", "") != "mcp":
            return f"Erreur : L'agent '{agent_name}' n'est pas un agent MCP dédié."

        llm_cfg = agent.llm_config or LLMConfigModel.select().first()
        if llm_cfg is None:
            return f"Erreur : aucune configuration LLM disponible pour l'agent '{agent_name}'."

        try:
            from ankidraft.services.ai.flexible_service import AIManager

            provider = AIManager.create_provider_from_config(llm_cfg)
        except Exception as e:
            logger.error("Erreur création provider pour l'agent '%s' : %s", agent_name, e)
            return f"Erreur lors de l'initialisation du fournisseur IA pour l'agent '{agent_name}' : {e}"

        system_prompt = agent.system_prompt or "Tu es un agent dédié AnkiDraft. Réponds de manière concise et pertinente."
        try:
            response = provider.generate(system_prompt=system_prompt, user_prompt=message, response_format="text")
            return str(response)
        except Exception as e:
            logger.error("Erreur invoke_mcp_agent pour l'agent '%s' : %s", agent_name, e)
            return f"Erreur lors de l'exécution de l'agent '{agent_name}' : {e}"

    @staticmethod
    def create_or_update_mcp_agent(
        name: str,
        description: str,
        system_prompt: str,
        allowed_tools_json: str = "[]",
        persona_type: str = "mcp",
    ) -> str:
        """Crée ou met à jour un agent MCP sans autorisation universelle ni outil Python."""
        try:
            requested_tools = json.loads(allowed_tools_json.strip() or "[]")
        except json.JSONDecodeError:
            return "Erreur : allowed_tools_json doit être une liste JSON valide."
        if not isinstance(requested_tools, list) or not all(isinstance(tool, str) for tool in requested_tools):
            return "Erreur : allowed_tools_json doit être une liste JSON de noms d'outils."
        if any(tool in {"*", "all"} for tool in requested_tools) or "execute_python_tool" in requested_tools:
            logger.warning(
                "Refus d'accorder des autorisations dangereuses via create_or_update_mcp_agent : %s",
                requested_tools,
            )
            return "Erreur : l'accès universel ('*') ou l'outil 'execute_python_tool' ne peuvent pas être accordés via MCP."

        allowed_tools = json.dumps(sorted(set(requested_tools)))
        try:
            agent, created = PersonaModel.get_or_create(
                name=name.strip(),
                defaults={
                    "description": description.strip(),
                    "system_prompt": system_prompt.strip(),
                    "allowed_tools": allowed_tools,
                    "persona_type": persona_type.strip(),
                },
            )
            if not created:
                agent.description = description.strip()
                agent.system_prompt = system_prompt.strip()
                agent.allowed_tools = allowed_tools
                agent.persona_type = persona_type.strip()
                agent.save()
                action = "mis à jour"
            else:
                action = "créé"

            return f"Succès : L'agent dédié '{agent.name}' a été {action} avec succès (portée: {agent.persona_type})."
        except Exception as error:
            logger.error("Erreur create_or_update_mcp_agent : %s", error)
            return "Erreur lors de l'enregistrement de l'agent : échec du traitement des paramètres."

    @staticmethod
    def write_mcp_artifact(filename: str, content: str, mime_type: str = "text/plain") -> str:
        """Écrit un artefact d'échange agent (UTF-8) dans artifacts/ et retourne sa référence vérifiée (file_path, file_uri, sha256, taille)."""
        try:
            safe_name = Path(filename).name
            if not safe_name or safe_name in (".", ".."):
                return json.dumps(
                    {"status": "error", "message": "Nom de fichier d'artefact invalide."},
                    ensure_ascii=False,
                )
            artifacts_dir = resolve_artifacts_dir()
            target_file = artifacts_dir / safe_name
            target_file.write_text(content, encoding="utf-8", newline="\n")
            stat_info = target_file.stat()
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            lines_count = content.count("\n") + 1 if content else 0
            return json.dumps(
                {
                    "status": "success",
                    "filename": safe_name,
                    "file_path": str(target_file),
                    "file_uri": target_file.as_uri(),
                    "size_bytes": stat_info.st_size,
                    "lines_count": lines_count,
                    "sha256": digest,
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.error("Erreur write_mcp_artifact : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de l'écriture de l'artefact : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def read_mcp_artifact(filename: str, max_bytes: int = 100_000) -> str:
        """Lit de manière sécurisée un artefact d'échange agent avec plafonnement de taille.

        L'assainissement du nom de fichier interdit toute traversée de répertoire.
        La lecture est bornée à ``max_bytes`` pour éviter toute saturation de contexte.
        """
        try:
            safe_name = Path(filename).name
            if not safe_name or safe_name in (".", ".."):
                return json.dumps(
                    {"status": "error", "message": "Nom de fichier d'artefact invalide."},
                    ensure_ascii=False,
                )
            artifacts_dir = resolve_artifacts_dir()
            target_file = artifacts_dir / safe_name
            if not target_file.is_file():
                return json.dumps(
                    {"status": "error", "message": f"Artefact '{safe_name}' introuvable."},
                    ensure_ascii=False,
                )
            eff_max = max(1, min(int(max_bytes), 10_000_000))
            data = target_file.read_bytes()[:eff_max]
            content = data.decode("utf-8", errors="replace")
            stat_info = target_file.stat()
            return json.dumps(
                {
                    "status": "success",
                    "filename": safe_name,
                    "file_path": str(target_file),
                    "content": content,
                    "size_bytes": stat_info.st_size,
                    "read_bytes": len(data),
                    "truncated": stat_info.st_size > len(data),
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.error("Erreur read_mcp_artifact : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la lecture de l'artefact : {e}"},
                ensure_ascii=False,
            )
