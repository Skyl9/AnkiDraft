"""Moteur d'audit de dérive du workspace agentique (ADR 0059).

Compare un dossier de workspace agentique local aux gabarits Jinja2 de référence
embarqués et produit un rapport typé :class:`WorkspaceDriftReport`, sérialisable
en JSON, consommable par l'UI et par FastMCP.

L'audit est en lecture seule et dirigé par liste blanche : seuls les fichiers
cibles des gabarits sont comparés (aucun ``os.walk`` aveugle). Les dossiers
utilisateur (``profiles/``, ``_shared_models/``) et les liens symboliques sont
sanctuarisés et jamais altérés.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import subprocess  # nosec: B404
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from jinja2 import FileSystemLoader
from jinja2.sandbox import SandboxedEnvironment

from ankidraft.utils.paths import get_active_profile

logger = logging.getLogger(__name__)

# Répertoire des gabarits Jinja2 de référence du workspace agentique.
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates" / "workspace"

# Clé QSettings partagée par le widget de configuration et le changement de profil.
WORKSPACE_PATH_SETTINGS_KEY = "mcp/last_agent_workspace_path"

# Dossiers utilisateur sanctuarisés : jamais modifiés ni comparés aux gabarits.
PROTECTED_DIRS = (
    ".agents/profiles",
    ".agents/rules/_shared_models",
    ".agents/skills/_shared_domain",
    "profiles",
    "_shared_models",
)
PROFILE_CONTEXT_TEMPLATE = "# Contexte de profil\n\nÀ compléter avec les informations utiles au profil actif.\n"

# Racines système dont le ciblage est refusé (confinement strict).
SYSTEM_ROOTS = ("/", "/System", "/etc", "/usr", "/bin", "/sbin")

# Fichiers maîtres dont l'absence place l'espace de travail à l'état non initialisé.
CORE_FILES = ("AGENT.md", ".agents/mcp-catalog.md")

# Fichiers métadonnées d'OS ignorés lors du contrôle de vacuité du dossier cible.
_IGNORED_OS_Entries = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})

# Manifeste de synchronisation interne (empreinte de distribution initiale, 3-way merge).
SYNC_MANIFEST_NAME = ".agents/.ankidraft-sync.json"

# Contenu canonique du fichier .gitignore déployé à l'initialisation du workspace.
GITIGNORE_CANONICAL = "\n".join(
    [
        "# Fichiers et dossiers ignorés par le workspace agentique AnkiDraft",
        "",
        ".git/",
        ".venv/",
        "__pycache__/",
        "*.pyc",
        ".pytest_cache/",
        ".coverage/",
        "lcov.info/",
        ".ankidraft-sync.json",
        "scratch/",
        "tools/",
        "",
    ]
)


class DriftSeverity(StrEnum):
    """Niveau de sévérité d'un élément de dérive constaté."""

    CRITICAL = "CRITICAL"
    DESYNC = "DESYNC"
    OUTDATED = "OUTDATED"
    CUSTOMIZED = "CUSTOMIZED"
    PROTECTED = "PROTECTED"
    OK = "OK"


class DriftCategory(StrEnum):
    """Famille d'appartenance d'un élément de dérive."""

    STRUCTURE = "STRUCTURE"
    CORE_SYSTEM = "CORE_SYSTEM"
    ACTIVE_PROFILE = "ACTIVE_PROFILE"
    MCP_CATALOG = "MCP_CATALOG"
    SKILLS = "SKILLS"
    USER_CONTEXT = "USER_CONTEXT"


_SEVERITY_RANK: dict[DriftSeverity, int] = {
    DriftSeverity.OK: 0,
    DriftSeverity.PROTECTED: 1,
    DriftSeverity.CUSTOMIZED: 2,
    DriftSeverity.OUTDATED: 3,
    DriftSeverity.DESYNC: 4,
    DriftSeverity.CRITICAL: 5,
}


