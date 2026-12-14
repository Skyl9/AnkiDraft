"""Système de Notifications Flottantes Réactives (Toasts & ToastManager).

Notifications temporaires non-bloquantes avec niveaux visuels (Success, Info, Warning, Error),
animation de fondu, barre de progression et empilement vertical sans chevauchement.
"""

from __future__ import annotations

import contextlib
import logging
import os
from collections import deque
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, cast

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ankidraft.ui.theme import DesignTokens
from ankidraft.utils.i18n import tr
from ankidraft.utils.icon_loader import load_phosphor_icon

logger = logging.getLogger(__name__)


class ToastLevel(StrEnum):
    """Niveaux sémantiques des notifications Toast."""

    SUCCESS = "success"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class NotificationCategory(StrEnum):
    """Catégorie utilisée pour router une notification vers le système."""

    MCP = "mcp"
    PIPELINE = "pipeline"
    IMPORT_EXPORT = "import_export"
    INGESTION = "ingestion"
    RAG = "rag"
    SYSTEM = "system"


@dataclass(frozen=True)
class _PendingToastSpec:
    """Description d'un toast qui attend sa place dans le deck."""

    parent: QWidget | None
    message: str
    level: ToastLevel
    title: str
    duration_ms: int
    category: NotificationCategory
    nav_target: dict[str, Any] | None


class _ToastDeckHeader(QWidget):
    """En-tête flottant du deck, avec compteur et action groupée."""

    hover_started = Signal()
    hover_left = Signal()
    dismiss_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.ToolTip)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setObjectName("ToastDeckHeader")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 8, 6)
        layout.setSpacing(8)
        self.count_label = QLabel(self)
        self.count_label.setStyleSheet(f"color: {DesignTokens.TEXT_SECONDARY}; font-size: 11px;")
        layout.addWidget(self.count_label, 1)
        self.dismiss_button = QPushButton(tr("Tout fermer"), self)
        self.dismiss_button.setObjectName("ToastDeckDismissAll")
        self.dismiss_button.setAccessibleName(tr("Tout fermer les notifications"))
        self.dismiss_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dismiss_button.setStyleSheet(f"""
            QPushButton {{ color: {DesignTokens.TEXT_PRIMARY}; background-color: {DesignTokens.BG_HOVER};
                border: 1px solid {DesignTokens.BORDER_COLOR}; border-radius: {DesignTokens.RADIUS_SM}px;
                padding: 4px 8px; }}
            QPushButton:hover {{ background-color: {DesignTokens.BG_ACTIVE}; }}
        """)
        self.dismiss_button.clicked.connect(self.dismiss_requested.emit)
        layout.addWidget(self.dismiss_button)
        self.setStyleSheet(f"""
            QWidget#ToastDeckHeader {{ background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {DesignTokens.BORDER_COLOR}; border-radius: {DesignTokens.RADIUS_MD}px; }}
        """)

    def enterEvent(self, event: Any) -> None:
        self.hover_started.emit()
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:
        self.hover_left.emit()
        super().leaveEvent(event)


