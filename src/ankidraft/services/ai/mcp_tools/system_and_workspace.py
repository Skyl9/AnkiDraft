"""Mixin du domaine MCP : system and workspace."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from jinja2 import FileSystemLoader
from jinja2.sandbox import SandboxedEnvironment

from ankidraft.services.ai.mcp_tools._dependencies import (
    Any,
    DeckModel,
    Path,
    datetime,
    json,
    re,
    resolve_active_profile,
)
from ankidraft.utils.jinja_sandbox import create_prompt_environment

logger = logging.getLogger(__name__)
_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
_GUIDE_AGENT_FILENAMES: dict[str, str] = {
    "claude": "CLAUDE.md",
    "gemini": "GEMINI.md",
    "cursor": ".cursorrules",
    "generic": "ANKIFORGE_GUIDE.md",
    "agy": "GEMINI.md",
}
_GUIDE_ENV = SandboxedEnvironment(
    loader=FileSystemLoader(str(_TEMPLATES_DIR)),
    autoescape=False,
)
_PROMPT_ENV = create_prompt_environment()


def _compute_guide_version_hash() -> str:
    """Calcule l'empreinte des templates présents dans le paquet applicatif."""
    import hashlib

    digest = hashlib.sha256()
    if _TEMPLATES_DIR.is_dir():
        for path in sorted(_TEMPLATES_DIR.glob("*.j2")):
            try:
                digest.update(path.read_bytes())
            except OSError:
                continue
    else:
        logger.warning("Répertoire des templates d'amorçage absent : %s", _TEMPLATES_DIR)
    return digest.hexdigest()


_GUIDE_VERSION_HASH = _compute_guide_version_hash()


def _normalise_agent_type(agent_type: str) -> str:
    normalized = (agent_type or "generic").strip().lower()
    if normalized == "agy":
        return "gemini"
    return normalized if normalized in _GUIDE_AGENT_FILENAMES else "generic"


def _resolve_guide_target(
    workspace_path: str,
    file_path: str,
    guide_path: str,
    path: str,
    filename: str,
) -> tuple[Path | None, Path | None]:
    candidate = next((raw.strip() for raw in (file_path, guide_path, path) if raw and raw.strip()), "")
    workspace_root: Path | None = None
    if candidate:
        target = Path(candidate).expanduser()
        if target.is_dir():
            workspace_root = target
            target = workspace_root / filename
        return workspace_root, target
    if workspace_path and workspace_path.strip():
        workspace_root = Path(workspace_path.strip()).expanduser()
        return workspace_root, workspace_root / filename
    return None, None


def _workspace_has_sync_state(workspace_root: Path) -> bool:
    agents_dir = workspace_root / ".agents"
    return (agents_dir / ".ankidraft-sync.json").is_file() or (agents_dir / "active-profile.md").is_file()


def _guide_workspace_is_stale(workspace_root: Path) -> bool:
    from ankidraft.services.ai.workspace_sync_service import WorkspaceSyncService

    report = WorkspaceSyncService().audit_workspace(workspace_root)
    return not report.is_initialized or report.drift_count > 0


