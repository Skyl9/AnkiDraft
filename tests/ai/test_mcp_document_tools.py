"""Tests d'intégration et de non-régression pour les outils MCP de délimitation documentaire, sauvegarde et réindexation RAG.

Conforme à l'ADR 0010 (exclusion non destructive), l'ADR 0042 (périmètre mutations MCP) et aux règles d'ingénierie AnkiForge.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pymupdf
import pytest

from ankidraft.database.models import (
    DocumentChunkModel,
    DocumentModel,
    FolderModel,
    MediaModel,
)
from ankidraft.services.ai.mcp_server import mcp
from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry
from ankidraft.utils.event_bus import MCPDataMutatedEvent, event_bus
from ankidraft.utils.region_address import (
    RegionScope,
    parse_region_addresses,
    validate_canonical_region_address,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def sample_document(mock_db: Any) -> DocumentModel:
    """Crée un document de test avec des sections et des chunks initiaux."""
    folder = FolderModel.create(name="Cours Médicaux")
    content = (
        "# Chapitre 1 : Cardiologie Générale\n\n"
        "Introduction à la physiologie cardiovasculaire.\n\n"
        "## Section 1.1 : Le Myocarde\n\n"
        "Le tissu musculaire du cœur assure la contraction myocardique.\n\n"
        "## Section 1.2 : Les Valvules\n\n"
        "Les valvules cardiaques empêchent le reflux sanguin.\n\n"
        "# Annexes et Errata\n\n"
        "Ce bloc contient des errata hors-sujet qui doivent être exclus du périmètre de couverture.\n"
    )
    doc = DocumentModel.create(
        title="Manuel de Cardiologie",
        content=content,
        file_type="md",
        folder=folder,
    )
    # Chunks initiaux simulant une ingestion initiale
    DocumentChunkModel.create(
        document=doc,
        chunk_index=0,
        content="Introduction à la physiologie cardiovasculaire.",
        heading_path="Chapitre 1 : Cardiologie Générale",
        content_hash="hash0",
    )
    DocumentChunkModel.create(
        document=doc,
        chunk_index=1,
        content="Le tissu musculaire du cœur assure la contraction myocardique.",
        heading_path="Chapitre 1 : Cardiologie Générale > Section 1.1 : Le Myocarde",
        content_hash="hash1",
    )
    DocumentChunkModel.create(
        document=doc,
        chunk_index=2,
        content="Les valvules cardiaques empêchent le reflux sanguin.",
        heading_path="Chapitre 1 : Cardiologie Générale > Section 1.2 : Les Valvules",
        content_hash="hash2",
    )
    DocumentChunkModel.create(
        document=doc,
        chunk_index=3,
        content="Ce bloc contient des errata hors-sujet qui doivent être exclus du périmètre de couverture.",
        heading_path="Annexes et Errata",
        content_hash="hash3",
    )
    return doc


def test_validate_canonical_region_address() -> None:
    """Vérifie la validation stricte des adresses de région canoniques (node:, heading:, page:)."""
    # 1. Formats valides
    addr1, err1 = validate_canonical_region_address("heading:Chapitre 1")
    assert err1 is None
    assert addr1 is not None
    assert addr1.scope == RegionScope.HEADING
    assert addr1.value == "Chapitre 1"

    addr2, err2 = validate_canonical_region_address("node:Introduction")
    assert err2 is None
    assert addr2 is not None
    assert addr2.scope == RegionScope.NODE
    assert addr2.value == "Introduction"

    addr3, err3 = validate_canonical_region_address("page:5")
    assert err3 is None
    assert addr3 is not None
    assert addr3.scope == RegionScope.PAGE
    assert addr3.value == "5"

    # 2. Formats invalides (rejets stricts)
    # Sans préfixe canonique
    addr_err, err = validate_canonical_region_address("Chapitre 1 nu")
    assert addr_err is None
    assert err is not None
    assert "préfixe canonique" in err

    # Préfixe inconnu
    addr_err, err = validate_canonical_region_address("section:Cardiologie")
    assert addr_err is None
    assert err is not None

    # Page non numérique ou négative/zéro
    addr_err, err = validate_canonical_region_address("page:zero")
    assert addr_err is None
    assert err is not None

    addr_err, err = validate_canonical_region_address("page:0")
    assert addr_err is None
    assert err is not None

    # Valeur vide
    addr_err, err = validate_canonical_region_address("heading:")
    assert addr_err is None
    assert err is not None

    addr_err, err = validate_canonical_region_address("")
    assert addr_err is None
    assert err is not None


def test_exclude_document_region_success_and_non_destructive(sample_document: DocumentModel) -> None:
    """Vérifie l'exclusion non destructive d'une région et la préservation intégrale des fragments en base."""
    mutations_captured: list[MCPDataMutatedEvent] = []

    def _on_event(evt: MCPDataMutatedEvent) -> None:
        mutations_captured.append(evt)

    event_bus.subscribe(MCPDataMutatedEvent, _on_event)
    try:
        # Nombre de chunks initiaux
        initial_chunk_count = DocumentChunkModel.select().where(DocumentChunkModel.document == sample_document).count()
        assert initial_chunk_count == 4

        # Exclusion de la section "Annexes et Errata"
        res_json = MCPToolRegistry.exclude_document_region(
            document_id=sample_document.id,
            region_address="heading:Annexes et Errata",
            reason="Sections parasites non examinables",
        )
        data = json.loads(res_json)
        assert data["status"] == "success"
        assert data["document_id"] == sample_document.id
        assert data["region_address"] == "heading:Annexes et Errata"

        # Vérification en base sur le DocumentModel
        refreshed_doc = DocumentModel.get_by_id(sample_document.id)
        excluded = parse_region_addresses(refreshed_doc.excluded_headings)
        assert any(addr.render() == "heading:Annexes et Errata" for addr in excluded)

        # Règle d'or ADR 0010 : NON-DESTRUCTIVITÉ DES FRAGMENTS
        # Les 4 chunks sont toujours présents en base physique SQLite
        current_chunk_count = DocumentChunkModel.select().where(DocumentChunkModel.document == sample_document).count()
        assert current_chunk_count == initial_chunk_count

        # Vérification de l'événement émis
        assert len(mutations_captured) == 1
        evt = mutations_captured[0]
        assert evt.domain == "docs"
        assert evt.mutation_type == "exclude_document_region"
        assert evt.target_id == sample_document.id
    finally:
        event_bus.unsubscribe(MCPDataMutatedEvent, _on_event)


def test_exclude_document_region_validation_errors(sample_document: DocumentModel) -> None:
    """Vérifie le rejet des adresses invalides et des identifiants inconnus."""
    # Document inexistant
    res_err1 = MCPToolRegistry.exclude_document_region(document_id=99999, region_address="heading:Test")
    data1 = json.loads(res_err1)
    assert data1["status"] == "error"
    assert "99999" in data1["message"]

    # Adresse non canonique
    res_err2 = MCPToolRegistry.exclude_document_region(document_id=sample_document.id, region_address="Titre sans prefixe")
    data2 = json.loads(res_err2)
    assert data2["status"] == "error"
    assert "canonique" in data2["message"]


def test_neutralize_document_region_lifecycle(sample_document: DocumentModel) -> None:
    """Vérifie la neutralisation d'une région (retrait du dénominateur de couverture) et son annulation."""
    mutations_captured: list[MCPDataMutatedEvent] = []

    def _on_event(evt: MCPDataMutatedEvent) -> None:
        mutations_captured.append(evt)

    event_bus.subscribe(MCPDataMutatedEvent, _on_event)
    try:
        # 1. Neutraliser
        res_json = MCPToolRegistry.neutralize_document_region(
            document_id=sample_document.id,
            region_address="node:Chapitre 1 : Cardiologie Générale",
            neutralized=True,
        )
        data = json.loads(res_json)
        assert data["status"] == "success"
        assert data["neutralized"] is True

        refreshed_doc = DocumentModel.get_by_id(sample_document.id)
        neutralized = parse_region_addresses(refreshed_doc.neutralized_regions)
        assert any(addr.render() == "node:Chapitre 1 : Cardiologie Générale" for addr in neutralized)

        # 2. Dé-neutraliser
        res_un = MCPToolRegistry.neutralize_document_region(
            document_id=sample_document.id,
            region_address="node:Chapitre 1 : Cardiologie Générale",
            neutralized=False,
        )
        data_un = json.loads(res_un)
        assert data_un["status"] == "success"
        assert data_un["neutralized"] is False

        refreshed_doc2 = DocumentModel.get_by_id(sample_document.id)
        neutralized2 = parse_region_addresses(refreshed_doc2.neutralized_regions)
        assert not any(addr.render() == "node:Chapitre 1 : Cardiologie Générale" for addr in neutralized2)

        # Événements reçus
        assert len(mutations_captured) == 2
        assert all(e.domain == "docs" for e in mutations_captured)
    finally:
        event_bus.unsubscribe(MCPDataMutatedEvent, _on_event)


