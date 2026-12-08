"""Serveur MCP in-process exposant l'outillage de consultation, d'audit et de mutation."""

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Literal

from jinja2 import FileSystemLoader
from jinja2.sandbox import SandboxedEnvironment
from mcp.server.mcpserver import MCPServer

from ankidraft.database.models import LLMConfigModel, db
from ankidraft.services.ai.mcp_endpoints import cards_endpoints as _cards_endpoints
from ankidraft.services.ai.mcp_endpoints import register_all_endpoints, register_endpoint_group
from ankidraft.services.ai.mcp_endpoints.cards_endpoints import (
    audit_card_wozniak,
    audit_deck_wozniak,
    check_card_exists,
    create_note,
    create_notes_batch,
    diagnose_deck_weaknesses,
    find_cards_by_content,
    find_duplicate_cards,
    get_cards_by_deck_or_tag,
    get_collection_panorama_360,
    get_deck_stats,
    get_flagged_cards,
    get_note_full_profile_360,
    get_notes_by_model,
    inspect_deck_deep_scan,
    propose_batch_card_deletion,
    propose_card_deletion,
    propose_card_refactor,
    propose_card_split,
    propose_cards_batch_refactor,
    refactor_cards_by_criteria,
    set_card_flag,
    suspend_card,
    unsuspend_card,
)
from ankidraft.services.ai.mcp_events import (
    _MUTATION_DOMAIN_BY_TYPE,  # noqa: F401
    DEFAULT_MCP_MUTATION_DOMAIN,
    MCP_MUTATION_DOMAINS,
    _notify_mcp_bundle_staged,  # noqa: F401
    _notify_mcp_mutation,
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
from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry
from ankidraft.services.ai.mcp_tools.cards_creation import (
    VirtualDeck,  # noqa: F401
    _check_first_field_duplicate,  # noqa: F401
    _validate_note_creation_data,  # noqa: F401
)
from ankidraft.services.ai.mcp_tracker import get_mcp_activity_tracker
from ankidraft.services.ai.rag_service import RAGService
from ankidraft.utils.jinja_sandbox import create_prompt_environment

__all__ = [
    "DEFAULT_MCP_MUTATION_DOMAIN",
    "MCP_MUTATION_DOMAINS",
    "audit_card_wozniak",
    "audit_deck_wozniak",
    "check_card_exists",
    "create_note",
    "create_notes_batch",
    "diagnose_deck_weaknesses",
    "find_cards_by_content",
    "find_duplicate_cards",
    "get_cards_by_deck_or_tag",
    "get_collection_panorama_360",
    "get_deck_stats",
    "get_flagged_cards",
    "get_note_full_profile_360",
    "get_notes_by_model",
    "inspect_deck_deep_scan",
    "mcp",
    "normalize_mutation_type",
    "propose_batch_card_deletion",
    "propose_card_deletion",
    "propose_card_refactor",
    "propose_card_split",
    "propose_cards_batch_refactor",
    "refactor_cards_by_criteria",
    "register_mutation_listener",
    "register_staged_bundle_listener",
    "register_staged_patch_listener",
    "resolve_mcp_mutation_domain",
    "run_server",
    "set_card_flag",
    "suspend_card",
    "unregister_mutation_listener",
    "unregister_staged_bundle_listener",
    "unregister_staged_patch_listener",
    "unsuspend_card",
]

logger = logging.getLogger(__name__)

# Environnement Jinja2 sandboxé (partagé) pour l'interpolation des prompts.
_PROMPT_ENV = create_prompt_environment()

# Répertoire des templates d'amorçage d'agent MCP.
_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_GUIDE_AGENT_FILENAMES: dict[str, str] = {
    "claude": "CLAUDE.md",
    "gemini": "GEMINI.md",
    "cursor": ".cursorrules",
    "generic": "ANKIFORGE_GUIDE.md",
    "agy": "GEMINI.md",
}
# Environnement Jinja2 sandboxé dédié au rendu des guides d'amorçage (inclut les fichiers).
_GUIDE_ENV = SandboxedEnvironment(
    loader=FileSystemLoader(str(_TEMPLATES_DIR)),
    autoescape=False,  # B701 non applicable : sortie Markdown texte
)


def _compute_guide_version_hash() -> str:
    """Calcule le hash SHA-256 de version à partir des templates d'amorçage."""
    h = hashlib.sha256()
    if _TEMPLATES_DIR.exists():
        for path in sorted(_TEMPLATES_DIR.glob("*.j2")):
            try:
                h.update(path.read_bytes())
            except OSError:
                continue
    return h.hexdigest()


_GUIDE_VERSION_HASH: str = _compute_guide_version_hash()

mcp = MCPServer("AnkiDraft")
get_mcp_activity_tracker().attach_to_server(mcp)


@mcp.tool()
def propose_deck_rename(old_name: str, new_name: str, reason: str = "") -> str:
    """Garde-fou : Propose le renommage d'un paquet sous Two-Phase Commit avant modification de l'arborescence."""
    return MCPToolRegistry.propose_deck_rename(old_name=old_name, new_name=new_name, reason=reason)


@mcp.tool()
def propose_deck_deletion(deck_name: str, move_cards_to_deck: str = "", reason: str = "") -> str:
    """Garde-fou : Propose la suppression d'un paquet sous Two-Phase Commit avec réassignation optionnelle des cartes."""
    return MCPToolRegistry.propose_deck_deletion(deck_name=deck_name, move_cards_to_deck=move_cards_to_deck, reason=reason)


@mcp.tool()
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


@mcp.tool()
def preview_and_apply_patch(patch_id: str) -> str:
    """Valide et applique un patch chirurgical en attente (Two-Phase Commit) avec vérification de version optimiste."""
    return MCPToolRegistry.preview_and_apply_patch(patch_id)


@mcp.tool()
def abort_staged_patch(patch_id: str, reason: str = "") -> str:
    """Annule un patch staged précis sans purger son bundle ni ses patches frères."""
    try:
        return MCPToolRegistry.abort_staged_patch(patch_id=patch_id, reason=reason)
    except Exception as e:
        logger.error("Erreur abort_staged_patch : %s", e)
        return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
def get_staged_pending_operations(bundle_id: str = "") -> str:
    """Consulte les bundles; par identifiant, retourne aussi les étapes et l'état terminal éventuel."""
    try:
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        res = StagedPatchRegistry.get_staged_pending_operations(bundle_id=bundle_id)
        return json.dumps(res, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("Erreur get_staged_pending_operations : %s", e)
        return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)


@mcp.tool()
def propose_css_tune(
    note_type_name: str,
    css_snippet: str,
    selector: str = "",
    mode: Literal["append", "replace"] = "append",
) -> str:
    """Ajoute un snippet CSS ou remplace la feuille entière (défaut : append), avec aperçu avant validation."""
    return MCPToolRegistry.propose_css_tune(note_type_name, css_snippet, selector, mode)


@mcp.tool()
def list_card_models_manifest() -> str:
    """Dresse la cartographie complète des modèles de notes (champs requis, templates HTML Recto/Verso, CSS effectif, volumétrie)."""
    return MCPToolRegistry.list_card_models_manifest()


@mcp.tool()
def search_knowledge_context(query: str, max_chunks: int = 5) -> str:
    """Interroge la bibliothèque documentaire locale via RAG pour extraire des passages avec citations et tags de traçabilité."""
    return MCPToolRegistry.search_knowledge_context(query, max_chunks=max_chunks)


@mcp.tool()
def query_peewee(sql_query: str, limit: int = 50, offset: int = 0) -> str:
    """Exécute une requête SQL en lecture seule sur la base de données SQLite avec pagination."""
    return MCPToolRegistry.query_peewee(sql_query, limit=limit, offset=offset)


@mcp.tool()
def list_decks(filter: str = "") -> str:
    """Liste tous les paquets et sous-paquets hiérarchiques disponibles avec filtrage optionnel."""
    return MCPToolRegistry.list_decks(filter=filter)


@mcp.tool()
def create_deck(deck_name: str, description: str = "", require_staging: bool = False) -> str:
    """Crée un paquet hiérarchique, ou le soumet au Garde-Fou si demandé."""
    return MCPToolRegistry.create_deck(deck_name=deck_name, description=description, require_staging=require_staging)


@mcp.tool()
def create_note_type(name: str, fields_json: str, templates_json: str, css: str = "", description: str = "", on_conflict: str = "error") -> str:
    """Propose la création d'un type de note complet via un StagedPatch (Two-Phase Commit). Rien n'est écrit directement en BDD."""
    return MCPToolRegistry.create_note_type(name, fields_json, templates_json, css, description, on_conflict)


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
def list_note_types() -> str:
    """Liste tous les modèles de cartes (Note Types) disponibles dans la collection."""
    return MCPToolRegistry.list_note_types()


@mcp.tool()
def get_note_type_details(note_type_name: str) -> str:
    """Consulte les détails complets d'un modèle de carte (champs requis, templates HTML Recto/Verso, CSS)."""
    return MCPToolRegistry.get_note_type_details(note_type_name)


@mcp.tool()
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


@mcp.tool()
def search_document(query: str, document_id: int) -> str:
    """Recherche une information précise dans un document spécifique via FAISS."""
    logger.info("Recherche dans le document %d avec la requête : %s", document_id, query)

    llm_config = LLMConfigModel.select().first()
    if not llm_config:
        return "Erreur : Aucun moteur IA configuré. Impossible d'effectuer la recherche vectorielle."

    try:
        rag = RAGService(llm_config)
        results = rag.search(str(document_id), query, top_k=3)

        snippets = []
        for r in results:
            content = getattr(r, "page_content", getattr(r, "text", str(r)))
            snippets.append(content)

        if not snippets:
            return "Aucun passage pertinent trouvé dans ce document pour cette requête."

        return "Passages pertinents extraits :\n\n" + "\n---\n".join(snippets)

    except Exception as e:
        logger.error("Erreur lors de la recherche RAG dans le serveur MCP : %s", e)
        return "Erreur lors de la recherche vectorielle : impossible de traiter la requête."


# =====================================================================
# OUTILS D'HYGIÈNE EN MASSE DES NOTES ET CARTES
# =====================================================================


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
def delete_unused_note_type(
    name: str,
    confirm: bool = False,
) -> str:
    """Supprime un type de note uniquement si 0 note y sont rattachées (garde-fou référentiel). Si name='all_unused', supprime tous les modèles orphelins."""
    return MCPToolRegistry.delete_unused_note_type(name=name, confirm=confirm)


@mcp.tool()
def move_cards_to_deck(
    card_ids: list[int] | str,
    deck: str,
) -> str:
    """Déplace un lot de cartes physiques vers un paquet ou sous-paquet hiérarchique ('Parent::Enfant')."""
    return MCPToolRegistry.move_cards_to_deck(card_ids=card_ids, deck=deck)


@mcp.tool()
def list_empty_cards(
    deck_name: str = "",
    limit: int = 100,
    offset: int = 0,
) -> str:
    """Détecte les cartes physiques dont le recto (question) est vide après substitution du gabarit."""
    return MCPToolRegistry.list_empty_cards(deck_name=deck_name, limit=limit, offset=offset)


@mcp.tool()
def delete_empty_cards(
    card_ids: list[int] | str = "",
    deck_name: str = "",
    confirm: bool = False,
) -> str:
    """Garde-fou : Propose la suppression des cartes à front vide sous Two-Phase Commit (StagedPatch empty_cards_delete)."""
    return MCPToolRegistry.delete_empty_cards(card_ids=card_ids, deck_name=deck_name, confirm=confirm)


# =====================================================================
# OUTILS DE FORMATAGE ET STRUCTURATION MARKDOWN
# =====================================================================


@mcp.tool()
def format_markdown_document(
    document_id: int = 0,
    content: str = "",
    dehyphenate_ocr: bool = True,
    normalize_katex: bool = True,
    align_tables: bool = True,
    normalize_headings: bool = True,
    clean_whitespace: bool = True,
) -> str:
    """Nettoie, normalise et formate un document Markdown (césures OCR, KaTeX, tables GFM, titres ATX)."""
    return MCPToolRegistry.format_markdown_document(
        document_id=document_id,
        content=content,
        dehyphenate_ocr=dehyphenate_ocr,
        normalize_katex=normalize_katex,
        align_tables=align_tables,
        normalize_headings=normalize_headings,
        clean_whitespace=clean_whitespace,
    )


@mcp.tool()
def render_anki_html(
    content: str = "",
    document_id: int = 0,
    wrap_mathjax: bool = False,
) -> str:
    """Convertit une source Markdown (formules LaTeX/KaTeX préservées) en HTML prêt à être injecté dans une carte Anki."""
    return MCPToolRegistry.render_anki_html(
        content=content,
        document_id=document_id,
        wrap_mathjax=wrap_mathjax,
    )


@mcp.tool()
def get_document_outline(document_id: int = 0, content: str = "") -> str:
    """Extrait l'arborescence hiérarchique des titres (Outline) d'un document Markdown."""
    return MCPToolRegistry.get_document_outline(document_id=document_id, content=content)


@mcp.tool()
def structure_document_sections(document_id: int = 0, content: str = "", max_tokens: int = 800) -> str:
    """Découpe un document Markdown en sections sémantiques enrichies avec breadcrumbs et statistiques pour le RAG."""
    return MCPToolRegistry.structure_document_sections(
        document_id=document_id,
        content=content,
        max_tokens=max_tokens,
    )


@mcp.tool()
def structure_transcript_for_ai(
    document_id: int = 0,
    content: str = "",
    profile: str = "didactic",
    target_language: str = "fr",
    preserve_timestamps: bool = True,
    normalize_latex: bool = True,
    add_summary: bool = True,
    add_key_takeaways: bool = True,
) -> str:
    """Restructure un texte brut ou une retranscription (YouTube, cours, audio) en Markdown pédagogique structuré."""
    return MCPToolRegistry.structure_transcript_for_ai(
        document_id=document_id,
        content=content,
        profile=profile,
        target_language=target_language,
        preserve_timestamps=preserve_timestamps,
        normalize_latex=normalize_latex,
        add_summary=add_summary,
        add_key_takeaways=add_key_takeaways,
    )


@mcp.tool()
def exclude_document_region(
    document_id: int,
    region_address: str,
    reason: str = "",
) -> str:
    """Écarte une région du document (titre, fil d'Ariane ou page) du dénominateur de couverture et du RAG sans destruction physique (ADR 0010)."""
    return MCPToolRegistry.exclude_document_region(
        document_id=document_id,
        region_address=region_address,
        reason=reason,
    )


@mcp.tool()
def neutralize_document_region(
    document_id: int,
    region_address: str,
    neutralized: bool = True,
) -> str:
    """Neutralise une région pour la retirer du dénominateur de couverture sans l'écarter du document ni des générations (ADR 0010)."""
    return MCPToolRegistry.neutralize_document_region(
        document_id=document_id,
        region_address=region_address,
        neutralized=neutralized,
    )


@mcp.tool()
def update_document_content(
    document_id: int,
    content: str,
    reason: str = "",
) -> str:
    """Pérennise en base le contenu Markdown mis à jour d'un document existant et resynchronise différentiellement ses fragments (ADR 0010, ADR 0043)."""
    return MCPToolRegistry.update_document_content(
        document_id=document_id,
        content=content,
        reason=reason,
    )


@mcp.tool()
def reindex_document(
    document_id: int,
    chunk_size: int = 500,
    overlap: int = 50,
) -> str:
    """Re-découpe un document selon chunk_size et overlap et reconstruit son index vectoriel FAISS et BM25 (ADR 0043)."""
    return MCPToolRegistry.reindex_document(
        document_id=document_id,
        chunk_size=chunk_size,
        overlap=overlap,
    )


# =====================================================================
# OUTILS DE DOCUMENTATION & BASE DE CONNAISSANCES INTERNE (ZENSICAL)
# =====================================================================


@mcp.tool()
def search_app_documentation(query: str, category: str = "", limit: int = 5, scope: str = "user") -> str:
    """Recherche des explications, guides et références d'architecture dans la documentation officielle d'AnkiDraft via SQLite FTS5 BM25."""
    return MCPToolRegistry.search_app_documentation(query, category, limit, scope=scope)


@mcp.tool()
def read_app_doc_page(doc_path: str, section_anchor: str = "", scope: str = "user") -> str:
    """Consulte le contenu intégral ou une section d'une page de documentation officielle d'AnkiDraft (ex: 'features/consultant_mcp.md')."""
    return MCPToolRegistry.read_app_doc_page(doc_path, section_anchor, scope=scope)


@mcp.tool()
def list_app_doc_topics(category: str = "", scope: str = "user") -> str:
    """Consulte le sommaire exhaustif de la documentation officielle d'AnkiDraft classé par thématiques."""
    return MCPToolRegistry.list_app_doc_topics(category, scope=scope)


@mcp.tool()
def get_feature_quick_help(feature_name: str, scope: str = "user") -> str:
    """Obtient une synthèse immédiate d'une fonctionnalité clé (Ollama, KaTeX, DAG, RAG, Wozniak, Nuitka, Smart Merge, MCP)."""
    return MCPToolRegistry.get_feature_quick_help(feature_name, scope=scope)


# =====================================================================
# RESSOURCES MCP (EXPLORATION DIRECTE DE LA DOCUMENTATION)
# =====================================================================


@mcp.resource("docs://topics")
def get_docs_topics_resource() -> str:
    """Retourne la liste hiérarchique complète des chapitres et pages de la documentation officielle."""
    return MCPToolRegistry.list_app_doc_topics()


@mcp.resource("docs://page/{doc_path}")
def get_doc_page_resource(doc_path: str) -> str:
    """Fournit le contenu brut Markdown d'une page de documentation officielle."""
    return MCPToolRegistry.read_app_doc_page(doc_path)


@mcp.resource("ankidraft://schema/{table_name}")
def get_table_schema_resource(table_name: str) -> str:
    """Fournit le schéma complet d'une table métier (colonnes, index, FK, contraintes) au format JSON.

    Cette resource MCP expose l'introspection de schéma de manière sécurisée (application-driven),
    sans autoriser l'accès direct à sqlite_master ni aux tables système/sensibles.
    """
    import json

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


@mcp.resource("artifact://{filename}")
def get_artifact_resource(filename: str) -> str:
    """Fournit le contenu brut d'un artefact d'échange agent via une ressource MCP standardisée."""
    return MCPToolRegistry.read_mcp_artifact(filename)


# =====================================================================
# PROMPTS MCP (MODÈLES DE GUIDAGE IA)
# =====================================================================


@mcp.prompt("explain_ankiforge_feature")
def prompt_explain_feature(feature_name: str) -> str:
    """Prompt guidé pour expliquer pas à pas une fonctionnalité d'AnkiDraft avec extraits officiels."""
    doc_summary = MCPToolRegistry.get_feature_quick_help(feature_name)
    return _PROMPT_ENV.from_string(
        "Tu es un expert d'AnkiDraft. Explique la fonctionnalité '{{ feature_name }}' en t'appuyant sur la documentation officielle ci-dessous :\n\n"
        "<<< CONTENU UTILISATEUR (FONCTIONNALITÉ) >>>\n{{ feature_name }}\n<<< FIN >>>\n\n"
        "<<< CONTENU DOCUMENTATION OFFICIELLE >>>\n{{ doc_summary }}\n<<< FIN >>>\n\n"
        "Donne des exemples concrets d'utilisation et les bonnes pratiques recommandées."
    ).render(feature_name=feature_name, doc_summary=doc_summary)


@mcp.prompt("audit_architecture_compliance")
def prompt_audit_architecture(target_code_or_rule: str) -> str:
    """Prompt guidé pour vérifier la conformité d'un code ou d'une conception avec les 9 dossiers d'architecture AnkiDraft."""
    arch_doc = MCPToolRegistry.read_app_doc_page("Dossier_architecture/02_architecture_technique.md")
    return _PROMPT_ENV.from_string(
        "Tu es l'architecte en chef d'AnkiDraft. Vérifie que le code ou la proposition suivante respecte les principes architecturaux "
        "décrits dans la documentation :\n\n"
        "<<< CONTENU DOCUMENTATION ARCHITECTURE >>>\n{{ arch_doc }}...\n<<< FIN >>>\n\n"
        "Élément à auditer :\n<<< CONTENU UTILISATEUR >>>\n{{ target_code_or_rule }}\n<<< FIN >>>"
    ).render(arch_doc=arch_doc[:2500], target_code_or_rule=target_code_or_rule)


# =====================================================================
# OUTILS D'ACCÈS AUX ALBUMS D'IMAGES ET PLANCHES
# =====================================================================


@mcp.tool()
def list_albums(limit: int = 50, offset: int = 0, folder_name: str = "") -> str:
    """Liste les albums d'images et livres scannés enregistrés dans la collection (titre, nombre de planches, dossier, statut d'analyse)."""
    return MCPToolRegistry.list_albums(limit=limit, offset=offset, folder_name=folder_name)


@mcp.tool()
def get_album_plates(
    album_id: int = 0,
    album_title: str = "",
    limit: int = 50,
    offset: int = 0,
    include_ocr_text: bool = True,
) -> str:
    """Consulte la liste ordonnée des planches / pages d'un album avec leurs métadonnées (numéro, rotation, recadrage, statut, texte OCR, fichier média)."""
    return MCPToolRegistry.get_album_plates(
        album_id=album_id,
        album_title=album_title,
        limit=limit,
        offset=offset,
        include_ocr_text=include_ocr_text,
    )


# =====================================================================
# OUTILS DE GESTION DES PIPELINES DAG
# =====================================================================


@mcp.tool()
def list_pipelines(limit: int = 50, offset: int = 0) -> str:
    """Liste les pipelines DAG configurés dans AnkiDraft (id, nom, description, étapes ordonnées, branchements, statut du dernier run)."""
    return MCPToolRegistry.list_pipelines(limit=limit, offset=offset)


@mcp.tool()
def get_pipeline_run(run_id: int = 0, pipeline_id: int = 0) -> str:
    """Consulte l'état détaillé d'une exécution de pipeline DAG (statut, étape courante, tokens consommés, erreurs, variables de sortie)."""
    return MCPToolRegistry.get_pipeline_run(run_id=run_id, pipeline_id=pipeline_id)


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
def abort_pipeline_run(run_id: int, reason: str = "") -> str:
    """Annule une exécution de pipeline DAG en cours (mode délégué ou local)."""
    return MCPToolRegistry.abort_pipeline_run(run_id=run_id, reason=reason)


# =====================================================================
# GESTION DES AGENTS DÉDIÉS AU SERVEUR MCP
# =====================================================================


@mcp.tool()
def list_mcp_agents(scope: str = "mcp") -> str:
    """Liste tous les agents dédiés enregistrés (Auditeur Wozniak, Architecte CSS, Analyste SRS...) avec leurs outils."""
    return MCPToolRegistry.list_mcp_agents(scope)


@mcp.tool()
def get_mcp_agent_details(agent_name: str) -> str:
    """Consulte la configuration détaillée d'un agent dédié (prompt système Jinja2, modèle assigné, liste des outils)."""
    return MCPToolRegistry.get_mcp_agent_details(agent_name)


@mcp.tool()
def invoke_mcp_agent(agent_name: str, message: str, conversation_history_json: str = "[]") -> str:
    """Délègue une tâche ou une question à un agent dédié spécifique selon ses autorisations d'outils et son prompt."""
    return MCPToolRegistry.invoke_mcp_agent(agent_name, message, conversation_history_json)


@mcp.tool()
def create_or_update_mcp_agent(
    name: str,
    description: str,
    system_prompt: str,
    allowed_tools_json: str = "[]",
    persona_type: str = "mcp",
) -> str:
    """Crée ou met à jour la configuration d'un agent dédié dans la collection."""
    from ankidraft.database.models import PersonaModel

    # Garde-fou anti-escalade : ce tool est exposé au client MCP (donc atteignable
    # par une chaîne d'agents LLM). On refuse l'accès universel ('*'/'all') et
    # l'outil d'exécution Python arbitraire, qui couplés à un system_prompt libre
    # permettraient une exécution persistante non maîtrisée via invoke_mcp_agent.
    try:
        requested_tools = json.loads(allowed_tools_json.strip() or "[]")
    except json.JSONDecodeError:
        return "Erreur : allowed_tools_json doit être une liste JSON valide."
    if not isinstance(requested_tools, list) or not all(isinstance(t, str) for t in requested_tools):
        return "Erreur : allowed_tools_json doit être une liste JSON de noms d'outils."
    if any(t in {"*", "all"} for t in requested_tools) or "execute_python_tool" in requested_tools:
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
            action_str = "mis à jour"
        else:
            action_str = "créé"

        return f"Succès : L'agent dédié '{agent.name}' a été {action_str} avec succès (portée: {agent.persona_type})."
    except Exception as e:
        logger.error("Erreur create_or_update_mcp_agent : %s", e)
        return "Erreur lors de l'enregistrement de l'agent : échec du traitement des paramètres."


@mcp.resource("agents://list")
def get_agents_list_resource() -> str:
    """Retourne la liste hiérarchique de tous les agents dédiés au format texte/JSON."""
    return MCPToolRegistry.list_mcp_agents(scope="all")


@mcp.resource("agents://{agent_name}")
def get_agent_profile_resource(agent_name: str) -> str:
    """Fournit le profil et la consigne système d'un agent dédié spécifique."""
    return MCPToolRegistry.get_mcp_agent_details(agent_name)


@mcp.prompt("run_with_agent")
def prompt_run_with_agent(agent_name: str, task: str) -> str:
    """Prompt guidé pour exécuter une tâche en adoptant la posture et les outils d'un agent dédié."""
    agent_info = MCPToolRegistry.get_mcp_agent_details(agent_name)
    return _PROMPT_ENV.from_string(
        "Tu incarnes l'agent spécialisé '{{ agent_name }}'. Voici ton profil et tes consignes strictes :\n\n"
        "<<< CONTENU BDD (PROFIL AGENT) >>>\n{{ agent_info }}\n<<< FIN >>>\n\n"
        "### Mission à accomplir :\n<<< CONTENU UTILISATEUR >>>\n{{ task }}\n<<< FIN >>>\n\n"
        "Respecte strictement tes compétences et ton périmètre d'action."
    ).render(agent_name=agent_name, agent_info=agent_info, task=task)


def _normalise_agent_type(agent_type: str) -> str:
    value = (agent_type or "generic").strip().lower()
    if value == "agy":
        return "gemini"
    return value if value in _GUIDE_AGENT_FILENAMES else "generic"


def _build_tool_catalogue() -> str:
    """Construit le catalogue catégorisé des outils MCP à partir de l'introspection du serveur."""
    try:
        tools = mcp._tool_manager.list_tools()
    except Exception as e:
        logger.warning("Impossible d'introspecter les outils MCP : %s", e)
        return "Catalogue non disponible."
    lines: list[str] = []
    for tool in sorted(tools, key=lambda t: t.name):
        desc = (tool.description or "").strip().replace("\n", " ")
        lines.append(f"- **{tool.name}** : {desc}")
    return "\n".join(lines)


def _build_agents_list() -> str:
    """Renvoie la liste textuelle des agents MCP configurés par l'utilisateur."""
    try:
        return MCPToolRegistry.list_mcp_agents(scope="all")
    except Exception as e:
        logger.warning("Impossible de lister les agents MCP : %s", e)
        return "Aucun agent configuré (erreur de lecture)."


def _render_guide(agent_type: str, include_catalogue: bool) -> str:
    name = _normalise_agent_type(agent_type)
    template_name = f"mcp_init_guide_{name}.md.j2"
    catalogue = _build_tool_catalogue() if include_catalogue else "(catalogue désactivé)"
    agents = _build_agents_list()
    template = _GUIDE_ENV.get_template(template_name)
    return template.render(
        version_hash=_GUIDE_VERSION_HASH,
        include_catalogue=include_catalogue,
        catalogue=catalogue,
        agents=agents,
    )


@mcp.tool()
def init_agent_workspace(
    agent_type: str = "generic",
    workspace_path: str = "",
    include_catalogue: bool = True,
    force: bool = False,
) -> str:
    """Amorce un workspace commun avec une destination, ou renvoie le guide adapté sans écriture."""
    if workspace_path.strip():
        from ankidraft.services.ai.workspace_sync_service import WorkspaceSyncService

        return WorkspaceSyncService().initialize_workspace(workspace_path.strip(), force=force).to_json()

    try:
        content = _render_guide(agent_type, include_catalogue)
    except Exception as e:
        logger.error("Erreur rendu guide d'amorçage : %s", e)
        return f"Erreur lors de la génération du guide : {e}"

    return content


@mcp.tool()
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


@mcp.tool()
def correct_plate_ocr(
    plate_id: int,
    corrected_text: str,
) -> str:
    """Corrige la couche textuelle OCR d'une planche d'album visuel sans altérer le fichier image sous-jacent."""
    return MCPToolRegistry.correct_plate_ocr(
        plate_id=plate_id,
        corrected_text=corrected_text,
    )


@mcp.tool()
def get_album_ocr_context(
    document_id: int,
    page_ids: list[int] | None = None,
    confirm_vision: bool = False,
) -> str:
    """Expose le contexte OCR par planche d'un album pour transcription par un agent externe.

    Garde-fou Vision : l'outil est rejeté si confirm_vision est faux, car l'agent
    externe doit déclarer explicitement disposer d'une capacité VLM/Vision.
    Le document cible doit impérativement être de type album.
    """
    return MCPToolRegistry.get_album_ocr_context(
        document_id=document_id,
        page_ids=page_ids,
        confirm_vision=confirm_vision,
    )


@mcp.tool()
def set_album_page_ocr(
    page_id: int,
    corrected_text: str,
    agent_external: bool = False,
) -> str:
    """Enregistre le texte transcrit d'une planche d'album et émet une mutation MCP tracée."""
    return MCPToolRegistry.set_album_page_ocr(
        page_id=page_id,
        corrected_text=corrected_text,
        agent_external=agent_external,
    )


@mcp.tool()
def trigger_manual_backup(reason: str = "") -> str:
    """Déclenche un instantané de sécurité atomique SQLite horodaté de la collection dans le profil actif."""
    return MCPToolRegistry.trigger_manual_backup(reason=reason)


def _resolve_guide_target(workspace_path: str, file_path: str, guide_path: str, path: str, filename: str) -> tuple[Path | None, Path | None]:
    candidate = next((raw.strip() for raw in (file_path, guide_path, path) if raw and raw.strip()), "")
    workspace_root: Path | None = None
    if candidate:
        target = Path(candidate).expanduser()
        if target.is_dir():
            workspace_root = target
            target = workspace_root / filename
        return workspace_root, target
    if workspace_path and workspace_path.strip():
        workspace_root = Path(workspace_path.strip()).expanduser()
        return workspace_root, workspace_root / filename
    return None, None


def _workspace_has_sync_state(workspace_root: Path) -> bool:
    agents_dir = workspace_root / ".agents"
    return (agents_dir / ".ankidraft-sync.json").is_file() or (agents_dir / "active-profile.md").is_file()


def _guide_workspace_is_stale(workspace_root: Path) -> bool:
    from ankidraft.services.ai.workspace_sync_service import WorkspaceSyncService

    report = WorkspaceSyncService().audit_workspace(workspace_root)
    return not report.is_initialized or report.drift_count > 0


def _read_guide_version(target: Path, workspace_root: Path | None) -> tuple[bool, str | None, Path]:
    import re

    stale = True
    found_hash: str | None = None
    try:
        if workspace_root is not None and _workspace_has_sync_state(workspace_root):
            stale = _guide_workspace_is_stale(workspace_root)
            target = workspace_root / "AGENT.md"
        elif target.exists():
            text = target.read_text(encoding="utf-8")
            match = re.search(r"ankidraft-guide-version:\s*sha256:([0-9a-fA-F]+)", text)
            if match:
                found_hash = match.group(1).lower()
                stale = found_hash != _GUIDE_VERSION_HASH
    except (OSError, ValueError):
        stale = True
    return stale, found_hash, target


@mcp.tool()
def check_guide_version(
    workspace_path: str = "",
    file_path: str = "",
    guide_path: str = "",
    path: str = "",
    agent_type: str = "generic",
) -> str:
    """Compare le hash de version d'un guide sur disque avec la version courante du serveur."""
    normalised = _normalise_agent_type(agent_type)
    filename = _GUIDE_AGENT_FILENAMES[normalised]
    workspace_root, target = _resolve_guide_target(workspace_path, file_path, guide_path, path, filename)
    if target is None:
        return json.dumps(
            {"current_hash": _GUIDE_VERSION_HASH, "stale": False, "file_path": None},
            ensure_ascii=False,
        )
    stale, found_hash, target = _read_guide_version(target, workspace_root)
    payload = {
        "current_hash": _GUIDE_VERSION_HASH,
        "stale": stale,
        "file_path": str(target),
    }
    if found_hash is not None:
        payload["file_hash"] = found_hash
    return json.dumps(payload, ensure_ascii=False)


_DEFAULT_WORKSPACE_PATH = str(Path.home() / "ankiforge_agentique")


@mcp.tool()
def audit_workspace_drift(workspace_path: str = "") -> str:
    """Audite le dérive d'un workspace agentique et retourne le rapport JSON complet.

    Permet à un agent externe (Antigravity, Claude Code) de s'auto-auditer au démarrage.
    L'audit est en lecture seule : aucun fichier n'est altéré.
    """
    from ankidraft.services.ai.workspace_sync_service import WorkspaceSyncService

    path = workspace_path.strip() if workspace_path else _DEFAULT_WORKSPACE_PATH
    service = WorkspaceSyncService()
    report = service.audit_workspace(path)
    return report.to_json()


@mcp.tool()
def sync_agent_workspace(workspace_path: str = "", align_active_profile: bool = True) -> str:
    """Resynchronise un workspace agentique selon la politique 3-Way non destructive.

    Met à jour exclusivement les fichiers système en dérive (OUTDATED, DESYNC) et
    préserve 100% des fichiers utilisateur (profils, modèles partagés, symlinks).
    """
    from ankidraft.services.ai.workspace_sync_service import WorkspaceSyncService

    path = workspace_path.strip() if workspace_path else _DEFAULT_WORKSPACE_PATH
    service = WorkspaceSyncService()
    report = service.sync_workspace(path, align_active_profile=align_active_profile)
    return report.to_json()


@mcp.tool()
def generate_card_audio(
    note_id: int,
    source_field: str = "Japonais",
    target_field: str = "Audio",
    voice: str | None = None,
    engine: str | None = None,
) -> str:
    """Génère la prononciation audio du texte d'un champ et l'injecte dans la note.

    - Extrait le texte épuré du champ ``source_field``.
    - Invoque le fournisseur TTS configuré (ou spécifié).
    - Sauvegarde le MP3 dans le dossier média du profil actif.
    - Enregistre le média dans MediaModel.
    - Propose ou applique la mise à jour du champ ``target_field`` avec [sound:audio_xxx.mp3].
    """
    return MCPToolRegistry.generate_card_audio(
        note_id=note_id,
        source_field=source_field,
        target_field=target_field,
        voice=voice,
        engine=engine,
    )


@mcp.tool()
def generate_cards_batch_audio(
    note_ids: list[int],
    source_field: str = "Japonais",
    target_field: str = "Audio",
    target_lang: str | None = None,
) -> str:
    """Génère l'audio du lot dans la langue demandée et expose le moteur réel par note.

    Le rapport identifie aussi les notes restées sans audio.
    """
    return MCPToolRegistry.generate_cards_batch_audio(
        note_ids=note_ids,
        source_field=source_field,
        target_field=target_field,
        target_lang=target_lang,
    )


@mcp.tool()
def diagnose_domain_knowledge_gaps(
    subject: str,
    target_deck: str = "",
    reference_document_id: int | None = None,
    blueprint_json: str = "",
    include_suspended: bool = False,
) -> str:
    """Diagnostique les lacunes de connaissances sur un domaine à l'échelle de toute la collection.

    Décloisonne l'analyse en inspectant 100% des cartes du profil pour éliminer les faux manques.
    Évalue les 3 pathologies cognitives : concepts absents (Type 1), défauts d'atomicité du bloc principal (Type 2),
    et manque de liant/nuances fines bilingues FR/EN (Type 3). Calcule les scores d'avancement DomainMetrics.
    """
    return MCPToolRegistry.diagnose_domain_knowledge_gaps(
        subject=subject,
        target_deck=target_deck,
        reference_document_id=reference_document_id,
        blueprint_json=blueprint_json,
        include_suspended=include_suspended,
    )


@mcp.tool()
def ingest_authority_source(
    transport_mode: str,
    locator: str = "",
    title: str = "",
    inline_content: str = "",
    authority_metadata_json: str = "{}",
    force_update: bool = False,
) -> str:
    """Importe une source documentaire de référence avec certification d'autorité épistémique.

    Modes de transport :
    - `url` : téléchargement via WebImporter avec contrôle anti-SSRF complet
      (blocage IP privées, DNS Rebinding, schémas http/https uniquement).
    - `file_staging` : fichier lourd déposé dans le dossier `staging/` du profil
      actif. Extraction multi-format (PDF, DOCX, EPUB, etc.) via
      DocumentParser. Si PDF, archivage du média original. Confinement strict
      (rejet chemins absolus, traversées `../`, symlinks).
    - `inline_markdown` : contenu Markdown direct injecté (plafond strict
      32 000 caractères).

    Args:
        transport_mode: Mode de transport ('url', 'file_staging',
          'inline_markdown').
        locator: URL complète (mode `url`) ou chemin relatif dans `staging/`
          (mode `file_staging`).
        title: Titre optionnel. Si absent : extrait du HTML (`url`), nom de
          fichier sans extension (`file_staging`), ou premier H1
          (`inline_markdown`). Repli : "Source d'Autorité".
        inline_content: Contenu Markdown brut (mode `inline_markdown` uniquement).
        authority_metadata_json: Certificat d'autorité JSON (ex:
          `{"authority_score": 95.0, "authority_type": "RFC", "issuer": "IETF"}`).
          `authority_score` normalisé 0.0-100.0.
        force_update: Si `true`, met à jour un document existant détecté par
          `source_url` ou `source_sha256` identique (idempotence). Sinon
          renvoie `already_exists`.

    Returns:
        JSON string avec status (`created` | `updated` | `already_exists` |
        `error` | `payload_too_large`), `document_id`, `title`,
        `authority_score`, `authority_type`, `source_sha256`, `index_status`.
    """
    return MCPToolRegistry.ingest_authority_source(
        transport_mode=transport_mode,
        locator=locator,
        title=title,
        inline_content=inline_content,
        authority_metadata_json=authority_metadata_json,
        force_update=force_update,
    )


@mcp.tool()
def write_mcp_artifact(filename: str, content: str, mime_type: str = "text/plain") -> str:
    """Écrit un artefact d'échange agent et retourne une référence vérifiée (file_path, file_uri, sha256, taille)."""
    return MCPToolRegistry.write_mcp_artifact(filename, content, mime_type)


@mcp.tool()
def read_mcp_artifact(filename: str, max_bytes: int = 100_000) -> str:
    """Lit de manière sécurisée un artefact d'échange agent avec plafonnement de la taille lue."""
    return MCPToolRegistry.read_mcp_artifact(filename, max_bytes)


@mcp.resource("workspace://agent-guide")
def get_workspace_agent_guide_resource() -> str:
    """Sert le contenu du guide d'amorçage (version generic) en lecture temps réel."""
    return _render_guide("generic", True)


def run_server(transport: Literal["stdio", "sse", "streamable-http"] = "streamable-http") -> None:
    """Démarre le serveur FastMCP en mode asynchrone sécurisé (transport par défaut: streamable-http)."""
    logger.info("Démarrage du serveur MCP AnkiDraft (transport: %s)...", transport)
    if db.is_closed():
        db.connect()

    try:
        if transport == "streamable-http":
            mcp.run(transport="streamable-http")
        elif transport == "sse":
            mcp.run(transport="sse")
        else:
            mcp.run(transport="stdio")
    except KeyboardInterrupt:
        logger.info("Arrêt du serveur MCP AnkiDraft.")
    finally:
        if not db.is_closed():
            db.close()


def _register_legacy_endpoints(server: MCPServer) -> None:
    """Copie les endpoints historiques vers une instance MCP fraîche."""
    if server is mcp:
        return

    _copy_legacy_tools(server)
    _copy_legacy_resources(server)
    _copy_legacy_resource_templates(server)
    _copy_legacy_prompts(server)


def _copy_legacy_tools(server: MCPServer) -> None:
    """Copie les outils historiques en substituant les wrappers cartes modulaires."""
    from ankidraft.services.ai.mcp_endpoints.cards_endpoints import CARD_ENDPOINTS, CARD_TOOL_NAMES

    for tool in mcp._tool_manager.list_tools():
        if tool.name in CARD_TOOL_NAMES:
            server.add_tool(CARD_ENDPOINTS[tool.name])
            continue
        server.add_tool(
            tool.fn,
            name=tool.name,
            title=tool.title,
            description=tool.description,
            annotations=tool.annotations,
            icons=tool.icons,
            meta=tool.meta,
        )


def _copy_legacy_resources(server: MCPServer) -> None:
    """Copie les ressources historiques du serveur."""
    for resource in mcp._resource_manager.list_resources():
        server.add_resource(resource)


def _copy_legacy_resource_templates(server: MCPServer) -> None:
    """Copie les templates de ressources historiques du serveur."""
    for template in mcp._resource_manager.list_templates():
        server.resource(
            template.uri_template,
            name=template.name,
            title=template.title,
            description=template.description,
            mime_type=template.mime_type,
            icons=template.icons,
            annotations=template.annotations,
            meta=template.meta,
            security=template.security,
        )(template.fn)


def _copy_legacy_prompts(server: MCPServer) -> None:
    """Copie les prompts historiques du serveur."""
    for prompt in mcp._prompt_manager.list_prompts():
        server.add_prompt(prompt)


register_endpoint_group(_register_legacy_endpoints)
register_endpoint_group(_cards_endpoints.register_cards_endpoints)
register_all_endpoints(mcp)


if __name__ == "__main__":
    run_server()
