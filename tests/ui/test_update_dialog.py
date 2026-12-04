from pathlib import Path
from unittest.mock import patch

import pytest
from pytestqt.qtbot import QtBot

from ankidraft.services.update_checker import UpdateInfo
from ankidraft.ui.components.topbar import TopBar
from ankidraft.ui.dialogs.update_dialog import UpdateDialog

pytestmark = pytest.mark.ui


def test_update_dialog_creation(qtbot: QtBot) -> None:
    """Vérifie l'initialisation et le contenu de la boîte de dialogue UpdateDialog."""
    info = UpdateInfo(
        version="0.3.0",
        title="AnkiDraft 0.3.0",
        release_notes="## Améliorations\n- Vitesse de compilation x2",
        html_url="https://github.com/Skyl9/AnkiDraft/releases/tag/v0.3.0",
        published_at="2026-09-01T08:00:00Z",
    )
    dialog = UpdateDialog(info)
    qtbot.addWidget(dialog)

    assert "v0.3.0" in dialog.windowTitle()
    assert "Améliorations" in dialog.notes_browser.toPlainText()


def test_update_dialog_disables_download_for_pacman_install(qtbot: QtBot) -> None:
    """La boîte de mise à jour ne démarre pas de téléchargement pour une installation pacman."""
    info = UpdateInfo(
        version="0.3.0",
        title="AnkiDraft 0.3.0",
        release_notes="Notes",
        html_url="https://github.com/Skyl9/AnkiDraft/releases/tag/v0.3.0",
        published_at="2026-09-01T08:00:00Z",
        assets=[{"name": "AnkiDraft-x86_64.AppImage", "browser_download_url": "https://github.com/Skyl9/AnkiDraft/update.AppImage"}],
    )
    with patch("ankidraft.services.auto_updater.is_pacman_managed", return_value=True):
        dialog = UpdateDialog(info)
    qtbot.addWidget(dialog)

    assert not dialog.action_btn.isEnabled()
    assert "pacman" in dialog.action_btn.toolTip().lower()

    with patch("ankidraft.ui.dialogs.update_dialog.UpdateDownloaderWorker") as downloader:
        dialog._on_start_download()

    downloader.assert_not_called()


def test_topbar_update_badge_display(qtbot: QtBot) -> None:
    """Vérifie que la TopBar affiche le badge lors de la réception d'une mise à jour."""
    topbar = TopBar()
    qtbot.addWidget(topbar)
    topbar.show()

    assert topbar.update_btn.isHidden() is True

    info = UpdateInfo(
        version="0.3.0",
        title="AnkiDraft 0.3.0",
        release_notes="Nouvelle version",
        html_url="https://github.com/Skyl9/AnkiDraft/releases/tag/v0.3.0",
        published_at="2026-09-01T08:00:00Z",
    )
    topbar.set_update_available(info)

    assert topbar.update_btn.isVisible() is True
    assert "v0.3.0" in topbar.update_btn.text()


def test_update_dialog_download_ui_transitions(qtbot: QtBot, tmp_path: Path) -> None:
    """Vérifie la transition des états visuels lors de la progression du téléchargement."""
    info = UpdateInfo(
        version="0.3.0",
        title="AnkiDraft 0.3.0",
        release_notes="Notes",
        html_url="https://github.com/Skyl9/AnkiDraft/releases/tag/v0.3.0",
        published_at="2026-09-01T08:00:00Z",
        assets=[{"name": "AnkiDraft-macos-arm64.dmg", "browser_download_url": "https://example.com/dmg"}],
    )
    dialog = UpdateDialog(info)
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.progress_container.isVisible() is False

    # Simulation d'un événement de progression
    dialog._on_download_progress(50, 50 * 1024 * 1024, 100 * 1024 * 1024)
    assert dialog.progress_bar.value() == 50
    assert "50.0 Mo" in dialog.progress_status_lbl.text()

    # Simulation de la fin de téléchargement
    dummy_dest = tmp_path / "AnkiDraft-macos-arm64.dmg"
    dummy_dest.write_bytes(b"content")
    dialog._on_download_finished(dummy_dest, "abcdef1234567890")
    assert dialog.progress_bar.value() == 100
    assert "Téléchargement vérifié" in dialog.progress_status_lbl.text() or "Téléchargé avec succès" in dialog.progress_status_lbl.text()


def test_update_dialog_download_failure_transition(qtbot: QtBot) -> None:
    """Vérifie l'affichage de l'état d'erreur de sécurité en cas d'échec de vérification cryptographique."""
    info = UpdateInfo(
        version="0.3.0",
        title="AnkiDraft 0.3.0",
        release_notes="Notes",
        html_url="https://github.com/Skyl9/AnkiDraft/releases/tag/v0.3.0",
        published_at="2026-09-01T08:00:00Z",
    )
    dialog = UpdateDialog(info)
    qtbot.addWidget(dialog)
    dialog.show()

    dialog._on_download_failed("Échec de validation cryptographique : la signature officielle d'AnkiDraft est invalide ou corrompue.")
    assert "Échec de validation cryptographique" in dialog.progress_status_lbl.text()
    assert dialog.action_btn.text() == "Réessayer"
    assert dialog.action_btn.isEnabled() is True


def test_update_dialog_explains_when_no_installable_asset_matches(qtbot: QtBot) -> None:
    info = UpdateInfo(
        version="0.3.0",
        title="AnkiDraft 0.3.0",
        release_notes="Notes",
        html_url="https://github.com/Skyl9/AnkiDraft/releases/tag/v0.3.0",
        published_at="2026-09-01T08:00:00Z",
        assets=[{"name": "ankidraft-windows-arm64.zip", "browser_download_url": "https://github.com/Skyl9/AnkiDraft/download.zip"}],
    )
    dialog = UpdateDialog(info)
    qtbot.addWidget(dialog)

    with patch("ankidraft.services.auto_updater.platform.system", return_value="Linux"), patch(
        "ankidraft.ui.dialogs.update_dialog.QDesktopServices.openUrl"
    ) as open_url:
        dialog._on_start_download()

    assert not dialog.progress_container.isHidden()
    assert "Aucun programme d'installation adapté" in dialog.progress_status_lbl.text()
    assert not dialog.action_btn.isEnabled()
    open_url.assert_not_called()
