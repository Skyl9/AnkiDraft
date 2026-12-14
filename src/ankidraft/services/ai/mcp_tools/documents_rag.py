"""Mixin du domaine MCP : documents rag."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    DeckModel,
    DocumentModel,
    DocumentRepository,
    LLMConfigModel,
    _notify_mcp_mutation,
    json,
)

logger = logging.getLogger(__name__)


def _normalise_knowledge_result(result: Any, document: DocumentModel) -> dict[str, Any] | None:
    from ankidraft.utils.tags import clean_source_slug

    if isinstance(result, dict):
        content = str(result.get("content") or result.get("page_content") or "").strip()
        page_number = result.get("page_number")
        heading_path = str(result.get("heading_path") or "").strip()
        score = float(result.get("score") or result.get("rrf_score") or result.get("dense_score") or 0.0)
        chunk_id = result.get("chunk_id")
    else:
        content = str(getattr(result, "page_content", getattr(result, "text", str(result)))).strip()
        page_number = getattr(result, "page_number", None)
        heading_path = str(getattr(result, "heading_path", "")).strip()
        score = float(getattr(result, "score", 0.0))
        chunk_id = getattr(result, "chunk_id", None)

    if not content:
        return None
    section_slug = None
    if heading_path:
        section_slug = clean_source_slug(heading_path.split(">")[-1].strip())
    return {
        "doc_id": document.id,
        "doc_title": document.title,
        "page_number": page_number,
        "heading_path": heading_path,
        "section_slug": section_slug,
        "chunk_id": chunk_id,
        "score": score,
        "content": content,
    }


def _collect_knowledge_candidates(documents: list[DocumentModel], rag: Any, query: str, max_chunks: int) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for document in documents:
        try:
            results = rag.search(doc_id=document.id, query=query, top_k=max_chunks)
        except Exception as error:
            logger.debug("Erreur rag.search sur doc %s : %s", document.id, error)
            continue
        for result in results:
            candidate = _normalise_knowledge_result(result, document)
            if candidate is not None:
                candidates.append(candidate)
    return candidates


def _format_knowledge_candidate(candidate: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    from ankidraft.utils.tags import build_provenance_tags

    parts = [f"Source: {candidate['doc_title']}"]
    page_value = candidate["page_number"]
    page_number = None
    if page_value is not None:
        try:
            page_number = int(page_value)
            if page_number > 0:
                parts.append(f"p.{page_number}")
        except (ValueError, TypeError):
            pass

    section_slug = candidate["section_slug"]
    if section_slug:
        parts.append(str(section_slug))
    citation = f"[{' | '.join(parts)}]"
    suggested_tags = build_provenance_tags(
        doc_id=candidate["doc_id"],
        doc_title=candidate["doc_title"],
        page_number=page_number,
        section_name=section_slug,
    )
    rendered = f"### {citation}\n> {candidate['content']}\n*(Métadonnées : doc_id={candidate['doc_id']} | score={candidate['score']:.3f} | tags_suggérés={' '.join(suggested_tags)})*"
    structured = {
        "doc_id": candidate["doc_id"],
        "doc_title": candidate["doc_title"],
        "page_number": candidate["page_number"],
        "section_slug": section_slug,
        "similarity_score": round(candidate["score"], 4),
        "citation": citation,
        "suggested_tags": suggested_tags,
        "text": candidate["content"],
    }
    return rendered, structured


def _format_knowledge_context(query: str, candidates: list[dict[str, Any]], max_chunks: int) -> str:
    candidates.sort(key=lambda candidate: candidate["score"], reverse=True)
    top_chunks = candidates[: max(1, max_chunks)]
    formatted = [_format_knowledge_candidate(candidate) for candidate in top_chunks]
    formatted_lines = [entry[0] for entry in formatted]
    structured_data = [entry[1] for entry in formatted]
    return (
        f"📚 Contexte Documentaire RAG ({len(top_chunks)} fragments extraits pour '{query}') :\n\n"
        + "\n\n".join(formatted_lines)
        + "\n\n### FRAGMENTS STRUCTURÉS (JSON) :\n"
        + json.dumps(structured_data, ensure_ascii=False, indent=2)
        + (
            "\n\n💡 Consigne Consultant : Cite systématiquement la source correspondante et "
            "intègre les tags de traçabilité suggérés (ex: `source:SLUG`, `section:SLUG`, `page:NUM`) dans toute proposition de carte."
        )
    )


class DocumentsRagMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def propose_anchor_correction(note_id: int, document_id: int, target_chunk_id: int, reason: str = "") -> str:
        """Soumet la correction d'une liaison documentaire au Garde-Fou MCP."""
        from ankidraft.database.models import DocumentChunkModel, NoteChunkLinkModel, NoteModel
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry
        from ankidraft.utils.tags import clean_source_slug, section_key

        note = NoteModel.get_or_none(NoteModel.id == note_id)
        document = DocumentModel.get_or_none(DocumentModel.id == document_id)
        target = DocumentChunkModel.get_or_none(DocumentChunkModel.id == target_chunk_id)
        if note is None or document is None:
            return json.dumps({"status": "error", "message": "Note ou document introuvable."}, ensure_ascii=False)
        if target is None or target.document_id != document.id:
            return json.dumps({"status": "error", "message": "La cible proposée n'appartient pas au document."}, ensure_ascii=False)
        source_slug = clean_source_slug(document.title)
        matching_documents = [item for item in DocumentModel.select() if clean_source_slug(item.title) == source_slug]
        if len(matching_documents) != 1:
            return json.dumps({"status": "conflict", "message": "L'identité durable du document est ambiguë."}, ensure_ascii=False)

        links = list(NoteChunkLinkModel.select().join(DocumentChunkModel).where(NoteChunkLinkModel.note == note, DocumentChunkModel.document == document))
        if len(links) != 1:
            return json.dumps(
                {"status": "conflict", "message": "La note doit avoir exactement une liaison existante vers ce document."},
                ensure_ascii=False,
            )
        old_chunk = links[0].chunk
        old_address = {
            "page_number": old_chunk.page_number,
            "heading_path": old_chunk.heading_path or "",
            "section_key": section_key(old_chunk.heading_path),
            "excerpt": (old_chunk.content or "")[:240],
            "is_hallucinating": links[0].is_hallucinating,
        }
        proposed_address = {
            "page_number": target.page_number,
            "heading_path": target.heading_path or "",
            "section_key": section_key(target.heading_path),
            "excerpt": (target.content or "")[:240],
        }
        if old_chunk.id == target.id:
            return json.dumps({"status": "error", "message": "La note est déjà liée à cette cible."}, ensure_ascii=False)

        payload = {
            "type": "anchor_correction",
            "note_id": note.id,
            "source_slug": source_slug,
            "document_title": document.title,
            "old_target": old_address,
            "proposed_target": proposed_address,
            "title": f"Correction d'ancrage — Note #{note.id}",
            "explanation": reason,
            "preview": {
                "document": document.title,
                "before": {**old_address, "document": document.title},
                "after": {**proposed_address, "document": document.title},
                "note_fields_unchanged": True,
            },
        }
        patch = StagedPatchRegistry.create_patch(patch_type="anchor_correction", target_id=note.id, diff_payload=payload)
        return json.dumps(
            {"status": "staged", **StagedPatchRegistry.staged_result_metadata(patch), "preview": payload["preview"]},
            ensure_ascii=False,
            indent=2,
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
        """Interroge la bibliothèque documentaire locale et produit des passages avec citations et tags déterministes."""
        try:
            from ankidraft.services.ai.rag_service import RAGService

            clean_query = query.strip()
            if not clean_query:
                return "Veuillez fournir une requête de recherche textuelle non vide."
            documents = list(DocumentModel.select())
            if not documents:
                return "Aucun document n'est actuellement indexé dans la bibliothèque locale."

            rag = RAGService(llm_config=LLMConfigModel.select().first())
            candidates = _collect_knowledge_candidates(documents, rag, clean_query, max_chunks)
            if not candidates:
                return f"Aucun passage pertinent trouvé dans la bibliothèque locale pour la requête '{query}'."
            return _format_knowledge_context(query, candidates, max_chunks)
        except Exception as error:
            logger.error("Erreur search_knowledge_context : %s", error)
            return f"Erreur lors de la recherche dans le contexte documentaire : {error}"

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
