from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PACK_SCRIPT = REPO_ROOT / "scripts" / "build_third_party_review_pack.py"
CAPTURE_SCRIPT = REPO_ROOT / "scripts" / "capture_python_dependency_review.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pack_module = _load_module("build_third_party_review_pack", PACK_SCRIPT)
capture_module = _load_module(
    "capture_python_dependency_review", CAPTURE_SCRIPT
)


def test_capture_and_pack_protocol_constants_match() -> None:
    assert capture_module.SCHEMA_VERSION == pack_module.CAPTURE_SCHEMA_VERSION
    assert capture_module.CAPTURE_PROFILE == pack_module.CAPTURE_PROFILE
    assert tuple(capture_module.INPUT_FILES) == tuple(pack_module.CAPTURE_INPUTS)


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        check=True,
        text=True,
    )
    return completed.stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for relative in pack_module.REQUIRED_INPUTS:
        source = REPO_ROOT / relative
        target = repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "TraceUSB Synthetic Test")
    _git(repo, "config", "user.email", "synthetic@example.invalid")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "synthetic third-party fixture")
    return repo


def _resolver_report(repo: Path) -> dict[str, object]:
    surfaces = pack_module._python_surfaces(repo)
    requirement_names = {
        pack_module._requirement_name(value)
        for value in (
            *surfaces["runtime"],
            *surfaces["dev"],
            *surfaces["packaging_build"],
        )
    }
    requested_roots = {
        surfaces["project_name"],
        *(
            pack_module._requirement_name(value)
            for value in surfaces["packaging_build"]
        ),
    }
    names = sorted({surfaces["project_name"], *requirement_names})
    install = []
    for index, name in enumerate(names, 1):
        metadata = {
            "name": name,
            "version": "0.1.0" if name == surfaces["project_name"] else f"1.0.{index}",
            "license_expression": "MIT",
            "classifier": ["License :: OSI Approved :: MIT License"],
            "requires_python": ">=3.11",
        }
        install.append(
            {
                "metadata": metadata,
                "requested": name in requested_roots,
                "download_info": {
                    "url": (
                        "file:///C:/Users/private-user/project"
                        if name == surfaces["project_name"]
                        else "https://"
                        + "user:password@"
                        + "private.example/package.whl"
                    ),
                    "archive_info": {
                        "hashes": {"sha256": f"{index:064x}"}
                    },
                },
            }
        )
    return {
        "version": "1",
        "pip_version": "26.1.2",
        "install": install,
        "environment": {
            "implementation_name": "cpython",
            "implementation_version": "3.11.9",
            "os_name": "nt",
            "platform_machine": "AMD64",
            "platform_python_implementation": "CPython",
            "python_full_version": "3.11.9",
            "python_version": "3.11",
            "sys_platform": "win32",
        },
    }


