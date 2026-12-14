import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QFont, QMouseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ankidraft.services.audit.metrics_service import MetricsService
from ankidraft.ui.components import IdePanel, PrimaryButton, SecondaryButton
from ankidraft.ui.shortcuts import (
    ShortcutId,
    ShortcutManager,
    get_shortcut_sequence,
)
from ankidraft.ui.theme import DesignTokens, apply_shadow
from ankidraft.ui.widgets.retention_curve import RetentionCurveWidget
from ankidraft.utils.i18n import tr
from ankidraft.utils.icon_loader import load_phosphor_icon

logger = logging.getLogger(__name__)


class DashboardWorker(QThread):
    """Worker asynchrone pour charger les métriques du cockpit sans bloquer l'UI."""

    data_loaded = Signal(dict)

    def run(self) -> None:
        try:
            data = MetricsService.get_full_dashboard_data()
            self.data_loaded.emit(data)
        except Exception:
            logger.exception("Erreur lors du calcul des métriques du tableau de bord")


# Alias rétrocompatible
StatsWorker = DashboardWorker


class IntroSandboxBanner(QFrame):
    """Bandeau discret indiquant le mode Découverte (Exemple d'introduction sans clé API)."""

    reset_requested = Signal()
    leave_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("IntroSandboxBanner")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._build_ui()
        self._apply_style()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(load_phosphor_icon("ph.compass", color=DesignTokens.ACCENT_PRIMARY).pixmap(20, 20))
        self.icon_lbl.setStyleSheet("border: none; background: transparent;")
        layout.addWidget(self.icon_lbl)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
        self.title_lbl = QLabel(self.tr("Mode Découverte · Exemple d'introduction (sans clé API)"))
        self.title_lbl.setFont(QFont(DesignTokens.FONT_MAIN, 11, QFont.Weight.Bold))
        self.title_lbl.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; border: none; background: transparent;")
        self.desc_lbl = QLabel(self.tr("Données pré-indexées locales pour tester Smart Coverage, l'Hôpital Wozniak, KaTeX, Batch et le Garde-Fou MCP."))
        self.desc_lbl.setWordWrap(True)
        self.desc_lbl.setStyleSheet(f"color: {DesignTokens.TEXT_SECONDARY}; font-size: 11px; border: none; background: transparent;")
        text_col.addWidget(self.title_lbl)
        text_col.addWidget(self.desc_lbl)
        layout.addLayout(text_col, 1)

        self.btn_reset_demo = SecondaryButton(self.tr("Réinitialiser l'exemple"))
        self.btn_reset_demo.setIcon(load_phosphor_icon("ph.arrow-counter-clockwise", color=DesignTokens.TEXT_PRIMARY))
        self.btn_reset_demo.clicked.connect(self.reset_requested.emit)
        layout.addWidget(self.btn_reset_demo)

        self.btn_leave_demo = PrimaryButton(self.tr("Passer à mon espace de travail"))
        self.btn_leave_demo.clicked.connect(self.leave_requested.emit)
        layout.addWidget(self.btn_leave_demo)

    def _apply_style(self) -> None:
        self.setStyleSheet(f"""
            QFrame#IntroSandboxBanner {{
                background-color: {DesignTokens.ACCENT_BG};
                border: 1px solid {DesignTokens.ACCENT_BORDER};
                border-radius: {DesignTokens.RADIUS_MD}px;
            }}
        """)

    def refresh_theme(self, profile: Any) -> None:
        self._apply_style()
        self.icon_lbl.setPixmap(load_phosphor_icon("ph.compass", color=profile.accent_primary).pixmap(20, 20))
        self.btn_reset_demo.setIcon(load_phosphor_icon("ph.arrow-counter-clockwise", color=profile.text_primary))
        self.title_lbl.setStyleSheet(f"color: {profile.text_primary}; border: none; background: transparent;")
        self.desc_lbl.setStyleSheet(f"color: {profile.text_secondary}; font-size: 11px; border: none; background: transparent;")


