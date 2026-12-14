"""Assemblage canonique des schémas OpenAI MCP."""

from typing import Any

from ankidraft.services.ai.mcp_tools.schemas.cards_schemas import CARDS_SCHEMAS
from ankidraft.services.ai.mcp_tools.schemas.documents_rag_schemas import DOCUMENTS_RAG_SCHEMAS
from ankidraft.services.ai.mcp_tools.schemas.note_types_and_decks_schemas import NOTE_TYPES_AND_DECKS_SCHEMAS
from ankidraft.services.ai.mcp_tools.schemas.pipelines_workspace_audio_schemas import PIPELINES_WORKSPACE_AUDIO_SCHEMAS

SCHEMA_ORDER: tuple[str, ...] = (
    "propose_anchor_correction",
    "audit_deck_wozniak",
    "audit_card_wozniak",
    "find_duplicate_cards",
    "check_card_exists",
    "propose_card_refactor",
    "propose_cards_batch_refactor",
    "propose_card_split",
    "apply_patch",
    "preview_and_apply_patch",
    "abort_staged_patch",
    "propose_css_tune",
    "list_note_types",
    "get_note_type_details",
    "propose_note_type_refactor",
    "get_collection_panorama_360",
    "inspect_deck_deep_scan",
    "get_note_full_profile_360",
    "query_peewee",
    "get_deck_stats",
    "get_cards_by_deck_or_tag",
    "get_flagged_cards",
    "find_cards_by_content",
    "search_attached_documents",
    "analyze_coverage_gaps",
    "search_app_documentation",
    "read_app_doc_page",
    "list_app_doc_topics",
    "get_feature_quick_help",
    "format_markdown_document",
    "get_pdf_page_inventory",
    "get_pdf_page",
    "get_document_outline",
    "structure_document_sections",
    "structure_transcript_for_ai",
    "diagnose_deck_weaknesses",
    "list_card_models_manifest",
    "refactor_cards_by_criteria",
    "render_anki_html",
    "search_knowledge_context",
    "sanitize_fields_html",
    "set_tags_bulk",
    "audit_tag_hygiene",
    "merge_tag_clusters",
    "delete_unused_note_type",
    "move_cards_to_deck",
    "list_empty_cards",
    "delete_empty_cards",
    "propose_card_deletion",
    "propose_batch_card_deletion",
    "propose_deck_rename",
    "propose_deck_deletion",
    "list_albums",
    "get_album_plates",
    "list_pipelines",
    "get_pipeline_run",
    "trigger_pipeline_run",
    "provide_pipeline_step_content",
    "abort_pipeline_run",
    "exclude_document_region",
    "neutralize_document_region",
    "update_document_content",
    "read_mcp_artifact",
    "write_mcp_artifact",
    "reindex_document",
    "export_deck_apkg",
    "set_card_flag",
    "suspend_card",
    "unsuspend_card",
    "correct_plate_ocr",
    "get_album_ocr_context",
    "set_album_page_ocr",
    "trigger_manual_backup",
    "generate_card_audio",
    "generate_cards_batch_audio",
    "diagnose_domain_knowledge_gaps",
    "ingest_authority_source",
)
_SCHEMAS_BY_NAME: dict[str, dict[str, Any]] = {
    schema["function"]["name"]: schema
    for group in (
        CARDS_SCHEMAS,
        NOTE_TYPES_AND_DECKS_SCHEMAS,
        DOCUMENTS_RAG_SCHEMAS,
        PIPELINES_WORKSPACE_AUDIO_SCHEMAS,
    )
    for schema in group
}
DEFAULT_CONSULTANT_TOOLS: list[dict[str, Any]] = [_SCHEMAS_BY_NAME[name] for name in SCHEMA_ORDER]
MCP_TOOLS: list[dict[str, Any]] = DEFAULT_CONSULTANT_TOOLS
TOOL_MAP: dict[str, dict[str, Any]] = {tool["function"]["name"]: tool for tool in MCP_TOOLS}

__all__ = ["DEFAULT_CONSULTANT_TOOLS", "MCP_TOOLS", "TOOL_MAP"]
