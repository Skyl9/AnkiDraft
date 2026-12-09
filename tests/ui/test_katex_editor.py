from __future__ import annotations

import pytest
from PySide6.QtWidgets import QTextBrowser

from ankidraft.ui.widgets.katex_editor import KaTeXEditor

pytestmark = pytest.mark.ui


def test_katex_editor_uses_headless_preview_when_webengine_is_mocked(qtbot, monkeypatch) -> None:
    monkeypatch.setenv("ANKIDRAFT_MOCK_WEBENGINE", "1")
    editor = KaTeXEditor()
    qtbot.addWidget(editor)

    assert isinstance(editor.preview, QTextBrowser)
    editor.preview.setHtmlSafe("<p>Aperçu local</p>")
    assert "Aperçu local" in editor.preview.toPlainText()
