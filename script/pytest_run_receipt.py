"""Reçu local pour éviter de rejouer une suite pytest déjà validée avant un push."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

RECEIPT_VERSION = 1
RECEIPT_MAX_AGE_SECONDS = 24 * 60 * 60
RECEIPT_RELATIVE_PATH = Path("ankiforge-test-cache") / "pytest-fast.json"
LCOV_RELATIVE_PATH = Path("coverage") / "lcov.info"
_GIT_REPOSITORY_ENV = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_PREFIX",
    "GIT_NAMESPACE",
)
_TEST_ENVIRONMENT_KEYS = (
    "ANKIDRAFT_DATA_DIR",
    "ANKIDRAFT_ENV",
    "ANKIDRAFT_MOCK_WEBENGINE",
    "ANKIFORGE_DATA_DIR",
    "ANKIFORGE_ENV",
    "ANKIFORGE_MOCK_WEBENGINE",
    "PYTEST_ADDOPTS",
    "PYTHONHASHSEED",
    "QT_QPA_PLATFORM",
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "QTWEBENGINE_DISABLE_SANDBOX",
)


@dataclass(frozen=True)
class PytestReceiptCandidate:
    """État immuable capturé avant une exécution pytest complète et cacheable."""

    repository: Path
    tree: str
    environment_fingerprint: str


def _git_environment() -> dict[str, str]:
    env = os.environ.copy()
    for key in _GIT_REPOSITORY_ENV:
        env.pop(key, None)
    return env


def _run_git(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    command = ["git", "-C", str(repository), *arguments]
    try:
        return subprocess.run(
            command,
            capture_output=True,
            check=False,
            env=_git_environment(),
            text=True,
        )
    except OSError as error:
        return subprocess.CompletedProcess(command, 127, "", str(error))


def get_test_tree(repository: Path) -> str | None:
    """Retourne l'arbre de l'index si le worktree le reflète exactement et est suivi."""
    unstaged = _run_git(repository, "diff", "--quiet")
    if unstaged.returncode != 0:
        return None

    untracked = _run_git(repository, "ls-files", "--others", "--exclude-standard")
    if untracked.returncode != 0 or untracked.stdout.strip():
        return None

    tree = _run_git(repository, "write-tree")
    if tree.returncode != 0:
        return None
    tree_hash = tree.stdout.strip()
    return tree_hash or None


def _receipt_path(repository: Path) -> Path | None:
    result = _run_git(repository, "rev-parse", "--git-path", str(RECEIPT_RELATIVE_PATH))
    if result.returncode != 0 or not result.stdout.strip():
        return None
    path = Path(result.stdout.strip())
    return path if path.is_absolute() else repository / path


def _lcov_fingerprint(repository: Path) -> str | None:
    report = repository / LCOV_RELATIVE_PATH
    try:
        digest = hashlib.sha256()
        with report.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def environment_fingerprint(environment: Mapping[str, str] | None = None) -> str:
    """Empreinte de l'interpréteur, des dépendances et des réglages qui influencent pytest."""
    effective_environment = dict(os.environ if environment is None else environment)
    effective_environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    effective_environment.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    effective_environment.setdefault(
        "QTWEBENGINE_CHROMIUM_FLAGS",
        "--no-sandbox --disable-gpu --disable-software-rasterizer --offscreen --disable-dev-shm-usage",
    )
    effective_environment.setdefault("ANKIDRAFT_MOCK_WEBENGINE", "1")
    effective_environment.setdefault("ANKIDRAFT_ENV", "testing")

    packages: list[tuple[str, str]] = []
    for distribution in metadata.distributions():
        name = distribution.metadata.get("Name")
        if name:
            packages.append((name.lower(), distribution.version))

    payload = {
        "python": sys.version,
        "executable": str(Path(sys.executable).resolve()),
        "platform": platform.platform(),
        "packages": sorted(packages),
        "environment": {key: effective_environment.get(key) for key in _TEST_ENVIRONMENT_KEYS},
        "command": "pytest-fast-lcov-v1",
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def is_full_suite_run(config: Any) -> bool:
    """Indique si pytest collecte toute la suite sans filtre réducteur."""
    option = config.option
    selected_paths = [str(path).replace("\\", "/").rstrip("/") for path in config.args]
    if not selected_paths:
        configured_testpaths = [str(path).replace("\\", "/").rstrip("/") for path in config.getini("testpaths")]
        if configured_testpaths != ["tests"]:
            return False
    elif selected_paths != ["tests"]:
        return False

    mark_expression = (getattr(option, "markexpr", "") or "").strip()
    if mark_expression not in {"", "not slow"}:
        return False
    if getattr(option, "keyword", ""):
        return False
    if getattr(option, "last_failed", None) or getattr(option, "failedfirst", False):
        return False
    if getattr(option, "stepwise", False) or getattr(option, "collectonly", False):
        return False
    if getattr(option, "exitfirst", False) or getattr(option, "maxfail", 0):
        return False
    return not (getattr(option, "ignore", None) or getattr(option, "ignore_glob", None) or getattr(option, "deselect", None))


def is_full_coverage_run(config: Any) -> bool:
    """Indique si pytest collecte toute la suite et produit le LCOV requis par CRAP."""
    if not is_full_suite_run(config):
        return False
    option = config.option
    if getattr(option, "cov_source", None) != ["ankidraft"]:
        return False
    cov_report = getattr(option, "cov_report", None)
    if not isinstance(cov_report, dict) or cov_report.keys() != {"lcov"}:
        return False
    report_path = str(cov_report["lcov"]).replace("\\", "/")
    if report_path != LCOV_RELATIVE_PATH.as_posix():
        return False
    return getattr(option, "cov_fail_under", None) == 0


def invalidate_receipt(repository: Path) -> None:
    """Retire un reçu avant une nouvelle exécution complète, même si elle échoue."""
    path = _receipt_path(repository)
    if path is not None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def prepare_receipt_candidate(config: Any) -> PytestReceiptCandidate | None:
    """Retire tout reçu antérieur à une suite complète et prépare les runs avec LCOV."""
    if not is_full_suite_run(config):
        return None

    repository = Path(config.rootpath).resolve()
    tree = get_test_tree(repository)
    if tree is None:
        return None

    invalidate_receipt(repository)
    option = config.option
    if not is_full_coverage_run(config) or getattr(option, "numprocesses", 0) not in (0, None):
        return None

    candidate = PytestReceiptCandidate(
        repository=repository,
        tree=tree,
        environment_fingerprint=environment_fingerprint(),
    )
    return candidate


def record_receipt(
    repository: Path,
    tree: str,
    runtime_fingerprint: str,
    *,
    completed_at: float | None = None,
) -> bool:
    """Écrit atomiquement un reçu seulement si arbre et rapport LCOV sont disponibles."""
    if get_test_tree(repository) != tree:
        return False
    lcov_hash = _lcov_fingerprint(repository)
    path = _receipt_path(repository)
    if lcov_hash is None or path is None:
        return False

    payload = {
        "version": RECEIPT_VERSION,
        "tree": tree,
        "environment": runtime_fingerprint,
        "lcov_sha256": lcov_hash,
        "completed_at": completed_at if completed_at is not None else time.time(),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            json.dump(payload, stream, sort_keys=True)
            stream.write("\n")
            temporary_path = Path(stream.name)
        os.replace(temporary_path, path)
    except OSError:
        return False
    return True


def finalize_receipt_candidate(candidate: PytestReceiptCandidate | None, exit_status: int) -> None:
    """Persiste le reçu après succès du processus pytest, avant son arrêt contrôlé."""
    if candidate is None or exit_status != 0:
        return
    record_receipt(candidate.repository, candidate.tree, candidate.environment_fingerprint)


def has_valid_receipt(
    repository: Path,
    expected_tree: str,
    runtime_fingerprint: str,
    *,
    now: float | None = None,
) -> bool:
    """Valide le reçu contre le commit poussé, le worktree, l'environnement et le LCOV."""
    if not expected_tree or get_test_tree(repository) != expected_tree:
        return False
    path = _receipt_path(repository)
    lcov_hash = _lcov_fingerprint(repository)
    if path is None or lcov_hash is None:
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        completed_at = float(payload["completed_at"])
        current_time = now if now is not None else time.time()
        age_seconds = current_time - completed_at
        return (
            payload.get("version") == RECEIPT_VERSION
            and payload.get("tree") == expected_tree
            and payload.get("environment") == runtime_fingerprint
            and payload.get("lcov_sha256") == lcov_hash
            and 0 <= age_seconds <= RECEIPT_MAX_AGE_SECONDS
        )
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return False
