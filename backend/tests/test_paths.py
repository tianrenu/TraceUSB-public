from pathlib import Path

import pytest

from app.core.paths import RuntimePaths


def test_runtime_paths_derive_from_home(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    assert runtime.traceusb_home == tmp_path.resolve()
    assert runtime.cases_root == tmp_path.resolve() / "cases"
    assert runtime.config_dir == tmp_path.resolve() / "config"
    assert runtime.logs_dir == tmp_path.resolve() / "logs"
    assert runtime.case_dir("CASE-1") == tmp_path.resolve() / "cases" / "CASE-1"
    assert runtime.rel_to_home(tmp_path / "cases" / "CASE-1" / "audit.log") == Path(
        "cases/CASE-1/audit.log"
    )


def test_runtime_paths_join_relative(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    assert runtime.abs_from_rel("cases/CASE-1/evidence/raw/a.txt") == (
        tmp_path.resolve() / "cases" / "CASE-1" / "evidence" / "raw" / "a.txt"
    )


def test_abs_from_rel_rejects_absolute_path(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(ValueError):
        runtime.abs_from_rel(tmp_path / "cases" / "CASE-1" / "audit.log")


def test_abs_from_rel_rejects_drive_relative_path(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(ValueError):
        runtime.abs_from_rel(r"D:cases\CASE-1\audit.log")


def test_abs_from_rel_rejects_current_drive_relative_path():
    runtime = RuntimePaths.from_home(Path.cwd())
    drive_relative_path = f"{Path.cwd().drive}cases\\CASE-1\\audit.log"

    with pytest.raises(ValueError):
        runtime.abs_from_rel(drive_relative_path)


def test_abs_from_rel_rejects_root_relative_path(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(ValueError):
        runtime.abs_from_rel(r"\cases\CASE-1\audit.log")


def test_abs_from_rel_rejects_parent_escape(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(ValueError):
        runtime.abs_from_rel("cases/../../outside.txt")


def test_runtime_paths_restore_after_home_root_changes(tmp_path):
    old_home = tmp_path / "old-home"
    new_home = tmp_path / "new-home"
    old_runtime = RuntimePaths.from_home(old_home)
    new_runtime = RuntimePaths.from_home(new_home)

    rel_path = old_runtime.rel_to_home(
        old_home / "cases" / "CASE-1" / "evidence" / "raw" / "a.txt"
    )

    assert rel_path == Path("cases/CASE-1/evidence/raw/a.txt")
    assert new_runtime.abs_from_rel(rel_path) == (
        new_home.resolve() / "cases" / "CASE-1" / "evidence" / "raw" / "a.txt"
    )
