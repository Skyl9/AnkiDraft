# tests/conftest.py
import contextlib
import os
import sys
from collections.abc import Callable

import pytest
from peewee import SqliteDatabase

# Keep CI's Xvfb/xcb backend when it is explicitly configured. Local headless
# runs still default to offscreen when no display backend was provided.
# Ces variables DOIVENT être définies AVANT tout import d'ankidraft.*, car
# ankidraft.database.base appelle get_default_db_path() -> get_current_environment()
# dès l'import et met _current_env en cache pour tout le processus.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu --disable-software-rasterizer --offscreen --disable-dev-shm-usage")
os.environ.setdefault("ANKIFORGE_MOCK_WEBENGINE", "1")
os.environ.setdefault("ANKIFORGE_ENV", "testing")

# Neutralise le trousseau OS durant les tests : aucun accès au Keychain/Credential
# Manager CI, et le code refuse alors toute persistance de clé en clair (sécurité).
with contextlib.suppress(Exception):
    import keyring
    from keyring.backends import fail

    keyring.set_keyring(fail.Keyring())

from ankidraft.database.models import (
    AuditRecordModel,
    CardModel,
    DeckModel,
    DocumentChunkModel,
    DocumentModel,
    DocumentPageModel,
    EmbeddingCacheModel,
    FlagDefinitionModel,
    FolderModel,
    IgnoredDuplicateModel,
    LinterRuleModel,
    LLMConfigModel,
    MediaModel,
    NoteChunkLinkModel,
    NoteModel,
    NoteTypeModel,
    NoteVersionModel,
    PersonaFolderModel,
    PersonaModel,
    PersonaVersionModel,
    PipelineModel,
    PipelineRunModel,
    PipelineStepModel,
    ProfileFlagLabelModel,
    PythonToolModel,
    SettingModel,
    StagedBundleModel,
    StagedPatchModel,
    TokenUsageModel,
    db,
)


def _ensure_windows_offscreen_fontdir() -> None:
    """Expose Segoe UI et Consolas au plugin Qt offscreen sous Windows.

    Sous Windows, ``QT_QPA_PLATFORM=offscreen`` utilise ``QFreeTypeFontDatabase`` au lieu
    de ``QWindowsFontDatabase``. Sans ``QT_QPA_FONTDIR``, aucune police TrueType n'est
    chargée et Qt bascule sur une métrique de secours surdimensionnée (~12 px/caractère).
    On copie uniquement les fichiers TrueType essentiels dans un cache temporaire léger
    pour éviter d'analyser des centaines de polices système (et d'anciens ``.fon``).
    """
    if sys.platform != "win32" or os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        return
    if "QT_QPA_FONTDIR" in os.environ:
        return

    import shutil
    import tempfile
    from pathlib import Path

    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    if not win_fonts.is_dir():
        return

    cache_dir = Path(tempfile.gettempdir()) / "ankidraft_win_offscreen_fonts"
    cache_dir.mkdir(parents=True, exist_ok=True)

    font_files = (
        "segoeui.ttf",
        "segoeuib.ttf",
        "segoeuii.ttf",
        "segoeuiz.ttf",
        "segoeuil.ttf",
        "segoeuisl.ttf",
        "seguisb.ttf",
        "consola.ttf",
        "consolab.ttf",
        "arial.ttf",
        "arialbd.ttf",
    )
    copied_any = False
    for fname in font_files:
        src = win_fonts / fname
        dst = cache_dir / fname
        if src.is_file():
            if not dst.is_file():
                tmp_dst = cache_dir / f".{fname}.{os.getpid()}.tmp"
                with contextlib.suppress(OSError):
                    shutil.copy2(src, tmp_dst)
                    os.replace(tmp_dst, dst)
            if dst.is_file():
                copied_any = True

    if copied_any:
        os.environ["QT_QPA_FONTDIR"] = str(cache_dir)


_ensure_windows_offscreen_fontdir()

# Document Marker typique (fixture partagée) : un sommaire dont les entrées sont
# balisées comme des titres Markdown, suivi du corps réel des chapitres sous les
# MÊMES titres — la collision à laquelle le ticket P1 s'applique.
# Fichier audio MP3 minimalement et structurellement valide (ID3v2.3 + 10 trames MPEG-1 Layer 3)
# Garanti sans avertissement de détection tronquée FFmpeg ("Format mp3 detected with low score").
MINIMAL_VALID_MP3_BYTES = b"ID3\x03\x00\x00\x00\x00\x00\x00" + ((b"\xff\xfb\x90\xc4" + b"\x00" * 413) * 10)