class OnboardingChecklistWidget(QFrame):
    """Checklist interactive 'Premiers pas' sur le tableau de bord."""

    step_action_requested = Signal(str)
    hidden_permanently = Signal()
    explore_intro_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("OnboardingChecklistWidget")
        self.is_collapsed: bool = False
        self.setStyleSheet(f"""
            QFrame#OnboardingChecklistWidget {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {DesignTokens.BORDER_COLOR};
                border-radius: {DesignTokens.RADIUS_MD}px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.lbl_title = QLabel(self.tr("Premiers pas avec AnkiDraft"))
        self.lbl_title.setFont(QFont(DesignTokens.FONT_MAIN, 12, QFont.Weight.Bold))
        self.lbl_title.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; border: none; background: transparent;")
        header.addWidget(self.lbl_title)

        self.lbl_progress = QLabel(tr("%1/4 terminées", 0))
        self.lbl_progress.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; font-size: 11px; border: none; background: transparent;")
        header.addWidget(self.lbl_progress)
        header.addStretch()

        from ankidraft.ui.components import IconButton

        self.btn_toggle = IconButton("ph.caret-up", tooltip=self.tr("Replier la checklist"), size=22)
        self.btn_toggle.clicked.connect(self.toggle_collapse)
        header.addWidget(self.btn_toggle)

        self.btn_hide = IconButton("ph.x", tooltip=self.tr("Masquer définitivement la checklist"), size=22)
        self.btn_hide.clicked.connect(self._on_hide_clicked)
        header.addWidget(self.btn_hide)
        layout.addLayout(header)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 4)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setStyleSheet(f"""
            QProgressBar {{
                background-color: {DesignTokens.BG_INPUT};
                border: none;
                border-radius: 2px;
            }}
            QProgressBar::chunk {{
                background-color: {DesignTokens.ACCENT_PRIMARY};
                border-radius: 2px;
            }}
        """)
        layout.addWidget(self.progress_bar)

        self.steps_container = QWidget()
        steps_layout = QVBoxLayout(self.steps_container)
        steps_layout.setContentsMargins(0, 2, 0, 0)
        steps_layout.setSpacing(2)

        self._step_rows: dict[str, tuple[QLabel, QLabel, QPushButton]] = {}
        step_defs = [
            ("ai", self.tr("Configurer un moteur IA ou activer un agent MCP externe"), self.tr("Configurer →")),
            ("doc", self.tr("Importer et délimiter un premier document de cours"), self.tr("Importer →")),
            ("cards", self.tr("Forger ou auditer un premier lot de cartes"), self.tr("Forger →")),
            ("export", self.tr("Exporter un paquet .apkg vers Anki"), self.tr("Exporter →")),
        ]
        for key, label_text, btn_text in step_defs:
            row = QHBoxLayout()
            row.setSpacing(8)
            ico = QLabel()
            ico.setPixmap(load_phosphor_icon("ph.circle", color=DesignTokens.TEXT_MUTED).pixmap(14, 14))
            ico.setStyleSheet("border: none; background: transparent;")
            lbl = QLabel(label_text)
            lbl.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; font-size: 12px; border: none; background: transparent;")
            btn = QPushButton(btn_text)
            btn.setFlat(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(f"color: {DesignTokens.ACCENT_PRIMARY}; background: transparent; border: none; padding: 1px 4px; font-size: 11px; font-weight: 600;")
            btn.clicked.connect(lambda _checked=False, k=key: self.step_action_requested.emit(k))
            row.addWidget(ico)
            row.addWidget(lbl, 1)
            row.addWidget(btn)
            steps_layout.addLayout(row)
            self._step_rows[key] = (ico, lbl, btn)

        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(0, 2, 0, 0)
        footer_row.addStretch()
        self.btn_explore_intro = QPushButton(self.tr("Explorer l'Exemple d'introduction →"))
        self.btn_explore_intro.setFlat(True)
        self.btn_explore_intro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_explore_intro.setStyleSheet(f"color: {DesignTokens.TEXT_SECONDARY}; background: transparent; border: none; padding: 1px 4px; font-size: 11px;")
        self.btn_explore_intro.clicked.connect(self.explore_intro_requested.emit)
        footer_row.addWidget(self.btn_explore_intro)
        steps_layout.addLayout(footer_row)

        layout.addWidget(self.steps_container)

    def toggle_collapse(self) -> None:
        self.set_collapsed(not self.is_collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        self.is_collapsed = collapsed
        self.steps_container.setVisible(not collapsed)
        self.btn_toggle.setIcon(load_phosphor_icon("ph.caret-down" if collapsed else "ph.caret-up", color=DesignTokens.TEXT_PRIMARY))
        self.btn_toggle.setToolTip(self.tr("Déplier la checklist") if collapsed else self.tr("Replier la checklist"))

    def _on_hide_clicked(self) -> None:
        self.setVisible(False)
        self.hidden_permanently.emit()

    def update_progress(self, *, ai_ready: bool, doc_imported: bool, cards_created: bool, apkg_exported: bool) -> None:
        states = {
            "ai": ai_ready,
            "doc": doc_imported,
            "cards": cards_created,
            "export": apkg_exported,
        }
        done_count = sum(1 for v in states.values() if v)
        self.progress_bar.setValue(done_count)
        self.lbl_progress.setText(tr("%1/4 terminées", done_count))

        for key, done in states.items():
            ico, lbl, _btn = self._step_rows[key]
            if done:
                ico.setPixmap(load_phosphor_icon("ph.check-circle", color=DesignTokens.COLOR_GREEN).pixmap(16, 16))
                lbl.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; font-size: 12px; text-decoration: line-through; border: none; background: transparent;")
            else:
                ico.setPixmap(load_phosphor_icon("ph.circle", color=DesignTokens.TEXT_MUTED).pixmap(16, 16))
                lbl.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; font-size: 12px; border: none; background: transparent;")

        if done_count == 4 and not self.is_collapsed:
            self.set_collapsed(True)


class DashboardHeroBanner(QFrame):
    """Bandeau d'accueil centré, épuré et agrandi (96px)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(96)
        self._apply_style()

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(6)

        # Titre centré agrandi
        self.title = QLabel(tr('Bienvenue dans <span style="color: %1;">AnkiDraft</span>', DesignTokens.ACCENT_PRIMARY))
        self.title.setFont(QFont(DesignTokens.FONT_MAIN, 20, QFont.Weight.Bold))
        self.title.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; border: none; background: transparent;")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title)

        # Sous-titre centré
        self.subtitle = QLabel(self.tr("Le générateur de cartes intelligent et votre assistant d'apprentissage personnel."))
        self.subtitle.setFont(QFont(DesignTokens.FONT_MAIN, 12))
        self.subtitle.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; border: none; background: transparent;")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.subtitle)

        apply_shadow(self, blur=14, offset_y=3, color=DesignTokens.SHADOW_COLOR)

    def _apply_style(self) -> None:
        self.setStyleSheet(f"""
            DashboardHeroBanner {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {DesignTokens.BORDER_COLOR};
                border-radius: 4px;
            }}
        """)

    def refresh_theme(self, profile: Any) -> None:
        self._apply_style()
        self.title.setText(tr('Bienvenue dans <span style="color: %1;">AnkiDraft</span>', profile.accent_primary))
        self.title.setStyleSheet(f"color: {profile.text_primary}; border: none; background: transparent;")
        self.subtitle.setStyleSheet(f"color: {profile.text_muted}; border: none; background: transparent;")


class DashboardActionButton(QFrame):
    """Bouton d'action rapide aux proportions soignées et hauteur fixe respectable (84px)."""

    clicked = Signal()

    def __init__(self, title: str, subtitle: str, icon_name: str, color: str, bg_color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(84)
        self.icon_name = icon_name
        self.color = color
        self.bg_color = bg_color
        self._apply_style()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.icon_wrapper = QFrame()
        self.icon_wrapper.setFixedSize(42, 42)
        self.icon_wrapper.setStyleSheet(f"""
            QFrame {{
                background-color: {bg_color};
                border-radius: 4px;
                border: none;
            }}
        """)
        icon_layout = QVBoxLayout(self.icon_wrapper)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label = QLabel()
        icon = load_phosphor_icon(icon_name, color=color)
        self.icon_label.setPixmap(icon.pixmap(22, 22))
        self.icon_label.setStyleSheet("border: none; background: transparent;")
        icon_layout.addWidget(self.icon_label)

        layout.addWidget(self.icon_wrapper)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        text_layout.addStretch(1)

        self.title_label = QLabel(title)
        self.title_label.setFont(QFont(DesignTokens.FONT_MAIN, 12, QFont.Weight.Bold))
        self.title_label.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; border: none; background: transparent;")
        self.title_label.setWordWrap(True)
        text_layout.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setFont(QFont(DesignTokens.FONT_MAIN, 10))
        self.subtitle_label.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; font-size: 10px; border: none; background: transparent;")
        self.subtitle_label.setWordWrap(True)
        text_layout.addWidget(self.subtitle_label)
        text_layout.addStretch(1)

        layout.addLayout(text_layout, 1)

    def _apply_style(self) -> None:
        self.setStyleSheet(f"""
            DashboardActionButton {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {DesignTokens.BORDER_COLOR};
                border-radius: 4px;
            }}
            DashboardActionButton:hover {{
                background-color: {DesignTokens.BG_HOVER};
                border: 1px solid {DesignTokens.ACCENT_PRIMARY};
            }}
        """)

    def click(self) -> None:
        """Déclenche le clic de manière programmatique."""
        self.clicked.emit()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def refresh_theme(self, profile: Any) -> None:
        self._apply_style()
        self.icon_wrapper.setStyleSheet(f"""
            QFrame {{
                background-color: {profile.bg_active};
                border-radius: 4px;
                border: none;
            }}
        """)
        self.icon_label.setPixmap(load_phosphor_icon(self.icon_name, color=self.color).pixmap(22, 22))
        self.title_label.setStyleSheet(f"color: {profile.text_primary}; border: none; background: transparent;")
        self.subtitle_label.setStyleSheet(f"color: {profile.text_muted}; font-size: 10px; border: none; background: transparent;")


class DiagnosticCardWidget(QFrame):
    """Carte individuelle d'alerte et diagnostic proactif dans le tableau de bord."""

    action_clicked = Signal(str, object)

    def __init__(self, data: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.data = data
        self.severity = data.get("severity", "info")
        self._apply_style()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # Icône d'alerte
        color = DesignTokens.COLOR_BLUE
        if self.severity == "warning":
            color = DesignTokens.COLOR_YELLOW
        elif self.severity == "danger":
            color = DesignTokens.COLOR_RED

        self.icon_label = QLabel()
        icon_name = data.get("icon", "ph.warning-circle")
        self.icon_label.setPixmap(load_phosphor_icon(icon_name, color=color).pixmap(22, 22))
        self.icon_label.setStyleSheet("border: none; background: transparent;")
        layout.addWidget(self.icon_label)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setMinimumWidth(0)

        # Textes (Titre + Message)
        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        text_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.title_lbl = QLabel(data.get("title", "Alerte"))
        self.title_lbl.setFont(QFont(DesignTokens.FONT_MAIN, 12, QFont.Weight.Bold))
        self.title_lbl.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; border: none; background: transparent;")
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setMinimumWidth(0)
        self.title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        text_layout.addWidget(self.title_lbl)

        self.msg_lbl = QLabel(data.get("message", ""))
        self.msg_lbl.setFont(QFont(DesignTokens.FONT_MAIN, 11))
        self.msg_lbl.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; border: none; background: transparent;")
        self.msg_lbl.setWordWrap(True)
        self.msg_lbl.setMinimumWidth(0)
        self.msg_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        text_layout.addWidget(self.msg_lbl)

        layout.addLayout(text_layout, 1)

        # Bouton d'action proactif 1-clic
        action_label = data.get("action_label", "Voir")
        if self.severity == "warning":
            self.action_btn: QPushButton = PrimaryButton(action_label)
        else:
            self.action_btn = SecondaryButton(action_label)
        self.action_btn.setFixedHeight(30)
        self.action_btn.clicked.connect(self._on_action)
        layout.addWidget(self.action_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    def _apply_style(self) -> None:
        border_color = DesignTokens.BORDER_COLOR
        left_accent = DesignTokens.COLOR_BLUE
        if self.severity == "warning":
            border_color = DesignTokens.COLOR_YELLOW
            left_accent = DesignTokens.COLOR_YELLOW
        elif self.severity == "danger":
            border_color = DesignTokens.COLOR_RED
            left_accent = DesignTokens.COLOR_RED

        self.setStyleSheet(f"""
            DiagnosticCardWidget {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {border_color};
                border-left: 3px solid {left_accent};
                border-radius: 4px;
            }}
            DiagnosticCardWidget:hover {{
                background-color: {DesignTokens.BG_HOVER};
            }}
        """)

    def _on_action(self) -> None:
        target_view = self.data.get("target_view", "dashboard")
        target_tab = self.data.get("target_tab")
        payload = {"tab": target_tab} if target_tab else None
        self.action_clicked.emit(target_view, payload)

    def refresh_theme(self, profile: Any) -> None:
        self._apply_style()
        self.title_lbl.setStyleSheet(f"color: {profile.text_primary}; border: none; background: transparent;")
        self.msg_lbl.setStyleSheet(f"color: {profile.text_muted}; border: none; background: transparent;")


class ProactiveDiagnosticsWidget(QFrame):
    """Panneau de supervision regroupant les diagnostics et actions proactives."""

    action_clicked = Signal(str, object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background: transparent; border: none;")

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(8)

        # En-tête
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.header_icon = QLabel()
        self.header_icon.setPixmap(load_phosphor_icon("ph.shield-check", color=DesignTokens.TEXT_PRIMARY).pixmap(16, 16))
        self.header_title = QLabel(self.tr("Diagnostics & Actions Proactives"))
        self.header_title.setFont(QFont(DesignTokens.FONT_MAIN, 13, QFont.Weight.Bold))
        self.header_title.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY};")

        header.addWidget(self.header_icon)
        header.addWidget(self.header_title)
        header.addStretch()
        self.main_layout.addLayout(header)

        self.cards_container = QWidget()
        self.cards_container.setStyleSheet("background: transparent;")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(8)
        self.main_layout.addWidget(self.cards_container)

        # État vierge / parfait
        self.empty_card = self._create_empty_card()
        self.cards_layout.addWidget(self.empty_card)

    def _create_empty_card(self) -> QFrame:
        empty_card = QFrame()
        empty_card.setStyleSheet(f"""
            QFrame {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {DesignTokens.BORDER_COLOR};
                border-left: 3px solid {DesignTokens.COLOR_GREEN};
                border-radius: 4px;
            }}
        """)
        empty_layout = QHBoxLayout(empty_card)
        empty_layout.setContentsMargins(16, 12, 16, 12)
        empty_layout.setSpacing(10)
        empty_icon = QLabel()
        empty_icon.setPixmap(load_phosphor_icon("ph.check-circle", color=DesignTokens.COLOR_GREEN).pixmap(20, 20))
        empty_layout.addWidget(empty_icon)
        self.empty_text = QLabel(self.tr("✨ Toutes vos cartes et documents sont conformes et à jour !"))
        self.empty_text.setFont(QFont(DesignTokens.FONT_MAIN, 11))
        self.empty_text.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; border: none; background: transparent;")
        empty_layout.addWidget(self.empty_text)
        empty_layout.addStretch()
        return empty_card

    def set_diagnostics(self, diagnostics: list[dict[str, Any]]) -> None:
        """Met à jour les cartes de diagnostics affichées."""
        while self.cards_layout.count() > 0:
            item = self.cards_layout.takeAt(0)
            w = item.widget() if item is not None else None
            if w and isValid(w) and w is not getattr(self, "empty_card", None):
                w.deleteLater()

        if not diagnostics:
            if not hasattr(self, "empty_card") or not isValid(self.empty_card):
                self.empty_card = self._create_empty_card()
            if self.cards_layout.indexOf(self.empty_card) == -1:
                self.cards_layout.addWidget(self.empty_card)
            self.empty_card.show()
        else:
            if hasattr(self, "empty_card") and isValid(self.empty_card):
                self.empty_card.hide()
            for diag in diagnostics:
                card = DiagnosticCardWidget(diag, self.cards_container)
                card.action_clicked.connect(self.action_clicked.emit)
                self.cards_layout.addWidget(card)

    def refresh_theme(self, profile: Any) -> None:
        self.header_title.setStyleSheet(f"color: {profile.text_primary};")
        if hasattr(self, "empty_text") and isValid(self.empty_text):
            self.empty_text.setStyleSheet(f"color: {profile.text_muted}; border: none; background: transparent;")


class ActivityItem(QFrame):
    """Élément d'activité récente affichant une macro-action ou une note."""

    clicked = Signal(int)

    def __init__(self, note_id: int | None, title: str, subtitle: str, icon_name: str, bg_color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.note_id = note_id or 0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setMinimumWidth(0)
        self._apply_style()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        icon_wrapper = QFrame()
        icon_wrapper.setFixedSize(34, 34)
        icon_wrapper.setStyleSheet(f"""
            QFrame {{
                background-color: {bg_color};
                border-radius: 4px;
                border: none;
            }}
        """)
        icon_layout = QVBoxLayout(icon_wrapper)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon_label = QLabel()
        icon = load_phosphor_icon(icon_name, color=DesignTokens.TEXT_PRIMARY)
        icon_label.setPixmap(icon.pixmap(16, 16))
        icon_label.setStyleSheet("border: none; background: transparent;")
        icon_layout.addWidget(icon_label)

        layout.addWidget(icon_wrapper)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        text_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.title_label = QLabel(title)
        self.title_label.setFont(QFont(DesignTokens.FONT_MAIN, 11, QFont.Weight.Bold))
        self.title_label.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; border: none; background: transparent;")
        self.title_label.setWordWrap(True)
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        text_layout.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setFont(QFont(DesignTokens.FONT_MAIN, 10))
        self.subtitle_label.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; border: none; background: transparent;")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setMinimumWidth(0)
        self.subtitle_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        text_layout.addWidget(self.subtitle_label)

        layout.addLayout(text_layout, 1)

    def _apply_style(self) -> None:
        self.setStyleSheet(f"""
            ActivityItem {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {DesignTokens.BORDER_COLOR};
                border-radius: 4px;
            }}
            ActivityItem:hover {{
                background-color: {DesignTokens.BG_HOVER};
                border-color: {DesignTokens.ACCENT_PRIMARY};
            }}
        """)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.note_id)
        super().mouseReleaseEvent(event)

    def refresh_theme(self, profile: Any) -> None:
        self._apply_style()
        self.title_label.setStyleSheet(f"color: {profile.text_primary}; border: none; background: transparent;")
        self.subtitle_label.setStyleSheet(f"color: {profile.text_muted}; border: none; background: transparent;")


class DashboardDropZone(QFrame):
    """Zone de glisser-déposer immersive et agrandie prenant la hauteur disponible."""

    file_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(175)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._apply_style()

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.icon_label = QLabel()
        icon = load_phosphor_icon("ph.upload-simple", color=DesignTokens.ACCENT_PRIMARY)
        self.icon_label.setPixmap(icon.pixmap(40, 40))
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet("border: none; background: transparent;")
        layout.addWidget(self.icon_label)

        self.title = QLabel(self.tr("Glissez un PDF, Document ou Paquet Anki ici"))
        self.title.setFont(QFont(DesignTokens.FONT_MAIN, 14, QFont.Weight.Bold))
        self.title.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; border: none; background: transparent;")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title)

        self.subtitle = QLabel(self.tr("L'analyse sémantique, l'importation ou la génération démarreront automatiquement."))
        self.subtitle.setFont(QFont(DesignTokens.FONT_MAIN, 11))
        self.subtitle.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; border: none; background: transparent;")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.subtitle)

        self.btn = SecondaryButton("Parcourir les fichiers")
        self.btn.setFixedHeight(34)
        self.btn.setMinimumWidth(180)
        self.btn.clicked.connect(self._browse_files)
        layout.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignCenter)

    def _apply_style(self) -> None:
        self.setStyleSheet(f"""
            DashboardDropZone {{
                background-color: {DesignTokens.BG_PANEL};
                border: 2px dashed {DesignTokens.BORDER_COLOR};
                border-radius: 4px;
            }}
            DashboardDropZone:hover {{
                border: 2px dashed {DesignTokens.ACCENT_PRIMARY};
                background-color: {DesignTokens.BG_HOVER};
            }}
        """)

    def refresh_theme(self, profile: Any) -> None:
        self._apply_style()
        self.icon_label.setPixmap(load_phosphor_icon("ph.upload-simple", color=profile.accent_primary).pixmap(36, 36))
        self.title.setStyleSheet(f"color: {profile.text_primary}; border: none; background: transparent;")
        self.subtitle.setStyleSheet(f"color: {profile.text_muted}; border: none; background: transparent;")
        if hasattr(self, "btn") and hasattr(self.btn, "refresh_theme"):
            self.btn.refresh_theme(profile)

    def _browse_files(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Sélectionner un fichier",
            "",
            "Fichiers supportés (*.pdf *.txt *.md *.apkg *.colpkg);;Documents (*.pdf *.txt *.md);;Paquets Anki (*.apkg *.colpkg);;Tous les fichiers (*.*)",
        )
        if file_path:
            self.file_selected.emit(file_path)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            self.file_selected.emit(urls[0].toLocalFile())


class StatItem(QFrame):
    """Tuile KPI anti-troncation avec word-wrap et typographie adaptative."""

    def __init__(self, value: str, label: str, value_color: str | None = None, tooltip: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.value_color = value_color
        if tooltip:
            self.setToolTip(tooltip)
        self._apply_style()

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(3)
        layout.setContentsMargins(10, 10, 10, 10)

        self.val_label = QLabel(value)
        self.val_label.setFont(QFont(DesignTokens.FONT_MAIN, 18, QFont.Weight.Bold))
        color = value_color if value_color else DesignTokens.TEXT_PRIMARY
        self.val_label.setStyleSheet(f"color: {color}; border: none; background: transparent;")
        self.val_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.val_label)

        self.lbl_label = QLabel(label.upper())
        self.lbl_label.setFont(QFont(DesignTokens.FONT_MAIN, 10, QFont.Weight.Bold))
        self.lbl_label.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; border: none; background: transparent;")
        self.lbl_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_label.setWordWrap(True)
        layout.addWidget(self.lbl_label)

    def _apply_style(self) -> None:
        self.setStyleSheet(f"""
            StatItem {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px solid {DesignTokens.BORDER_COLOR};
                border-radius: 4px;
            }}
        """)

    def set_value(self, value: Any, value_color: str | None = None) -> None:
        self.val_label.setText(str(value))
        if value_color:
            self.value_color = value_color
            self.val_label.setStyleSheet(f"color: {value_color}; border: none; background: transparent;")

    def refresh_theme(self, profile: Any) -> None:
        self._apply_style()
        color = self.value_color if self.value_color else profile.text_primary
        self.val_label.setStyleSheet(f"color: {color}; border: none; background: transparent;")
        self.lbl_label.setStyleSheet(f"color: {profile.text_muted}; border: none; background: transparent;")


class DashboardView(QWidget):
    request_navigation = Signal(str, object)
    dashboard_data_updated = Signal(dict)
    explore_intro_example_requested = Signal()
    leave_intro_example_requested = Signal(str, bool)
    launch_tour_track_requested = Signal(str)

    def __init__(
        self,
        ai_manager: Any = None,
        profile_name: str = "default",
        parent: QWidget | None = None,
        shortcut_manager: ShortcutManager | None = None,
    ):
        super().__init__(parent)
        self.ai_manager = ai_manager
        self.profile_name = profile_name
        self._shortcut_manager: ShortcutManager = shortcut_manager or ShortcutManager(self)
        if shortcut_manager is None:
            self._shortcut_manager.set_active_view(self)
        self._import_dialog: QWidget | None = None
        self._export_dialog: QWidget | None = None
        self.worker: DashboardWorker | None = None
        self.setup_ui()

    @property
    def shortcut_manager(self) -> ShortcutManager:
        """Manager des raccourcis clavier associé au tableau de bord."""
        return self._shortcut_manager

    def _update_tooltips(self) -> None:
        """Met à jour dynamiquement les infobulles avec les raccourcis configurés."""
        if hasattr(self, "btn_forge"):
            self.btn_forge.setToolTip(tr("Forger des cartes (%1)", get_shortcut_sequence(ShortcutId.APP_RUN_PRIMARY)))

    def set_shortcut_manager(self, manager: ShortcutManager) -> None:
        """Injecte le ShortcutManager central."""
        if self._shortcut_manager is not manager:
            if self._shortcut_manager is not None:
                self._shortcut_manager.unbind(self)
            self._shortcut_manager = manager
            self._update_tooltips()

    def run_primary_action(self) -> None:
        """Déclenche l'action primaire 'Forger des cartes' (routeur Ctrl+Entrée)."""
        if hasattr(self, "btn_forge") and self.btn_forge.isEnabled():
            self.btn_forge.click()

    def _navigate(self, view_id: str, data: dict[str, Any] | None = None) -> None:
        self.request_navigation.emit(view_id, data)

    def setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(splitter)

        # ----------------------------------------------------
        # COLONNE GAUCHE (Forge & Supervision Proactive - 65%)
        # ----------------------------------------------------
        left_container = QWidget()
        left_layout = QVBoxLayout(left_container)
        left_layout.setContentsMargins(0, 0, 0, 0)

        left_panel = IdePanel(detachable=True)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setStyleSheet("background: transparent;")

        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(16, 10, 16, 10)
        content_layout.setSpacing(8)

        # 1. Hero Banner centré agrandi (sans profil)
        self.hero_banner = DashboardHeroBanner()
        content_layout.addWidget(self.hero_banner)

        # 1a. Bandeau Mode Découverte (uniquement actif sur intro-example)
        self.intro_banner = IntroSandboxBanner(self)
        self.intro_banner.reset_requested.connect(self._on_reset_intro_example)
        self.intro_banner.leave_requested.connect(self._on_leave_intro_example)
        content_layout.addWidget(self.intro_banner)

        # 1b. Checklist interactive (vrais profils) & Hub du Tutoriel (Exemple d'introduction)
        from ankidraft.ui.widgets.tour_guide import TourHubWidget

        self.onboarding_checklist = OnboardingChecklistWidget(self)
        self.onboarding_checklist.step_action_requested.connect(self._on_onboarding_step_action)
        self.onboarding_checklist.hidden_permanently.connect(self._on_hide_onboarding_checklist)
        self.onboarding_checklist.explore_intro_requested.connect(self.explore_intro_example_requested.emit)

        self.tour_hub = TourHubWidget(self)
        self.tour_hub.launch_track_requested.connect(self.launch_tour_track_requested.emit)

        content_layout.addWidget(self.onboarding_checklist)
        content_layout.addWidget(self.tour_hub)
        self._sync_intro_sandbox_ui()

        # 2. Actions Rapides élargies (82px)
        actions_header = QHBoxLayout()
        self.actions_icon = QLabel()
        self.actions_icon.setPixmap(load_phosphor_icon("ph.lightning", color=DesignTokens.TEXT_PRIMARY).pixmap(14, 14))
        self.actions_title = QLabel(self.tr("Actions Rapides"))
        self.actions_title.setFont(QFont(DesignTokens.FONT_MAIN, 13, QFont.Weight.Bold))
        self.actions_title.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY};")
        actions_header.addWidget(self.actions_icon)
        actions_header.addWidget(self.actions_title)
        actions_header.addStretch()
        content_layout.addLayout(actions_header)

        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(8)

        self.btn_forge = DashboardActionButton(tr("Forger des cartes"), "Depuis un document", "ph.hammer", DesignTokens.COLOR_BLUE, DesignTokens.BG_ACTIVE)
        self.btn_forge.setToolTip(tr("Forger des cartes (%1)", get_shortcut_sequence(ShortcutId.APP_RUN_PRIMARY)))
        self.btn_forge.clicked.connect(lambda: self._navigate("creation"))
        self.btn_import = DashboardActionButton(tr("Importer .apkg"), "Paquet ou collection", "ph.download-simple", DesignTokens.COLOR_YELLOW, DesignTokens.BG_ACTIVE)
        self.btn_import.clicked.connect(self._open_import_dialog)
        self.btn_export = DashboardActionButton(tr("Exporter .apkg"), "Vers Anki Desktop", "ph.upload-simple", DesignTokens.ACCENT_PRIMARY, DesignTokens.BG_ACTIVE)
        self.btn_export.clicked.connect(self._open_export_dialog)
        self.btn_library = DashboardActionButton(tr("Bibliothèque"), "Explorer paquets", "ph.books", DesignTokens.COLOR_GREEN, DesignTokens.BG_ACTIVE)
        self.btn_library.clicked.connect(lambda: self._navigate("documents"))

        actions_layout.addWidget(self.btn_forge)
        actions_layout.addWidget(self.btn_import)
        actions_layout.addWidget(self.btn_export)
        actions_layout.addWidget(self.btn_library)
        content_layout.addLayout(actions_layout)

        # 3. Zone de Drop généreuse prenant la hauteur disponible
        self.drop_zone = DashboardDropZone()
        self.drop_zone.file_selected.connect(self._on_file_selected)
        content_layout.addWidget(self.drop_zone, 1)

        # 4. Diagnostics & Actions Proactives (directement sous la dropzone)
        self.diagnostics_widget = ProactiveDiagnosticsWidget()
        self.diagnostics_widget.action_clicked.connect(self._navigate)
        content_layout.addWidget(self.diagnostics_widget)

        scroll_area.setWidget(content_widget)
        left_panel.add_tab(self.tr("Accueil"), scroll_area, icon_name="ph.house", closable=True)
        left_panel.set_active_tab(0)

        left_layout.addWidget(left_panel)
        splitter.addWidget(left_container)

        # ----------------------------------------------------
        # COLONNE DROITE (Cockpit Métriques & Macro-Activités - 35%)
        # ----------------------------------------------------
        right_container = QSplitter(Qt.Orientation.Vertical)
        right_container.setMinimumWidth(340)

        # Panneau 1 : Supervision & Santé (4 KPIs)
        stats_panel = IdePanel(detachable=True)
        stats_widget = QWidget()
        stats_main_layout = QVBoxLayout(stats_widget)
        stats_main_layout.setContentsMargins(12, 12, 12, 12)
        stats_main_layout.setSpacing(8)

        stats_grid = QGridLayout()
        stats_grid.setContentsMargins(0, 0, 0, 0)
        stats_grid.setSpacing(8)

        self.stat_wozniak = StatItem("0%", "Santé Wozniak", DesignTokens.COLOR_GREEN, tooltip="Score global de conformité de votre collection aux 20 règles de formulation de Piotr Wozniak")
        self.stat_coverage = StatItem("0%", "Couverture RAG", DesignTokens.COLOR_BLUE, tooltip="Pourcentage de cours et documents délimités ayant au moins une flashcard associée")
        self.stat_cost = StatItem("$ 0.00", "Dépenses IA", DesignTokens.ACCENT_PRIMARY, tooltip="Coût total estimé des requêtes LLM (OpenAI, Anthropic, Gemini, Ollama)")
        self.stat_duplicates = StatItem("0", "Doublons", DesignTokens.COLOR_GREEN, tooltip="Paires de cartes suspectées de redondance sémantique ou lexicale (FAISS / Levenshtein)")

        stats_grid.addWidget(self.stat_wozniak, 0, 0)
        stats_grid.addWidget(self.stat_coverage, 0, 1)
        stats_grid.addWidget(self.stat_cost, 1, 0)
        stats_grid.addWidget(self.stat_duplicates, 1, 1)
        stats_main_layout.addLayout(stats_grid)

        stats_panel.add_tab(self.tr("Supervision && Santé"), stats_widget, icon_name="ph.chart-line-up", closable=True)
        stats_panel.set_active_tab(0)
        right_container.addWidget(stats_panel)

        # Panneau 2 : Rétention projetée & Charge à l'équilibre (FSRS dérivé de l'intervalle)
        retention_panel = IdePanel(detachable=True)
        retention_widget = QWidget()
        retention_layout = QVBoxLayout(retention_widget)
        retention_layout.setContentsMargins(10, 10, 10, 10)
        retention_layout.setSpacing(6)
        self.retention_curve = RetentionCurveWidget()
        retention_layout.addWidget(self.retention_curve, 1)
        retention_panel.add_tab(self.tr("Rétention && Charge"), retention_widget, icon_name="ph.chart-line-up", closable=True)
        retention_panel.set_active_tab(0)
        right_container.addWidget(retention_panel)

        # Panneau 3 : Activité Récente (Grandes actions / Macro-Activités)
        activity_panel = IdePanel(detachable=True)
        activity_widget = QWidget()
        activity_widget.setMinimumWidth(0)
        activity_layout = QVBoxLayout(activity_widget)
        activity_layout.setContentsMargins(10, 10, 10, 10)
        activity_layout.setSpacing(6)

        activity_scroll = QScrollArea()
        activity_scroll.setMinimumWidth(0)
        activity_scroll.setWidgetResizable(True)
        activity_scroll.setFrameShape(QFrame.Shape.NoFrame)
        activity_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        activity_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        activity_inner = QWidget()
        activity_inner.setMinimumWidth(0)
        activity_inner.setStyleSheet("background: transparent;")
        self.activity_list_layout = QVBoxLayout(activity_inner)
        self.activity_list_layout.setContentsMargins(0, 0, 0, 0)
        self.activity_list_layout.setSpacing(6)
        self.activity_list_layout.addStretch(1)
        self._set_activity_empty_state()

        activity_scroll.setWidget(activity_inner)
        activity_layout.addWidget(activity_scroll, 1)

        view_all_btn = SecondaryButton("Voir tout l'historique", tooltip=self.tr("Ouvrir l'Éditeur & Navigateur pour inspecter toutes les cartes de la collection"))
        view_all_btn.setFixedHeight(28)
        view_all_btn.clicked.connect(lambda: self._navigate("edition"))
        activity_layout.addWidget(view_all_btn)

        activity_panel.add_tab(self.tr("Activité Récente"), activity_widget, icon_name="ph.clock-counter-clockwise", closable=True)
        activity_panel.set_active_tab(0)
        right_container.addWidget(activity_panel)

        splitter.addWidget(right_container)

        right_container.setSizes([160, 210, 330])
        right_container.setCollapsible(0, False)
        right_container.setCollapsible(1, False)
        right_container.setCollapsible(2, False)

        splitter.setSizes([850, 370])
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)
        self._update_tooltips()

    def _on_hide_onboarding_checklist(self) -> None:
        from ankidraft.database.models import SettingModel

        SettingModel.insert(key="ui/onboarding_checklist_hidden", value="true").on_conflict_replace().execute()

    def _on_onboarding_step_action(self, step_key: str) -> None:
        if step_key == "ai":
            self.request_navigation.emit("settings", "ai")
        elif step_key == "doc":
            self.request_navigation.emit("documents", None)
        elif step_key == "cards":
            self.request_navigation.emit("creation", None)
        elif step_key == "export":
            self._open_export_dialog()

    def _refresh_onboarding_checklist(self) -> None:
        if not hasattr(self, "onboarding_checklist") or not self.onboarding_checklist.isVisible():
            return
        try:
            from ankidraft.database.models import DocumentModel, LLMConfigModel, NoteModel, SettingModel

            ai_ready = LLMConfigModel.select().exists()
            doc_imported = DocumentModel.select().exists()
            cards_created = NoteModel.select().exists()
            exp_setting = SettingModel.get_or_none(SettingModel.key == "telemetry/first_apkg_exported")
            apkg_exported = exp_setting is not None and exp_setting.value == "true"
            self.onboarding_checklist.update_progress(
                ai_ready=ai_ready,
                doc_imported=doc_imported,
                cards_created=cards_created,
                apkg_exported=apkg_exported,
            )
        except Exception:
            logger.debug("Erreur rafraîchissement checklist premiers pas")

    def _sync_intro_sandbox_ui(self) -> None:
        """Synchronise l'affichage du bandeau Découverte, du Hub du Tutoriel et de la checklist."""
        from ankidraft.database.models import SettingModel
        from ankidraft.database.seeds.demo_seed import is_intro_example_profile

        is_demo = is_intro_example_profile()
        if hasattr(self, "intro_banner"):
            self.intro_banner.setVisible(is_demo)
        if hasattr(self, "tour_hub"):
            self.tour_hub.setVisible(is_demo)
            if is_demo:
                self.tour_hub.refresh_progress()
        if hasattr(self, "onboarding_checklist"):
            checklist_hidden = False
            try:
                hidden_setting = SettingModel.get_or_none(SettingModel.key == "ui/onboarding_checklist_hidden")
                checklist_hidden = hidden_setting is not None and hidden_setting.value == "true"
            except Exception:
                logger.debug("Impossible de lire ui/onboarding_checklist_hidden")
            self.onboarding_checklist.setVisible((not is_demo) and (not checklist_hidden))
            if hasattr(self.onboarding_checklist, "btn_explore_intro"):
                self.onboarding_checklist.btn_explore_intro.setVisible(not is_demo)

    def _on_reset_intro_example(self) -> None:
        """Réinitialise atomiquement le jeu de données Exemple d'introduction et rafraîchit la vue."""
        from ankidraft.database.seeds.demo_seed import reset_intro_example_data
        from ankidraft.ui.widgets.toast import ToastLevel, show_toast

        if self.worker is not None and self.worker.isRunning():
            self.worker.wait()
        reset_intro_example_data()
        win = self.window()
        if win is not None and win is not self and hasattr(win, "_purge_inactive_views"):
            # Réinitialise les autres vues mises en cache (ex. BatchView, Garde-Fou MCP)
            # sans détruire la vue Dashboard active ni relâcher ProfileLockService.
            win._purge_inactive_views()
        self.refresh_data()
        show_toast(self, self.tr("Exemple d'introduction réinitialisé."), level=ToastLevel.INFO)

    def _on_leave_intro_example(self) -> None:
        """Invite l'utilisateur à nommer son vrai profil puis émet la bascule sécurisée."""
        from ankidraft.database.seeds.demo_seed import INTRO_PROFILE_ID
        from ankidraft.services.profile_manager import ProfileManager
        from ankidraft.ui.dialogs.first_launch_welcome_dialog import LeaveDemoProfileDialog

        existing_real = [p for p in ProfileManager().list_profiles() if p != INTRO_PROFILE_ID]
        default_target = existing_real[0] if existing_real else "default"
        dialog = LeaveDemoProfileDialog(default_target=default_target, parent=self)
        if dialog.exec() == LeaveDemoProfileDialog.DialogCode.Accepted:
            self.leave_intro_example_requested.emit(
                dialog.target_profile_name(),
                dialog.should_delete_intro(),
            )

    def refresh_data(self) -> None:
        """Lance l'actualisation asynchrone des données du tableau de bord."""
        logger.debug("Actualisation asynchrone des métriques du tableau de bord…")
        self._sync_intro_sandbox_ui()
        self.worker = DashboardWorker()
        self.worker.data_loaded.connect(self._on_data_loaded)
        self.worker.start()

    def _set_activity_empty_state(self) -> None:
        """Affiche un conteneur convivial invitant l'utilisateur à créer ou importer des notes."""
        empty_box = QFrame()
        empty_box.setObjectName("ActivityEmptyState")
        empty_box.setStyleSheet(f"""
            QFrame#ActivityEmptyState {{
                background-color: {DesignTokens.BG_PANEL};
                border: 1px dashed {DesignTokens.BORDER_COLOR};
                border-radius: 4px;
            }}
        """)
        eb_layout = QVBoxLayout(empty_box)
        eb_layout.setContentsMargins(8, 12, 8, 12)
        eb_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        eb_layout.setSpacing(4)

        lbl_empty_ico = QLabel()
        lbl_empty_ico.setPixmap(load_phosphor_icon("ph.clock-counter-clockwise", color=DesignTokens.TEXT_MUTED).pixmap(22, 22))
        lbl_empty_ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_empty_ico.setStyleSheet("border: none; background: transparent;")
        eb_layout.addWidget(lbl_empty_ico)

        lbl_empty_text = QLabel(self.tr("Aucune activité récente"))
        lbl_empty_text.setFont(QFont(DesignTokens.FONT_MAIN, 11, QFont.Weight.Bold))
        lbl_empty_text.setStyleSheet(f"color: {DesignTokens.TEXT_SECONDARY}; border: none; background: transparent;")
        lbl_empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        eb_layout.addWidget(lbl_empty_text)

        lbl_empty_sub = QLabel(self.tr("Forgez des cartes ou importez des documents pour voir votre historique."))
        lbl_empty_sub.setFont(QFont(DesignTokens.FONT_MAIN, 10))
        lbl_empty_sub.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; border: none; background: transparent;")
        lbl_empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_empty_sub.setWordWrap(True)
        eb_layout.addWidget(lbl_empty_sub)

        self.activity_list_layout.insertWidget(0, empty_box)

    def _on_data_loaded(self, data: dict[str, Any]) -> None:
        """Réception et affichage des métriques, alertes et grandes actions."""
        kpis = data.get("kpis", {})

        # 1. Mise à jour des KPIs
        wozniak = kpis.get("wozniak", {})
        score = wozniak.get("score", 100)
        score_color = DesignTokens.COLOR_GREEN
        if score < 70:
            score_color = DesignTokens.COLOR_RED
        elif score < 90:
            score_color = DesignTokens.COLOR_YELLOW
        self.stat_wozniak.set_value(f"{score}%", score_color)

        coverage = kpis.get("coverage", {})
        cov_val = coverage.get("coverage", 100)
        self.stat_coverage.set_value(f"{cov_val}%", DesignTokens.COLOR_BLUE)

        telemetry = kpis.get("telemetry", {})
        cost = telemetry.get("total_cost_usd", 0.0)
        self.stat_cost.set_value(f"$ {cost:.2f}", DesignTokens.ACCENT_PRIMARY)

        dup_count = kpis.get("duplicates_count", 0)
        dup_color = DesignTokens.COLOR_GREEN if dup_count == 0 else DesignTokens.COLOR_YELLOW
        self.stat_duplicates.set_value(str(dup_count), dup_color)

        # 2. Rétention projetée & charge à l'équilibre (FSRS dérivé de l'intervalle)
        self.retention_curve.set_projection(data.get("fsrs_projection"))

        # 2b. Progression de la checklist Premiers pas
        self._refresh_onboarding_checklist()

        # 3. Diagnostics & Alertes Proactives
        diagnostics = data.get("diagnostics", [])
        self.diagnostics_widget.set_diagnostics(diagnostics)

        # 4. Flux des Grandes Actions (Macro-Activités)
        macro_items = data.get("macro_activities")
        if macro_items is None:
            # Repli sur recent_feed si macro_activities non disponible
            feed_items = data.get("recent_feed", [])
            macro_items = [
                {
                    "title": f"Note #{f['note_id']} v{f['version']}",
                    "subtitle": f"{f.get('source', 'manual')} • {f['created_at']}",
                    "icon": "ph.sparkle" if f.get("source") in ["ai_generator", "dag_pipeline"] else "ph.pencil-simple",
                    "bg_color": DesignTokens.ACCENT_BG if f.get("source") in ["ai_generator", "dag_pipeline"] else DesignTokens.COLOR_BLUE_BG,
                    "sample_note_id": f["note_id"],
                }
                for f in feed_items
            ]

        while self.activity_list_layout.count() > 1:
            item = self.activity_list_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()

        if not macro_items:
            self._set_activity_empty_state()
        else:
            for m in macro_items:
                act_item = ActivityItem(
                    note_id=m.get("sample_note_id"),
                    title=m.get("title", "Action"),
                    subtitle=m.get("subtitle", ""),
                    icon_name=m.get("icon", "ph.sparkle"),
                    bg_color=m.get("bg_color", DesignTokens.ACCENT_BG),
                )
                nid = m.get("sample_note_id")
                if nid:
                    act_item.clicked.connect(lambda n=nid: self._navigate("edition", {"note_id": n}))
                self.activity_list_layout.insertWidget(self.activity_list_layout.count() - 1, act_item)

        # Émettre l'événement pour TopBar et MainWindow
        self.dashboard_data_updated.emit(data)

    def _on_file_selected(self, file_path: str) -> None:
        p = Path(file_path)
        if p.suffix.lower() in [".apkg", ".colpkg", ".txt"]:
            self._open_import_dialog(initial_path=file_path)
        else:
            self._navigate("creation", {"prompt": f"Source chargée: {file_path}", "title": p.stem})

    def _open_import_dialog(self, initial_path: str | None = None) -> None:
        from ankidraft.ui.dialogs.import_dialog import ImportDialog

        if not self._import_dialog:
            self._import_dialog = ImportDialog(parent=self)
            self._import_dialog.import_finished.connect(lambda _: self.refresh_data())

        if isinstance(self._import_dialog, ImportDialog):
            if initial_path:
                self._import_dialog.set_initial_file(initial_path)
            self._import_dialog.show()
            self._import_dialog.raise_()
            self._import_dialog.activateWindow()

    def _open_export_dialog(self) -> None:
        from ankidraft.ui.dialogs.export_dialog import ExportDialog

        dialog = ExportDialog(parent=self)
        self._export_dialog = dialog
        dialog.exec()

    def refresh_theme(self, profile: Any) -> None:
        """Adapte les composants de la vue lors du switch de thème."""
        if hasattr(self, "actions_icon"):
            self.actions_icon.setPixmap(load_phosphor_icon("ph.lightning", color=profile.text_primary).pixmap(14, 14))
        if hasattr(self, "actions_title"):
            self.actions_title.setStyleSheet(f"color: {profile.text_primary};")
        if hasattr(self, "hero_banner"):
            self.hero_banner.refresh_theme(profile)
        if hasattr(self, "intro_banner"):
            self.intro_banner.refresh_theme(profile)
        if hasattr(self, "tour_hub"):
            self.tour_hub.refresh_theme(profile)
        if hasattr(self, "btn_forge"):
            self.btn_forge.refresh_theme(profile)
        if hasattr(self, "btn_import"):
            self.btn_import.refresh_theme(profile)
        if hasattr(self, "btn_export"):
            self.btn_export.refresh_theme(profile)
        if hasattr(self, "btn_library"):
            self.btn_library.refresh_theme(profile)
        if hasattr(self, "drop_zone"):
            self.drop_zone.refresh_theme(profile)
        if hasattr(self, "diagnostics_widget"):
            self.diagnostics_widget.refresh_theme(profile)
        if hasattr(self, "retention_curve"):
            self.retention_curve.refresh_theme(profile)
        if hasattr(self, "stat_wozniak"):
            self.stat_wozniak.refresh_theme(profile)
        if hasattr(self, "stat_coverage"):
            self.stat_coverage.refresh_theme(profile)
        if hasattr(self, "stat_cost"):
            self.stat_cost.refresh_theme(profile)
        if hasattr(self, "stat_duplicates"):
            self.stat_duplicates.refresh_theme(profile)
        if hasattr(self, "activity_list_layout"):
            for i in range(self.activity_list_layout.count()):
                item = self.activity_list_layout.itemAt(i)
                widget = item.widget() if item is not None else None
                refresh_theme = getattr(widget, "refresh_theme", None)
                if callable(refresh_theme):
                    refresh_theme(profile)
