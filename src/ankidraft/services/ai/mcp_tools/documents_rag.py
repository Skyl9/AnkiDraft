"""Mixin du domaine MCP : documents rag."""

from __future__ import annotations

import logging
import stat
from pathlib import Path

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    DeckModel,
    DocumentChunkModel,
    DocumentModel,
    DocumentRepository,
    LLMConfigModel,
    _notify_mcp_mutation,
    json,
)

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


class DocumentsRagMixin:
    """Regroupe les opérations MCP de ce domaine."""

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

    @staticmethod
    def search_document(query: str, document_id: int) -> str:
        """Recherche des passages pertinents dans un document précis via le RAG."""
        from ankidraft.services.ai.rag_service import RAGService

        logger.info("Recherche dans le document %d avec la requête : %s", document_id, query)

        llm_config = LLMConfigModel.select().first()
        if not llm_config:
            return "Erreur : Aucun moteur IA configuré. Impossible d'effectuer la recherche vectorielle."

        try:
            rag = RAGService(llm_config)
            results = rag.search(str(document_id), query, top_k=3)

            snippets = []
            for result in results:
                content = getattr(result, "page_content", getattr(result, "text", str(result)))
                snippets.append(content)

            if not snippets:
                return "Aucun passage pertinent trouvé dans ce document pour cette requête."

            return "Passages pertinents extraits :\n\n" + "\n---\n".join(snippets)
        except Exception as error:
            logger.error("Erreur lors de la recherche RAG dans le serveur MCP : %s", error)
            return "Erreur lors de la recherche vectorielle : impossible de traiter la requête."

    @staticmethod
    def search_attached_documents(query: str, document_title: str = "", top_k: int = 4) -> str:
        """Recherche sémantique ciblée dans les documents attachés via RAGService (FAISS / Chunks)."""
        try:
            from ankidraft.services.ai.rag_service import RAGService

            doc_query = DocumentModel.select()
            if document_title:
                doc_query = doc_query.where(DocumentModel.title.contains(document_title.strip()))

            docs = list(doc_query)
            if not docs:
                return f"Aucun document trouvé pour la recherche '{document_title}'."

            llm_config = LLMConfigModel.select().first()
            if not llm_config:
                return "Erreur : Aucun modèle LLM configuré pour le RAG."

            rag = RAGService(llm_config)
            snippets = []
            for d in docs[:3]:
                results = rag.search(str(d.id), query, top_k=top_k)
                for r in results:
                    txt = getattr(r, "page_content", getattr(r, "text", str(r)))
                    snippets.append(f"📄 [{d.title}] : {txt}")

            if not snippets:
                return "Aucun passage pertinent trouvé dans les documents pour cette requête."

            return "Extrait documentaire RAG :\n\n" + "\n---\n".join(snippets[:top_k])
        except Exception as e:
            logger.error("Erreur search_attached_documents : %s", e)
            return f"Erreur lors de la recherche documentaire : {e}"

    @staticmethod
    def search_knowledge_context(query: str, max_chunks: int = 5) -> str:
        """Interroge la bibliothèque documentaire locale via RAGService (FAISS / BM25 / RRF) et extrait les passages les plus pertinents avec citations normalisées et tags déterministes."""
        try:
            from ankidraft.services.ai.rag_service import RAGService
            from ankidraft.utils.tags import build_provenance_tags, clean_source_slug

            q_clean = query.strip()
            if not q_clean:
                return "Veuillez fournir une requête de recherche textuelle non vide."

            docs = list(DocumentModel.select())
            if not docs:
                return "Aucun document n'est actuellement indexé dans la bibliothèque locale."

            llm_config = LLMConfigModel.select().first()
            rag = RAGService(llm_config=llm_config)

            all_candidates: list[dict[str, Any]] = []
            for d in docs:
                try:
                    results = rag.search(doc_id=d.id, query=q_clean, top_k=max_chunks)
                except Exception as e:
                    logger.debug("Erreur rag.search sur doc %s : %s", d.id, e)
                    results = []

                for r in results:
                    if isinstance(r, dict):
                        content = str(r.get("content") or r.get("page_content") or "").strip()
                        p_num = r.get("page_number")
                        h_path = str(r.get("heading_path") or "").strip()
                        score = float(r.get("score") or r.get("rrf_score") or r.get("dense_score") or 0.0)
                        c_id = r.get("chunk_id")
                    else:
                        content = str(getattr(r, "page_content", getattr(r, "text", str(r)))).strip()
                        p_num = getattr(r, "page_number", None)
                        h_path = str(getattr(r, "heading_path", "")).strip()
                        score = float(getattr(r, "score", 0.0))
                        c_id = getattr(r, "chunk_id", None)

                    if not content:
                        continue

                    sec_slug = None
                    if h_path:
                        leaf = h_path.split(">")[-1].strip()
                        sec_slug = clean_source_slug(leaf)

                    all_candidates.append(
                        {
                            "doc_id": d.id,
                            "doc_title": d.title,
                            "page_number": p_num,
                            "heading_path": h_path,
                            "section_slug": sec_slug,
                            "chunk_id": c_id,
                            "score": score,
                            "content": content,
                        }
                    )

            if not all_candidates:
                return f"Aucun passage pertinent trouvé dans la bibliothèque locale pour la requête '{query}'."

            # Tri par score de pertinence décroissant
            all_candidates.sort(key=lambda x: x["score"], reverse=True)
            top_chunks = all_candidates[: max(1, max_chunks)]

            formatted_lines: list[str] = []
            json_data: list[dict[str, Any]] = []

            for c in top_chunks:
                parts = [f"Source: {c['doc_title']}"]
                p_val = c["page_number"]
                p_int = None
                if p_val is not None:
                    try:
                        p_int = int(p_val)
                        if p_int > 0:
                            parts.append(f"p.{p_int}")
                    except (ValueError, TypeError):
                        pass

                if c["section_slug"]:
                    parts.append(str(c["section_slug"]))
                citation = f"[{' | '.join(parts)}]"

                # Tags *suggérés* au consultant, jamais écrits en base : la page n'est
                # proposée que si elle est connue, et l'identité du fragment reste la
                # section (l'identifiant de fragment n'est pas exportable, cf. Q7-C).
                prov_tags = build_provenance_tags(
                    doc_id=c["doc_id"],
                    doc_title=c["doc_title"],
                    page_number=p_int,
                    section_name=c["section_slug"],
                )

                formatted_lines.append(f"### {citation}\n> {c['content']}\n*(Métadonnées : doc_id={c['doc_id']} | score={c['score']:.3f} | tags_suggérés={' '.join(prov_tags)})*")

                json_data.append(
                    {
                        "doc_id": c["doc_id"],
                        "doc_title": c["doc_title"],
                        "page_number": c["page_number"],
                        "section_slug": c["section_slug"],
                        "similarity_score": round(c["score"], 4),
                        "citation": citation,
                        "suggested_tags": prov_tags,
                        "text": c["content"],
                    }
                )

            return (
                f"📚 Contexte Documentaire RAG ({len(top_chunks)} fragments extraits pour '{query}') :\n\n"
                + "\n\n".join(formatted_lines)
                + "\n\n### FRAGMENTS STRUCTURÉS (JSON) :\n"
                + json.dumps(json_data, ensure_ascii=False, indent=2)
                + (
                    "\n\n💡 Consigne Consultant : Cite systématiquement la source correspondante et "
                    "intègre les tags de traçabilité suggérés (ex: `source:SLUG`, `section:SLUG`, `page:NUM`) dans toute proposition de carte."
                )
            )
        except Exception as e:
            logger.error("Erreur search_knowledge_context : %s", e)
            return f"Erreur lors de la recherche dans le contexte documentaire : {e}"

    @staticmethod
    def analyze_coverage_gaps(deck_name: str, document_title: str = "") -> str:
        """Analyse de couverture (Smart Coverage) : compare les cartes d'un paquet avec un document source pour lister les lacunes."""
        try:
            deck = DeckModel.get_or_none(DeckModel.name == deck_name.strip())
            if not deck:
                return f"Erreur : Paquet '{deck_name}' introuvable."

            doc_query = DocumentModel.select()
            if document_title:
                doc_query = doc_query.where(DocumentModel.title.contains(document_title.strip()))
            doc = doc_query.first()
            if not doc:
                return "Erreur : Document source introuvable pour l'analyse de couverture."

            doc_repo = DocumentRepository()
            stats = doc_repo.get_coverage_stats(doc.id)

            units_label = "pages" if stats.get("unit_type") == "pages" else "sections"
            covered = stats.get("covered_units", 0)
            total = stats.get("total_units", 0)
            orphans = doc_repo.normalize_orphan_units(stats)[:6]

            if orphans:
                formatted = [f"  • {o.get('label', o.get('kind', str(o)))[:110]}..." for o in orphans]
                gaps_block = "\n".join(formatted)
            else:
                gaps_block = "  ✅ Le paquet semble couvrir exhaustivement les concepts du document."

            return (
                f"📊 Rapport de Couverture Smart Coverage :\n"
                f"- Paquet : '{deck.name}'\n"
                f"- Document source : '{doc.title}'\n"
                f"- Couverture : {stats.get('coverage_pct', 0.0)}% ({covered}/{total} {units_label})\n"
                f"- Cartes liées : {stats.get('total_cards', 0)}\n"
                f"- Lacunes identifiées :\n{gaps_block}"
            )
        except Exception as e:
            logger.error("Erreur analyze_coverage_gaps : %s", e)
            return f"Erreur analyse de couverture : {e}"

    @staticmethod
    def exclude_document_region(
        document_id: int,
        region_address: str,
        reason: str = "",
    ) -> str:
        """Écarte une région du document (titre, fil d'Ariane ou page) du dénominateur de couverture et du RAG sans destruction physique (ADR 0010)."""
        import json

        from ankidraft.database.models import DocumentModel
        from ankidraft.repositories.document_repository import DocumentRepository
        from ankidraft.utils.region_address import validate_canonical_region_address

        try:
            doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
            if not doc:
                return json.dumps(
                    {"status": "error", "message": f"Aucun document trouvé avec l'identifiant #{document_id}."},
                    ensure_ascii=False,
                    indent=2,
                )

            addr, err = validate_canonical_region_address(region_address)
            if err or addr is None:
                return json.dumps(
                    {"status": "error", "message": err or "Adresse de région invalide."},
                    ensure_ascii=False,
                    indent=2,
                )

            repo = DocumentRepository()
            success = repo.set_region_excluded(document_id, addr, True)
            if not success:
                return json.dumps(
                    {"status": "error", "message": f"Échec de l'application de l'exclusion pour le document #{document_id}."},
                    ensure_ascii=False,
                    indent=2,
                )

            # Notification MCP
            try:
                _notify_mcp_mutation(
                    {
                        "type": "exclude_document_region",
                        "domain": "docs",
                        "target_id": document_id,
                        "document_id": document_id,
                        "document_title": doc.title,
                        "region_address": addr.render(),
                        "reason": reason,
                    }
                )
            except Exception as e:
                logger.debug("Notification MCP exclude_document_region ignorée : %s", e)

            return json.dumps(
                {
                    "status": "success",
                    "message": f"Région '{addr.render()}' écartée avec succès pour le document '{doc.title}'.",
                    "document_id": document_id,
                    "document_title": doc.title,
                    "region_address": addr.render(),
                    "action": "excluded",
                    "reason": reason,
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur exclude_document_region : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de l'exclusion de la région : {e}"}, ensure_ascii=False, indent=2)

    @staticmethod
    def neutralize_document_region(
        document_id: int,
        region_address: str,
        neutralized: bool = True,
    ) -> str:
        """Neutralise une région pour la retirer du dénominateur de couverture sans l'écarter du document ni des générations (ADR 0010)."""
        import json

        from ankidraft.database.models import DocumentModel
        from ankidraft.repositories.document_repository import DocumentRepository
        from ankidraft.utils.region_address import validate_canonical_region_address

        try:
            doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
            if not doc:
                return json.dumps(
                    {"status": "error", "message": f"Aucun document trouvé avec l'identifiant #{document_id}."},
                    ensure_ascii=False,
                    indent=2,
                )

            addr, err = validate_canonical_region_address(region_address)
            if err or addr is None:
                return json.dumps(
                    {"status": "error", "message": err or "Adresse de région invalide."},
                    ensure_ascii=False,
                    indent=2,
                )

            repo = DocumentRepository()
            success = repo.set_region_neutralized(document_id, addr, neutralized)
            if not success:
                return json.dumps(
                    {"status": "error", "message": f"Échec de la neutralisation pour le document #{document_id}."},
                    ensure_ascii=False,
                    indent=2,
                )

            # Notification MCP
            try:
                _notify_mcp_mutation(
                    {
                        "type": "neutralize_document_region",
                        "domain": "docs",
                        "target_id": document_id,
                        "document_id": document_id,
                        "document_title": doc.title,
                        "region_address": addr.render(),
                        "neutralized": neutralized,
                    }
                )
            except Exception as e:
                logger.debug("Notification MCP neutralize_document_region ignorée : %s", e)

            action_desc = "neutralisée" if neutralized else "réintégrée au dénominateur"
            return json.dumps(
                {
                    "status": "success",
                    "message": f"Région '{addr.render()}' {action_desc} avec succès pour le document '{doc.title}'.",
                    "document_id": document_id,
                    "document_title": doc.title,
                    "region_address": addr.render(),
                    "neutralized": neutralized,
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur neutralize_document_region : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la neutralisation de la région : {e}"}, ensure_ascii=False, indent=2)

    @staticmethod
    def update_document_content(
        document_id: int,
        content: str,
        reason: str = "",
    ) -> str:
        """Pérennise en base le contenu Markdown mis à jour d'un document existant et resynchronise différentiellement ses fragments (ADR 0010, ADR 0043)."""
        import json

        from ankidraft.database.models import DocumentModel
        from ankidraft.repositories.document_repository import DocumentRepository
        from ankidraft.services.parsing.chunking_service import ChunkingService

        try:
            doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
            if not doc:
                return json.dumps(
                    {"status": "error", "message": f"Aucun document trouvé avec l'identifiant #{document_id}."},
                    ensure_ascii=False,
                    indent=2,
                )

            if not content or not content.strip():
                return json.dumps(
                    {"status": "error", "message": "Le contenu du document ne peut pas être vide."},
                    ensure_ascii=False,
                    indent=2,
                )

            repo = DocumentRepository()
            with repo.atomic():
                doc.content = content
                doc.save()

            # Alignement différentiel des fragments pour préserver les rattachements de cartes de couverture existantes
            strategy = ChunkingService.preferred_strategy(doc.file_type)
            extracted = ChunkingService.extract_chunks(
                content,
                file_type=doc.file_type,
                strategy=strategy,
                declared_addresses=DocumentRepository.get_neutralized_regions(doc),
            )
            chunk_report = repo.sync_extracted_chunks(doc, extracted) if extracted else None

            # Notification MCP
            try:
                _notify_mcp_mutation(
                    {
                        "type": "update_document_content",
                        "domain": "docs",
                        "target_id": document_id,
                        "document_id": document_id,
                        "document_title": doc.title,
                        "reason": reason,
                        "chunks_preserved": chunk_report.preserved if chunk_report else 0,
                        "chunks_created": chunk_report.created if chunk_report else 0,
                        "chunks_deleted": chunk_report.deleted if chunk_report else 0,
                    }
                )
            except Exception as e:
                logger.debug("Notification MCP update_document_content ignorée : %s", e)

            return json.dumps(
                {
                    "status": "success",
                    "message": f"Contenu du document '{doc.title}' mis à jour avec succès.",
                    "document_id": document_id,
                    "document_title": doc.title,
                    "content_length": len(content),
                    "chunks_preserved": chunk_report.preserved if chunk_report else 0,
                    "chunks_created": chunk_report.created if chunk_report else 0,
                    "chunks_deleted": chunk_report.deleted if chunk_report else 0,
                    "reason": reason,
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur update_document_content : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la mise à jour du contenu du document : {e}"}, ensure_ascii=False, indent=2)

    @staticmethod
    def reindex_document(
        document_id: int,
        chunk_size: int = 500,
        overlap: int = 50,
    ) -> str:
        """Re-découpe un document selon chunk_size et overlap et reconstruit son index vectoriel FAISS et BM25 (ADR 0043)."""
        import json

        from ankidraft.database.models import DocumentChunkModel, DocumentModel
        from ankidraft.services.reindex_service import REINDEX_EMPTY, REINDEX_OK
        from ankidraft.services.reindex_service import reindex_document as run_reindex

        try:
            doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
            if not doc:
                return json.dumps(
                    {"status": "error", "message": f"Aucun document trouvé avec l'identifiant #{document_id}."},
                    ensure_ascii=False,
                    indent=2,
                )

            valid_chunk_size = max(50, int(chunk_size))
            valid_overlap = max(0, min(int(overlap), valid_chunk_size // 2))

            status = run_reindex(
                document_id=document_id,
                chunk_size=valid_chunk_size,
                overlap=valid_overlap,
            )

            if status == REINDEX_OK:
                chunks_count = DocumentChunkModel.select().where(DocumentChunkModel.document == doc).count()

                # Notification MCP
                try:
                    _notify_mcp_mutation(
                        {
                            "type": "reindex_document",
                            "domain": "docs",
                            "target_id": document_id,
                            "document_id": document_id,
                            "document_title": doc.title,
                            "chunks_count": chunks_count,
                            "chunk_size": valid_chunk_size,
                            "overlap": valid_overlap,
                        }
                    )
                except Exception as e:
                    logger.debug("Notification MCP reindex_document ignorée : %s", e)

                return json.dumps(
                    {
                        "status": "success",
                        "message": f"Document '{doc.title}' réindexé avec succès.",
                        "document_id": document_id,
                        "document_title": doc.title,
                        "chunks_count": chunks_count,
                        "chunk_size": valid_chunk_size,
                        "overlap": valid_overlap,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            elif status == REINDEX_EMPTY:
                return json.dumps(
                    {
                        "status": "empty",
                        "message": f"Le document '{doc.title}' est vide ou ne contient aucune matière indexable.",
                        "document_id": document_id,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            else:
                return json.dumps(
                    {
                        "status": "error",
                        "message": f"Échec de la réindexation du document '{doc.title}'.",
                        "document_id": document_id,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception as e:
            logger.error("Erreur reindex_document : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la réindexation du document : {e}"}, ensure_ascii=False, indent=2)

    @classmethod
    def diagnose_domain_knowledge_gaps(
        cls,
        subject: str,
        target_deck: str = "",
        reference_document_id: int | None = None,
        blueprint_json: str = "",
        include_suspended: bool = False,
    ) -> str:
        """Diagnostique les lacunes de connaissances sur un domaine à l'échelle de toute la collection."""
        from ankidraft.services.rag.domain_gap_detector import diagnose_domain_knowledge_gaps as _diagnose

        return _diagnose(
            subject=subject,
            target_deck=target_deck,
            reference_document_id=reference_document_id,
            blueprint_json=blueprint_json,
            include_suspended=include_suspended,
        )
