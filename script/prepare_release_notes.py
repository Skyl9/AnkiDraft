"""Prépare la rubrique Unreleased du changelog pour la publication GitHub."""

from __future__ import annotations

import argparse
import re
from datetime import UTC, datetime
from pathlib import Path


def prepare_release_notes(changelog_path: Path, version_tag: str, output_path: Path) -> None:
    """Extrait les notes non publiées et leur attribue la version du tag."""
    version_number = version_tag.strip().lstrip("vV")
    if re.fullmatch(r"\d+\.\d+\.\d+(?:\.\d+)?", version_number) is None:
        raise ValueError(f"Version de release invalide : {version_tag}")

    lines = changelog_path.read_text(encoding="utf-8").splitlines()
    unreleased_index = next((index for index, line in enumerate(lines) if line.strip() == "## [Unreleased]"), None)
    if unreleased_index is None:
        raise ValueError("La section ## [Unreleased] est absente de CHANGELOG.md.")

    next_section = next((index for index in range(unreleased_index + 1, len(lines)) if lines[index].startswith("## ")), len(lines))
    content = lines[unreleased_index + 1 : next_section]
    if not any(line.strip() and not line.startswith("#") for line in content):
        raise ValueError("La section [Unreleased] ne contient aucune note de version.")
    if any(line.startswith(f"## [{version_number}]") for line in lines):
        raise ValueError(f"La version {version_number} figure déjà dans CHANGELOG.md.")

    today = datetime.now(UTC).date().isoformat()
    notes = f"## [{version_number}] - {today}\n\n" + "\n".join(content).strip() + "\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(notes, encoding="utf-8")


def main() -> None:
    """Lit les arguments de la ligne de commande et prépare le fichier de notes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Tag de release (ex. v1.4.0)")
    parser.add_argument("output", type=Path, help="Chemin de sortie des notes Markdown")
    args = parser.parse_args()
    prepare_release_notes(Path("CHANGELOG.md"), args.version, args.output)


if __name__ == "__main__":
    main()