MARKER_TOC_PAGINATED = "\n".join(
    [
        "{0}------------------------------------------------",
        "# Polycopié de Statistiques",
        "",
        "Page de couverture du polycopié.",
        "",
        "{1}------------------------------------------------",
        "# Sommaire",
        "",
        "## 1 - Introduction aux données",
        "",
        "## 2 - Statistiques descriptives",
        "",
        "## 3 - Probabilités",
        "",
        "{4}------------------------------------------------",
        "# 1 - Introduction aux données",
        "",
        "Une variable aléatoire est une fonction qui associe chaque issue d'une expérience "
        "aléatoire à une valeur numérique. Elle est décrite par une fonction de répartition "
        "croissante qui converge vers l'unité en l'infini du support.",
        "",
        "# 2 - Statistiques descriptives",
        "",
        "La moyenne arithmétique est la somme des valeurs divisée par le nombre d'observations. La variance mesure la dispersion autour de cette moyenne et l'écart-type en est la racine.",
    ]
)

# Même document sans les marqueurs de page : pour les consommateurs Markdown.
MARKER_TOC_PLAIN = (
    MARKER_TOC_PAGINATED.replace("{0}------------------------------------------------\n", "")
    .replace("{1}------------------------------------------------\n", "")
    .replace("{4}------------------------------------------------\n", "")
)


FORBIDDEN_GLYPHS = ("✅", "⚠️", "🛑", "⏭️", "🔀", "➡️", "↳", "📄", "📑", "📦")


@pytest.fixture
def contains_forbidden_glyph() -> Callable[[str], bool]:
    """Détecte les emojis et pictogrammes interdits dans un texte d'interface.

    La règle du dépôt est « icônes Phosphor, zéro emoji texte » (DESIGN.md). Ce contrôle
    est donc factorisé ici : deux copies de la même liste finiraient fatalement par
    diverger, et un test vert sur une liste incomplète ne prouve rien.
    """
    forbidden = tuple(FORBIDDEN_GLYPHS)

    def _contains(text: str) -> bool:
        return any(ch in text for ch in forbidden) or any(ord(ch) > 10000 for ch in text)

    return _contains


@pytest.fixture(scope="session")
def marker_toc_paginated() -> str:
    """Markdown Marker paginé dont le sommaire duplique les titres du corps de cours."""
    return MARKER_TOC_PAGINATED


@pytest.fixture(scope="session")
def marker_toc_plain() -> str:
    """Variante non paginée du même document (consommateurs Markdown)."""
    return MARKER_TOC_PLAIN


@pytest.fixture(scope="session")
def minimal_valid_mp3_bytes() -> bytes:
    """Binaire MP3 minimalement et structurellement valide pour les tests audio."""
    return MINIMAL_VALID_MP3_BYTES


@pytest.fixture
def minimal_valid_mp3_path(tmp_path: os.PathLike) -> Callable[[str], str]:
    """Fabrique un fichier temporaire .mp3 valide sans warning FFmpeg."""
    from pathlib import Path

    def _create(filename: str = "valid_sample.mp3") -> str:
        target = Path(tmp_path) / filename
        target.write_bytes(MINIMAL_VALID_MP3_BYTES)
        return str(target)

    return _create


@pytest.fixture(autouse=True)
def _application_test_environment(request: pytest.FixtureRequest) -> None:
    """Conserve l'isolation historique sauf pour les tests explicitement vérifiés purs."""
    if request.node.get_closest_marker("pure") is None:
        request.getfixturevalue("mock_db")
        # Le nettoyage doit être le dernier fixture initialisé : pytest le démontera
        # avant mock_db, donc les widgets et workers Qt ne peuvent plus utiliser SQLite
        # quand la fixture commence à supprimer ses tables.
        request.getfixturevalue("cleanup_qt_widgets")


