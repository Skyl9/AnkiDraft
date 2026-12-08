"""Mixin du domaine MCP : staged patches."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    CardModel,
    DeckModel,
    NoteModel,
    NoteTypeModel,
    NoteVersionModel,
    db,
    fn,
    json,
    robust_json_loads,
    uuid,
)

logger = logging.getLogger(__name__)


def _patch_error(message: str) -> str:
    return json.dumps({"status": "error", "message": message}, ensure_ascii=False)


def _parse_patch_payload(cls: type[Any], patch_json: str) -> dict[str, Any] | str:
    if not patch_json or not patch_json.strip():
        return {}
    try:
        loaded = robust_json_loads(patch_json)
    except Exception:
        return {}
    if not isinstance(loaded, dict):
        return {}
    patch_id = str(loaded.get("patch_id", "")).strip()
    if "patch_id" in loaded and len(loaded) <= 2 and patch_id:
        return cls.preview_and_apply_patch(patch_id)
    return loaded


def _normalize_patch_type(parsed: dict[str, Any], requested: str) -> str:
    patch_type = str(parsed.get("type") or requested or "").lower().strip()
    aliases = {"note": "card", "card_refactor": "card", "card_split": "split", "note_type": "model", "model_refactor": "model"}
    return aliases.get(patch_type, patch_type)


def _patch_note_id(parsed: dict[str, Any], target_id: int) -> int:
    metadata = parsed.get("metadata")
    metadata_dict = metadata if isinstance(metadata, dict) else {}
    raw_id = parsed.get("note_id") or parsed.get("target_id") or metadata_dict.get("note_id") or target_id
    try:
        return int(raw_id) if raw_id is not None else 0
    except (ValueError, TypeError):
        return 0


def _patch_modified_value(parsed: dict[str, Any], patch_data_json: str) -> Any:
    modified = parsed.get("modified")
    if modified is None and patch_data_json:
        try:
            return robust_json_loads(patch_data_json)
        except Exception:
            return patch_data_json
    return modified


def _patch_model_name(parsed: dict[str, Any], target_name: str) -> str:
    metadata = parsed.get("metadata")
    metadata_name = metadata.get("note_type_name", "") if isinstance(metadata, dict) else ""
    return str(parsed.get("note_type_name") or parsed.get("model_name") or target_name or metadata_name)


def _apply_card_patch(n_id: int, modified: Any) -> str:
    if not n_id or n_id <= 0:
        return json.dumps(
            {
                "status": "error",
                "message": "ID de note invalide pour l'application d'un patch de type 'card'.",
            },
            ensure_ascii=False,
        )

    note = NoteModel.get_or_none(NoteModel.id == n_id)
    if not note:
        return json.dumps(
            {
                "status": "error",
                "message": f"Note #{n_id} introuvable en base SQLite.",
            },
            ensure_ascii=False,
        )

    active_v = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
    prev_v_num = active_v.version_number if active_v else 0
    if active_v:
        active_v.is_active = False
        active_v.save()

    new_v_num = (note.versions.select(fn.MAX(NoteVersionModel.version_number)).scalar() or prev_v_num or 1) + 1
    content_str = json.dumps(modified, ensure_ascii=False) if isinstance(modified, dict | list) else str(modified)

    NoteVersionModel.create(
        note=note,
        version_number=new_v_num,
        content=content_str,
        source="consultant_apply_patch",
        is_active=True,
    )

    return json.dumps(
        {
            "status": "applied",
            "type": "card",
            "note_id": note.id,
            "version_number": new_v_num,
            "previous_version_number": prev_v_num,
            "message": f"Patch appliqué avec succès sur la Note #{note.id} (Version {new_v_num} active).",
        },
        ensure_ascii=False,
        indent=2,
    )


def _apply_split_patch(n_id: int, modified: Any) -> str:
    if not n_id or n_id <= 0:
        return json.dumps(
            {
                "status": "error",
                "message": "ID de note invalide pour l'application d'une scission ('split').",
            },
            ensure_ascii=False,
        )

    note = NoteModel.get_or_none(NoteModel.id == n_id)
    if not note:
        return json.dumps(
            {
                "status": "error",
                "message": f"Note #{n_id} introuvable pour la scission.",
            },
            ensure_ascii=False,
        )

    cards_list = modified if isinstance(modified, list) else []
    if not cards_list and isinstance(modified, dict):
        cards_list = [modified]

    if not cards_list:
        return json.dumps(
            {
                "status": "error",
                "message": "Données des nouvelles cartes manquantes ou vides pour la scission.",
            },
            ensure_ascii=False,
        )

    card_rel = note.cards.first()
    target_deck = card_rel.deck if card_rel else DeckModel.select().first()
    created_note_ids: list[int] = []

    for c_data in cards_list:
        guid = str(uuid.uuid4())[:12]
        new_note = NoteModel.create(
            guid=guid,
            note_type=note.note_type,
            tags=note.tags,
            status="pending",
        )
        c_str = json.dumps(c_data, ensure_ascii=False) if isinstance(c_data, dict | list) else str(c_data)
        NoteVersionModel.create(
            note=new_note,
            version_number=1,
            content=c_str,
            source="consultant_split",
            is_active=True,
        )
        if target_deck:
            CardModel.create(note=new_note, deck=target_deck, template_index=0)
        created_note_ids.append(new_note.id)

    note.status = "archived"
    note.save()

    return json.dumps(
        {
            "status": "applied",
            "type": "split",
            "parent_note_id": note.id,
            "created_notes_count": len(created_note_ids),
            "created_note_ids": created_note_ids,
            "new_note_ids": created_note_ids,
            "message": f"Note #{note.id} scindée en {len(created_note_ids)} cartes atomiques (notes #{', #'.join(map(str, created_note_ids))}). Note d'origine archivée.",
        },
        ensure_ascii=False,
        indent=2,
    )


def _apply_model_patch(n_id: int, modified: Any, model_name: str) -> str:
    nt = None
    if model_name:
        nt = NoteTypeModel.get_or_none(NoteTypeModel.name == str(model_name).strip())
    if not nt and n_id and n_id > 0:
        nt = NoteTypeModel.get_or_none(NoteTypeModel.id == n_id)

    if not nt:
        return json.dumps(
            {
                "status": "error",
                "message": f"Modèle de carte '{model_name or n_id}' introuvable.",
            },
            ensure_ascii=False,
        )

    if isinstance(modified, dict):
        if "css_style" in modified:
            nt.css_style = str(modified["css_style"])
        if "fields_schema" in modified:
            nt.fields_schema = json.dumps(modified["fields_schema"], ensure_ascii=False) if isinstance(modified["fields_schema"], list) else str(modified["fields_schema"])
        if "templates" in modified:
            nt.templates = json.dumps(modified["templates"], ensure_ascii=False) if isinstance(modified["templates"], list) else str(modified["templates"])
        if "description" in modified:
            nt.description = str(modified["description"])
    elif isinstance(modified, str):
        nt.css_style = modified

    nt.save()
    return json.dumps(
        {
            "status": "applied",
            "type": "model",
            "note_type_name": nt.name,
            "note_type_id": nt.id,
            "message": f"Modèle de carte '{nt.name}' mis à jour avec succès en BDD.",
        },
        ensure_ascii=False,
        indent=2,
    )


def _apply_css_patch(n_id: int, modified: Any, model_name: str, parsed_patch: dict[str, Any]) -> str:
    nt = None
    if model_name:
        nt = NoteTypeModel.get_or_none(NoteTypeModel.name == str(model_name).strip())
    if not nt and n_id and n_id > 0:
        nt = NoteTypeModel.get_or_none(NoteTypeModel.id == n_id)
    if not nt:
        nt = NoteTypeModel.select().first()

    if not nt:
        return json.dumps(
            {
                "status": "error",
                "message": "Aucun modèle de carte trouvé pour appliquer le CSS.",
            },
            ensure_ascii=False,
        )

    snippet = str(modified) if modified is not None else ""
    if isinstance(parsed_patch.get("metadata"), dict) and "snippet" in parsed_patch["metadata"]:
        snippet = str(parsed_patch["metadata"]["snippet"])

    current_css = nt.css_style or ""
    if snippet not in current_css:
        nt.css_style = current_css + f"\n\n/* Appliqué par Consultant IA */\n{snippet}"
    else:
        nt.css_style = snippet

    nt.save()
    return json.dumps(
        {
            "status": "applied",
            "type": "css",
            "note_type_name": nt.name,
            "message": f"Style CSS appliqué au modèle '{nt.name}'.",
        },
        ensure_ascii=False,
        indent=2,
    )


def _unsupported_patch(p_type: str) -> str:
    return json.dumps(
        {
            "status": "error",
            "message": f"Type de patch non supporté : '{p_type}'.",
        },
        ensure_ascii=False,
    )


class StagedPatchesMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def preview_and_apply_patch(patch_id: str) -> str:
        """Valide et applique un patch chirurgical en attente (Two-Phase Commit) après vérification optimiste de l'intégrité de version."""
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        result = StagedPatchRegistry.apply_staged_patch(patch_id.strip())
        return json.dumps(result, ensure_ascii=False, indent=2)

    @staticmethod
    def abort_staged_patch(patch_id: str, reason: str = "") -> str:
        """Annule un patch staged précis sans purger son bundle ni ses patches frères."""
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        result = StagedPatchRegistry.abort_staged_patch(patch_id.strip(), reason=reason)
        return json.dumps(result, ensure_ascii=False, indent=2)

    @classmethod
    def apply_patch(
        cls,
        patch_json: str = "",
        patch_type: str = "",
        target_id: int = 0,
        target_name: str = "",
        patch_data_json: str = "{}",
        explanation: str = "",
    ) -> str:
        """Applique un diff ou une modification validée en base SQLite avec rollback versionné.

        Prend en charge les types : 'card', 'split', 'model', 'css'.
        """
        try:
            if patch_json and isinstance(patch_json, str) and patch_json.strip().startswith("patch_"):
                return cls.preview_and_apply_patch(patch_json.strip())

            parsed_patch = _parse_patch_payload(cls, patch_json)
            if isinstance(parsed_patch, str):
                return parsed_patch
            p_type = _normalize_patch_type(parsed_patch, patch_type)
            if not p_type:
                return _patch_error("Type de patch manquant ou non reconnu. Types supportés: 'card', 'split', 'model', 'css'.")

            n_id = _patch_note_id(parsed_patch, target_id)
            modified = _patch_modified_value(parsed_patch, patch_data_json)
            model_name = _patch_model_name(parsed_patch, target_name)
            with db.atomic():
                if p_type == "card":
                    return _apply_card_patch(n_id, modified)
                if p_type == "split":
                    return _apply_split_patch(n_id, modified)
                if p_type == "model":
                    return _apply_model_patch(n_id, modified, model_name)
                if p_type == "css":
                    return _apply_css_patch(n_id, modified, model_name, parsed_patch)
                return _unsupported_patch(p_type)
        except Exception as e:
            logger.error("Erreur apply_patch : %s", e)
            return _patch_error(f"Erreur lors de l'application du patch : {e}")
