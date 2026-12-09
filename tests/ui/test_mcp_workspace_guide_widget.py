"""Tests headless pytest-qt pour la refonte adaptative de MCPWorkspaceGuideWidget.

Cible : tests/ui/test_mcp_workspace_guide_widget.py
Commande ciblée : uv run pytest tests/ui/test_mcp_workspace_guide_widget.py
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt

from ankidraft.services.ai.workspace_sync_service import (
    _TEMPLATE_TARGETS,
    WorkspaceSyncService,
)
from ankidraft.ui.views.consultant_view.widgets.mcp_workspace_guide_widget import (
    MCPWorkspaceGuideWidget,
)

pytestmark = pytest.mark.ui


@pytest.fixture
def ws_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Crée un répertoire de workspace temporaire sous le dossier utilisateur (confinement validate_workspace_path)."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    name = f"ws-{uuid.uuid4().hex[:8]}"
    path = tmp_path / name
    path.mkdir(parents=True, exist_ok=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def service() -> WorkspaceSyncService:
    """Service sans introspection MCP (tests déterministes et rapides)."""
    return WorkspaceSyncService(mcp_tools=[], active_profile="profil_test")


def _write_conformant_workspace(workspace: Path, service: WorkspaceSyncService) -> None:
    for template_rel, target_rel in _TEMPLATE_TARGETS.items():
        target_path = workspace / target_rel
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(service._render(template_rel), encoding="utf-8")


def test_qsettings_persistence_across_instances(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    """Le chemin de workspace est mémorisé dans QSettings et rechargé à l'instanciation."""
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget.edit_workspace_path.editingFinished.emit()
    widget.btn_verify_drift.click()

    restored = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(restored)
    assert restored.edit_workspace_path.text() == str(ws_path)


def test_qsettings_fallback_path(qtbot, service: WorkspaceSyncService) -> None:
    """Sans chemin mémorisé (ou si le chemin mémorisé est la racine home), repli sur ~/ankidraft_agentique."""
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget._settings.remove("mcp/last_agent_workspace_path")
    widget._restore_workspace_path()
    expected = str(Path.home() / "ankidraft_agentique")
    assert widget.edit_workspace_path.text() == expected


def test_verify_drift_updates_badge_and_splitter(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    """Le clic sur Vérifier le drift met à jour le hero badge, la matrice et le splitteur."""
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget.resize(1200, 800)

    size_calls: list[list[int]] = []
    with patch.object(widget.splitter, "setSizes", side_effect=lambda s: size_calls.append(list(s))):
        widget.btn_verify_drift.click()

    assert "Non Initialisé" in widget.hero_badge.text()
    assert widget.matrix.rowCount() == 6
    # Déjà en not_initialisé depuis le constructeur : aucune transition de splitteur.
    assert size_calls == []

    _write_conformant_workspace(ws_path, service)
    size_calls.clear()
    with patch.object(widget.splitter, "setSizes", side_effect=lambda s: size_calls.append(list(s))):
        widget.btn_verify_drift.click()

    assert "Synchronisé" in widget.hero_badge.text()
    assert [450, 550] in size_calls


def test_splitter_adaptive_layout_transitions(qtbot, service: WorkspaceSyncService) -> None:
    """_update_adaptive_layout applique les ratios par état et ne relaye pas un état identique."""
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)

    size_calls: list[list[int]] = []
    with patch.object(widget.splitter, "setSizes", side_effect=lambda s: size_calls.append(list(s))):
        widget._update_adaptive_layout("drift_detected")
        widget._update_adaptive_layout("drift_detected")
        widget._update_adaptive_layout("synchronized")
        widget._update_adaptive_layout("not_initialized")

    assert size_calls == [[500, 500], [450, 550], [650, 350]]


