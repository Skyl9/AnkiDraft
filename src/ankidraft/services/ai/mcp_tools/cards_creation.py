"""Mixins et fonctions métier MCP du domaine création de cartes."""

from __future__ import annotations

import json
import logging
from collections import namedtuple
from typing import Any

from ankidraft.database.models import CardModel, DeckModel, NoteModel, NoteTypeModel, NoteVersionModel
from ankidraft.repositories.deck_repository import DeckRepository
from ankidraft.services.ai.mcp_events import _notify_mcp_mutation
from ankidraft.utils.tags import split_tag_tokens

logger = logging.getLogger(__name__)
VirtualDeck = namedtuple("VirtualDeck", ["id", "name"])


def _check_first_field_duplicate(deck_id: int, note_type_id: int, first_field_value: str) -> int | None:
    """Vérifie si une note active dans le deck cible partage déjà le même premier champ."""
    val_clean = first_field_value.strip().lower()
    if not val_clean:
        return None

    candidates = (
        NoteModel.select(NoteModel.id)
        .join(CardModel, on=(CardModel.note_id == NoteModel.id))
        .where((CardModel.deck_id == deck_id) & (NoteModel.note_type_id == note_type_id) & (NoteModel.status != "archived"))
        .distinct()
        .limit(300)
    )
    for c_note in candidates:
        n_obj = NoteModel.get_or_none(NoteModel.id == c_note.id)
        if not n_obj:
            continue
        v = n_obj.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
        if v:
            try:
                cnt = json.loads(v.content) if isinstance(v.content, str) else v.content
                if isinstance(cnt, dict):
                    first_val = next(iter(cnt.values()), "")
                    if str(first_val).strip().lower() == val_clean:
                        return n_obj.id
            except Exception:
                pass
    return None


def _validate_note_creation_data(
    note_type_name: str,
    deck_name: str,
    fields_input: str | dict[str, Any],
    bundle_id: str | None = None,
) -> tuple[NoteTypeModel, Any, dict[str, str], list[str]]:
    """Valide les paramètres d'une note. Lève ValueError si invalide.

    Retourne (NoteTypeModel, DeckModel, sanitized_fields, warnings).
    """
    from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

    # 1. Contrôle du deck (anti-hallucination avec support Staged Overlay)
    dk_clean = deck_name.strip()
    if not dk_clean:
        raise ValueError("Le nom du paquet cible ne peut pas être vide.")

    db_deck = DeckModel.get_or_none(DeckModel.name == dk_clean)
    overlay = StagedPatchRegistry.get_active_overlay(bundle_id)
    is_in_overlay = overlay is not None and overlay.is_deck_available(dk_clean)

    if not db_deck and not is_in_overlay:
        avail = [d.name for d in DeckModel.select().limit(5)]
        avail_str = f" Exemples de paquets existants : {avail}." if avail else ""
        raise ValueError(
            f"Paquet '{dk_clean}' introuvable en base.{avail_str} Pour éviter toute création de paquet fantôme par hallucination, "
            f"veuillez utiliser un paquet existant ou le créer préalablement via 'create_deck'."
        )

    deck: Any = db_deck if db_deck is not None else VirtualDeck(id=0, name=dk_clean)

    # 2. Contrôle du type de note
    nt_clean = note_type_name.strip()
    if not nt_clean:
        raise ValueError("Le nom du type de note ne peut pas être vide.")

    nt = NoteTypeModel.get_or_none(NoteTypeModel.name == nt_clean)
    if not nt:
        raise ValueError(f"Type de note '{nt_clean}' introuvable en base.")

    # 3. Contrôle des champs
    if isinstance(fields_input, str):
        try:
            fields_dict = json.loads(fields_input)
        except Exception as e:
            raise ValueError(f"Format JSON invalide pour fields_json : {e}") from e
    elif isinstance(fields_input, dict):
        fields_dict = fields_input
    else:
        raise ValueError("fields_json doit être un dictionnaire ou une chaîne JSON.")

    schema = json.loads(str(nt.fields_schema)) if nt.fields_schema else []
    if not isinstance(schema, list) or not schema:
        raise ValueError(f"Le type de note '{nt.name}' ne possède aucun champ dans son schéma.")

    unknown = set(fields_dict.keys()) - set(schema)
    if unknown:
        raise ValueError(f"Champs inconnus pour le type de note '{nt.name}' : {sorted(list(unknown))}. Champs valides attendus : {schema}.")

    sanitized: dict[str, str] = {k: str(fields_dict.get(k, "")).strip() for k in schema}

    if not any(v for v in sanitized.values()):
        raise ValueError(f"Tous les champs de la note pour le type '{nt.name}' sont vides.")

    # 4. Warnings (doublons sur premier champ physique et virtuel)
    warnings: list[str] = []
    first_field_name = schema[0] if schema else None
    if first_field_name and sanitized.get(first_field_name):
        val_first = sanitized[first_field_name]
        deck_id = int(getattr(deck, "id", 0))
        deck_name_str = str(getattr(deck, "name", dk_clean))
        if deck_id > 0:
            dup_id = _check_first_field_duplicate(deck_id, nt.id, val_first)
            if dup_id:
                warnings.append(f"Doublon potentiel : la note #{dup_id} dans le paquet '{deck_name_str}' possède déjà la valeur '{val_first[:50]}' pour le champ '{first_field_name}'.")
        if overlay and overlay.has_duplicate_first_field(deck_name_str, val_first):
            warnings.append(
                f"Doublon potentiel intra-bundle : une note créée plus tôt dans ce bundle dans le paquet '{deck_name_str}' "
                f"possède déjà la valeur '{val_first[:50]}' pour le champ '{first_field_name}'."
            )

    return nt, deck, sanitized, warnings


