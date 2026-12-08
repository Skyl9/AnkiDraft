"""Schémas OpenAI MCP du domaine note types and decks."""

from __future__ import annotations

from typing import Any

NOTE_TYPES_AND_DECKS_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "apply_patch",
            "description": "Applique un patch validé sur une note, une scission, un modèle ou du CSS en base SQLite avec rollback versionné.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patch_json": {"type": "string", "description": "Objet JSON complet du patch (contenant type, note_id/target_id, modified, etc.)"},
                    "patch_type": {"type": "string", "description": "Type de patch : 'card', 'split', 'model', 'css' (optionnel si dans patch_json)"},
                    "target_id": {"type": "integer", "description": "ID de la note ou du modèle ciblé (optionnel si dans patch_json)"},
                    "target_name": {"type": "string", "description": "Nom du modèle ciblé (pour type model ou css)"},
                    "patch_data_json": {"type": "string", "description": "Données modifiées en JSON (optionnel si dans patch_json)"},
                    "explanation": {"type": "string", "description": "Motif de l'application"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preview_and_apply_patch",
            "description": "Valide et applique un patch chirurgical en attente via son patch_id (Two-Phase Commit) après vérification optimiste.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patch_id": {"type": "string", "description": "Identifiant unique du patch (ex: 'patch_4b84720930')"},
                },
                "required": ["patch_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "abort_staged_patch",
            "description": "Annule un patch chirurgical staged précis sans purger son bundle ni ses patches frères.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patch_id": {"type": "string", "description": "Identifiant unique du patch à annuler"},
                    "reason": {"type": "string", "description": "Raison de l'annulation (optionnelle)"},
                },
                "required": ["patch_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_css_tune",
            "description": "Propose un ajustement CSS pour un modèle de carte avec aperçu live avant enregistrement en BDD.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_type_name": {"type": "string", "description": "Nom du modèle de carte"},
                    "css_snippet": {"type": "string", "description": "Snippet CSS à appliquer"},
                    "selector": {"type": "string", "description": "Sélecteur CSS optionnel"},
                    "mode": {
                        "type": "string",
                        "enum": ["append", "replace"],
                        "default": "append",
                        "description": "Ajoute le snippet (append) ou remplace toute la feuille CSS (replace).",
                    },
                },
                "required": ["note_type_name", "css_snippet"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_note_types",
            "description": "Liste tous les modèles de cartes (Note Types) enregistrés dans la collection avec leurs champs et statistiques.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_note_type_details",
            "description": "Consulte la structure complète d'un modèle de carte (champs requis, templates HTML Recto/Verso, CSS et exemple de note).",
            "parameters": {
                "type": "object",
                "properties": {"note_type_name": {"type": "string", "description": "Nom exact du modèle de carte"}},
                "required": ["note_type_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_note_type_refactor",
            "description": "Propose une évolution ou refactorisation d'un modèle de carte (nouveaux champs, templates HTML, CSS, description) avec Garde-Fou Diff pour validation humaine.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_type_name": {"type": "string", "description": "Nom du modèle de carte"},
                    "new_fields_schema_json": {"type": "string", "description": 'Nouveau schéma des champs en JSON (ex: ["Front", "Back", "Audio"]) (optionnel)'},
                    "new_css": {"type": "string", "description": "Nouveau CSS complet du modèle (optionnel)"},
                    "new_templates_json": {"type": "string", "description": 'Nouveaux templates HTML en JSON (ex: [{"name": "Card 1", "qfmt": "...", "afmt": "..."}]) (optionnel)'},
                    "new_description": {"type": "string", "description": "Nouvelle description ou directives d'usage (optionnel)"},
                    "explanation": {"type": "string", "description": "Raison de l'évolution du modèle"},
                },
                "required": ["note_type_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_peewee",
            "description": "Exécute une requête SQL SELECT (lecture seule) sur SQLite pour analyser des données spécifiques avec pagination.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql_query": {"type": "string", "description": "Requête SQL SELECT valide"},
                    "limit": {"type": "integer", "description": "Nombre max de lignes à retourner (défaut: 50, max: 100)"},
                    "offset": {"type": "integer", "description": "Index de départ pour la pagination (défaut: 0)"},
                },
                "required": ["sql_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sanitize_fields_html",
            "description": "Garde-fou : Nettoie le HTML inline des champs d'un lot de notes sous Two-Phase Commit systématique (StagedPatch bulk_html_sanitize).",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_ids": {"type": "array", "items": {"type": "integer"}, "description": "Liste des identifiants des notes à nettoyer"},
                    "strip_tags": {"type": "array", "items": {"type": "string"}, "description": "Balises spécifiques à supprimer (optionnel)"},
                    "strip_all_html": {"type": "boolean", "description": "Si true, supprime toutes les balises HTML sauf clozes et math (défaut: false)"},
                    "force_apply": {"type": "boolean", "description": "Forcer l'application directe sans StagedPatch (défaut: false)"},
                    "stage_threshold": {"type": "integer", "description": "Seuil de mise en attente (défaut: 5)"},
                },
                "required": ["note_ids"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_tags_bulk",
            "description": "Pose, retire ou remplace des tags sur un lot de notes via l'écrivain canonique JSON.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_ids": {"type": "array", "items": {"type": "integer"}, "description": "Liste des identifiants des notes cibles"},
                    "tags": {"type": "array", "items": {"type": "string"}, "description": "Tags à appliquer"},
                    "mode": {"type": "string", "enum": ["add", "remove", "replace"], "description": "Mode d'application ('add', 'remove', 'replace', défaut: 'add')"},
                    "allow_remove_provenance_tags": {"type": "boolean", "description": "Autoriser la suppression des tags de traçabilité documentaire (défaut: false)"},
                },
                "required": ["note_ids", "tags"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "audit_tag_hygiene",
            "description": "Analyse la collection pour détecter les grappes de tags sensibles à la casse ou proches selon Levenshtein.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_ids": {"type": "array", "items": {"type": "integer"}, "description": "Périmètre restreint d'identifiants de notes (optionnel, toute la collection si omis)"},
                    "deck_id": {"type": "integer", "description": "Périmètre restreint à un paquet racine et ses sous-paquets (optionnel)"},
                    "include_levenshtein": {"type": "boolean", "description": "Inclure la similarité de Levenshtein (défaut: true)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "merge_tag_clusters",
            "description": "Applique des fusions de tags planifiées sur la collection sous transaction atomique.",
            "parameters": {
                "type": "object",
                "properties": {
                    "merges": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "tags_to_merge": {"type": "array", "items": {"type": "string"}, "description": "Tags sources à fusionner"},
                                "target_tag": {"type": "string", "description": "Tag canonique cible"},
                            },
                            "required": ["tags_to_merge", "target_tag"],
                        },
                        "description": "Liste des plans de fusion à appliquer",
                    },
                    "note_ids": {"type": "array", "items": {"type": "integer"}, "description": "Périmètre restreint d'identifiants de notes (optionnel)"},
                    "deck_id": {"type": "integer", "description": "Périmètre restreint à un paquet racine et ses sous-paquets (optionnel)"},
                },
                "required": ["merges"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_unused_note_type",
            "description": "Supprime un modèle de note uniquement si 0 note y sont rattachées (garde-fou référentiel). Si name='all_unused', supprime tous les modèles orphelins.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Nom exact du modèle à supprimer ou 'all_unused'"},
                    "confirm": {"type": "boolean", "description": "Confirmation explicite de l'action destructive (défaut: false)"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_cards_to_deck",
            "description": "Déplace un lot de cartes physiques vers un paquet ou sous-paquet hiérarchique ('Parent::Enfant').",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_ids": {"type": "array", "items": {"type": "integer"}, "description": "Liste des identifiants des cartes à déplacer"},
                    "deck": {"type": "string", "description": "Nom exact ou hiérarchique du paquet cible"},
                },
                "required": ["card_ids", "deck"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_empty_cards",
            "description": "Détecte les cartes physiques dont le recto (question) est vide après substitution du gabarit.",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom du paquet à filtrer (optionnel)"},
                    "limit": {"type": "integer", "description": "Nombre maximum de cartes à retourner (défaut: 100)"},
                    "offset": {"type": "integer", "description": "Décalage pour pagination (défaut: 0)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_empty_cards",
            "description": "Garde-fou : Propose la suppression des cartes à front vide sous Two-Phase Commit (patch_type='empty_cards_delete').",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_ids": {"type": "array", "items": {"type": "integer"}, "description": "Liste explicite des IDs de cartes vides à supprimer (optionnel)"},
                    "deck_name": {"type": "string", "description": "Nom du paquet à filtrer si détection auto (optionnel)"},
                    "confirm": {"type": "boolean", "description": "Confirmation explicite de l'action destructive (défaut: false)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_deck_rename",
            "description": "Garde-fou : Propose le renommage d'un paquet sous Two-Phase Commit (patch_type='deck_rename').",
            "parameters": {
                "type": "object",
                "properties": {
                    "old_name": {"type": "string", "description": "Nom actuel du paquet"},
                    "new_name": {"type": "string", "description": "Nouveau nom souhaité"},
                    "reason": {"type": "string", "description": "Motif de la restructuration"},
                },
                "required": ["old_name", "new_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_deck_deletion",
            "description": "Garde-fou : Propose la suppression d'un paquet sous Two-Phase Commit avec réassignation optionnelle des cartes (patch_type='deck_delete').",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom du paquet à supprimer"},
                    "move_cards_to_deck": {"type": "string", "description": "Nom du paquet cible pour réassigner préventivement les cartes (optionnel)"},
                    "reason": {"type": "string", "description": "Justification de la suppression"},
                },
                "required": ["deck_name"],
            },
        },
    },
]
