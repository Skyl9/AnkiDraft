"""Notifications de bureau natives et alertes de premier plan pour AnkiDraft."""

from __future__ import annotations

import base64
import enum
import importlib
import importlib.util
import json
import logging
import os
import shutil
import subprocess  # nosec B404 - commandes OS à arguments fixes, shell désactivé et timeout borné.
import sys
import threading
import uuid
from typing import TYPE_CHECKING, Any, Protocol, TypedDict

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from ankidraft.services.settings_service import SettingsService
from ankidraft.utils.environment import AppEnvironment, get_current_environment
from ankidraft.utils.event_bus import NotificationActivationRequestedEvent, event_bus
from ankidraft.utils.i18n import tr

if TYPE_CHECKING:
    from PySide6.QtWidgets import QSystemTrayIcon, QWidget

logger = logging.getLogger(__name__)


class NotificationMode(enum.StrEnum):
    """Modes de notification système lorsque la fenêtre est en arrière-plan."""

    SYSTEM = "system"
    DOCK_ONLY = "dock_only"
    DISABLED = "disabled"


class OSNotificationPayload(TypedDict, total=False):
    """Données transmises à un backend de notifications système."""

    title: str
    message: str
    level: str
    category: str
    nav_target: dict[str, Any] | None


class OSNotificationBackend(Protocol):
    """Interface minimale d'un adaptateur de notifications système."""

    def send(self, payload: OSNotificationPayload) -> bool:
        """Envoie une notification ou retourne ``False`` si le backend échoue."""


class MacOSUNBackend:
    """Backend macOS pour les applications bundle disposant de UserNotifications."""

    def __init__(self, service: SystemNotificationService) -> None:
        self._service = service
        self._center: Any = None
        self._delegate: Any = None
        self._permission_requested = False
        self._permission_resolved = False
        self._permission_granted = False
        self._pending_notifications: list[OSNotificationPayload] = []

    @classmethod
    def is_available(cls) -> bool:
        """Indique si le processus a un bundle identifié et PyObjC disponible."""
        try:
            foundation = importlib.import_module("Foundation")
            importlib.import_module("UserNotifications")
            bundle_id = foundation.NSBundle.mainBundle().bundleIdentifier()
            return bool(bundle_id)
        except (ImportError, AttributeError, RuntimeError):
            return False

    def _load_framework(self) -> None:
        if self._center is not None:
            return
        foundation = importlib.import_module("Foundation")
        notifications = importlib.import_module("UserNotifications")
        self._center = notifications.UNUserNotificationCenter.currentNotificationCenter()
        service = self._service

        def _did_receive_notification(
            _delegate: Any,
            _center: Any,
            response: Any,
            completion_handler: Any,
        ) -> None:
            request = response.notification().request()
            content = request.content()
            user_info = dict(content.userInfo() or {})
            service._handle_notification_clicked(user_info)
            completion_handler()

        delegate_class: Any = type(
            "AnkiDraftNotificationDelegate",
            (foundation.NSObject,),
            {"userNotificationCenter_didReceiveNotificationResponse_withCompletionHandler_": _did_receive_notification},
        )
        self._delegate = delegate_class.alloc().init()
        self._center.setDelegate_(self._delegate)

    def request_permission(self) -> bool:
        """Demande l'autorisation macOS de façon asynchrone, uniquement à la demande."""
        if self._permission_requested:
            return self._permission_granted if self._permission_resolved else True
        self._permission_requested = True
        try:
            self._load_framework()
            notifications = importlib.import_module("UserNotifications")
            options = notifications.UNAuthorizationOptionAlert | notifications.UNAuthorizationOptionSound | notifications.UNAuthorizationOptionBadge

            def _permission_result(granted: bool, error: Any) -> None:
                self._permission_granted = bool(granted and error is None)
                self._permission_resolved = True
                pending = self._pending_notifications
                self._pending_notifications = []
                if self._permission_granted:
                    for pending_payload in pending:
                        self._send_authorized(pending_payload)

            self._center.requestAuthorizationWithOptions_completionHandler_(options, _permission_result)
            return True
        except (ImportError, AttributeError, RuntimeError) as err:
            self._permission_resolved = True
            self._permission_granted = False
            self._pending_notifications.clear()
            logger.warning("Impossible de demander l'autorisation des notifications macOS : %s", err)
            return False

    def send(self, payload: OSNotificationPayload) -> bool:
        if self._permission_resolved and not self._permission_granted:
            return False
        if not self._permission_requested or not self._permission_resolved:
            self._pending_notifications.append(payload)
            if not self._permission_requested:
                return self.request_permission()
            return True
        return self._send_authorized(payload)

    def _send_authorized(self, payload: OSNotificationPayload) -> bool:
        try:
            self._load_framework()
            notifications = importlib.import_module("UserNotifications")
            content = notifications.UNMutableNotificationContent.alloc().init()
            content.setTitle_(payload.get("title", "AnkiDraft"))
            content.setBody_(payload.get("message", ""))
            content.setThreadIdentifier_(payload.get("category", "system"))
            nav_target = payload.get("nav_target") or {}
            content.setUserInfo_(dict(nav_target))
            request = notifications.UNNotificationRequest.requestWithIdentifier_content_trigger_(str(uuid.uuid4()), content, None)
            self._center.addNotificationRequest_withCompletionHandler_(request, None)
            return True
        except (ImportError, AttributeError, RuntimeError, TypeError) as err:
            logger.warning("Échec de la notification UserNotifications : %s", err)
            return False


