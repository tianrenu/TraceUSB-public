from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess

import pytest

from app.core.paths import RuntimePaths
from app.services.yara_x_toolpack import (
    YARA_X_ASSET_SHA256,
    YARA_X_LICENSE_SHA256,
    YARA_X_TOOLPACK_LOCK_REL_PATH,
    inspect_yara_x_toolpack,
)


ROOT = Path(__file__).resolve().parents[2]
PREPARE_SCRIPT = ROOT / "scripts" / "prepare_yara_x_toolpack.ps1"
LOCK_PATH = ROOT / YARA_X_TOOLPACK_LOCK_REL_PATH
RESEARCH_ROOT = ROOT / "build" / "yara-x-v1.19.0-research"
OFFLINE_ARCHIVE = (
    RESEARCH_ROOT
    / "yara-x-v1.19.0-x86_64-pc-windows-msvc.zip"
)
OFFLINE_LICENSE = RESEARCH_ROOT / "LICENSE.raw"


def _require_offline_inputs() -> tuple[Path, Path]:
    if not OFFLINE_ARCHIVE.is_file() or not OFFLINE_LICENSE.is_file():
        pytest.skip("Ignored official YARA-X research inputs are unavailable.")
    if (
        sha256(OFFLINE_ARCHIVE.read_bytes()).hexdigest()
        != YARA_X_ASSET_SHA256
        or sha256(OFFLINE_LICENSE.read_bytes()).hexdigest()
        != YARA_X_LICENSE_SHA256
    ):
        pytest.skip("Ignored official YARA-X research inputs are not pinned.")
    return OFFLINE_ARCHIVE, OFFLINE_LICENSE


def _home(tmp_path: Path, name: str) -> Path:
    home = tmp_path / name
    target = home / YARA_X_TOOLPACK_LOCK_REL_PATH
    target.parent.mkdir(parents=True)
    shutil.copy2(LOCK_PATH, target)
    return home


def _command(
    home: Path,
    archive: Path,
    license_file: Path,
    *extra: str,
) -> list[str]:
    return [
        "powershell",
        "-NoLogo",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PREPARE_SCRIPT),
        "-TraceUsbHome",
        str(home),
        "-ArchivePath",
        str(archive),
        "-LicensePath",
        str(license_file),
        *extra,
    ]


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=120,
        check=False,
    )


def test_yara_x_prepare_script_is_pinned_staged_and_source_only() -> None:
    source = PREPARE_SCRIPT.read_text(encoding="utf-8")

    assert "Set-StrictMode -Version Latest" in source
    assert YARA_X_ASSET_SHA256 in source
    assert YARA_X_LICENSE_SHA256 in source
    assert "Get-AuthenticodeSignature" in source
    assert "yara-x-cli 1.19.0" in source
    assert "Move-Item -LiteralPath $staging -Destination $destination" in source
    assert "destination exists; use -Force" in source
    assert "Invoke-WebRequest" in source
    assert "Expand-Archive" not in source


def test_yara_x_prepare_script_offline_no_overwrite_force_and_readiness(
    tmp_path: Path,
) -> None:
    archive, license_file = _require_offline_inputs()
    home = _home(tmp_path, "TraceUSB")
    command = _command(home, archive, license_file)

    first = _run(command)
    assert first.returncode == 0, first.stderr
    assert "yara_x_toolpack_prepared=True" in first.stdout
    readiness = inspect_yara_x_toolpack(RuntimePaths.from_home(home))
    assert readiness.status == "ready"
    assert readiness.file_count == 2
    assert readiness.total_bytes == 24_886_245
    assert readiness.as_dict()["public_binary_ready"] is False

    second = _run(command)
    assert second.returncode != 0
    assert "destination exists; use -Force" in second.stderr
    assert inspect_yara_x_toolpack(
        RuntimePaths.from_home(home)
    ).status == "ready"
    assert not list((home / "tools").glob(".yara-x-v1.19.0.*-*"))

    forced = _run(_command(home, archive, license_file, "-Force"))
    assert forced.returncode == 0, forced.stderr
    assert inspect_yara_x_toolpack(
        RuntimePaths.from_home(home)
    ).status == "ready"
    assert not list((home / "tools").glob(".yara-x-v1.19.0.*-*"))


@pytest.mark.parametrize("target", ["archive", "license"])
def test_yara_x_prepare_script_rejects_offline_input_tamper_without_residue(
    tmp_path: Path,
    target: str,
) -> None:
    archive, license_file = _require_offline_inputs()
    home = _home(tmp_path, f"TraceUSB-{target}")
    mutated = tmp_path / f"mutated-{target}.bin"
    original = archive if target == "archive" else license_file
    value = bytearray(original.read_bytes())
    value[len(value) // 2] ^= 0x01
    mutated.write_bytes(value)

    completed = _run(
        _command(
            home,
            mutated if target == "archive" else archive,
            mutated if target == "license" else license_file,
        )
    )

    assert completed.returncode != 0
    assert "SHA256 does not match the pinned value" in completed.stderr
    assert inspect_yara_x_toolpack(
        RuntimePaths.from_home(home)
    ).status == "missing"
    assert not list((home / "tools").glob(".yara-x-v1.19.0.*-*"))
