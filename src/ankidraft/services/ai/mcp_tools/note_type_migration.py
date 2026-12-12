"""Mixin MCP pour la création et la migration contrôlée des types de note."""

from __future__ import annotations

import json
import logging
from typing import Any

from ankidraft.services.ai.mcp_tools._dependencies import NoteModel, NoteTypeModel, NoteVersionModel

logger = logging.getLogger(__name__)


def _parse_migration_note_ids(raw_ids: list[int] | str) -> tuple[list[int], str | None]:
    from ankidraft.services.cards.bulk_hygiene_service import parse_id_list

    parsed = parse_id_list(raw_ids)
    return parsed, None if parsed else "Aucun identifiant de note valide fourni."


def _resolve_migration_target(target_name: str) -> tuple[NoteTypeModel | None, str | None]:
    from ankidraft.services.cards.note_type_service import NoteTypeService

    if not target_name:
        return None, "Modèle cible non spécifié."
    try:
        return NoteTypeService.resolve_target_model(target_name), None
    except Exception as error:
        return None, str(error)


def _target_migration_templates(note_type: NoteTypeModel) -> tuple[list[str], list[dict[str, Any]]]:
    fields = ["Front", "Back"]
    if note_type.fields_schema:
        try:
            loaded = json.loads(str(note_type.fields_schema))
            if isinstance(loaded, list) and loaded:
                fields = [str(field) for field in loaded]
        except Exception:
            pass
    templates: list[dict[str, Any]] = []
    if note_type.templates:
        try:
            loaded_templates = json.loads(str(note_type.templates))
            if isinstance(loaded_templates, list):
                templates = [template for template in loaded_templates if isinstance(template, dict)]
        except Exception:
            pass
    return fields, templates


def _parse_migration_mapping(raw: dict[str, Any] | str, label: str) -> tuple[dict[str, Any] | None, str | None]:
    if not raw:
        return None, None
    if isinstance(raw, dict):
        return raw if label == "template_mapping" else {str(key): str(value).strip() if value is not None else "" for key, value in raw.items()}, None
    if not isinstance(raw, str) or not raw.strip():
        return None, None
    try:
        loaded = json.loads(raw)
    except Exception as error:
        return None, f"{label} invalide : {error}"
    if not isinstance(loaded, dict):
        return None, f"{label} doit être un dictionnaire de correspondances."
    if label == "template_mapping":
        return loaded, None
    return {str(key): str(value).strip() if value is not None else "" for key, value in loaded.items()}, None


def _collect_migration_source_data(ids: list[int], target: NoteTypeModel, target_template_count: int) -> tuple[list[NoteModel], list[str], list[str], str | None]:
    notes: list[NoteModel] = []
    source_fields: list[str] = []
    warnings: list[str] = []
    warned_sources: set[int] = set()
    for note_id in ids:
        note = NoteModel.get_or_none(NoteModel.id == note_id)
        if not note:
            return [], [], [], f"Note #{note_id} introuvable en base."
        notes.append(note)
        _collect_source_note_type(note, target, target_template_count, source_fields, warnings, warned_sources)
    return notes, source_fields, warnings, None


def _collect_source_note_type(
    note: NoteModel,
    target: NoteTypeModel,
    target_template_count: int,
    source_fields: list[str],
    warnings: list[str],
    warned_sources: set[int],
) -> None:
    source = note.note_type
    if not source or source.id in warned_sources:
        _append_source_fields(source, source_fields)
        return
    warned_sources.add(source.id)
    source_template_count = _template_count(source.templates)
    if source_template_count != target_template_count:
        warnings.append(f"Le modèle source '{source.name}' possède {source_template_count} gabarit(s) vs {target_template_count} pour '{target.name}'.")
    _append_source_fields(source, source_fields)


def _template_count(raw_templates: str | None) -> int:
    if not raw_templates:
        return 0
    try:
        templates = json.loads(str(raw_templates))
        return len(templates) if isinstance(templates, list) else 0
    except Exception:
        return 0


def _append_source_fields(note_type: NoteTypeModel | None, fields: list[str]) -> None:
    if not note_type or not note_type.fields_schema:
        return
    try:
        source_fields = json.loads(str(note_type.fields_schema))
    except Exception:
        return
    if not isinstance(source_fields, list):
        return
    for field in source_fields:
        field_name = str(field)
        if field_name not in fields:
            fields.append(field_name)


def _validate_migration_mapping(source_fields: list[str], target_fields: list[str], mapping: dict[str, Any] | None, notes: list[NoteModel]) -> tuple[bool, str, dict[str, str]]:
    from ankidraft.services.cards.note_type_service import NoteTypeService

    return NoteTypeService.validate_field_mapping(
        source_fields=source_fields,
        target_fields=target_fields,
        mapping_champs=mapping,
        sample_notes=notes,
    )


