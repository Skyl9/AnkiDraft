"""Tests unitaires pour SystemNotificationService.

Vérifie la détection de fenêtre en arrière-plan, l'émission des notifications de bureau,
le repli sur l'alerte dock/taskbar et l'inhibition sécurisée en environnement de test.
"""

from __future__ import annotations

import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from ankidraft.services.settings_service import SettingsService
from ankidraft.services.system.notification_service import (
    LinuxDBusBackend,
    MacOSOsascriptBackend,
    MacOSUNBackend,
    NotificationMode,
    QtTrayFallbackBackend,
    SystemNotificationService,
    WindowsToastBackend,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def dummy_window(qtbot) -> QWidget:
    w = QWidget()
    qtbot.addWidget(w)
    return w


@pytest.fixture(autouse=True)
def reset_service_and_settings():
    # Réinitialise le singleton et les réglages
    service = SystemNotificationService.get_instance()
    service.reset_state_for_testing()
    SettingsService.set("notifications/system_mode", "system", category="general")
    yield
    service.reset_state_for_testing()


def test_is_window_active_true(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    with patch.object(dummy_window, "isActiveWindow", return_value=True), patch.object(QApplication, "activeWindow", return_value=dummy_window):
        assert service.is_window_active(dummy_window) is True


def test_is_window_active_false_when_none():
    service = SystemNotificationService.get_instance()
    assert service.is_window_active(None) is False


def test_is_window_active_false_when_inactive(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    with patch.object(dummy_window, "isActiveWindow", return_value=False), patch.object(QApplication, "activeWindow", return_value=dummy_window):
        assert service.is_window_active(dummy_window) is False


def test_is_window_active_false_when_app_inactive(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    with patch.object(dummy_window, "isActiveWindow", return_value=True), patch.object(QApplication, "activeWindow", return_value=None):
        assert service.is_window_active(dummy_window) is False


def test_is_app_foreground_accepts_active_modal(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    modal = QWidget(dummy_window)
    with patch.object(QApplication, "activeWindow", return_value=modal):
        assert service.is_app_foreground(dummy_window) is True


def test_is_app_foreground_rejects_minimized_host(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    with (
        patch.object(QApplication, "activeWindow", return_value=dummy_window),
        patch.object(dummy_window, "isMinimized", return_value=True),
    ):
        assert service.is_app_foreground(dummy_window) is False


def test_resolve_backend_uses_macos_bundle_backend(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    service = SystemNotificationService()
    with patch.object(MacOSUNBackend, "is_available", return_value=True):
        assert isinstance(service._resolve_backend(), MacOSUNBackend)


def test_resolve_backend_uses_macos_osascript_without_bundle(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    service = SystemNotificationService()
    with (
        patch.object(MacOSUNBackend, "is_available", return_value=False),
        patch.object(MacOSOsascriptBackend, "is_available", return_value=True),
    ):
        assert isinstance(service._resolve_backend(), MacOSOsascriptBackend)


def test_resolve_backend_uses_qt_fallback_when_native_backend_missing(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    service = SystemNotificationService()
    with (
        patch.object(MacOSUNBackend, "is_available", return_value=False),
        patch.object(MacOSOsascriptBackend, "is_available", return_value=False),
    ):
        assert isinstance(service._resolve_backend(), QtTrayFallbackBackend)


def test_clear_unread_badge_resets_counter(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    service._unread_background_count = 3
    with patch("ankidraft.services.system.notification_service.QGuiApplication.setBadgeNumber") as set_badge:
        service.clear_unread_badge()
    assert service._unread_background_count == 0
    set_badge.assert_called_once_with(0)


def test_dock_only_notification_increments_unread_badge(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    SettingsService.set("notifications/system_mode", NotificationMode.DOCK_ONLY.value, category="general")
    with patch.object(service, "is_app_foreground", return_value=False), patch.object(service, "_apply_badge_number") as apply_badge:
        assert service.notify_if_background(dummy_window, "Titre", "Message") is True
    assert service._unread_background_count == 1
    apply_badge.assert_called_once_with(1)


def test_send_test_notification_has_no_os_side_effect_in_tests():
    service = SystemNotificationService.get_instance()
    with patch.object(service, "_is_testing_environment", return_value=True), patch("ankidraft.services.system.notification_service.subprocess.run") as run:
        assert service.send_test_notification() is False
    run.assert_not_called()


def test_macos_permission_failure_does_not_leave_notifications_pending():
    backend = MacOSUNBackend(SystemNotificationService())
    payload = {"title": "T", "message": "M"}
    with patch.object(backend, "_load_framework", side_effect=ImportError("framework unavailable")):
        assert backend.send(payload) is False
        assert backend.send(payload) is False
    assert backend._permission_resolved is True
    assert backend._permission_granted is False
    assert backend._pending_notifications == []


def test_osascript_backend_escapes_quotes_and_line_breaks():
    assert MacOSOsascriptBackend._escape_applescript('a"b\\c\nd') == 'a\\"b\\\\c d'


def test_osascript_backend_uses_safe_argument_vector():
    backend = MacOSOsascriptBackend()
    with patch("ankidraft.services.system.notification_service.subprocess.run") as run:
        assert backend.send({"title": 'T"itre', "message": "Message"}) is True
    args, kwargs = run.call_args
    assert args[0][0].endswith("osascript")
    assert args[0][1] == "-e"
    assert '\\"' in args[0][2]
    assert kwargs["shell"] is False
    assert kwargs["timeout"] == 2


def test_windows_toast_click_publishes_activation_event(monkeypatch: pytest.MonkeyPatch):
    class FakeNotification:
        def __init__(self) -> None:
            self.tag = ""
            self.group = ""
            self.launch = None

        def show(self) -> None:
            return None

    class FakeNotifier:
        callback = None

        def __init__(self, _registry: object) -> None:
            self.notification = FakeNotification()

        def register_callback(self, callback: object) -> object:
            self.callback = callback
            return callback

        def start(self) -> None:
            return None

        def create_notification(self, **_kwargs: object) -> FakeNotification:
            return self.notification

    fake_module = SimpleNamespace(Registry=lambda **_kwargs: object(), Notifier=FakeNotifier)
    monkeypatch.setitem(sys.modules, "winotify", fake_module)
    service = SystemNotificationService()
    events: list[dict[str, object] | None] = []
    service._handle_notification_clicked = events.append  # type: ignore[method-assign]
    backend = WindowsToastBackend(service)

    assert backend.send({"title": "T", "message": "M", "nav_target": {"view_id": "consultant"}}) is True
    notifier = backend._notifier
    assert notifier is not None
    notifier.callback()
    assert events == [{"view_id": "consultant"}]


def test_windows_protocol_launch_returns_target_when_app_is_closed(monkeypatch: pytest.MonkeyPatch):
    target = {"view_id": "consultant", "data": {"subtab": 1}}
    callback_name = WindowsToastBackend._encode_nav_target(target)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "argv", ["ankidraft.exe", f"ankidraft:{callback_name}"])

    class FakeNotifier:
        def __init__(self, _registry: object) -> None:
            self.func_to_call = callback_name

    fake_module = SimpleNamespace(Registry=lambda **_kwargs: object(), Notifier=FakeNotifier)
    monkeypatch.setitem(sys.modules, "winotify", fake_module)

    assert WindowsToastBackend.dispatch_protocol_launch() == target
    assert len(sys.argv) == 1


def test_linux_notify_send_click_publishes_activation_event(monkeypatch: pytest.MonkeyPatch):
    process = SimpleNamespace(communicate=lambda: ("default\n", ""))
    monkeypatch.setattr("ankidraft.services.system.notification_service.shutil.which", lambda _name: "/usr/bin/notify-send")
    monkeypatch.setattr("ankidraft.services.system.notification_service.subprocess.Popen", lambda *_args, **_kwargs: process)
    service = SystemNotificationService()
    activated = Event()
    service._handle_notification_clicked = lambda _target: activated.set()  # type: ignore[method-assign]
    backend = LinuxDBusBackend(service)

    assert backend.send({"title": "T", "message": "M", "nav_target": {"view_id": "consultant"}}) is True
    assert activated.wait(1.0)


def test_notification_click_publishes_activation_event():
    service = SystemNotificationService.get_instance()
    with patch("ankidraft.services.system.notification_service.event_bus.publish") as publish:
        service._handle_notification_clicked({"view_id": "consultant", "data": {"subtab": 1}})
    event = publish.call_args.args[0]
    assert event.view_id == "consultant"
    assert event.data == {"subtab": 1}


def test_notify_if_background_skips_when_active(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    with patch.object(service, "is_window_active", return_value=True):
        handled = service.notify_if_background(dummy_window, "Titre", "Message")
        assert handled is False
        assert service.last_notification is None
        assert service.last_alert_widget is None


def test_notify_if_background_disabled_mode(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    SettingsService.set("notifications/system_mode", NotificationMode.DISABLED.value, category="general")
    with patch.object(service, "is_window_active", return_value=False):
        handled = service.notify_if_background(dummy_window, "Titre", "Message")
        assert handled is False
        assert service.last_notification is None
        assert service.last_alert_widget is None


def test_notify_if_background_dock_only_mode(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    SettingsService.set("notifications/system_mode", NotificationMode.DOCK_ONLY.value, category="general")
    with patch.object(service, "is_window_active", return_value=False):
        handled = service.notify_if_background(dummy_window, "Titre", "Message")
        assert handled is True
        assert service.last_notification is None
        assert service.last_alert_widget is dummy_window


def test_notify_if_background_system_mode_success(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    SettingsService.set("notifications/system_mode", NotificationMode.SYSTEM.value, category="general")
    with patch.object(service, "is_window_active", return_value=False), patch.object(service, "_supports_system_tray_messages", return_value=True):
        handled = service.notify_if_background(dummy_window, "Import terminé", "4 documents ingérés")
        assert handled is True
        assert service.last_notification == ("Import terminé", "4 documents ingérés")
        assert service._unread_background_count == 1
        # Pas d'alerte dock requise si la notification système a réussi
        assert service.last_alert_widget is None


def test_notify_if_background_system_mode_fallback_when_unsupported(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    SettingsService.set("notifications/system_mode", NotificationMode.SYSTEM.value, category="general")
    with patch.object(service, "is_window_active", return_value=False), patch.object(service, "_supports_system_tray_messages", return_value=False):
        handled = service.notify_if_background(dummy_window, "Import terminé", "4 documents ingérés")
        assert handled is True
        # Repli gracieux sur l'alerte dock/taskbar
        assert service.last_alert_widget is dummy_window


def test_notify_if_background_system_mode_fallback_on_exception(dummy_window: QWidget):
    service = SystemNotificationService.get_instance()
    SettingsService.set("notifications/system_mode", NotificationMode.SYSTEM.value, category="general")
    with (
        patch.object(service, "is_window_active", return_value=False),
        patch.object(service, "_supports_system_tray_messages", return_value=True),
        patch.object(service, "_emit_system_tray_message", side_effect=RuntimeError("OS Notification Error")),
    ):
        handled = service.notify_if_background(dummy_window, "Import terminé", "4 documents ingérés")
        assert handled is True
        # Doit quand même déclencher le repli
        assert service.last_alert_widget is dummy_window
