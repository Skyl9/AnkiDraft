"""Unit tests for Toast and ToastManager floating notification system."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QLabel, QWidget

from ankidraft.ui.widgets.toast import (
    NotificationCategory,
    Toast,
    ToastLevel,
    ToastManager,
    show_import_toast,
    show_toast,
)

pytestmark = pytest.mark.ui


@pytest.fixture
def parent_widget(qtbot) -> QWidget:
    """Fixture qui crée un widget parent factice."""
    widget = QWidget()
    widget.resize(800, 600)
    qtbot.addWidget(widget)
    return widget


def test_toast_levels_initialization(parent_widget: QWidget, qtbot) -> None:
    message = "Opération réussie avec succès"
    toast = Toast(message=message, level=ToastLevel.SUCCESS, parent=parent_widget)
    qtbot.addWidget(toast)

    labels = toast.findChildren(QLabel)
    texts = [label.text() for label in labels]
    assert message in texts
    assert toast.level == ToastLevel.SUCCESS
    assert toast.progress_bar.value() == 100


def test_toast_levels_styling(parent_widget: QWidget, qtbot) -> None:
    for level, expected_color in [
        (ToastLevel.SUCCESS, "#10B981"),
        (ToastLevel.INFO, "#3B82F6"),
        (ToastLevel.WARNING, "#F59E0B"),
        (ToastLevel.ERROR, "#EF4444"),
    ]:
        toast = Toast(message=f"Test {level.value}", level=level, parent=parent_widget)
        qtbot.addWidget(toast)
        assert expected_color.lower() in toast.card.styleSheet().lower()


def test_toast_manager_stacking_and_reposition(parent_widget: QWidget, qtbot) -> None:
    manager = ToastManager.get_instance()
    manager.clear()

    t1 = manager.show(parent_widget, "Message 1", level=ToastLevel.INFO)
    t2 = manager.show(parent_widget, "Message 2", level=ToastLevel.SUCCESS)
    t3 = manager.show(parent_widget, "Message 3", level=ToastLevel.ERROR)

    qtbot.addWidget(t1)
    qtbot.addWidget(t2)
    qtbot.addWidget(t3)

    assert len(manager._active_toasts) == 3
    assert manager.MAX_ACTIVE_TOASTS == manager.MAX_VISIBLE_TOASTS == 3
    assert [toast.width() for toast in manager._active_toasts] == [308, 324, 340]
    # Top toast (t1) should be higher than t2 and t3 (lower y coordinate)
    assert t1.y() < t2.y() < t3.y()

    manager.clear()
    assert len(manager._active_toasts) == 0


def test_toast_timer_controls_ignore_a_deleted_qtimer(qtbot) -> None:
    """Les callbacks de survol tolèrent le timer déjà détruit avec son parent Qt."""
    from shiboken6 import delete

    toast = Toast(message="Test cycle de vie", duration_ms=5000)
    qtbot.addWidget(toast)
    delete(toast._tick_timer)

    toast.pause_timer()
    toast.resume_timer()
    toast.close()


def test_toast_deck_hover_discards_destroyed_active_toasts(parent_widget: QWidget, qtbot) -> None:
    """Le survol d'une carte restante purge les toasts détruits avec leur fenêtre hôte."""
    from shiboken6 import delete

    manager = ToastManager.get_instance()
    manager.clear()
    parent_widget.show()
    older = manager.show(parent_widget, "Carte restante")
    destroyed = manager.show(parent_widget, "Carte détruite")
    assert older is not None and destroyed is not None

    delete(destroyed)
    qtbot.mouseMove(older)
    qtbot.waitUntil(lambda: manager._is_expanded)

    assert manager._active_toasts == [older]
    manager.clear()


def test_toast_manager_queues_and_promotes_in_fifo_order(parent_widget: QWidget, qtbot) -> None:
    manager = ToastManager.get_instance()
    manager.clear()

    toasts = [manager.show(parent_widget, f"Message {index}") for index in range(5)]
    assert all(toast is not None for toast in toasts[:3])
    assert toasts[3:] == [None, None]
    assert len(manager._active_toasts) == 3
    assert len(manager._pending_queue) == 2
    assert manager._pending_queue[0].message == "Message 3"

    first_active = manager._active_toasts[0]
    first_active.close_toast()
    qtbot.waitUntil(lambda: len(manager._active_toasts) == 3 and any("Message 3" in [label.text() for label in toast.findChildren(QLabel)] for toast in manager._active_toasts))
    labels = [label.text() for label in manager._active_toasts[-1].findChildren(QLabel)]
    assert "Message 3" in labels
    assert len(manager._pending_queue) == 1
    manager._active_toasts[0].close_toast()
    qtbot.waitUntil(lambda: len(manager._active_toasts) == 3 and any("Message 4" in [label.text() for label in toast.findChildren(QLabel)] for toast in manager._active_toasts))
    assert not manager._pending_queue
    manager.clear()


