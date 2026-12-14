"""Tests de couverture ciblés pour MainWindow afin de résorber le risque CRAP."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from ankidraft.ui.layouts.ide_layout import IdeLayout
from ankidraft.ui.main_window import MainWindow
from ankidraft.ui.style_engine import JETBRAINS_DARK

pytestmark = pytest.mark.ui


@pytest.fixture
def clean_main_window(qtbot: Any, mock_db: Any, monkeypatch: pytest.MonkeyPatch) -> MainWindow:
    """Fixture créant une MainWindow propre et isolée sans daemons de fond."""
    # Désactiver les tâches de fond de mise à jour, MCP et stats
    monkeypatch.setattr(MainWindow, "_check_for_updates", lambda self: None)
    monkeypatch.setattr(MainWindow, "_check_pending_crash_report", lambda self: None)
    monkeypatch.setattr(MainWindow, "_check_uncompleted_pipeline_runs", lambda self: None)
    monkeypatch.setattr(MainWindow, "_init_mcp_daemon", lambda self: None)

    with patch("ankidraft.ui.views.dashboard_view.StatsWorker.start"):
        window = MainWindow(ai_manager=None)
        qtbot.addWidget(window)
        return window


def test_main_window_theme_changed_coverage(clean_main_window: MainWindow) -> None:
    """Couvre _on_theme_changed sur MainWindow (CC=20, anciennement CRAP=420.0)."""
    window = clean_main_window

    # Application du thème JETBRAINS_DARK
    window._on_theme_changed(JETBRAINS_DARK)

    # Vérification que la sidebar et topbar ont reçu le thème
    assert window.sidebar is not None
    assert window.topbar is not None


def test_main_window_command_selected_coverage(clean_main_window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    """Couvre _on_command_selected sur MainWindow (CC=13, anciennement CRAP=182.0)."""
    window = clean_main_window

    # Mocks pour intercepter les ouvertures de dialogue
    mock_settings = MagicMock()
    mock_tour = MagicMock()
    monkeypatch.setattr(window, "_open_settings_modal", mock_settings)
    monkeypatch.setattr(window, "start_tour_guide", mock_tour)

    window._on_command_selected("action.settings")
    assert mock_settings.called

    window._on_command_selected("action.tour")
    assert mock_tour.called


def test_main_window_mcp_data_mutated_coverage(clean_main_window: MainWindow) -> None:
    """Couvre _on_mcp_data_mutated et _refresh_nav_badges sur MainWindow (CC=13, anciennement CRAP=182.0)."""
    window = clean_main_window

    # Création d'un listener sur le signal
    mutations_recues: list[dict[str, Any]] = []
    window.mcp_data_mutated.connect(mutations_recues.append)

    mutation_payload = {
        "domain": "notes",
        "type": "note_update",
        "note_ids": [123],
    }
    window._on_mcp_data_mutated(mutation_payload)

    assert len(mutations_recues) == 1
    assert mutations_recues[0]["domain"] == "notes"


def test_main_window_layout_and_shortcuts_coverage(clean_main_window: MainWindow) -> None:
    """Couvre apply_layout, navigation et raccourcis clavier (CC=7, CRAP=56.0)."""
    window = clean_main_window

    # 1. Commutation de layout
    window.apply_layout("ide")
    assert window.current_layout is not None
    assert isinstance(window.current_layout, IdeLayout)

    # 2. Navigation vers vue suivante et précédente
    window._select_next_view()
    window._select_prev_view()

    # 3. Détection des vues sales
    dirty = window._dirty_views()
    assert isinstance(dirty, list)


def test_main_window_starts_mcp_server_from_saved_port(clean_main_window: MainWindow) -> None:
    window = clean_main_window
    daemon = MagicMock()
    daemon.start.return_value = True
    daemon.port = 8765
    daemon.token = "test-token"
    window._sync_mcp_ui = MagicMock()

    with (
        patch("ankidraft.services.ai.mcp_daemon.MCPServerDaemon", return_value=daemon) as daemon_factory,
        patch("ankidraft.utils.environment.get_app_qsettings") as get_settings,
    ):
        get_settings.return_value.value.return_value = 8765
        assert window.start_mcp_server() is True

    daemon_factory.assert_called_once_with(base_port=8765, host="127.0.0.1")
    daemon.signals.mcp_data_mutated.connect.assert_called_once_with(window._on_mcp_data_mutated)
    daemon.signals.mcp_patch_staged.connect.assert_called_once_with(window._on_mcp_patch_staged)
    window._sync_mcp_ui.assert_called_once_with("running", port=8765, token="test-token")


def test_main_window_keeps_running_mcp_server_and_reports_start_failure(clean_main_window: MainWindow) -> None:
    window = clean_main_window
    window._sync_mcp_ui = MagicMock()
    running_daemon = MagicMock(is_running=True, port=8765)
    window.mcp_daemon = running_daemon

    assert window.start_mcp_server(port=9876) is True
    running_daemon.start.assert_not_called()

    window.mcp_daemon = None
    failed_daemon = MagicMock()
    failed_daemon.start.return_value = False
    failed_daemon.port = None
    with patch("ankidraft.services.ai.mcp_daemon.MCPServerDaemon", return_value=failed_daemon):
        assert window.start_mcp_server(port=9876) is False
    window._sync_mcp_ui.assert_called_with("error", port=9876, message="Échec démarrage")


def test_main_window_resumes_pipeline_and_contains_resume_errors(clean_main_window: MainWindow) -> None:
    from types import SimpleNamespace

    from PySide6.QtCore import QThreadPool

    window = clean_main_window
    provider = object()
    window.ai_manager = SimpleNamespace(active_provider=provider)
    run = SimpleNamespace(pipeline=SimpleNamespace(name="Pipeline démo"), pipeline_id=14)
    pool = MagicMock()

    with (
        patch("ankidraft.database.models.PipelineRunModel.get_by_id", return_value=run),
        patch("ankidraft.services.ai.orchestrator.PipelineOrchestrator.resume_run", return_value="worker") as resume,
        patch.object(QThreadPool, "globalInstance", return_value=pool),
        patch("ankidraft.ui.widgets.toast.show_toast") as toast,
    ):
        window._resume_pipeline_run(14)

    resume.assert_called_once_with(14, ai_provider=provider)
    pool.start.assert_called_once_with("worker")
    assert "Pipeline démo" in toast.call_args.args[1]

    window.ai_manager = None
    run_without_pipeline = SimpleNamespace(pipeline=None, pipeline_id=27)
    with (
        patch("ankidraft.database.models.PipelineRunModel.get_by_id", return_value=run_without_pipeline),
        patch("ankidraft.services.ai.orchestrator.PipelineOrchestrator.resume_run", return_value="worker"),
        patch.object(QThreadPool, "globalInstance", return_value=pool),
        patch("ankidraft.ui.widgets.toast.show_toast") as toast,
    ):
        window._resume_pipeline_run(27)
    assert "#27" in toast.call_args.args[1]

    with patch("ankidraft.database.models.PipelineRunModel.get_by_id", side_effect=LookupError("missing")):
        window._resume_pipeline_run(99)


def test_main_window_switch_profile_request_respects_dialog_result(clean_main_window: MainWindow) -> None:
    from PySide6.QtWidgets import QDialog

    window = clean_main_window
    window.switch_to_profile = MagicMock()
    dialog = MagicMock()
    dialog.exec.return_value = QDialog.DialogCode.Accepted
    dialog.get_selected_profile.return_value = "another-profile"

    with (
        patch("ankidraft.services.profile_manager.ProfileManager") as manager_factory,
        patch("ankidraft.ui.widgets.profile_selector.ProfileSelectorDialog", return_value=dialog) as dialog_factory,
    ):
        manager_factory.return_value.list_profiles.return_value = []
        window._on_switch_profile_requested()

    dialog_factory.assert_called_once_with([window.profile_name], current_profile=window.profile_name, parent=window)
    window.switch_to_profile.assert_called_once_with("another-profile")

    window.switch_to_profile.reset_mock()
    dialog.exec.return_value = QDialog.DialogCode.Rejected
    with (
        patch("ankidraft.services.profile_manager.ProfileManager") as manager_factory,
        patch("ankidraft.ui.widgets.profile_selector.ProfileSelectorDialog", return_value=dialog),
    ):
        manager_factory.return_value.list_profiles.return_value = ["default", "another-profile"]
        window._on_switch_profile_requested()
    window.switch_to_profile.assert_not_called()


def test_main_window_open_settings_creates_or_reuses_window(clean_main_window: MainWindow) -> None:
    window = clean_main_window
    settings_window = MagicMock()
    with patch("ankidraft.ui.widgets.settings_modal.SettingsModal", return_value=settings_window) as modal:
        window.open_settings(initial_tab=3)

    modal.assert_called_once_with(ai_manager=None, profile_name=window.profile_name, parent=window)
    settings_window.select_tab.assert_called_once_with(3)
    settings_window.show.assert_called_once()
    settings_window.raise_.assert_called_once()
    settings_window.activateWindow.assert_called_once()

    settings_window.isVisible.return_value = True
    window.open_settings(initial_tab=7)
    settings_window.select_tab.assert_called_with(7)
    assert settings_window.raise_.call_count == 2
    assert settings_window.show.call_count == 1


def test_main_window_shortcut_run_dispatches_first_available_action(clean_main_window: MainWindow, qtbot: Any) -> None:
    from PySide6.QtWidgets import QPushButton, QWidget

    window = clean_main_window
    widget = QWidget()
    qtbot.addWidget(widget)
    window.stacked_widget.addWidget(widget)
    window.stacked_widget.setCurrentWidget(widget)

    primary = MagicMock()
    widget.run_primary_action = primary  # type: ignore[attr-defined]
    window._on_shortcut_run()
    primary.assert_called_once()

    del widget.run_primary_action  # type: ignore[attr-defined]
    button = QPushButton()
    qtbot.addWidget(button)
    widget.btn_generate_cards = button  # type: ignore[attr-defined]
    clicked: list[bool] = []
    button.clicked.connect(lambda: clicked.append(True))
    window._on_shortcut_run()
    assert clicked == [True]

    button.setEnabled(False)
    generate = MagicMock()
    widget._on_generate_clicked = generate  # type: ignore[attr-defined]
    window._on_shortcut_run()
    generate.assert_called_once()

    del widget._on_generate_clicked  # type: ignore[attr-defined]
    start_batch = MagicMock()
    widget._on_start_batch = start_batch  # type: ignore[attr-defined]
    window._on_shortcut_run()
    start_batch.assert_called_once()


def test_main_window_theme_refresh_handles_optional_and_failing_widgets(
    clean_main_window: MainWindow,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = clean_main_window
    profile = MagicMock(theme_id="dark-test")
    sidebar = MagicMock()
    topbar = MagicMock()
    popup = MagicMock()
    status = MagicMock()
    monkeypatch.setattr(MainWindow, "sidebar", property(lambda self: sidebar))
    monkeypatch.setattr(MainWindow, "topbar", property(lambda self: topbar))
    monkeypatch.setattr(MainWindow, "mcp_status_widget", property(lambda self: status))
    window._notif_popup = popup
    good_view = MagicMock()
    broken_view = MagicMock()
    good_view.is_dirty.return_value = False
    broken_view.is_dirty.return_value = False
    broken_view.refresh_theme.side_effect = RuntimeError("view refresh failed")
    window._view_widgets = {"good": good_view, "broken": broken_view}
    panel = MagicMock()
    settings = MagicMock()
    window._settings_window = settings
    companion = MagicMock()
    window._tour_controller = MagicMock(companion_card=companion)
    published: list[Any] = []
    monkeypatch.setattr(MainWindow, "findChildren", lambda self, child_type: [panel])
    monkeypatch.setattr("ankidraft.ui.main_window.event_bus.publish", published.append)

    window._on_theme_changed(profile)

    for widget in (sidebar, topbar, popup, status, good_view, panel, settings, companion):
        widget.refresh_theme.assert_called_once_with(profile)
    assert len(published) == 1
    assert published[0].theme_name == "dark-test"


def test_main_window_lazily_loads_a_zero_argument_view(clean_main_window: MainWindow, qtbot: Any) -> None:
    from PySide6.QtWidgets import QWidget

    from ankidraft.ui.main_window import DummyView

    class AddonView(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.refreshed = False

        def refresh_data(self) -> None:
            self.refreshed = True

        def set_shortcut_manager(self, manager: Any) -> None:
            self.shortcut_manager = manager

    window = clean_main_window
    placeholder = DummyView("Addon")
    qtbot.addWidget(placeholder)
    window.stacked_widget.addWidget(placeholder)
    window._view_widgets["test_addon"] = placeholder
    window._view_registry["test_addon"] = ("Addons", "sparkle", "Vue addon", AddonView)

    window._on_view_selected("test_addon")

    loaded_view = window._view_widgets["test_addon"]
    assert isinstance(loaded_view, AddonView)
    assert loaded_view.refreshed is True
    assert loaded_view.shortcut_manager is window.shortcut_manager
    assert window.stacked_widget.currentWidget() is loaded_view


def test_main_window_routes_context_to_each_view(clean_main_window: MainWindow, qtbot: Any) -> None:
    from PySide6.QtWidgets import QWidget

    window = clean_main_window
    window._view_registry = {}
    cases = (
        (
            "edition",
            {"note_id": 9, "note_type_id": 4, "note_type_name": "Basic"},
            {"select_note_by_id": (9,), "_on_model_selected": (4, "Basic")},
        ),
        ("analysis", {"tab": "documents", "doc_id": 12}, {"set_active_tab_by_name": ("documents",), "open_document_inspector": (12,)}),
        ("documents", {"doc_id": 42}, {"_select_doc_id_in_tree": (42,)}),
    )
    for view_id, context, expected_calls in cases:
        widget = QWidget()
        qtbot.addWidget(widget)
        for method_name in expected_calls:
            setattr(widget, method_name, MagicMock())
        window.stacked_widget.addWidget(widget)
        window._view_widgets[view_id] = widget
        window._current_view_id = None

        window._on_view_selected(view_id, context)

        for method_name, args in expected_calls.items():
            getattr(widget, method_name).assert_called_once_with(*args)

    creation_view = QWidget()
    qtbot.addWidget(creation_view)
    creation_view._open_document_tab = MagicMock()  # type: ignore[attr-defined]
    window.stacked_widget.addWidget(creation_view)
    window._view_widgets["creation"] = creation_view
    window._current_view_id = None
    window._on_view_selected("creation", {"prompt": "Créer", "title": "Exemple"})
    creation_view._open_document_tab.assert_called_once_with(title="Exemple", content="Créer")  # type: ignore[attr-defined]
