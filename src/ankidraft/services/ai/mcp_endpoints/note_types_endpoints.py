"""Wrappers FastMCP des types de note."""

import json
import logging
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry

logger = logging.getLogger(__name__)


def propose_css_tune(
    note_type_name: str,
    css_snippet: str,
    selector: str = "",
    mode: Literal["append", "replace"] = "append",
) -> str:
    """Ajoute un snippet CSS ou remplace la feuille entière (défaut : append), avec aperçu avant validation."""
    return MCPToolRegistry.propose_css_tune(note_type_name, css_snippet, selector, mode)


def list_card_models_manifest() -> str:
    """Dresse la cartographie complète des modèles de notes (champs requis, templates HTML Recto/Verso, CSS effectif, volumétrie)."""
    return MCPToolRegistry.list_card_models_manifest()


def create_note_type(name: str, fields_json: str, templates_json: str, css: str = "", description: str = "", on_conflict: str = "error") -> str:
    """Propose la création d'un type de note complet via un StagedPatch (Two-Phase Commit). Rien n'est écrit directement en BDD."""
    return MCPToolRegistry.create_note_type(name, fields_json, templates_json, css, description, on_conflict)


def change_note_type(
    note_ids: list[int] | str = "",
    target_model: str = "",
    mapping_champs: dict[str, str | None] | str = "",
    template_mapping: dict[str, Any] | str = "",
    clean_cloze: bool = True,
    note_ids_json: str = "",
    mapping_champs_json: str = "",
) -> str:
    """Propose la migration d'un lot de notes vers un autre type de note via un StagedPatch (Two-Phase Commit)."""
    return MCPToolRegistry.change_note_type(note_ids, target_model, mapping_champs, template_mapping, clean_cloze, note_ids_json, mapping_champs_json)


def audit_note_type_conformity(
    note_type_name: str,
    regles: str = "",
    limit: int = 50,
    offset: int = 0,
) -> str:
    """Audite la conformité structurelle d'un type de note (champs vides, HTML inline, son hors audio, doublons, gabarits) de manière 100% déterministe."""
    try:
        from ankidraft.services.cards.note_type_service import NoteTypeService

        res = NoteTypeService.audit_conformity(
            note_type_name=note_type_name,
            regles=regles,
            limit=limit,
            offset=offset,
        )
        return json.dumps(res, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("Erreur audit_note_type_conformity : %s", e)
        return json.dumps({"status": "error", "message": f"Erreur lors de l'audit de conformité : {e}"}, ensure_ascii=False)


def preview_card_render(
    note_id: int,
    fields_json: str = "",
    template_index: int | None = None,
    is_dark_mode: bool = False,
) -> str:
    """Génère le rendu HTML officiel (recto/verso et CSS) d'une note existante avec support des surcharges pour prévisualiser un état proposé."""
    try:
        from ankidraft.services.cards.note_type_service import NoteTypeService

        res = NoteTypeService.preview_card_render(
            note_id=note_id,
            fields_json=fields_json,
            template_index=template_index,
            is_dark_mode=is_dark_mode,
        )
        return json.dumps(res, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("Erreur preview_card_render : %s", e)
        return json.dumps({"status": "error", "message": f"Erreur lors du rendu de la carte : {e}"}, ensure_ascii=False)


def list_note_types() -> str:
    """Liste tous les modèles de cartes (Note Types) disponibles dans la collection."""
    return MCPToolRegistry.list_note_types()


def get_note_type_details(note_type_name: str) -> str:
    """Consulte les détails complets d'un modèle de carte (champs requis, templates HTML Recto/Verso, CSS)."""
    return MCPToolRegistry.get_note_type_details(note_type_name)


def propose_note_type_refactor(
    note_type_name: str,
    new_fields_schema_json: str = "",
    new_css: str = "",
    new_templates_json: str = "",
    new_description: str = "",
    explanation: str = "",
) -> str:
    """Propose une modification structurelle d'un modèle de carte avec Garde-Fou."""
    return MCPToolRegistry.propose_note_type_refactor(note_type_name, new_fields_schema_json, new_css, new_templates_json, new_description, explanation)


def delete_unused_note_type(
    name: str,
    confirm: bool = False,
) -> str:
    """Supprime un type de note uniquement si 0 note y sont rattachées (garde-fou référentiel). Si name='all_unused', supprime tous les modèles orphelins."""
    return MCPToolRegistry.delete_unused_note_type(name=name, confirm=confirm)


NOTE_TYPES_ENDPOINTS_NAMES = (
    "propose_css_tune",
    "list_card_models_manifest",
    "create_note_type",
    "change_note_type",
    "audit_note_type_conformity",
    "preview_card_render",
    "list_note_types",
    "get_note_type_details",
    "propose_note_type_refactor",
    "delete_unused_note_type",
)
NOTE_TYPES_ENDPOINTS = {name: globals()[name] for name in NOTE_TYPES_ENDPOINTS_NAMES}


def register_note_types_endpoints(server: MCPServer) -> None:
    """Enregistre les outils du domaine absents de l'instance."""
    existing = {tool.name for tool in server._tool_manager.list_tools()}
    for name in NOTE_TYPES_ENDPOINTS_NAMES:
        if name not in existing:
            server.add_tool(NOTE_TYPES_ENDPOINTS[name])