@pytest.fixture
def mock_db():
    """Isole les modèles et les préférences dans l'environnement de test."""
    # On crée une base en mémoire partagée entre threads pour supporter QThreadPool (isolée par worker xdist)
    worker_id = os.environ.get("PYTEST_XDIST_WORKER", "master")
    db_uri = f"file:memdb_test_{worker_id}?mode=memory&cache=shared"
    test_db = SqliteDatabase(db_uri, uri=True)
    db.init(db_uri, uri=True)

    # On liste TOUTES les tables de l'application
    models = [
        DeckModel,
        NoteTypeModel,
        NoteModel,
        CardModel,
        NoteVersionModel,
        PersonaFolderModel,
        PersonaModel,
        PersonaVersionModel,
        PipelineModel,
        PipelineRunModel,
        PipelineStepModel,
        PythonToolModel,
        FolderModel,
        DocumentModel,
        DocumentPageModel,
        IgnoredDuplicateModel,
        LLMConfigModel,
        MediaModel,
        DocumentChunkModel,
        NoteChunkLinkModel,
        EmbeddingCacheModel,
        LinterRuleModel,
        AuditRecordModel,
        SettingModel,
        TokenUsageModel,
        StagedBundleModel,
        StagedPatchModel,
        FlagDefinitionModel,
        ProfileFlagLabelModel,
    ]

    # On force Peewee à utiliser cette fausse base plutôt que le fichier .db réel
    test_db.bind(models, bind_refs=False, bind_backrefs=False)

    test_db.connect()
    test_db.execute_sql("PRAGMA foreign_keys = ON;")  # <-- INDISPENSABLE POUR TESTER LES CASCADES
    test_db.create_tables(models)

    # Peuplement des définitions de drapeaux de référence (requises par FlagService)
    for idx, (name, color_hex, customizable) in enumerate(
        [
            ("Aucun", "transparent", False),
            ("Rouge", "#ef4444", True),
            ("Orange", "#f97316", True),
            ("Vert", "#10b981", True),
            ("Bleu", "#3b82f6", True),
            ("Rose", "#ec4899", True),
            ("Turquoise", "#06b6d4", True),
            ("Violet", "#a855f7", True),
        ]
    ):
        FlagDefinitionModel.insert(
            value=idx,
            name=name,
            color_hex=color_hex,
            is_customizable=customizable,
            sort_order=idx,
        ).execute()
    with contextlib.suppress(Exception):
        test_db.execute_sql("""
            CREATE VIRTUAL TABLE IF NOT EXISTS note_fts USING fts5(
                note_id UNINDEXED,
                deck_id UNINDEXED,
                fields_text,
                tags,
                tokenize = 'unicode61 remove_diacritics 2'
            );
        """)

    with contextlib.suppress(Exception):
        from ankidraft.utils.environment import get_app_qsettings

        get_app_qsettings().clear()
        # Les préférences d'apparence et de layout vivent dans le scope « obsidian ».
        get_app_qsettings("obsidian").clear()
    with contextlib.suppress(Exception):
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        StagedPatchRegistry._active_bundles.clear()
    with contextlib.suppress(Exception):
        SettingModel.delete().where(SettingModel.key.startswith("profiles/")).execute()

    yield test_db  # Le test s'exécute ici

    with contextlib.suppress(Exception):
        from ankidraft.services.ai.staged_patch_registry import StagedPatchRegistry

        StagedPatchRegistry._active_bundles.clear()

    with contextlib.suppress(Exception):
        from ankidraft.utils.environment import get_app_qsettings

        get_app_qsettings().clear()
        get_app_qsettings("obsidian").clear()
    with contextlib.suppress(Exception):
        SettingModel.delete().where(SettingModel.key.startswith("profiles/")).execute()
    with contextlib.suppress(Exception):
        test_db.execute_sql("DROP TABLE IF EXISTS note_fts;")
    with contextlib.suppress(Exception):
        test_db.execute_sql("DROP TABLE IF EXISTS migratehistory;")
    test_db.drop_tables(models)
    test_db.close()


@pytest.fixture(scope="session")
def qapp_cls():
    """Force la police applicative par défaut (Segoe UI 13px) sous Windows offscreen."""
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    class _AnkiDraftTestQApplication(QApplication):
        def __init__(self, argv: list[str]) -> None:
            super().__init__(argv)
            if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
                from ankidraft.ui.theme import DEFAULT_FONT_MAIN, DesignTokens

                app_font = QFont(DEFAULT_FONT_MAIN)
                app_font.setPixelSize(DesignTokens.FONT_SIZE_BASE)
                self.setFont(app_font)

    return _AnkiDraftTestQApplication