class _ToastProgressBar(QProgressBar):
    """Barre de défilement temporelle en bas du toast."""

    def __init__(self, color_hex: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(3)
        self.setTextVisible(False)
        self.setStyleSheet(f"""
            QProgressBar {{
                background-color: {DesignTokens._with_alpha(DesignTokens.TEXT_PRIMARY, 0.15)};
                border: none;
                border-bottom-left-radius: {DesignTokens.RADIUS_MD}px;
                border-bottom-right-radius: {DesignTokens.RADIUS_MD}px;
            }}
            QProgressBar::chunk {{
                background-color: {color_hex};
                border-bottom-left-radius: {DesignTokens.RADIUS_MD}px;
                border-bottom-right-radius: {DesignTokens.RADIUS_MD}px;
            }}
        """)


class Toast(QWidget):
    """Notification flottante unitaire non-intrusive.

    Supporte 4 niveaux sémantiques, barre de progression temporelle et fermeture manuelle.
    """

    dismissed = Signal(object)
    hover_started = Signal()
    hover_left = Signal()

    LEVEL_CONFIG: dict[ToastLevel, dict[str, Any]] = {
        ToastLevel.SUCCESS: {
            "color": DesignTokens.COLOR_GREEN,
            "icon": "check-circle",
            "title": "Succès",
        },
        ToastLevel.INFO: {
            "color": DesignTokens.COLOR_BLUE,
            "icon": "info",
            "title": "Information",
        },
        ToastLevel.WARNING: {
            "color": DesignTokens.COLOR_YELLOW,
            "icon": "warning",
            "title": "Attention",
        },
        ToastLevel.ERROR: {
            "color": DesignTokens.COLOR_RED,
            "icon": "warning-octagon",
            "title": "Erreur",
        },
    }

    def __init__(
        self,
        message: str,
        level: ToastLevel = ToastLevel.INFO,
        title: str = "",
        duration_ms: int = 4000,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.level = level
        self.duration_ms = duration_ms
        self.remaining_ms = duration_ms
        self._is_closing = False
        self._is_paused = False

        cfg = self.LEVEL_CONFIG.get(level, self.LEVEL_CONFIG[ToastLevel.INFO])
        accent_color = cfg["color"]
        icon_name = cfg["icon"]
        display_title = title or cfg["title"]

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.ToolTip)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(340)

        # Conteneur principal avec ombre et bordure gauche colorée
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.card = QFrame(self)
        self.card.setObjectName("ToastCard")
        self.card.setStyleSheet(f"""
            QFrame#ToastCard {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {DesignTokens.BORDER_COLOR};
                border-left: 4px solid {accent_color};
                border-radius: {DesignTokens.RADIUS_MD}px;
            }}
        """)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(12, 10, 12, 6)
        card_layout.setSpacing(6)

        # Ligne du haut : Icône + Titre + Bouton Fermer
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        icon_label = QLabel(self)
        icon_label.setPixmap(load_phosphor_icon(icon_name, color=accent_color, weight="fill").pixmap(20, 20))
        header_layout.addWidget(icon_label)

        title_label = QLabel(display_title, self)
        title_label.setStyleSheet(f"""
            color: {DesignTokens.TEXT_PRIMARY};
            font-weight: 700;
            font-size: 13px;
        """)
        header_layout.addWidget(title_label, 1)

        btn_close = QPushButton(self)
        btn_close.setFixedSize(18, 18)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setIcon(load_phosphor_icon("x", color=DesignTokens.TEXT_MUTED))
        btn_close.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: none;
                border-radius: 4px;
            }}
            QPushButton:hover {{
                background-color: {DesignTokens.BG_HOVER};
            }}
        """)
        btn_close.clicked.connect(self.close_toast)
        header_layout.addWidget(btn_close)

        card_layout.addLayout(header_layout)

        # Message
        msg_label = QLabel(message, self)
        msg_label.setObjectName("ToastMessage")
        msg_label.setWordWrap(True)
        msg_label.setStyleSheet(f"""
            color: {DesignTokens.TEXT_SECONDARY};
            font-size: 12px;
            line-height: 1.3;
        """)
        card_layout.addWidget(msg_label)

        # Barre de progression
        self.progress_bar = _ToastProgressBar(accent_color, self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        card_layout.addWidget(self.progress_bar)

        main_layout.addWidget(self.card)

        # Ombre portée
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(DesignTokens.SHADOW_COLOR))
        self.card.setGraphicsEffect(shadow)

        # Animation d'opacité native (évite les conflits QPainter / QWidgetEffectSourcePrivate avec QGraphicsDropShadowEffect)
        self.setWindowOpacity(0.0)

        self.fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        is_testing = (os.environ.get("ANKIDRAFT_ENV") or os.environ.get("ANKIFORGE_ENV")) == "testing" or os.environ.get("QT_QPA_PLATFORM") == "offscreen"
        self.fade_anim.setDuration(0 if is_testing else 220)
        self.fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        # Timer de progression (tick tous les 40ms)
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(40)
        self._tick_timer.timeout.connect(self._on_tick)

    def show_toast(self) -> None:
        """Déclenche l'affichage et l'animation d'entrée."""
        self.show()
        self.fade_anim.stop()
        self.fade_anim.setStartValue(0.0)
        self.fade_anim.setEndValue(1.0)
        self.fade_anim.start()
        if self.duration_ms > 0:
            self._tick_timer.start()

    def _on_tick(self) -> None:
        self.remaining_ms -= self._tick_timer.interval()
        if self.duration_ms > 0:
            pct = int(max(0, (self.remaining_ms / self.duration_ms) * 100))
            self.progress_bar.setValue(pct)
        if self.remaining_ms <= 0:
            self._tick_timer.stop()
            self.close_toast()

    def close_toast(self) -> None:
        """Ferme le toast avec animation de sortie."""
        if self._is_closing:
            return
        self._is_closing = True
        self._tick_timer.stop()

        self.fade_anim.stop()
        self.fade_anim.setStartValue(self.windowOpacity())
        self.fade_anim.setEndValue(0.0)
        self.fade_anim.finished.connect(self._on_fade_out_finished)
        self.fade_anim.start()

    def _on_fade_out_finished(self) -> None:
        self.dismissed.emit(self)
        self.deleteLater()

    def enterEvent(self, event: Any) -> None:
        """Signale au gestionnaire que le pointeur est entré dans le deck."""
        self.hover_started.emit()
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:
        """Signale au gestionnaire que le pointeur a quitté cette carte."""
        self.hover_left.emit()
        super().leaveEvent(event)

    def pause_timer(self) -> None:
        """Met en pause le compte à rebours de cette carte."""
        from shiboken6 import isValid

        if not self._is_closing:
            self._is_paused = True
            if isValid(self._tick_timer):
                self._tick_timer.stop()

    def resume_timer(self) -> None:
        """Reprend le compte à rebours si la carte n'est pas fermée."""
        from shiboken6 import isValid

        if self._is_paused and not self._is_closing:
            self._is_paused = False
            if self.duration_ms > 0 and isValid(self._tick_timer):
                self._tick_timer.start()

    def closeEvent(self, event: Any) -> None:
        """Garantit l'arrêt immédiat des timers et animations pour éviter tout crash Qt/C++."""
        from shiboken6 import isValid

        if isValid(self._tick_timer):
            self._tick_timer.stop()
        self.fade_anim.stop()
        super().closeEvent(event)


