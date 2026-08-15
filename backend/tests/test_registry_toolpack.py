from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.registry_toolpack import (
    REGISTRY_TOOLPACK_DIRECTORY,
    REGISTRY_TOOLPACK_LOCK_REL_PATH,
    REGISTRY_TOOLPACK_REL_PATH,
    RegistryToolPackIntegrityError,
    inspect_registry_toolpack,
    resolve_registry_toolpack,
    validate_registry_toolpack_lock,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
TRACKED_LOCK = (
    REPO_ROOT / "packaging" / "toolpacks" / "python-registry-e649a288.lock.json"
)


def _manifest_digest(files: list[dict[str, object]]) -> str:
    value = "".join(
        f"{item['path']}|{item['size']}|{item['sha256']}\n"
        for item in sorted(files, key=lambda item: str(item["path"]))
    )
    return sha256(value.encode("utf-8")).hexdigest()


def _seed_toolpack(home: Path) -> tuple[RuntimePaths, dict, Path]:
    runtime = RuntimePaths.from_home(home)
    lock = json.loads(TRACKED_LOCK.read_text(encoding="utf-8"))
    pack_root = runtime.traceusb_home / REGISTRY_TOOLPACK_REL_PATH
    pack_root.mkdir(parents=True)
    for index, item in enumerate(lock["files"], start=1):
        relative = Path(str(item["path"]))
        target = pack_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = bytes([index]) * int(item["size"])
        target.write_bytes(payload)
        item["sha256"] = sha256(payload).hexdigest()
    lock["files_manifest_sha256"] = _manifest_digest(lock["files"])
    lock_path = runtime.traceusb_home / REGISTRY_TOOLPACK_LOCK_REL_PATH
    lock_path.parent.mkdir(parents=True)
    lock_path.write_text(
        json.dumps(lock, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return runtime, lock, pack_root


def test_tracked_registry_toolpack_lock_has_exact_primary_hive_closure() -> None:
    lock = json.loads(TRACKED_LOCK.read_text(encoding="utf-8"))
    files = validate_registry_toolpack_lock(lock)

    assert lock["upstream"]["commit"] == (
        "e649a288b8c62e341eee4a6b95a1337a41c1c163"
    )
    assert lock["upstream"]["license"] == "Apache-2.0"
    assert lock["pack_directory"] == REGISTRY_TOOLPACK_DIRECTORY
    assert lock["total_bytes"] == 106_122
    assert [item["path"] for item in files] == [
        "LICENSE.TXT",
        "Registry/Registry.py",
        "Registry/RegistryParse.py",
        "Registry/SettingsParse.py",
        "Registry/__init__.py",
    ]
    assert "Registry/RegistryLog.py" not in {item["path"] for item in files}
    assert lock["closure_policy"]["transaction_log_recovery_included"] is False


def test_registry_toolpack_resolves_exact_files_and_projects_no_host_path(
    tmp_path: Path,
) -> None:
    runtime, lock, pack_root = _seed_toolpack(tmp_path / "home")

    resolved = resolve_registry_toolpack(runtime, enforce_platform=False)
    readiness = inspect_registry_toolpack(runtime, enforce_platform=False).as_dict()

    assert resolved.root == pack_root.resolve()
    assert resolved.commit == lock["upstream"]["commit"]
    assert resolved.file_count == 5
    assert resolved.total_bytes == 106_122
    assert resolved.files_manifest_sha256 == lock["files_manifest_sha256"]
    assert readiness == {
        "component": "registry_hive_analysis",
        "status": "ready",
        "reason_code": "",
        "expected_commit": lock["upstream"]["commit"],
        "pack_manifest_sha256": lock["files_manifest_sha256"],
        "file_count": 5,
        "total_bytes": 106_122,
        "transaction_log_recovery_included": False,
        "network_required": False,
        "analysis_available": True,
        "preparation_script_rel_path": "scripts/prepare_registry_toolpack.ps1",
    }
    assert "path" not in readiness
    assert str(pack_root) not in json.dumps(readiness)


def test_registry_toolpack_missing_is_readiness_blocker(tmp_path: Path) -> None:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    lock_target = runtime.traceusb_home / REGISTRY_TOOLPACK_LOCK_REL_PATH
    lock_target.parent.mkdir(parents=True)
    lock_target.write_bytes(TRACKED_LOCK.read_bytes())

    readiness = inspect_registry_toolpack(runtime, enforce_platform=False)

    assert readiness.status == "missing"
    assert readiness.reason_code == "registry_tool_pack_unavailable"
    assert readiness.as_dict()["analysis_available"] is False


@pytest.mark.parametrize("mutation", ["file", "unexpected", "lock_manifest"])
def test_registry_toolpack_tamper_fails_closed(
    tmp_path: Path,
    mutation: str,
) -> None:
    runtime, lock, pack_root = _seed_toolpack(tmp_path / "home")
    if mutation == "file":
        target = pack_root / "Registry" / "Registry.py"
        target.write_bytes(target.read_bytes()[:-1] + b"x")
    elif mutation == "unexpected":
        (pack_root / "Registry" / "RegistryLog.py").write_text(
            "forbidden",
            encoding="utf-8",
        )
    else:
        lock["files_manifest_sha256"] = "0" * 64
        (runtime.traceusb_home / REGISTRY_TOOLPACK_LOCK_REL_PATH).write_text(
            json.dumps(lock),
            encoding="utf-8",
        )

    with pytest.raises(RegistryToolPackIntegrityError) as captured:
        resolve_registry_toolpack(runtime, enforce_platform=False)
    assert captured.value.code == "registry_tool_pack_integrity_failed"
