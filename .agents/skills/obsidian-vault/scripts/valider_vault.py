"""Validate the Obsidian ticket vault and its Kanban references."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4] / "ankiforge_obsidian"
BOARD = ROOT / "Avancement du projet.md"
REGISTER = ROOT / "Archives - Tickets Terminés.md"
ROLE_RE = re.compile(
    r"\b(needs-triage|needs-info|ready-for-spec|ready-for-tickets|"
    r"ready-for-agent|blocked|in-progress|ready-for-review|"
    r"ready-for-human|done|wontfix)\b"
)
LINK_RE = re.compile(r"\[\[([^]|]+)(?:\|[^]]*)?\]\]")
ACTIVE_SECTIONS = {
    "📥 Idées à qualifier": "needs-triage",
    "🔎 Informations à préciser": "needs-info",
    "🎯 À spécifier": "ready-for-spec",
    "🧩 À découper en tickets": "ready-for-tickets",
    "🚀 Prêts pour agent": "ready-for-agent",
    "⛔ Bloqués par un prérequis": "blocked",
    "🏃 En cours": "in-progress",
    "🔍 À relire": "ready-for-review",
    "👤 En attente d'action humaine": "ready-for-human",
    "✅ Terminés": "done",
    "🗑️ Abandonnés": "wontfix",
}


def ticket_role(path: Path) -> str | None:
    """Return the canonical role found in a ticket's status field."""
    content = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^\*\*Statut\s*:\*\*\s*(.*)$", content, re.MULTILINE)
    if match is None:
        return None
    role_match = ROLE_RE.search(match.group(1))
    return role_match.group(1) if role_match else None


def validate() -> list[str]:
    """Return every detected vault inconsistency."""
    errors: list[str] = []
    if not BOARD.is_file() or not REGISTER.is_file():
        return ["Kanban ou registre d'archives introuvable."]

    board_text = BOARD.read_text(encoding="utf-8")
    register_text = REGISTER.read_text(encoding="utf-8")
    board_sections: dict[str, list[tuple[str, str]]] = {}
    current_section = ""
    for line in board_text.splitlines():
        heading = re.match(r"^##\s+(.*)$", line)
        if heading:
            current_section = heading.group(1)
            board_sections.setdefault(current_section, [])
        if not line.lstrip().startswith(("- [ ]", "- [x]", "- [X]")):
            continue
        for target in LINK_RE.findall(line):
            if target.startswith("Tickets/"):
                board_sections.setdefault(current_section, []).append((target, line))

    active_targets: Counter[str] = Counter()
    for section, cards in board_sections.items():
        expected_role = next(
            (role for title, role in ACTIVE_SECTIONS.items() if section.startswith(title)),
            None,
        )
        for target, line in cards:
            target_path = ROOT / f"{target}.md"
            if not target_path.is_file():
                errors.append(f"Lien Kanban sans fichier : {target}")
                continue
            is_active = target.startswith("Tickets/ticket-actif/")
            is_archived = target.startswith("Tickets/Archives/")
            if not is_active and not is_archived:
                errors.append(f"Carte hors des dossiers de tickets : {target}")
                continue
            role = ticket_role(target_path)
            if role is None:
                errors.append(f"Statut absent ou non canonique : {target}")
                continue
            if is_active:
                active_targets[target] += 1
                if expected_role != role:
                    errors.append(f"Colonne {section!r} incompatible avec {role!r} : {target}")
                if re.match(r"- \[x\]", line):
                    errors.append(f"Carte active cochée : {target}")
            else:
                if role not in {"done", "wontfix"}:
                    errors.append(f"Carte d'archive au statut non terminal : {target}")
                if not re.match(r"- \[x\]", line):
                    errors.append(f"Carte d'archive non cochée : {target}")

    active_files = list((ROOT / "Tickets/ticket-actif").glob("*.md"))
    for path in active_files:
        target = f"Tickets/ticket-actif/{path.stem}"
        if active_targets[target] != 1:
            errors.append(f"Fiche active référencée {active_targets[target]} fois au Kanban : {path.name}")
        role = ticket_role(path)
        content = path.read_text(encoding="utf-8", errors="replace")
        for field in ("Statut", "Priorité", "Prérequis", "Lien Tableau"):
            if not re.search(r"^\*\*" + re.escape(field) + r"\s*:", content, re.MULTILINE):
                errors.append(f"Champ minimum {field!r} absent : {path.name}")
        if role == "ready-for-agent" and not re.search(r"^## .*?(?:Critères|Acceptation)", content, re.MULTILINE | re.IGNORECASE):
            errors.append(f"Critères de fin absents d'un ticket prêt pour agent : {path.name}")
        if role in {"done", "wontfix", "blocked"}:
            if role == "blocked":
                pre = re.search(r"^\*\*Prérequis\s*:\*\*\s*(.*)$", content, re.MULTILINE)
                if pre is None or not LINK_RE.search(pre.group(1)):
                    errors.append(f"Ticket bloqué sans lien de prérequis : {path.name}")
                elif not any((ROOT / f"{target}.md").is_file() and ticket_role(ROOT / f"{target}.md") not in {"done", "wontfix"} for target in LINK_RE.findall(pre.group(1))):
                    errors.append(f"Ticket bloqué sans prérequis encore actif : {path.name}")
            else:
                errors.append(f"Ticket terminal rangé parmi les actifs : {path.name}")

        if role == "ready-for-agent":
            pre = re.search(r"^\*\*Prérequis\s*:\*\*\s*(.*)$", content, re.MULTILINE)
            if pre is not None:
                for target in LINK_RE.findall(pre.group(1)):
                    prerequisite = ROOT / f"{target}.md"
                    if prerequisite.is_file() and ticket_role(prerequisite) != "done":
                        errors.append(f"Ticket prêt pour agent avec prérequis non terminé : {path.name} -> {target}")

    register_targets = {target for target in LINK_RE.findall(register_text) if target.startswith("Tickets/Archives/")}
    for target in register_targets:
        if not (ROOT / f"{target}.md").is_file():
            errors.append(f"Lien périmé dans le registre d'archives : {target}")
    for path in (ROOT / "Tickets/Archives").glob("*.md"):
        target = f"Tickets/Archives/{path.stem}"
        if target not in register_targets:
            errors.append(f"Fiche d'archive absente du registre : {path.name}")
        if ticket_role(path) not in {"done", "wontfix"}:
            errors.append(f"Statut d'archive non terminal ou absent : {path.name}")

    if len(board_text.splitlines()) > 120:
        errors.append(f"Kanban trop long : {len(board_text.splitlines())} lignes (maximum 120).")
    done_cards = sum(1 for section, cards in board_sections.items() if section.startswith("✅ Terminés") for target, _ in cards if target.startswith("Tickets/Archives/"))
    if done_cards > 15:
        errors.append(f"Trop de cartes terminées conservées au Kanban : {done_cards}.")
    if "%% kanban:settings" not in board_text:
        errors.append("Bloc de configuration Kanban absent.")
    if any((ROOT / "Tickets").glob("*.md")):
        errors.append("Des notes Markdown restent à la racine de Tickets/.")
    return errors


def main() -> int:
    """Run validation and report the result."""
    errors = validate()
    if errors:
        sys.stderr.write("ÉCHEC — incohérences du vault :\n")
        for error in errors:
            sys.stderr.write(f"- {error}\n")
        return 1
    sys.stdout.write("OK — liens, statuts, colonnes et registre cohérents.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
