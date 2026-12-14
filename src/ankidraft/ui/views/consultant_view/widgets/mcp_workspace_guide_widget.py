"""Sous-onglet adaptatif de pilotage du workspace agentique (drift, synchronisation, amorçage).

Affiche l'état de conformité du workspace mémorisé, propose une matrice de conformité
interactive et un inspecteur contextuel, et déclenche les actions d'audit /
resynchronisation / amorçage via WorkspaceSyncService.
"""

from __future__ import annotations

import difflib
import json
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ankidraft.services.ai.workspace_file_controller import WorkspaceFileController
from ankidraft.services.ai.workspace_sync_service import (
    WORKSPACE_PATH_SETTINGS_KEY,
    DriftCategory,
    DriftItem,
    DriftSeverity,
    WorkspaceDriftReport,
    WorkspaceSyncService,
)
from ankidraft.ui.components.badges import StatusBadge
from ankidraft.ui.components.buttons import PrimaryButton, SecondaryButton, apply_compact_style
from ankidraft.ui.theme import DesignTokens
from ankidraft.ui.widgets.toast import show_toast
from ankidraft.utils.environment import get_app_qsettings
from ankidraft.utils.i18n import tr
from ankidraft.utils.icon_loader import load_phosphor_icon

logger = logging.getLogger(__name__)

_SETTINGS_KEY = WORKSPACE_PATH_SETTINGS_KEY
_DEFAULT_WORKSPACE = Path.home() / "ankidraft_agentique"

_MATRIX_ROWS: list[tuple[str, str, DriftCategory, str | None]] = [
    ("Structure", "ph.table", DriftCategory.STRUCTURE, "AGENT.md"),
    ("Profil actif", "ph.info", DriftCategory.ACTIVE_PROFILE, ".agents/active-profile.md"),
    ("Catalogue FastMCP", "ph.magnifying-glass", DriftCategory.MCP_CATALOG, ".agents/mcp-catalog.md"),
    ("Conventions", "ph.layout", DriftCategory.CORE_SYSTEM, ".agents/rules/ankidraft-conventions.md"),
    ("Compétences", "ph.robot", DriftCategory.SKILLS, None),
    ("Éléments utilisateur protégés", "ph.folder", DriftCategory.USER_CONTEXT, None),
]

_SEVERITY_VARIANT: dict[DriftSeverity, tuple[str, str]] = {
    DriftSeverity.OK: ("success", "Conforme"),
    DriftSeverity.PROTECTED: ("neutral", "Sanctuarisé"),
    DriftSeverity.OUTDATED: ("warning", "Obsolète"),
    DriftSeverity.DESYNC: ("warning", "Désynchronisé"),
    DriftSeverity.CUSTOMIZED: ("warning", "Personnalisé"),
    DriftSeverity.CRITICAL: ("danger", "Critique"),
}

_STATE_SIZES: dict[str, list[int]] = {
    "not_initialized": [650, 350],
    "drift_detected": [500, 500],
    "synchronized": [450, 550],
}

_SEVERITY_RANK: dict[DriftSeverity, int] = {
    DriftSeverity.OK: 0,
    DriftSeverity.PROTECTED: 1,
    DriftSeverity.CUSTOMIZED: 2,
    DriftSeverity.OUTDATED: 3,
    DriftSeverity.DESYNC: 4,
    DriftSeverity.CRITICAL: 5,
}


