"""Application transactionnelle des corrections d'ancrage documentaire."""

from __future__ import annotations

import datetime
import logging
from typing import Any

from ankidraft.database.models import (
    DocumentChunkModel,
    DocumentModel,
    NoteChunkLinkModel,
    NoteModel,
    StagedPatchModel,
)
from ankidraft.services.ai.patch_appliers.base import NotifyMutationCallback, PatchApplierStrategy
from ankidraft.services.audit.coverage_alignment_service import CoverageAlignmentService
from ankidraft.utils.tags import clean_source_slug, replace_provenance_tags, section_key

logger = logging.getLogger(__name__)
_EXCERPT_LIMIT = 240


def _address_payload(chunk: DocumentChunkModel) -> dict[str, Any]:
    return {
        "page_number": chunk.page_number,
        "heading_path": chunk.heading_path or "",
        "section_key": section_key(chunk.heading_path),
        "excerpt": (chunk.content or "")[:_EXCERPT_LIMIT],
    }


def _resolve_address(document: DocumentModel, address: dict[str, Any]) -> tuple[DocumentChunkModel | None, str | None]:
    section_slug = str(address.get("section_key") or "").strip().lower()
    page_number = CoverageAlignmentService._coerce_positive_int(address.get("page_number"))
    if not section_slug and page_number is None:
        return None, "Adresse de section absente."
    excerpt = str(address.get("excerpt") or "").strip()
    target, _resolution = CoverageAlignmentService.resolve_durable_address(document.id, section_slug, page_number, excerpt)
    if target is None:
        return None, "La cible documentaire est absente ou ambiguë dans l'état courant."
    return target, None


class AnchorCorrectionPatchApplier(PatchApplierStrategy):
    """Revalide une adresse durable puis remplace le lien dans une transaction unique."""

    def can_apply(self, patch_type: str) -> bool:
        return patch_type.lower().strip() == "anchor_correction"

    def apply(
        self,
        patch: StagedPatchModel,
        diff_data: dict[str, Any],
        notify_mutation: NotifyMutationCallback | None = None,
    ) -> dict[str, Any]:
        patch_id = patch.patch_id
        note_id = int(diff_data.get("note_id") or patch.target_id or 0)
        source_slug = str(diff_data.get("source_slug") or "").strip().lower()
        proposed = diff_data.get("proposed_target")
        old_target = diff_data.get("old_target")
        if not isinstance(proposed, dict) or not isinstance(old_target, dict):
            return {"status": "conflict", "patch_id": patch_id, "message": "Les adresses d'ancrage du patch sont invalides."}
        mutation: tuple[NoteModel, DocumentModel, DocumentChunkModel, bool] | None = None
        with StagedPatchModel._meta.database.atomic():
            current_patch = StagedPatchModel.get_or_none(StagedPatchModel.id == patch.id)
            if current_patch is None or current_patch.status != "pending":
                return {"status": "conflict", "patch_id": patch_id, "message": "Le patch n'est plus en attente."}
            note = NoteModel.get_or_none(NoteModel.id == note_id)
            if note is None:
                return {"status": "conflict", "patch_id": patch_id, "message": f"Note #{note_id} introuvable."}
            documents = [document for document in DocumentModel.select() if clean_source_slug(document.title) == source_slug]
            if len(documents) != 1:
                return {"status": "conflict", "patch_id": patch_id, "message": "Le document source est absent ou ambigu."}
            document = documents[0]
            target, error = _resolve_address(document, proposed)
            if target is None:
                return {"status": "conflict", "patch_id": patch_id, "message": error or "Cible proposée invalide."}

            same_document_links = list(NoteChunkLinkModel.select().join(DocumentChunkModel).where(NoteChunkLinkModel.note == note, DocumentChunkModel.document == document))
            target_link = next((link for link in same_document_links if link.chunk_id == target.id), None)
            source_value = clean_source_slug(document.title) if document.title.strip().lower() not in ("saisie libre", "document") else None
            expected_tags = replace_provenance_tags(
                note.tags,
                {
                    "section": section_key(target.heading_path) or None,
                    "page": target.page_number,
                    "chunk": None,
                    "doc": None,
                    "source": source_value,
                },
            )
            already_applied = target_link is not None and note.tags == expected_tags and len(same_document_links) == 1

            old_chunk, old_error = _resolve_address(document, old_target)
            if not already_applied and same_document_links and (old_chunk is None or len(same_document_links) != 1 or same_document_links[0].chunk_id != old_chunk.id):
                return {"status": "conflict", "patch_id": patch_id, "message": old_error or "La liaison documentaire a changé depuis la proposition."}

            _, resolution = CoverageAlignmentService.resolve_durable_address(
                document.id,
                str(proposed.get("section_key") or ""),
                CoverageAlignmentService._coerce_positive_int(proposed.get("page_number")),
                str(proposed.get("excerpt") or ""),
            )
            hallucinating = bool(old_target.get("is_hallucinating", False))
            if not already_applied:
                for link in same_document_links:
                    link.delete_instance()
                NoteChunkLinkModel.create(
                    note=note,
                    chunk=target,
                    is_hallucinating=hallucinating,
                    resolution=resolution or "section",
                )
                if note.tags != expected_tags:
                    note.tags = expected_tags
                    note.save(only=[NoteModel.tags])
            patch.status = "applied"
            patch.applied_at = datetime.datetime.now()
            patch.save()
            mutation = (note, document, target, already_applied)

        if mutation is None:
            return {"status": "conflict", "patch_id": patch_id, "message": "La correction n'a pas été appliquée."}
        note, document, target, already_applied = mutation

        try:
            CoverageAlignmentService._notify_coverage_synced(document.id, scope="document")
        except Exception as error:
            logger.debug("Notification de couverture après correction d'ancrage ignorée : %s", error)
        if notify_mutation:
            notify_mutation("anchor_correction", note.id, {"note_id": note.id, "document_id": document.id, "patch_id": patch_id})

        return {
            "status": "applied",
            "patch_id": patch_id,
            "note_id": note.id,
            "document_id": document.id,
            "chunk_id": target.id,
            "already_applied": already_applied,
        }
