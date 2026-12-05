"""Tests d'intégration pour les outils FastMCP de drift et de synchronisation du workspace agentique (ADR 0059).

Valide les mutations disque, la résilience Git, le verrou de réentrance et les
invocations FastMCP en moins de 2 secondes.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from ankidraft.services.ai.mcp_server import mcp
from ankidraft.services.ai.workspace_sync_service import (
    DriftSeverity,
    WorkspaceDriftReport,
    WorkspaceSyncService,
)

pytestmark = pytest.mark.integration

_REQUIRED_CORE_FILES = ("AGENT.md", ".agents/mcp-catalog.md")


def _extract_text(res: Any) -> str:
    """Extrait le texte d'un :class:`CallToolResult` sans jamais indexer ``res[0]``."""
    return str(res.content[0].text) if hasattr(res, "content") and res.content else str(res)


def _call_mcp(tool_name: str, arguments: dict[str, Any]) -> str:
    """Appel synchrone d'un outil FastMCP via le helper d'extraction de texte."""

    async def _run() -> str:
        res = await mcp.call_tool(tool_name, arguments)
        return _extract_text(res)

    return asyncio.run(_run())


@pytest.fixture
def ws_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Répertoire de workspace de test isolé, situé sous le dossier utilisateur.

    ``validate_workspace_path`` exige un chemin sous ``Path.home()`` ; on l'ancre
    donc sous home avec un nom unique par worker pour rester sain sous xdist.
    """
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    root = tmp_path / f"workspace_{uuid.uuid4().hex[:8]}"
    root.mkdir(parents=True, exist_ok=True)
    yield root
    shutil.rmtree(root, ignore_errors=True)


def test_initialize_workspace_creates_gitignore_agents_and_manifest(ws_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """L'initialisation déploie .gitignore, les fichiers maîtres et le manifeste atomique."""
    inherited_repo = ws_root.parent / "inherited_repo"
    monkeypatch.setenv("GIT_DIR", str(inherited_repo / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(inherited_repo))
    monkeypatch.setenv("GIT_INDEX_FILE", str(inherited_repo / ".git" / "index"))
    service = WorkspaceSyncService()

    report = service.initialize_workspace(ws_root)

    assert isinstance(report, WorkspaceDriftReport)
    skill = ws_root / ".agents/skills/general/consulter-documentation-mcp/SKILL.md"
    assert skill.is_file()
    assert "search_app_documentation" in skill.read_text(encoding="utf-8")
    assert 'scope="dev"' in skill.read_text(encoding="utf-8")
    assert "docs://topics" in skill.read_text(encoding="utf-8")
    assert report.is_initialized is True
    assert report.overall_status == DriftSeverity.OK

    for core in _REQUIRED_CORE_FILES:
        assert (ws_root / core).is_file(), f"fichier maître manquant : {core}"

    gitignore = (ws_root / ".gitignore").read_text(encoding="utf-8")
    assert ".venv/" in gitignore
    assert "__pycache__/" in gitignore

    manifest = json.loads((ws_root / ".agents/.ankidraft-sync.json").read_text(encoding="utf-8"))
    assert manifest["workspace_path"] == str(ws_root)
    assert "initialized_at" in manifest
    assert "files" in manifest

    # Le dépôt Git local a été initialisé (ou le binaire git est absent, repli toléré).
    if shutil.which("git"):
        assert (ws_root / ".git").is_dir()


def test_initialize_workspace_refuses_non_empty_without_signature(ws_root: Path) -> None:
    """Refuse d'écrire sur un dossier non vide sans signature AnkiForge sauf force=True."""
    (ws_root / "fichier_inconnu.txt").write_text("bruit", encoding="utf-8")

    service = WorkspaceSyncService()
    report = service.initialize_workspace(ws_root)

    assert report.is_initialized is False
    assert report.reason_code == "workspace_not_empty"
    assert report.overall_status.value == "CRITICAL"
    # Rien n'a été écrit : pas de .git, pas de .agents.
    assert not (ws_root / ".git").exists()
    assert not (ws_root / ".agents").exists()

    # Avec force=True, l'initialisation s'impose.
    report_forced = service.initialize_workspace(ws_root, force=True)
    assert report_forced.is_initialized is True
    assert (ws_root / "AGENT.md").is_file()


def test_initialize_workspace_preserves_existing_files_and_manifest(ws_root: Path) -> None:
    """Une relance complète seulement les absences sans modifier les contenus présents."""
    sentinel = ws_root / "AGENT.md"
    sentinel.write_text("guide personnalisé\n", encoding="utf-8")
    service = WorkspaceSyncService(mcp_tools=[], active_profile="profil_test")
    service._try_init_git = lambda _target: False

    report = service.initialize_workspace(ws_root, force=True)
    assert sentinel.read_text(encoding="utf-8") == "guide personnalisé\n"
    assert (ws_root / ".agents/mcp-catalog.md").is_file()
    assert report.is_initialized is True

    manifest_path = ws_root / ".agents/.ankidraft-sync.json"
    first_manifest = manifest_path.read_bytes()
    service.initialize_workspace(ws_root, force=True)
    assert manifest_path.read_bytes() == first_manifest


def test_initialize_workspace_can_resume_after_partial_publication(ws_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    service = WorkspaceSyncService(mcp_tools=[], active_profile="test")
    publish = service._publish_exclusive

    def fail_readme(target: Path, content: str) -> None:
        if target.name == "README.md":
            raise OSError("Écriture interrompue")
        publish(target, content)

    with monkeypatch.context() as context:
        context.setattr(service, "_publish_exclusive", fail_readme)
        first = service.initialize_workspace(ws_root)
    assert first.reason_code == "workspace_partial"
    assert not (ws_root / "README.md").exists()
    manifest_path = ws_root / ".agents/.ankidraft-sync.json"
    original_bases = json.loads(manifest_path.read_text(encoding="utf-8"))["file_bases"]
    assert "AGENT.md" in original_bases

    second = service.initialize_workspace(ws_root)
    new_bases = json.loads(manifest_path.read_text(encoding="utf-8"))["file_bases"]
    assert second.is_initialized and second.reason_code is None
    assert "README.md" in new_bases
    assert all(new_bases[path] == base for path, base in original_bases.items())


def test_initialize_workspace_preserves_symlinked_parent(ws_root: Path, tmp_path: Path) -> None:
    """Un parent symbolique interne est signalé sans écrire dans sa cible."""
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "mcp-catalog.md"
    sentinel.write_text("sentinelle", encoding="utf-8")
    (ws_root / ".agents").symlink_to(outside, target_is_directory=True)

    report = WorkspaceSyncService(mcp_tools=[], active_profile="profil_test").initialize_workspace(ws_root, force=True)

    assert sentinel.read_text(encoding="utf-8") == "sentinelle"
    assert report.reason_code == "workspace_partial"
    assert any(".agents/mcp-catalog.md" in item.relative_path for item in report.items)


def test_sync_workspace_updates_generated_base_and_preserves_customized_file(ws_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Une évolution du gabarit est appliquée depuis une base fiable, une personnalisation reste intacte."""
    service = WorkspaceSyncService()
    original_render = service._render
    catalog_template = service._template_for_target(".agents/mcp-catalog.md")
    assert catalog_template is not None
    service.initialize_workspace(ws_root)

    catalog = ws_root / ".agents/mcp-catalog.md"
    original = catalog.read_text(encoding="utf-8")
    monkeypatch.setattr(service, "_render", lambda template_rel, **kwargs: original + "\n# évolution amont\n" if template_rel == catalog_template else original_render(template_rel, **kwargs))
    service.sync_workspace(ws_root, align_active_profile=False)
    evolved = catalog.read_text(encoding="utf-8")
    assert evolved.endswith("# évolution amont\n")

    # Une retouche locale après synchronisation n'est plus égale à la base publiée.
    catalog.write_text(evolved + "# personnalisation locale\n", encoding="utf-8")
    monkeypatch.setattr(service, "_render", original_render)

    # Fichier utilisateur sanctuarisé qui doit survivre à la synchronisation.
    user_dir = ws_root / "profiles" / "test"
    user_dir.mkdir(parents=True, exist_ok=True)
    (user_dir / "perso.md").write_text("contenu utilisateur à préserver", encoding="utf-8")

    report = service.sync_workspace(ws_root, align_active_profile=True)

    assert isinstance(report, WorkspaceDriftReport)
    # Le fichier personnalisé est conservé.
    assert catalog.read_text(encoding="utf-8").endswith("# personnalisation locale\n")
    # Le fichier utilisateur est intact.
    assert (user_dir / "perso.md").read_text(encoding="utf-8") == "contenu utilisateur à préserver"
    # Le manifeste a été réécrit (présence du fichier .tmp supprimé par replace).
    assert not (ws_root / ".agents/.ankidraft-sync.json.tmp").exists()
    assert (ws_root / ".agents/.ankidraft-sync.json").is_file()


def test_sync_workspace_does_not_trust_legacy_files_manifest(ws_root: Path) -> None:
    """Un manifeste hérité avec seulement `files` ne prouve pas la provenance."""
    service = WorkspaceSyncService()
    service.initialize_workspace(ws_root)
    manifest_path = ws_root / ".agents/.ankidraft-sync.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.pop("file_bases", None)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    catalog = ws_root / ".agents/mcp-catalog.md"
    before = catalog.read_text(encoding="utf-8")
    catalog.write_text(before + "\n# local\n", encoding="utf-8")

    service.sync_workspace(ws_root, align_active_profile=False)

    assert catalog.read_text(encoding="utf-8").endswith("# local\n")


def test_sync_workspace_can_leave_profile_pointer_untouched(ws_root: Path) -> None:
    """L'option de désalignement exclut le pointeur du parcours général."""
    service = WorkspaceSyncService(active_profile="profil_test")
    service.initialize_workspace(ws_root)
    pointer = ws_root / ".agents/active-profile.md"
    pointer.write_text("Profil actif : choix_local\n", encoding="utf-8")

    service.sync_workspace(ws_root, align_active_profile=False)

    assert pointer.read_text(encoding="utf-8") == "Profil actif : choix_local\n"


def test_sync_active_profile_pointer_updates_generated_pointer(ws_root: Path) -> None:
    """Une bascule de profil actualise le pointeur généré et son chemin de contexte."""
    WorkspaceSyncService(active_profile="ancien_profil").initialize_workspace(ws_root)
    service = WorkspaceSyncService(active_profile="nouveau_profil")

    assert service.sync_active_profile_pointer(ws_root) is True

    content = (ws_root / ".agents/active-profile.md").read_text(encoding="utf-8")
    assert "Profil actif : nouveau_profil" in content
    assert ".agents/profiles/nouveau_profil/profile-context.md" in content


def test_reentrant_lock_serializes_writes(ws_root: Path) -> None:
    """Le verrou est réentrant : un même thread peut réinitialiser puis resynchroniser sans blocage."""
    service = WorkspaceSyncService()

    service.initialize_workspace(ws_root)
    service.sync_workspace(ws_root, align_active_profile=True)
    service.initialize_workspace(ws_root, force=True)
    assert (ws_root / "AGENT.md").is_file()
    assert (ws_root / ".agents/mcp-catalog.md").is_file()


def test_workspace_lock_preserves_concurrent_manifest_updates(ws_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Deux instances relisent le manifeste sous verrou et conservent leurs bases respectives."""
    service_a = WorkspaceSyncService(active_profile="profil_a")
    service_b = WorkspaceSyncService(active_profile="profil_b")
    service_a._try_init_git = lambda _target: False
    service_a.initialize_workspace(ws_root)

    first_replace_started = threading.Event()
    release_first_replace = threading.Event()
    second_lock_acquired = threading.Event()
    original_replace = WorkspaceSyncService._replace_manifest_if_unchanged
    original_lock_b = service_b._workspace_lock
    replace_count = 0
    replace_count_lock = threading.Lock()
    errors: list[BaseException] = []

    def pause_first_replace(path: Path, previous: bytes, updated: dict[str, Any]) -> None:
        nonlocal replace_count
        with replace_count_lock:
            replace_count += 1
            is_first_replace = replace_count == 1
        if is_first_replace:
            first_replace_started.set()
            if not release_first_replace.wait(timeout=5):
                raise TimeoutError("La première mise à jour du manifeste n'a pas été libérée.")
        original_replace(path, previous, updated)

    @contextmanager
    def observe_second_lock(root: Path) -> Iterator[None]:
        with original_lock_b(root):
            second_lock_acquired.set()
            yield

    monkeypatch.setattr(WorkspaceSyncService, "_replace_manifest_if_unchanged", staticmethod(pause_first_replace))
    monkeypatch.setattr(service_b, "_workspace_lock", observe_second_lock)

    def add_base(service: WorkspaceSyncService, relative: str, digest: str) -> None:
        try:
            with service._workspace_lock(ws_root):
                service._record_initial_file_bases(ws_root, service.active_profile, {relative: digest})
        except BaseException as exc:
            errors.append(exc)

    first = threading.Thread(target=add_base, args=(service_a, "profiles/a.md", "hash-a"))
    second = threading.Thread(target=add_base, args=(service_b, "profiles/b.md", "hash-b"))
    first.start()
    assert first_replace_started.wait(timeout=5)
    second.start()
    try:
        assert not second_lock_acquired.wait(timeout=0.2)
    finally:
        release_first_replace.set()
    first.join(timeout=5)
    second.join(timeout=5)

    assert not first.is_alive() and not second.is_alive()
    assert errors == []
    manifest = json.loads((ws_root / ".agents/.ankidraft-sync.json").read_text(encoding="utf-8"))
    assert manifest["file_bases"]["profiles/a.md"]["sha256"] == "hash-a"
    assert manifest["file_bases"]["profiles/b.md"]["sha256"] == "hash-b"


def test_fastmcp_audit_workspace_drift_returns_json_report(ws_root: Path) -> None:
    """L'outil FastMCP audit_workspace_drift retourne le rapport JSON complet."""
    # On initialise d'abord pour avoir un workspace cohérent.
    WorkspaceSyncService().initialize_workspace(ws_root)

    text = _call_mcp("audit_workspace_drift", {"workspace_path": str(ws_root)})
    data = json.loads(text)

    assert data["is_initialized"] is True
    assert data["workspace_path"] == str(ws_root)
    assert "items" in data
    assert "overall_status" in data
    assert "drift_count" in data


def test_fastmcp_init_agent_workspace_uses_common_initializer(ws_root: Path) -> None:
    """Avec destination, FastMCP livre le socle commun et un rapport JSON."""
    text = _call_mcp("init_agent_workspace", {"workspace_path": str(ws_root)})
    data = json.loads(text)
    assert data["is_initialized"] is True
    assert (ws_root / "AGENT.md").is_file()
    assert (ws_root / ".agents/mcp-catalog.md").is_file()
    agent_guide = (ws_root / "AGENT.md").read_text(encoding="utf-8")
    skill_path = ws_root / ".agents/skills/general/consulter-documentation-mcp/SKILL.md"
    assert skill_path.is_file()
    assert "consulter-documentation-mcp" in agent_guide
    assert "Consulter la documentation MCP" in skill_path.read_text(encoding="utf-8")


def test_fastmcp_init_agent_workspace_reports_refusal_without_writing(ws_root: Path) -> None:
    """Le refus d'une destination inconnue est sérialisé avant toute écriture."""
    (ws_root / "personal.md").write_text("préserver", encoding="utf-8")
    data = json.loads(_call_mcp("init_agent_workspace", {"workspace_path": str(ws_root)}))
    assert data["reason_code"] == "workspace_not_empty"
    assert data["is_initialized"] is False
    assert not (ws_root / ".agents").exists()


def test_fastmcp_init_agent_workspace_serializes_invalid_path() -> None:
    """Les chemins refusés par le confinement restent des rapports JSON MCP."""
    data = json.loads(_call_mcp("init_agent_workspace", {"workspace_path": "/"}))
    assert data["reason_code"] == "workspace_path_refused"
    assert data["is_initialized"] is False


def test_fastmcp_init_agent_workspace_keeps_guide_without_destination() -> None:
    """Sans destination, l'outil conserve le retour textuel historique."""
    text = _call_mcp("init_agent_workspace", {"workspace_path": "  ", "agent_type": "generic"})
    assert not text.lstrip().startswith("{")
    assert "init_agent_workspace" in text


def test_fastmcp_sync_agent_workspace_executes_and_returns_report(ws_root: Path) -> None:
    """L'outil FastMCP sync_agent_workspace exécute la synchronisation et retourne le rapport."""
    WorkspaceSyncService().initialize_workspace(ws_root)

    text = _call_mcp("sync_agent_workspace", {"workspace_path": str(ws_root), "align_active_profile": True})
    data = json.loads(text)

    assert data["is_initialized"] is True
    assert data["workspace_path"] == str(ws_root)
    assert isinstance(data["items"], list)


def test_check_guide_version_keeps_legacy_hash_shape_and_audits_modern_workspace(ws_root: Path) -> None:
    from ankidraft.services.ai.mcp_server import _GUIDE_VERSION_HASH

    legacy_path = ws_root / "AGENT.md"
    legacy_path.write_text(f"<!-- ankidraft-guide-version:sha256:{_GUIDE_VERSION_HASH} -->\n", encoding="utf-8")
    legacy = json.loads(_call_mcp("check_guide_version", {"file_path": str(legacy_path)}))
    assert legacy == {"current_hash": _GUIDE_VERSION_HASH, "stale": False, "file_path": str(legacy_path), "file_hash": _GUIDE_VERSION_HASH}

    modern_root = ws_root / "modern"
    modern_root.mkdir()
    WorkspaceSyncService().initialize_workspace(modern_root)
    modern = json.loads(_call_mcp("check_guide_version", {"workspace_path": str(modern_root)}))
    assert set(modern) == {"current_hash", "stale", "file_path"}
    assert modern["stale"] is False
    assert modern["file_path"] == str(modern_root / "AGENT.md")

    expected_skill = modern_root / ".agents/skills/meta/evolution-skills/SKILL.md"
    expected_skill.unlink()
    stale = json.loads(_call_mcp("check_guide_version", {"workspace_path": str(modern_root)}))
    assert stale["stale"] is True

    legacy_inside_modern = modern_root / "ANKIFORGE_GUIDE.md"
    legacy_inside_modern.write_bytes(legacy_path.read_bytes())
    explicit_file = json.loads(_call_mcp("check_guide_version", {"workspace_path": str(modern_root), "file_path": str(legacy_inside_modern)}))
    assert explicit_file == {**legacy, "file_path": str(legacy_inside_modern)}