class CardsCreationMixin:
    """Opérations MCP de création de paquets et notes."""

    @staticmethod
    def list_decks(filter: str = "") -> str:
        """Liste tous les paquets et sous-paquets hiérarchiques disponibles dans la collection avec filtrage optionnel."""
        try:
            query = DeckModel.select().order_by(DeckModel.name.asc())
            decks = list(query)
            if filter.strip():
                f_lower = filter.strip().lower()
                decks = [d for d in decks if f_lower in d.name.lower()]

            res = {
                "status": "success",
                "count": len(decks),
                "decks": [{"id": d.id, "name": d.name, "description": d.description or ""} for d in decks],
            }
            return json.dumps(res, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error("Erreur list_decks : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors du listage des paquets : {e}"}, ensure_ascii=False)

    @staticmethod
    def create_deck(deck_name: str, description: str = "", require_staging: bool = False) -> str:
        """Crée un paquet hiérarchique directement par défaut, ou le soumet au Garde-Fou avec require_staging.

        Dans un bundle building, tout nouveau paquet est ajouté comme étape. Hors bundle,
        require_staging=True crée un patch autonome. Un paquet existant reste inchangé.
        """
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        try:
            dk_clean = deck_name.strip()
            if not dk_clean:
                return json.dumps({"status": "error", "message": "Le nom du paquet ne peut pas être vide."}, ensure_ascii=False)

            existing = DeckModel.get_or_none(DeckModel.name == dk_clean)
            is_new = existing is None

            if existing is not None:
                return json.dumps(
                    {
                        "status": "success",
                        "outcome": "already_exists",
                        "patch_id": None,
                        "bundle_id": None,
                        "step_order": None,
                        "bundle_status": None,
                        "deck_id": existing.id,
                        "deck_name": existing.name,
                        "is_new": False,
                        "message": f"Paquet '{existing.name}' existant récupéré sans modification.",
                    },
                    ensure_ascii=False,
                    indent=2,
                )

            # Si un bundle est actif et que le paquet est nouveau, enregistrer l'étape staged dans le bundle
            bundle_id = StagedPatchRegistry.get_active_bundle_id()
            if bundle_id or require_staging:
                patch = StagedPatchRegistry.create_patch(
                    patch_type="deck_create",
                    diff_payload={
                        "deck_name": dk_clean,
                        "description": description.strip(),
                        "title": f"Création du paquet '{dk_clean}'",
                        "explanation": f"Proposition de création du paquet hiérarchique '{dk_clean}' (étape de bundle).",
                    },
                    bundle_id=bundle_id,
                )
                result = {
                    "status": "staged",
                    "deck_name": dk_clean,
                    "message": (
                        f"Création du paquet '{dk_clean}' enregistrée comme étape {patch.step_order} du bundle {patch.bundle.bundle_id}."
                        if patch.bundle
                        else f"Création du paquet '{dk_clean}' soumise au Garde-Fou."
                    ),
                }
                result.update(StagedPatchRegistry.staged_result_metadata(patch))
                return json.dumps(result, ensure_ascii=False, indent=2)

            repo = DeckRepository()
            deck = repo.get_or_create_deck_hierarchical(dk_clean, description=description.strip())

            if is_new:
                _notify_mcp_mutation(
                    {
                        "type": "create_deck",
                        "domain": "decks",
                        "target_id": deck.id,
                        "target_name": deck.name,
                        "deck_id": deck.id,
                        "deck_name": deck.name,
                    }
                )

            return json.dumps(
                {
                    "status": "success",
                    "outcome": "created",
                    "patch_id": None,
                    "bundle_id": None,
                    "step_order": None,
                    "bundle_status": None,
                    "deck_id": deck.id,
                    "deck_name": deck.name,
                    "is_new": is_new,
                    "message": f"Paquet '{deck.name}' {'créé avec succès' if is_new else 'existant récupéré'}.",
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur create_deck : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la création du paquet : {e}"}, ensure_ascii=False)

    @staticmethod
    def create_note(
        note_type_name: str,
        fields_json: str,
        deck_name: str,
        tags: str = "",
    ) -> str:
        """Propose une note au Garde-Fou et retourne outcome, patch_id et métadonnées éventuelles du bundle."""
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        try:
            nt, deck, sanitized_fields, warnings = _validate_note_creation_data(
                note_type_name=note_type_name,
                deck_name=deck_name,
                fields_input=fields_json,
            )

            tags_list = split_tag_tokens(tags)

            first_field_name = next(iter(sanitized_fields.keys()), "Front")
            first_val = sanitized_fields.get(first_field_name, "")

            diff_payload = {
                "type": "note_create",
                "note_type_name": nt.name,
                "note_type_id": nt.id,
                "deck_name": deck.name,
                "deck_id": deck.id,
                "fields": sanitized_fields,
                "tags": tags_list,
                "warnings": warnings,
                "modified": {
                    "Front": first_val,
                    "fields": sanitized_fields,
                    "deck": deck.name,
                    "note_type": nt.name,
                    "tags": tags_list,
                    "warnings": warnings,
                },
                "title": f"Création de Note dans '{deck.name}' ({nt.name})",
                "explanation": f"Proposition de création d'une note dans le paquet '{deck.name}' avec le type de note '{nt.name}'.",
            }

            patch = StagedPatchRegistry.create_patch(
                patch_type="note_create",
                diff_payload=diff_payload,
            )

            return json.dumps(
                {
                    "status": "staged",
                    **StagedPatchRegistry.staged_result_metadata(patch),
                    "note_type": nt.name,
                    "deck": deck.name,
                    "fields": sanitized_fields,
                    "warnings": warnings,
                    "message": f"Proposition de création de note enregistrée sous le patch {patch.patch_id}. En attente de validation humaine.",
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur create_note : %s", e)
            return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)

    @staticmethod
    def create_notes_batch(
        notes_json: str,
        default_deck: str = "",
        default_note_type: str = "",
        default_tags: str = "",
    ) -> str:
        """Propose la création d'un lot de notes via un StagedPatch groupé atomique (Two-Phase Commit, validation Tout-ou-Rien).

        Plafond dur de sécurité : maximum 100 notes et 32 000 caractères par appel (bornes cumulatives).
        Recommandation : fractionner en sous-lots de 5 à 8 notes (≈ 8 000 caractères) sur un Staged Bundle ouvert.
        """
        from ankidraft.services.ai.mcp_batch_safeguard import MCPBatchSafeguard
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        try:
            notes_raw, err_json = MCPBatchSafeguard.validate_batch_payload("create_notes_batch", notes_json)
            if err_json is not None or notes_raw is None:
                return err_json or json.dumps({"status": "error", "message": "Échec de validation du lot."}, ensure_ascii=False)

            if not notes_raw:
                return json.dumps(
                    {"status": "error", "message": "notes_json doit être une liste JSON non vide de notes."},
                    ensure_ascii=False,
                )

            def_tags_list = split_tag_tokens(default_tags)

            validated_notes: list[dict[str, Any]] = []
            all_warnings: list[str] = []

            # Validation Tout-ou-Rien
            for idx, item in enumerate(notes_raw, 1):
                if not isinstance(item, dict):
                    return json.dumps({"status": "error", "message": f"Note #{idx} invalide : chaque élément doit être un objet JSON."}, ensure_ascii=False)

                nt_name = str(item.get("note_type") or item.get("note_type_name") or default_note_type).strip()
                dk_name = str(item.get("deck") or item.get("deck_name") or default_deck).strip()
                fields_val = item.get("fields") or item.get("content_dict") or {}

                try:
                    nt_obj, dk_obj, sanitized_fields, warnings = _validate_note_creation_data(
                        note_type_name=nt_name,
                        deck_name=dk_name,
                        fields_input=fields_val,
                    )
                except ValueError as err:
                    return json.dumps({"status": "error", "message": f"Note #{idx} invalide : {err}"}, ensure_ascii=False)

                item_tags = item.get("tags")
                combined_tags = list(def_tags_list) if item_tags is None else list(dict.fromkeys(def_tags_list + split_tag_tokens(item_tags)))

                validated_notes.append(
                    {
                        "note_type": nt_obj.name,
                        "deck": dk_obj.name,
                        "fields": sanitized_fields,
                        "tags": combined_tags,
                        "warnings": warnings,
                    }
                )
                if warnings:
                    all_warnings.extend([f"Note #{idx} : {w}" for w in warnings])

            diff_payload = {
                "type": "batch_note_create",
                "notes": validated_notes,
                "count": len(validated_notes),
                "default_deck": default_deck,
                "default_note_type": default_note_type,
                "default_tags": def_tags_list,
                "warnings": all_warnings,
                "modified": {
                    "notes": validated_notes,
                    "count": len(validated_notes),
                    "warnings": all_warnings,
                },
                "title": f"Création par lot de {len(validated_notes)} note(s)",
                "explanation": f"Proposition de création groupée de {len(validated_notes)} notes via Two-Phase Commit atomique.",
            }

            patch = StagedPatchRegistry.create_patch(
                patch_type="batch_note_create",
                diff_payload=diff_payload,
            )

            return json.dumps(
                {
                    "status": "staged",
                    "patch_id": patch.patch_id,
                    "count": len(validated_notes),
                    "warnings": all_warnings,
                    "message": f"Proposition de création de {len(validated_notes)} note(s) enregistrée sous le patch {patch.patch_id}. En attente de validation humaine.",
                },
                ensure_ascii=False,
                indent=2,
            )

        except Exception as e:
            logger.error("Erreur create_notes_batch : %s", e)
            return json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False)
