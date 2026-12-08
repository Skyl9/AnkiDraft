"""Schémas OpenAI MCP du domaine cards."""

from __future__ import annotations

from typing import Any

CARDS_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "audit_deck_wozniak",
            "description": "Exécute un audit qualité ergonomique complet d'un paquet selon les 20 règles de Piotr Wozniak (atomicité, redondance, formulation).",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom exact du paquet à auditer"},
                    "recursive": {"type": "boolean", "default": True, "description": "Inclut tous les sous-paquets."},
                },
                "required": ["deck_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "audit_card_wozniak",
            "description": "Analyse de qualité détaillée d'une note spécifique avec calcul de score et identification des violations de règles.",
            "parameters": {
                "type": "object",
                "properties": {"note_id": {"type": "integer", "description": "ID de la note à analyser"}},
                "required": ["note_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_duplicate_cards",
            "description": "Recherche les doublons et les ambiguïtés parmi les notes distinctes du périmètre et indique sa couverture.",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom du paquet (optionnel)"},
                    "threshold": {"type": "number", "description": "Seuil historique. Une question identique après normalisation a un score de 1."},
                    "recursive": {"type": "boolean", "default": True, "description": "Inclut tous les sous-paquets."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_card_exists",
            "description": "Vérifie avant création si une note active a un recto similaire et renvoie un verdict JSON.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Question ou texte principal de la carte candidate."},
                    "deck_name": {"type": "string", "default": "", "description": "Nom exact du paquet. Vide pour chercher dans toute la collection."},
                    "threshold": {"type": "number", "default": 0.8, "description": "Seuil de similarité requis, borné entre 0.1 et 1.0."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_card_refactor",
            "description": "Propose une modification ou reformulation d'une note avec affichage d'un Diff comparatif pour validation humaine avant enregistrement en BDD.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_id": {"type": "integer", "description": "ID de la note cible"},
                    "new_fields_json": {"type": "string", "description": 'Nouveaux champs au format JSON (ex: {"Front": "Question", "Back": "Réponse"})'},
                    "explanation": {"type": "string", "description": "Raison de la proposition"},
                },
                "required": ["note_id", "new_fields_json"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_cards_batch_refactor",
            "description": "Propose la refactorisation atomique d'un lot de cartes (jusqu'à 100) sous forme de Staged Bundle multi-étapes pour validation humaine.",
            "parameters": {
                "type": "object",
                "properties": {
                    "refactors_json": {"type": "string", "description": 'Tableau JSON des refactorisations (ex: [{"note_id": 1, "fields": {"Front": "..."}, "tags": [...]}, ...])'},
                    "title": {"type": "string", "description": "Titre du lot / bundle de refactorisation"},
                    "reason": {"type": "string", "description": "Raison ou justification globale de la campagne"},
                },
                "required": ["refactors_json"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_card_split",
            "description": "Propose de scinder une note surchargée en plusieurs cartes atomiques avec Diff comparatif pour validation humaine.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_id": {"type": "integer", "description": "ID de la note originale à scinder"},
                    "new_cards_json": {"type": "string", "description": 'Tableau JSON des nouvelles cartes atomiques (ex: [{"Front": "Q1", "Back": "R1"}, ...])'},
                    "explanation": {"type": "string", "description": "Raison de la scission"},
                },
                "required": ["note_id", "new_cards_json"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_collection_panorama_360",
            "description": "Donne une vue panoramique 360° de la collection (paquets, cartes, sangsues, documents et dernières modifications).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_deck_deep_scan",
            "description": "Analyse en profondeur un paquet (distribution des intervalles, cartes sangsues avec laps élevés).",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom exact du paquet à analyser"},
                    "recursive": {"type": "boolean", "default": True, "description": "Inclut tous les sous-paquets."},
                    "leech_limit": {"type": "integer", "minimum": 0, "default": 5, "description": "Nombre maximum de cartes les plus oubliées à afficher."},
                },
                "required": ["deck_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_note_full_profile_360",
            "description": "Obtient le profil complet 360° d'une note (champs, historique Time Machine, stats de rétention des cartes, tags).",
            "parameters": {
                "type": "object",
                "properties": {"note_id": {"type": "integer", "description": "ID de la note"}},
                "required": ["note_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_deck_stats",
            "description": "Récupère les statistiques SRS d'un paquet Anki (nombre de cartes, révisions moyennes, oublis, sangsues).",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom exact du paquet"},
                    "recursive": {"type": "boolean", "default": True, "description": "Inclut tous les sous-paquets."},
                },
                "required": ["deck_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_cards_by_deck_or_tag",
            "description": "Récupère un lot de cartes filtrées par nom de paquet ou par tag avec pagination.",
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom du paquet (optionnel)"},
                    "tag": {"type": "string", "description": "Tag recherché (optionnel)"},
                    "limit": {"type": "integer", "description": "Nombre max de cartes (défaut: 20, max: 50)"},
                    "offset": {"type": "integer", "description": "Index de départ pour la pagination (défaut: 0)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_flagged_cards",
            "description": "Retourne les cartes filtrées par drapeau Anki, couleur ou valeur 0 à 7, avec pagination.",
            "parameters": {
                "type": "object",
                "properties": {
                    "flag": {
                        "type": ["string", "integer"],
                        "description": "Drapeau : none, red, orange, green, blue, pink, turquoise, purple ou entier 0 à 7.",
                    },
                    "deck_name": {"type": "string", "description": "Nom exact du paquet (optionnel, sans sous-paquets)"},
                    "limit": {"type": "integer", "description": "Nombre maximum de cartes (défaut : 20, maximum : 50)"},
                    "offset": {"type": "integer", "description": "Position de départ (défaut : 0)"},
                },
                "required": ["flag"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_cards_by_content",
            "description": "Recherche des cartes par mot-clé dans leur question/réponse pour retrouver rapidement leur note_id et contenu avec pagination.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Mot-clé ou extrait de texte recherché dans la carte"},
                    "deck_name": {"type": "string", "description": "Nom du paquet (optionnel)"},
                    "limit": {"type": "integer", "description": "Nombre max de résultats (défaut: 10, max: 50)"},
                    "offset": {"type": "integer", "description": "Index de départ pour la pagination (défaut: 0)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "diagnose_deck_weaknesses",
            "description": (
                "Effectue un diagnostic chirurgical approfondi d'un paquet de cartes pour détecter les anomalies d'apprentissage : "
                "cartes sangsues (lapses >= 4), surcharge textuelle, clozes excessives et violations Wozniak."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "deck_name": {"type": "string", "description": "Nom exact du paquet à diagnostiquer"},
                    "recursive": {"type": "boolean", "default": True, "description": "Inclut tous les sous-paquets."},
                },
                "required": ["deck_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_card_models_manifest",
            "description": ("Dresse la cartographie complète des modèles de notes (NoteTypeModel) de la collection : champs requis, templates HTML Recto/Verso, CSS effectif et volumétrie de cartes."),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "refactor_cards_by_criteria",
            "description": (
                "Extrait un échantillon condensé de cartes (max 15) selon un critère ciblé "
                "('deck:Nom', 'tag:Nom', 'sangsues', 'verbeux') avec consigne de refactorisation pour émettre des StagedPatches."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Terme de recherche ou filtre ('deck:Nom', 'tag:Nom', 'sangsues', 'verbeux')"},
                    "instruction": {"type": "string", "description": "Consigne spécifique de refactorisation (optionnel)"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_card_deletion",
            "description": "Garde-fou : Propose la suppression définitive d'une note et de ses cartes filles sous Two-Phase Commit (patch_type='note_delete').",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_id": {"type": "integer", "description": "Identifiant de la note à supprimer"},
                    "reason": {"type": "string", "description": "Justification de la suppression soumise à validation humaine"},
                },
                "required": ["note_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_batch_card_deletion",
            "description": "Garde-fou : Propose la suppression groupée d'un lot de notes sous Two-Phase Commit (patch_type='batch_note_delete').",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_ids_json": {"type": "string", "description": "Liste JSON des identifiants de notes à supprimer en bloc (ex: '[1, 2, 3]')"},
                    "reason": {"type": "string", "description": "Justification du nettoyage en masse"},
                },
                "required": ["note_ids_json"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_card_flag",
            "description": "Assigne un drapeau de couleur Anki (red, orange, green, blue, pink, turquoise, purple, none) à toutes les cartes d'une note.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note_id": {"type": "integer", "description": "ID de la note cible"},
                    "flag": {"type": "string", "description": "Couleur du drapeau (red, orange, green, blue, pink, turquoise, purple, none)"},
                },
                "required": ["note_id", "flag"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "suspend_card",
            "description": "Suspend une carte physique dans l'ordonnanceur SRS (queue == -1 dans Anki).",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_id": {"type": "integer", "description": "ID de la carte physique à suspendre"},
                },
                "required": ["card_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "unsuspend_card",
            "description": "Réactive une carte suspendue dans l'ordonnanceur SRS pour reprendre les révisions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_id": {"type": "integer", "description": "ID de la carte physique à réactiver"},
                },
                "required": ["card_id"],
            },
        },
    },
]