def _migration_sample_diff(
    note: NoteModel,
    target: NoteTypeModel,
    target_fields: list[str],
    mapping: dict[str, str],
    clean_cloze: bool,
) -> dict[str, Any]:
    from ankidraft.services.cards.note_type_service import NoteTypeService

    active_version = note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
    before: dict[str, Any] = {}
    if active_version and active_version.content:
        try:
            parsed = json.loads(active_version.content)
            before = parsed if isinstance(parsed, dict) else {}
        except Exception:
            before = {"Front": active_version.content}
    after = NoteTypeService.remap_fields(before, target_fields, mapping_champs=mapping)
    source = note.note_type
    if clean_cloze and not NoteTypeService.is_cloze_model(target) and source and NoteTypeService.is_cloze_model(source):
        after = {key: NoteTypeService.clean_cloze_markers(str(value)) if isinstance(value, str) else value for key, value in after.items()}
    return {"note_id": note.id, "before": before, "after": after}


def _migration_card_metrics(notes: list[NoteModel], template_count: int) -> dict[str, int]:
    counts = [len(note.cards) for note in notes]
    return {
        "preserved": sum(min(count, template_count) for count in counts),
        "created": sum(max(0, template_count - count) for count in counts),
        "deleted": sum(max(0, count - template_count) for count in counts),
    }


def _migration_mapping_error(error: str) -> str:
    return json.dumps({"status": "error", "message": error}, ensure_ascii=False)


def _field_mapping_error(message: str, target_fields: list[str], source_fields: list[str], suggested: dict[str, str]) -> str:
    return json.dumps(
        {
            "status": "error",
            "error_code": "FIELD_MAPPING_REQUIRED",
            "message": message,
            "available_target_fields": target_fields,
            "active_source_fields": source_fields,
            "suggested_mapping": suggested,
        },
        ensure_ascii=False,
        indent=2,
    )


def _stage_note_type_change(
    ids: list[int],
    target: NoteTypeModel,
    mapping: dict[str, str],
    template_mapping: dict[str, Any] | None,
    clean_cloze: bool,
    sample: dict[str, Any],
    metrics: dict[str, int],
    warnings: list[str],
) -> str:
    from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

    patch = StagedPatchRegistry.create_patch(
        patch_type="note_type_change",
        diff_payload={
            "type": "note_type_change",
            "note_ids": ids,
            "target_model": target.name,
            "target_model_id": target.id,
            "mapping_champs": mapping,
            "template_mapping": template_mapping,
            "clean_cloze": clean_cloze,
            "sample_diff": sample,
            "card_metrics": metrics,
            "warnings": warnings,
            "title": f"Proposition de Migration de {len(ids)} note(s) vers '{target.name}'",
            "explanation": f"Migration atomique de {len(ids)} note(s) vers le type de note '{target.name}'.",
        },
    )
    return json.dumps(
        {
            "status": "staged_diff",
            "patch_id": patch.patch_id,
            "type": "note_type_change",
            "count": len(ids),
            "target_model": target.name,
            "sample_diff": sample,
            "card_metrics": metrics,
            "warnings": warnings,
            "message": f"Proposition de migration de {len(ids)} note(s) vers '{target.name}' enregistrée sous le patch {patch.patch_id}. En attente de validation humaine.",
        },
        ensure_ascii=False,
        indent=2,
    )


