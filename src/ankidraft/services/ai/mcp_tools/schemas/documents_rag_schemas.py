"""Schémas OpenAI MCP du domaine documents rag."""

from __future__ import annotations

from typing import Any

DOCUMENTS_RAG_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "propose_anchor_correction",
            "description": "Propose au Garde-Fou une correction de liaison entre une note et un fragment documentaire. Aucun lien ni tag ne change avant acceptation humaine.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_id": {"type": "integer", "description": "Identifiant de la note à corriger"},
                    "document_id": {"type": "integer", "description": "Identifiant du document source"},
                    "target_chunk_id": {"type": "integer", "description": "Identifiant courant du fragment cible proposé"},
                    "reason": {"type": "string", "description": "Motif de la correction"},
                },
                "required": ["note_id", "document_id", "target_chunk_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_attached_documents",
            "description": "Recherche sémantique ciblée dans les documents attachés via RAGService (FAISS).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Requête de recherche textuelle"},
                    "document_title": {"type": "string", "description": "Titre du document (optionnel)"},
                    "top_k": {"type": "integer", "description": "Nombre de passages à extraire (défaut: 4)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_coverage_gaps",
            "description": "Compare le contenu d'un paquet de cartes avec un document source pour identifier les notions non couvertes (Smart Coverage).",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom du paquet à comparer"},
                    "document_title": {"type": "string", "description": "Titre du document source"},
                },
                "required": ["deck_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "format_markdown_document",
            "description": "Nettoie, normalise et formate un document Markdown (correction des césures OCR, normalisation KaTeX, alignement des tables GFM, normalisation des titres et espaces).",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "ID du document stocké en BDD (0 pour texte brut)"},
                    "content": {"type": "string", "description": "Contenu Markdown brut à formater si document_id n'est pas spécifié"},
                    "dehyphenate_ocr": {"type": "boolean", "description": "Réparer les césures OCR de fin de ligne (défaut: true)"},
                    "normalize_katex": {"type": "boolean", "description": "Harmoniser les délimiteurs LaTeX vers $ et $$ (défaut: true)"},
                    "align_tables": {"type": "boolean", "description": "Réaligner les tableaux Markdown GFM (défaut: true)"},
                    "normalize_headings": {"type": "boolean", "description": "Normaliser les titres ATX (défaut: true)"},
                    "clean_whitespace": {"type": "boolean", "description": "Nettoyer les espaces et sauts de ligne (défaut: true)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pdf_page_inventory",
            "description": ("Inventorie les pages physiques d'un PDF du profil actif, leur présence de fragments et la pagination. Lecture seule : aucun chemin local ni fichier PDF n'est exposé."),
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "Identifiant du document PDF dans le profil actif"},
                    "limit": {"type": "integer", "description": "Nombre de pages à retourner (1 à 500, défaut: 100)"},
                    "offset": {"type": "integer", "description": "Index de la première page à retourner (défaut: 0)"},
                },
                "required": ["document_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pdf_page",
            "description": ("Retourne le texte extrait d'une page physique d'un PDF du profil actif, y compris sans fragment. Lecture seule : aucun chemin local ni binaire PDF n'est exposé."),
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "Identifiant du document PDF dans le profil actif"},
                    "page_number": {"type": "integer", "description": "Numéro physique de page à partir de 1"},
                },
                "required": ["document_id", "page_number"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_document_outline",
            "description": "Extrait l'arborescence hiérarchique des titres (Outline) d'un document Markdown avec numéros de lignes et ancres.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "ID du document stocké en BDD (0 pour texte brut)"},
                    "content": {"type": "string", "description": "Contenu Markdown brut si document_id n'est pas spécifié"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "structure_document_sections",
            "description": "Découpe un document Markdown en sections sémantiques enrichies avec breadcrumbs hiérarchiques et statistiques pour le RAG.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "ID du document stocké en BDD (0 pour texte brut)"},
                    "content": {"type": "string", "description": "Contenu Markdown brut si document_id n'est pas spécifié"},
                    "max_tokens": {"type": "integer", "description": "Nombre maximum de tokens approximatifs par section (défaut: 800)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "structure_transcript_for_ai",
            "description": (
                "Restructure et synthétise une retranscription (YouTube, cours, audio) ou un texte brut en "
                "Markdown pédagogique structuré (chapitres, timestamps [MM:SS], KaTeX, définitions, synthèse)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "ID du document stocké en BDD (0 pour texte brut)"},
                    "content": {"type": "string", "description": "Contenu brut ou retranscription à structurer si document_id n'est pas spécifié"},
                    "profile": {
                        "type": "string",
                        "enum": ["didactic", "polished_verbatim", "executive_summary"],
                        "description": "Profil de structuration souhaité (défaut: didactic)",
                    },
                    "target_language": {"type": "string", "description": "Langue cible du document (défaut: fr)"},
                    "preserve_timestamps": {"type": "boolean", "description": "Conserver les repères temporels [MM:SS] (défaut: true)"},
                    "normalize_latex": {"type": "boolean", "description": "Harmoniser les notations scientifiques en KaTeX (défaut: true)"},
                    "add_summary": {"type": "boolean", "description": "Générer un résumé exécutif en tête de document (défaut: true)"},
                    "add_key_takeaways": {"type": "boolean", "description": "Inclure les points clés à retenir (défaut: true)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render_anki_html",
            "description": (
                "Convertit une source Markdown (formules LaTeX/KaTeX préservées avec leurs "
                "délimiteurs $, $$, \\( et \\[) en HTML prêt à être injecté dans une carte Anki. "
                "Accepte du texte brut ou un document_id. Aucun sanitisateur HTML par défaut."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "Source Markdown brute à convertir (utilisée si document_id n'est pas spécifié)",
                    },
                    "document_id": {
                        "type": "integer",
                        "description": "ID du document stocké en BDD (0 pour texte brut)",
                    },
                    "wrap_mathjax": {
                        "type": "boolean",
                        "description": "Envelopper le HTML avec le bundle KaTeX local pour affichage QWebEngineView (défaut: false)",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_context",
            "description": (
                "Interroge la bibliothèque documentaire locale via RAG (FAISS / BM25) pour extraire les passages de cours pertinents avec citations normalisées et tags de traçabilité obligatoires."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Requête de recherche sémantique ou conceptuelle"},
                    "max_chunks": {"type": "integer", "description": "Nombre maximum de fragments à retourner (défaut: 5)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "exclude_document_region",
            "description": "Écarte une région du document (titre, fil d'Ariane ou page) du dénominateur de couverture et du RAG sans destruction physique (ADR 0010).",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "Identifiant du document cible"},
                    "region_address": {"type": "string", "description": "Adresse canonique ('node:...', 'heading:...', ou 'page:N')"},
                    "reason": {"type": "string", "description": "Motif de l'exclusion (optionnel)"},
                },
                "required": ["document_id", "region_address"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "neutralize_document_region",
            "description": "Neutralise une région pour la retirer du dénominateur de couverture sans l'écarter du document ni des générations (ADR 0010).",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "Identifiant du document cible"},
                    "region_address": {"type": "string", "description": "Adresse canonique ('node:...', 'heading:...', ou 'page:N')"},
                    "neutralized": {"type": "boolean", "description": "True pour neutraliser, False pour réintégrer au dénominateur (défaut: true)"},
                },
                "required": ["document_id", "region_address"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_document_content",
            "description": "Pérennise en base le contenu Markdown mis à jour d'un document existant et resynchronise différentiellement ses fragments (ADR 0010, ADR 0043).",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "Identifiant du document cible"},
                    "content": {"type": "string", "description": "Nouveau contenu Markdown complet"},
                    "reason": {"type": "string", "description": "Motif de la modification (optionnel)"},
                },
                "required": ["document_id", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reindex_document",
            "description": "Re-découpe un document selon chunk_size et overlap et reconstruit son index vectoriel FAISS et BM25 (ADR 0043).",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "Identifiant du document cible"},
                    "chunk_size": {"type": "integer", "description": "Taille maximale cible par fragment en tokens (défaut: 500)"},
                    "overlap": {"type": "integer", "description": "Recouvrement en tokens entre fragments consécutifs (défaut: 50)"},
                },
                "required": ["document_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "diagnose_domain_knowledge_gaps",
            "description": (
                "Diagnostique les lacunes de connaissances sur un domaine à l'échelle de toute la collection. "
                "Évalue concepts absents (Type 1), non-atomicité (Type 2) et manque de liant bilingue (Type 3)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Intitulé du sujet ou domaine d'étude à auditer"},
                    "target_deck": {"type": "string", "description": "Paquet principal cible (optionnel, sert à quantifier les cartes transversales repêchées)"},
                    "reference_document_id": {"type": "integer", "description": "Identifiant d'un document de référence du profil (optionnel)"},
                    "blueprint_json": {"type": "string", "description": "Cartographie conceptuelle JSON fournie par l'agent externe avec concepts et relations (optionnel)"},
                    "include_suspended": {"type": "boolean", "description": "Inclure ou non les cartes suspendues dans l'audit (défaut: false)"},
                },
                "required": ["subject"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ingest_authority_source",
            "description": (
                "Importe une source documentaire de référence (URL publique, fichier lourd "
                "en staging, ou Markdown direct) avec certification d'autorité épistémique. "
                "Supporte 3 modes de transport : 'url' (téléchargement web sécurisé "
                "anti-SSRF), 'file_staging' (fichier déposé dans le staging du profil, "
                "extraction multi-format), 'inline_markdown' (contenu direct < 32k "
                "caractères). Enregistre score d'autorité (0-100), type (RFC, ACADEMIC, "
                "etc.), certificat JSON et empreinte SHA-256 pour idempotence."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "transport_mode": {
                        "type": "string",
                        "enum": ["url", "file_staging", "inline_markdown"],
                        "description": ("Mode de transport : 'url' (téléchargement web), 'file_staging' (fichier local dans staging/), 'inline_markdown' (contenu direct)"),
                    },
                    "locator": {"type": "string", "description": "URL complète (mode url) ou chemin relatif dans staging/ (mode file_staging)"},
                    "title": {"type": "string", "description": "Titre optionnel (déduit automatiquement si absent : H1 pour markdown, titre HTML pour URL, nom de fichier pour staging)"},
                    "inline_content": {"type": "string", "description": "Contenu Markdown brut (mode inline_markdown uniquement, max 32 000 caractères)"},
                    "authority_metadata_json": {
                        "type": "string",
                        "description": ("Certificat d'autorité JSON : authority_score (0-100), authority_type (RFC, ACADEMIC, OFFICIAL_DOC, COURSE, TECHNICAL_SPEC...), métadonnées additionnelles"),
                    },
                    "force_update": {"type": "boolean", "description": "Si true, met à jour un document existant détecté par source_url ou source_sha256 identique (défaut: false)"},
                },
                "required": ["transport_mode"],
            },
        },
    },
]
