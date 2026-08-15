from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

from app.services.yara_ruleset_pack import load_yara_ruleset_pack


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "build_yara_ruleset_pack.py"
RULE = b'''rule TraceUSB_Builder_Test {
  strings:
    $marker = "TRACEUSB_BUILDER_TEST"
  condition:
    $marker
}
'''


def _command(
    rules: Path,
    license_file: Path,
    output: Path,
) -> list[str]:
    return [
        sys.executable,
        str(SCRIPT),
        "--rules-dir",
        str(rules),
        "--license-file",
        str(license_file),
        "--output",
        str(output),
        "--name",
        "TraceUSB Builder Test",
        "--version",
        "1.0",
        "--source-kind",
        "local_curated",
        "--revision",
        "synthetic",
        "--license-expression",
        "Apache-2.0",
    ]


def test_yara_ruleset_builder_is_deterministic_and_validated(
    tmp_path: Path,
) -> None:
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "marker.yar").write_bytes(RULE)
    license_file = tmp_path / "LICENSE.txt"
    license_file.write_text("Apache-2.0 synthetic fixture\n", encoding="utf-8")
    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"

    one = subprocess.run(
        _command(rules, license_file, first),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    two = subprocess.run(
        _command(rules, license_file, second),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )

    assert one.returncode == 0, one.stderr
    assert two.returncode == 0, two.stderr
    assert "yara_ruleset_pack_built=True" in one.stdout
    assert first.read_bytes() == second.read_bytes()
    assert sha256(first.read_bytes()).hexdigest() in one.stdout
    with first.open("rb") as stream:
        pack = load_yara_ruleset_pack(stream)
    assert pack.name == "TraceUSB Builder Test"
    assert pack.rules[0].path == "rules/marker.yar"
    with zipfile.ZipFile(first) as archive:
        assert archive.namelist() == [
            "manifest.json",
            "licenses/RULESET_LICENSE.txt",
            "rules/marker.yar",
        ]
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["license"]["redistribution_in_traceusb"] is False
    assert manifest["source"]["provenance_status"].startswith(
        "operator_declared"
    )


def test_yara_ruleset_builder_refuses_overwrite_without_force(
    tmp_path: Path,
) -> None:
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "marker.yar").write_bytes(RULE)
    license_file = tmp_path / "LICENSE.txt"
    license_file.write_text("Apache-2.0 synthetic fixture\n", encoding="utf-8")
    output = tmp_path / "ruleset.zip"
    output.write_bytes(b"existing")

    completed = subprocess.run(
        _command(rules, license_file, output),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )

    assert completed.returncode != 0
    assert output.read_bytes() == b"existing"


def test_yara_ruleset_builder_rejects_include_policy(
    tmp_path: Path,
) -> None:
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "bad.yar").write_text(
        'include "outside.yar"\nrule X { condition: true }\n',
        encoding="utf-8",
    )
    license_file = tmp_path / "LICENSE.txt"
    license_file.write_text("Apache-2.0 synthetic fixture\n", encoding="utf-8")
    output = tmp_path / "ruleset.zip"

    completed = subprocess.run(
        _command(rules, license_file, output),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )

    assert completed.returncode != 0
    assert not output.exists()
