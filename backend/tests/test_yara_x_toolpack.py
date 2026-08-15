from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services import yara_x_toolpack as toolpack


REPO_ROOT = Path(__file__).resolve().parents[2]
TRACKED_LOCK = (
    REPO_ROOT / "packaging" / "toolpacks" / "yara-x-v1.19.0.lock.json"
)


def _manifest_digest(files: list[dict[str, object]]) -> str:
    value = "".join(
        f"{item['path']}|{item['size']}|{item['sha256']}\n"
        for item in sorted(files, key=lambda item: str(item["path"]))
    )
    return sha256(value.encode("utf-8")).hexdigest()


def _seed_small_toolpack(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[RuntimePaths, dict, Path]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    lock = json.loads(TRACKED_LOCK.read_text(encoding="utf-8"))
    payloads = {
        toolpack.YARA_X_LICENSE_NAME: b"BSD fixture\n",
        toolpack.YARA_X_EXECUTABLE_NAME: b"MZ synthetic yr fixture\n",
    }
    expected_files = {}
    for path, payload in payloads.items():
        expected_files[path] = {
            "size": len(payload),
            "sha256": sha256(payload).hexdigest(),
        }
    total = sum(len(value) for value in payloads.values())
    monkeypatch.setattr(toolpack, "_EXPECTED_FILES", expected_files)
    monkeypatch.setattr(toolpack, "YARA_X_TOOLPACK_TOTAL_BYTES", total)
    monkeypatch.setattr(
        toolpack,
        "YARA_X_EXECUTABLE_SIZE",
        len(payloads[toolpack.YARA_X_EXECUTABLE_NAME]),
    )
    monkeypatch.setattr(
        toolpack,
        "YARA_X_EXECUTABLE_SHA256",
        expected_files[toolpack.YARA_X_EXECUTABLE_NAME]["sha256"],
    )
    lock["binary"]["size"] = len(payloads[toolpack.YARA_X_EXECUTABLE_NAME])
    lock["binary"]["sha256"] = expected_files[
        toolpack.YARA_X_EXECUTABLE_NAME
    ]["sha256"]
    lock["total_bytes"] = total
    for item in lock["files"]:
        item.update(expected_files[item["path"]])
    lock["files_manifest_sha256"] = _manifest_digest(lock["files"])

    pack_root = runtime.traceusb_home / toolpack.YARA_X_TOOLPACK_REL_PATH
    pack_root.mkdir(parents=True)
    for path, payload in payloads.items():
        (pack_root / path).write_bytes(payload)
    lock_path = runtime.traceusb_home / toolpack.YARA_X_TOOLPACK_LOCK_REL_PATH
    lock_path.parent.mkdir(parents=True)
    lock_path.write_text(
        json.dumps(lock, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return runtime, lock, pack_root


def test_tracked_yara_x_lock_has_exact_official_release_identity() -> None:
    lock = json.loads(TRACKED_LOCK.read_text(encoding="utf-8"))
    files = toolpack.validate_yara_x_toolpack_lock(lock)

    assert lock["engine_version"] == "1.19.0"
    assert lock["source_commit"] == (
        "fe40349ea12c5ccb89aae9f304b979c4fb410f66"
    )
    assert lock["upstream"]["asset_sha256"] == (
        "a68d3fcc9cb846a92a1233a6581ee21e777cd5c404d00eebf0628b25900c4f0d"
    )
    assert lock["binary"]["authenticode_status"] == "NotSigned"
    assert lock["license"]["spdx_expression"] == "BSD-3-Clause"
    assert lock["release_policy"] == {
        "code_signing_verified": False,
        "public_binary_ready": False,
        "transitive_dependency_license_review_complete": False,
        "network_required": False,
    }
    assert [item["path"] for item in files] == [
        "LICENSE.YARA-X.txt",
        "yr.exe",
    ]


def test_yara_x_toolpack_resolves_exact_fixture_without_path_projection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, lock, pack_root = _seed_small_toolpack(tmp_path, monkeypatch)

    resolved = toolpack.resolve_yara_x_toolpack(
        runtime,
        enforce_platform=False,
    )
    readiness = toolpack.inspect_yara_x_toolpack(
        runtime,
        enforce_platform=False,
    ).as_dict()

    assert resolved.root == pack_root.resolve()
    assert resolved.executable == (
        pack_root / toolpack.YARA_X_EXECUTABLE_NAME
    )
    assert resolved.engine_version == "1.19.0"
    assert resolved.source_commit == lock["source_commit"]
    assert readiness["status"] == "ready"
    assert readiness["analysis_available"] is True
    assert readiness["binary_authenticode_signed"] is False
    assert readiness["public_binary_ready"] is False
    assert readiness["transitive_dependency_license_review_complete"] is False
    assert "path" not in readiness
    assert str(pack_root) not in json.dumps(readiness)


def test_yara_x_toolpack_missing_is_readiness_blocker(tmp_path: Path) -> None:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    lock_target = runtime.traceusb_home / toolpack.YARA_X_TOOLPACK_LOCK_REL_PATH
    lock_target.parent.mkdir(parents=True)
    lock_target.write_bytes(TRACKED_LOCK.read_bytes())

    readiness = toolpack.inspect_yara_x_toolpack(
        runtime,
        enforce_platform=False,
    )

    assert readiness.status == "missing"
    assert readiness.reason_code == "yara_x_tool_pack_unavailable"
    assert readiness.as_dict()["analysis_available"] is False


@pytest.mark.parametrize("mutation", ["file", "unexpected", "lock_manifest"])
def test_yara_x_toolpack_tamper_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    runtime, lock, pack_root = _seed_small_toolpack(tmp_path, monkeypatch)
    if mutation == "file":
        target = pack_root / toolpack.YARA_X_EXECUTABLE_NAME
        target.write_bytes(target.read_bytes()[:-1] + b"x")
    elif mutation == "unexpected":
        (pack_root / "unexpected.dll").write_bytes(b"unexpected")
    else:
        lock["files_manifest_sha256"] = "0" * 64
        (runtime.traceusb_home / toolpack.YARA_X_TOOLPACK_LOCK_REL_PATH).write_text(
            json.dumps(lock),
            encoding="utf-8",
        )

    with pytest.raises(toolpack.YaraXToolPackIntegrityError) as captured:
        toolpack.resolve_yara_x_toolpack(runtime, enforce_platform=False)
    assert captured.value.code == "yara_x_tool_pack_integrity_failed"
