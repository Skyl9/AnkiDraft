"""Mixin du domaine MCP : note types."""

from __future__ import annotations

import logging
from typing import Literal

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    CardModel,
    DocumentModel,
    NoteModel,
    NoteTypeModel,
    NoteVersionModel,
    _protect_latex_blocks,
    _restore_latex_blocks,
    json,
    robust_json_loads,
)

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


class NoteTypesMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def list_note_types() -> str:
        """Liste tous les modèles de cartes (Note Types) enregistrés dans la collection avec leurs champs et statistiques."""
        try:
            models = list(NoteTypeModel.select())
            if not models:
                return "Aucun modèle de carte trouvé dans la collection."

            res = []
            for m in models:
                fields = []
                if m.fields_schema:
                    try:
                        fields = robust_json_loads(m.fields_schema)
                    except Exception:
                        fields = [m.fields_schema]

                templates = []
                if m.templates:
                    try:
                        templates = robust_json_loads(m.templates)
                    except Exception:
                        templates = []

                notes_count = NoteModel.select().where(NoteModel.note_type == m).count()
                res.append(
                    {
                        "id": m.id,
                        "nom": m.name,
                        "description": m.description or "",
                        "champs": fields,
                        "nombre_templates": len(templates),
                        "nombre_notes_rattachees": notes_count,
                    }
                )

            return "🎨 Modèles de cartes (Note Types) enregistrés :\n" + json.dumps(res, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error("Erreur list_note_types : %s", e)
            return f"Erreur lors de la récupération des modèles : {e}"

    @staticmethod
    def get_note_type_details(note_type_name: str) -> str:
        """Retourne la définition complète d'un modèle de carte (champs, templates HTML Recto/Verso, CSS)."""
        try:
            nt = NoteTypeModel.get_or_none(NoteTypeModel.name == note_type_name.strip())
            if not nt:
                return f"Erreur : Le modèle de carte '{note_type_name}' n'a pas été trouvé. Utilise list_note_types() pour voir les modèles disponibles."

            fields = []
            if nt.fields_schema:
                try:
                    fields = robust_json_loads(nt.fields_schema)
                except Exception:
                    fields = [nt.fields_schema]

            templates = []
            if nt.templates:
                try:
                    templates = robust_json_loads(nt.templates)
                except Exception:
                    templates = []

            notes_count = NoteModel.select().where(NoteModel.note_type == nt).count()

            sample_note = NoteModel.select().where(NoteModel.note_type == nt).order_by(NoteModel.id.desc()).first()
            sample_content = {}
            if sample_note:
                v = sample_note.versions.where(NoteVersionModel.is_active == True).first()  # noqa: E712
                if v and v.content:
                    try:
                        sample_content = robust_json_loads(v.content)
                    except Exception:
                        sample_content = {"Front": v.content}

            detail = {
                "id": nt.id,
                "nom": nt.name,
                "description": nt.description or "",
                "schema_champs": fields,
                "templates_cartes": templates,
                "css_style": nt.css_style or "/* Aucun style CSS personnalisé */",
                "nombre_notes_utilisant_ce_modele": notes_count,
                "exemple_note_actuelle": sample_content,
            }
            return f"🎨 Détails complets du Modèle '{nt.name}' :\n" + json.dumps(detail, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error("Erreur get_note_type_details : %s", e)
            return f"Erreur lors de la récupération des détails du modèle : {e}"

    @staticmethod
    def propose_note_type_refactor(
        note_type_name: str,
        new_fields_schema_json: str = "",
        new_css: str = "",
        new_templates_json: str = "",
        new_description: str = "",
        explanation: str = "",
    ) -> str:
        """Garde-fou : Propose une modification structurelle d'un modèle de carte (CSS, templates, champs, description)."""
        try:
            nt = NoteTypeModel.get_or_none(NoteTypeModel.name == note_type_name.strip())
            if not nt:
                return json.dumps(
                    {"status": "error", "message": f"Le modèle de carte '{note_type_name}' n'a pas été trouvé."},
                    ensure_ascii=False,
                )

            orig_fields = robust_json_loads(nt.fields_schema) if nt.fields_schema else ["Front", "Back"]
            orig_templates = robust_json_loads(nt.templates) if nt.templates else []
            orig_css = nt.css_style or ""
            orig_desc = nt.description or ""

            orig_dict = {
                "nom": nt.name,
                "description": orig_desc,
                "fields_schema": orig_fields,
                "templates": orig_templates,
                "css_style": orig_css,
            }

            mod_dict = dict(orig_dict)

            if not any((new_fields_schema_json, new_css, new_templates_json, new_description)):
                return json.dumps(
                    {
                        "status": "error",
                        "message": "Aucune modification fournie (champs, CSS, gabarits ou description requis).",
                    },
                    ensure_ascii=False,
                )

            # Validation du schéma des champs si fourni
            if new_fields_schema_json:
                try:
                    parsed_fields = robust_json_loads(new_fields_schema_json)
                except Exception as e:
                    return json.dumps(
                        {"status": "error", "message": f"Format JSON invalide pour new_fields_schema_json : {e}"},
                        ensure_ascii=False,
                    )
                if not isinstance(parsed_fields, list) or not all(isinstance(f, str) and f.strip() for f in parsed_fields):
                    return json.dumps(
                        {
                            "status": "error",
                            "message": "new_fields_schema_json doit être une liste JSON de noms de champs non vides.",
                        },
                        ensure_ascii=False,
                    )
                mod_dict["fields_schema"] = [f.strip() for f in parsed_fields]

            # Validation des gabarits si fournis
            if new_templates_json:
                try:
                    parsed_templates = robust_json_loads(new_templates_json)
                except Exception as e:
                    return json.dumps(
                        {"status": "error", "message": f"Format JSON invalide pour new_templates_json : {e}"},
                        ensure_ascii=False,
                    )
                if not isinstance(parsed_templates, list) or not all(isinstance(t, dict) for t in parsed_templates):
                    return json.dumps(
                        {
                            "status": "error",
                            "message": "new_templates_json doit être une liste JSON de gabarits (objets dictionnaires).",
                        },
                        ensure_ascii=False,
                    )
                mod_dict["templates"] = parsed_templates

            if new_css:
                mod_dict["css_style"] = new_css
            if new_description:
                mod_dict["description"] = new_description

            # Validation structurelle complète du candidat fusionné
            from ankidraft.services.cards.note_type_service import NoteTypeService

            candidate_model = {
                "name": nt.name,
                "fields_schema": mod_dict["fields_schema"],
                "templates": mod_dict["templates"],
                "css_style": mod_dict.get("css_style", ""),
                "description": mod_dict.get("description", ""),
            }
            is_valid, validation_errors = NoteTypeService.validate_structure(candidate_model)
            if not is_valid:
                return json.dumps(
                    {
                        "status": "error",
                        "message": f"Validation échouée pour le modèle '{nt.name}' : {'; '.join(validation_errors)}",
                        "errors": validation_errors,
                    },
                    ensure_ascii=False,
                )

            from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

            patch_diff = {
                "type": "model",
                "note_type_name": nt.name,
                "note_type_id": nt.id,
                "title": f"Proposition d'Évolution de Modèle — '{nt.name}'",
                "original": orig_dict,
                "modified": mod_dict,
                "explanation": explanation or "Mise à niveau du modèle de cartes (champs / CSS / templates).",
                "metadata": {"note_type_name": nt.name, "note_type_id": nt.id},
            }
            patch = StagedPatchRegistry.create_patch(
                patch_type="model",
                target_id=nt.id,
                diff_payload=patch_diff,
            )

            staged_payload = dict(patch_diff)
            staged_payload["status"] = "staged_diff"
            staged_payload["patch_id"] = patch.patch_id
            staged_payload["metadata"]["patch_id"] = patch.patch_id

            return json.dumps(staged_payload, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error("Erreur propose_note_type_refactor : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la préparation de la refactorisation de modèle : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def propose_css_tune(
        note_type_name: str,
        css_snippet: str,
        selector: str = "",
        mode: Literal["append", "replace"] = "append",
    ) -> str:
        """Propose un ajustement CSS à ajouter ou à remplacer, sans modification directe en BDD."""
        try:
            nt = NoteTypeModel.get_or_none(NoteTypeModel.name == note_type_name.strip())
            if not nt:
                return f"Erreur : Le modèle '{note_type_name}' n'existe pas."

            current_css = nt.css_style or "/* Aucun style */"
            snippet = css_snippet.strip()
            if selector and not snippet.startswith(selector):
                snippet = f"{selector} {{\n  {snippet}\n}}"

            from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

            staged_payload = {
                "status": "staged_diff",
                "type": "css",
                "title": f"Proposition de Style CSS — Modèle '{nt.name}'",
                "original": current_css,
                "modified": snippet if mode == "replace" else current_css + f"\n\n/* Consultant IA */\n{snippet}",
                "metadata": {"note_type_name": nt.name, "snippet": snippet, "mode": mode},
            }

            patch = StagedPatchRegistry.create_patch(
                patch_type="css",
                target_id=nt.id,
                diff_payload=staged_payload,
            )
            staged_payload["patch_id"] = patch.patch_id

            return json.dumps(staged_payload, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error("Erreur propose_css_tune : %s", e)
            return f"Erreur lors de la préparation du diff CSS : {e}"

    @staticmethod
    def list_card_models_manifest() -> str:
        """Dresse la cartographie complète des modèles de notes (NoteTypeModel) de la collection.

        champs requis (fields_schema), templates Jinja2/HTML Recto/Verso, CSS effectif et volumétrie.
        """
        try:
            models = list(NoteTypeModel.select().order_by(NoteTypeModel.id.asc()))
            if not models:
                return "Aucun modèle de carte trouvé dans la collection."

            manifest = []
            summary_lines = []

            for m in models:
                fields: list[str] = []
                if m.fields_schema:
                    try:
                        parsed_f = robust_json_loads(m.fields_schema)
                        fields = parsed_f if isinstance(parsed_f, list) else [str(parsed_f)]
                    except Exception:
                        fields = [m.fields_schema]

                templates: list[dict[str, Any]] = []
                if m.templates:
                    try:
                        parsed_t = robust_json_loads(m.templates)
                        templates = parsed_t if isinstance(parsed_t, list) else []
                    except Exception:
                        templates = []

                notes_count = NoteModel.select().where(NoteModel.note_type == m).count()
                cards_count = CardModel.select().join(NoteModel).where(NoteModel.note_type == m).count()

                model_info = {
                    "id": m.id,
                    "name": m.name,
                    "description": m.description or "",
                    "fields": fields,
                    "templates": templates,
                    "css_style": m.css_style or "",
                    "total_notes": notes_count,
                    "total_cards": cards_count,
                }
                manifest.append(model_info)
                summary_lines.append(f"  • Modèle #{m.id} '{m.name}' : {len(fields)} champs {fields}, {len(templates)} template(s), {notes_count} note(s), {cards_count} carte(s) générée(s)")

            return (
                f"📑 Manifeste des Modèles de Cartes ({len(models)} modèles déclarés) :\n"
                + "\n".join(summary_lines)
                + "\n\n### SPÉCIFICATION DÉTAILLÉE (JSON) :\n"
                + json.dumps(manifest, ensure_ascii=False, indent=2)
            )
        except Exception as e:
            logger.error("Erreur list_card_models_manifest : %s", e)
            return f"Erreur lors de l'établissement du manifeste des modèles : {e}"

    @staticmethod
    def render_anki_html(
        content: str = "",
        document_id: int = 0,
        wrap_mathjax: bool = False,
    ) -> str:
        """Convertit une source Markdown (formules LaTeX/KaTeX préservées) en HTML prêt à être injecté dans une carte Anki.

        L'outil est autonome : il n'est couplé ni à `render_anki_card`, ni au pipeline DAG.
        Aucun sanitisateur HTML n'est appliqué par défaut (option C du ticket) : l'appelant
        assume la responsabilité du contenu qu'il injecte dans un `QWebEngineView`.

        Args:
            content: Source Markdown brute (utilisée lorsque `document_id` est 0 ou omis).
            document_id: Identifiant d'un `DocumentModel` en base (0 pour texte brut).
            wrap_mathjax: Si True, enveloppe le HTML avec le bundle KaTeX local
                (`get_mathjax_script`) pour affichage direct dans un `QWebEngineView`.

        Returns:
            HTML converti (fragment ou document complet si `wrap_mathjax`), ou un message
            d'erreur commençant par "Erreur :".
        """
        import markdown

        from ankidraft.utils.anki_renderer import get_mathjax_script

        target_text = content
        if document_id > 0:
            doc = DocumentModel.get_or_none(DocumentModel.id == document_id)
            if not doc:
                return f"Erreur : Aucun document trouvé avec l'identifiant #{document_id}."
            target_text = target_text or (doc.content if hasattr(doc, "content") else "")

        if not target_text or not str(target_text).strip():
            return "Erreur : Le contenu Markdown à convertir est vide."

        try:
            protected, blocks = _protect_latex_blocks(str(target_text))
            html_body = markdown.markdown(protected)
            html_body = _restore_latex_blocks(html_body, blocks)
        except Exception as e:
            logger.error("Erreur render_anki_html : %s", e)
            return f"Erreur lors de la conversion Markdown → HTML : {e}"

        if not wrap_mathjax:
            return html_body

        try:
            script = get_mathjax_script()
        except Exception as e:
            logger.error("Erreur render_anki_html (injection du bundle KaTeX) : %s", e)
            return html_body

        return f'<!DOCTYPE html>\n<html>\n<head>\n    <meta charset="utf-8">\n    {script.strip()}\n</head>\n<body>\n{html_body}\n</body>\n</html>'

    @staticmethod
    def delete_unused_note_type(
        name: str,
        confirm: bool = False,
    ) -> str:
        """Supprime un type de note uniquement si 0 note y sont rattachées (garde-fou référentiel). Si name='all_unused', supprime tous les modèles orphelins."""
        from ankidraft.services.cards.bulk_hygiene_service import BulkHygieneService

        res = BulkHygieneService.delete_unused_note_type(name=name, confirm=confirm)
        return json.dumps(res, ensure_ascii=False, indent=2)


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