@pytest.fixture
def cleanup_qt_widgets():
    """Nettoie les fenêtres et widgets Qt à la fin de chaque test."""
    yield
    from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
    from PySide6.QtWidgets import QApplication

    with contextlib.suppress(Exception):
        from ankidraft.ui.widgets.toast import ToastManager

        ToastManager.get_instance().clear()

    # 1. Attendre que les tâches en cours du QThreadPool terminent
    with contextlib.suppress(Exception):
        QThreadPool.globalInstance().waitForDone(3000)

    app = QApplication.instance()
    if app:
        for widget in list(app.allWidgets()):
            try:
                if widget.parent() is None:
                    widget.close()
                    widget.deleteLater()
            except Exception:
                pass
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()

    with contextlib.suppress(Exception):
        QThreadPool.globalInstance().waitForDone(1000)

    with contextlib.suppress(Exception):
        from ankidraft.ui.style_engine import StyleEngine

        if StyleEngine._instance is not None:
            StyleEngine._instance.clear_custom_library()

    # Le cache de vignettes est un singleton de **processus**, et sa clé s'appuie sur
    # `media_id` : or chaque test repart d'une base neuve où le premier média porte
    # toujours l'id 1. Sans cette remise à zéro, la vignette rendue par un test était
    # servie telle quelle à un autre test dont la planche avait la même clé — un échec
    # qui ne se reproduisait qu'en-suite complète, jamais isolé.
    with contextlib.suppress(Exception):
        from ankidraft.ui.views.documents_view.widgets.album_thumbnails import GLOBAL_THUMBNAIL_CACHE

        GLOBAL_THUMBNAIL_CACHE.clear()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Garantit que 100% des tests possèdent au moins un marqueur primaire (unit, integration, ui).

    selon leur nature et leur emplacement, tout en respectant les marqueurs explicites.
    """
    unit_marker = pytest.mark.unit
    integration_marker = pytest.mark.integration
    ui_marker = pytest.mark.ui

    integration_specific_paths = {
        "tests/test_dag_audio_tts_step.py",
        "tests/test_tts_service.py",
        "tests/services/test_card_model_io.py",
        "tests/services/test_markdown_integration.py",
        "tests/services/test_persona_versioning.py",
        "tests/services/test_profile_content_transfer.py",
        "tests/services/test_profile_manager.py",
        "tests/services/test_reindex_service.py",
        "tests/services/test_settings_service.py",
        "tests/services/ai/test_ai_manager.py",
        "tests/services/ai/test_consultant_360_tools.py",
        "tests/services/ai/test_consultant_loop.py",
        "tests/services/ai/test_consultant_note_types.py",
        "tests/services/ai/test_dag_orchestrator.py",
        "tests/services/ai/test_dedicated_mcp_agents.py",
        "tests/services/ai/test_ia_consolidation.py",
        "tests/services/ai/test_mcp_doc_tools.py",
        "tests/services/ai/test_mcp_server_agents.py",
        "tests/services/ai/test_pricing_service.py",
        "tests/services/ai/test_vision_categories.py",
        "tests/services/rag/test_hybrid_retriever.py",
        "tests/services/rag/test_vector_manager.py",
        "tests/services/rag/test_vector_manager_cache.py",
        "tests/services/rag/test_visual_rag_service.py",
    }

    for item in items:
        existing_markers = {m.name for m in item.iter_markers()}
        has_primary = bool(existing_markers & {"unit", "integration", "ui"})

        if not has_primary:
            rel_path = os.path.relpath(str(item.fspath), str(config.rootdir)).replace("\\", "/")
            if "qtbot" in item.fixturenames or rel_path.startswith("tests/ui/") or "widget" in rel_path:
                item.add_marker(ui_marker)
            elif (
                rel_path.startswith("tests/database/")
                or rel_path.startswith("tests/repositories/")
                or rel_path.startswith("tests/services/workers/")
                or rel_path.startswith("tests/services/cards/")
                or rel_path.startswith("tests/services/audit/")
                or rel_path in integration_specific_paths
            ):
                item.add_marker(integration_marker)
            else:
                item.add_marker(unit_marker)


def pytest_configure(config: pytest.Config) -> None:
    """Prépare un reçu uniquement pour une suite complète avec LCOV séquentiel."""
    from script.pytest_run_receipt import prepare_receipt_candidate

    if "PYTEST_XDIST_WORKER" in os.environ:
        return
    candidate = prepare_receipt_candidate(config)
    config._ankidraft_pytest_receipt_candidate = candidate


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Mémorise le véritable code de sortie de la session pytest pour pytest_unconfigure."""
    session.config._ankidraft_exitstatus = exitstatus


def pytest_unconfigure(config: pytest.Config) -> None:
    """S'assure d'une sortie propre sans crash C++ Chromium WebEngine en fin de tests."""
    import sys

    # Ne jamais appeler os._exit dans les workers xdist, sinon xdist considère le worker comme crashé
    if "PYTEST_XDIST_WORKER" in os.environ or "PYTEST_XDIST_TESTRUNUID" in os.environ or hasattr(config, "workerinput"):
        return

    sys.stdout.flush()
    sys.stderr.flush()
    exit_code = getattr(config, "_ankidraft_exitstatus", 0)
    from script.pytest_run_receipt import finalize_receipt_candidate

    finalize_receipt_candidate(getattr(config, "_ankidraft_pytest_receipt_candidate", None), int(exit_code))
    os._exit(exit_code)
