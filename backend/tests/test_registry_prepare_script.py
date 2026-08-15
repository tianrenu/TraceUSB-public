from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest

from app.core.paths import RuntimePaths
from app.services.registry_toolpack import (
    REGISTRY_TOOLPACK_COMMIT,
    REGISTRY_TOOLPACK_LOCK_REL_PATH,
    inspect_registry_toolpack,
)


ROOT = Path(__file__).resolve().parents[2]
PREPARE_SCRIPT = ROOT / "scripts" / "prepare_registry_toolpack.ps1"
LOCK_PATH = ROOT / REGISTRY_TOOLPACK_LOCK_REL_PATH
LOCAL_SOURCE = (
    ROOT / "build" / "upstream" / "python-registry-e649a288"
)


def _require_local_source() -> Path:
    if not (LOCAL_SOURCE / ".git").exists():
        pytest.skip("Ignored pinned python-registry source is unavailable.")
    completed = subprocess.run(
        ["git", "-C", str(LOCAL_SOURCE), "rev-parse", "HEAD"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    if (
        completed.returncode != 0
        or completed.stdout.strip().lower() != REGISTRY_TOOLPACK_COMMIT
    ):
        pytest.skip("Ignored python-registry source is not at the pinned commit.")
    return LOCAL_SOURCE


def test_registry_prepare_script_is_exact_no_overwrite_and_staged() -> None:
    source = PREPARE_SCRIPT.read_text(encoding="utf-8")

    assert REGISTRY_TOOLPACK_COMMIT in source
    assert "rev-parse --verify HEAD" in source
    assert "destination already exists" in source
    assert "preparation never overwrites it" in source
    assert "Move-Item -LiteralPath $staging -Destination $destination" in source
    assert "Remove-Item" in source
    assert "Registry/RegistryLog.py" not in source
    assert "Invoke-WebRequest" not in source
    assert "pip install" not in source.casefold()


def test_registry_prepare_script_real_positive_and_no_overwrite(
    tmp_path: Path,
) -> None:
    source = _require_local_source()
    home = tmp_path / "TraceUSB"
    lock_target = home / REGISTRY_TOOLPACK_LOCK_REL_PATH
    lock_target.parent.mkdir(parents=True)
    shutil.copy2(LOCK_PATH, lock_target)
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PREPARE_SCRIPT),
        "-SourceRepository",
        str(source),
        "-TraceUsbHome",
        str(home),
    ]

    first = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=120,
        check=False,
    )

    assert first.returncode == 0, first.stderr
    assert "registry_toolpack_prepared=True" in first.stdout
    readiness = inspect_registry_toolpack(RuntimePaths.from_home(home))
    assert readiness.status == "ready"
    assert readiness.file_count == 5
    assert readiness.total_bytes == 106_122

    second = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=120,
        check=False,
    )

    assert second.returncode != 0
    assert "destination already exists" in second.stderr
    assert not list((home / "tools").glob(".*.staging-*"))