class NoteTypeMigrationMixin:
    """Création et migration contrôlée des types de note MCP."""

    @staticmethod
    def create_note_type(
        name: str,
        fields_json: str,
        templates_json: str,
        css: str = "",
        description: str = "",
        on_conflict: str = "error",
    ) -> str:
        """Propose la création d'un type de note complet via un StagedPatch (Two-Phase Commit). Rien n'est écrit directement en BDD."""
        try:
            from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry
            from ankidraft.services.cards.note_type_service import NoteTypeService

            name_clean = name.strip()
            if not name_clean:
                return json.dumps({"status": "error", "message": "Le nom du type de note ne peut pas être vide."}, ensure_ascii=False)

            try:
                fields = json.loads(fields_json) if isinstance(fields_json, str) else fields_json
                if not isinstance(fields, list):
                    return json.dumps({"status": "error", "message": "fields_json doit être une liste JSON de noms de champs."}, ensure_ascii=False)
            except Exception as e:
                return json.dumps({"status": "error", "message": f"fields_json invalide : {e}"}, ensure_ascii=False)

            try:
                templates = json.loads(templates_json) if isinstance(templates_json, str) else templates_json
                if not isinstance(templates, list):
                    return json.dumps({"status": "error", "message": "templates_json doit être une liste JSON de gabarits."}, ensure_ascii=False)
            except Exception as e:
                return json.dumps({"status": "error", "message": f"templates_json invalide : {e}"}, ensure_ascii=False)

            model_dict = {
                "name": name_clean,
                "fields_schema": fields,
                "templates": templates,
                "css_style": css,
                "description": description,
                "on_conflict": on_conflict,
            }

            is_valid, errors = NoteTypeService.validate_structure(model_dict)
            if not is_valid:
                return json.dumps({"status": "error", "message": f"Validation échouée : {'; '.join(errors)}", "errors": errors}, ensure_ascii=False)

            if on_conflict == "error" and NoteTypeModel.get_or_none(NoteTypeModel.name == name_clean):
                return json.dumps({"status": "error", "message": f"Un type de note portant le nom '{name_clean}' existe déjà."}, ensure_ascii=False)

            patch = StagedPatchRegistry.create_patch(
                patch_type="note_type_create",
                diff_payload={
                    "type": "note_type_create",
                    "name": name_clean,
                    "fields_schema": fields,
                    "templates": templates,
                    "css_style": css,
                    "description": description,
                    "on_conflict": on_conflict,
                    "title": f"Proposition de Création de Type de Note — '{name_clean}'",
                    "explanation": f"Création du type de note '{name_clean}' avec {len(fields)} champs et {len(templates)} gabarits.",
                },
            )

            return json.dumps(
                {
                    "status": "staged_diff",
                    "patch_id": patch.patch_id,
                    "type": "note_type_create",
                    "name": name_clean,
                    "fields_schema": fields,
                    "templates_count": len(templates),
                    "message": f"Proposition de création du type de note '{name_clean}' enregistrée sous le patch {patch.patch_id}. En attente de validation humaine.",
                },
                ensure_ascii=False,
                indent=2,
            )

        except Exception as e:
            logger.error("Erreur create_note_type : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la préparation de création du type de note : {e}"}, ensure_ascii=False)

    @staticmethod
    def change_note_type(
        note_ids: list[int] | str = "",
        target_model: str = "",
        mapping_champs: dict[str, str | None] | str = "",
        template_mapping: dict[str, Any] | str = "",
        clean_cloze: bool = True,
        note_ids_json: str = "",
        mapping_champs_json: str = "",
    ) -> str:
        """Propose la migration d'un lot de notes vers un autre type de note via un StagedPatch (Two-Phase Commit)."""
        try:
            raw_ids = note_ids if note_ids != "" else note_ids_json
            parsed_ids, ids_error = _parse_migration_note_ids(raw_ids)
            if ids_error:
                return _migration_mapping_error(ids_error)

            target, target_error = _resolve_migration_target(target_model)
            if target_error:
                return _migration_mapping_error(target_error)
            if target is None:
                return _migration_mapping_error("Modèle cible non spécifié.")

            target_fields, target_templates = _target_migration_templates(target)
            raw_mapping = mapping_champs if mapping_champs != "" else mapping_champs_json
            parsed_mapping, mapping_error = _parse_migration_mapping(raw_mapping, "mapping_champs")
            if mapping_error:
                return _migration_mapping_error(mapping_error)
            parsed_template_mapping, template_error = _parse_migration_mapping(template_mapping, "template_mapping")
            if template_error:
                return _migration_mapping_error(template_error)

            notes, source_fields, warnings, source_error = _collect_migration_source_data(parsed_ids, target, len(target_templates))
            if source_error:
                return _migration_mapping_error(source_error)
            is_valid, error_message, suggested = _validate_migration_mapping(source_fields, target_fields, parsed_mapping, notes)
            if not is_valid:
                return _field_mapping_error(error_message, target_fields, source_fields, suggested)

            effective_mapping = dict(suggested)
            if parsed_mapping is not None:
                effective_mapping.update(parsed_mapping)
            sample_diff = _migration_sample_diff(notes[0], target, target_fields, effective_mapping, clean_cloze)
            metrics = _migration_card_metrics(notes, len(target_templates))
            return _stage_note_type_change(parsed_ids, target, effective_mapping, parsed_template_mapping, clean_cloze, sample_diff, metrics, warnings)
        except Exception as e:
            logger.error("Erreur change_note_type : %s", e)
            return json.dumps({"status": "error", "message": f"Erreur lors de la préparation de migration : {e}"}, ensure_ascii=False)