def test_init_and_sync_buttons(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    """Les boutons Amorcer et Resynchroniser pilotent le service et actualisent l'UI."""
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget.resize(1200, 800)

    widget.btn_init_workspace.click()
    assert "Synchronisé" in widget.hero_badge.text()
    skill = ws_path / ".agents/skills/general/consulter-documentation-mcp/SKILL.md"
    assert skill.is_file()
    assert "list_app_doc_topics" in skill.read_text(encoding="utf-8")

    widget.btn_sync_workspace.click()
    assert "Synchronisé" in widget.hero_badge.text()


def test_matrix_rows_reflect_report(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    """La matrice de conformité affiche une ligne par composant du rapport."""
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget.resize(1200, 800)
    widget.btn_verify_drift.click()

    assert widget.matrix.rowCount() == 6
    labels = [widget.matrix.item(row, 0).text() for row in range(widget.matrix.rowCount())]
    assert "Structure" in labels
    assert "Profil actif" in labels
    assert "Catalogue FastMCP" in labels
    assert "Conventions" in labels
    assert "Compétences" in labels
    assert "Éléments utilisateur protégés" in labels


def test_cleanup_qt_widgets(qtbot, service: WorkspaceSyncService) -> None:
    """Le widget se nettoie sans verrou résiduel (mock_db / cleanup_qt_widgets)."""
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(Path.home() / ".ankidraft-test-workspaces-ui"))
    widget.btn_verify_drift.click()


def test_workspace_file_editor_saves_user_markdown_and_detects_conflict(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    from PySide6.QtWidgets import QMessageBox

    note = ws_path / "notes.md"
    note.write_text("# Original", encoding="utf-8")
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget.btn_verify_drift.click()
    matches = widget.workspace_tree.findItems("notes.md", Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive)
    assert matches
    widget.workspace_tree.itemActivated.emit(matches[0], 0)
    assert widget.page_file_preview.toMarkdown().startswith("# Original")
    widget._enable_file_editing()
    widget.page_file_editor.setPlainText("# Draft")
    assert widget.is_dirty()

    note.write_text("# External", encoding="utf-8")
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
        assert not widget._save_open_file()
    assert widget.page_file_editor.toPlainText() == "# Draft"
    assert note.read_text(encoding="utf-8") == "# External"

    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        assert not widget._save_open_file()
    assert widget.page_file_editor.toPlainText() == "# External"
    assert not widget.is_dirty()


def test_workspace_file_editor_keeps_technical_markdown_read_only(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget.btn_init_workspace.click()
    matches = widget.workspace_tree.findItems("AGENT.md", Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive)
    assert matches
    widget.workspace_tree.itemActivated.emit(matches[0], 0)
    assert not widget.btn_file_edit.isEnabled()


def test_workspace_file_editor_preserves_draft_when_workspace_switch_is_cancelled(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    from PySide6.QtWidgets import QMessageBox

    note = ws_path / "notes.md"
    note.write_text("# Original", encoding="utf-8")
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget.btn_verify_drift.click()
    assert widget.open_workspace_file("notes.md")
    widget._enable_file_editing()
    widget.page_file_editor.setPlainText("# Draft")

    widget.edit_workspace_path.setText(str(ws_path / "another"))
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
        widget.edit_workspace_path.editingFinished.emit()

    assert widget.edit_workspace_path.text() == str(ws_path)
    assert widget.page_file_editor.toPlainText() == "# Draft"
    assert widget.is_dirty()


def test_workspace_file_controller_refuses_symbolic_links(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    outside = ws_path.parent / "outside.md"
    outside.write_text("protected", encoding="utf-8")
    link = ws_path / "linked.md"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Les liens symboliques ne sont pas disponibles sur cette plateforme.")
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget._load_workspace_tree()
    with pytest.raises(ValueError, match="Lien symbolique refusé"):
        widget._file_controller.read("linked.md")
    assert outside.read_text(encoding="utf-8") == "protected"


def test_init_workspace_non_empty_dir_prompts_and_forces(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    """Un dossier non vide sans signature demande confirmation puis force l'amorçage."""
    from PySide6.QtWidgets import QMessageBox

    (ws_path / "notes_existantes.txt").write_text("contenu", encoding="utf-8")

    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))

    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as mock_question:
        widget.btn_init_workspace.click()
        mock_question.assert_called_once()

    assert (ws_path / "AGENT.md").is_file()
    assert "Synchronisé" in widget.hero_badge.text()
    # La ligne Conventions (index 3) doit être conforme et non 'Absent'
    assert widget.matrix.item(3, 2).text() != "Conventions manquantes"


def test_init_workspace_ignores_ds_store_without_prompt(qtbot, ws_path: Path, service: WorkspaceSyncService) -> None:
    """Un dossier ne contenant que .DS_Store est considéré comme vide et s'amorce directement."""
    from PySide6.QtWidgets import QMessageBox

    (ws_path / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")

    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))

    with patch.object(QMessageBox, "question") as mock_question:
        widget.btn_init_workspace.click()
        mock_question.assert_not_called()

    assert (ws_path / "AGENT.md").is_file()
    assert "Synchronisé" in widget.hero_badge.text()

    # Sélection de chaque ligne de la matrice pour vérifier l'inspecteur contextuel
    for row_idx in range(widget.matrix.rowCount()):
        widget.matrix.selectRow(row_idx)
    assert widget.lbl_inspector_target.text() != ""


def test_note_type_reference_skeleton_uses_model_metadata_and_preserves_edits(ws_path: Path) -> None:
    from ankidraft.database.models import NoteTypeModel
    from ankidraft.services.ai.workspace_file_controller import WorkspaceFileController

    note_type = NoteTypeModel.create(name="Référence test", anki_id=872301, fields_schema='["Question", "Réponse"]', templates='[{"name":"Carte directe"}]')
    controller = WorkspaceFileController(ws_path)
    inventory = controller.inspect_note_type_references("profil_test")
    assert any(item.note_type.id == note_type.id and item.status == "absent" for item in inventory)

    results = controller.complete_note_type_references("profil_test")
    reference = next(item for item in results if item.note_type.id == note_type.id)
    assert reference.status == "lié"
    assert reference.relative_path is not None
    skeleton_path = ws_path / reference.relative_path
    content = skeleton_path.read_text(encoding="utf-8")
    assert "À compléter" in content
    assert "1. Question\n2. Réponse" in content
    assert "Carte directe" in content
    assert "Identifiant SQLite local : `" + str(note_type.id) in content

    skeleton_path.write_text(content + "\nAjout manuel préservé.\n", encoding="utf-8")
    controller.complete_note_type_references("profil_test")
    assert "Ajout manuel préservé." in skeleton_path.read_text(encoding="utf-8")


def test_note_type_reference_does_not_match_name_or_foreign_profile_id(ws_path: Path) -> None:
    from ankidraft.database.models import NoteTypeModel
    from ankidraft.services.ai.workspace_file_controller import WorkspaceFileController

    note_type = NoteTypeModel.create(name="Homonyme", fields_schema='["Front", "Back"]', templates="[]")
    references = ws_path / ".agents/rules/_shared_models"
    references.mkdir(parents=True)
    (references / "homonyme.md").write_text(
        "# Homonyme\n| **Nom exact du modèle** | `Homonyme` |\n| **Identifiant SQLite** | ID `" + str(note_type.id) + "` (profil `autre_profil`) |\n",
        encoding="utf-8",
    )
    item = next(item for item in WorkspaceFileController(ws_path).inspect_note_type_references("profil_test") if item.note_type.id == note_type.id)
    assert item.status == "à confirmer"
    assert item.candidates == (".agents/rules/_shared_models/homonyme.md",)
    completed = WorkspaceFileController(ws_path).complete_note_type_references("profil_test")
    unresolved = next(entry for entry in completed if entry.note_type.id == note_type.id)
    assert unresolved.status == "à confirmer"
    skeletons = list((ws_path / ".agents/profiles/profil_test/note-type-references").glob(f"{note_type.id}-*.md"))
    assert skeletons == []
    index = ws_path / ".agents/profiles/profil_test/note-type-references.md"
    assert not index.exists()


def test_note_type_reference_external_candidate_is_read_only_until_explicit_copy(ws_path: Path, tmp_path: Path) -> None:
    from ankidraft.database.models import NoteTypeModel
    from ankidraft.services.ai.workspace_file_controller import WorkspaceFileController

    note_type = NoteTypeModel.create(name="External unique", anki_id=872302, fields_schema='["Front", "Back"]', templates="[]")
    external = tmp_path / "reference-external"
    external.mkdir()
    source = external / "model.md"
    source.write_text(
        "# Référence\n| **Nom exact du modèle** | `External unique` |\n",
        encoding="utf-8",
    )
    private_reference = external / ".agents/profiles/another/private.md"
    private_reference.parent.mkdir(parents=True)
    private_reference.write_text(
        "# Référence privée\n| **Nom exact du modèle** | `External unique` |\n",
        encoding="utf-8",
    )
    linked_source: Path | None = external / "linked-reference.md"
    try:
        linked_source.symlink_to(source)
    except OSError:
        linked_source = None
    controller = WorkspaceFileController(ws_path)
    without_choice = next(item for item in controller.inspect_note_type_references("profil_test") if item.note_type.id == note_type.id)
    assert without_choice.status == "absent"
    with_choice = next(item for item in controller.inspect_note_type_references("profil_test", external_directories=(external,)) if item.note_type.id == note_type.id)
    assert with_choice.status == "à confirmer"
    assert with_choice.candidates == (str(source),)
    assert str(private_reference) not in with_choice.candidates
    if linked_source is not None:
        assert str(linked_source) not in with_choice.candidates
    assert controller.read_external_candidate(str(source), (external,)).startswith("# Référence")

    completed = controller.complete_note_type_references(
        "profil_test",
        confirmed={note_type.id: str(source)},
        external_directories=(external,),
    )
    result = next(item for item in completed if item.note_type.id == note_type.id)
    assert result.status == "lié"
    assert result.relative_path is not None and result.relative_path.startswith(".agents/profiles/profil_test/note-type-references/imported/")
    assert (ws_path / result.relative_path).read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
    assert source.read_text(encoding="utf-8").startswith("# Référence")


def test_note_type_reference_repair_requires_explicit_choice_and_preserves_index_notes(ws_path: Path) -> None:
    from ankidraft.database.models import NoteTypeModel
    from ankidraft.services.ai.workspace_file_controller import WorkspaceFileController

    note_type = NoteTypeModel.create(name="Broken exact", anki_id=872303, fields_schema='["Front", "Back"]', templates="[]")
    rules = ws_path / ".agents/rules/_shared_models"
    rules.mkdir(parents=True)
    candidate = rules / "broken-exact.md"
    candidate.write_text(
        "# Fiche\n| **Nom exact du modèle** | `Broken exact` |\n",
        encoding="utf-8",
    )
    index = ws_path / ".agents/profiles/profil_test/note-type-references.md"
    index.parent.mkdir(parents=True)
    index.write_text(
        f"# Références des types de notes\n\nAjout manuel à préserver.\n\n| ID local | Fiche relative |\n|---:|---|\n| {note_type.id} | `missing.md` |\n",
        encoding="utf-8",
    )
    controller = WorkspaceFileController(ws_path)
    initial_index = index.read_text(encoding="utf-8")
    item = next(item for item in controller.inspect_note_type_references("profil_test") if item.note_type.id == note_type.id)
    assert item.status == "lien cassé"
    assert item.candidates == (".agents/rules/_shared_models/broken-exact.md",)
    assert index.read_text(encoding="utf-8") == initial_index
    unchanged = controller.complete_note_type_references("profil_test")
    assert next(entry for entry in unchanged if entry.note_type.id == note_type.id).status == "lien cassé"
    assert index.read_text(encoding="utf-8") == initial_index

    repaired_path = controller.repair_note_type_reference(note_type.id, item.candidates[0], profile="profil_test")
    assert repaired_path == item.candidates[0]
    updated_index = index.read_text(encoding="utf-8")
    assert "Ajout manuel à préserver." in updated_index
    assert f"| {note_type.id} | `{repaired_path}` |" in updated_index


def test_note_type_reference_widget_scans_only_explicitly_selected_external_folder(
    qtbot,
    ws_path: Path,
    service: WorkspaceSyncService,
    tmp_path: Path,
) -> None:
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFileDialog, QTableWidget

    from ankidraft.database.models import NoteTypeModel

    note_type = NoteTypeModel.create(name="Widget external", anki_id=872304, fields_schema='["Front", "Back"]', templates="[]")
    external = tmp_path / "widget-external"
    external.mkdir()
    (external / "reference.md").write_text(
        "# Référence\n| **Nom exact du modèle** | `Widget external` |\n",
        encoding="utf-8",
    )
    widget = MCPWorkspaceGuideWidget(service=service)
    qtbot.addWidget(widget)
    widget.edit_workspace_path.setText(str(ws_path))
    widget._load_workspace_tree()

    def drive_dialog(dialog: QDialog) -> int:
        table = dialog.findChild(QTableWidget)
        assert table is not None
        row = next(index for index in range(table.rowCount()) if table.item(index, 0).text() == note_type.name)
        assert table.item(row, 2).text() == "absent"
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(external)):
            next(button for button in buttons.buttons() if button.text() == "Ajouter un dossier externe").click()
        assert table.item(row, 2).text() == "à confirmer"
        assert str(external / "reference.md") in table.item(row, 3).text()
        dialog.accept()
        return 0

    with patch.object(QDialog, "exec", drive_dialog):
        widget._show_note_type_references()