def test_update_document_content_and_chunk_sync(sample_document: DocumentModel) -> None:
    """Vérifie la mise à jour pérenne du contenu Markdown et la synchronisation différentielle des chunks."""
    mutations_captured: list[MCPDataMutatedEvent] = []

    def _on_event(evt: MCPDataMutatedEvent) -> None:
        mutations_captured.append(evt)

    event_bus.subscribe(MCPDataMutatedEvent, _on_event)
    try:
        new_content = (
            "# Chapitre 1 : Cardiologie Générale\n\n"
            "Introduction corrigée à la physiologie cardiovasculaire humaine.\n\n"
            "## Section 1.1 : Le Myocarde\n\n"
            "Le tissu musculaire du cœur assure la contraction myocardique automatique.\n\n"
            "## Section 1.3 : La Vascularisation Coronaire\n\n"
            "Les artères coronaires vascularisent le myocarde.\n"
        )
        res_json = MCPToolRegistry.update_document_content(
            document_id=sample_document.id,
            content=new_content,
            reason="Ajout de la section 1.3 et correction orthographique",
        )
        data = json.loads(res_json)
        assert data["status"] == "success"
        assert data["document_id"] == sample_document.id
        assert data["chunks_created"] >= 1

        refreshed_doc = DocumentModel.get_by_id(sample_document.id)
        assert "La Vascularisation Coronaire" in refreshed_doc.content

        # Chunks mis à jour
        chunks = list(DocumentChunkModel.select().where(DocumentChunkModel.document == sample_document))
        headings = [c.heading_path for c in chunks]
        assert any(h and "Section 1.3" in h for h in headings)

        # Événement émis
        assert len(mutations_captured) == 1
        assert mutations_captured[0].domain == "docs"
        assert mutations_captured[0].mutation_type == "update_document_content"
    finally:
        event_bus.unsubscribe(MCPDataMutatedEvent, _on_event)


