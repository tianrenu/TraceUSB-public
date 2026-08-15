from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from app.core.paths import RuntimePaths
from app.services.tshark_toolpack import (
    TSHARK_TOOLPACK_LOCK_REL_PATH,
    inspect_tshark_toolpack,
)


ROOT = Path(__file__).resolve().parents[2]
PROBE_SCRIPT = ROOT / "scripts" / "probe_tshark_toolpack_closure.py"
PREPARE_SCRIPT = ROOT / "scripts" / "prepare_tshark_toolpack.ps1"
LOCK_PATH = ROOT / TSHARK_TOOLPACK_LOCK_REL_PATH
RESEARCH_PACK = (
    ROOT
    / "build"
    / "tool-research"
    / "wireshark-4.6.7"
    / "minimal-core-v1"
)


def _require_research_pack() -> Path:
    if not (RESEARCH_PACK / "tshark.exe").is_file():
        pytest.skip("Ignored local TShark research pack is unavailable.")
    return RESEARCH_PACK


def test_tshark_closure_probe_script_is_stdlib_and_fail_closed() -> None:
    source = PROBE_SCRIPT.read_text(encoding="utf-8")
    prepare = PREPARE_SCRIPT.read_text(encoding="utf-8")

    assert "import pefile" not in source
    assert "parse_delay_import_directory" in source
    assert "Not every locked PE file is reachable" in source
    assert 'subprocess.run(' in source
    assert '"WIRESHARK_PLUGIN_DIR"' in source
    assert "probe_tshark_toolpack_closure.py" in prepare
    assert "TShark PE import or locked-field closure probe failed." in prepare
    assert "destination already exists" in prepare
    assert "Move-Item -LiteralPath $staging -Destination $destination" in prepare


def test_tshark_closure_and_locked_fields_real_probe(tmp_path: Path) -> None:
    pack = _require_research_pack()
    output = tmp_path / "closure-result.json"

    completed = subprocess.run(
        [
            sys.executable,
            str(PROBE_SCRIPT),
            "--pack-root",
            str(pack),
            "--lock",
            str(LOCK_PATH),
            "--json-output",
            str(output),
        ],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=180,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "tshark_closure_probe=True" in completed.stdout
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["pe_file_count"] == 37
    assert result["reachable_pe_file_count"] == 37
    assert result["system_dependency_count"] == 31
    assert result["missing_local_dependency_count"] == 0
    assert result["field_count"] == 54
    assert result["field_probe_skipped"] is False


def test_tshark_closure_probe_rejects_lock_drift(tmp_path: Path) -> None:
    pack = _require_research_pack()
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    lock["closure"]["pe_imports"]["system_dependencies"][-1] = "wrong.dll"
    mutated = tmp_path / "mutated.lock.json"
    mutated.write_text(json.dumps(lock), encoding="utf-8")

    completed = subprocess.run(
        [
            sys.executable,
            str(PROBE_SCRIPT),
            "--pack-root",
            str(pack),
            "--lock",
            str(mutated),
            "--skip-field-probe",
        ],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=180,
        check=False,
    )

    assert completed.returncode != 0
    assert "tshark_closure_probe=False" in completed.stderr
    assert str(pack) not in completed.stderr


def test_prepare_tshark_toolpack_real_positive_and_no_overwrite(
    tmp_path: Path,
) -> None:
    pack = _require_research_pack()
    home = tmp_path / "TraceUSB"
    (home / TSHARK_TOOLPACK_LOCK_REL_PATH).parent.mkdir(parents=True)
    shutil.copy2(LOCK_PATH, home / TSHARK_TOOLPACK_LOCK_REL_PATH)
    (home / "scripts").mkdir()
    shutil.copy2(PROBE_SCRIPT, home / "scripts" / PROBE_SCRIPT.name)

    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PREPARE_SCRIPT),
        "-SourceDirectory",
        str(pack),
        "-TraceUsbHome",
        str(home),
        "-PythonExecutable",
        sys.executable,
    ]
    first = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=240,
        check=False,
    )

    assert first.returncode == 0, first.stderr
    assert "tshark_toolpack_prepared=True" in first.stdout
    assert "tshark_closure_probe=True" in first.stdout
    readiness = inspect_tshark_toolpack(RuntimePaths.from_home(home))
    assert readiness.status == "ready"
    assert readiness.file_count == 44

    second = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=180,
        check=False,
    )

    assert second.returncode != 0
    assert "destination already exists" in second.stderr
    assert not list((home / "tools").glob(".*.staging-*"))
