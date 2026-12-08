"""Wrappers FastMCP du domaine cartes."""

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry
from ankidraft.services.cards.note_manager import NoteManager


def audit_deck_wozniak(deck_name: str, recursive: bool = True) -> str:
    """Effectue un audit de qualité Wozniak complet sur un paquet (20 règles de formulation, atomicité, redondance)."""
    return MCPToolRegistry.audit_deck_wozniak(deck_name, recursive=recursive)


def audit_card_wozniak(note_id: int) -> str:
    """Analyse chirurgicale d'une carte spécifique au regard des 20 règles de Piotr Wozniak."""
    return MCPToolRegistry.audit_card_wozniak(note_id)


def find_duplicate_cards(deck_name: str = "", threshold: float = 0.75, recursive: bool = True) -> str:
    """Recherche les doublons et les ambiguïtés dans le périmètre et indique le nombre de notes examinées."""
    return MCPToolRegistry.find_duplicate_cards(deck_name, threshold, recursive=recursive)


def check_card_exists(query: str, deck_name: str = "", threshold: float = 0.8) -> str:
    """Vérifie avant création si une note active a un recto similaire et renvoie un verdict JSON.

    Args:
        query: Question ou texte principal de la carte candidate.
        deck_name: Nom exact du paquet. Vide pour chercher dans toute la collection.
        threshold: Seuil de similarité requis, borné entre 0.1 et 1.0.
    """
    return MCPToolRegistry.check_card_exists(query, deck_name, threshold)


def find_cards_by_content(query: str, deck_name: str = "", limit: int = 10, offset: int = 0) -> str:
    """Recherche des cartes par mot-clé dans leur question/réponse pour retrouver facilement leur note_id avec pagination."""
    return MCPToolRegistry.find_cards_by_content(query, deck_name, limit=limit, offset=offset)


def propose_card_refactor(note_id: int, new_fields_json: str, explanation: str = "") -> str:
    """Propose une modification de carte avec Diff pour validation humaine (Garde-Fou)."""
    return MCPToolRegistry.propose_card_refactor(note_id, new_fields_json, explanation)


def propose_cards_batch_refactor(refactors_json: str, title: str = "", reason: str = "") -> str:
    """Garde-fou : Propose la refactorisation atomique d'un lot de cartes sous forme de Staged Bundle multi-étapes.

    Plafond dur de sécurité : maximum 100 cartes et 32 000 caractères par appel (bornes cumulatives).
    Recommandation : fractionner en sous-lots de 5 à 8 cartes (≈ 8 000 caractères) sur un Staged Bundle ouvert.
    """
    return MCPToolRegistry.propose_cards_batch_refactor(refactors_json=refactors_json, title=title, reason=reason)


def propose_card_split(note_id: int, new_cards_json: str, explanation: str = "") -> str:
    """Propose de scinder une carte dense en N cartes atomiques avec Diff comparatif pour validation humaine."""
    return MCPToolRegistry.propose_card_split(note_id, new_cards_json, explanation)


def propose_card_deletion(note_id: int, reason: str = "") -> str:
    """Garde-fou : Propose la suppression définitive d'une note et de ses cartes filles sous Two-Phase Commit."""
    return MCPToolRegistry.propose_card_deletion(note_id=note_id, reason=reason)


def propose_batch_card_deletion(note_ids_json: str, reason: str = "") -> str:
    """Garde-fou : Propose la suppression groupée d'un lot de notes sous Two-Phase Commit (format JSON)."""
    return MCPToolRegistry.propose_batch_card_deletion(note_ids_json=note_ids_json, reason=reason)


def get_deck_stats(deck_name: str, recursive: bool = True) -> str:
    """Récupère les statistiques détaillées d'un paquet Anki (nombre total de cartes, révisions et difficultés)."""
    return MCPToolRegistry.get_deck_stats(deck_name, recursive=recursive)


def get_collection_panorama_360() -> str:
    """Fournit une vision panoramique 360° de la collection (paquets, cartes, sangsues, santé globale)."""
    return MCPToolRegistry.get_collection_panorama_360()


def inspect_deck_deep_scan(deck_name: str, recursive: bool = True, leech_limit: Annotated[int, Field(ge=0)] = 5) -> str:
    """Effectue une analyse approfondie d'un paquet spécifique (distribution des intervalles, top cartes sangsues)."""
    return MCPToolRegistry.inspect_deck_deep_scan(deck_name, recursive=recursive, leech_limit=leech_limit)


def diagnose_deck_weaknesses(deck_name: str, recursive: bool = True) -> str:
    """Effectue un diagnostic chirurgical approfondi d'un paquet (sangsues, surcharge de texte, clozes excessives, Wozniak)."""
    return MCPToolRegistry.diagnose_deck_weaknesses(deck_name, recursive=recursive)


def refactor_cards_by_criteria(query: str, instruction: str = "") -> str:
    """Extrait un échantillon condensé de cartes selon un critère ('deck:Nom', 'tag:Nom', 'sangsues', 'verbeux') pour émettre des StagedPatches."""
    return MCPToolRegistry.refactor_cards_by_criteria(query, instruction)


def get_note_full_profile_360(note_id: int) -> str:
    """Génère le profil complet 360° d'une note (cartes, historique Time Machine, stats SRS, tags)."""
    return MCPToolRegistry.get_note_full_profile_360(note_id)