class MacOSOsascriptBackend:
    """Backend macOS sans bundle, utilisant l'outil système osascript."""

    @classmethod
    def is_available(cls) -> bool:
        return shutil.which("osascript") is not None

    @staticmethod
    def _escape_applescript(value: str) -> str:
        """Échappe les caractères AppleScript pouvant modifier la commande."""
        return value.replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")

    def send(self, payload: OSNotificationPayload) -> bool:
        osascript_path = shutil.which("osascript")
        if osascript_path is None:
            return False
        title = self._escape_applescript(payload.get("title", "AnkiDraft"))
        message = self._escape_applescript(payload.get("message", ""))
        script = f'display notification "{message}" with title "{title}"'
        try:
            subprocess.run([osascript_path, "-e", script], check=True, capture_output=True, text=True, timeout=2, shell=False)  # nosec B603 - binaire résolu, arguments contrôlés, shell désactivé.
            return True
        except (OSError, subprocess.SubprocessError) as err:
            logger.warning("Échec de la notification osascript : %s", err)
            return False


class WindowsToastBackend:
    """Backend Windows basé sur le paquet conditionnel winotify."""

    def __init__(self, service: SystemNotificationService) -> None:
        self._service = service
        self._notifier: Any = None
        self._notifier_started = False

    @staticmethod
    def dispatch_protocol_launch() -> dict[str, Any] | None:
        """Relaye un clic à l'instance ouverte ou retourne sa cible au démarrage à froid."""
        if sys.platform != "win32" or len(sys.argv) < 2 or not sys.argv[1].lower().startswith("ankidraft:"):
            return None
        callback_name = sys.argv[1].partition(":")[2]
        if not callback_name.startswith("activate_"):
            return None
        encoded_target = callback_name.removeprefix("activate_")
        if len(encoded_target) > 4096:
            return None
        try:
            padded_target = encoded_target + "=" * (-len(encoded_target) % 4)
            target_value = json.loads(base64.urlsafe_b64decode(padded_target).decode("utf-8"))
            if not isinstance(target_value, dict) or not isinstance(target_value.get("view_id"), str):
                return None
            data = target_value.get("data")
            if data is not None and not isinstance(data, dict):
                return None
            winotify = importlib.import_module("winotify")
            registry = winotify.Registry(app_id="AnkiDraft", executable=sys.executable, script_path=sys.argv[0])
            notifier = winotify.Notifier(registry)
            if not hasattr(notifier, "listener"):
                # L'instance active est relayée puis termine via winotify. Sans instance
                # active, retirer le protocole avant le démarrage normal de l'interface.
                sys.argv.pop(1)
            return target_value
        except (ImportError, OSError, RuntimeError) as err:
            logger.warning("Impossible de relayer le clic de notification Windows : %s", err)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as err:
            logger.warning("Cible de notification Windows invalide : %s", err)
        return None

    @staticmethod
    def _encode_nav_target(nav_target: dict[str, Any]) -> str:
        """Encode la cible dans un nom de callback compatible avec le protocole winotify."""
        raw_target = json.dumps(nav_target, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        encoded_target = base64.urlsafe_b64encode(raw_target).decode("ascii").rstrip("=")
        return f"activate_{encoded_target}"

    @classmethod
    def is_available(cls) -> bool:
        return importlib.util.find_spec("winotify") is not None

    def send(self, payload: OSNotificationPayload) -> bool:
        try:
            winotify = importlib.import_module("winotify")
            if self._notifier is None:
                registry = winotify.Registry(app_id="AnkiDraft", executable=sys.executable, script_path=sys.argv[0])
                self._notifier = winotify.Notifier(registry)
            nav_target = payload.get("nav_target")
            callback: Any = ""
            if nav_target:

                def _activate() -> None:
                    self._service._handle_notification_clicked(nav_target)

                _activate.__name__ = self._encode_nav_target(nav_target)
                callback = self._notifier.register_callback(_activate)
            if not self._notifier_started:
                self._notifier.start()
                self._notifier_started = True
            notification = self._notifier.create_notification(
                title=payload.get("title", "AnkiDraft"),
                msg=payload.get("message", ""),
                launch=callback,
            )
            # winotify expose ces attributs dans son XML Toast, sans option de constructeur.
            category = payload.get("category", "system")
            notification.tag = category
            notification.group = category
            notification.show()
            return True
        except (ImportError, AttributeError, OSError, RuntimeError) as err:
            logger.warning("Échec de la notification Windows : %s", err)
            return False


class LinuxDBusBackend:
    """Backend Linux via notify-send avec les hints freedesktop usuels."""

    def __init__(self, service: SystemNotificationService) -> None:
        self._service = service

    @classmethod
    def is_available(cls) -> bool:
        return shutil.which("notify-send") is not None

    def send(self, payload: OSNotificationPayload) -> bool:
        notify_send_path = shutil.which("notify-send")
        if notify_send_path is None:
            return False
        urgency = {"error": "critical", "warning": "normal", "success": "low", "info": "low"}.get(payload.get("level", "info"), "low")
        category = payload.get("category", "system")
        command = [
            notify_send_path,
            "--app-name=AnkiDraft",
            f"--urgency={urgency}",
            "--hint=string:desktop-entry:ankidraft",
            f"--hint=string:x-canonical-private-synchronous:{category}",
        ]
        nav_target = payload.get("nav_target")
        if nav_target:
            command.extend([f"--action=default={tr('Ouvrir')}", "--wait"])
        command.extend([payload.get("title", "AnkiDraft"), payload.get("message", "")])
        try:
            if nav_target:
                process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=False)  # nosec B603 - binaire résolu et arguments séparés; attente isolée dans un thread démon.
                threading.Thread(target=self._wait_for_activation, args=(process, nav_target), daemon=True).start()
                return True
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=2, shell=False)  # nosec B603 - binaire résolu, arguments séparés, shell désactivé.
            return True
        except (OSError, subprocess.SubprocessError) as err:
            logger.warning("Échec de la notification Linux : %s", err)
            return False

    def _wait_for_activation(self, process: subprocess.Popen[str], nav_target: dict[str, Any]) -> None:
        try:
            action, _error = process.communicate()
            if action and action.strip() == "default":
                self._service._handle_notification_clicked(nav_target)
        except OSError as err:
            logger.debug("Lecture de l'action de notification Linux impossible : %s", err)


