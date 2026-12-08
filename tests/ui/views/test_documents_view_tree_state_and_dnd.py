"""Tests de persistance et de glisser-déposer de l'arbre Documents."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDragLeaveEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QInputDialog, QTextBrowser, QTreeWidget, QTreeWidgetItem

from ankidraft.database.models import DocumentModel, FolderModel
from ankidraft.repositories.setting_repository import SettingRepository
from ankidraft.ui.views.documents_view import DocumentsView
from ankidraft.ui.views.documents_view.dialogs import FolderCreateDialog

pytestmark = pytest.mark.ui


@pytest.fixture(autouse=True)
def _mock_web_preview(monkeypatch: pytest.MonkeyPatch) -> None:
    class MockWebPreview(QTextBrowser):
        def setHtmlSafe(self, html: str, base_url: Any = None) -> None:
            self.setHtml(html)

        def cleanup(self) -> None:
            self.clear()

    monkeypatch.setattr("ankidraft.ui.widgets.katex_editor.SafeWebEngineView", MockWebPreview)


def _find_item(view: DocumentsView, item_type: str, item_id: int) -> QTreeWidgetItem | None:
    def search(parent: QTreeWidget | QTreeWidgetItem) -> QTreeWidgetItem | None:
        count = parent.topLevelItemCount() if isinstance(parent, QTreeWidget) else parent.childCount()
        for index in range(count):
            item = parent.topLevelItem(index) if isinstance(parent, QTreeWidget) else parent.child(index)
            if item is None:
                continue
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if data and data.get("type") == item_type and data.get("id") == item_id:
                return item
            found = search(item)
            if found is not None:
                return found
        return None

    return search(view.tree_explorer)


def test_collapsed_folders_persist_and_refresh_preserves_selection(qtbot: Any, mock_db: Any) -> None:
    suffix = uuid.uuid4().hex[:8]
    folder = FolderModel.create(name=f"Parent_{suffix}")
    doc = DocumentModel.create(title=f"Document_{suffix}", content="Contenu", folder=folder)
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)

    folder_item = _find_item(view, "folder", folder.id)
    doc_item = _find_item(view, "doc", doc.id)
    assert folder_item is not None and doc_item is not None
    folder_item.setExpanded(False)
    view.tree_explorer.setCurrentItem(doc_item)
    view.refresh_data()

    restored_folder = _find_item(view, "folder", folder.id)
    restored_doc = _find_item(view, "doc", doc.id)
    assert restored_folder is not None and restored_folder.isExpanded() is False
    assert restored_doc is not None and view.tree_explorer.currentItem() is restored_doc
    assert SettingRepository().get_setting("documents/collapsed_folder_ids") == [folder.id]

    reopened_view = DocumentsView(ai_manager=None)
    qtbot.addWidget(reopened_view)
    reopened_folder = _find_item(reopened_view, "folder", folder.id)
    assert reopened_folder is not None and reopened_folder.isExpanded() is False


def test_filter_restores_expansion_state(qtbot: Any, mock_db: Any) -> None:
    suffix = uuid.uuid4().hex[:8]
    parent = FolderModel.create(name=f"Parent_{suffix}")
    child = FolderModel.create(name=f"Parent_{suffix}::Child_{suffix}")
    DocumentModel.create(title=f"Searchable_{suffix}", content="Contenu", folder=child)
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)

    parent_item = _find_item(view, "folder", parent.id)
    assert parent_item is not None
    parent_item.setExpanded(False)
    view.tree_explorer.filter_text(f"Searchable_{suffix}")
    assert parent_item.isExpanded()
    view.tree_explorer.filter_text("")
    assert parent_item.isExpanded() is False


def test_refresh_purges_deleted_ids_and_restores_scroll(qtbot: Any, mock_db: Any) -> None:
    suffix = uuid.uuid4().hex[:8]
    folders = [FolderModel.create(name=f"Folder_{suffix}_{index:02d}") for index in range(40)]
    settings = SettingRepository()
    settings.set_setting("documents/collapsed_folder_ids", [999999], category="documents")
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    view.resize(420, 360)
    view.show()
    qtbot.waitExposed(view)
    bar = view.tree_explorer.verticalScrollBar()
    bar.setValue(max(1, bar.maximum() - 3))
    expected_scroll = bar.value()
    view.refresh_data()
    QTest.qWait(20)

    assert bar.value() == expected_scroll
    assert settings.get_setting("documents/collapsed_folder_ids") == []
    assert _find_item(view, "folder", folders[-1].id) is not None


def test_drag_near_bottom_scrolls_tree(qtbot: Any, mock_db: Any) -> None:
    suffix = uuid.uuid4().hex[:8]
    for index in range(40):
        FolderModel.create(name=f"Folder_{suffix}_{index:02d}")
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    view.resize(420, 360)
    view.show()
    qtbot.waitExposed(view)
    tree = view.tree_explorer
    bar = tree.verticalScrollBar()
    assert bar.maximum() > 0

    mime = QMimeData()
    mime.setText("internal document drag")
    event = QDragMoveEvent(
        QPoint(10, tree.viewport().height() - 2),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragMoveEvent(event)
    QTest.qWait(120)
    assert bar.value() > 0
    bar.setValue(bar.maximum())
    top_event = QDragMoveEvent(
        QPoint(10, 2),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragMoveEvent(top_event)
    QTest.qWait(120)
    assert bar.value() < bar.maximum()
    leave = QDragMoveEvent(
        QPoint(10, tree.viewport().height() // 2),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragMoveEvent(leave)
    value_after_stop = bar.value()
    QTest.qWait(90)
    assert bar.value() == value_after_stop


def test_drag_leave_and_drop_stop_auto_scroll(qtbot: Any, mock_db: Any) -> None:
    suffix = uuid.uuid4().hex[:8]
    for index in range(40):
        FolderModel.create(name=f"Folder_{suffix}_{index:02d}")
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    view.resize(420, 360)
    view.show()
    qtbot.waitExposed(view)
    tree = view.tree_explorer
    bar = tree.verticalScrollBar()
    mime = QMimeData()
    mime.setText("internal document drag")
    move_event = QDragMoveEvent(
        QPoint(10, tree.viewport().height() - 2),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    tree.dragMoveEvent(move_event)
    QTest.qWait(90)
    tree.dragLeaveEvent(QDragLeaveEvent())
    after_leave = bar.value()
    QTest.qWait(90)
    assert bar.value() == after_leave

    tree.dragMoveEvent(move_event)
    QTest.qWait(90)
    drop_event = QDropEvent(
        QPoint(10, tree.viewport().height() - 2),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dropEvent(drop_event)
    after_drop = bar.value()
    QTest.qWait(90)
    assert bar.value() == after_drop


def test_hover_expands_collapsed_folder_without_persisting_navigation(qtbot: Any, mock_db: Any) -> None:
    suffix = uuid.uuid4().hex[:8]
    parent = FolderModel.create(name=f"Parent_{suffix}")
    FolderModel.create(name=f"Parent_{suffix}::Child_{suffix}")
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    view.resize(420, 360)
    view.show()
    qtbot.waitExposed(view)
    parent_item = _find_item(view, "folder", parent.id)
    assert parent_item is not None
    parent_item.setExpanded(False)
    position = view.tree_explorer.visualItemRect(parent_item).center()
    mime = QMimeData()
    mime.setText("internal document drag")
    event = QDragMoveEvent(
        position,
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    view.tree_explorer.dragMoveEvent(event)
    QTest.qWait(view.tree_explorer.HOVER_EXPAND_DELAY_MS + 80)

    assert parent_item.isExpanded()
    assert SettingRepository().get_setting("documents/collapsed_folder_ids") == [parent.id]


def test_root_drop_zone_moves_current_item_and_rejects_external_files(qtbot: Any, mock_db: Any) -> None:
    suffix = uuid.uuid4().hex[:8]
    parent = FolderModel.create(name=f"Parent_{suffix}")
    folder = FolderModel.create(name=f"Parent_{suffix}::Child_{suffix}")
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    item = _find_item(view, "folder", folder.id)
    assert item is not None
    view.tree_explorer.setCurrentItem(item)
    view.tree_explorer.internalDragStarted.emit()
    assert view.root_drop_zone.isHidden() is False

    mime = QMimeData()
    mime.setText("internal document drag")
    event = QDropEvent(
        view.root_drop_zone.rect().center(),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.root_drop_zone.dropEvent(event)
    assert FolderModel.get_by_id(folder.id).name == f"Child_{suffix}"

    external_mime = QMimeData()
    external_mime.setUrls([QUrl("file:///tmp/external.md")])
    external_event = QDropEvent(
        view.root_drop_zone.rect().center(),
        Qt.DropAction.MoveAction,
        external_mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.root_drop_zone.dropEvent(external_event)
    assert external_event.isAccepted() is False
    view.tree_explorer.internalDragEnded.emit()
    assert view.root_drop_zone.isHidden()
    assert FolderModel.get_by_id(parent.id).name == f"Parent_{suffix}"


def test_bottom_spacer_moves_item_to_root(qtbot: Any, mock_db: Any) -> None:
    suffix = uuid.uuid4().hex[:8]
    FolderModel.create(name=f"Parent_{suffix}")
    child = FolderModel.create(name=f"Parent_{suffix}::Child_{suffix}")
    for index in range(8):
        FolderModel.create(name=f"Extra_{suffix}_{index:02d}")
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    view.resize(420, 360)
    view.show()
    qtbot.waitExposed(view)
    tree = view.tree_explorer
    source_item = _find_item(view, "folder", child.id)
    assert source_item is not None
    spacer = tree.topLevelItem(tree.topLevelItemCount() - 1)
    assert spacer is not None
    assert spacer.data(0, Qt.ItemDataRole.UserRole) == {"type": "root_drop_spacer"}
    tree.setCurrentItem(source_item)
    position = tree.visualItemRect(spacer).center()
    mime = QMimeData()
    mime.setText("internal document drag")
    event = QDropEvent(
        position,
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    tree.dropEvent(event)

    assert FolderModel.get_by_id(child.id).name == f"Child_{suffix}"


def test_move_to_folder_dialog_filters_descendants_and_moves_to_root(
    qtbot: Any,
    mock_db: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid.uuid4().hex[:8]
    source_parent = FolderModel.create(name=f"Source_{suffix}")
    parent = FolderModel.create(name=f"Source_{suffix}::Parent_{suffix}")
    FolderModel.create(name=f"Source_{suffix}::Parent_{suffix}::Child_{suffix}")
    FolderModel.create(name=f"External_{suffix}")
    captured: list[str] = []

    def choose_target(
        _parent: Any,
        _title: str,
        _label: str,
        labels: list[str],
        _current: int,
        _editable: bool,
    ) -> tuple[str, bool]:
        captured.extend(labels)
        return labels[0], True

    monkeypatch.setattr(QInputDialog, "getItem", choose_target)
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    view._on_move_to_folder({"type": "folder", "id": parent.id})

    assert f"Source_{suffix}::Parent_{suffix}" not in captured
    assert f"Source_{suffix}::Parent_{suffix}::Child_{suffix}" not in captured
    assert f"External_{suffix}" in captured
    assert FolderModel.get_by_id(parent.id).name == f"Parent_{suffix}"
    assert FolderModel.get_by_id(source_parent.id).name == f"Source_{suffix}"


def test_move_document_to_selected_folder_expands_target(qtbot: Any, mock_db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    suffix = uuid.uuid4().hex[:8]
    target_folder = FolderModel.create(name=f"Target_{suffix}")
    doc = DocumentModel.create(title=f"Document_{suffix}", content="Contenu")
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args, **kwargs: (target_folder.name, True))
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    target_item = _find_item(view, "folder", target_folder.id)
    assert target_item is not None
    target_item.setExpanded(False)

    view._on_move_to_folder({"type": "doc", "id": doc.id})

    assert DocumentModel.get_by_id(doc.id).folder_id == target_folder.id
    restored_target = _find_item(view, "folder", target_folder.id)
    assert restored_target is not None and restored_target.isExpanded()


def test_new_subfolder_expands_its_parent(qtbot: Any, mock_db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    suffix = uuid.uuid4().hex[:8]
    parent = FolderModel.create(name=f"Parent_{suffix}")
    created = FolderModel.create(name=f"Parent_{suffix}::Child_{suffix}")
    view = DocumentsView(ai_manager=None)
    qtbot.addWidget(view)
    parent_item = _find_item(view, "folder", parent.id)
    assert parent_item is not None
    parent_item.setExpanded(False)
    monkeypatch.setattr(FolderCreateDialog, "exec", lambda _dialog: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(FolderCreateDialog, "get_created_folder", lambda _dialog: created)
    monkeypatch.setattr(FolderCreateDialog, "get_full_path", lambda _dialog: created.name)

    view._on_new_subfolder(parent.id)

    restored_parent = _find_item(view, "folder", parent.id)
    assert restored_parent is not None and restored_parent.isExpanded()