@dataclass(frozen=True)
class DriftItem:
    """Un élément de dérive constaté sur un fichier ou une structure du workspace."""

    relative_path: str
    category: DriftCategory
    severity: DriftSeverity
    message: str
    local_hash: str | None = None
    base_hash: str | None = None
    target_hash: str | None = None
    is_user_protected: bool = False


@dataclass
class WorkspaceDriftReport:
    """Rapport typé d'audit de dérive d'un espace de travail agentique."""

    workspace_path: str
    is_initialized: bool
    overall_status: DriftSeverity
    items: list[DriftItem] = field(default_factory=list)
    active_profile_name: str = ""
    detected_profile_name: str | None = None
    drift_count: int = 0
    reason_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "workspace_path": self.workspace_path,
            "is_initialized": self.is_initialized,
            "overall_status": self.overall_status.value,
            "items": [
                {
                    "relative_path": item.relative_path,
                    "category": item.category.value,
                    "severity": item.severity.value,
                    "message": item.message,
                    "local_hash": item.local_hash,
                    "base_hash": item.base_hash,
                    "target_hash": item.target_hash,
                    "is_user_protected": item.is_user_protected,
                }
                for item in self.items
            ],
            "active_profile_name": self.active_profile_name,
            "detected_profile_name": self.detected_profile_name,
            "drift_count": self.drift_count,
            "reason_code": self.reason_code,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


def compute_content_hash(text: str) -> str:
    """Empreinte SHA-256 d'un texte avec normalisation des sauts de ligne (CRLF → LF)."""
    normalized = text.replace("\r\n", "\n").encode("utf-8")
    return hashlib.sha256(normalized).hexdigest()


