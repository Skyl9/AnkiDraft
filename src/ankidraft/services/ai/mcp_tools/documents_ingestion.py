"""Mixin du domaine MCP : documents ingestion."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    DocumentModel,
    MediaModel,
    _notify_mcp_mutation,
    json,
    robust_json_loads,
)

logger = logging.getLogger(__name__)


def _validate_authority_metadata(raw_metadata: str) -> tuple[dict[str, Any], float | None, str | None, str | None]:
    metadata = robust_json_loads(raw_metadata)
    if not isinstance(metadata, dict):
        metadata = {}
    score = metadata.get("authority_score")
    if score is not None:
        try:
            score = float(score)
            if not 0.0 <= score <= 100.0:
                return metadata, None, None, "authority_score doit être entre 0.0 et 100.0"
        except (ValueError, TypeError):
            return metadata, None, None, "authority_score invalide : doit être un nombre"
    authority_type = metadata.get("authority_type")
    if authority_type is not None and not isinstance(authority_type, str):
        return metadata, score, None, "authority_type doit être une chaîne de caractères"
    return metadata, score, authority_type, None


def _extract_authority_source(mode: str, locator: str, title: str, inline_content: str) -> tuple[str, str | None, str, MediaModel | None, str, int | None] | str:
    if mode == "url":
        return _extract_authority_url(locator, title)
    if mode == "file_staging":
        return _extract_authority_staged_file(locator, title)
    return _extract_authority_inline(inline_content, title)


def _extract_authority_url(locator: str, title: str) -> tuple[str, str, str, MediaModel | None, str, None] | str:
    from ankidraft.services.parsing.web_importer import WebImporter, WebImportRequest

    if not locator:
        return _authority_error("Mode 'url' : le paramètre 'locator' (URL) est requis")
    source_url = locator.strip()
    result = WebImporter().analyze_url(WebImportRequest(url=source_url, timeout=30.0))
    return result.content, source_url, "web", None, title.strip() or result.title or "Source d'Autorité Web", None


def _extract_authority_staged_file(locator: str, title: str) -> tuple[str, None, str, MediaModel | None, str, int | None] | str:
    from pathlib import Path

    from ankidraft.services.parsing.document_parser import DocumentParser
    from ankidraft.services.profile_manager import ProfileManager

    if not locator:
        return _authority_error("Mode 'file_staging' : le paramètre 'locator' (chemin relatif dans staging/) est requis")
    staging_dir = ProfileManager().get_staging_dir()
    file_path = Path(locator)
    if file_path.is_absolute() or locator.strip().startswith(("/", "\\")):
        return _authority_error("Chemin absolu refusé : le fichier doit être relatif au dossier staging/ du profil")
    candidate_path = staging_dir / file_path
    try:
        resolved_path = candidate_path.resolve()
        staging_resolved = staging_dir.resolve()
        if not resolved_path.is_relative_to(staging_resolved):
            return _authority_error("Tentative de traversée de répertoire (Path Traversal) détectée")
    except ValueError:
        return _authority_error("Chemin invalide : impossible de résoudre relativement au staging")
    current_path = candidate_path
    while current_path != staging_dir and current_path != current_path.parent:
        if current_path.is_symlink():
            return _authority_error("Liens symboliques interdits dans le dossier de staging")
        current_path = current_path.parent
    if not resolved_path.exists():
        return _authority_error(f"Fichier introuvable dans le staging : {locator}")
    deduced_title = title.strip() or resolved_path.stem or "Source d'Autorité Fichier"
    file_type = resolved_path.suffix.lower().lstrip(".") or "md"
    content = DocumentParser().parse_document(resolved_path)
    original_media = None
    total_pages = None
    if file_type == "pdf":
        from ankidraft.services.cards.media_manager import MediaManager

        try:
            total_pages = DocumentParser.get_pdf_page_count(resolved_path)
            if total_pages < 1:
                total_pages = 0
        except Exception as error:
            logger.warning("Pagination physique inconnue pour le PDF '%s' : %s", deduced_title, error)
            total_pages = 0
        original_media = MediaManager().store_document_source(str(resolved_path))
    try:
        resolved_path.unlink()
        logger.info("Fichier staging nettoyé : %s", resolved_path)
    except OSError as error:
        logger.warning("Impossible de supprimer le fichier staging %s : %s", resolved_path, error)
    return content, None, file_type, original_media, deduced_title, total_pages


def _extract_authority_inline(content: str, title: str) -> tuple[str, None, str, None, str, None] | str:
    if not content:
        return _authority_error("Mode 'inline_markdown' : le paramètre 'inline_content' est requis")
    if len(content) > 32000:
        return json.dumps(
            {"status": "payload_too_large", "message": f"Contenu trop volumineux ({len(content)} caractères). Maximum : 32 000 caractères. Utilisez le mode 'file_staging' pour les documents lourds."},
            ensure_ascii=False,
        )
    deduced_title = title.strip()
    if not deduced_title:
        deduced_title = next((line[2:].strip() for line in content.splitlines() if line.startswith("# ")), "Source d'Autorité Markdown")
    return content, None, "md", None, deduced_title, None


def _authority_error(message: str) -> str:
    return json.dumps({"status": "error", "message": message}, ensure_ascii=False)


def _persist_authority_source(
    content: str,
    source_url: str | None,
    file_type: str,
    original_media: MediaModel | None,
    title: str,
    metadata: dict[str, Any],
    score: float | None,
    authority_type: str | None,
    force_update: bool,
    physical_page_count: int | None,
) -> str:
    import hashlib

    from ankidraft.repositories.document_repository import DocumentRepository
    from ankidraft.services.reindex_service import reindex_document

    repository = DocumentRepository()
    total_pages = physical_page_count if file_type == "pdf" else None
    if file_type == "pdf" and total_pages is None:
        total_pages = 0
    final_title = repository._unique_title(title, source_url)
    normalized_content = content.strip()
    source_sha256 = hashlib.sha256(normalized_content.encode("utf-8")).hexdigest()
    existing = repository.get_document_by_source_url(source_url) if source_url else None
    if not existing:
        try:
            existing = DocumentModel.select().where(DocumentModel.source_sha256 == source_sha256).order_by(DocumentModel.created_at.desc()).first()
        except Exception:
            pass
    if existing and not force_update:
        return json.dumps(
            {
                "status": "already_exists",
                "document_id": existing.id,
                "title": existing.title,
                "message": "Document déjà existant (source_url ou source_sha256 identique). Utilisez force_update=true pour mettre à jour.",
            },
            ensure_ascii=False,
            indent=2,
        )
    document = repository.save_imported_document(
        title=final_title,
        content=content,
        file_type=file_type,
        source_url=source_url,
        doc_id_to_update=existing.id if existing and force_update else None,
        original_media=original_media,
        total_pages=total_pages,
    )
    document.authority_score = score
    document.authority_type = authority_type
    document.authority_certificate = json.dumps(metadata, ensure_ascii=False)
    document.source_sha256 = source_sha256
    document.save()
    index_status = _index_authority_document(document.id, reindex_document)
    _notify_mcp_mutation({"type": "document_create", "domain": "docs", "document_id": document.id, "document_title": document.title, "source_sha256": source_sha256})
    status = "updated" if existing and force_update else "created"
    return json.dumps(
        {
            "status": status,
            "document_id": document.id,
            "title": document.title,
            "authority_score": score,
            "authority_type": authority_type,
            "source_sha256": source_sha256,
            "index_status": index_status,
            "content_length": len(content),
            "message": f"Source d'autorité '{document.title}' {status} avec succès (indexation : {index_status}).",
        },
        ensure_ascii=False,
        indent=2,
    )


def _index_authority_document(document_id: int, reindex: Any) -> str:
    try:
        result = reindex(document_id)
        if result == "ok":
            return "indexed"
        logger.warning("Indexation RAG échouée pour doc %d : %s", document_id, result)
    except Exception as error:
        logger.warning("Indexation RAG indisponible pour doc %d : %s", document_id, error)
    return "imported_unindexed"


class DocumentsIngestionMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def format_markdown_document(
        document_id: int = 0,
        content: str = "",
        dehyphenate_ocr: bool = True,
        normalize_katex: bool = True,
        align_tables: bool = True,
        normalize_headings: bool = True,
        clean_whitespace: bool = True,
    ) -> str:
        """Nettoie, normalise et formate un document Markdown ou une chaîne brute."""
        from ankidraft.services.markdown.formatter import MarkdownFormatter
        from ankidraft.services.markdown.models import FormatOptions

        try:
            target_text = content
            doc_title = "Texte brut"
            if document_id > 0:
                doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
                if not doc:
                    return f"Erreur : Aucun document trouvé avec l'identifiant #{document_id}."
                target_text = target_text or (doc.content if hasattr(doc, "content") else "")
                doc_title = getattr(doc, "title", f"Document #{document_id}")

            if not target_text.strip():
                return "Erreur : Le contenu à formater est vide."

            options = FormatOptions(
                dehyphenate_ocr=dehyphenate_ocr,
                normalize_katex=normalize_katex,
                align_tables=align_tables,
                normalize_headings=normalize_headings,
                clean_whitespace=clean_whitespace,
            )
            result = MarkdownFormatter.format(target_text, options)
            changes = "\n".join(f"  • {c}" for c in result.changes_summary) if result.changes_summary else "  (Aucun changement nécessaire)"

            return (
                f"🪄 Formatage Markdown achevé pour '{doc_title}' :\n"
                f"- Modifié : {'Oui' if result.changed else 'Non'}\n"
                f"- Résumé des optimisations :\n{changes}\n\n"
                f"--- Contenu Formaté ---\n{result.formatted_text}"
            )
        except Exception as e:
            logger.error("Erreur format_markdown_document : %s", e)
            return f"Erreur lors du formatage Markdown : {e}"

    @staticmethod
    def get_document_outline(document_id: int = 0, content: str = "") -> str:
        """Extrait l'arborescence hiérarchique des titres (Outline) d'un document."""
        from ankidraft.services.markdown.structurer import MarkdownStructurer

        try:
            target_text = content
            doc_title = "Document"
            if document_id > 0:
                doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
                if not doc:
                    return f"Erreur : Aucun document trouvé avec l'identifiant #{document_id}."
                target_text = target_text or (doc.content if hasattr(doc, "content") else "")
                doc_title = getattr(doc, "title", f"Document #{document_id}")

            if not target_text.strip():
                return "Erreur : Le document est vide."

            # Le sommaire est exclu : le plan proposé au consultant ReAct décrit le
            # contenu réel du document, pas ses entrées d'index.
            outline = MarkdownStructurer.get_outline(target_text)
            if not outline:
                return f"Le document '{doc_title}' ne contient aucun titre Markdown structuré."

            lines = [f"📑 Plan et Structure de '{doc_title}' ({len(outline)} titres) :"]
            for item in outline:
                indent = "  " * (item.level - 1)
                lines.append(f"{indent}• [Ligne {item.line_number}] H{item.level}: {item.title} (ancre: #{item.slug})")

            return "\n".join(lines)
        except Exception as e:
            logger.error("Erreur get_document_outline : %s", e)
            return f"Erreur lors de l'extraction de la structure : {e}"

    @staticmethod
    def structure_document_sections(document_id: int = 0, content: str = "", max_tokens: int = 800) -> str:
        """Découpe un document en sections sémantiques cohérentes avec leurs fils d'Ariane."""

        from ankidraft.services.markdown.structurer import MarkdownStructurer

        try:
            target_text = content
            doc_title = "Document"
            if document_id > 0:
                doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
                if not doc:
                    return f"Erreur : Aucun document trouvé avec l'identifiant #{document_id}."
                target_text = target_text or (doc.content if hasattr(doc, "content") else "")
                doc_title = getattr(doc, "title", f"Document #{document_id}")

            if not target_text.strip():
                return "Erreur : Le document est vide."

            sections = MarkdownStructurer.extract_sections(target_text, max_tokens=max_tokens)
            sections_data = [sec.to_dict() for sec in sections]

            return f"📐 Découpage sémantique de '{doc_title}' ({len(sections)} sections générées) :\n{json.dumps(sections_data, ensure_ascii=False, indent=2)}"
        except Exception as e:
            logger.error("Erreur structure_document_sections : %s", e)
            return f"Erreur lors du découpage du document : {e}"

    @staticmethod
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
        """Restructure et synthétise une retranscription (YouTube, cours) ou un texte brut en Markdown pédagogique structuré."""
        from ankidraft.services.markdown.ai_structurer import (
            AIDocumentStructurer,
            StructuringOptions,
            StructuringProfile,
        )

        try:
            target_text = content
            doc_title = "Document"
            if document_id > 0:
                doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
                if not doc:
                    return f"Erreur : Aucun document trouvé avec l'identifiant #{document_id}."
                target_text = target_text or (doc.content if hasattr(doc, "content") else "")
                doc_title = getattr(doc, "title", f"Document #{document_id}")

            if not target_text.strip():
                return "Erreur : Le document ou texte à structurer est vide."

            try:
                prof_enum = StructuringProfile(profile.lower().strip())
            except ValueError:
                prof_enum = StructuringProfile.DIDACTIC

            options = StructuringOptions(
                profile=prof_enum,
                preserve_timestamps=preserve_timestamps,
                normalize_katex=normalize_latex,
                include_executive_summary=add_summary,
                include_key_takeaways=add_key_takeaways,
                language=target_language,
            )

            structured_text = AIDocumentStructurer.structure_document(
                content=target_text,
                options=options,
            )

            return f"🤖 Document restructuré par IA avec succès pour '{doc_title}' (profil: {prof_enum.value}) :\n\n--- Contenu Structuré ---\n{structured_text}"
        except Exception as e:
            logger.error("Erreur structure_transcript_for_ai : %s", e)
            return f"Erreur lors de la restructuration IA du document : {e}"

    @classmethod
    def ingest_authority_source(
        cls,
        transport_mode: str,
        locator: str = "",
        title: str = "",
        inline_content: str = "",
        authority_metadata_json: str = "{}",
        force_update: bool = False,
    ) -> str:
        """Importe une source documentaire de référence avec certification d'autorité.

        Modes de transport :
        - url : téléchargement via WebImporter avec contrôle anti-SSRF complet
        - file_staging : fichier lourd déposé dans le staging du profil (extraction via DocumentParser)
        - inline_markdown : contenu Markdown direct (plafond 32 000 caractères)

        Args:
            transport_mode: Mode de transport ('url', 'file_staging', 'inline_markdown')
            locator: URL (mode url) ou chemin relatif dans staging/ (mode file_staging)
            title: Titre optionnel (déduit automatiquement si absent)
            inline_content: Contenu Markdown brut (mode inline_markdown)
            authority_metadata_json: Certificat d'autorité JSON (score, type, etc.)
            force_update: Si True, met à jour un document existant (idempotence par source_url ou source_sha256)

        Returns:
            JSON string avec status, document_id, title, etc.
        """
        logger.info("Ingestion autorité source : mode=%s, locator=%s", transport_mode, locator)
        if transport_mode not in ("url", "file_staging", "inline_markdown"):
            return _authority_error(f"Mode de transport invalide : {transport_mode}. Modes supportés : ('url', 'file_staging', 'inline_markdown')")
        try:
            from ankidraft.services.parsing.web_importer import WebImportError

            metadata, authority_score, authority_type, metadata_error = _validate_authority_metadata(authority_metadata_json)
            if metadata_error:
                return _authority_error(metadata_error)
            extracted = _extract_authority_source(transport_mode, locator, title, inline_content)
            if isinstance(extracted, str):
                return extracted
            content, source_url, file_type, original_media, deduced_title, physical_page_count = extracted
            return _persist_authority_source(
                content,
                source_url,
                file_type,
                original_media,
                deduced_title,
                metadata,
                authority_score,
                authority_type,
                force_update,
                physical_page_count,
            )
        except WebImportError as e:
            logger.error("Erreur import web pour '%s' : %s", locator, e)
            return json.dumps(
                {"status": "error", "message": f"Échec de l'import web : {e.message}", "category": e.category},
                ensure_ascii=False,
            )
        except FileNotFoundError as e:
            logger.error("Fichier introuvable : %s", e)
            return _authority_error(str(e))
        except ValueError as e:
            logger.error("Erreur de validation : %s", e)
            return _authority_error(str(e))
        except Exception as e:
            logger.exception("Erreur inattendue lors de l'ingestion d'autorité : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur interne : {e}"}, ensure_ascii=False)