class ToastManager:
    """Gestionnaire centralisé des toasts pour une fenêtre ou l'application.

    Positionne les toasts en bas à droite et gère l'empilement vertical fluide.
    """

    _instance: ToastManager | None = None

    MAX_VISIBLE_TOASTS: int = 3
    MAX_ACTIVE_TOASTS: int = 3
    COMPACT_OFFSET_Y: int = 12
    EXPANDED_SPACING: int = 10
    HOVER_LEAVE_DELAY_MS: int = 120

    def __init__(self) -> None:
        self._active_toasts: list[Toast] = []
        self._pending_queue: deque[_PendingToastSpec] = deque()
        self._is_expanded = False
        self._is_clearing = False
        self._margin_bottom = 24
        self._margin_right = 24
        self._deck_header: _ToastDeckHeader | None = None
        self._leave_timer = QTimer()
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(self.HOVER_LEAVE_DELAY_MS)
        self._leave_timer.timeout.connect(self._collapse_deck)
        self._position_animations: list[QPropertyAnimation] = []

    def _create_deck_header(self) -> _ToastDeckHeader:
        header = _ToastDeckHeader()
        header.hide()
        header.dismiss_requested.connect(self.dismiss_all)
        header.hover_started.connect(self._on_deck_hover_started)
        header.hover_left.connect(self._on_deck_hover_left)
        return header

    @classmethod
    def get_instance(cls) -> ToastManager:
        if cls._instance is None:
            cls._instance = ToastManager()
        return cls._instance

    def _resolve_host_window(self, parent: QWidget | None) -> QWidget | None:
        """Résout la fenêtre hôte durable (QMainWindow ou fenêtre principale active).

        Évite d'ancrer un toast à une boîte de dialogue (QDialog) temporaire qui va être détruite.
        """
        from PySide6.QtWidgets import QDialog, QMainWindow

        host: QWidget | None = parent
        if host and isinstance(host, QDialog):
            parent_obj = host.parent()
            host = host.parentWidget() or (parent_obj if isinstance(parent_obj, QWidget) else None)

        if host and hasattr(host, "window"):
            host = host.window()

        if host is None or not host.isVisible():
            app = cast(QApplication | None, QApplication.instance())
            if app:
                for widget in app.topLevelWidgets():
                    if isinstance(widget, QMainWindow) and widget.isVisible():
                        host = widget
                        break
                if host is None:
                    host = app.activeWindow()

        return host

    def show(
        self,
        parent: QWidget | None,
        message: str,
        level: ToastLevel | str = ToastLevel.INFO,
        title: str = "",
        duration_ms: int = 4000,
        *,
        notify_os: bool | None = None,
        category: NotificationCategory | str = NotificationCategory.SYSTEM,
        nav_target: dict[str, Any] | None = None,
    ) -> Toast | None:
        """Affiche un toast flottant et repositionne la pile."""
        from PySide6.QtWidgets import QApplication
        from shiboken6 import isValid

        if QApplication.instance() is None:
            return None

        # Nettoyer les toasts déjà détruits avant d'appliquer la capacité du deck.
        self._active_toasts = [t for t in self._active_toasts if isValid(t)]
        host_window = self._resolve_host_window(parent)

        if isinstance(level, str):
            try:
                level_enum = ToastLevel(level.lower().strip())
            except ValueError:
                level_enum = ToastLevel.INFO
        else:
            level_enum = level

        if isinstance(category, str):
            try:
                category_enum = NotificationCategory(category.lower().strip())
            except ValueError:
                category_enum = NotificationCategory.SYSTEM
        else:
            category_enum = category

        should_notify_os = notify_os if notify_os is not None else level_enum in (ToastLevel.WARNING, ToastLevel.ERROR)
        effective_title = title or str(Toast.LEVEL_CONFIG.get(level_enum, {}).get("title", "AnkiDraft"))
        if len(self._active_toasts) >= self.MAX_VISIBLE_TOASTS:
            self._pending_queue.append(
                _PendingToastSpec(
                    parent=host_window,
                    message=message,
                    level=level_enum,
                    title=title,
                    duration_ms=duration_ms,
                    category=category_enum,
                    nav_target=nav_target,
                )
            )
            self._refresh_header(host_window)
            self._reposition_toasts(host_window)
            if should_notify_os:
                self._notify_os(
                    host_window,
                    effective_title,
                    message,
                    category_enum,
                    nav_target,
                )
            return None

        toast = self._create_toast(
            host_window,
            message,
            level_enum,
            title,
            duration_ms,
        )
        self._refresh_header(host_window)
        self._reposition_toasts(host_window)

        if should_notify_os:
            self._notify_os(host_window, effective_title, message, category_enum, nav_target)
        return toast

    def _create_toast(
        self,
        host_window: QWidget | None,
        message: str,
        level: ToastLevel,
        title: str,
        duration_ms: int,
    ) -> Toast:
        toast = Toast(
            message=message,
            level=level,
            title=title,
            duration_ms=duration_ms,
            parent=host_window,
        )
        toast.dismissed.connect(self._on_toast_dismissed)
        toast.hover_started.connect(self._on_deck_hover_started)
        toast.hover_left.connect(self._on_deck_hover_left)
        self._active_toasts.append(toast)
        toast.show_toast()
        return toast

    def _notify_os(
        self,
        host_window: QWidget | None,
        title: str,
        message: str,
        category: NotificationCategory,
        nav_target: dict[str, Any] | None,
    ) -> None:
        try:
            from ankidraft.services.system.notification_service import SystemNotificationService

            SystemNotificationService.get_instance().notify_if_background(
                host_window=host_window,
                title=title,
                message=message,
                category=category.value,
                nav_target=nav_target,
            )
        except Exception as err:
            logger.debug("Notification d'arrière-plan ignorée : %s", err)

    def _on_deck_hover_started(self) -> None:
        self._prune_invalid_toasts()
        self._leave_timer.stop()
        if not self._is_expanded:
            self._is_expanded = True
            for toast in self._active_toasts:
                toast.pause_timer()
            self._reposition_toasts(self._active_toasts[-1].parentWidget() if self._active_toasts else None)

    def _on_deck_hover_left(self) -> None:
        if self._is_expanded:
            self._leave_timer.start()

    def _collapse_deck(self) -> None:
        self._prune_invalid_toasts()
        if self._is_expanded:
            self._is_expanded = False
            for toast in self._active_toasts:
                toast.resume_timer()
            self._reposition_toasts(self._active_toasts[-1].parentWidget() if self._active_toasts else None)

    def _prune_invalid_toasts(self) -> None:
        """Écarte les wrappers dont la fenêtre hôte a déjà détruit l'objet Qt."""
        from shiboken6 import isValid

        self._active_toasts = [toast for toast in self._active_toasts if isValid(toast)]

    def _refresh_header(self, parent: QWidget | None) -> None:
        from shiboken6 import isValid

        self._prune_invalid_toasts()
        if self._deck_header is None or not isValid(self._deck_header):
            self._deck_header = self._create_deck_header()
        header = self._deck_header
        pending_count = len(self._pending_queue)
        should_show = (self._is_expanded and (len(self._active_toasts) >= 2 or pending_count > 0)) or pending_count > 0
        if not should_show or not parent:
            header.hide()
            return
        header.count_label.setText(tr("+%1 en attente", pending_count) if pending_count else "")
        header.adjustSize()
        geometry = parent.geometry()
        right_x = geometry.x() + geometry.width() - self._margin_right
        bottom_y = geometry.y() + geometry.height() - self._margin_bottom
        if self._is_expanded:
            deck_height = sum(toast.height() for toast in self._active_toasts)
            deck_height += self.EXPANDED_SPACING * max(0, len(self._active_toasts) - 1)
        else:
            deck_height = self._active_toasts[-1].height() if self._active_toasts else 0
            deck_height += self.COMPACT_OFFSET_Y * max(0, len(self._active_toasts) - 1)
        header_y = bottom_y - deck_height - header.height() - 6
        header.move(right_x - 340, header_y)
        header.show()
        header.raise_()

    def _on_toast_dismissed(self, toast: Toast) -> None:
        self._prune_invalid_toasts()
        if toast not in self._active_toasts:
            return
        self._active_toasts.remove(toast)
        if self._pending_queue and not self._is_clearing:
            pending = self._pending_queue.popleft()
            promoted = self._create_toast(
                pending.parent,
                pending.message,
                pending.level,
                pending.title,
                pending.duration_ms,
            )
            if self._is_expanded:
                promoted.pause_timer()
        parent = self._active_toasts[-1].parentWidget() if self._active_toasts else None
        self._refresh_header(parent)
        self._reposition_toasts(parent)

    def _reposition_toasts(self, parent: QWidget | None) -> None:
        """Repositionne le deck en mode compact ou en colonne dépliée."""
        from shiboken6 import isValid

        self._prune_invalid_toasts()
        host = self._resolve_host_window(parent)
        if not host or not self._active_toasts:
            return

        try:
            win_geom = host.geometry()
            right_x = win_geom.x() + win_geom.width() - self._margin_right
            bottom_y = win_geom.y() + win_geom.height() - self._margin_bottom
            current_bottom_y = bottom_y
            for animation in self._position_animations:
                if isValid(animation):
                    animation.stop()
            self._position_animations.clear()

            for depth, toast in enumerate(reversed(self._active_toasts)):
                width = 340 if self._is_expanded or depth == 0 else 340 - depth * 16
                toast.setFixedWidth(width)
                toast.adjustSize()

            front_y = bottom_y - self._active_toasts[-1].height()
            for depth, toast in enumerate(reversed(self._active_toasts)):
                width = toast.width()
                target_x = right_x - width + (0 if self._is_expanded else depth * 8)
                if self._is_expanded:
                    target_y = current_bottom_y - toast.height()
                    current_bottom_y = target_y - self.EXPANDED_SPACING
                else:
                    target_y = front_y - depth * self.COMPACT_OFFSET_Y
                animation = QPropertyAnimation(toast, b"pos")
                is_testing = (os.environ.get("ANKIDRAFT_ENV") or os.environ.get("ANKIFORGE_ENV")) == "testing" or os.environ.get("QT_QPA_PLATFORM") == "offscreen"
                animation.setDuration(0 if is_testing else 180)
                animation.setStartValue(toast.pos())
                animation.setEndValue(QPoint(target_x, target_y))
                animation.setEasingCurve(QEasingCurve.Type.OutCubic)
                animation.start()
                self._position_animations.append(animation)
            for toast in self._active_toasts:
                toast.raise_()

            self._refresh_header(host)
        except RuntimeError as err:
            logger.debug("Erreur géométrie toast (widget détruit) : %s", err)

    def dismiss_all(self) -> None:
        """Ferme toutes les cartes et vide les notifications en attente."""
        self.clear()

    def clear(self) -> None:
        """Ferme toutes les cartes sans animation et vide entièrement le deck."""
        from shiboken6 import isValid

        self._is_clearing = True
        self._leave_timer.stop()
        for animation in self._position_animations:
            if isValid(animation):
                animation.stop()
        self._position_animations.clear()
        self._pending_queue.clear()
        self._is_expanded = False
        for toast in list(self._active_toasts):
            if isValid(toast):
                with contextlib.suppress(Exception):
                    toast._tick_timer.stop()
                    toast.fade_anim.stop()
                    toast.close()
                    toast.deleteLater()
        self._active_toasts.clear()
        if self._deck_header is not None and isValid(self._deck_header):
            self._deck_header.hide()
        self._is_clearing = False


