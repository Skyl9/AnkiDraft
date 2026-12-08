"""Wrappers FastMCP des paquets et de l’hygiène."""

import json
import logging
from typing import Any

from mcp.server.mcpserver import MCPServer

from ankidraft.services.ai.mcp_events import _notify_mcp_mutation, normalize_mutation_type
from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry

logger = logging.getLogger(__name__)


def propose_deck_rename(old_name: str, new_name: str, reason: str = "") -> str:
    """Garde-fou : Propose le renommage d'un paquet sous Two-Phase Commit avant modification de l'arborescence."""
    return MCPToolRegistry.propose_deck_rename(old_name=old_name, new_name=new_name, reason=reason)


def propose_deck_deletion(deck_name: str, move_cards_to_deck: str = "", reason: str = "") -> str:
    """Garde-fou : Propose la suppression d'un paquet sous Two-Phase Commit avec réassignation optionnelle des cartes."""
    return MCPToolRegistry.propose_deck_deletion(deck_name=deck_name, move_cards_to_deck=move_cards_to_deck, reason=reason)


def apply_patch(
    patch_id: str = "",
    patch_json: str = "",
    patch_type: str = "",
    target_id: int = 0,
    target_name: str = "",
    patch_data_json: str = "{}",
    explanation: str = "",
) -> str:
    """Applique un patch validé sur une note, scission, modèle ou CSS en base SQLite avec rollback versionné."""
    p_id = patch_id.strip() or (patch_json.strip() if patch_json.strip().startswith("patch_") else "")
    if p_id:
        result = MCPToolRegistry.preview_and_apply_patch(p_id)
    else:
        result = MCPToolRegistry.apply_patch(
            patch_json=patch_json,
            patch_type=patch_type,
            target_id=target_id,
            target_name=target_name,
            patch_data_json=patch_data_json,
            explanation=explanation,
        )
    try:
        data = json.loads(result)
        # Le chemin staged (`preview_and_apply_patch`) notifie déjà via
        # `StagedPatchRegistry` avec un type canonique : ne pas doubler la mutation.
        if isinstance(data, dict) and data.get("status") == "applied" and normalize_mutation_type(data):
            _notify_mcp_mutation(data)
    except Exception as e:
        logger.debug("Erreur analyse résultat apply_patch : %s", e)
    return result


def preview_and_apply_patch(patch_id: str) -> str:
    """Valide et applique un patch chirurgical en attente (Two-Phase Commit) avec vérification de version optimiste."""
    return MCPToolRegistry.preview_and_apply_patch(patch_id)


def abort_staged_patch(patch_id: str, reason: str = "") -> str:
    """Annule un patch staged précis sans purger son bundle ni ses patches frères."""
    try:
        return MCPToolRegistry.abort_staged_patch(patch_id=patch_id, reason=reason)
    except Exception as e:
        logger.error("Erreur abort_staged_patch : %s", e)
        return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)


def begin_staged_bundle(title: str, explanation: str = "") -> str:
    """Ouvre une session transactionnelle groupée (Staged Bundle) permettant d'enchaîner plusieurs mutations sans interruption.

    Retourne l'identifiant du bundle ouvert ('bundle_id') et initialise le contexte virtuel (Staged Overlay).
    """
    try:
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        bundle_id = StagedPatchRegistry.begin_bundle(title=title, explanation=explanation)
        return json.dumps(
            {
                "status": "bundle_opened",
                "bundle_id": bundle_id,
                "title": title.strip() or "Nouveau Bundle",
                "explanation": explanation.strip(),
                "message": (
                    f"Session de bundle '{bundle_id}' ouverte avec succès. Toutes les mutations subséquentes seront "
                    f"enregistrées comme étapes de ce bundle avec résolution virtuelle intra-bloc (Staged Overlay) jusqu'à l'appel de 'commit_staged_bundle'."
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    except Exception as e:
        logger.error("Erreur begin_staged_bundle : %s", e)
        return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)


def commit_staged_bundle(bundle_id: str) -> str:
    """Scelle un Staged Bundle au statut 'pending' et le transmet au Garde-Fou pour validation humaine.

    Vérifie que le bundle contient au moins une étape.
    """
    try:
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        res = StagedPatchRegistry.commit_bundle(bundle_id=bundle_id)
        return json.dumps(
            {
                "status": "staged",
                "bundle_id": res["bundle_id"],
                "title": res["title"],
                "total_steps": res["total_steps"],
                "message": (f"Bundle '{res['bundle_id']}' scellé avec succès avec {res['total_steps']} étape(s). Transmis au Garde-Fou pour validation humaine séquentielle ou tout-en-un."),
            },
            ensure_ascii=False,
            indent=2,
        )
    except Exception as e:
        logger.error("Erreur commit_staged_bundle : %s", e)
        return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)


def abort_staged_bundle(bundle_id: str) -> str:
    """Annule et supprime un Staged Bundle en cours de construction ainsi que toutes ses étapes associées."""
    try:
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        ok = StagedPatchRegistry.abort_bundle(bundle_id=bundle_id)
        if not ok:
            return json.dumps({"status": "error", "message": f"Bundle '{bundle_id}' introuvable ou déjà supprimé."}, ensure_ascii=False)
        return json.dumps(
            {
                "status": "aborted",
                "bundle_id": bundle_id,
                "message": f"Bundle '{bundle_id}' et toutes ses étapes associées ont été supprimés avec succès.",
            },
            ensure_ascii=False,
            indent=2,
        )
    except Exception as e:
        logger.error("Erreur abort_staged_bundle : %s", e)
        return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)


