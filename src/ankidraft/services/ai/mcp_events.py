"""Bus d'événements MCP indépendant du registre et du serveur."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, cast

logger = logging.getLogger(__name__)

# Écouteurs de mutations externes appliquées via les outils MCP
_mutation_listeners: list[Callable[[dict[str, Any]], None]] = []

# Écouteurs de propositions de patchs en attente (Two-Phase Commit)
_staged_patch_listeners: list[Callable[[dict[str, Any]], None]] = []

# Écouteurs de propositions de bundles en attente (Staged Bundles)
_staged_bundle_listeners: list[Callable[[dict[str, Any]], None]] = []

# Domaines fonctionnels exposés par une mutation MCP.
MCP_MUTATION_DOMAINS: frozenset[str] = frozenset({"cards", "decks", "models", "docs"})

#: Correspondance entre le type de mutation émis par les services et son domaine de vue.
_MUTATION_DOMAIN_BY_TYPE: dict[str, str] = {
    # Notes, cartes et opérations d'hygiène en masse.
    "note_update": "cards",
    "note_flag_update": "cards",
    "card_suspend": "cards",
    "card_unsuspend": "cards",
    "note_create": "cards",
    "batch_note_create": "cards",
    "card_split": "cards",
    "card_delete": "cards",
    "note_delete": "cards",
    "batch_note_delete": "cards",
    "empty_cards_delete": "cards",
    # Types historiques émis par `MCPToolRegistry.apply_patch`.
    "card": "cards",
    "split": "cards",
    "bulk_html_sanitize": "cards",
    "sanitize_fields_html": "cards",
    "set_tags_bulk": "cards",
    "merge_tags": "cards",
    "delete_empty_cards": "cards",
    "move_cards": "cards",
    # Types de note, gabarits et CSS.
    "css_tune": "models",
    "note_type_update": "models",
    "note_type_create": "models",
    "note_type_change": "models",
    "delete_note_type": "models",
    "delete_unused_note_types": "models",
    # Types historiques émis par `MCPToolRegistry.apply_patch`.
    "model": "models",
    "css": "models",
    # Paquets et arborescence.
    "create_deck": "decks",
    "deck_create": "decks",
    "deck_update": "decks",
    "deck_delete": "decks",
    "deck_rename": "decks",
    "rename_deck": "decks",
    # Bibliothèque documentaire.
    "document_create": "docs",
    "document_update": "docs",
    "plate_ocr_update": "docs",
    "database_backup": "docs",
    "document_delete": "docs",
    "document_index": "docs",
    "exclude_document_region": "docs",
    "neutralize_document_region": "docs",
    "update_document_content": "docs",
    "reindex_document": "docs",
}

DEFAULT_MCP_MUTATION_DOMAIN = "cards"


def normalize_mutation_type(data: dict[str, Any]) -> str:
    """Normalise le type de mutation porté par ``type`` ou ``mutation_type``."""
    return str(data.get("type") or data.get("mutation_type") or "").strip().lower()


def resolve_mcp_mutation_domain(data: dict[str, Any]) -> str:
    """Résout le domaine fonctionnel d'une mutation MCP.

    Un domaine explicite valide (``cards``, ``decks``, ``models`` ou ``docs``) est
    prioritaire. À défaut, le type de mutation est traduit via la table de routage,
    puis replié sur ``cards`` pour préserver la compatibilité des anciens outils.
    """
    explicit = str(data.get("domain") or "").strip().lower()
    if explicit in MCP_MUTATION_DOMAINS:
        return explicit

    mutation_type = normalize_mutation_type(data)
    domain = _MUTATION_DOMAIN_BY_TYPE.get(mutation_type)
    if domain is None:
        if mutation_type:
            logger.debug(
                "Type de mutation MCP inconnu '%s' : domaine '%s' appliqué par repli.",
                mutation_type,
                DEFAULT_MCP_MUTATION_DOMAIN,
            )
        return DEFAULT_MCP_MUTATION_DOMAIN
    return domain


def register_mutation_listener(callback: Callable[[dict[str, Any]], None]) -> None:
    """Enregistre un écouteur de mutation de données via MCP."""
    if callback not in _mutation_listeners:
        _mutation_listeners.append(callback)


def unregister_mutation_listener(callback: Callable[[dict[str, Any]], None]) -> None:
    """Retire un écouteur de mutation."""
    if callback in _mutation_listeners:
        _mutation_listeners.remove(callback)


def register_staged_patch_listener(callback: Callable[[dict[str, Any]], None]) -> None:
    """Enregistre un écouteur de proposition de patch en attente via MCP."""
    if callback not in _staged_patch_listeners:
        _staged_patch_listeners.append(callback)


def unregister_staged_patch_listener(callback: Callable[[dict[str, Any]], None]) -> None:
    """Retire un écouteur de proposition de patch."""
    if callback in _staged_patch_listeners:
        _staged_patch_listeners.remove(callback)


def _notify_mcp_mutation(data: dict[str, Any]) -> None:
    """Notifie les écouteurs enregistrés et le bus d'événements central.

    Le domaine fonctionnel est résolu une seule fois ici puis injecté dans la
    charge utile transmise aux écouteurs, afin que la GUI n'ait pas à réimplémenter
    la table de routage.
    """
    from ankidraft.utils.event_bus import MCPDataMutatedEvent, MCPDomain, event_bus

    domain = cast(MCPDomain, resolve_mcp_mutation_domain(data))
    payload = {**data, "domain": domain}

    target_id = int(data.get("target_id") or data.get("parent_note_id") or data.get("note_id") or data.get("note_type_id") or data.get("document_id") or data.get("deck_id") or 0)
    target_name = str(data.get("note_type_name") or data.get("deck_name") or data.get("document_title") or "")

    try:
        event_bus.publish(
            MCPDataMutatedEvent(
                mutation_type=normalize_mutation_type(data),
                domain=domain,
                target_id=target_id,
                target_name=target_name,
                details=payload,
            )
        )
    except Exception as e:
        logger.warning("Erreur publication event_bus MCPDataMutatedEvent : %s", e)

    for listener in list(_mutation_listeners):
        try:
            listener(payload)
        except Exception as e:
            logger.warning("Erreur dans l'écouteur de mutation MCP : %s", e)


def _notify_mcp_patch_staged(data: dict[str, Any]) -> None:
    """Notifie les écouteurs enregistrés lors de la création d'un patch staged.

    NOTE: Ne publie PAS sur le event_bus pour éviter la duplication.
    L'appelant (StagedPatchRegistry._notify_staged_patch) s'en charge déjà.
    """
    for listener in list(_staged_patch_listeners):
        try:
            listener(data)
        except Exception as e:
            logger.warning("Erreur dans l'écouteur de patch staged MCP : %s", e)


def register_staged_bundle_listener(callback: Callable[[dict[str, Any]], None]) -> None:
    """Enregistre un écouteur appelé lors du scellement d'un Staged Bundle."""
    if callback not in _staged_bundle_listeners:
        _staged_bundle_listeners.append(callback)


def unregister_staged_bundle_listener(callback: Callable[[dict[str, Any]], None]) -> None:
    """Retire un écouteur de Staged Bundle."""
    if callback in _staged_bundle_listeners:
        _staged_bundle_listeners.remove(callback)


def _notify_mcp_bundle_staged(data: dict[str, Any]) -> None:
    """Notifie les écouteurs enregistrés et le bus d'événements lors du commit d'un Staged Bundle."""
    from ankidraft.utils.event_bus import MCPBundleStagedEvent, event_bus

    b_id = str(data.get("bundle_id", ""))
    title = str(data.get("title", ""))
    total_steps = int(data.get("total_steps", 0))

    try:
        event_bus.publish(
            MCPBundleStagedEvent(
                bundle_id=b_id,
                title=title,
                total_steps=total_steps,
                details=data,
            )
        )
    except Exception as e:
        logger.debug("Erreur publication event_bus MCPBundleStagedEvent : %s", e)

    for listener in list(_staged_bundle_listeners):
        try:
            listener(data)
        except Exception as e:
            logger.warning("Erreur dans l'écouteur de bundle staged MCP : %s", e)