def show_toast(
    parent: QWidget | str | None,
    message: str | None = None,
    is_error: bool | None = None,
    level: ToastLevel | str | None = None,
    title: str = "",
    duration_ms: int = 4000,
    *,
    notify_os: bool | None = None,
    category: NotificationCategory | str = NotificationCategory.SYSTEM,
    nav_target: dict[str, Any] | None = None,
) -> Toast | None:
    """Fonction globale pour afficher un toast flottant.

    Rétrocompatible et résiliente :
    - show_toast(parent, message, is_error=True/False)
    - show_toast(parent, message, level='success'|'info'|'warning'|'error', title='...')
    - show_toast(message, is_error=True/False)  # parent implicite résolu via la fenêtre active.
    """
    real_parent: QWidget | None = None
    real_message: str = ""

    if isinstance(parent, str):
        real_message = parent
        real_parent = None
    else:
        real_parent = parent
        real_message = message or ""

    target_level: ToastLevel | str
    if level is not None:
        target_level = level
    elif is_error is True:
        target_level = ToastLevel.ERROR
    elif is_error is False:
        target_level = ToastLevel.SUCCESS
    else:
        target_level = ToastLevel.INFO

    return ToastManager.get_instance().show(
        parent=real_parent,
        message=real_message,
        level=target_level,
        title=title,
        duration_ms=duration_ms,
        notify_os=notify_os,
        category=category,
        nav_target=nav_target,
    )


