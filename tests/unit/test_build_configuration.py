"""Tests de non-régression pour la configuration de compilation Nuitka et l'isolation des dépendances binaires."""

from __future__ import annotations

import ast
import json
import plistlib
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from nuitka.utils.ModuleNames import ModuleName

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.mark.unit
class TestBuildConfiguration:
    """Valide les garde-fous de packaging et l'exclusion des modules tiers non requis."""

    def test_update_macos_plist_metadata_sets_bundle_identity_and_versions(self, tmp_path: Path) -> None:
        """Le plist final reçoit une identité stable avant signature du bundle."""
        from script.build_standalone import update_macos_plist_metadata

        plist_path = tmp_path / "AnkiDraft.app" / "Contents" / "Info.plist"
        plist_path.parent.mkdir(parents=True)
        with plist_path.open("wb") as plist_file:
            plistlib.dump({"LSUIElement": True}, plist_file)

        update_macos_plist_metadata(plist_path.parents[1], "2.4.0")

        with plist_path.open("rb") as plist_file:
            metadata = plistlib.load(plist_file)
        assert metadata["CFBundleIdentifier"] == "org.ankidraft.AnkiDraft"
        assert metadata["CFBundleName"] == "AnkiDraft"
        assert metadata["CFBundleShortVersionString"] == "2.4.0"
        assert metadata["CFBundleVersion"] == "2.4.0"
        assert metadata.get("LSUIElement", False) is False

    def test_nuitka_config_excludes_anki_and_aqt(self) -> None:
        """Vérifie que nuitka_config.json contient anki et aqt dans nofollow_imports."""
        config_path = PROJECT_ROOT / "build_script" / "nuitka_config.json"
        assert config_path.exists(), f"Configuration introuvable : {config_path}"

        with open(config_path, encoding="utf-8") as f:
            config = json.load(f)

        nofollow = config.get("common", {}).get("nofollow_imports", [])
        assert "anki" in nofollow, "Le package 'anki' doit être exclu via common.nofollow_imports"
        assert "aqt" in nofollow, "Le package 'aqt' doit être exclu via common.nofollow_imports"

    def test_nuitka_config_excludes_heavy_runtime_dependencies(self) -> None:
        """Vérifie que nuitka_config.json exclut pymupdf, fitz, youtube_transcript_api et leurs sous-modules."""
        config_path = PROJECT_ROOT / "build_script" / "nuitka_config.json"
        with open(config_path, encoding="utf-8") as f:
            config = json.load(f)

        nofollow = config.get("common", {}).get("nofollow_imports", [])
        expected_exclusions = ("pymupdf", "fitz", "youtube_transcript_api", "defusedxml", "markdownify")
        for pkg in expected_exclusions:
            assert pkg in nofollow, f"Le package '{pkg}' doit être exclu via common.nofollow_imports pour éviter le débordement heap MSVC"

        # Vérifie que les sous-modules lourds problématiques sont bien interceptés par le pattern matching Nuitka
        for submodule in ("pymupdf", "pymupdf.mupdf", "fitz", "youtube_transcript_api", "youtube_transcript_api.proxies"):
            m = ModuleName(submodule)
            match, _ = m.matchesToShellPatterns(nofollow)
            assert match is True, f"Nuitka aurait dû exclure le sous-module '{submodule}' avec nofollow_imports"

    def test_copy_runtime_dependencies_skips_anki_and_aqt(self) -> None:
        """Vérifie que copy_runtime_dependencies.py n'embarque pas anki/aqt dans le bundle."""
        script_path = PROJECT_ROOT / "script" / "copy_runtime_dependencies.py"
        assert script_path.exists(), f"Script introuvable : {script_path}"

        tree = ast.parse(script_path.read_text(encoding="utf-8"))
        skip_names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "skip_names" and isinstance(node.value, ast.Set):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                skip_names.add(elt.value)

        assert "anki" in skip_names, "'anki' doit être présent dans skip_names de copy_runtime_dependencies.py"
        assert "aqt" in skip_names, "'aqt' doit être présent dans skip_names de copy_runtime_dependencies.py"

    def test_build_nuitka_command_generates_nofollow_anki(self) -> None:
        """Vérifie que build_nuitka_command génère les drapeaux --nofollow-import-to pour anki et aqt."""
        from script.build_standalone import build_nuitka_command, load_config

        config = load_config()
        cmd = build_nuitka_command(config, target_os="darwin", jobs=2, version="1.3.0")

        assert "--nofollow-import-to=anki" in cmd, "Flag --nofollow-import-to=anki manquant dans la commande Nuitka"
        assert "--nofollow-import-to=aqt" in cmd, "Flag --nofollow-import-to=aqt manquant dans la commande Nuitka"

    def test_nuitka_pattern_matching_excludes_anki_submodules(self) -> None:
        """Vérifie que Nuitka exclut tous les sous-modules d'anki avec le pattern configuré."""
        config_path = PROJECT_ROOT / "build_script" / "nuitka_config.json"
        with open(config_path, encoding="utf-8") as f:
            config = json.load(f)

        nofollow = config.get("common", {}).get("nofollow_imports", [])

        for submodule in ["anki", "anki._rsbridge", "anki._backend", "anki.collection", "anki.importing.apkg"]:
            m = ModuleName(submodule)
            match, _ = m.matchesToShellPatterns(nofollow)
            assert match is True, f"Nuitka aurait dû exclure le sous-module '{submodule}' avec nofollow_imports"

    def test_sanitize_macos_native_dependencies_patches_corrupt_id(self, tmp_path: Path) -> None:
        """Vérifie que sanitize_macos_native_dependencies corrige un install_name d'anki corrompu."""
        from script.build_standalone import sanitize_macos_native_dependencies

        fake_so = tmp_path / "_rsbridge.so"
        fake_so.write_bytes(b"mock_macho_content")

        with patch("subprocess.run") as mock_run:
            # Simule otool -D qui renvoie le chemin runner corrompu
            mock_run.side_effect = [
                MagicMock(
                    returncode=0,
                    stdout=f"{fake_so}:\n/Users/runner/work/anki/anki/out/rust/release-lto/deps/librsbridge.dylib\n",
                ),
                MagicMock(returncode=0, stdout=""),
            ]

            patched = sanitize_macos_native_dependencies(search_dirs=[tmp_path])
            assert patched is True
            assert mock_run.call_count == 2
            # Deuxième appel = install_name_tool -id
            install_cmd = mock_run.call_args_list[1][0][0]
            assert install_cmd[0] == "install_name_tool"
            assert install_cmd[1] == "-id"
            assert install_cmd[2] == "@rpath/_rsbridge.so"
            assert install_cmd[3] == str(fake_so)

    def test_nuitka_config_includes_xml_package(self) -> None:
        """Vérifie que nuitka_config.json inclut le package stdlib xml pour les dépendances non compilées."""
        config_path = PROJECT_ROOT / "build_script" / "nuitka_config.json"
        with open(config_path, encoding="utf-8") as f:
            config = json.load(f)

        include_packages = config.get("common", {}).get("include_packages", [])
        assert "xml" in include_packages, (
            "Le package standard 'xml' doit être inclus dans common.include_packages pour garantir la disponibilité de xml.etree pour les dépendances runtime non compilées (markdown, defusedxml)."
        )

    def test_build_nuitka_command_generates_include_xml(self) -> None:
        """Vérifie que build_nuitka_command génère le drapeau --include-package=xml."""
        from script.build_standalone import build_nuitka_command, load_config

        config = load_config()
        cmd = build_nuitka_command(config, target_os="darwin", jobs=2, version="1.3.0")

        assert "--include-package=xml" in cmd, "Flag --include-package=xml manquant dans la commande Nuitka"

    def test_copy_runtime_dependencies_copies_stdlib_xml(self, tmp_path: Path) -> None:
        """Vérifie que copy_runtime_dependencies.py copie le package standard xml en secours."""
        from script.copy_runtime_dependencies import copy_runtime_deps

        with patch("pathlib.Path.iterdir", return_value=[]):
            copy_runtime_deps(tmp_path)
        assert (tmp_path / "xml").exists(), "Le package standard 'xml' doit être copié dans le dossier cible du bundle"

    def test_workspace_templates_are_configured_and_copied_to_the_runtime_package(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from script import build_standalone
        from script.build_standalone import build_nuitka_command, load_config

        config = load_config()
        template_source = PROJECT_ROOT / "src/ankidraft/services/ai/templates"
        configured_dirs = config["common"]["include_data_dirs"]
        assert configured_dirs["src/ankidraft/services/ai/templates"] == "ankidraft/services/ai/templates"
        assert template_source.is_dir()
        command = build_nuitka_command(config, target_os="linux", jobs=1)
        assert f"--include-data-dir={template_source}=ankidraft/services/ai/templates" in command

        synthetic_root = tmp_path / "project"
        source_templates = synthetic_root / "src/ankidraft/services/ai/templates/workspace"
        expected = source_templates / ".agents/skills/general/example/SKILL.md.j2"
        expected.parent.mkdir(parents=True)
        expected.write_text("portable skill", encoding="utf-8")
        (synthetic_root / "src/ressources").mkdir(parents=True)
        (synthetic_root / "src/ankidraft/resources").mkdir(parents=True)
        (synthetic_root / "website/src/content/docs").mkdir(parents=True)
        monkeypatch.setattr(build_standalone, "PROJECT_ROOT", synthetic_root)

        build_standalone.copy_app_resources_to_bundle(tmp_path / "bundle", "linux")

        packaged = tmp_path / "bundle/ankidraft/services/ai/templates/workspace/.agents/skills/general/example/SKILL.md.j2"
        assert packaged.read_text(encoding="utf-8") == "portable skill"

    def test_macos_templates_are_copied_to_resources_not_nuitka_macos_directory(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from script import build_standalone
        from script.build_standalone import build_nuitka_command, load_config

        config = load_config()
        template_source = PROJECT_ROOT / "src/ankidraft/services/ai/templates"
        command = build_nuitka_command(config, target_os="darwin", jobs=1)
        assert f"--include-data-dir={template_source}=ankidraft/services/ai/templates" not in command

        synthetic_root = tmp_path / "project"
        templates = synthetic_root / "src/ankidraft/services/ai/templates"
        (templates / "workspace/.agents/skills/general").mkdir(parents=True)
        (templates / "workspace/.agents/skills/general/SKILL.md.j2").write_text("workspace template", encoding="utf-8")
        (templates / "agent_guide.j2").write_text("guide template", encoding="utf-8")
        (synthetic_root / "src/ressources").mkdir(parents=True)
        (synthetic_root / "src/ankidraft/resources").mkdir(parents=True)
        (synthetic_root / "website/src/content/docs").mkdir(parents=True)
        monkeypatch.setattr(build_standalone, "PROJECT_ROOT", synthetic_root)

        bundle = tmp_path / "AnkiDraft.app"
        build_standalone.copy_app_resources_to_bundle(bundle, "darwin")

        resource_templates = bundle / "Contents/Resources/ankidraft/services/ai/templates"
        assert (resource_templates / "agent_guide.j2").read_text(encoding="utf-8") == "guide template"
        assert (resource_templates / "workspace/.agents/skills/general/SKILL.md.j2").read_text(encoding="utf-8") == "workspace template"

    def test_arch_pkgbuild_declares_required_qt_and_webengine_runtime_dependencies(self) -> None:
        """Vérifie que build_script/arch/PKGBUILD inclut les bibliothèques ELF requises par Qt6 et QtWebEngine."""
        pkgbuild_path = PROJECT_ROOT / "build_script" / "arch" / "PKGBUILD"
        assert pkgbuild_path.exists(), f"PKGBUILD introuvable : {pkgbuild_path}"

        content = pkgbuild_path.read_text(encoding="utf-8")
        assert "options=('!strip' '!debug')" in content, "PKGBUILD doit désactiver strip et -debug pour un bundle Nuitka précompilé"
        required_packages = (
            "glibc",
            "gcc-libs",
            "fontconfig",
            "freetype2",
            "dbus",
            "glib2",
            "libglvnd",
            "mesa",
            "nss",
            "nspr",
            "libpulse",
            "alsa-lib",
            "libx11",
            "libxcb",
            "libxcomposite",
            "libxdamage",
            "libxrandr",
            "libxtst",
            "libxkbcommon-x11",
            "libxkbfile",
            "xcb-util-cursor",
            "xcb-util-wm",
            "xcb-util-image",
            "xcb-util-keysyms",
            "xcb-util-renderutil",
            "wayland",
        )
        for pkg in required_packages:
            assert f"'{pkg}'" in content, f"Le paquet Arch '{pkg}' doit être déclaré dans build_script/arch/PKGBUILD"