def test_update_document_content_validation(sample_document: DocumentModel) -> None:
    """Vérifie la validation des paramètres de update_document_content."""
    # Document inexistant
    res1 = MCPToolRegistry.update_document_content(document_id=99999, content="texte")
    assert json.loads(res1)["status"] == "error"

    # Contenu vide
    res2 = MCPToolRegistry.update_document_content(document_id=sample_document.id, content="   ")
    assert json.loads(res2)["status"] == "error"


def test_reindex_document_success_with_params(sample_document: DocumentModel) -> None:
    """Vérifie le recalcul des chunks et l'appel à la vectorisation avec chunk_size et overlap."""
    mutations_captured: list[MCPDataMutatedEvent] = []

    def _on_event(evt: MCPDataMutatedEvent) -> None:
        mutations_captured.append(evt)

    event_bus.subscribe(MCPDataMutatedEvent, _on_event)
    try:
        with patch("ankidraft.services.rag.vector_manager.VectorManager.index_document", return_value=True):
            res_json = MCPToolRegistry.reindex_document(
                document_id=sample_document.id,
                chunk_size=150,
                overlap=25,
            )
            data = json.loads(res_json)
            assert data["status"] == "success"
            assert data["document_id"] == sample_document.id
            assert data["chunks_count"] > 0
            assert data["chunk_size"] == 150
            assert data["overlap"] == 25

            # Événement émis
            assert len(mutations_captured) == 1
            assert mutations_captured[0].domain == "docs"
            assert mutations_captured[0].mutation_type == "reindex_document"
    finally:
        event_bus.unsubscribe(MCPDataMutatedEvent, _on_event)


def _extract_text(tool_result: Any) -> str:
    if hasattr(tool_result, "content") and tool_result.content:
        return str(tool_result.content[0].text)
    return str(tool_result)


