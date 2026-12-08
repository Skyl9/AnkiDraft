"""Schémas OpenAI MCP du domaine pipelines workspace audio."""

from __future__ import annotations

from typing import Any

PIPELINES_WORKSPACE_AUDIO_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_app_documentation",
            "description": "Recherche des explications, guides et références d'architecture dans la documentation officielle d'AnkiDraft via SQLite FTS5 BM25.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Mots-clés ou question sur le fonctionnement d'AnkiDraft"},
                    "category": {"type": "string", "description": "Filtre optionnel par catégorie (ex: 'Fonctionnalités', 'Architecture', 'Guides & Prompts', 'Développement')"},
                    "limit": {"type": "integer", "description": "Nombre maximum de résultats (défaut: 5)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_app_doc_page",
            "description": "Consulte le contenu intégral ou une section d'une page de documentation officielle d'AnkiDraft (ex: 'features/consultant_mcp.md').",
            "parameters": {
                "type": "object",
                "properties": {
                    "doc_path": {"type": "string", "description": "Chemin relatif de la page (ex: 'features/dag_et_rag.md')"},
                    "section_anchor": {"type": "string", "description": "Ancre optionnelle de section (ex: '#1-la-boucle-react')"},
                },
                "required": ["doc_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_app_doc_topics",
            "description": "Consulte le sommaire exhaustif de la documentation officielle d'AnkiDraft classé par thématiques.",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "Filtre optionnel par catégorie"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_feature_quick_help",
            "description": "Obtient une synthèse immédiate d'une fonctionnalité clé (Ollama, KaTeX, DAG, RAG, Wozniak, Nuitka, Smart Merge, MCP).",
            "parameters": {
                "type": "object",
                "properties": {
                    "feature_name": {"type": "string", "description": "Nom de la fonctionnalité ou du concept recherché"},
                },
                "required": ["feature_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_albums",
            "description": "Liste les albums d'images et livres scannés enregistrés dans la collection (titre, planches, dossier, statuts).",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Nombre maximum d'albums à retourner (défaut: 50)"},
                    "offset": {"type": "integer", "description": "Décalage pour pagination (défaut: 0)"},
                    "folder_name": {"type": "string", "description": "Filtrer les albums par nom de dossier (optionnel)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_album_plates",
            "description": "Consulte la liste ordonnée des planches / pages d'un album avec leurs métadonnées (rotation, recadrage, statut, texte OCR).",
            "parameters": {
                "type": "object",
                "properties": {
                    "album_id": {"type": "integer", "description": "Identifiant de l'album"},
                    "album_title": {"type": "string", "description": "Titre exact de l'album (optionnel si album_id est fourni)"},
                    "limit": {"type": "integer", "description": "Nombre maximum de planches à retourner (défaut: 50)"},
                    "offset": {"type": "integer", "description": "Décalage pour pagination (défaut: 0)"},
                    "include_ocr_text": {"type": "boolean", "description": "Inclure le texte OCR complet des planches (défaut: true)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_pipelines",
            "description": "Liste les pipelines DAG configurés dans AnkiDraft avec leurs étapes ordonnées et le statut de leur dernière exécution.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Nombre maximum de pipelines à retourner (défaut: 50)"},
                    "offset": {"type": "integer", "description": "Décalage pour pagination (défaut: 0)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pipeline_run",
            "description": "Consulte l'état détaillé d'une exécution de pipeline DAG (statut, étape courante, tokens, erreurs, variables).",
            "parameters": {
                "type": "object",
                "properties": {
                    "run_id": {"type": "integer", "description": "Identifiant du run à consulter"},
                    "pipeline_id": {"type": "integer", "description": "Identifiant du pipeline pour obtenir son dernier run (optionnel si run_id fourni)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trigger_pipeline_run",
            "description": "Déclenche l'exécution asynchrone d'un pipeline DAG (voie locale ou déléguée à un agent externe MCP).",
            "parameters": {
                "type": "object",
                "properties": {
                    "pipeline_id": {"type": "integer", "description": "Identifiant du pipeline à exécuter"},
                    "deck_name": {"type": "string", "description": "Nom du paquet cible (requis en mode local, optionnel en mode délégué)"},
                    "cards_json": {"type": "string", "description": "Tableau JSON des cartes pré-générées (requis en mode local)"},
                    "note_type_name": {"type": "string", "description": "Nom du type de note cible (optionnel)"},
                    "document_id": {"type": "integer", "description": "Identifiant du document source (optionnel)"},
                    "variables_json": {"type": "string", "description": "Variables d'exécution JSON (optionnel)"},
                    "execution_mode": {"type": "string", "description": "Mode d'exécution: 'local' (défaut) ou 'mcp_delegated'"},
                    "timeout_per_step_seconds": {"type": "integer", "description": "Timeout par étape déléguée en secondes (défaut: 300)"},
                },
                "required": ["pipeline_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "provide_pipeline_step_content",
            "description": "Délivre le contenu généré par l'agent externe pour une étape de pipeline déléguée en attente (reprend l'exécution).",
            "parameters": {
                "type": "object",
                "properties": {
                    "run_id": {"type": "integer", "description": "Identifiant du run d'exécution"},
                    "step_order": {"type": "integer", "description": "Numéro de l'étape concernée"},
                    "generated_content": {"type": "string", "description": "Contenu produit par l'agent externe pour l'étape"},
                    "status": {"type": "string", "description": "Statut de l'étape: 'completed' (défaut), 'error' ou 'skipped'"},
                    "error_message": {"type": "string", "description": "Message d'erreur si statut 'error'"},
                },
                "required": ["run_id", "step_order"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "abort_pipeline_run",
            "description": "Annule une exécution de pipeline DAG en cours (mode délégué ou local).",
            "parameters": {
                "type": "object",
                "properties": {
                    "run_id": {"type": "integer", "description": "Identifiant du run à annuler"},
                    "reason": {"type": "string", "description": "Motif de l'annulation (optionnel)"},
                },
                "required": ["run_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_mcp_artifact",
            "description": "Lit de manière sécurisée un artefact d'échange agent stocké dans le dossier artifacts du profil actif, avec plafonnement de la taille lue.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "Nom du fichier d'artefact à lire (traversée de répertoire interdite)"},
                    "max_bytes": {"type": "integer", "description": "Nombre maximal d'octets à lire (défaut: 100 000)"},
                },
                "required": ["filename"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_mcp_artifact",
            "description": "Écrit un artefact d'échange agent et retourne une référence vérifiée (file_path, file_uri, sha256, taille).",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "Nom du fichier d'artefact à écrire (traversée de répertoire interdite)"},
                    "content": {"type": "string", "description": "Contenu textuel UTF-8 de l'artefact"},
                    "mime_type": {"type": "string", "description": "Type MIME de l'artefact (défaut: text/plain)"},
                },
                "required": ["filename", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "export_deck_apkg",
            "description": "Exporte un paquet de cartes au format Anki .apkg autonome à IDs stables (préservant flags et suspension).",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom exact du paquet à exporter"},
                    "output_path": {"type": "string", "description": "Chemin de destination du fichier .apkg (optionnel, dossier exports du profil par défaut)"},
                    "include_media": {"type": "boolean", "description": "Inclure ou non les fichiers médias liés (défaut: true)"},
                },
                "required": ["deck_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "correct_plate_ocr",
            "description": "Corrige la couche textuelle OCR d'une planche d'album visuel sans altérer le fichier image sous-jacent.",
            "parameters": {
                "type": "object",
                "properties": {
                    "plate_id": {"type": "integer", "description": "ID de la planche (DocumentPageModel) à corriger"},
                    "corrected_text": {"type": "string", "description": "Texte corrigé pour la planche"},
                },
                "required": ["plate_id", "corrected_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_album_ocr_context",
            "description": "Contexte OCR par planche d'un album pour transcription par agent externe. Rejette si confirm_vision est faux (garde-fou Vision).",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "integer", "description": "Identifiant du document album cible"},
                    "page_ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Identifiants des planches à cibler (optionnel, toutes les planches si omis)",
                    },
                    "confirm_vision": {
                        "type": "boolean",
                        "description": "Déclaration explicite de capacité Vision/VLM de l'agent externe (requis, défaut: false)",
                    },
                },
                "required": ["document_id", "confirm_vision"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_album_page_ocr",
            "description": "Enregistre le texte transcrit d'une planche d'album et émet une mutation MCP tracée.",
            "parameters": {
                "type": "object",
                "properties": {
                    "page_id": {"type": "integer", "description": "ID de la planche (DocumentPageModel) à mettre à jour"},
                    "corrected_text": {"type": "string", "description": "Texte transcrit pour la planche"},
                    "agent_external": {
                        "type": "boolean",
                        "description": "Indique que l'enregistrement provient d'un agent externe (défaut: false)",
                    },
                },
                "required": ["page_id", "corrected_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trigger_manual_backup",
            "description": "Déclenche un instantané de sécurité atomique SQLite horodaté de la collection dans le profil actif.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string", "description": "Motif explicatif de la sauvegarde (optionnel)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_card_audio",
            "description": "Génère la prononciation audio du texte d'un champ d'une note et l'injecte dans le champ cible au format [sound:...].",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_id": {"type": "integer", "description": "ID de la note cible"},
                    "source_field": {"type": "string", "description": "Nom du champ contenant le texte à synthétiser (défaut: Japonais)"},
                    "target_field": {"type": "string", "description": "Nom du champ destinataire de la balise [sound:...] (défaut: Audio)"},
                    "voice": {"type": "string", "description": "Identifiant de la voix TTS (optionnel, voix par défaut du moteur)"},
                    "engine": {"type": "string", "description": "Moteur TTS : 'edge-tts', 'piper', 'kokoro' ou 'system' (optionnel, repli automatique)"},
                },
                "required": ["note_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_cards_batch_audio",
            "description": "Génère l'audio dans la langue cible facultative et rapporte le moteur, la voix et les notes restées sans audio.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_ids": {"type": "array", "items": {"type": "integer"}, "description": "Liste des IDs de notes à traiter"},
                    "source_field": {"type": "string", "description": "Nom du champ contenant le texte à synthétiser (défaut: Japonais)"},
                    "target_field": {"type": "string", "description": "Nom du champ destinataire de la balise [sound:...] (défaut: Audio)"},
                    "target_lang": {"type": "string", "description": "Langue cible des voix TTS (ex. ja-JP, optionnel)"},
                },
                "required": ["note_ids"],
            },
        },
    },
]
