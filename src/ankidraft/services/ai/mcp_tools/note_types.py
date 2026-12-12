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


def _note_type_refactor_error(message: str) -> str:
    return json.dumps({"status": "error", "message": message}, ensure_ascii=False)


def _note_type_snapshot(note_type: NoteTypeModel) -> dict[str, Any]:
    fields = robust_json_loads(note_type.fields_schema) if note_type.fields_schema else ["Front", "Back"]
    templates = robust_json_loads(note_type.templates) if note_type.templates else []
    return {
        "nom": note_type.name,
        "description": note_type.description or "",
        "fields_schema": fields,
        "templates": templates,
        "css_style": note_type.css_style or "",
    }


def _build_note_type_refactor_candidate(
    note_type: NoteTypeModel,
    original: dict[str, Any],
    fields_json: str,
    css: str,
    templates_json: str,
    description: str,
) -> tuple[dict[str, Any], str | None]:
    candidate = dict(original)
    if not any((fields_json, css, templates_json, description)):
        return candidate, "Aucune modification fournie (champs, CSS, gabarits ou description requis)."

    if fields_json:
        try:
            fields = robust_json_loads(fields_json)
        except Exception as error:
            return candidate, f"Format JSON invalide pour new_fields_schema_json : {error}"
        if not isinstance(fields, list) or not all(isinstance(field, str) and field.strip() for field in fields):
            return candidate, "new_fields_schema_json doit être une liste JSON de noms de champs non vides."
        candidate["fields_schema"] = [field.strip() for field in fields]

    if templates_json:
        try:
            templates = robust_json_loads(templates_json)
        except Exception as error:
            return candidate, f"Format JSON invalide pour new_templates_json : {error}"
        if not isinstance(templates, list) or not all(isinstance(template, dict) for template in templates):
            return candidate, "new_templates_json doit être une liste JSON de gabarits (objets dictionnaires)."
        candidate["templates"] = templates

    if css:
        candidate["css_style"] = css
    if description:
        candidate["description"] = description
    candidate["nom"] = note_type.name
    return candidate, None


def _validate_note_type_refactor_candidate(note_type_name: str, candidate: dict[str, Any]) -> str | None:
    from ankidraft.services.cards.note_type_service import NoteTypeService

    is_valid, errors = NoteTypeService.validate_structure(
        {
            "name": note_type_name,
            "fields_schema": candidate["fields_schema"],
            "templates": candidate["templates"],
            "css_style": candidate.get("css_style", ""),
            "description": candidate.get("description", ""),
        }
    )
    if is_valid:
        return None
    message = f"Validation échouée pour le modèle '{note_type_name}' : {'; '.join(errors)}"
    return json.dumps({"status": "error", "message": message, "errors": errors}, ensure_ascii=False)


def _stage_note_type_refactor(
    note_type: NoteTypeModel,
    original: dict[str, Any],
    candidate: dict[str, Any],
    explanation: str,
) -> str:
    from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

    patch_diff = {
        "type": "model",
        "note_type_name": note_type.name,
        "note_type_id": note_type.id,
        "title": f"Proposition d'Évolution de Modèle — '{note_type.name}'",
        "original": original,
        "modified": candidate,
        "explanation": explanation or "Mise à niveau du modèle de cartes (champs / CSS / templates).",
        "metadata": {"note_type_name": note_type.name, "note_type_id": note_type.id},
    }
    patch = StagedPatchRegistry.create_patch(patch_type="model", target_id=note_type.id, diff_payload=patch_diff)
    staged_payload = dict(patch_diff)
    staged_payload["status"] = "staged_diff"
    staged_payload["patch_id"] = patch.patch_id
    staged_payload["metadata"]["patch_id"] = patch.patch_id
    return json.dumps(staged_payload, ensure_ascii=False, indent=2)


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
            note_type = NoteTypeModel.get_or_none(NoteTypeModel.name == note_type_name.strip())
            if note_type is None:
                return _note_type_refactor_error(f"Le modèle de carte '{note_type_name}' n'a pas été trouvé.")

            original = _note_type_snapshot(note_type)
            candidate, error = _build_note_type_refactor_candidate(
                note_type,
                original,
                new_fields_schema_json,
                new_css,
                new_templates_json,
                new_description,
            )
            if error:
                return _note_type_refactor_error(error)
            validation_error = _validate_note_type_refactor_candidate(note_type.name, candidate)
            if validation_error:
                return validation_error
            return _stage_note_type_refactor(note_type, original, candidate, explanation)
        except Exception as error:
            logger.error("Erreur propose_note_type_refactor : %s", error)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la préparation de la refactorisation de modèle : {error}"},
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