class QtTrayFallbackBackend:
    """Dernier backend de notification, fourni par l'icône de plateau Qt."""

    def __init__(self, service: SystemNotificationService) -> None:
        self._service = service

    def send(self, payload: OSNotificationPayload) -> bool:
        if not self._service._supports_system_tray_messages():
            return False
        self._service._emit_system_tray_message(payload.get("title", ""), payload.get("message", ""))
        return True


class SystemNotificationService:
    """Gestionnaire unifié des notifications système et alertes de focus."""

    SETTINGS_KEY: str = "notifications/system_mode"
    _instance: SystemNotificationService | None = None

    def __init__(self) -> None:
        self._tray_icon: QSystemTrayIcon | None = None
        self._backend: OSNotificationBackend | None = None
        self._unread_background_count = 0
        self._last_nav_target: dict[str, Any] | None = None
        self.last_notification: tuple[str, str] | None = None
        self.last_notification_category: str = "system"
        self.last_notification_nav_target: dict[str, Any] | None = None
        self.last_alert_widget: QWidget | None = None

    @classmethod
    def get_instance(cls) -> SystemNotificationService:
        """Retourne l'instance singleton du service."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def reset_state_for_testing(self) -> None:
        """Réinitialise l'état interne pour les tests automatisés."""
        self.last_notification = None
        self.last_notification_category = "system"
        self.last_notification_nav_target = None
        self.last_alert_widget = None
        self._unread_background_count = 0
        self._last_nav_target = None
        self._backend = None

    def is_app_foreground(self, host_window: QWidget | None = None) -> bool:
        """Détecte le focus applicatif, y compris celui d'une boîte modale."""
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            return False
        active_window = app.activeWindow()
        if active_window is None:
            return False
        if host_window is not None and (host_window.isMinimized() or not host_window.isVisible()):
            return active_window is not host_window
        return True

    def is_window_active(self, host_window: QWidget | None) -> bool:
        """Conserve le contrat historique utilisé par les extensions existantes."""
        if host_window is None:
            return False
        app = QApplication.instance()
        if not isinstance(app, QApplication) or app.activeWindow() is None:
            return False
        try:
            return bool(host_window.isActiveWindow())
        except RuntimeError as err:
            logger.debug("Erreur lors de la vérification isActiveWindow() : %s", err)
            return False

    def _is_testing_environment(self) -> bool:
        """Détecte les tests et l'exécution Qt sans interface réelle."""
        return bool(
            get_current_environment() == AppEnvironment.TESTING
            or (os.environ.get("ANKIDRAFT_ENV") or os.environ.get("ANKIFORGE_ENV")) == "testing"
            or os.environ.get("QT_QPA_PLATFORM") == "offscreen"
            or "PYTEST_CURRENT_TEST" in os.environ
        )

    def _supports_system_tray_messages(self) -> bool:
        """Vérifie si l'icône de plateau Qt peut afficher des messages."""
        from PySide6.QtWidgets import QSystemTrayIcon

        return bool(QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages())

    def _show_tray_message(self, title: str, message: str) -> None:
        self.last_notification = (title, message)
        if self._is_testing_environment():
            return
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            return
        if self._tray_icon is None:
            from PySide6.QtWidgets import QSystemTrayIcon

            self._tray_icon = QSystemTrayIcon(parent=app)
            icon = app.windowIcon()
            if not icon.isNull():
                self._tray_icon.setIcon(icon)
            self._tray_icon.messageClicked.connect(self._handle_last_notification_clicked)
            self._tray_icon.show()
        self._tray_icon.showMessage(title, message)

    def _emit_system_tray_message(self, title: str, message: str) -> None:
        """Compatibilité avec les anciens tests et extensions internes."""
        self._show_tray_message(title, message)

    def _emit_dock_or_taskbar_alert(self, host_window: QWidget | None) -> None:
        """Active un signal visuel non-intrusif sur le Dock ou la barre des tâches."""
        self.last_alert_widget = host_window
        if not self._is_testing_environment() and host_window is not None:
            QApplication.alert(host_window, 0)

    def _resolve_backend(self) -> OSNotificationBackend:
        """Sélectionne le backend natif disponible pour la plateforme courante."""
        if sys.platform == "darwin":
            if MacOSUNBackend.is_available():
                return MacOSUNBackend(self)
            if MacOSOsascriptBackend.is_available():
                return MacOSOsascriptBackend()
        elif sys.platform == "win32" and WindowsToastBackend.is_available():
            return WindowsToastBackend(self)
        elif sys.platform.startswith("linux") and LinuxDBusBackend.is_available():
            return LinuxDBusBackend(self)
        return QtTrayFallbackBackend(self)

    def _get_backend(self) -> OSNotificationBackend:
        if self._backend is None:
            self._backend = self._resolve_backend()
        return self._backend

    def _send_with_fallback(self, payload: OSNotificationPayload) -> bool:
        """Essaie les backends natifs disponibles avant le tray Qt."""
        backend = self._get_backend()
        if backend.send(payload):
            return True
        fallback_backends: list[OSNotificationBackend] = []
        if isinstance(backend, MacOSUNBackend) and MacOSOsascriptBackend.is_available():
            fallback_backends.append(MacOSOsascriptBackend())
        if not isinstance(backend, QtTrayFallbackBackend):
            fallback_backends.append(QtTrayFallbackBackend(self))
        return any(fallback_backend.send(payload) for fallback_backend in fallback_backends)

    def _apply_badge_number(self, count: int) -> None:
        app = QGuiApplication.instance()
        if app is not None and hasattr(app, "setBadgeNumber"):
            app.setBadgeNumber(count)
            return
        if sys.platform == "darwin":
            try:
                appkit = importlib.import_module("AppKit")
                appkit.NSApp().dockTile().setBadgeLabel_(str(count) if count else "")
            except (ImportError, AttributeError, RuntimeError) as err:
                logger.debug("Badge Dock macOS indisponible : %s", err)

    def _increment_unread_badge(self) -> None:
        self._unread_background_count += 1
        self._apply_badge_number(self._unread_background_count)

    def clear_unread_badge(self) -> None:
        """Efface le compteur de notifications non lues du Dock ou de la barre des tâches."""
        self._unread_background_count = 0
        self._apply_badge_number(0)

    def _handle_notification_clicked(self, nav_target: dict[str, Any] | None) -> None:
        """Publie une activation navigable, y compris depuis un callback OS hors thread Qt."""
        target = nav_target or {}
        view_id = target.get("view_id", "")
        data = target.get("data")
        if not isinstance(view_id, str) or not isinstance(data, dict):
            data = None
        event_bus.publish(NotificationActivationRequestedEvent(view_id=view_id if isinstance(view_id, str) else "", data=data))

    def _handle_last_notification_clicked(self) -> None:
        self._handle_notification_clicked(self._last_nav_target)

    def request_os_permission(self) -> bool:
        """Demande l'autorisation native à la demande, sans popup pendant les tests."""
        if self._is_testing_environment():
            return True
        backend = self._get_backend()
        if isinstance(backend, MacOSUNBackend):
            return backend.request_permission()
        return True

    def send_test_notification(self, mode_override: NotificationMode | None = None) -> bool:
        """Envoie une notification de test, sans action système en environnement de test."""
        if self._is_testing_environment():
            return False
        mode = mode_override or NotificationMode.SYSTEM
        if mode == NotificationMode.DISABLED:
            return False
        self.request_os_permission()
        if mode == NotificationMode.DOCK_ONLY:
            self._emit_dock_or_taskbar_alert(None)
            return True
        payload: OSNotificationPayload = {
            "title": "AnkiDraft",
            "message": tr("Les notifications sont configurées."),
            "level": "info",
            "category": "system",
        }
        if self._send_with_fallback(payload):
            self.last_notification = (payload["title"], payload["message"])
            return True
        self._emit_dock_or_taskbar_alert(None)
        return False

    def notify_if_background(
        self,
        host_window: QWidget | None,
        title: str,
        message: str,
        *,
        level: str = "info",
        category: str = "system",
        nav_target: dict[str, Any] | None = None,
    ) -> bool:
        """Notifie l'utilisateur en arrière-plan et retourne si une action a été traitée."""
        if self.is_app_foreground(host_window) or self.is_window_active(host_window):
            return False
        raw_mode = SettingsService.get(self.SETTINGS_KEY, NotificationMode.SYSTEM.value)
        try:
            mode = NotificationMode(str(raw_mode).lower().strip())
        except ValueError:
            mode = NotificationMode.SYSTEM
        if mode == NotificationMode.DISABLED:
            return False

        self.last_notification_category = category
        self.last_notification_nav_target = nav_target
        self._last_nav_target = nav_target
        if mode == NotificationMode.DOCK_ONLY:
            self._emit_dock_or_taskbar_alert(host_window)
            self._increment_unread_badge()
            return True

        payload: OSNotificationPayload = {"title": title, "message": message, "level": level, "category": category, "nav_target": nav_target}
        if self._is_testing_environment():
            # Le chemin de test conserve les crochets historiques sans contacter l'OS.
            if self._supports_system_tray_messages():
                try:
                    self._emit_system_tray_message(title, message)
                except Exception as err:
                    logger.warning("Échec du message tray simulé : %s", err)
                    self._emit_dock_or_taskbar_alert(host_window)
            else:
                self._emit_dock_or_taskbar_alert(host_window)
            self._increment_unread_badge()
            return True

        if self._send_with_fallback(payload):
            self.last_notification = (title, message)
            self._increment_unread_badge()
            return True
        logger.info("Aucun backend natif disponible, repli vers l'alerte de fenêtre")
        self._emit_dock_or_taskbar_alert(host_window)
        self._increment_unread_badge()
        return True
