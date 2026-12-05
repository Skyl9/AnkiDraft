"""Tests du reçu local de réussite pytest utilisé par le hook pre-push."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from script.pytest_run_receipt import (
    finalize_receipt_candidate,
    get_test_tree,
    has_valid_receipt,
    is_full_coverage_run,
    prepare_receipt_candidate,
    record_receipt,
)


def _git(root: Path, *args: str) -> str:
    env = dict(os.environ)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(key, None)
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        check=True,
        env=env,
        text=True,
    )
    return result.stdout.strip()


def _git_repo(tmp_path: Path) -> Path:
    if shutil.which("git") is None:
        pytest.skip("Git est requis pour tester l'empreinte du dépôt")
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Pytest")
    _git(root, "config", "user.email", "pytest@example.invalid")
    (root / ".gitignore").write_text("coverage/\n", encoding="utf-8")
    (root / "source.py").write_text("value = 1\n", encoding="utf-8")
    _git(root, "add", ".gitignore", "source.py")
    return root


def test_full_coverage_run_is_cacheable_only_without_selection_filters() -> None:
    option = SimpleNamespace(
        markexpr="not slow",
        keyword="",
        last_failed=None,
        failedfirst=False,
        stepwise=False,
        collectonly=False,
        maxfail=0,
        exitfirst=False,
        cov_source=["ankidraft"],
        cov_report={"lcov": "coverage/lcov.info"},
        cov_fail_under=0,
        ignore=None,
        ignore_glob=None,
        deselect=None,
    )
    config = SimpleNamespace(args=["tests"], option=option)

    assert is_full_coverage_run(config)

    option.cov_report = {"lcov": r"coverage\lcov.info"}
    assert is_full_coverage_run(config)
    option.cov_report = {"lcov": "coverage/lcov.info"}

    default_config = SimpleNamespace(args=[], option=option, getini=lambda _: ["tests"])
    assert is_full_coverage_run(default_config)

    nonstandard_testpaths = SimpleNamespace(args=[], option=option, getini=lambda _: ["tests/ui"])
    assert not is_full_coverage_run(nonstandard_testpaths)

    option.keyword = "gallery"
    assert not is_full_coverage_run(config)

    option.keyword = ""
    option.markexpr = "unit"
    assert not is_full_coverage_run(config)

    option.markexpr = "not slow"
    option.cov_report = {"term": ""}
    assert not is_full_coverage_run(config)


def test_test_tree_requires_staged_files_to_match_and_no_untracked_files(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)

    initial_tree = get_test_tree(root)
    assert initial_tree is not None

    (root / "source.py").write_text("value = 2\n", encoding="utf-8")
    assert get_test_tree(root) is None

    _git(root, "add", "source.py")
    staged_tree = get_test_tree(root)
    assert staged_tree is not None
    assert staged_tree != initial_tree

    (root / "untracked_test.py").write_text("def test_new(): pass\n", encoding="utf-8")
    assert get_test_tree(root) is None


def test_receipt_requires_same_tree_environment_and_lcov(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)
    tree = get_test_tree(root)
    assert tree is not None
    lcov = root / "coverage" / "lcov.info"
    lcov.parent.mkdir()
    lcov.write_text("TN:\nSF:source.py\nend_of_record\n", encoding="utf-8")

    assert record_receipt(root, tree, "runtime-a", completed_at=100.0)
    assert has_valid_receipt(root, tree, "runtime-a", now=200.0)
    assert not has_valid_receipt(root, tree, "runtime-b", now=200.0)
    assert not has_valid_receipt(root, "different-tree", "runtime-a", now=200.0)
    assert not has_valid_receipt(root, tree, "runtime-a", now=100.0 + 60 * 60 * 25)

    lcov.write_text("TN:\nSF:changed.py\nend_of_record\n", encoding="utf-8")
    assert not has_valid_receipt(root, tree, "runtime-a", now=200.0)


def test_candidate_receipt_is_written_only_after_successful_full_run(tmp_path: Path) -> None:
    root = _git_repo(tmp_path)
    lcov = root / "coverage" / "lcov.info"
    lcov.parent.mkdir()
    lcov.write_text("TN:\nSF:source.py\nend_of_record\n", encoding="utf-8")
    option = SimpleNamespace(
        markexpr="not slow",
        keyword="",
        last_failed=None,
        failedfirst=False,
        stepwise=False,
        collectonly=False,
        maxfail=0,
        exitfirst=False,
        cov_source=["ankidraft"],
        cov_report={"lcov": "coverage/lcov.info"},
        cov_fail_under=0,
        ignore=None,
        ignore_glob=None,
        deselect=None,
        numprocesses=0,
    )
    config = SimpleNamespace(args=["tests"], option=option, rootpath=root)

    failed_candidate = prepare_receipt_candidate(config)
    assert failed_candidate is not None
    finalize_receipt_candidate(failed_candidate, 1)
    assert not has_valid_receipt(root, failed_candidate.tree, failed_candidate.environment_fingerprint)

    passed_candidate = prepare_receipt_candidate(config)
    assert passed_candidate is not None
    finalize_receipt_candidate(passed_candidate, 0)
    assert has_valid_receipt(root, passed_candidate.tree, passed_candidate.environment_fingerprint)