def compute_file_hash(path: Path) -> str | None:
    """Empreinte d'un fichier texte, ``None`` s'il est absent ou illisible."""
    try:
        if not path.is_file():
            return None
        return compute_content_hash(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        logger.debug("Impossible de hacher %s : %s", path, exc)
        return None


def _under_home(path: Path) -> bool:
    home = Path.home()
    try:
        return path.is_relative_to(home)
    except AttributeError:  # pragma: no cover - cible Python 3.12+
        return str(path) == str(home) or str(path).startswith(str(home) + "/")


def validate_workspace_path(workspace_path: str | Path) -> Path:
    """Valide le confinement strict du workspace.

    Rejette la racine ``/``, les racines système (``/System``, ``/etc``, ...) et
    tout répertoire situé hors du dossier utilisateur (``home``).
    """
    resolved = Path(workspace_path).expanduser().resolve()

    if resolved == Path("/"):
        raise ValueError(f"Workspace path refusé : racine système interdite ({resolved})")
    for root in SYSTEM_ROOTS[1:]:
        if resolved.is_relative_to(Path(root)):
            raise ValueError(f"Workspace path refusé : répertoire système protégé ({resolved})")

    if not _under_home(resolved):
        raise ValueError(f"Workspace path refusé : répertoire hors du dossier utilisateur ({resolved})")

    return resolved


def _build_template_targets() -> dict[str, str]:
    """Construit le mapping gabarit → chemin cible dans le workspace."""
    targets: dict[str, str] = {}
    if not TEMPLATES_DIR.exists():
        return targets
    for path in sorted(TEMPLATES_DIR.rglob("*.j2")):
        rel = path.relative_to(TEMPLATES_DIR).as_posix()
        target = ".gitignore" if path.name == "gitignore.j2" else rel.removesuffix(".j2")
        # Les anciens skills plats sont uniquement conservés dans les workspaces déjà peuplés.
        if target.startswith(".agents/skills/") and target.count("/") == 3:
            continue
        targets[rel] = target
    return targets


_TEMPLATE_TARGETS = _build_template_targets()


def _category_for(target_rel: str) -> DriftCategory:
    if target_rel == ".agents/active-profile.md":
        return DriftCategory.ACTIVE_PROFILE
    if target_rel == ".agents/mcp-catalog.md":
        return DriftCategory.MCP_CATALOG
    if target_rel.startswith(".agents/skills/"):
        return DriftCategory.SKILLS
    if target_rel.startswith("profiles/") or target_rel.startswith("_shared_models/"):
        return DriftCategory.USER_CONTEXT
    return DriftCategory.CORE_SYSTEM


class WorkspaceSyncService:
    """Service d'audit et de resynchronisation du workspace agentique (ADR 0059)."""

    def __init__(
        self,
        mcp_tools: list[str] | None = None,
        active_profile: str | None = None,
    ) -> None:
        self._mcp_tools_override = mcp_tools
        self._active_profile_override = active_profile
        self._lock = threading.RLock()
        self._jinja_env = SandboxedEnvironment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=False)

    @property
    def active_profile(self) -> str:
        return self._active_profile_override or get_active_profile()

    @property
    def mcp_tools(self) -> list[str]:
        if self._mcp_tools_override is not None:
            return self._mcp_tools_override
        return self._introspect_mcp_tools()

    def _introspect_mcp_tools(self) -> list[str]:
        try:
            from ankidraft.services.ai.mcp_server import mcp

            tools = mcp._tool_manager.list_tools()
            return sorted((tool.name for tool in tools), key=str.lower)
        except Exception as exc:  # pragma: no cover - dépend du contexte d'exécution
            logger.debug("Introspection des outils MCP indisponible : %s", exc)
            return []

    def _render(
        self,
        template_rel: str,
        *,
        mcp_tools: list[str] | None = None,
        active_profile: str | None = None,
    ) -> str:
        template = self._jinja_env.get_template(template_rel)
        return template.render(
            active_profile=self.active_profile if active_profile is None else active_profile,
            mcp_tools=self.mcp_tools if mcp_tools is None else mcp_tools,
        )

    def _try_init_git(self, target_dir: Path) -> bool:
        """Initialise un dépôt Git local de façon tolérante (repli sur `git init`, binaire absent ignoré)."""
        git_path = target_dir / ".git"
        if git_path.is_symlink() or git_path.exists():
            return True
        try:
            git_env = os.environ.copy()
            for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
                git_env.pop(variable, None)
            res = subprocess.run(
                ["git", "init", "-b", "main"],
                cwd=target_dir,
                capture_output=True,
                text=True,
                check=False,
                env=git_env,
            )  # nosec: B603, B607
            if res.returncode != 0:
                res = subprocess.run(
                    ["git", "init"],
                    cwd=target_dir,
                    capture_output=True,
                    text=True,
                    check=False,
                    env=git_env,
                )  # nosec: B603, B607
            if res.returncode:
                logger.warning("Initialisation Git ignorée après un échec (code %s).", res.returncode)
            return res.returncode == 0
        except (FileNotFoundError, OSError):
            logger.warning("Binaire git introuvable ; initialisation git ignorée.")
            return False

    def _manifest_path(self, root: Path) -> Path:
        return root / SYNC_MANIFEST_NAME

    @contextmanager
    def _workspace_lock(self, root: Path) -> Iterator[None]:
        """Sérialise les mutations du workspace entre instances et processus."""
        lock_dir = Path.home() / ".ankidraft" / "workspace-locks"
        lock_dir.mkdir(parents=True, exist_ok=True)
        lock_id = hashlib.sha256(os.fsencode(root)).hexdigest()
        connection = sqlite3.connect(lock_dir / f"{lock_id}.sqlite3", timeout=60)
        try:
            # BEGIN IMMEDIATE prend le verrou d'écriture dès l'acquisition.
            # Source : https://www.sqlite.org/lang_transaction.html
            connection.execute("BEGIN IMMEDIATE")
            yield
        finally:
            if connection.in_transaction:
                connection.rollback()
            connection.close()

    def _write_manifest_atomic(self, root: Path, manifest_data: dict[str, Any]) -> None:
        """Écrit le manifeste sans suivre de lien ni remplacer une version concurrente."""
        manifest_path = self._manifest_path(root)
        self._create_safe_parents(root, manifest_path.parent)
        if manifest_path.is_symlink():
            raise OSError("le manifeste est un lien symbolique")
        serialized = json.dumps(manifest_data, ensure_ascii=False, indent=2)
        if manifest_path.exists():
            previous = manifest_path.read_bytes()
            self._replace_manifest_if_unchanged(manifest_path, previous, manifest_data)
        else:
            self._publish_exclusive(manifest_path, serialized)

    def _read_file_bases(self, root: Path) -> dict[str, str]:
        """Retourne seulement les bases dont le manifeste prouve la provenance générée."""
        manifest_path = self._manifest_path(root)
        if self._has_symlink_ancestor(root, manifest_path) or not manifest_path.is_file():
            return {}
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {}
        if not isinstance(manifest, dict):
            return {}
        file_bases = manifest.get("file_bases")
        if not isinstance(file_bases, dict):
            return {}
        return {
            path: entry["sha256"]
            for path, entry in file_bases.items()
            if isinstance(path, str) and isinstance(entry, dict) and entry.get("provenance") == "generated" and isinstance(entry.get("sha256"), str)
        }

    @staticmethod
    @contextmanager
    def _stage_text(target: Path, content: str) -> Iterator[Path]:
        """Prépare un fichier sur le même volume et le nettoie même si l'écriture échoue."""
        staged_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as staged:
                staged_path = Path(staged.name)
                staged.write(content)
                staged.flush()
                os.fsync(staged.fileno())
            yield staged_path
        finally:
            if staged_path is not None:
                staged_path.unlink(missing_ok=True)

    @staticmethod
    def _publish_exclusive(target: Path, content: str) -> None:
        """Publie atomiquement un nouveau fichier sans remplacer une cible existante."""
        with WorkspaceSyncService._stage_text(target, content) as staged_path:
            os.link(staged_path, target)

    @staticmethod
    def _replace_manifest_if_unchanged(path: Path, previous: bytes, updated: dict[str, Any]) -> None:
        """Remplace un manifeste uniquement si son contenu et son type n'ont pas changé."""
        with WorkspaceSyncService._stage_text(path, json.dumps(updated, ensure_ascii=False, indent=2)) as staged_path:
            if path.is_symlink() or not path.is_file() or path.read_bytes() != previous:
                raise OSError("le manifeste a changé pendant l’amorçage ; contenu conservé")
            os.replace(staged_path, path)

    @staticmethod
    def _replace_file_if_hash_unchanged(path: Path, expected_hash: str, content: str) -> bool:
        """Publie un contenu seulement si la cible conserve son empreinte observée."""
        with WorkspaceSyncService._stage_text(path, content) as staged_path:
            if path.is_symlink() or compute_file_hash(path) != expected_hash:
                return False
            os.replace(staged_path, path)
            return True

    def _template_for_target(self, target_rel: str) -> str | None:
        """Retourne le gabarit Jinja2 associé à une cible déployée (mapping inverse)."""
        for template_rel, target in _TEMPLATE_TARGETS.items():
            if target == target_rel:
                return template_rel
        return None

    def initialize_workspace(
        self,
        workspace_path: str | Path,
        profile_name: str | None = None,
        force: bool = False,
    ) -> WorkspaceDriftReport:
        """Complète le workspace et signale les éléments qui n'ont pas pu être installés."""
        requested = Path(workspace_path).expanduser().absolute()
        if self._has_symlink_ancestor(Path(requested.anchor), requested):
            return self._initialization_failure(requested, "workspace_symlink", "La racine ou un parent du workspace est un lien symbolique.")
        try:
            root = validate_workspace_path(requested)
        except (OSError, ValueError) as exc:
            return self._initialization_failure(requested, "workspace_path_refused", str(exc))

        profile = profile_name or self.active_profile
        if not self._is_safe_profile_name(profile):
            return self._initialization_failure(root, "profile_name_refused", "Nom de profil invalide pour un dossier de contexte.")

        with self._lock, self._workspace_lock(root):
            try:
                if not force and self._requires_workspace_confirmation(root):
                    return self._initialization_failure(root, "workspace_not_empty", "Dossier non vide sans signature AnkiDraft ; confirmation requise.")
                root.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                return self._initialization_failure(root, "workspace_path_refused", str(exc))

            self._try_init_git(root)
            collisions: list[DriftItem] = []
            generated = self._publish_workspace_templates(root, profile, collisions)
            context = f".agents/profiles/{profile}/profile-context.md"
            self._publish_workspace_file(root, context, PROFILE_CONTEXT_TEMPLATE, collisions, protected=True)
            try:
                self._record_initial_file_bases(root, profile, generated)
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                logger.warning("Manifeste non créé : %s", exc)
                collisions.append(DriftItem(SYNC_MANIFEST_NAME, DriftCategory.STRUCTURE, DriftSeverity.CRITICAL, f"Manifeste indisponible : {exc}"))
            report = self.audit_workspace(root)
            if collisions:
                report.items.extend(collisions)
                report.is_initialized = False
                report.overall_status = DriftSeverity.CRITICAL
                report.drift_count += len(collisions)
                report.reason_code = "workspace_partial"
            return report

    @staticmethod
    def _is_safe_profile_name(profile: str) -> bool:
        return bool(profile) and profile not in {".", ".."} and not any(character in "/\\:" or ord(character) < 32 for character in profile)

    def _requires_workspace_confirmation(self, root: Path) -> bool:
        if not root.is_dir() or not any(path.name not in _IGNORED_OS_Entries for path in root.iterdir()):
            return False
        return not any(not self._has_symlink_ancestor(root, root / core) and (root / core).is_file() for core in CORE_FILES)

    def _publish_workspace_templates(self, root: Path, profile: str, collisions: list[DriftItem]) -> dict[str, str]:
        generated: dict[str, str] = {}
        for template, relative in _TEMPLATE_TARGETS.items():
            rendered = self._render(template, active_profile=profile)
            if self._publish_workspace_file(root, relative, rendered, collisions):
                generated[relative] = compute_content_hash(rendered)
        return generated

    def _publish_workspace_file(self, root: Path, relative: str, content: str, collisions: list[DriftItem], *, protected: bool = False) -> bool:
        target = root / relative
        category = DriftCategory.USER_CONTEXT if protected else _category_for(relative)
        try:
            self._create_safe_parents(root, target.parent)
            self._publish_exclusive(target, content)
        except FileExistsError:
            if target.is_symlink() or not target.is_file():
                collisions.append(DriftItem(relative, category, DriftSeverity.CRITICAL, "Cible incompatible, entrée préservée.", is_user_protected=protected))
            return False
        except OSError as exc:
            logger.warning("Amorçage interrompu pour %s : %s", relative, exc)
            collisions.append(DriftItem(relative, category, DriftSeverity.CRITICAL, f"Écriture impossible : {exc}", is_user_protected=protected))
            return False
        return True

    def _record_initial_file_bases(self, root: Path, profile: str, generated: dict[str, str]) -> None:
        manifest = self._manifest_path(root)
        self._create_safe_parents(root, manifest.parent)
        if manifest.is_symlink() or (manifest.exists() and not manifest.is_file()):
            raise OSError("Entrée de manifeste incompatible, contenu conservé.")
        if not manifest.exists():
            initial = {
                "workspace_path": str(root),
                "profile": profile,
                "initialized_at": datetime.now(UTC).isoformat(),
                "files": generated,
                "file_bases": {path: {"sha256": digest, "provenance": "generated"} for path, digest in generated.items()},
            }
            self._publish_exclusive(manifest, json.dumps(initial, ensure_ascii=False, indent=2))
            return

        previous = manifest.read_bytes()
        loaded = json.loads(previous.decode("utf-8"))
        if not isinstance(loaded, dict) or not isinstance(files := loaded.get("files"), dict):
            raise OSError("Format du manifeste incertain, contenu conservé.")
        provenance = loaded.get("file_bases")
        if provenance is None:
            provenance = {}
        if not isinstance(provenance, dict):
            raise OSError("Format des provenances du manifeste incertain, contenu conservé.")
        if not generated:
            return
        for relative, digest in generated.items():
            files.setdefault(relative, digest)
            provenance[relative] = {"sha256": digest, "provenance": "generated"}
        loaded["file_bases"] = provenance
        self._replace_manifest_if_unchanged(manifest, previous, loaded)

    @staticmethod
    def _create_safe_parents(root: Path, parent: Path) -> None:
        """Crée les parents sans traverser de lien symbolique présent dans le workspace."""
        relative = parent.relative_to(root)
        current = root
        for component in relative.parts:
            current = current / component
            if current.is_symlink():
                raise OSError(f"parent symbolique protégé : {current.relative_to(root)}")
            current.mkdir(exist_ok=True)
            if not current.is_dir():
                raise OSError(f"parent incompatible : {current.relative_to(root)}")

    @staticmethod
    def _has_symlink_ancestor(root: Path, path: Path) -> bool:
        """Indique si un composant du chemin relatif est un lien symbolique."""
        try:
            relative = path.relative_to(root)
        except ValueError:
            return True
        current = root
        for component in relative.parts:
            current = current / component
            if current.is_symlink():
                return True
        return False

    def _initialization_failure(self, path: Path, reason_code: str, message: str) -> WorkspaceDriftReport:
        item = DriftItem("", DriftCategory.STRUCTURE, DriftSeverity.CRITICAL, message)
        return WorkspaceDriftReport(str(path), False, DriftSeverity.CRITICAL, [item], self.active_profile, None, 1, reason_code)

    def sync_workspace(
        self,
        workspace_path: str | Path,
        align_active_profile: bool = True,
        resolve_customized: str = "keep_local",
    ) -> WorkspaceDriftReport:
        """Resynchronise les fichiers système en dérive selon la politique 3-Way non destructive.

        Met à jour exclusivement les fichiers système en dérive (``OUTDATED``, ``DESYNC``).
        Préserve 100% des fichiers utilisateur (``profiles/``, ``_shared_models/``) et les
        liens symboliques. Le manifeste est réécrit de façon atomique.
        """
        root = validate_workspace_path(workspace_path)
        root_str = str(root)

        with self._lock, self._workspace_lock(root):
            report = self.audit_workspace(root)
            file_bases = self._read_file_bases(root)
            updated_bases = dict(file_bases)

            # Une mise à jour exige une base fiable et un fichier local inchangé depuis cette base.
            for item in report.items:
                if item.relative_path == ".agents/active-profile.md" and not align_active_profile:
                    continue
                if item.severity in (DriftSeverity.OUTDATED, DriftSeverity.DESYNC, DriftSeverity.CUSTOMIZED) and not item.is_user_protected:
                    template_rel = self._template_for_target(item.relative_path)
                    base_hash = file_bases.get(item.relative_path)
                    if template_rel is None or base_hash is None or base_hash != item.local_hash:
                        continue
                    target_path = root / item.relative_path
                    if self._has_symlink_ancestor(root, target_path):
                        continue
                    rendered = self._render(template_rel)
                    if not self._replace_file_if_hash_unchanged(target_path, item.local_hash or "", rendered):
                        continue
                    updated_bases[item.relative_path] = compute_content_hash(rendered)

            # Réécriture atomique du manifeste après synchronisation.
            manifest_path = self._manifest_path(root)
            try:
                if updated_bases == file_bases:
                    return self.audit_workspace(root)
                manifest: dict[str, Any] = {}
                if manifest_path.exists() and not self._has_symlink_ancestor(root, manifest_path):
                    loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        manifest = loaded
                manifest.update({"workspace_path": root_str, "profile": self.active_profile, "synced_at": datetime.now(UTC).isoformat()})
                known_files = manifest.get("files")
                if not isinstance(known_files, dict):
                    known_files = {}
                manifest["files"] = {**known_files, **updated_bases}
                manifest["file_bases"] = {path: {"sha256": digest, "provenance": "generated"} for path, digest in updated_bases.items()}
                self._write_manifest_atomic(root, manifest)
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                logger.warning("Manifeste non actualisé après resynchronisation : %s", exc)

        return self.audit_workspace(root)

    def sync_active_profile_pointer(self, workspace_path: str | Path) -> bool:
        """Met à jour uniquement le pointeur du profil dans un workspace existant."""
        root = validate_workspace_path(workspace_path)
        agents_dir = root / ".agents"
        active_profile_path = agents_dir / "active-profile.md"

        if not root.is_dir() or agents_dir.is_symlink() or not agents_dir.is_dir() or active_profile_path.is_symlink() or not active_profile_path.is_file():
            return False

        template_rel = self._template_for_target(".agents/active-profile.md")
        if template_rel is None:
            raise RuntimeError("Gabarit active-profile.md absent du workspace.")

        rendered = self._render(template_rel, mcp_tools=[])
        with self._lock, self._workspace_lock(root):
            if self._has_symlink_ancestor(root, active_profile_path):
                return False
            local_hash = compute_file_hash(active_profile_path)
            base_hash = self._read_file_bases(root).get(".agents/active-profile.md")
            if base_hash is None or base_hash != local_hash:
                return True
            if active_profile_path.read_text(encoding="utf-8") != rendered:
                if not self._replace_file_if_hash_unchanged(active_profile_path, local_hash or "", rendered):
                    return True
                manifest_path = self._manifest_path(root)
                try:
                    loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                    if not isinstance(loaded, dict):
                        return True
                    bases = loaded.get("file_bases")
                    if not isinstance(bases, dict):
                        return True
                    bases[".agents/active-profile.md"] = {"sha256": compute_content_hash(rendered), "provenance": "generated"}
                    known = loaded.get("files")
                    if isinstance(known, dict):
                        known[".agents/active-profile.md"] = compute_content_hash(rendered)
                    self._write_manifest_atomic(root, loaded)
                except (OSError, UnicodeError, json.JSONDecodeError):
                    logger.warning("Base du pointeur non actualisée après changement de profil")
        return True

    def audit_workspace(self, workspace_path: str | Path) -> WorkspaceDriftReport:
        """Audite le workspace et retourne un :class:`WorkspaceDriftReport`.

        L'audit est dirigé par liste blanche : seuls les fichiers cibles des
        gabarits Jinja2 sont comparés (aucun ``os.walk`` aveugle). Les dossiers
        ``.git``, ``.venv``, ``scratch``, ``tools`` et ``__pycache__`` sont
        ignorés, les liens symboliques et dossiers utilisateur sanctuarisés.
        """
        root = validate_workspace_path(workspace_path)
        root_str = str(root)

        items: list[DriftItem] = []

        # Structure : le workspace doit exister en tant que répertoire.
        if not root.is_dir():
            items.append(
                DriftItem(
                    relative_path="",
                    category=DriftCategory.STRUCTURE,
                    severity=DriftSeverity.CRITICAL,
                    message="Racine du workspace absente ou non répertoire.",
                )
            )
            return WorkspaceDriftReport(
                workspace_path=root_str,
                is_initialized=False,
                overall_status=DriftSeverity.CRITICAL,
                items=items,
                active_profile_name=self.active_profile,
                detected_profile_name=None,
                drift_count=1,
            )

        # Audit dirigé par liste blanche des cibles de gabarits.
        file_bases = self._read_file_bases(root)
        for template_rel, target_rel in _TEMPLATE_TARGETS.items():
            target_path = root / target_rel
            category = _category_for(target_rel)

            # Lien symbolique sanctuarisé.
            if self._has_symlink_ancestor(root, target_path):
                items.append(
                    DriftItem(
                        relative_path=target_rel,
                        category=category,
                        severity=DriftSeverity.PROTECTED,
                        message="Lien symbolique sanctuarisé (jamais altéré).",
                        local_hash=None,
                        target_hash=None,
                        base_hash=None,
                        is_user_protected=True,
                    )
                )
                continue

            # Fichier cible attendu.
            local_hash = compute_file_hash(target_path)
            if not target_path.exists():
                items.append(
                    DriftItem(
                        relative_path=target_rel,
                        category=category,
                        severity=DriftSeverity.CRITICAL,
                        message="Fichier maître du workspace manquant.",
                        local_hash=None,
                        target_hash=None,
                        base_hash=None,
                    )
                )
                continue

            expected = self._render(template_rel)
            target_hash = compute_content_hash(expected)
            base_hash = file_bases.get(target_rel)
            if local_hash != target_hash:
                is_customized = base_hash is None or local_hash != base_hash
                items.append(
                    DriftItem(
                        relative_path=target_rel,
                        category=category,
                        severity=DriftSeverity.CUSTOMIZED if is_customized else DriftSeverity.OUTDATED,
                        message="Contenu local personnalisé ou provenance incertaine ; fichier préservé." if is_customized else "Empreinte obsolète par rapport au gabarit de référence.",
                        local_hash=local_hash,
                        base_hash=base_hash,
                        target_hash=target_hash,
                    )
                )
            else:
                items.append(
                    DriftItem(
                        relative_path=target_rel,
                        category=category,
                        severity=DriftSeverity.OK,
                        message="Conforme au gabarit de référence.",
                        local_hash=local_hash,
                        base_hash=base_hash,
                        target_hash=target_hash,
                    )
                )

        # Dossiers utilisateur sanctuarisés détectés structurellement
        # (pas d'os.walk aveugle : seule l'existence à la racine est constatée).
        for protected_dir in PROTECTED_DIRS:
            path = root / protected_dir
            if self._has_symlink_ancestor(root, path) or path.is_dir():
                items.append(
                    DriftItem(
                        relative_path=protected_dir,
                        category=DriftCategory.USER_CONTEXT,
                        severity=DriftSeverity.PROTECTED,
                        message="Dossier utilisateur sanctuarisé (jamais altéré).",
                        local_hash=None,
                        target_hash=None,
                        base_hash=None,
                        is_user_protected=True,
                    )
                )

        # Détection du profil actif déclaré dans le workspace.
        detected_profile: str | None = None
        profile_path = root / ".agents/active-profile.md"
        if not self._has_symlink_ancestor(root, profile_path) and profile_path.is_file():
            try:
                for line in profile_path.read_text(encoding="utf-8").splitlines():
                    if line.strip().lower().startswith("profil actif"):
                        detected_profile = line.split(":", 1)[1].strip() or None
                        break
            except (OSError, UnicodeDecodeError):
                logger.debug("Impossible de lire le profil actif du workspace")

        # État d'initialisation : les deux fichiers maîtres doivent exister.
        is_initialized = all(not self._has_symlink_ancestor(root, root / core) and (root / core).is_file() for core in CORE_FILES)

        # Statut global : pire sévérité parmi les dérives réelles
        # (hors OK et PROTECTED qui ne sont pas des dérives).
        drift_severities = [item.severity for item in items if item.severity not in (DriftSeverity.OK, DriftSeverity.PROTECTED)]
        overall_status = max(drift_severities, key=lambda s: _SEVERITY_RANK[s]) if drift_severities else DriftSeverity.OK

        drift_count = len(drift_severities)

        return WorkspaceDriftReport(
            workspace_path=root_str,
            is_initialized=is_initialized,
            overall_status=overall_status,
            items=items,
            active_profile_name=self.active_profile,
            detected_profile_name=detected_profile,
            drift_count=drift_count,
        )