def test_compact_toast_order_is_stable_with_different_message_heights(parent_widget: QWidget, qtbot) -> None:
    manager = ToastManager.get_instance()
    manager.clear()
    toasts = [
        manager.show(parent_widget, "Carte courte"),
        manager.show(parent_widget, "Carte intermédiaire"),
        manager.show(parent_widget, "Carte récente " + ("avec un message long " * 24)),
    ]
    assert all(toast is not None for toast in toasts)
    active_toasts = manager._active_toasts
    assert active_toasts[-1].height() > active_toasts[0].height()
    assert active_toasts[0].y() < active_toasts[1].y() < active_toasts[2].y()
    manager.clear()


def test_toast_deck_expands_and_pauses_all_active_timers(parent_widget: QWidget, qtbot) -> None:
    manager = ToastManager.get_instance()
    manager.clear()
    parent_widget.show()
    for index in range(5):
        message = f"Survol {index}"
        if index == 2:
            message += " avec un contenu récent particulièrement long " * 12
        manager.show(parent_widget, message, duration_ms=5000)

    assert manager._deck_header.y() + manager._deck_header.height() + 6 <= manager._active_toasts[0].y()
    qtbot.mouseMove(manager._active_toasts[-1])
    qtbot.waitUntil(lambda: manager._deck_header.isVisible())
    assert manager._is_expanded
    assert all(not toast._tick_timer.isActive() for toast in manager._active_toasts)
    assert manager._deck_header.dismiss_button.text() == "Tout fermer"
    assert manager._deck_header.count_label.text() == "+2 en attente"
    for older, newer in zip(manager._active_toasts, manager._active_toasts[1:], strict=False):
        assert older.y() + older.height() + manager.EXPANDED_SPACING <= newer.y()

    manager.dismiss_all()
    assert not manager._active_toasts
    assert not manager._pending_queue


def test_show_toast_accepts_notification_routing_metadata(parent_widget: QWidget, qtbot) -> None:
    from ankidraft.services.system.notification_service import SystemNotificationService

    manager = ToastManager.get_instance()
    manager.clear()
    service = SystemNotificationService.get_instance()
    service.reset_state_for_testing()
    toast = show_toast(
        parent_widget,
        "Pipeline terminé",
        notify_os=True,
        category=NotificationCategory.PIPELINE,
        nav_target={"view_id": "pipelines"},
    )
    assert toast is not None
    qtbot.addWidget(toast)
    assert service.last_notification_category == NotificationCategory.PIPELINE.value
    assert service.last_notification_nav_target == {"view_id": "pipelines"}
    manager.clear()


def test_helper_show_toast_backward_compatibility(parent_widget: QWidget, qtbot) -> None:
    manager = ToastManager.get_instance()
    manager.clear()

    # Success (default or is_error=False)
    t_success = show_toast(parent_widget, "Sauvegardé !", is_error=False)
    assert t_success is not None
    qtbot.addWidget(t_success)
    assert t_success.level == ToastLevel.SUCCESS

    # Error (is_error=True)
    t_error = show_toast(parent_widget, "Échec !", is_error=True)
    assert t_error is not None
    qtbot.addWidget(t_error)
    assert t_error.level == ToastLevel.ERROR

    # Explicit level
    t_warn = show_toast(parent_widget, "Attention aux doublons", level="warning", title="Alerte")
    assert t_warn is not None
    qtbot.addWidget(t_warn)
    assert t_warn.level == ToastLevel.WARNING

    manager.clear()


def test_show_import_toast_feedback_rich(parent_widget: QWidget, qtbot) -> None:
    """Vérifie le formatage enrichi du feedback d'importation (cartes créées, mises à jour, médias)."""
    manager = ToastManager.get_instance()
    manager.clear()

    summary = {"created": 238, "updated": 4, "merged": 1, "media": 2}
    toast = show_import_toast(parent_widget, summary)
    assert toast is not None
    qtbot.addWidget(toast)

    labels = toast.findChildren(QLabel)
    texts = " ".join([label.text() for label in labels])

    assert "Importation Réussie" in texts
    assert "238 cartes créées" in texts
    assert "4 mises à jour silencieuses" in texts
    assert "1 fusion arbitrée" in texts
    assert "2 médias indexés" in texts
    assert toast.level == ToastLevel.SUCCESS

    manager.clear()


def test_show_import_toast_empty(parent_widget: QWidget, qtbot) -> None:
    """Vérifie le message quand aucun élément n'a été importé."""
    manager = ToastManager.get_instance()
    manager.clear()

    summary = {"created": 0, "updated": 0, "merged": 0, "media": 0}
    toast = show_import_toast(parent_widget, summary)
    assert toast is not None
    qtbot.addWidget(toast)

    labels = toast.findChildren(QLabel)
    texts = " ".join([label.text() for label in labels])

    assert "Importation Terminée" in texts
    assert "Aucune nouvelle carte ni modification détectée" in texts
    assert toast.level == ToastLevel.INFO

    manager.clear()