def _read_guide_version(target: Path, workspace_root: Path | None) -> tuple[bool, str | None, Path]:
    stale = True
    found_hash: str | None = None
    try:
        if workspace_root is not None and _workspace_has_sync_state(workspace_root):
            stale = _guide_workspace_is_stale(workspace_root)
            target = workspace_root / "AGENT.md"
        elif target.exists():
            text = target.read_text(encoding="utf-8")
            match = re.search(r"ankidraft-guide-version:\s*sha256:([0-9a-fA-F]+)", text)
            if match:
                found_hash = match.group(1).lower()
                stale = found_hash != _GUIDE_VERSION_HASH
    except (OSError, ValueError):
        stale = True
    return stale, found_hash, target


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

    @staticmethod
    def build_tool_catalogue(tools: Iterable[Any]) -> str:
        """Formate le catalogue à partir d'une liste d'outils sans importer le serveur MCP."""
        try:
            lines: list[str] = []
            entries: list[tuple[str, str]] = []
            for tool in tools:
                name = str(getattr(tool, "name", None) or getattr(tool, "__name__", "outil"))
                description = str(getattr(tool, "description", None) or getattr(tool, "__doc__", "") or "")
                entries.append((name, description))
            for name, description in sorted(entries, key=lambda item: item[0]):
                lines.append(f"- **{name}** : {description.strip().replace('\n', ' ')}")
            return "\n".join(lines)
        except Exception as error:
            logger.warning("Impossible de construire le catalogue d'outils MCP : %s", error)
            return "Catalogue non disponible."

    @staticmethod
    def _build_agents_list() -> str:
        """Renvoie la liste textuelle des agents MCP configurés par l'utilisateur."""
        try:
            from ankidraft.services.ai.mcp_tool_registry import MCPToolRegistry

            return MCPToolRegistry.list_mcp_agents(scope="all")
        except Exception as error:
            logger.warning("Impossible de lister les agents MCP : %s", error)
            return "Aucun agent configuré (erreur de lecture)."

    @staticmethod
    def render_workspace_guide(agent_type: str, include_catalogue: bool, tools: Iterable[Any]) -> str:
        """Rend un guide d'amorçage avec le catalogue fourni par l'instance appelante."""
        template_name = f"mcp_init_guide_{_normalise_agent_type(agent_type)}.md.j2"
        catalogue = SystemAndWorkspaceMixin.build_tool_catalogue(tools) if include_catalogue else "(catalogue désactivé)"
        template = _GUIDE_ENV.get_template(template_name)
        return template.render(
            version_hash=_GUIDE_VERSION_HASH,
            include_catalogue=include_catalogue,
            catalogue=catalogue,
            agents=SystemAndWorkspaceMixin._build_agents_list(),
        )

    @staticmethod
    def init_agent_workspace(
        agent_type: str = "generic",
        workspace_path: str = "",
        include_catalogue: bool = True,
        force: bool = False,
        tools: Iterable[Any] = (),
    ) -> str:
        """Amorce un workspace commun ou génère le guide adapté sans écriture."""
        if workspace_path.strip():
            from ankidraft.services.ai.workspace_sync_service import WorkspaceSyncService

            return WorkspaceSyncService().initialize_workspace(workspace_path.strip(), force=force).to_json()

        try:
            return SystemAndWorkspaceMixin.render_workspace_guide(agent_type, include_catalogue, tools)
        except Exception as error:
            logger.error("Erreur rendu guide d'amorçage : %s", error)
            return f"Erreur lors de la génération du guide : {error}"

    @staticmethod
    def check_guide_version(
        workspace_path: str = "",
        file_path: str = "",
        guide_path: str = "",
        path: str = "",
        agent_type: str = "generic",
    ) -> str:
        """Compare l'empreinte d'un guide sur disque à la version des templates du paquet."""
        normalized = _normalise_agent_type(agent_type)
        filename = _GUIDE_AGENT_FILENAMES[normalized]
        workspace_root, target = _resolve_guide_target(workspace_path, file_path, guide_path, path, filename)
        if target is None:
            return json.dumps(
                {"current_hash": _GUIDE_VERSION_HASH, "stale": False, "file_path": None},
                ensure_ascii=False,
            )
        stale, found_hash, target = _read_guide_version(target, workspace_root)
        payload: dict[str, Any] = {
            "current_hash": _GUIDE_VERSION_HASH,
            "stale": stale,
            "file_path": str(target),
        }
        if found_hash is not None:
            payload["file_hash"] = found_hash
        return json.dumps(payload, ensure_ascii=False)

    @staticmethod
    def audit_workspace_drift(workspace_path: str = "") -> str:
        """Retourne le rapport JSON d'audit d'un workspace agentique."""
        from ankidraft.services.ai.workspace_sync_service import WorkspaceSyncService

        path = workspace_path.strip() if workspace_path else str(Path.home() / "ankiforge_agentique")
        return WorkspaceSyncService().audit_workspace(path).to_json()

    @staticmethod
    def sync_agent_workspace(workspace_path: str = "", align_active_profile: bool = True) -> str:
        """Resynchronise un workspace selon la politique 3-Way non destructive."""
        from ankidraft.services.ai.workspace_sync_service import WorkspaceSyncService

        path = workspace_path.strip() if workspace_path else str(Path.home() / "ankiforge_agentique")
        return WorkspaceSyncService().sync_workspace(path, align_active_profile=align_active_profile).to_json()