class MCPWorkspaceGuideWidget(QWidget):
    """Composant sous-onglet adaptatif de pilotage du workspace agentique MCP."""

    def __init__(
        self,
        parent: QWidget | None = None,
        service: WorkspaceSyncService | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MCPWorkspaceGuideWidget")

        self._service = service or WorkspaceSyncService()
        self._settings = get_app_qsettings()
        self._last_layout_state: str | None = None
        self._current_report: WorkspaceDriftReport | None = None
        self._file_controller: WorkspaceFileController | None = None
        self._external_reference_dirs: list[Path] = []
        self._open_file_path: str | None = None
        self._open_file_hash: str | None = None
        self._loaded_file_text = ""

        self._setup_ui()
        self._restore_workspace_path()
        self._refresh_ui_state(None)
        self.reload_personas()

    @property
    def current_report(self) -> WorkspaceDriftReport | None:
        """Retourne le dernier rapport d'audit du workspace."""
        return self._current_report

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(*DesignTokens.DESIGN_SYSTEM_MARGES["mcp_root"])
        root_layout.setSpacing(DesignTokens.DESIGN_SYSTEM_SPACING["mcp_root"])

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setObjectName("mcp_workspace_splitter")
        self.splitter.setChildrenCollapsible(False)

        # ═══════════════════════════════════════════════════════════════════════
        # PANNEAU GAUCHE : état global, chemin, matrice et actions
        # ═══════════════════════════════════════════════════════════════════════
        self.left_container = QWidget(self.splitter)
        left_layout = QVBoxLayout(self.left_container)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(DesignTokens.DESIGN_SYSTEM_SPACING["row_controls"])

        self.card_state = QFrame(self.left_container)
        self.card_state.setObjectName("mcp_card_state")
        state_layout = QVBoxLayout(self.card_state)
        state_layout.setContentsMargins(16, 14, 16, 16)
        state_layout.setSpacing(10)

        header_state = QHBoxLayout()
        header_state.setSpacing(8)
        lbl_state_icon = QLabel(self.card_state)
        lbl_state_icon.setPixmap(load_phosphor_icon("ph.layout", color=DesignTokens.ACCENT_PRIMARY).pixmap(20, 20))
        header_state.addWidget(lbl_state_icon)

        lbl_state_title = QLabel(self.tr("Espace de travail agentique"), self.card_state)
        lbl_state_title.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; font-size: 14px; font-weight: 700; border: none; background: transparent;")
        header_state.addWidget(lbl_state_title)
        header_state.addStretch()
        state_layout.addLayout(header_state)

        hero_row = QHBoxLayout()
        hero_row.setSpacing(10)
        lbl_hero_tag = QLabel(self.tr("État global :"), self.card_state)
        lbl_hero_tag.setStyleSheet(f"color: {DesignTokens.TEXT_SECONDARY}; font-size: 12px; border: none; background: transparent;")
        hero_row.addWidget(lbl_hero_tag)

        self.hero_badge = StatusBadge(self.tr("Non Initialisé"), "ph.x-circle", variant="danger")
        self.hero_badge.setObjectName("mcp_hero_badge")
        hero_row.addWidget(self.hero_badge)

        self.lbl_drift_count = QLabel(self.tr("—"), self.card_state)
        self.lbl_drift_count.setStyleSheet(f"color: {DesignTokens.TEXT_MUTED}; font-size: 11px; border: none; background: transparent;")
        hero_row.addWidget(self.lbl_drift_count)
        hero_row.addStretch()
        state_layout.addLayout(hero_row)

        lbl_path = QLabel(self.tr("Répertoire de travail :"), self.card_state)
        lbl_path.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; font-size: 12px; font-weight: 600; border: none; background: transparent;")
        state_layout.addWidget(lbl_path)

        path_row = QHBoxLayout()
        path_row.setSpacing(6)

        self.edit_workspace_path = QLineEdit(self.card_state)
        self.edit_workspace_path.setObjectName("mcp_edit_workspace_path")
        self.edit_workspace_path.setPlaceholderText(self.tr("ex: ~/mon-projet ou /chemin/vers/workspace"))
        self.edit_workspace_path.setStyleSheet(
            f"background-color: {DesignTokens.BG_INPUT}; color: {DesignTokens.TEXT_PRIMARY}; border: 1px solid {DesignTokens.BORDER_COLOR}; border-radius: 6px; padding: 6px 10px; font-size: 12px;"
        )
        self.edit_workspace_path.editingFinished.connect(self._on_path_edited)
        path_row.addWidget(self.edit_workspace_path, 1)

        self.btn_browse = SecondaryButton(self.tr("Parcourir..."), parent=self.card_state)
        self.btn_browse.setObjectName("mcp_btn_browse_workspace")
        self.btn_browse.setIcon(load_phosphor_icon("ph.folder-open", color=DesignTokens.TEXT_PRIMARY))
        apply_compact_style(self.btn_browse, height=30)
        self.btn_browse.clicked.connect(self._on_browse_workspace)
        path_row.addWidget(self.btn_browse)
        state_layout.addLayout(path_row)

        lbl_tree = QLabel(self.tr("Fichiers du workspace"), self.card_state)
        state_layout.addWidget(lbl_tree)
        self.workspace_tree = QTreeWidget(self.card_state)
        self.workspace_tree.setObjectName("mcp_workspace_file_tree")
        self.workspace_tree.setHeaderHidden(True)
        self.workspace_tree.itemActivated.connect(self._on_workspace_file_activated)
        state_layout.addWidget(self.workspace_tree, 1)

        lbl_matrix = QLabel(self.tr("Matrice de conformité"), self.card_state)
        lbl_matrix.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; font-size: 12px; font-weight: 600; border: none; background: transparent;")
        state_layout.addWidget(lbl_matrix)

        self.matrix = QTableWidget(self.card_state)
        self.matrix.setObjectName("mcp_matrix")
        self.matrix.setColumnCount(3)
        self.matrix.setHorizontalHeaderLabels([self.tr("Composant"), self.tr("Statut"), self.tr("Détail")])
        self.matrix.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.matrix.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.matrix.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.matrix.verticalHeader().hide()
        self.matrix.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.matrix.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.matrix.setShowGrid(False)
        self.matrix.setStyleSheet(f"QTableWidget#mcp_matrix {{ background-color: {DesignTokens.BG_INPUT}; border: 1px solid {DesignTokens.BORDER_COLOR}; border-radius: 6px; }}")
        self.matrix.itemSelectionChanged.connect(self._on_matrix_selection)
        state_layout.addWidget(self.matrix, 1)

        btn_action_row = QHBoxLayout()
        btn_action_row.setSpacing(8)

        self.btn_verify_drift = PrimaryButton(self.tr("Vérifier le drift"), parent=self.card_state)
        self.btn_verify_drift.setObjectName("mcp_btn_verify_drift")
        self.btn_verify_drift.setIcon(load_phosphor_icon("ph.magnifying-glass", color=DesignTokens.TEXT_PRIMARY))
        apply_compact_style(self.btn_verify_drift, height=36)
        self.btn_verify_drift.clicked.connect(self._on_verify_drift)
        btn_action_row.addWidget(self.btn_verify_drift)

        self.btn_sync_workspace = SecondaryButton(self.tr("Resynchroniser"), parent=self.card_state)
        self.btn_sync_workspace.setObjectName("mcp_btn_sync_workspace")
        self.btn_sync_workspace.setIcon(load_phosphor_icon("ph.arrows-clockwise", color=DesignTokens.TEXT_PRIMARY))
        apply_compact_style(self.btn_sync_workspace, height=36)
        self.btn_sync_workspace.clicked.connect(self._on_sync_workspace)
        btn_action_row.addWidget(self.btn_sync_workspace)

        self.btn_init_workspace = SecondaryButton(self.tr("Amorcer le workspace"), parent=self.card_state)
        self.btn_init_workspace.setObjectName("mcp_btn_init_workspace")
        self.btn_init_workspace.setIcon(load_phosphor_icon("ph.sparkle", color=DesignTokens.TEXT_PRIMARY))
        apply_compact_style(self.btn_init_workspace, height=36)
        self.btn_init_workspace.clicked.connect(self._on_init_workspace)
        btn_action_row.addWidget(self.btn_init_workspace)

        btn_action_row.addStretch()
        state_layout.addLayout(btn_action_row)

        left_layout.addWidget(self.card_state, 1)
        self.splitter.addWidget(self.left_container)

        # ═══════════════════════════════════════════════════════════════════════
        # PANNEAU DROIT : inspecteur contextuel (explication / diff / markdown)
        # ═══════════════════════════════════════════════════════════════════════
        self.card_inspector = QFrame(self.splitter)
        self.card_inspector.setObjectName("mcp_card_inspector")
        inspector_layout = QVBoxLayout(self.card_inspector)
        inspector_layout.setContentsMargins(16, 14, 16, 16)
        inspector_layout.setSpacing(10)

        header_inspector = QHBoxLayout()
        header_inspector.setSpacing(8)
        lbl_inspector_icon = QLabel(self.card_inspector)
        lbl_inspector_icon.setPixmap(load_phosphor_icon("ph.info", color=DesignTokens.ACCENT_PRIMARY).pixmap(20, 20))
        header_inspector.addWidget(lbl_inspector_icon)

        lbl_inspector_title = QLabel(self.tr("Inspecteur contextuel"), self.card_inspector)
        lbl_inspector_title.setStyleSheet(f"color: {DesignTokens.TEXT_PRIMARY}; font-size: 14px; font-weight: 700; border: none; background: transparent;")
        header_inspector.addWidget(lbl_inspector_title)
        header_inspector.addStretch()
        inspector_layout.addLayout(header_inspector)

        self.lbl_inspector_target = QLabel(self.tr("Sélectionnez un composant dans la matrice."), self.card_inspector)
        self.lbl_inspector_target.setWordWrap(True)
        self.lbl_inspector_target.setStyleSheet(f"color: {DesignTokens.TEXT_SECONDARY}; font-size: 11.5px; border: none; background: transparent;")
        inspector_layout.addWidget(self.lbl_inspector_target)

        view_row = QHBoxLayout()
        view_row.setSpacing(6)

        self.btn_view_explanation = SecondaryButton(self.tr("Explication"), parent=self.card_inspector)
        self.btn_view_explanation.setObjectName("mcp_btn_view_explanation")
        apply_compact_style(self.btn_view_explanation, height=28)
        self.btn_view_explanation.clicked.connect(lambda: self._set_inspector_page(0))
        view_row.addWidget(self.btn_view_explanation)

        self.btn_view_diff = SecondaryButton(self.tr("Diff"), parent=self.card_inspector)
        self.btn_view_diff.setObjectName("mcp_btn_view_diff")
        apply_compact_style(self.btn_view_diff, height=28)
        self.btn_view_diff.clicked.connect(lambda: self._set_inspector_page(1))
        view_row.addWidget(self.btn_view_diff)

        self.btn_view_markdown = SecondaryButton(self.tr("Aperçu Markdown"), parent=self.card_inspector)
        self.btn_view_markdown.setObjectName("mcp_btn_view_markdown")
        apply_compact_style(self.btn_view_markdown, height=28)
        self.btn_view_markdown.clicked.connect(lambda: self._set_inspector_page(2))
        view_row.addWidget(self.btn_view_markdown)

        view_row.addStretch()
        inspector_layout.addLayout(view_row)

        self.inspector_pages = QStackedWidget(self.card_inspector)
        self.inspector_pages.setObjectName("mcp_inspector_pages")

        self.page_explanation = QTextBrowser(self.card_inspector)
        self.page_explanation.setObjectName("mcp_page_explanation")
        self.page_explanation.setOpenExternalLinks(False)
        self.page_explanation.setStyleSheet(
            f"QTextBrowser#mcp_page_explanation {{ background-color: {DesignTokens.BG_INPUT}; "
            f"color: {DesignTokens.TEXT_PRIMARY}; border: 1px solid {DesignTokens.BORDER_COLOR}; "
            f"border-radius: 6px; padding: 14px; font-size: 12.5px; }}"
        )
        self.inspector_pages.addWidget(self.page_explanation)

        self.page_diff = QTextBrowser(self.card_inspector)
        self.page_diff.setObjectName("mcp_page_diff")
        self.page_diff.setOpenExternalLinks(False)
        self.page_diff.setStyleSheet(
            f"QTextBrowser#mcp_page_diff {{ background-color: {DesignTokens.BG_INPUT}; "
            f"color: {DesignTokens.TEXT_PRIMARY}; border: 1px solid {DesignTokens.BORDER_COLOR}; "
            f"border-radius: 6px; padding: 14px; font-family: {DesignTokens.FONT_CODE}; font-size: 12px; }}"
        )
        self.inspector_pages.addWidget(self.page_diff)

        self.page_markdown = QTextBrowser(self.card_inspector)
        self.page_markdown.setObjectName("mcp_page_markdown")
        self.page_markdown.setOpenExternalLinks(True)
        self.page_markdown.setStyleSheet(
            f"QTextBrowser#mcp_page_markdown {{ background-color: {DesignTokens.BG_INPUT}; "
            f"color: {DesignTokens.TEXT_PRIMARY}; border: 1px solid {DesignTokens.BORDER_COLOR}; "
            f"border-radius: 6px; padding: 14px; font-size: 12.5px; }}"
        )
        self.inspector_pages.addWidget(self.page_markdown)

        self.page_file_preview = QTextBrowser(self.card_inspector)
        self.page_file_preview.setObjectName("mcp_workspace_file_preview")
        self.page_file_preview.setOpenExternalLinks(False)
        self.page_file_preview.setOpenLinks(False)
        self.inspector_pages.addWidget(self.page_file_preview)
        self.page_file_editor = QPlainTextEdit(self.card_inspector)
        self.page_file_editor.setObjectName("mcp_workspace_file_editor")
        self.page_file_editor.setReadOnly(True)
        self.inspector_pages.addWidget(self.page_file_editor)

        self.btn_note_type_references = SecondaryButton(self.tr("Références des types"), parent=self.card_inspector)
        self.btn_note_type_references.setToolTip(self.tr("Afficher et compléter les fiches de référence des types de notes du profil actif."))
        self.btn_note_type_references.clicked.connect(self._show_note_type_references)

        inspector_layout.addWidget(self.inspector_pages, 1)
        file_actions = QHBoxLayout()
        self.lbl_file_state = QLabel(self.tr("Sélectionnez un fichier Markdown."), self.card_inspector)
        self.lbl_file_state.setWordWrap(True)
        file_actions.addWidget(self.lbl_file_state, 1)
        self.btn_file_preview = SecondaryButton(self.tr("Aperçu"), parent=self.card_inspector)
        self.btn_file_preview.clicked.connect(lambda: self._set_inspector_page(3))
        file_actions.addWidget(self.btn_file_preview)
        self.btn_file_edit = SecondaryButton(self.tr("Modifier"), parent=self.card_inspector)
        self.btn_file_edit.clicked.connect(self._enable_file_editing)
        file_actions.addWidget(self.btn_file_edit)
        self.btn_file_save = PrimaryButton(self.tr("Enregistrer"), parent=self.card_inspector)
        self.btn_file_save.clicked.connect(self._save_open_file)
        self.btn_file_save.setEnabled(False)
        file_actions.addWidget(self.btn_file_save)
        file_actions.addWidget(self.btn_note_type_references)
        inspector_layout.addLayout(file_actions)

        self.splitter.addWidget(self.card_inspector)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)

        root_layout.addWidget(self.splitter, 1)
        self.refresh_theme(None)

    # ── Persistance du chemin de workspace (QSettings) ──────────────────────

    def _on_path_edited(self) -> None:
        path = self._workspace_path()
        if self._file_controller is not None:
            try:
                if Path(path).expanduser().resolve() == self._file_controller.root:
                    return
            except OSError:
                pass
        if not path or not self._confirm_file_transition(self.tr("changer de workspace")):
            if self._file_controller is not None:
                self.edit_workspace_path.setText(str(self._file_controller.root))
            return
        self._save_workspace_path(path)
        self._load_workspace_tree()
        self._open_file_path = None
        self._open_file_hash = None
        self._loaded_file_text = ""
        self.page_file_editor.clear()
        self.page_file_preview.clear()
        self.page_file_editor.setReadOnly(True)
        self.btn_file_edit.setEnabled(False)
        self.btn_file_save.setEnabled(False)
        self.lbl_file_state.setText(self.tr("Sélectionnez un fichier Markdown."))

    def _workspace_path(self) -> str:
        return self.edit_workspace_path.text().strip()

    def _save_workspace_path(self, path: str) -> None:
        self._settings.setValue(_SETTINGS_KEY, path)

    def _restore_workspace_path(self) -> None:
        value = self._settings.value(_SETTINGS_KEY)
        candidate: Path | None = Path(str(value)) if value is not None and str(value) else None
        if candidate is not None and candidate.exists() and candidate.resolve() != Path.home().resolve():
            self.edit_workspace_path.setText(str(candidate))
            return
        self.edit_workspace_path.setText(str(_DEFAULT_WORKSPACE))

    # ── Actions ─────────────────────────────────────────────────────────────

    def _on_browse_workspace(self) -> None:
        current_text = self._workspace_path()
        start_dir = current_text if current_text and Path(current_text).exists() else str(Path.home())
        selected = QFileDialog.getExistingDirectory(
            self,
            self.tr("Sélectionner le répertoire cible du workspace"),
            start_dir,
        )
        if selected:
            self.edit_workspace_path.setText(selected)
            self._on_path_edited()

    def _run_service_action(self, action: Any) -> WorkspaceDriftReport | None:
        path = self._workspace_path()
        if not path:
            show_toast(self, self.tr("Renseignez un répertoire de workspace."), level="warning")
            return None
        self._save_workspace_path(path)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        report: WorkspaceDriftReport | None = None
        try:
            try:
                report = action(path)
            except ValueError as exc:
                show_toast(self, str(exc), level="error")
                return None
        finally:
            QApplication.restoreOverrideCursor()
        if report is None:
            return None
        return report

    def _on_verify_drift(self) -> None:
        report = self._run_service_action(self._service.audit_workspace)
        if report is None:
            return
        self._refresh_ui_state(report)
        if not report.is_initialized:
            show_toast(self, self.tr("Workspace non initialisé dans ce répertoire."), level="warning")
        elif report.drift_count > 0:
            show_toast(self, tr("Audit terminé : %1 écart(s) détecté(s).", report.drift_count), level="warning")
        else:
            show_toast(self, self.tr("Audit terminé : workspace conforme et synchronisé."), level="success")

    def _on_sync_workspace(self) -> None:
        report = self._run_service_action(self._service.sync_workspace)
        if report is None:
            return
        self._refresh_ui_state(report)
        if report.drift_count == 0 and report.is_initialized:
            show_toast(self, self.tr("Resynchronisation terminée : workspace conforme."), level="success")
        else:
            show_toast(self, tr("Resynchronisation terminée : %1 écart(s) restant(s).", report.drift_count), level="warning")

    def _on_init_workspace(self) -> None:
        report = self._run_service_action(self._service.initialize_workspace)
        if report is None:
            return

        if not report.is_initialized:
            reason = report.items[0].message if report.items else self.tr("Impossible d'amorcer ce répertoire.")
            if report.reason_code == "workspace_not_empty":
                reply = QMessageBox.question(
                    self,
                    self.tr("Répertoire non vide"),
                    tr(
                        "Le répertoire « %1 » contient déjà des fichiers sans signature AnkiDraft.\n\n"
                        "Voulez-vous y déployer l'arborescence du workspace agentique (AGENT.md, .agents/, guides) ? "
                        "Vos fichiers personnels existants seront conservés.",
                        self._workspace_path(),
                    ),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    report = self._run_service_action(lambda p: self._service.initialize_workspace(p, force=True))
                    if report is None:
                        return
                else:
                    self._refresh_ui_state(report)
                    show_toast(self, self.tr("Amorçage annulé : le répertoire sélectionné n'est pas vide."), level="warning")
                    return
            else:
                self._refresh_ui_state(report)
                show_toast(self, reason, level="error")
                return

        self._refresh_ui_state(report)
        if report.is_initialized and report.drift_count == 0:
            show_toast(self, self.tr("Workspace agentique amorcé avec succès."), level="success")
        elif report.is_initialized:
            show_toast(self, tr("Workspace amorcé : %1 écart(s)", report.drift_count), level="info")
        else:
            reason = report.items[0].message if report.items else self.tr("Échec de l'amorçage du workspace.")
            show_toast(self, reason, level="error")

    # ── Rafraîchissement de l'UI à partir d'un rapport ──────────────────────

    def _refresh_ui_state(self, report: WorkspaceDriftReport | None) -> None:
        self._current_report = report
        self._load_workspace_tree()
        state = self._state_for_report(report)
        self._update_adaptive_layout(state)

        if report is not None:
            label, icon_name, variant = self._hero_for_status(report.overall_status)
            self.hero_badge.set_status(label, icon_name, variant)
            if report.drift_count > 0:
                self.lbl_drift_count.setText(tr("%1 écart(s)", report.drift_count))
            else:
                self.lbl_drift_count.setText(self.tr("Aucun écart"))
        else:
            self.hero_badge.set_status(self.tr("Non Initialisé"), "ph.x-circle", variant="danger")
            self.lbl_drift_count.setText(self.tr("—"))

        self._refresh_matrix(report)
        self._clear_inspector()

    def _state_for_report(self, report: WorkspaceDriftReport | None) -> str:
        if report is None or not report.is_initialized:
            return "not_initialized"
        if report.drift_count > 0:
            return "drift_detected"
        return "synchronized"

    def _hero_for_status(self, overall_status: DriftSeverity) -> tuple[str, str, str]:
        if overall_status == DriftSeverity.OK:
            return (self.tr("Synchronisé"), "ph.check-circle", "success")
        if overall_status == DriftSeverity.CRITICAL:
            return (self.tr("Non Initialisé"), "ph.x-circle", "danger")
        if overall_status in (DriftSeverity.DESYNC, DriftSeverity.OUTDATED, DriftSeverity.CUSTOMIZED):
            return (self.tr("Dérive Détectée"), "ph.warning-circle", "warning")
        return (self.tr("Erreur"), "ph.info", "neutral")

    def _update_adaptive_layout(self, new_state: str) -> None:
        if new_state == self._last_layout_state:
            return
        self._last_layout_state = new_state
        self.splitter.setSizes(_STATE_SIZES[new_state])

    def _refresh_matrix(self, report: WorkspaceDriftReport | None) -> None:
        self.matrix.setRowCount(0)
        items_by_path = {item.relative_path: item for item in report.items} if report else {}
        for row_index, (label, _icon_name, category, _target) in enumerate(_MATRIX_ROWS):
            self.matrix.insertRow(row_index)
            comp_item = QTableWidgetItem(self.tr(label))
            comp_item.setData(Qt.ItemDataRole.UserRole, row_index)
            self.matrix.setItem(row_index, 0, comp_item)

            status_text, variant, detail = self._resolve_row(report, category, items_by_path)
            badge = StatusBadge(status_text, _icon_name, variant)
            self.matrix.setCellWidget(row_index, 1, badge)

            detail_item = QTableWidgetItem(detail)
            self.matrix.setItem(row_index, 2, detail_item)

    def _resolve_row(
        self,
        report: WorkspaceDriftReport | None,
        category: DriftCategory,
        items_by_path: dict[str, DriftItem],
    ) -> tuple[str, str, str]:
        if report is None or not report.is_initialized:
            return (self.tr("Non initialisé"), "danger", self.tr("Workspace non initialisé"))

        if category == DriftCategory.STRUCTURE:
            return (self.tr("Conforme"), "success", self.tr("Fichiers maîtres présents"))

        if category == DriftCategory.ACTIVE_PROFILE:
            detected = report.detected_profile_name
            active = report.active_profile_name
            if not detected:
                return (self.tr("Non détecté"), "warning", self.tr("active-profile.md absent"))
            if detected == active:
                return (self.tr("Aligné"), "success", detected or "")
            return (self.tr("Dérive"), "warning", tr("%1 ≠ %2", detected, active))

        if category == DriftCategory.MCP_CATALOG:
            item = items_by_path.get(".agents/mcp-catalog.md")
            return self._item_status(item) if item else (self.tr("Absent"), "danger", self.tr(".agents/mcp-catalog.md manquant"))

        if category == DriftCategory.CORE_SYSTEM:
            item = items_by_path.get(".agents/rules/ankidraft-conventions.md") or items_by_path.get(".agents/rules/ankiforge-conventions.md")
            return self._item_status(item) if item else (self.tr("Absent"), "danger", self.tr("Conventions manquantes"))

        if category == DriftCategory.SKILLS:
            skill_items = [item for item in report.items if item.category == DriftCategory.SKILLS]
            if not skill_items:
                return (self.tr("Aucune"), "neutral", self.tr("Aucune compétence référencée"))
            worst = max(skill_items, key=lambda item: _SEVERITY_RANK[item.severity])
            return self._item_status(worst)

        if category == DriftCategory.USER_CONTEXT:
            protected = [item for item in report.items if item.is_user_protected]
            if protected:
                return (self.tr("Sanctuarisé"), "neutral", tr("%1 élément(s) protégé(s)", len(protected)))
            return (self.tr("Aucun"), "neutral", self.tr("Aucun dossier utilisateur détecté"))

        return (self.tr("—"), "neutral", "")

    def _item_status(self, item: DriftItem) -> tuple[str, str, str]:
        variant, label = _SEVERITY_VARIANT[item.severity]
        return (self.tr(label), variant, item.message)

    def is_dirty(self) -> bool:
        """Expose le brouillon à la garde de changement de profil de MainWindow."""
        return self._open_file_path is not None and not self.page_file_editor.isReadOnly() and self._file_is_modified()

    def _file_is_modified(self) -> bool:
        return self._open_file_path is not None and self.page_file_editor.toPlainText() != self._loaded_file_text

    def _load_workspace_tree(self) -> None:
        self.workspace_tree.clear()
        self._file_controller = None
        try:
            controller = WorkspaceFileController(self._workspace_path())
            self._file_controller = controller
            nodes: dict[str, QTreeWidgetItem] = {}
            for relative_path, is_link in controller.list_files():
                parts = relative_path.split("/")
                parent: QTreeWidgetItem | None = None
                for index, part in enumerate(parts):
                    key = "/".join(parts[: index + 1])
                    node = nodes.get(key)
                    if node is None:
                        label = part + (self.tr(" (lien protégé)") if is_link and index == len(parts) - 1 else "")
                        node = QTreeWidgetItem([label])
                        node.setData(0, Qt.ItemDataRole.UserRole, key if index == len(parts) - 1 else "")
                        if parent is None:
                            self.workspace_tree.addTopLevelItem(node)
                        else:
                            parent.addChild(node)
                        nodes[key] = node
                    parent = node
            self.workspace_tree.expandToDepth(1)
        except (OSError, ValueError) as exc:
            self.lbl_file_state.setText(str(exc))

    def _on_workspace_file_activated(self, item: QTreeWidgetItem, _column: int) -> None:
        relative_path = item.data(0, Qt.ItemDataRole.UserRole)
        if relative_path:
            self.open_workspace_file(relative_path)

    def open_workspace_file(self, relative_path: str) -> bool:
        """Ouvre une fiche dans l'inspecteur partagé (point d'entrée pour les références)."""
        if self._open_file_path == relative_path and self._file_controller is not None:
            self._set_inspector_page(3)
            return True
        if not self._confirm_file_transition(self.tr("ouvrir un autre fichier")):
            return False
        controller = self._file_controller
        if controller is None:
            return False
        try:
            content, digest = controller.read(relative_path)
            editable = controller.is_editable(relative_path)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            self.lbl_file_state.setText(str(exc))
            return False
        self._open_file_path = relative_path
        self._open_file_hash = digest
        self._loaded_file_text = content
        self.page_file_editor.setPlainText(content)
        self.page_file_editor.setReadOnly(True)
        self.page_file_preview.setMarkdown(content)
        self.btn_file_edit.setEnabled(editable)
        self.btn_file_save.setEnabled(False)
        self.lbl_file_state.setText(relative_path if editable else self.tr("Fichier technique ou lien : lecture seule."))
        self.lbl_inspector_target.setText(relative_path)
        self._set_inspector_page(3)
        return True

    def _show_note_type_references(self) -> None:
        """Affiche l'inventaire du profil actif et permet de prévisualiser puis compléter."""
        from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QVBoxLayout

        controller = self._file_controller
        if controller is None:
            self.lbl_file_state.setText(self.tr("Sélectionnez un workspace valide."))
            return
        try:
            entries = controller.inspect_note_type_references(external_directories=tuple(self._external_reference_dirs))
        except (OSError, ValueError) as exc:
            self.lbl_file_state.setText(str(exc))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("Références des types de notes"))
        dialog.resize(760, 420)
        layout = QVBoxLayout(dialog)
        table = QTableWidget(len(entries), 4, dialog)
        table.setHorizontalHeaderLabels([self.tr("Type de note"), self.tr("ID local"), self.tr("État"), self.tr("Fiche / candidats")])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        def populate_table() -> None:
            nonlocal entries
            entries = controller.inspect_note_type_references(external_directories=tuple(self._external_reference_dirs))
            table.setRowCount(len(entries))
            for row, entry in enumerate(entries):
                table.setItem(row, 0, QTableWidgetItem(entry.note_type.name))
                table.setItem(row, 1, QTableWidgetItem(str(entry.note_type.id)))
                table.setItem(row, 2, QTableWidgetItem(entry.status))
                detail = entry.relative_path or ", ".join(entry.candidates)
                table.setItem(row, 3, QTableWidgetItem(detail))
                candidate = entry.candidates[0] if len(entry.candidates) == 1 else ""
                item = table.item(row, 0)
                if item is not None:
                    item.setData(Qt.ItemDataRole.UserRole, entry.relative_path or candidate)

        populate_table()
        table.resizeColumnsToContents()
        layout.addWidget(table)
        buttons = QDialogButtonBox(dialog)
        preview = buttons.addButton(self.tr("Ouvrir la fiche"), QDialogButtonBox.ButtonRole.ActionRole)
        complete = buttons.addButton(self.tr("Prévisualiser / compléter"), QDialogButtonBox.ButtonRole.AcceptRole)
        browse = buttons.addButton(self.tr("Ajouter un dossier externe"), QDialogButtonBox.ButtonRole.ActionRole)
        repair = buttons.addButton(self.tr("Réparer le lien cassé"), QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(QDialogButtonBox.StandardButton.Close)
        layout.addWidget(buttons)

        def open_selected() -> None:
            selected = table.selectedItems()
            path = selected[0].data(Qt.ItemDataRole.UserRole) if selected else ""
            if path:
                if Path(str(path)).is_absolute():
                    preview_external(str(path))
                else:
                    self.open_workspace_file(str(path))

        def preview_external(path: str) -> bool:
            try:
                external_text = controller.read_external_candidate(path, tuple(self._external_reference_dirs))
            except (OSError, ValueError, UnicodeDecodeError) as exc:
                QMessageBox.warning(dialog, self.tr("Fiche externe indisponible"), str(exc))
                return False
            preview_dialog = QDialog(dialog)
            preview_dialog.setWindowTitle(self.tr("Aperçu externe en lecture seule"))
            preview_layout = QVBoxLayout(preview_dialog)
            preview_text = QTextBrowser(preview_dialog)
            preview_text.setOpenLinks(False)
            preview_text.setOpenExternalLinks(False)
            preview_text.setMarkdown(external_text)
            preview_layout.addWidget(preview_text)
            preview_dialog.resize(700, 500)
            preview_dialog.exec()
            return True

        def choose_external() -> None:
            # Le dossier externe est explicitement sélectionné et parcouru en lecture seule.
            external = QFileDialog.getExistingDirectory(dialog, self.tr("Choisir un dossier de références externe"), str(Path.home()))
            if external:
                external_path = Path(external).resolve()
                if external_path not in self._external_reference_dirs:
                    self._external_reference_dirs.append(external_path)
                populate_table()
                self.lbl_file_state.setText(tr("Dossier externe analysé en lecture seule : %1", external))

        def complete_references() -> None:
            confirmed: dict[int, str] = {}
            for entry in entries:
                if entry.status not in {"à confirmer", "lien cassé"}:
                    continue
                if entry.candidates:
                    from PySide6.QtWidgets import QInputDialog

                    choice, accepted = QInputDialog.getItem(
                        dialog,
                        self.tr("Confirmer la fiche"),
                        entry.note_type.name,
                        list(entry.candidates),
                        0,
                        False,
                    )
                    if accepted:
                        confirmed[entry.note_type.id] = choice
                        if Path(choice).is_absolute() and not preview_external(choice):
                            return
            preview_lines = [f"{entry.note_type.name} : {entry.status}" for entry in entries]
            confirmation_text = "\n".join(preview_lines) + "\n\n" + self.tr("Créer les squelettes manquants, copier les fiches externes choisies et enregistrer les associations ?")
            answer = QMessageBox.question(
                dialog,
                self.tr("Prévisualisation"),
                confirmation_text,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                controller.complete_note_type_references(
                    confirmed=confirmed,
                    external_directories=tuple(self._external_reference_dirs),
                )
                self._load_workspace_tree()
                dialog.accept()
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                QMessageBox.warning(dialog, self.tr("Références non complétées"), str(exc))

        def repair_selected() -> None:
            row = table.currentRow()
            if row < 0 or row >= len(entries) or entries[row].status != "lien cassé":
                QMessageBox.information(dialog, self.tr("Réparation explicite"), self.tr("Sélectionnez une ligne dont le lien est cassé."))
                return
            entry = entries[row]
            if not entry.candidates:
                QMessageBox.information(dialog, self.tr("Aucun candidat"), self.tr("Aucune fiche correspondante n'a été trouvée dans les dossiers sélectionnés."))
                return
            from PySide6.QtWidgets import QInputDialog

            choice, accepted = QInputDialog.getItem(
                dialog,
                self.tr("Choisir la fiche de remplacement"),
                entry.note_type.name,
                list(entry.candidates),
                0,
                False,
            )
            if not accepted:
                return
            answer = QMessageBox.question(
                dialog,
                self.tr("Confirmer la réparation"),
                self.tr("Remplacer explicitement le lien cassé par la fiche sélectionnée ?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                controller.repair_note_type_reference(
                    entry.note_type.id,
                    choice,
                    external_directories=tuple(self._external_reference_dirs),
                )
                self._load_workspace_tree()
                dialog.accept()
            except (OSError, ValueError) as exc:
                QMessageBox.warning(dialog, self.tr("Lien non réparé"), str(exc))

        preview.clicked.connect(open_selected)
        browse.clicked.connect(choose_external)
        complete.clicked.connect(complete_references)
        repair.clicked.connect(repair_selected)
        dialog.exec()

    def _enable_file_editing(self) -> None:
        if self._file_controller is None or self._open_file_path is None:
            return
        try:
            editable = self._file_controller.is_editable(self._open_file_path)
        except (OSError, ValueError):
            editable = False
        self.page_file_editor.setReadOnly(not editable)
        self.btn_file_save.setEnabled(editable)
        if editable:
            self._set_inspector_page(4)

    def _confirm_file_transition(self, action: str) -> bool:
        if not self.is_dirty():
            return True
        answer = QMessageBox.question(
            self,
            self.tr("Brouillon non enregistré"),
            tr("Enregistrer le brouillon avant de %1 ?", action),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            return self._save_open_file()
        self.page_file_editor.setReadOnly(True)
        return True

    def _save_open_file(self) -> bool:
        if self._file_controller is None or self._open_file_path is None or self._open_file_hash is None:
            return False
        try:
            text = self.page_file_editor.toPlainText()
            digest = self._file_controller.save(self._open_file_path, text, self._open_file_hash)
        except FileExistsError:
            answer = QMessageBox.question(
                self,
                self.tr("Conflit de modification"),
                self.tr("Le fichier a changé sur disque. Le recharger ? Votre brouillon restera disponible si vous annulez."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                content, current_hash = self._file_controller.read(self._open_file_path)
                self._open_file_hash = current_hash
                self._loaded_file_text = content
                self.page_file_editor.setPlainText(content)
                self.page_file_preview.setMarkdown(content)
                self.page_file_editor.setReadOnly(True)
            return False
        except (OSError, ValueError) as exc:
            self.lbl_file_state.setText(str(exc))
            return False
        self._open_file_hash = digest
        self._loaded_file_text = text
        self.page_file_preview.setMarkdown(text)
        self.page_file_editor.setReadOnly(True)
        self.btn_file_save.setEnabled(False)
        self.lbl_file_state.setText(self.tr("Fichier enregistré."))
        return True

    # ── Inspecteur contextuel ───────────────────────────────────────────────

    def _on_matrix_selection(self) -> None:
        selected = self.matrix.selectedItems()
        if not selected or self._current_report is None:
            return
        row = selected[0].data(Qt.ItemDataRole.UserRole)
        if row is None:
            return
        report = self._current_report
        item = self._find_inspector_item(report, row)
        if item is not None and item.relative_path and not self.open_workspace_file(item.relative_path):
            return
        self._show_inspector(item, report)

    def _find_inspector_item(self, report: WorkspaceDriftReport, row: int) -> DriftItem | None:
        category = _MATRIX_ROWS[row][2]
        target = _MATRIX_ROWS[row][3]
        items_by_path = {item.relative_path: item for item in report.items}
        if target and target in items_by_path:
            return items_by_path[target]
        if category == DriftCategory.SKILLS:
            skill_items = [i for i in report.items if i.category == DriftCategory.SKILLS]
            return max(skill_items, key=lambda i: _SEVERITY_RANK[i.severity]) if skill_items else None
        if category == DriftCategory.USER_CONTEXT:
            protected_items = [i for i in report.items if i.is_user_protected]
            return protected_items[0] if protected_items else None
        if category == DriftCategory.STRUCTURE and report.items:
            return items_by_path.get("") or report.items[0]
        return None

    def _show_inspector(self, item: DriftItem | None, report: WorkspaceDriftReport) -> None:
        if item is None:
            self.lbl_inspector_target.setText(self.tr("Sélectionnez un composant dans la matrice."))
            self.page_explanation.setPlainText(self.tr("Aucun détail disponible."))
            self.page_diff.setPlainText("")
            self.page_markdown.setPlainText("")
            self._set_inspector_page(0)
            return

        self.lbl_inspector_target.setText(item.relative_path or self.tr("Racine du workspace"))

        explanation = tr("%1 — %2", item.severity.value, item.message)
        self.page_explanation.setPlainText(explanation)

        if item.relative_path:
            controller = self._file_controller
            try:
                local_text, digest = controller.read(item.relative_path) if controller is not None else ("", "")
            except (OSError, ValueError, UnicodeDecodeError):
                local_text, digest = "", ""
            if digest:
                self._open_file_path = item.relative_path
                self._open_file_hash = digest
                self._loaded_file_text = local_text
                self.page_file_editor.setPlainText(local_text)
                self.page_file_editor.setReadOnly(True)
                self.page_file_preview.setMarkdown(local_text)
                self.btn_file_edit.setEnabled(controller.is_editable(item.relative_path) if controller else False)
                self.btn_file_save.setEnabled(False)
                self.lbl_file_state.setText(item.relative_path)
            self.page_markdown.setMarkdown(local_text or self.tr("Fichier absent sur disque."))
            template_rel = self._service._template_for_target(item.relative_path)
            expected_text = self._service._render(template_rel) if template_rel else ""
            self.page_diff.setHtml(self._diff_html(local_text, expected_text))
            if digest:
                self._set_inspector_page(3)
        else:
            self.page_markdown.setPlainText(self.tr("Aucun fichier associé à ce composant."))
            self.page_diff.setPlainText("")

        self._set_inspector_page(0)

    def _clear_inspector(self) -> None:
        self.lbl_inspector_target.setText(self.tr("Sélectionnez un composant dans la matrice."))
        self.page_explanation.setPlainText("")
        self.page_diff.setPlainText("")
        self.page_markdown.setPlainText("")
        self._set_inspector_page(0)

    def _set_inspector_page(self, index: int) -> None:
        self.inspector_pages.setCurrentIndex(index)

    def _diff_html(self, local_text: str, expected_text: str) -> str:
        lines: list[str] = []
        for line in difflib.ndiff(local_text.splitlines(keepends=True), expected_text.splitlines(keepends=True)):
            clean = line.rstrip("\n")
            if line.startswith("+ "):
                lines.append(f'<span style="color: {DesignTokens.COLOR_GREEN};">+ {clean}</span>')
            elif line.startswith("- "):
                lines.append(f'<span style="color: {DesignTokens.COLOR_RED};">- {clean}</span>')
            elif line.startswith("? "):
                continue
            else:
                lines.append(f'<span style="color: {DesignTokens.TEXT_MUTED};">  {clean}</span>')
        return "<br>".join(lines) if lines else self.tr("Identique.")

    # ── Thème ───────────────────────────────────────────────────────────────

    def refresh_theme(self, profile: Any) -> None:
        """Adapte les styles et les couleurs selon le profil de thème actif."""
        bg_panel = getattr(profile, "bg_panel", DesignTokens.BG_PANEL)
        border_color = getattr(profile, "border_color", DesignTokens.BORDER_COLOR)
        bg_input = getattr(profile, "bg_input", DesignTokens.BG_INPUT)
        text_primary = getattr(profile, "text_primary", DesignTokens.TEXT_PRIMARY)
        text_secondary = getattr(profile, "text_secondary", DesignTokens.TEXT_SECONDARY)

        if hasattr(self, "card_state"):
            self.card_state.setStyleSheet(f"QFrame#mcp_card_state {{ background-color: {bg_panel}; border: 1px solid {border_color}; border-radius: 8px; }}")
        if hasattr(self, "card_inspector"):
            self.card_inspector.setStyleSheet(f"QFrame#mcp_card_inspector {{ background-color: {bg_panel}; border: 1px solid {border_color}; border-radius: 8px; }}")
        if hasattr(self, "edit_workspace_path"):
            self.edit_workspace_path.setStyleSheet(f"background-color: {bg_input}; color: {text_primary}; border: 1px solid {border_color}; border-radius: 6px; padding: 6px 10px; font-size: 12px;")
        if hasattr(self, "matrix"):
            self.matrix.setStyleSheet(f"QTableWidget#mcp_matrix {{ background-color: {bg_input}; border: 1px solid {border_color}; border-radius: 6px; }}")
        if hasattr(self, "hero_badge"):
            self.hero_badge.refresh_theme(profile)
        if hasattr(self, "page_explanation"):
            base = f"QTextBrowser {{ background-color: {bg_input}; color: {text_primary}; border: 1px solid {border_color}; border-radius: 6px; padding: 14px; }}"
            self.page_explanation.setStyleSheet(base)
            self.page_markdown.setStyleSheet(base)
        if hasattr(self, "page_diff"):
            self.page_diff.setStyleSheet(
                f"QTextBrowser {{ background-color: {bg_input}; color: {text_primary}; "
                f"border: 1px solid {border_color}; border-radius: 6px; padding: 14px; font-family: {DesignTokens.FONT_CODE}; font-size: 12px; }}"
            )
        if hasattr(self, "lbl_inspector_target"):
            self.lbl_inspector_target.setStyleSheet(f"color: {text_secondary}; font-size: 11.5px; border: none; background: transparent;")

    def reload_personas(self) -> None:
        """Charge ou rafraîchit la liste des personas MCP depuis la base de données."""
        from ankidraft.database.models import PersonaModel

        try:
            self._personas_cache: list[Any] = list(PersonaModel.select().order_by(PersonaModel.name.asc()))
        except Exception as exc:
            logger.warning("Impossible de charger les personas MCP : %s", exc)
            self._personas_cache = []


__all__ = ["MCPWorkspaceGuideWidget"]
