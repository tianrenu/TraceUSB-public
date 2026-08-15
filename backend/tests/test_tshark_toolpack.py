from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services import tshark_toolpack as toolpack


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _write_small_toolpack(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[RuntimePaths, Path]:
    repository_root = Path(__file__).resolve().parents[2]
    tracked_lock = json.loads(
        (
            repository_root / toolpack.TSHARK_TOOLPACK_LOCK_REL_PATH
        ).read_text(encoding="utf-8")
    )
    files_by_name = {
        "COPYING.txt": b"synthetic GPL fixture\n",
        "tshark.exe": b"synthetic tshark fixture\n",
    }
    files = [
        {
            "path": name,
            "size": len(content),
            "sha256": _sha256(content),
        }
        for name, content in sorted(files_by_name.items(), key=lambda item: item[0].casefold())
    ]
    total_bytes = sum(item["size"] for item in files)
    monkeypatch.setattr(toolpack, "_EXPECTED_FILE_COUNT", len(files))
    monkeypatch.setattr(toolpack, "_EXPECTED_TOTAL_BYTES", total_bytes)
    manifest_bytes = json.dumps(
        files,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    lock = {
        "schema_version": toolpack.TSHARK_TOOLPACK_LOCK_SCHEMA,
        "component": toolpack.TSHARK_TOOLPACK_COMPONENT,
        "engine_version": toolpack.TSHARK_TOOLPACK_VERSION,
        "engine_version_first_line": (
            "TShark (Wireshark) 4.6.7 (v4.6.7-0-gb439fb7b47a9)."
        ),
        "platform": toolpack.TSHARK_TOOLPACK_PLATFORM,
        "pack_directory": toolpack.TSHARK_TOOLPACK_DIRECTORY,
        "source_kind": "official_normal_installer_directory",
        "upstream": {
            "project_url": "https://www.wireshark.org/",
            "download_url": (
                "https://www.wireshark.org/download/win64/"
                "Wireshark-4.6.7-x64.exe"
            ),
            "installer_filename": "Wireshark-4.6.7-x64.exe",
            "installer_size": 97_612_640,
            "installer_sha256": (
                "e67cfc2b4462cce93aecb67972d5079e85b8fe575fb18858f9260b6ec7b37258"
            ),
            "authenticode_status": "Valid",
            "authenticode_subject": "Wireshark Foundation",
            "authenticode_thumbprint": (
                "28D232A9F192D40BA16E5BF94EDFDF2FF21B64EA"
            ),
            "source_tag_url": (
                "https://gitlab.com/wireshark/wireshark/-/tree/v4.6.7"
            ),
            "source_archive_url": (
                "https://www.wireshark.org/download/src/wireshark-4.6.7.tar.xz"
            ),
        },
        "license": {
            "spdx_expression": "GPL-2.0-or-later",
            "pack_license_file": "COPYING.txt",
            "upstream_license_url": (
                "https://gitlab.com/wireshark/wireshark/-/raw/v4.6.7/COPYING"
            ),
            "redistribution_gate": (
                "future_binary_distribution_requires_independent_gpl_and_"
                "binary_readiness_review"
            ),
        },
        "closure": {
            "profile": "minimal-core-v1",
            "name_resolution_disabled": True,
            "plugins_allowed": False,
            "lua_scripts_allowed": False,
            "extcap_allowed": False,
            "pe_imports": tracked_lock["closure"]["pe_imports"],
        },
        "protocol_analysis": tracked_lock["protocol_analysis"],
        "file_count": len(files),
        "total_bytes": total_bytes,
        "files_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "files": files,
    }
    lock_path = home / toolpack.TSHARK_TOOLPACK_LOCK_REL_PATH
    lock_path.parent.mkdir(parents=True)
    lock_path.write_text(json.dumps(lock), encoding="utf-8")
    pack_root = home / toolpack.TSHARK_TOOLPACK_REL_PATH
    pack_root.mkdir(parents=True)
    for name, content in files_by_name.items():
        (pack_root / name).write_bytes(content)
    return RuntimePaths.from_home(home), pack_root


def test_tracked_tshark_lock_has_exact_canonical_manifest() -> None:
    root = Path(__file__).resolve().parents[2]
    lock = json.loads(
        (root / toolpack.TSHARK_TOOLPACK_LOCK_REL_PATH).read_text(encoding="utf-8")
    )

    files = toolpack._validate_lock(lock)

    assert len(files) == 44
    assert sum(item["size"] for item in files) == 115_217_362
    assert files == sorted(files, key=lambda item: item["path"].casefold())
    assert {item["path"] for item in files} >= {"tshark.exe", "COPYING.txt"}
    assert all(not item["path"].casefold().endswith(".lua") for item in files)


def test_tshark_toolpack_readiness_reports_missing_pack(tmp_path: Path) -> None:
    home = tmp_path / "TraceUSB"
    lock_path = home / toolpack.TSHARK_TOOLPACK_LOCK_REL_PATH
    lock_path.parent.mkdir(parents=True)
    repository_root = Path(__file__).resolve().parents[2]
    lock_path.write_bytes(
        (repository_root / toolpack.TSHARK_TOOLPACK_LOCK_REL_PATH).read_bytes()
    )

    readiness = toolpack.inspect_tshark_toolpack(
        RuntimePaths.from_home(home),
        enforce_platform=False,
    )

    assert readiness.status == "missing"
    assert readiness.reason_code == "tool_pack_unavailable"
    assert readiness.as_dict()["deep_protocol_analysis_available"] is False
    assert readiness.as_dict()["header_pcap_analysis_available"] is True


def test_tshark_toolpack_resolves_exact_small_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, _ = _write_small_toolpack(tmp_path / "TraceUSB", monkeypatch)

    resolved = toolpack.resolve_tshark_toolpack(
        runtime,
        enforce_platform=False,
    )

    assert resolved.engine_version == "4.6.7"
    assert resolved.file_count == 2
    assert resolved.executable.name == "tshark.exe"
    assert resolved.total_bytes == toolpack._EXPECTED_TOTAL_BYTES
    assert toolpack.inspect_tshark_toolpack(
        runtime,
        enforce_platform=False,
    ).status == "ready"


@pytest.mark.parametrize("mutation", ["hash", "unexpected", "directory"])
def test_tshark_toolpack_integrity_failures_are_controlled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    runtime, pack_root = _write_small_toolpack(tmp_path / "TraceUSB", monkeypatch)
    if mutation == "hash":
        (pack_root / "tshark.exe").write_bytes(b"tampered tshark fixture\n")
    elif mutation == "unexpected":
        (pack_root / "unexpected.dll").write_bytes(b"unexpected")
    else:
        (pack_root / "plugins").mkdir()

    readiness = toolpack.inspect_tshark_toolpack(
        runtime,
        enforce_platform=False,
    )

    assert readiness.status == "invalid"
    assert readiness.reason_code == "tool_pack_integrity_failed"


def test_tshark_toolpack_rejects_symlink_when_supported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, pack_root = _write_small_toolpack(tmp_path / "TraceUSB", monkeypatch)
    target = pack_root / "COPYING.target"
    target.write_bytes((pack_root / "COPYING.txt").read_bytes())
    (pack_root / "COPYING.txt").unlink()
    try:
        (pack_root / "COPYING.txt").symlink_to(target.name)
    except OSError:
        pytest.skip("Current Windows policy does not allow an unprivileged symlink.")

    readiness = toolpack.inspect_tshark_toolpack(
        runtime,
        enforce_platform=False,
    )

    assert readiness.status == "invalid"
    assert readiness.reason_code == "tool_pack_integrity_failed"