def get_staged_pending_operations(bundle_id: str = "") -> str:
    """Consulte les bundles; par identifiant, retourne aussi les étapes et l'état terminal éventuel."""
    try:
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        res = StagedPatchRegistry.get_staged_pending_operations(bundle_id=bundle_id)
        return json.dumps(res, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("Erreur get_staged_pending_operations : %s", e)
        return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)


def sanitize_fields_html(
    note_ids: list[int] | str,
    strip_tags: list[str] | str = "",
    strip_all_html: bool = False,
    force_apply: bool = False,
    stage_threshold: int = 5,
) -> str:
    """Garde-fou : Nettoie le HTML inline des champs d'un lot de notes sous Two-Phase Commit systématique (StagedPatch bulk_html_sanitize)."""
    return MCPToolRegistry.sanitize_fields_html(
        note_ids=note_ids,
        strip_tags=strip_tags,
        strip_all_html=strip_all_html,
        force_apply=force_apply,
        stage_threshold=stage_threshold,
    )


def set_tags_bulk(
    note_ids: list[int] | str,
    tags: list[str] | str,
    mode: str = "add",
    allow_remove_provenance_tags: bool = False,
) -> str:
    """Pose, retire ou remplace des tags sur un lot de notes via l'écrivain canonique JSON."""
    return MCPToolRegistry.set_tags_bulk(
        note_ids=note_ids,
        tags=tags,
        mode=mode,
        allow_remove_provenance_tags=allow_remove_provenance_tags,
    )


def audit_tag_hygiene(
    note_ids: list[int] | str = "",
    deck_id: int | str = "",
    include_levenshtein: bool = True,
) -> str:
    """Analyse la collection pour détecter les grappes de tags sensibles à la casse ou proches selon Levenshtein."""
    return MCPToolRegistry.audit_tag_hygiene(
        note_ids=note_ids or None,
        deck_id=deck_id or None,
        include_levenshtein=include_levenshtein,
    )


def merge_tag_clusters(
    merges: list[dict[str, Any]] | str,
    note_ids: list[int] | str = "",
    deck_id: int | str = "",
) -> str:
    """Applique des fusions de tags planifiées ({tags_to_merge: [...], target_tag: '...'}) sous transaction atomique."""
    return MCPToolRegistry.merge_tag_clusters(
        merges=merges,
        note_ids=note_ids or None,
        deck_id=deck_id or None,
    )


def move_cards_to_deck(
    card_ids: list[int] | str,
    deck: str,
) -> str:
    """Déplace un lot de cartes physiques vers un paquet ou sous-paquet hiérarchique ('Parent::Enfant')."""
    return MCPToolRegistry.move_cards_to_deck(card_ids=card_ids, deck=deck)


def list_empty_cards(
    deck_name: str = "",
    limit: int = 100,
    offset: int = 0,
) -> str:
    """Détecte les cartes physiques dont le recto (question) est vide après substitution du gabarit."""
    return MCPToolRegistry.list_empty_cards(deck_name=deck_name, limit=limit, offset=offset)


def delete_empty_cards(
    card_ids: list[int] | str = "",
    deck_name: str = "",
    confirm: bool = False,
) -> str:
    """Garde-fou : Propose la suppression des cartes à front vide sous Two-Phase Commit (StagedPatch empty_cards_delete)."""
    return MCPToolRegistry.delete_empty_cards(card_ids=card_ids, deck_name=deck_name, confirm=confirm)


def list_decks(filter: str = "") -> str:
    """Liste tous les paquets et sous-paquets hiérarchiques disponibles avec filtrage optionnel."""
    return MCPToolRegistry.list_decks(filter=filter)


def create_deck(deck_name: str, description: str = "", require_staging: bool = False) -> str:
    """Crée un paquet hiérarchique, ou le soumet au Garde-Fou si demandé."""
    return MCPToolRegistry.create_deck(deck_name=deck_name, description=description, require_staging=require_staging)


DECKS_AND_HYGIENE_ENDPOINTS_NAMES = (
    "propose_deck_rename",
    "propose_deck_deletion",
    "apply_patch",
    "preview_and_apply_patch",
    "abort_staged_patch",
    "begin_staged_bundle",
    "commit_staged_bundle",
    "abort_staged_bundle",
    "get_staged_pending_operations",
    "sanitize_fields_html",
    "set_tags_bulk",
    "audit_tag_hygiene",
    "merge_tag_clusters",
    "move_cards_to_deck",
    "list_empty_cards",
    "delete_empty_cards",
    "list_decks",
    "create_deck",
)
DECKS_AND_HYGIENE_ENDPOINTS = {name: globals()[name] for name in DECKS_AND_HYGIENE_ENDPOINTS_NAMES}


def register_decks_and_hygiene_endpoints(server: MCPServer) -> None:
    """Enregistre les outils du domaine absents de l'instance."""
    existing = {tool.name for tool in server._tool_manager.list_tools()}
    for name in DECKS_AND_HYGIENE_ENDPOINTS_NAMES:
        if name not in existing:
            server.add_tool(DECKS_AND_HYGIENE_ENDPOINTS[name])