def _write_capture(
    repo: Path,
    root: Path,
    report: dict[str, object],
) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    report_path = root / "pip-report.json"
    report_bytes = (
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    report_path.write_bytes(report_bytes)
    core = {
        "schema_version": pack_module.CAPTURE_SCHEMA_VERSION,
        "head": _git(repo, "rev-parse", "HEAD"),
        "capture_profile": pack_module.CAPTURE_PROFILE,
        "inputs": pack_module._capture_input_inventory(repo),
        "python": {
            "implementation": "CPython",
            "version": "3.11.9",
            "platform": "win32",
            "machine": "AMD64",
        },
        "report_file": report_path.name,
        "report_sha256": pack_module._sha256(report_bytes),
    }
    capture = {
        **core,
        "capture_id": "TPPY-"
        + pack_module._sha256(pack_module._canonical_json_bytes(core))[:12],
        "captured_at": "2026-07-26T12:00:00+08:00",
    }
    capture_path = root / "capture-manifest.json"
    capture_path.write_text(
        json.dumps(capture, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report_path, capture_path


def _build(
    repo: Path,
    evidence_root: Path,
    report: dict[str, object] | None = None,
) -> dict[str, object]:
    report_path, capture_path = _write_capture(
        repo, evidence_root, report or _resolver_report(repo)
    )
    return pack_module.build_pack(
        repo,
        python_report=report_path,
        python_capture=capture_path,
    )


def test_valid_pack_is_sanitized_manual_review_evidence(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)

    result = _build(repo, tmp_path / "private-evidence")
    serialized = json.dumps(result, ensure_ascii=False)
    markdown = pack_module.render_markdown(result)

    assert result["status"] == "manual_review_required"
    assert result["summary"]["blockers"] == 0
    assert result["summary"]["python_components"] == 11
    assert result["summary"]["npm_components"] == 157
    assert result["summary"]["npm_missing_integrity"] == 137
    assert result["summary"]["tracked_assets"] == 0
    assert result["pack_id"].startswith("TPRP-")
    assert result["manual_review_ledger_reference"]["evidence_ref"] == result[
        "pack_id"
    ]
    for forbidden in (
        "user:password",
        "private.example",
        "file:///C:/Users",
        "private-user",
    ):
        assert forbidden not in serialized
        assert forbidden not in markdown
    assert "NOT VISIBILITY-READY" in markdown


def test_python_metadata_is_whitelist_rebuilt_not_scrubbed(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    report = _resolver_report(repo)
    target = next(
        item
        for item in report["install"]
        if item["metadata"]["name"] == "fastapi"
    )
    target["metadata"].update(
        {
            "license_expression": "https://"
            + "user:secret@"
            + "license.example",
            "license": "credential=https://"
            + "user:secret@"
            + "license.example",
            "classifier": ["License :: https://license.example/private"],
            "requires_python": "file:///C:/Users/private-user/python",
        }
    )
    target["download_info"]["archive_info"]["hashes"] = {
        "sha256": "https://" + "user:secret@" + "hash.example"
    }

    result = _build(repo, tmp_path / "private-evidence", report)
    serialized = json.dumps(result, ensure_ascii=False)
    component = next(
        item
        for item in result["inventories"]["python"]["components"]
        if item["name"] == "fastapi"
    )

    for forbidden in (
        "user:secret",
        "license.example",
        "file:///C:/Users",
        "private-user",
        "hash.example",
    ):
        assert forbidden not in serialized
    assert component["license_expression"] is None
    assert component["license_classifiers"] == []
    assert component["requires_python"] is None
    assert component["archive_hashes"] == {}


def test_capture_scope_rejects_stale_input_and_tampered_report(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path)
    report_path, capture_path = _write_capture(
        repo, tmp_path / "private-evidence", _resolver_report(repo)
    )
    runtime_requirements = repo / "packaging" / "requirements-runtime.txt"
    runtime_requirements.write_text(
        runtime_requirements.read_text(encoding="utf-8") + "\nsynthetic-lib>=1\n",
        encoding="utf-8",
    )

    with pytest.raises(pack_module.PackFailure, match="input hashes are stale"):
        pack_module.build_pack(
            repo,
            python_report=report_path,
            python_capture=capture_path,
        )

    second_root = tmp_path / "second"
    second_root.mkdir()
    second_repo = _init_repo(second_root)
    second_report, second_capture = _write_capture(
        second_repo,
        second_root / "private-evidence",
        _resolver_report(second_repo),
    )
    second_report.write_text("{}\n", encoding="utf-8")
    with pytest.raises(pack_module.PackFailure, match="report SHA256 mismatch"):
        pack_module.build_pack(
            second_repo,
            python_report=second_report,
            python_capture=second_capture,
        )


@pytest.mark.parametrize(
    "mutation,rule_id",
    [
        ("missing_declared", "python_declared_component_missing"),
        ("duplicate", "python_resolver_duplicate_name"),
        ("unexpected_requested", "python_requested_roots_mismatch"),
    ],
)
def test_python_resolver_structure_fails_closed(
    tmp_path: Path, mutation: str, rule_id: str
) -> None:
    repo = _init_repo(tmp_path)
    report = _resolver_report(repo)
    if mutation == "missing_declared":
        report["install"] = [
            item
            for item in report["install"]
            if item["metadata"]["name"] != "fastapi"
        ]
    elif mutation == "duplicate":
        report["install"].append(dict(report["install"][0]))
    else:
        report["install"].append(
            {
                "metadata": {
                    "name": "unrelated-root",
                    "version": "9.9.9",
                    "license_expression": "MIT",
                },
                "requested": True,
                "download_info": {
                    "url": "https://private.example/unrelated.whl"
                },
            }
        )

    result = _build(repo, tmp_path / "private-evidence", report)

    assert result["status"] == "fail"
    assert any(item["rule_id"] == rule_id for item in result["findings"])


def test_manifest_and_npm_root_mismatch_are_blockers(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    runtime = repo / "packaging" / "requirements-runtime.txt"
    runtime.write_text(
        runtime.read_text(encoding="utf-8") + "\nsynthetic-lib>=1\n",
        encoding="utf-8",
    )
    package_lock = repo / "frontend" / "package-lock.json"
    lock = json.loads(package_lock.read_text(encoding="utf-8"))
    lock["packages"][""]["dependencies"]["react"] = "^99.0.0"
    package_lock.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "introduce synthetic manifest mismatch")

    result = _build(repo, tmp_path / "private-evidence")

    assert result["status"] == "fail"
    rules = {item["rule_id"] for item in result["findings"]}
    assert "python_runtime_surface_mismatch" in rules
    assert "npm_root_surface_mismatch" in rules


def test_npm_missing_license_is_blocker_and_devoptional_is_dev_scope(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path)
    package_lock = repo / "frontend" / "package-lock.json"
    lock = json.loads(package_lock.read_text(encoding="utf-8"))
    lock["packages"]["node_modules/react"].pop("license")
    package_lock.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "remove synthetic npm license metadata")

    result = _build(repo, tmp_path / "private-evidence")
    npm_components = result["inventories"]["npm"]["components"]

    assert result["status"] == "fail"
    assert any(
        item["rule_id"] == "npm_license_missing"
        for item in result["findings"]
    )
    types_react = next(
        item for item in npm_components if item["name"] == "@types/react"
    )
    assert types_react["dev_scope"] is True
    assert types_react["direct_scope"] == "dev"


def test_component_ids_ignore_npm_path_and_integrity() -> None:
    first = pack_module._component_id("npm", "@scope/example", "1.2.3")
    second = pack_module._component_id("npm", "@scope/example", "1.2.3")

    assert first == second
    assert first.startswith("TP-NPM-")


def test_codex_source_and_release_hash_layers_are_distinct(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)

    result = _build(repo, tmp_path / "private-evidence")
    provenance = result["inventories"]["codex_runtime_provenance"]

    assert provenance["boundary"] == "patch_only"
    assert len(provenance["source_only_hash_mappings"]) == 3
    assert all(
        item["matches"] for item in provenance["source_only_hash_mappings"]
    )
    assert set(provenance["release_only_future_binary_gate"]) == {
        "runtime_binary_sha256",
        "driver_binary_sha256",
        "license_sha256",
        "notice_sha256",
    }


def test_tracked_asset_inventory_is_explicit(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    asset = repo / "docs" / "synthetic.png"
    asset.parent.mkdir(parents=True, exist_ok=True)
    asset.write_bytes(b"synthetic-not-a-real-png")
    _git(repo, "add", "docs/synthetic.png")
    _git(repo, "commit", "-m", "add synthetic asset")

    result = _build(repo, tmp_path / "private-evidence")

    assert result["summary"]["tracked_assets"] == 1
    assert result["inventories"]["assets"]["components"][0]["path"] == (
        "docs/synthetic.png"
    )
    assert any(
        item["rule_id"] == "asset_source_license_review"
        for item in result["findings"]
    )


def test_inside_repo_capture_and_pack_paths_must_be_ignored(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path)

    with pytest.raises(capture_module.CaptureFailure, match="ignored path"):
        capture_module.capture(
            repo,
            repo / "tracked-capture",
            timeout_seconds=1,
            retries=0,
        )

    with pytest.raises(pack_module.PackFailure, match="ignored path"):
        pack_module._write_output(repo, repo / "pack.json", "{}\n")


def test_capture_cleanup_removes_only_new_backend_egg_info(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path)
    existing = repo / "backend" / "existing.egg-info"
    existing.mkdir()
    (existing / "PKG-INFO").write_text("existing\n", encoding="utf-8")
    before = capture_module._egg_info_dirs(repo)
    generated = repo / "backend" / "generated.egg-info"
    generated.mkdir()
    (generated / "PKG-INFO").write_text("generated\n", encoding="utf-8")

    capture_module._cleanup_new_egg_info(repo, before)

    assert existing.is_dir()
    assert not generated.exists()


def test_current_repository_public_surface_mentions_review_pack() -> None:
    design = (
        REPO_ROOT / "docs" / "design" / "33_THIRD_PARTY_REVIEW_PACK_V1.md"
    ).read_text(encoding="utf-8")

    for marker in (
        "traceusb.third_party_review_pack.v1",
        "traceusb.python_resolver_capture.v1",
        "release_only_future_binary_gate",
        "aggregate Python/npm manual Finding",
        "137项现状",
    ):
        assert marker in design