def get_cards_by_deck_or_tag(
    deck_name: str = "",
    tag: str = "",
    limit: int = 20,
    offset: int = 0,
    note_type_name: str = "",
    recursive: bool = True,
    include_subdecks: bool | None = None,
) -> str:
    """Récupère une liste de cartes filtrée par nom de paquet (avec sous-paquets optionnels), tag ou type de note avec pagination.

    Args:
        recursive: Inclure les sous-paquets (nom canonique, défaut True). Alias déprécié: include_subdecks.
        include_subdecks: [Déprécié] Utilisez `recursive` à la place.
    """
    effective_recursive = recursive if include_subdecks is None else include_subdecks
    return MCPToolRegistry.get_cards_by_deck_or_tag(
        deck_name=deck_name,
        tag=tag,
        limit=limit,
        offset=offset,
        note_type_name=note_type_name,
        include_subdecks=effective_recursive,
    )


def get_notes_by_model(
    note_type_name: str,
    recursive: bool = True,
    deck_name: str = "",
    limit: int = 20,
    offset: int = 0,
    include_subdecks: bool | None = None,
) -> str:
    """Liste les notes rattachées à un type de note spécifique, avec descente optionnelle dans les sous-paquets et pagination.

    Args:
        recursive: Inclure les sous-paquets (nom canonique, défaut True). Alias déprécié: include_subdecks.
        include_subdecks: [Déprécié] Utilisez `recursive` à la place.
    """
    effective_recursive = recursive if include_subdecks is None else include_subdecks
    return MCPToolRegistry.get_cards_by_deck_or_tag(
        deck_name=deck_name,
        limit=limit,
        offset=offset,
        note_type_name=note_type_name,
        include_subdecks=effective_recursive,
    )


def create_note(note_type_name: str, fields_json: str, deck_name: str, tags: str = "") -> str:
    """Propose une note au Garde-Fou et retourne son patch et les métadonnées du bundle."""
    return MCPToolRegistry.create_note(note_type_name=note_type_name, fields_json=fields_json, deck_name=deck_name, tags=tags)


def create_notes_batch(notes_json: str, default_deck: str = "", default_note_type: str = "", default_tags: str = "") -> str:
    """Propose la création atomique d’un lot de notes sous Two-Phase Commit."""
    return MCPToolRegistry.create_notes_batch(notes_json=notes_json, default_deck=default_deck, default_note_type=default_note_type, default_tags=default_tags)


def set_card_flag(
    note_id: int,
    flag: str,
) -> str:
    """Assigne un drapeau de couleur Anki (red, orange, green, blue, pink, turquoise, purple, none) à toutes les cartes d'une note."""
    return MCPToolRegistry.set_card_flag(note_id=note_id, flag=flag)


def get_flagged_cards(
    deck_name: str | None = None,
    flag: int | str | None = None,
    limit: int = 50,
) -> str:
    """Récupère les cartes de la collection portant un drapeau Anki.

    Les sous-paquets du paquet cible sont inclus de façon récursive. Quand
    ``flag`` est omis, toutes les cartes pourvues d'un drapeau sont renvoyées.

    Args:
        deck_name: Filtrer par paquet (sous-paquets inclus via ``nom::%``).
        flag: Numéro du drapeau (0 à 7) ou libellé/nom de couleur
            ('rouge', 'red', …). Omis pour toutes les cartes drapeautées.
        limit: Nombre maximal de cartes à renvoyer (défaut: 50).

    Returns:
        JSON listant pour chaque carte : card_id, note_id, deck_name,
        flag_number, flag_label, flag_color, model_name, fields et tags.
    """
    return NoteManager.get_flagged_cards(deck_name=deck_name, flag=flag, limit=limit)


def suspend_card(card_id: int) -> str:
    """Suspend une carte physique dans l'ordonnanceur SRS (queue == -1 dans Anki)."""
    return MCPToolRegistry.suspend_card(card_id=card_id)


def unsuspend_card(card_id: int) -> str:
    """Réactive une carte suspendue dans l'ordonnanceur SRS pour reprendre les révisions."""
    return MCPToolRegistry.unsuspend_card(card_id=card_id)


_CARD_ENDPOINT_NAMES = (
    "audit_deck_wozniak",
    "audit_card_wozniak",
    "find_duplicate_cards",
    "check_card_exists",
    "find_cards_by_content",
    "propose_card_refactor",
    "propose_cards_batch_refactor",
    "propose_card_split",
    "propose_card_deletion",
    "propose_batch_card_deletion",
    "get_deck_stats",
    "get_collection_panorama_360",
    "inspect_deck_deep_scan",
    "diagnose_deck_weaknesses",
    "refactor_cards_by_criteria",
    "get_note_full_profile_360",
    "get_cards_by_deck_or_tag",
    "get_notes_by_model",
    "create_note",
    "create_notes_batch",
    "set_card_flag",
    "get_flagged_cards",
    "suspend_card",
    "unsuspend_card",
)
CARD_TOOL_NAMES = frozenset(_CARD_ENDPOINT_NAMES)
CARD_ENDPOINTS = {name: globals()[name] for name in _CARD_ENDPOINT_NAMES}


def register_cards_endpoints(server: MCPServer) -> None:
    """Enregistre les outils cartes absents de l'instance, sans doublons."""
    existing = {tool.name for tool in server._tool_manager.list_tools()}
    for name in _CARD_ENDPOINT_NAMES:
        if name not in existing:
            server.add_tool(CARD_ENDPOINTS[name])