def test_toast_manager_resolves_dialog_host_window(qtbot) -> None:
    """Vérifie que ToastManager ancre le toast à la fenêtre hôte durable même si parent est une QDialog."""
    from PySide6.QtWidgets import QDialog, QMainWindow

    win = QMainWindow()
    win.show()
    qtbot.addWidget(win)

    dlg = QDialog(parent=win)
    dlg.show()
    qtbot.addWidget(dlg)

    manager = ToastManager.get_instance()
    manager.clear()

    toast = manager.show(dlg, "Toast depuis dialog", level=ToastLevel.SUCCESS)
    assert toast is not None
    qtbot.addWidget(toast)

    assert toast.parent() == win
    manager.clear()


def test_show_toast_with_parent_and_message(parent_widget: QWidget, qtbot) -> None:
    """Vérifie l'appel canonique show_toast(parent, message)."""
    manager = ToastManager.get_instance()
    manager.clear()

    toast = show_toast(parent_widget, "Notification standard")
    assert toast is not None
    qtbot.addWidget(toast)

    labels = toast.findChildren(QLabel)
    texts = " ".join([label.text() for label in labels])
    assert "Notification standard" in texts
    assert toast.level == ToastLevel.INFO
    manager.clear()


def test_show_toast_direct_message_string(parent_widget: QWidget, qtbot) -> None:
    """Vérifie la résilience show_toast(message) où parent est omis."""
    manager = ToastManager.get_instance()
    manager.clear()

    parent_widget.show()
    toast = show_toast("Message direct sans parent explicite")
    assert toast is not None
    qtbot.addWidget(toast)

    labels = toast.findChildren(QLabel)
    texts = " ".join([label.text() for label in labels])
    assert "Message direct sans parent explicite" in texts
    assert toast.level == ToastLevel.INFO
    manager.clear()


def test_show_toast_direct_message_with_is_error(parent_widget: QWidget, qtbot) -> None:
    """Vérifie show_toast(message, is_error=True) où parent est omis."""
    manager = ToastManager.get_instance()
    manager.clear()

    parent_widget.show()
    toast = show_toast("Erreur directe", is_error=True)
    assert toast is not None
    qtbot.addWidget(toast)

    assert toast.level == ToastLevel.ERROR
    manager.clear()


def test_toast_manager_triggers_background_notification(parent_widget: QWidget, qtbot) -> None:
    """Vérifie que ToastManager sollicite SystemNotificationService quand la fenêtre hôte est en arrière-plan."""
    from unittest.mock import patch

    from ankidraft.services.system.notification_service import SystemNotificationService

    manager = ToastManager.get_instance()
    manager.clear()

    notif_service = SystemNotificationService.get_instance()
    notif_service.reset_state_for_testing()

    with patch.object(notif_service, "is_window_active", return_value=False), patch.object(notif_service, "notify_if_background", wraps=notif_service.notify_if_background) as mock_notify:
        toast = manager.show(
            parent_widget,
            "Tâche achevée",
            level=ToastLevel.SUCCESS,
            title="Succès du lot",
            notify_os=True,
        )
        assert toast is not None
        qtbot.addWidget(toast)

        mock_notify.assert_called_once()
        args, kwargs = mock_notify.call_args
        # Vérifier que le titre et le message sont correctement transmis
        assert kwargs.get("title") == "Succès du lot" or args[1] == "Succès du lot"
        assert kwargs.get("message") == "Tâche achevée" or args[2] == "Tâche achevée"

    manager.clear()


def test_toast_manager_default_title_fallback_in_notification(parent_widget: QWidget, qtbot) -> None:
    """Vérifie que le titre par défaut du niveau sémantique est utilisé si le titre du toast est vide."""
    from unittest.mock import patch

    from ankidraft.services.system.notification_service import SystemNotificationService

    manager = ToastManager.get_instance()
    manager.clear()

    notif_service = SystemNotificationService.get_instance()
    notif_service.reset_state_for_testing()

    with patch.object(notif_service, "is_window_active", return_value=False), patch.object(notif_service, "notify_if_background", wraps=notif_service.notify_if_background) as mock_notify:
        toast = manager.show(parent_widget, "Document importé", level=ToastLevel.INFO, title="", notify_os=True)
        assert toast is not None
        qtbot.addWidget(toast)

        mock_notify.assert_called_once()
        call_title = mock_notify.call_args[1].get("title") if "title" in mock_notify.call_args[1] else mock_notify.call_args[0][1]
        assert call_title == "Information"

    manager.clear()
