"""Mixin du domaine MCP : cards proposals."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    CardModel,
    DeckModel,
    NoteModel,
    NoteVersionModel,
    json,
    parse_note_tags,
    robust_json_loads,
    split_tag_tokens,
)

logger = logging.getLogger(__name__)


def _stage_card_refactor_item(item: Any, index: int, bundle_id: str, reason: str) -> tuple[dict[str, Any] | None, str | None]:
    from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

    if not isinstance(item, dict):
        return None, f"Élément #{index} ignoré car il ne s'agit pas d'un objet JSON valide."

    raw_note_id = item.get("note_id", item.get("id"))
    try:
        note_id = int(raw_note_id) if raw_note_id is not None else 0
    except (ValueError, TypeError):
        note_id = 0
    if note_id <= 0:
        return None, f"Élément #{index} ignoré : 'note_id' manquant ou invalide ({raw_note_id})."

    note = NoteModel.get_or_none(NoteModel.id == note_id)
    if not note:
        return None, f"Note #{note_id} introuvable en base."

    active_version = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
    original_content = active_version.content if active_version else "{}"
    try:
        original_fields = robust_json_loads(original_content)
    except Exception:
        original_fields = {"Front": original_content}

    note_type = note.note_type
    model_name = note_type.name if note_type else "Inconnu"
    schema = _note_fields_schema(note_type)
    new_fields = _requested_card_fields(item)
    unknown_fields = [key for key in new_fields if key not in schema] if schema else []
    if unknown_fields:
        return None, f"Note #{note_id} rejetée : champ(s) inconnu(s) {unknown_fields} non déclaré(s) dans le modèle '{model_name}' (champs déclarés : {schema})."

    modified_fields = dict(original_fields)
    modified_fields.update(new_fields)
    current_tags = parse_note_tags(note.tags)
    modified_tags = _requested_card_tags(item, current_tags)
    patch = StagedPatchRegistry.create_patch(
        patch_type="card",
        target_id=note.id,
        original_version_id=active_version.id if active_version else None,
        diff_payload={
            "type": "card",
            "note_id": note.id,
            "model_name": model_name,
            "fields_schema": schema,
            "title": f"Refactorisation — Note #{note.id} ({model_name})",
            "original": original_fields,
            "modified": modified_fields,
            "original_tags": current_tags,
            "modified_tags": modified_tags,
            "explanation": str(item.get("explanation") or reason),
            "metadata": {"note_id": note.id, "model_name": model_name},
        },
        bundle_id=bundle_id,
    )
    return {"patch_id": patch.patch_id, "note_id": note.id, "step_order": patch.step_order}, None


def _note_fields_schema(note_type: Any) -> list[str]:
    if not note_type or not note_type.fields_schema:
        return []
    try:
        raw_schema = robust_json_loads(note_type.fields_schema)
        return list(raw_schema) if isinstance(raw_schema, list) else [str(raw_schema)]
    except Exception:
        return [str(note_type.fields_schema)]


def _requested_card_fields(item: dict[str, Any]) -> dict[str, Any]:
    raw_fields = item.get("fields", item.get("modified_fields", item.get("new_fields", {})))
    if isinstance(raw_fields, str):
        try:
            parsed_fields = robust_json_loads(raw_fields)
            return parsed_fields if isinstance(parsed_fields, dict) else {}
        except Exception:
            return {"Front": raw_fields}
    return dict(raw_fields) if isinstance(raw_fields, dict) else {}


def _requested_card_tags(item: dict[str, Any], current_tags: list[str]) -> list[str]:
    if "tags" in item:
        raw_tags = item["tags"]
        return split_tag_tokens(raw_tags) if raw_tags is not None else list(current_tags)
    tags = set(current_tags)
    tags.update(split_tag_tokens(item.get("add_tags")))
    tags.difference_update(split_tag_tokens(item.get("remove_tags")))
    return sorted(tags)


def _find_notes_for_criteria(query: str) -> list[NoteModel]:
    normalized = query.lower()
    if normalized.startswith("deck:"):
        return _find_notes_in_deck(query[5:].strip())
    if normalized.startswith("tag:"):
        return list(NoteModel.select().where(NoteModel.tags.contains(query[4:].strip())).limit(15))
    if normalized in ("leeches", "sangsues", "sangsue"):
        return list(NoteModel.select().join(CardModel).where(CardModel.lapses >= 4).distinct().order_by(CardModel.lapses.desc()).limit(15))
    if normalized in ("verbose", "verbeux", "surcharge"):
        return _find_verbose_notes()
    return _find_full_text_notes(query)


def _find_notes_in_deck(deck_name: str) -> list[NoteModel]:
    deck = DeckModel.get_or_none(DeckModel.name == deck_name)
    if not deck:
        raise ValueError(f"Le paquet '{deck_name}' n'existe pas.")
    return list(NoteModel.select().join(CardModel).where(CardModel.deck == deck).distinct().limit(15))


def _find_verbose_notes() -> list[NoteModel]:
    matches: list[NoteModel] = []
    for note in NoteModel.select().limit(100):
        version = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
        if version and version.content and (len(version.content) > 200 or len(version.content.split()) > 30):
            matches.append(note)
            if len(matches) >= 15:
                break
    return matches


def _find_full_text_notes(query: str) -> list[NoteModel]:
    matches: list[NoteModel] = []
    try:
        from ankidraft.services.search.fts_service import FTSService

        results = FTSService.search(query, limit=15)
        if results:
            note_ids = [result.note_id for result in results]
            matches = list(NoteModel.select().where(NoteModel.id.in_(note_ids)))
    except Exception as error:
        logger.debug("FTSService indisponible : %s", error)
    if matches:
        return matches

    for note in NoteModel.select().limit(200):
        version = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
        if version and version.content and query.lower() in version.content.lower():
            matches.append(note)
            if len(matches) >= 15:
                break
    return matches


def _condensed_card_sample(notes: list[NoteModel]) -> list[dict[str, Any]]:
    return [_condensed_note(note) for note in notes[:15]]


def _condensed_note(note: NoteModel) -> dict[str, Any]:
    version = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
    fields: Any = {}
    if version and version.content:
        try:
            fields = robust_json_loads(version.content)
        except Exception:
            fields = {"Front": version.content}
    cards = list(note.cards)
    deck_name = cards[0].deck.name if cards and cards[0].deck else "Sans paquet"
    return {
        "note_id": note.id,
        "guid": note.guid,
        "active_version_id": version.id if version else None,
        "model_name": note.note_type.name if note.note_type else "Inconnu",
        "deck": deck_name,
        "tags": note.tags or "",
        "fields": fields,
        "srs": {
            "lapses": max((card.lapses or 0 for card in cards), default=0),
            "ivl": max((getattr(card, "ivl", 0) or 0 for card in cards), default=0),
            "reps": max((card.reps or 0 for card in cards), default=0),
        },
    }


def _format_refactor_sample(query: str, instruction: str, sample: list[dict[str, Any]]) -> str:
    instruction_header = f"- Consigne de refactorisation : « {instruction} »\n" if instruction else ""
    return (
        f"✂️ Échantillon de Cartes pour Refactorisation ({len(sample)} notes sélectionnées) :\n"
        f"- Critère : '{query}'\n{instruction_header}"
        "- Mode d'action : Analyse chaque carte et formule une proposition chirurgicale :\n"
        "  1. Pour modifier in-place : appelle `propose_card_refactor(note_id=<id>, new_fields_json='...', explanation='...')`\n"
        "  2. Pour scinder une carte dense : appelle `propose_card_split(note_id=<id>, new_cards_json='[...]', explanation='...')`\n"
        "  (Ces appels créent un StagedPatch sécurisé soumis à validation humaine)\n\n"
        "### ÉCHANTILLON CONDENSÉ (JSON) :\n" + json.dumps(sample, ensure_ascii=False, indent=2)
    )


def _open_refactor_bundle(title: str, reason: str, count: int) -> tuple[str, bool, str]:
    from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

    clean_title = title.strip() or f"Refactorisation groupée ({count} cartes)"
    clean_reason = reason.strip() or "Refactorisation par lot de cartes"
    bundle_id = StagedPatchRegistry.get_active_bundle_id()
    auto_seal = bundle_id is None
    if bundle_id is None:
        bundle_id = StagedPatchRegistry.begin_bundle(title=clean_title, explanation=clean_reason)
    return bundle_id, auto_seal, clean_reason


def _stage_refactor_batch(items: list[Any], bundle_id: str, reason: str) -> tuple[list[dict[str, Any]], list[str]]:
    staged: list[dict[str, Any]] = []
    warnings: list[str] = []
    for index, item in enumerate(items, start=1):
        patch, warning = _stage_card_refactor_item(item, index, bundle_id, reason)
        if warning:
            warnings.append(warning)
        if patch:
            staged.append(patch)
    return staged, warnings


def _refactor_batch_result(bundle_id: str, staged: list[dict[str, Any]], requested: int, warnings: list[str]) -> str:
    return json.dumps(
        {
            "status": "staged",
            "bundle_id": bundle_id,
            "total_staged": len(staged),
            "total_requested": requested,
            "warnings": warnings,
            "patches": staged,
            "message": (f"Lot de {len(staged)} carte(s) enregistré avec succès dans le bundle '{bundle_id}' (Two-Phase Commit). Examinez et validez dans l'onglet Garde-Fou ou via apply_bundle_all."),
        },
        ensure_ascii=False,
        indent=2,
    )


def _abort_refactor_bundle(bundle_id: str | None) -> None:
    if not bundle_id:
        return
    from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

    try:
        StagedPatchRegistry.abort_bundle(bundle_id)
    except Exception:
        logger.debug("Échec du nettoyage du bundle MCP %s", bundle_id, exc_info=True)


def _find_card_note(note_id: int, fields: Any) -> NoteModel | None:
    note = NoteModel.get_or_none(NoteModel.id == note_id) if note_id > 0 else None
    if note or not isinstance(fields, dict):
        return note
    hint = str(fields.get("Front", fields.get("Recto", ""))).strip()
    if not hint:
        return None
    for candidate in NoteModel.select().order_by(NoteModel.id.desc()).limit(50):
        version = candidate.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
        if version and version.content and (hint[:20].lower() in version.content.lower() or hint in version.content):
            return candidate
    return None


def _normalize_card_fields(raw_content: str) -> dict[str, Any]:
    try:
        fields = robust_json_loads(raw_content)
    except Exception:
        fields = {"Front": raw_content}
    return fields if isinstance(fields, dict) else {"Front": str(fields)}


def _propose_card_fields_schema(note_type: Any) -> Any:
    schema: Any = []
    if note_type and note_type.fields_schema:
        try:
            schema = robust_json_loads(note_type.fields_schema)
        except Exception:
            schema = [note_type.fields_schema]
    return schema


def _merge_card_fields(original: dict[str, Any], updated: Any) -> dict[str, Any]:
    if isinstance(updated, dict):
        return {**original, **updated}
    return {**original, "Front": str(updated)} if updated is not None else dict(original)


def _create_card_refactor_response(
    note: NoteModel,
    active_version: NoteVersionModel | None,
    original: dict[str, Any],
    modified: dict[str, Any],
    explanation: str,
) -> str:
    from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

    note_type = note.note_type
    model_name = note_type.name if note_type else "Inconnu"
    schema = _propose_card_fields_schema(note_type)
    title = f"Proposition de Refactorisation — Note #{note.id} ({model_name})"
    reason = explanation or "Amélioration de la clarté et concision."
    patch = StagedPatchRegistry.create_patch(
        patch_type="card",
        target_id=note.id,
        original_version_id=active_version.id if active_version else None,
        diff_payload={
            "type": "card",
            "note_id": note.id,
            "model_name": model_name,
            "fields_schema": schema,
            "title": title,
            "original": original,
            "modified": modified,
            "explanation": reason,
            "metadata": {"note_id": note.id, "model_name": model_name},
        },
    )
    return json.dumps(
        {
            "status": "staged_diff",
            **StagedPatchRegistry.staged_result_metadata(patch),
            "type": "card",
            "note_id": note.id,
            "model_name": model_name,
            "fields_schema": schema,
            "title": title,
            "original": original,
            "modified": modified,
            "explanation": reason,
            "metadata": {"note_id": note.id, "model_name": model_name, "patch_id": patch.patch_id},
        },
        ensure_ascii=False,
        indent=2,
    )


class CardsProposalsMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def propose_card_refactor(note_id: int, new_fields_json: str, explanation: str = "") -> str:
        """Garde-fou : Propose une modification de carte sous forme de Diff sans l'écrire immédiatement en BDD.

        L'utilisateur visualisera le diff et validera l'application dans l'inspecteur.
        """
        try:
            updated_fields = robust_json_loads(new_fields_json) if isinstance(new_fields_json, str) else new_fields_json
            note = _find_card_note(note_id, updated_fields)
            if not note:
                return f"Erreur : La note #{note_id} n'a pas été trouvée. Utilise l'outil find_cards_by_content(query='...') ou get_cards_by_deck_or_tag pour trouver l'ID exact de la note."

            active_version = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
            original = _normalize_card_fields(active_version.content if active_version else "{}")
            modified = _merge_card_fields(original, updated_fields)
            return _create_card_refactor_response(note, active_version, original, modified, explanation)
        except Exception as e:
            logger.error("Erreur propose_card_refactor : %s", e)
            return f"Erreur lors de la préparation du diff de refactorisation : {e}"

    @staticmethod
    def propose_cards_batch_refactor(refactors_json: str | list[dict[str, Any]], title: str = "", reason: str = "") -> str:
        """Garde-fou : Propose la refactorisation atomique d'un lot de cartes sous forme de Staged Bundle multi-étapes.

        Plafond dur de sécurité : maximum 100 cartes et 32 000 caractères par appel (bornes cumulatives).
        Recommandation : fractionner en sous-lots de 5 à 8 cartes (≈ 8 000 caractères) sur un Staged Bundle ouvert.
        """
        from ankidraft.services.ai.mcp_batch_safeguard import MCPBatchSafeguard
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        bundle_id: str | None = None
        auto_seal = False
        try:
            items, error = MCPBatchSafeguard.validate_batch_payload("propose_cards_batch_refactor", refactors_json)
            if error is not None or items is None:
                return error or json.dumps({"status": "error", "message": "Échec de validation du lot."}, ensure_ascii=False)
            if not items:
                return json.dumps({"status": "error", "message": "La liste des cartes à refactoriser est vide."}, ensure_ascii=False, indent=2)

            bundle_id, auto_seal, clean_reason = _open_refactor_bundle(title, reason, len(items))
            staged, warnings = _stage_refactor_batch(items, bundle_id, clean_reason)
            if not staged:
                if auto_seal:
                    _abort_refactor_bundle(bundle_id)
                return json.dumps(
                    {"status": "error", "message": "Aucune carte valide n'a pu être préparée dans le lot.", "total_staged": 0, "total_requested": len(items), "warnings": warnings},
                    ensure_ascii=False,
                    indent=2,
                )
            if auto_seal:
                StagedPatchRegistry.commit_bundle(bundle_id)
            return _refactor_batch_result(bundle_id, staged, len(items), warnings)
        except Exception as e:
            if auto_seal:
                _abort_refactor_bundle(bundle_id)
            logger.error("Erreur propose_cards_batch_refactor : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la préparation de la refactorisation par lot : {e}"},
                ensure_ascii=False,
                indent=2,
            )

    @staticmethod
    def propose_card_split(note_id: int, new_cards_json: str, explanation: str = "") -> str:
        """Garde-fou : Propose de scinder une carte dense en plusieurs cartes atomiques sans écriture directe."""
        try:
            note = NoteModel.get_or_none(NoteModel.id == note_id)
            if not note:
                return f"Erreur : La note #{note_id} n'a pas été trouvée."

            active_v = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
            orig_content = active_v.content if active_v else "{}"

            try:
                orig_dict = robust_json_loads(orig_content)
            except Exception:
                orig_dict = {"Front": orig_content}

            new_cards = robust_json_loads(new_cards_json) if isinstance(new_cards_json, str) else new_cards_json

            from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

            patch_diff = {
                "type": "split",
                "note_id": note.id,
                "title": f"Proposition de Scission Atomique — Note #{note.id}",
                "original": orig_dict,
                "modified": new_cards,
                "explanation": explanation or f"Scission en {len(new_cards)} cartes atomiques (Règle d'atomicité Wozniak).",
            }
            patch = StagedPatchRegistry.create_patch(
                patch_type="split",
                target_id=note.id,
                original_version_id=active_v.id if active_v else None,
                diff_payload=patch_diff,
            )

            staged_payload = {
                "status": "staged_diff",
                "patch_id": patch.patch_id,
                "type": "split",
                "note_id": note.id,
                "title": f"Proposition de Scission Atomique — Note #{note.id}",
                "original": orig_dict,
                "modified": new_cards,
                "explanation": explanation or f"Scission en {len(new_cards)} cartes atomiques (Règle d'atomicité Wozniak).",
                "metadata": {"note_id": note.id, "patch_id": patch.patch_id},
            }

            return json.dumps(staged_payload, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error("Erreur propose_card_split : %s", e)
            return f"Erreur lors de la préparation de la scission : {e}"

    @staticmethod
    def propose_card_deletion(note_id: int, reason: str = "") -> str:
        """Garde-fou : Propose la suppression définitive d'une note et de ses cartes filles sous Two-Phase Commit."""
        from ankidraft.database.models import CardModel, NoteModel, NoteVersionModel
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        try:
            note = NoteModel.get_or_none(NoteModel.id == note_id)
            if not note:
                return json.dumps(
                    {"status": "error", "message": f"Note #{note_id} introuvable en base."},
                    ensure_ascii=False,
                    indent=2,
                )

            active_v = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
            orig_v_id = active_v.id if active_v else None

            cards_count = CardModel.select().where(CardModel.note == note).count()
            first_field = ""
            if active_v and active_v.content:
                try:
                    c_dict = json.loads(active_v.content)
                    if isinstance(c_dict, dict) and c_dict:
                        first_field = str(next(iter(c_dict.values())))
                    elif isinstance(c_dict, str):
                        first_field = c_dict
                except Exception:
                    first_field = str(active_v.content)

            tags = note.tags or ""

            diff_payload = {
                "status": "staged_diff",
                "type": "note_delete",
                "title": f"Suppression de la note #{note_id}",
                "explanation": reason or f"Demande de suppression de la note #{note_id} et de ses {cards_count} carte(s) fille(s).",
                "note_id": note_id,
                "note_ids": [note_id],
                "cards_count": cards_count,
                "preview": first_field[:80],
                "reason": reason,
                "tags": tags,
            }

            patch = StagedPatchRegistry.create_patch(
                patch_type="note_delete",
                target_id=note_id,
                original_version_id=orig_v_id,
                diff_payload=diff_payload,
            )

            return json.dumps(
                {
                    "status": "staged",
                    "patch_id": patch.patch_id,
                    "patch_type": "note_delete",
                    "note_id": note_id,
                    "cards_count": cards_count,
                    "reason": reason,
                    "message": (f"Suppression de la note #{note_id} enregistrée sous le patch {patch.patch_id} (Two-Phase Commit). Validez dans le Garde-Fou ou via preview_and_apply_patch."),
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur propose_card_deletion : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la préparation de la suppression : {e}"}, ensure_ascii=False, indent=2)

    @staticmethod
    def propose_batch_card_deletion(note_ids_json: str, reason: str = "") -> str:
        """Garde-fou : Propose la suppression groupée d'un lot de notes sous Two-Phase Commit."""
        from ankidraft.database.models import CardModel, NoteModel
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry
        from ankidraft.services.cards.bulk_hygiene_service import parse_id_list

        try:
            target_ids = parse_id_list(note_ids_json)
            if not target_ids:
                return json.dumps(
                    {"status": "error", "message": "Aucun identifiant de note valide fourni."},
                    ensure_ascii=False,
                    indent=2,
                )

            existing_notes = list(NoteModel.select().where(NoteModel.id.in_(target_ids)))
            if not existing_notes:
                return json.dumps(
                    {"status": "error", "message": "Aucune des notes spécifiées n'existe en base."},
                    ensure_ascii=False,
                    indent=2,
                )

            existing_ids = [n.id for n in existing_notes]
            total_cards = CardModel.select().where(CardModel.note.in_(existing_notes)).count()

            diff_payload = {
                "status": "staged_diff",
                "type": "batch_note_delete",
                "title": f"Suppression groupée de {len(existing_ids)} note(s)",
                "explanation": reason or f"Demande de suppression groupée de {len(existing_ids)} note(s) et {total_cards} carte(s) associées.",
                "note_ids": existing_ids,
                "cards_count": total_cards,
                "reason": reason,
            }

            patch = StagedPatchRegistry.create_patch(
                patch_type="batch_note_delete",
                target_id=existing_ids[0],
                diff_payload=diff_payload,
            )

            return json.dumps(
                {
                    "status": "staged",
                    "patch_id": patch.patch_id,
                    "patch_type": "batch_note_delete",
                    "notes_count": len(existing_ids),
                    "note_ids": existing_ids,
                    "cards_count": total_cards,
                    "reason": reason,
                    "message": (
                        f"Suppression groupée de {len(existing_ids)} note(s) enregistrée sous le patch {patch.patch_id} (Two-Phase Commit). Validez dans le Garde-Fou ou via preview_and_apply_patch."
                    ),
                },
                ensure_ascii=False,
                indent=2,
            )
        except Exception as e:
            logger.error("Erreur propose_batch_card_deletion : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la préparation de la suppression groupée : {e}"}, ensure_ascii=False, indent=2)

    @staticmethod
    def refactor_cards_by_criteria(query: str, instruction: str = "") -> str:
        """Extrait un échantillon condensé de cartes (max 15) selon une requête ciblée (recherche plein-texte, 'deck:Nom', 'tag:Nom', 'sangsues' / 'leeches', 'verbeux' / 'verbose').

        Guide le Consultant IA vers la formulation de StagedPatches via propose_card_refactor ou
        propose_card_split.
        """
        try:
            matched_notes = _find_notes_for_criteria(query.strip())
            if not matched_notes:
                return f"Aucune note trouvée pour le critère '{query}'."
            sample = _condensed_card_sample(matched_notes)
            return _format_refactor_sample(query, instruction, sample)
        except Exception as e:
            logger.error("Erreur refactor_cards_by_criteria : %s", e)
            if query.strip().lower().startswith("deck:"):
                return f"Erreur : {e}"
            return f"Erreur lors de l'extraction des cartes à refactoriser : {e}"