def show_import_toast(parent: QWidget | None, summary: dict[str, int]) -> Toast | None:
    """Affiche une notification Toast détaillée récapitulant les résultats d'une importation Anki.

    Fournit un retour utilisateur clair et exhaustif (cartes créées, mises à jour, fusions, médias).
    """
    created = summary.get("created", 0)
    updated = summary.get("updated", 0)
    merged = summary.get("merged", 0)
    media = summary.get("media", 0)
    total = created + updated + merged

    if total == 0 and media == 0:
        return show_toast(
            parent=parent,
            message=tr("Aucune nouvelle carte ni modification détectée dans le paquet."),
            level=ToastLevel.INFO,
            title=tr("Importation Terminée"),
            duration_ms=4500,
        )

    lines: list[str] = []
    if created > 0:
        lines.append(f"✨ {created} carte{'s' if created > 1 else ''} créée{'s' if created > 1 else ''}")
    if updated > 0:
        lines.append(f"🔄 {updated} mise{'s' if updated > 1 else ''} à jour silencieuse{'s' if updated > 1 else ''}")
    if merged > 0:
        lines.append(f"🤝 {merged} fusion{'s' if merged > 1 else ''} arbitrée{'s' if merged > 1 else ''}")
    if media > 0:
        lines.append(f"📎 {media} média{'s' if media > 1 else ''} indexé{'s' if media > 1 else ''}")

    return show_toast(
        parent=parent,
        message="\n".join(lines),
        level=ToastLevel.SUCCESS,
        title=tr("Importation Réussie"),
        duration_ms=6000,
    )
