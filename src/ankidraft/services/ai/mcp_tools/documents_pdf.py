"""Mixin MCP pour la lecture paginée des documents PDF."""

from __future__ import annotations

import logging
import stat
from pathlib import Path

from ankidraft.services.ai.mcp_tools._dependencies import DocumentChunkModel, DocumentModel, json

logger = logging.getLogger(__name__)


def _inspect_pdf_source(document_id: int, filename: str | None) -> tuple[Path | None, int | None, str]:
    """Lit l'état et la pagination de l'original sans repli interprofil ni écriture."""
    if not filename:
        return None, None, "original_missing"

    from ankidraft.services.cards.media_manager import MediaManager
    from ankidraft.services.parsing.document_parser import DocumentParser

    try:
        source_path = MediaManager.resolve_document_source_path(filename)
        source_mode = source_path.stat().st_mode
    except FileNotFoundError:
        return None, None, "original_missing"
    except (OSError, ValueError) as error:
        logger.warning("Impossible d'accéder au PDF original %s : %s", document_id, error)
        return None, None, "source_unreadable"

    if not stat.S_ISREG(source_mode):
        return source_path, None, "source_unreadable"
    try:
        page_count = DocumentParser.get_pdf_page_count(source_path)
    except Exception as error:
        logger.warning("Impossible de lire la pagination du PDF %s : %s", document_id, error)
        return source_path, None, "source_unreadable"
    if page_count < 1:
        return source_path, None, "pagination_unknown"
    return source_path, page_count, "available"


class DocumentsPdfMixin:
    """Regroupe les opérations de lecture physique des pages PDF."""

    @staticmethod
    def get_pdf_page_inventory(document_id: int, limit: int = 100, offset: int = 0) -> str:
        """Retourne une tranche de l'inventaire physique d'un PDF et de sa couverture par chunks."""
        if limit < 1 or limit > 500 or offset < 0:
            return json.dumps({"status": "error", "code": "invalid_pagination", "message": "limit doit être entre 1 et 500 et offset ne peut pas être négatif."}, ensure_ascii=False)

        document = DocumentModel.get_or_none(DocumentModel.id == document_id)
        if document is None:
            return json.dumps({"status": "error", "code": "document_not_found", "document_id": document_id}, ensure_ascii=False)
        if document.file_type.casefold() != "pdf":
            return json.dumps({"status": "error", "code": "not_pdf", "document_id": document_id}, ensure_ascii=False)

        media = document.original_media
        _, physical_page_count, pagination_status = _inspect_pdf_source(document_id, media.filename if media is not None else None)

        if physical_page_count is None and document.total_pages > 1 and pagination_status in {"original_missing", "source_unreadable"}:
            physical_page_count = document.total_pages

        chunk_pages = {
            int(chunk.page_number)
            for chunk in DocumentChunkModel.select(DocumentChunkModel.page_number).where((DocumentChunkModel.document == document_id) & DocumentChunkModel.page_number.is_null(False))
            if chunk.page_number is not None
        }
        chunk_page_range = {"first": min(chunk_pages), "last": max(chunk_pages)} if chunk_pages else None
        valid_chunk_pages = {page for page in chunk_pages if physical_page_count is not None and 1 <= page <= physical_page_count}
        pages = (
            [{"page_number": page_number, "has_chunks": page_number in valid_chunk_pages} for page_number in range(1, physical_page_count + 1)[offset : offset + limit]]
            if physical_page_count is not None
            else []
        )
        total_entries = physical_page_count or 0
        return json.dumps(
            {
                "status": "success",
                "document_id": document_id,
                "title": document.title,
                "file_type": document.file_type,
                "pagination_status": pagination_status,
                "physical_page_count": physical_page_count,
                "chunk_page_range": chunk_page_range,
                "pages_with_chunks": len(valid_chunk_pages),
                "pages_without_chunks": max(0, total_entries - len(valid_chunk_pages)),
                "chunk_pages_outside_physical_range": sorted(chunk_pages - valid_chunk_pages) if physical_page_count is not None else [],
                "pages": pages,
                "total_entries": total_entries,
                "limit": limit,
                "offset": offset,
                "has_more": offset + len(pages) < total_entries,
            },
            ensure_ascii=False,
        )

    @staticmethod
    def get_pdf_page(document_id: int, page_number: int) -> str:
        """Retourne le texte d'une page physique PDF sans modifier le document ou ses chunks."""
        document = DocumentModel.get_or_none(DocumentModel.id == document_id)
        if document is None:
            return json.dumps({"status": "error", "code": "document_not_found", "document_id": document_id}, ensure_ascii=False)
        if document.file_type.casefold() != "pdf":
            return json.dumps({"status": "error", "code": "not_pdf", "document_id": document_id}, ensure_ascii=False)
        if page_number < 1:
            return json.dumps({"status": "error", "code": "invalid_page_number", "document_id": document_id, "page_number": page_number}, ensure_ascii=False)

        from ankidraft.services.parsing.document_parser import DocumentParser

        media = document.original_media
        source_path, physical_page_count, pagination_status = _inspect_pdf_source(document_id, media.filename if media is not None else None)
        if pagination_status != "available" or source_path is None or physical_page_count is None:
            error_code = "original_missing" if pagination_status == "original_missing" else pagination_status
            return json.dumps(
                {"status": "error", "code": error_code, "document_id": document_id, "page_number": page_number},
                ensure_ascii=False,
            )
        try:
            if page_number > physical_page_count:
                return json.dumps(
                    {
                        "status": "error",
                        "code": "page_out_of_range",
                        "document_id": document_id,
                        "page_number": page_number,
                        "physical_page_count": physical_page_count,
                    },
                    ensure_ascii=False,
                )
            extracted_text = DocumentParser.extract_pdf_page_text(source_path, page_number)
        except Exception as error:
            logger.warning("Impossible de lire la page %d du PDF %s : %s", page_number, document_id, error)
            return json.dumps(
                {"status": "error", "code": "source_unreadable", "document_id": document_id, "page_number": page_number},
                ensure_ascii=False,
            )

        has_chunks = DocumentChunkModel.select().where((DocumentChunkModel.document == document_id) & (DocumentChunkModel.page_number == page_number)).exists()
        return json.dumps(
            {
                "status": "success",
                "document_id": document_id,
                "page_number": page_number,
                "physical_page_count": physical_page_count,
                "pagination_status": "available",
                "has_chunks": has_chunks,
                "extracted_text": extracted_text,
                "text_available": bool(extracted_text),
            },
            ensure_ascii=False,
        )