def test_fastmcp_direct_tool_invocation(sample_document: DocumentModel) -> None:
    """Vérifie que les 4 outils sont déclarés et invocables directement via le protocole FastMCP."""

    async def _run() -> None:
        tools = await mcp.list_tools()
        tool_names = {t.name for t in tools}
        assert "exclude_document_region" in tool_names
        assert "neutralize_document_region" in tool_names
        assert "update_document_content" in tool_names
        assert "reindex_document" in tool_names
        assert "get_pdf_page_inventory" in tool_names
        assert "get_pdf_page" in tool_names

        # Appel direct exclude_document_region
        res_exclude = await mcp.call_tool(
            "exclude_document_region",
            {"document_id": sample_document.id, "region_address": "page:1", "reason": "Page de garde"},
        )
        exclude_data = json.loads(_extract_text(res_exclude))
        assert exclude_data["status"] == "success"

        # Appel direct neutralize_document_region
        res_neutral = await mcp.call_tool(
            "neutralize_document_region",
            {"document_id": sample_document.id, "region_address": "heading:Annexes et Errata", "neutralized": True},
        )
        neutral_data = json.loads(_extract_text(res_neutral))
        assert neutral_data["status"] == "success"

    asyncio.run(_run())


def test_pdf_page_inventory_and_page_read_include_empty_pages(mock_db: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf_path = tmp_path / "source.pdf"
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Texte de la première page")
    pdf.new_page()
    pdf.new_page().insert_text((72, 72), "Dernière page")
    pdf.save(pdf_path)
    pdf.close()

    media = MediaModel.create(filename="source.pdf", original_name="source.pdf", checksum="checksum", mime_type="application/pdf")
    document = DocumentModel.create(title="PDF test", content="", file_type="pdf", original_media=media, total_pages=1)
    DocumentChunkModel.create(document=document, chunk_index=0, content="Page une", page_number=1, content_hash="one")
    DocumentChunkModel.create(document=document, chunk_index=1, content="Chunk hors plage", page_number=9, content_hash="nine")
    monkeypatch.setattr("ankidraft.services.cards.media_manager.MediaManager.resolve_document_source_path", lambda _: pdf_path)

    inventory = json.loads(MCPToolRegistry.get_pdf_page_inventory(document.id, limit=2, offset=0))
    assert inventory["pagination_status"] == "available"
    assert inventory["physical_page_count"] == 3
    assert inventory["pages"] == [{"page_number": 1, "has_chunks": True}, {"page_number": 2, "has_chunks": False}]
    assert inventory["pages_with_chunks"] == 1
    assert inventory["pages_without_chunks"] == 2
    assert inventory["chunk_pages_outside_physical_range"] == [9]
    assert inventory["total_entries"] == 3
    assert inventory["has_more"] is True
    assert DocumentModel.get_by_id(document.id).total_pages == 1

    empty_page = json.loads(MCPToolRegistry.get_pdf_page(document.id, 2))
    assert empty_page["status"] == "success"
    assert empty_page["has_chunks"] is False
    assert empty_page["extracted_text"] == ""
    assert empty_page["text_available"] is False
    text_page = json.loads(MCPToolRegistry.get_pdf_page(document.id, 1))
    assert text_page["extracted_text"] == "Texte de la première page"
    assert "source.pdf" not in json.dumps(inventory)


def test_pdf_page_tools_return_structured_validation_errors(mock_db: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    markdown_document = DocumentModel.create(title="Markdown", content="Texte", file_type="md")
    pdf_path = tmp_path / "une_page.pdf"
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Page unique")
    pdf.save(pdf_path)
    pdf.close()
    media = MediaModel.create(filename="une_page.pdf", original_name="une_page.pdf", checksum="one-page-checksum", mime_type="application/pdf")
    pdf_document = DocumentModel.create(title="PDF une page", content="", file_type="pdf", original_media=media)
    monkeypatch.setattr("ankidraft.services.cards.media_manager.MediaManager.resolve_document_source_path", lambda _: pdf_path)

    assert json.loads(MCPToolRegistry.get_pdf_page_inventory(9999))["code"] == "document_not_found"
    assert json.loads(MCPToolRegistry.get_pdf_page_inventory(markdown_document.id))["code"] == "not_pdf"
    assert json.loads(MCPToolRegistry.get_pdf_page_inventory(markdown_document.id, limit=0))["code"] == "invalid_pagination"
    assert json.loads(MCPToolRegistry.get_pdf_page(9999, 1))["code"] == "document_not_found"
    assert json.loads(MCPToolRegistry.get_pdf_page(markdown_document.id, 1))["code"] == "not_pdf"
    assert json.loads(MCPToolRegistry.get_pdf_page(pdf_document.id, 0))["code"] == "invalid_page_number"
    assert json.loads(MCPToolRegistry.get_pdf_page(pdf_document.id, 2))["code"] == "page_out_of_range"


def test_pdf_inventory_distinguishes_missing_and_unreadable_originals(mock_db: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    missing = DocumentModel.create(title="PDF ancien sans original", content="", file_type="pdf", total_pages=1)
    missing_result = json.loads(MCPToolRegistry.get_pdf_page_inventory(missing.id))
    assert missing_result["pagination_status"] == "original_missing"
    assert missing_result["physical_page_count"] is None
    assert missing_result["total_entries"] == 0
    assert DocumentModel.get_by_id(missing.id).total_pages == 1

    recorded = DocumentModel.create(title="PDF archivé sans original", content="", file_type="pdf", total_pages=3)
    recorded_result = json.loads(MCPToolRegistry.get_pdf_page_inventory(recorded.id, limit=2))
    assert recorded_result["pagination_status"] == "original_missing"
    assert recorded_result["physical_page_count"] == 3
    assert recorded_result["pages"] == [{"page_number": 1, "has_chunks": False}, {"page_number": 2, "has_chunks": False}]

    corrupt_path = tmp_path / "corrompu.pdf"
    corrupt_path.write_bytes(b"not a PDF")
    media = MediaModel.create(filename="corrompu.pdf", original_name="corrompu.pdf", checksum="corrupt-checksum", mime_type="application/pdf")
    unreadable = DocumentModel.create(title="PDF illisible", content="", file_type="pdf", original_media=media)
    monkeypatch.setattr("ankidraft.services.cards.media_manager.MediaManager.resolve_document_source_path", lambda _: corrupt_path)
    unreadable_result = json.loads(MCPToolRegistry.get_pdf_page_inventory(unreadable.id))
    assert unreadable_result["pagination_status"] == "source_unreadable"
    assert unreadable_result["physical_page_count"] is None

    monkeypatch.setattr("ankidraft.services.cards.media_manager.MediaManager.resolve_document_source_path", lambda _: corrupt_path)
    monkeypatch.setattr("ankidraft.services.parsing.document_parser.DocumentParser.get_pdf_page_count", lambda _: 0)
    unknown_result = json.loads(MCPToolRegistry.get_pdf_page_inventory(unreadable.id))
    assert unknown_result["pagination_status"] == "pagination_unknown"
    assert unknown_result["physical_page_count"] is None


def test_authority_pdf_ingestion_persists_physical_page_count(mock_db: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf_path = tmp_path / "source.pdf"
    pdf = pymupdf.open()
    for page_number in range(21):
        page = pdf.new_page()
        if page_number < 20:
            page.insert_text((72, 72), f"Page {page_number + 1}")
    pdf.save(pdf_path)
    pdf.close()

    media = MediaModel.create(filename="source.pdf", original_name="source.pdf", checksum="authority-checksum", mime_type="application/pdf")
    monkeypatch.setattr(
        "ankidraft.services.profile_manager.ProfileManager.get_staging_dir",
        lambda _: tmp_path,
    )
    monkeypatch.setattr("ankidraft.services.parsing.document_parser.DocumentParser.parse_document", lambda *_: "## Page 1\n\nTexte")
    monkeypatch.setattr("ankidraft.services.cards.media_manager.MediaManager.store_document_source", lambda *_: media)
    monkeypatch.setattr("ankidraft.services.ai.mcp_tools.documents_ingestion._index_authority_document", lambda *_: "indexed")

    result = json.loads(MCPToolRegistry.ingest_authority_source(transport_mode="file_staging", locator="source.pdf"))

    assert result["status"] == "created"
    assert DocumentModel.get_by_id(result["document_id"]).total_pages == 21
    assert not pdf_path.exists()
