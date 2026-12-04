"""Accès confiné aux documents d'un workspace agentique."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ankidraft.database.models import NoteTypeModel
from ankidraft.repositories.note_repository import NoteRepository
from ankidraft.services.ai.workspace_sync_service import _TEMPLATE_TARGETS, SYNC_MANIFEST_NAME, validate_workspace_path
from ankidraft.utils.paths import get_active_profile

_REFERENCE_INDEX = ".agents/profiles/{profile}/note-type-references.md"


@dataclass(frozen=True)
class NoteTypeReference:
    """État non mutatif d'une référence de type de note."""

    note_type: NoteTypeModel
    status: str
    relative_path: str | None = None
    candidates: tuple[str, ...] = ()


class WorkspaceFileController:
    """Lit et enregistre des fichiers utilisateur sans suivre de lien symbolique."""

    def __init__(self, workspace: str | Path) -> None:
        requested = Path(workspace).expanduser()
        current = requested
        while current != current.parent:
            if current.is_symlink():
                raise ValueError("La racine ou un parent du workspace est un lien symbolique.")
            current = current.parent
        self.root = validate_workspace_path(requested)

    def _checked_path(self, relative_path: str) -> Path:
        candidate = Path(relative_path)
        if candidate.is_absolute() or not candidate.parts or any(part in {".", ".."} for part in candidate.parts):
            raise ValueError("Chemin relatif de workspace invalide.")
        path = self.root.joinpath(candidate)
        current = self.root
        for part in candidate.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError(f"Lien symbolique refusé : {relative_path}")
        if not path.resolve(strict=False).is_relative_to(self.root):
            raise ValueError("Le chemin sort du workspace.")
        return path

    def list_files(self) -> list[tuple[str, bool]]:
        """Retourne les fichiers et liens sans parcourir les répertoires liés."""
        entries: list[tuple[str, bool]] = []
        if not self.root.is_dir():
            return entries
        for current, dirs, files in os.walk(self.root, followlinks=False):
            base = Path(current)
            linked_dirs = [directory for directory in dirs if (base / directory).is_symlink()]
            dirs[:] = sorted(directory for directory in dirs if not (base / directory).is_symlink() and directory not in {".git", ".venv", "__pycache__"})
            for name in sorted(files + linked_dirs):
                path = base / name
                entries.append((path.relative_to(self.root).as_posix(), path.is_symlink()))
        return entries

    def is_editable(self, relative_path: str) -> bool:
        path = self._checked_path(relative_path)
        canonical_relative_path = path.relative_to(self.root).as_posix()
        technical_paths = set(_TEMPLATE_TARGETS.values()) | {SYNC_MANIFEST_NAME}
        return path.is_file() and path.suffix.lower() == ".md" and canonical_relative_path not in technical_paths

    def read(self, relative_path: str) -> tuple[str, str]:
        path = self._checked_path(relative_path)
        if not path.is_file():
            raise ValueError("Le fichier n'est pas disponible.")
        content = path.read_text(encoding="utf-8")
        return content, hashlib.sha256(content.encode("utf-8")).hexdigest()

    def save(self, relative_path: str, content: str, expected_hash: str) -> str:
        path = self._checked_path(relative_path)
        if not self.is_editable(relative_path):
            raise ValueError("Ce fichier est en lecture seule.")
        current, current_hash = self.read(relative_path)
        del current
        if current_hash != expected_hash:
            raise FileExistsError("Le fichier a été modifié depuis son ouverture.")
        updated_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        descriptor, temporary_name = tempfile.mkstemp(prefix=".ankidraft-edit-", dir=path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            if self._checked_path(relative_path) != path or self.read(relative_path)[1] != expected_hash:
                raise FileExistsError("Le fichier a été modifié depuis son ouverture.")
            os.replace(temporary_name, path)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
        return updated_hash

    def inspect_note_type_references(
        self,
        profile: str | None = None,
        external_directories: tuple[str | Path, ...] = (),
    ) -> list[NoteTypeReference]:
        """Inventorie les types du profil actif sans consulter les notes ni écrire."""
        profile_name = profile or get_active_profile()
        index_path = self._reference_index(profile_name)
        associations = self._read_associations(index_path)
        references: list[NoteTypeReference] = []
        for note_type in NoteRepository().get_all_note_types():
            path = associations.get(note_type.id)
            if path is not None:
                try:
                    checked = self._checked_path(path)
                    if checked.is_file():
                        references.append(NoteTypeReference(note_type, "lié", path))
                    else:
                        candidates = tuple(self._find_candidates(note_type, profile_name, external_directories))
                        references.append(NoteTypeReference(note_type, "lien cassé", path, candidates))
                except ValueError:
                    candidates = tuple(self._find_candidates(note_type, profile_name, external_directories))
                    references.append(NoteTypeReference(note_type, "lien cassé", path, candidates))
                continue
            candidates = tuple(self._find_candidates(note_type, profile_name, external_directories))
            status = "à confirmer" if candidates else "absent"
            references.append(NoteTypeReference(note_type, status, candidates=candidates))
        return references

    def _find_candidates(
        self,
        note_type: NoteTypeModel,
        profile: str,
        external_directories: tuple[str | Path, ...] = (),
    ) -> list[str]:
        try:
            rules = self._checked_path(".agents/rules")
        except ValueError:
            rules = None
        paths: list[tuple[Path, bool]] = []
        if rules is not None and rules.is_dir() and not rules.is_symlink():
            for current, dirs, files in os.walk(rules, followlinks=False):
                base = Path(current)
                dirs[:] = sorted(name for name in dirs if not (base / name).is_symlink() and name not in {".git", ".venv", "__pycache__"})
                paths.extend((base / name, False) for name in files if name.endswith(".md"))
        for selected_directory in external_directories:
            requested_root = Path(selected_directory).expanduser()
            if requested_root.is_symlink():
                continue
            external_root = requested_root.resolve()
            if not external_root.is_dir():
                continue
            if any(external_root.parts[index : index + 2] == (".agents", "profiles") for index in range(len(external_root.parts) - 1)):
                continue
            for current, dirs, files in os.walk(external_root, followlinks=False):
                base = Path(current)
                relative_dir = base.relative_to(external_root)
                if ".agents" in relative_dir.parts and "profiles" in relative_dir.parts:
                    dirs.clear()
                    continue
                dirs[:] = sorted(name for name in dirs if not (base / name).is_symlink() and name not in {".git", ".venv", "__pycache__"})
                paths.extend((base / name, True) for name in files if name.endswith(".md"))
        candidates: list[str] = []
        for path, is_external in sorted(paths, key=lambda pair: str(pair[0])):
            if path.is_symlink() or not path.is_file():
                continue
            if not is_external:
                try:
                    self._checked_path(path.relative_to(self.root).as_posix())
                except ValueError:
                    continue
            try:
                content = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if self._candidate_strength(content, note_type, profile):
                candidates.append(str(path) if is_external else path.relative_to(self.root).as_posix())
        return candidates

    def _candidate_strength(self, content: str, note_type: NoteTypeModel, profile: str) -> str:
        """Distingue une identité confirmée d'un candidat qui demande un choix."""
        if self._schema_conflicts(content, note_type):
            return ""
        anki_match = re.search(r"(?:Identifiant Anki|Note Type ID)[^\n]*?([0-9]+)", content, re.IGNORECASE)
        if note_type.anki_id is not None and anki_match and int(anki_match.group(1)) == note_type.anki_id:
            return "fort" if self._schema_certified(content, note_type) else "à confirmer"
        sqlite_match = re.search(r"Identifiant SQLite[^\n]*ID\s+`?(\d+)`?\s*\(profil\s+`?([^`)]+)", content, re.IGNORECASE)
        if sqlite_match and int(sqlite_match.group(1)) == note_type.id and sqlite_match.group(2).strip() == profile:
            return "fort" if self._schema_certified(content, note_type) else "à confirmer"
        normalized_name = note_type.name.strip().casefold()
        exact_name = re.search(r"Nom exact du modèle\*\*\s*\|\s*`([^`]+)`", content, re.IGNORECASE)
        if exact_name and exact_name.group(1).strip().casefold() == normalized_name:
            return "à confirmer"
        transverse = re.search(r"Modèles couverts\s*\|\s*([^\n|]+)", content, re.IGNORECASE)
        if transverse:
            models = re.sub(r"[*`]", "", transverse.group(1))
            if any(name.strip().casefold() == normalized_name for name in re.split(r",|;", models)):
                return "à confirmer"
        return ""

    def _schema_compatible(self, content: str, note_type: NoteTypeModel) -> bool:
        """Écarte une fiche dont le nombre de champs ou de gabarits contredit le modèle."""
        try:
            field_count = len(json.loads(note_type.fields_schema or "[]"))
            template_count = len(json.loads(note_type.templates or "[]"))
        except (json.JSONDecodeError, TypeError):
            return False
        fields = re.search(r"Nombre de champs\*\*\s*\|\s*(\d+)", content, re.IGNORECASE)
        templates = re.search(r"Nombre de templates\*\*\s*\|\s*(\d+)", content, re.IGNORECASE)
        return (fields is None or int(fields.group(1)) == field_count) and (templates is None or int(templates.group(1)) == template_count)

    def _schema_certified(self, content: str, note_type: NoteTypeModel) -> bool:
        has_fields = re.search(r"Nombre de champs\*\*\s*\|\s*\d+", content, re.IGNORECASE)
        has_templates = re.search(r"Nombre de templates\*\*\s*\|\s*\d+", content, re.IGNORECASE)
        return bool(has_fields and has_templates and self._schema_compatible(content, note_type))

    def _schema_conflicts(self, content: str, note_type: NoteTypeModel) -> bool:
        try:
            field_count = len(json.loads(note_type.fields_schema or "[]"))
            template_count = len(json.loads(note_type.templates or "[]"))
        except (json.JSONDecodeError, TypeError):
            return True
        fields = re.search(r"Nombre de champs\*\*\s*\|\s*(\d+)", content, re.IGNORECASE)
        templates = re.search(r"Nombre de templates\*\*\s*\|\s*(\d+)", content, re.IGNORECASE)
        return bool((fields and int(fields.group(1)) != field_count) or (templates and int(templates.group(1)) != template_count))

    def complete_note_type_references(
        self,
        profile: str | None = None,
        confirmed: dict[int, str] | None = None,
        external_directories: tuple[str | Path, ...] = (),
    ) -> list[NoteTypeReference]:
        """Persiste les choix explicites et crée uniquement les squelettes manquants."""
        profile_name = profile or get_active_profile()
        index_path = self._reference_index(profile_name)
        associations = self._read_associations(index_path)
        original_index = index_path.read_text(encoding="utf-8") if index_path.is_file() else None
        confirmed_paths = confirmed or {}
        results: list[NoteTypeReference] = []
        changed = False
        for note_type in NoteRepository().get_all_note_types():
            path = associations.get(note_type.id)
            if path:
                results.append(NoteTypeReference(note_type, "lié" if self._safe_existing_file(path) else "lien cassé", path))
                continue
            chosen = confirmed_paths.get(note_type.id)
            candidates = self._find_candidates(note_type, profile_name, external_directories)
            if chosen:
                if chosen not in candidates:
                    raise ValueError("La fiche choisie ne fait pas partie des candidats analysés.")
                if Path(chosen).is_absolute():
                    path = self._copy_external_candidate(chosen, note_type, profile_name, external_directories)
                else:
                    chosen_path = self._checked_path(chosen)
                    if not chosen_path.is_file():
                        raise ValueError("La fiche choisie n'existe pas dans le workspace.")
                    path = chosen
            elif len(candidates) == 1 and not Path(candidates[0]).is_absolute() and self._candidate_strength(self._read_candidate(candidates[0]), note_type, profile_name) == "fort":
                path = candidates[0]
            elif candidates:
                results.append(NoteTypeReference(note_type, "à confirmer", candidates=tuple(candidates)))
                continue
            else:
                path = self._write_skeleton(note_type, profile_name)
            if not path:
                raise ValueError("La fiche choisie n'existe pas dans le workspace.")
            associations[note_type.id] = path
            changed = True
            results.append(NoteTypeReference(note_type, "lié", path))
        if changed:
            self._write_associations(index_path, profile_name, associations, original_index)
        return results

    def _read_candidate(self, candidate: str) -> str:
        path = self._checked_path(candidate)
        if path.is_symlink() or not path.is_file():
            raise ValueError("La fiche candidate est devenue indisponible.")
        return path.read_text(encoding="utf-8")

    def _copy_external_candidate(
        self,
        source_text: str,
        note_type: NoteTypeModel,
        profile: str,
        external_directories: tuple[str | Path, ...],
    ) -> str:
        source = Path(source_text)
        if source.is_symlink() or not source.is_file():
            raise ValueError("La fiche externe est indisponible ou symbolique.")
        allowed = False
        for directory in external_directories:
            root = Path(directory).expanduser().resolve()
            if source.resolve().is_relative_to(root) and root.is_dir():
                allowed = True
                break
        private_profile_path = any(source.parts[index : index + 2] == (".agents", "profiles") for index in range(len(source.parts) - 1))
        if not allowed or private_profile_path:
            raise ValueError("La copie doit provenir d'un dossier externe choisi et public.")
        relative_dir = f".agents/profiles/{profile}/note-type-references/imported"
        destination_dir = self._checked_path(relative_dir)
        destination_dir.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^\w.-]+", "-", note_type.name, flags=re.UNICODE).strip(".-") or "note-type"
        safe_source_name = re.sub(r"[^\w.-]+", "-", source.name, flags=re.UNICODE).strip(".-") or "reference.md"
        base_name = f"{note_type.id}-{safe_name}-{safe_source_name}"
        for suffix in range(1000):
            name = base_name if suffix == 0 else f"{suffix}-{base_name}"
            relative = f"{relative_dir}/{name}"
            destination = self._checked_path(relative)
            try:
                descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                continue
            try:
                with source.open("rb") as source_stream, os.fdopen(descriptor, "wb") as destination_stream:
                    shutil.copyfileobj(source_stream, destination_stream)
            except Exception:
                destination.unlink(missing_ok=True)
                raise
            return relative
        raise FileExistsError("Impossible de réserver un nom de copie unique.")

    def read_external_candidate(self, source_text: str, external_directories: tuple[str | Path, ...]) -> str:
        """Lit une fiche externe sélectionnée, sans la modifier ni suivre de symlink."""
        source = Path(source_text)
        if source.is_symlink() or not source.is_file():
            raise ValueError("La fiche externe est indisponible ou symbolique.")
        resolved_source = source.resolve()
        if not any(resolved_source.is_relative_to(Path(directory).expanduser().resolve()) for directory in external_directories):
            raise ValueError("La fiche ne se trouve pas dans un dossier externe sélectionné.")
        return source.read_text(encoding="utf-8")

    def repair_note_type_reference(
        self,
        note_type_id: int,
        chosen: str,
        profile: str | None = None,
        external_directories: tuple[str | Path, ...] = (),
    ) -> str:
        """Répare une association cassée uniquement à la suite d'un choix explicite."""
        profile_name = profile or get_active_profile()
        index_path = self._reference_index(profile_name)
        original_index = index_path.read_text(encoding="utf-8") if index_path.is_file() else None
        associations = self._read_associations(index_path)
        current = associations.get(note_type_id)
        if current is None or self._safe_existing_file(current):
            raise ValueError("Aucune association cassée à réparer pour ce type.")
        note_type = NoteTypeModel.get_or_none(NoteTypeModel.id == note_type_id)
        if note_type is None:
            raise ValueError("Le type de note n'existe plus dans le profil actif.")
        candidates = self._find_candidates(note_type, profile_name, external_directories)
        if chosen not in candidates:
            raise ValueError("La fiche choisie ne fait pas partie des candidats analysés.")
        if Path(chosen).is_absolute():
            repaired = self._copy_external_candidate(chosen, note_type, profile_name, external_directories)
        else:
            if not self._safe_existing_file(chosen):
                raise ValueError("La fiche interne sélectionnée n'est pas disponible.")
            repaired = chosen
        associations[note_type_id] = repaired
        self._write_associations(index_path, profile_name, associations, original_index)
        return repaired

    def _reference_index(self, profile: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9._-]+", profile) or profile in {".", ".."}:
            raise ValueError("Nom de profil invalide.")
        return self._checked_path(_REFERENCE_INDEX.format(profile=profile))

    def _read_associations(self, index_path: Path) -> dict[int, str]:
        if not index_path.is_file() or index_path.is_symlink():
            return {}
        result: dict[int, str] = {}
        for line in index_path.read_text(encoding="utf-8").splitlines():
            match = re.fullmatch(r"\| (\d+) \| `([^`]+)` \|", line.strip())
            if match:
                result[int(match.group(1))] = match.group(2)
        return result

    def _safe_existing_file(self, relative_path: str) -> bool:
        try:
            return self._checked_path(relative_path).is_file()
        except ValueError:
            return False

    def _write_skeleton(self, note_type: NoteTypeModel, profile: str) -> str:
        fields = json.loads(note_type.fields_schema or "[]")
        templates = json.loads(note_type.templates or "[]")
        safe_name = re.sub(r"[^\w.-]+", "-", note_type.name, flags=re.UNICODE).strip(".-") or f"note-type-{note_type.id}"
        relative = f".agents/profiles/{profile}/note-type-references/{note_type.id}-{safe_name}.md"
        path = self._checked_path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            field_rows = "\n".join(f"{index}. {name}" for index, name in enumerate(fields, 1))
            template_rows = "\n".join(f"- {template.get('name', f'Gabarit {index}') if isinstance(template, dict) else f'Gabarit {index}'}" for index, template in enumerate(templates, 1))
            anki_id = note_type.anki_id if note_type.anki_id is not None else "indisponible"
            content = (
                f"# Référence — {note_type.name}\n\n> **À compléter**\n\n"
                f"- Profil : `{profile}`\n- Identifiant SQLite local : `{note_type.id}`\n"
                f"- Identifiant Anki : `{anki_id}`\n\n## Champs (ordre du modèle)\n\n"
                f"{field_rows}\n\n## Gabarits\n\n{template_rows}\n\n"
                "## Rôle pédagogique\n\nÀ compléter.\n\n"
                "## Règles de remplissage et de rendu\n\nÀ compléter.\n\n"
                "## Exemples\n\nÀ compléter.\n"
            )
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(content)
        return relative

    def _write_associations(
        self,
        index_path: Path,
        profile: str,
        associations: dict[int, str],
        expected_content: str | None,
    ) -> None:
        index_path.parent.mkdir(parents=True, exist_ok=True)
        lines = (expected_content or "").splitlines()
        if not lines:
            lines = [
                "# Références des types de notes",
                "",
                f"Profil : `{profile}`",
                "",
                "| ID local | Fiche relative |",
                "|---:|---|",
            ]
        indexed_rows: dict[int, int] = {}
        for line_index, line in enumerate(lines):
            row_match = re.fullmatch(r"\|\s*(\d+)\s*\|\s*`([^`]+)`\s*\|", line.strip())
            if row_match:
                indexed_rows[int(row_match.group(1))] = line_index
        for note_type_id, relative_path in sorted(associations.items()):
            row = f"| {note_type_id} | `{relative_path}` |"
            old_index = indexed_rows.get(note_type_id)
            if old_index is None:
                lines.append(row)
            elif lines[old_index] != row:
                lines[old_index] = row
        content = "\n".join(lines).rstrip() + "\n"
        if content == expected_content:
            return
        descriptor, temporary_name = tempfile.mkstemp(prefix=".note-type-references-", dir=index_path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
            self._checked_path(index_path.relative_to(self.root).as_posix())
            current_content = index_path.read_text(encoding="utf-8") if index_path.is_file() else None
            if current_content != expected_content:
                raise FileExistsError("Le manifeste de références a été modifié pendant la mise à jour.")
            if index_path.is_symlink():
                raise ValueError("Le manifeste de références est un lien symbolique.")
            os.replace(temporary_name, index_path)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
