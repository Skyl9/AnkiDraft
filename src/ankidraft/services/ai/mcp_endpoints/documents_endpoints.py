"""Wrappers FastMCP du domaine documents, RAG et SQL."""

from mcp.server.mcpserver import MCPServer

from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry


def search_knowledge_context(query: str, max_chunks: int = 5) -> str:
    """Interroge la bibliothèque documentaire locale via RAG pour extraire des passages avec citations et tags de traçabilité."""
    return MCPToolRegistry.search_knowledge_context(query, max_chunks=max_chunks)


def search_document(query: str, document_id: int) -> str:
    """Recherche une information précise dans un document spécifique via FAISS."""
    return MCPToolRegistry.search_document(query=query, document_id=document_id)


def propose_anchor_correction(note_id: int, document_id: int, target_chunk_id: int, reason: str = "") -> str:
    """Soumet une correction d'ancrage documentaire au Garde-Fou humain."""
    return MCPToolRegistry.propose_anchor_correction(
        note_id=note_id,
        document_id=document_id,
        target_chunk_id=target_chunk_id,
        reason=reason,
    )


def get_pdf_page_inventory(document_id: int, limit: int = 100, offset: int = 0) -> str:
    """Retourne une tranche de l'inventaire physique d'un PDF et de sa couverture par fragments."""
    return MCPToolRegistry.get_pdf_page_inventory(document_id=document_id, limit=limit, offset=offset)


def get_pdf_page(document_id: int, page_number: int) -> str:
    """Retourne le texte extrait d'une page physique d'un PDF."""
    return MCPToolRegistry.get_pdf_page(document_id=document_id, page_number=page_number)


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


def get_document_outline(document_id: int = 0, content: str = "") -> str:
    """Extrait l'arborescence hiérarchique des titres (Outline) d'un document Markdown."""
    return MCPToolRegistry.get_document_outline(document_id=document_id, content=content)


def structure_document_sections(document_id: int = 0, content: str = "", max_tokens: int = 800) -> str:
    """Découpe un document Markdown en sections sémantiques enrichies avec breadcrumbs et statistiques pour le RAG."""
    return MCPToolRegistry.structure_document_sections(
        document_id=document_id,
        content=content,
        max_tokens=max_tokens,
    )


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


def query_peewee(sql_query: str, limit: int = 50, offset: int = 0) -> str:
    """Exécute une requête SQL en lecture seule sur la base de données SQLite avec pagination."""
    return MCPToolRegistry.query_peewee(sql_query, limit=limit, offset=offset)


DOCUMENTS_ENDPOINT_NAMES = (
    "propose_anchor_correction",
    "search_knowledge_context",
    "search_document",
    "get_pdf_page_inventory",
    "get_pdf_page",
    "format_markdown_document",
    "render_anki_html",
    "get_document_outline",
    "structure_document_sections",
    "structure_transcript_for_ai",
    "exclude_document_region",
    "neutralize_document_region",
    "update_document_content",
    "reindex_document",
    "diagnose_domain_knowledge_gaps",
    "ingest_authority_source",
    "query_peewee",
)
DOCUMENTS_ENDPOINTS = {name: globals()[name] for name in DOCUMENTS_ENDPOINT_NAMES}


def register_documents_endpoints(server: MCPServer) -> None:
    """Enregistre les outils documents absents de l'instance."""
    existing = {tool.name for tool in server._tool_manager.list_tools()}
    for name in DOCUMENTS_ENDPOINT_NAMES:
        if name not in existing:
            server.add_tool(DOCUMENTS_ENDPOINTS[name])
