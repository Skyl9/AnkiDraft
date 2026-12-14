from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent, QHideEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from ankidraft.ui.theme import DesignTokens
from ankidraft.ui.views.documents_view.utils import FileDropMixin


class RootDropZone(QLabel):
    """Bandeau temporaire de dépôt à la racine pour les déplacements internes."""

    dropRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(34)
        self.setVisible(False)
        self.apply_theme()

    def apply_theme(self) -> None:
        """Applique les jetons du thème courant au bandeau."""
        self.setStyleSheet(
            f"QLabel {{ background-color: {DesignTokens.BG_INPUT}; color: {DesignTokens.TEXT_PRIMARY}; border: 1px dashed {DesignTokens.ACCENT_PRIMARY}; border-radius: {DesignTokens.RADIUS_SM}px; }}"
        )

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.ignore()
            return
        event.acceptProposedAction()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.ignore()
            return
        event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            event.ignore()
            return
        event.acceptProposedAction()
        self.dropRequested.emit()


class DocumentTreeWidget(FileDropMixin, QTreeWidget):
    """QTreeWidget customisé pour supporter le Drag & Drop, l'arborescence et le filtrage rapide."""

    itemMoved = Signal(object, object)
    filesDropped = Signal(list)
    internalDragStarted = Signal()
    internalDragEnded = Signal()

    AUTO_SCROLL_MARGIN_PX = 40
    AUTO_SCROLL_INTERVAL_MS = 30
    AUTO_SCROLL_MIN_STEP_PX = 4
    AUTO_SCROLL_MAX_STEP_PX = 18
    HOVER_EXPAND_DELAY_MS = 600

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setAutoScroll(False)
        self._auto_scroll_step = 0
        self._hovered_item: QTreeWidgetItem | None = None
        self._hover_position = QPoint()
        self._transient_expansion = False
        self._is_filtering = False
        self._pre_search_collapsed_ids: set[int] | None = None
        self._auto_scroll_timer = QTimer(self)
        self._auto_scroll_timer.setInterval(self.AUTO_SCROLL_INTERVAL_MS)
        self._auto_scroll_timer.timeout.connect(self._scroll_during_drag)
        self._hover_expand_timer = QTimer(self)
        self._hover_expand_timer.setSingleShot(True)
        self._hover_expand_timer.setInterval(self.HOVER_EXPAND_DELAY_MS)
        self._hover_expand_timer.timeout.connect(self._expand_hovered_item)

    @property
    def is_transient_expansion(self) -> bool:
        """Indique qu'une expansion temporaire de navigation est en cours."""
        return self._transient_expansion

    @property
    def is_filtering(self) -> bool:
        """Indique qu'une expansion provient du filtre de recherche."""
        return self._is_filtering

    def startDrag(self, supported_actions: Qt.DropAction) -> None:
        """Expose temporairement la cible racine pendant un déplacement interne."""
        self.internalDragStarted.emit()
        try:
            super().startDrag(supported_actions)
        finally:
            self.stop_drag_timers()
            self.internalDragEnded.emit()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            self._stop_auto_scroll()
            self._stop_hover_expand()
            FileDropMixin.dragMoveEvent(self, event)
            return

        position = event.position().toPoint()
        self._hover_position = position
        self._update_auto_scroll(position.y())
        self._update_hover_expand(position)
        QTreeWidget.dragMoveEvent(self, event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.stop_drag_timers()
        QTreeWidget.dragLeaveEvent(self, event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.stop_drag_timers()
        FileDropMixin.dropEvent(self, event)

    def hideEvent(self, event: QHideEvent) -> None:
        self.stop_drag_timers()
        super().hideEvent(event)

    def stop_drag_timers(self) -> None:
        """Arrête les minuteries de déplacement avant masquage ou destruction."""
        self._stop_auto_scroll()
        self._stop_hover_expand()

    def _update_auto_scroll(self, y: int) -> None:
        height = self.viewport().height()
        margin = self.AUTO_SCROLL_MARGIN_PX
        if y < margin and y >= 0:
            penetration = margin - y
            direction = -1
        elif y > height - margin and y <= height:
            penetration = y - (height - margin)
            direction = 1
        else:
            self._stop_auto_scroll()
            return

        ratio = min(1.0, max(0.0, penetration / margin))
        magnitude = self.AUTO_SCROLL_MIN_STEP_PX + round(ratio * (self.AUTO_SCROLL_MAX_STEP_PX - self.AUTO_SCROLL_MIN_STEP_PX))
        bar = self.verticalScrollBar()
        if (direction < 0 and bar.value() <= bar.minimum()) or (direction > 0 and bar.value() >= bar.maximum()):
            self._stop_auto_scroll()
            return
        self._auto_scroll_step = direction * magnitude
        if not self._auto_scroll_timer.isActive():
            self._auto_scroll_timer.start()

    def _scroll_during_drag(self) -> None:
        bar = self.verticalScrollBar()
        next_value = bar.value() + self._auto_scroll_step
        bounded_value = max(bar.minimum(), min(bar.maximum(), next_value))
        bar.setValue(bounded_value)
        if bounded_value == bar.value() and (bounded_value == bar.minimum() or bounded_value == bar.maximum()):
            self._stop_auto_scroll()

    def _stop_auto_scroll(self) -> None:
        self._auto_scroll_timer.stop()
        self._auto_scroll_step = 0

    def _update_hover_expand(self, position: QPoint) -> None:
        item = self.itemAt(position)
        if item is None or item.data(0, Qt.ItemDataRole.UserRole) is None:
            self._stop_hover_expand()
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data.get("type") != "folder" or item.isExpanded() or item.childCount() == 0:
            self._stop_hover_expand()
            return
        if item is self._hovered_item:
            return
        self._hovered_item = item
        self._hover_expand_timer.start()

    def _expand_hovered_item(self) -> None:
        item = self._hovered_item
        if item is None or item.treeWidget() is not self or self.itemAt(self._hover_position) is not item:
            self._hovered_item = None
            return
        self._transient_expansion = True
        try:
            item.setExpanded(True)
        finally:
            self._transient_expansion = False

    def _stop_hover_expand(self) -> None:
        self._hover_expand_timer.stop()
        self._hovered_item = None

    def handle_files_dropped(self, paths: list[str]) -> None:
        """Publie les fichiers du système déposés sur l'arbre (import par lot)."""
        self.filesDropped.emit(paths)

    def handle_internal_drop(self, event: QDropEvent) -> None:
        """Repositionnement d'un item existant (dossier/document déplacé vers un autre parent)."""
        source_item = self.currentItem()
        if not source_item:
            event.ignore()
            return

        source_data = source_item.data(0, Qt.ItemDataRole.UserRole)
        target_item = self.itemAt(event.position().toPoint())
        target_data = target_item.data(0, Qt.ItemDataRole.UserRole) if target_item else None
        if target_data and target_data.get("type") == "root_drop_spacer":
            target_data = None

        event.ignore()
        if source_item == target_item:
            return

        if source_data:
            self.itemMoved.emit(source_data, target_data)

    def filter_text(self, query: str) -> None:
        """Filtre récursivement les documents et dossiers affichés."""
        query = query.strip().lower()
        folder_items: list[tuple[int, QTreeWidgetItem]] = []

        def _collect_folders(item: QTreeWidgetItem) -> None:
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if data and data.get("type") == "folder":
                folder_items.append((int(data["id"]), item))
            for index in range(item.childCount()):
                child = item.child(index)
                if child is not None:
                    _collect_folders(child)

        for index in range(self.topLevelItemCount()):
            item = self.topLevelItem(index)
            if item is not None:
                _collect_folders(item)

        if query and self._pre_search_collapsed_ids is None:
            self._pre_search_collapsed_ids = {folder_id for folder_id, item in folder_items if not item.isExpanded()}

        self._is_filtering = True
        try:
            if not query and self._pre_search_collapsed_ids is not None:
                collapsed_ids = self._pre_search_collapsed_ids
                for folder_id, item in folder_items:
                    item.setExpanded(folder_id not in collapsed_ids)
                self._pre_search_collapsed_ids = None

            def _filter_item(item: QTreeWidgetItem) -> bool:
                match = query in item.text(0).lower()
                child_match = False
                for index in range(item.childCount()):
                    child = item.child(index)
                    if child is not None and _filter_item(child):
                        child_match = True
                is_visible = match or child_match or not query
                item.setHidden(not is_visible)
                if child_match and query:
                    item.setExpanded(True)
                return is_visible

            for index in range(self.topLevelItemCount()):
                item = self.topLevelItem(index)
                if item is not None:
                    _filter_item(item)
        finally:
            self._is_filtering = False
