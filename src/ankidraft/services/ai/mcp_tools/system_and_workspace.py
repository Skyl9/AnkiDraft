"""Mixin du domaine MCP : system and workspace."""

from __future__ import annotations

import logging

from ankidraft.services.ai.mcp_tools._dependencies import (
    DeckModel,
    Path,
    datetime,
    json,
    re,
    resolve_active_profile,
)

logger = logging.getLogger(__name__)


class SystemAndWorkspaceMixin:
    """Regroupe les opérations MCP de ce domaine."""

    @staticmethod
    def search_app_documentation(query: str, category: str = "", limit: int = 5, scope: str = "user") -> str:
        """Recherche des extraits pertinents dans la documentation officielle d'AnkiDraft via SQLite FTS5 BM25."""
        from ankidraft.services.documentation.doc_service import search_app_documentation as _search_doc

        return _search_doc(query=query, category=category, limit=limit, scope=scope)

    @staticmethod
    def read_app_doc_page(doc_path: str, section_anchor: str = "", scope: str = "user") -> str:
        """Lit le contenu complet d'une page ou d'une section ciblée de la documentation officielle."""
        from ankidraft.services.documentation.doc_service import read_app_doc_page as _read_doc

        return _read_doc(doc_path=doc_path, section_anchor=section_anchor, scope=scope)

    @staticmethod
    def list_app_doc_topics(category: str = "", scope: str = "user") -> str:
        """Liste la table des matières et les chapitres disponibles dans la documentation officielle."""
        from ankidraft.services.documentation.doc_service import list_app_doc_topics as _list_topics

        return _list_topics(category=category, scope=scope)

    @staticmethod
    def get_feature_quick_help(feature_name: str, scope: str = "user") -> str:
        """Retourne une fiche synthétique d'aide sur une fonctionnalité d'AnkiForge."""
        from ankidraft.services.documentation.doc_service import get_feature_quick_help as _quick_help

        return _quick_help(feature_name=feature_name, scope=scope)

    @staticmethod
    def export_deck_apkg(
        deck_name: str,
        output_path: str = "",
        include_media: bool = True,
    ) -> str:
        """Exporte un paquet de cartes au format Anki .apkg autonome à IDs stables."""
        try:
            from ankidraft.services.cards.export_manager import ExportManager
            from ankidraft.services.profile_manager import ProfileManager

            dk_clean = deck_name.strip()
            if not dk_clean:
                return json.dumps(
                    {"status": "error", "message": "Le nom du paquet ne peut pas être vide."},
                    ensure_ascii=False,
                )

            deck = DeckModel.get_or_none(DeckModel.name == dk_clean)
            if not deck:
                return json.dumps(
                    {"status": "error", "message": f"Paquet '{dk_clean}' introuvable."},
                    ensure_ascii=False,
                )

            safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", dk_clean.replace("::", "_"))
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

            if output_path and output_path.strip():
                dest_path = Path(output_path.strip()).expanduser().resolve()
                if dest_path.is_dir():
                    dest_path = dest_path / f"{safe_name}_{timestamp}.apkg"
                elif dest_path.suffix.lower() != ".apkg":
                    dest_path = dest_path.with_suffix(".apkg")
            else:
                pm = ProfileManager()
                active_profile = resolve_active_profile()
                exports_dir = pm.PROFILES_DIR / active_profile / "exports"
                exports_dir.mkdir(parents=True, exist_ok=True)
                dest_path = exports_dir / f"{safe_name}_{timestamp}.apkg"

            dest_path.parent.mkdir(parents=True, exist_ok=True)

            manager = ExportManager()
            exported_notes_count = manager.export_package(
                output_path=str(dest_path),
                deck_id=deck.id,
                status_filter="all",
                include_media=include_media,
            )

            file_size = dest_path.stat().st_size if dest_path.exists() else 0

            return json.dumps(
                {
                    "status": "success",
                    "deck_name": deck.name,
                    "deck_id": deck.id,
                    "exported_notes_count": exported_notes_count,
                    "output_path": str(dest_path),
                    "file_size_bytes": file_size,
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur export_deck_apkg : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de l'exportation .apkg : {e}"},
                ensure_ascii=False,
            )

    @staticmethod
    def trigger_manual_backup(reason: str = "") -> str:
        """Déclenche un instantané de sécurité atomique SQLite horodaté de la collection dans le profil actif."""
        try:
            from ankidraft.database.backup import _snapshot_database

            prefix = "ankiforge_backup_manual"
            clean_reason = re.sub(r"[^a-zA-Z0-9_-]", "_", reason.strip().lower())[:30]
            if clean_reason:
                prefix = f"ankiforge_backup_manual_{clean_reason}"

            active_profile = resolve_active_profile()
            backup_path = _snapshot_database(profile_name=None, filename_prefix=prefix)
            if not backup_path or not backup_path.exists():
                return json.dumps(
                    {"status": "error", "message": "Échec de la création de la sauvegarde manuelle."},
                    ensure_ascii=False,
                )

            return json.dumps(
                {
                    "status": "success",
                    "backup_path": str(backup_path),
                    "filename": backup_path.name,
                    "file_size_bytes": backup_path.stat().st_size,
                    "profile": active_profile,
                    "reason": reason.strip(),
                },
                ensure_ascii=False,
            )
        except Exception as e:
            logger.exception("Erreur trigger_manual_backup : %s", e)
            return json.dumps(
                {"status": "error", "message": f"Erreur lors de la création de la sauvegarde : {e}"},
                ensure_ascii=False,
            )
