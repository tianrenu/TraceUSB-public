from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_manifest(home: Path, entries: list[tuple[str, Path]]) -> None:
    manifest = home / "manifests" / "package_manifest.sha256"
    manifest.parent.mkdir(parents=True)
    lines = [f"{_sha256(path)}  {rel_path}" for rel_path, path in entries]
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _seed_embedded_runtime(home: Path) -> Path:
    python_exe = home / "runtime" / "python" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_bytes(b"fake-python")
    (python_exe.parent / "TRACEUSB_RUNTIME_INFO.json").write_text(
        json.dumps({"runtime_kind": "embedded"}),
        encoding="utf-8",
    )
    return python_exe


def test_build_readiness_report_marks_embedded_manifest_and_paths(
    tmp_path,
    monkeypatch,
):
    readme = tmp_path / "README_PORTABLE.md"
    readme.write_text("TraceUSB\n", encoding="utf-8")
    python_exe = _seed_embedded_runtime(tmp_path)
    runtime_info = python_exe.parent / "TRACEUSB_RUNTIME_INFO.json"
    _write_manifest(
        tmp_path,
        [
            ("README_PORTABLE.md", readme),
            ("runtime/python/python.exe", python_exe),
            ("runtime/python/TRACEUSB_RUNTIME_INFO.json", runtime_info),
        ],
    )
    monkeypatch.setattr("sys.executable", str(python_exe))

    from app.services.readiness import build_readiness_report

    result = build_readiness_report(RuntimePaths.from_home(tmp_path))

    assert result["schema_version"] == "traceusb.readiness.v1"
    assert result["traceusb_home_abs"] == str(tmp_path.resolve())
    assert result["cases_root_rel"] == "cases"
    assert result["backend"]["status"] == "pass"
    assert result["runtime"]["runtime_kind"] == "embedded"
    assert result["runtime"]["is_embedded"] is True
    assert result["manifest"]["verified"] is True
    assert result["manifest"]["file_count"] == 3
    assert result["action_policy"] == {
        "policy_version": "traceusb.action_policy.5a.v1",
        "profile": "prototype_full_access",
        "commercial_5a_enabled": False,
    }
    assert result["tshark_protocol_analysis"] == {
        "component": "tshark_protocol_analysis",
        "status": "missing",
        "reason_code": "tool_pack_lock_unavailable",
        "engine_version": "4.6.7",
        "expected_version": "4.6.7",
        "pack_manifest_sha256": "",
        "file_count": 0,
        "total_bytes": 0,
        "header_pcap_analysis_available": True,
        "deep_protocol_analysis_available": False,
    }
    assert result["registry_hive_analysis"] == {
        "component": "registry_hive_analysis",
        "status": "missing",
        "reason_code": "registry_tool_pack_lock_unavailable",
        "expected_commit": "e649a288b8c62e341eee4a6b95a1337a41c1c163",
        "pack_manifest_sha256": "",
        "file_count": 0,
        "total_bytes": 0,
        "transaction_log_recovery_included": False,
        "network_required": False,
        "analysis_available": False,
        "preparation_script_rel_path": (
            "scripts/prepare_registry_toolpack.ps1"
        ),
    }
    assert result["yara_x_scan"] == {
        "component": "yara_x_scan",
        "status": "missing",
        "reason_code": "yara_x_tool_pack_unavailable",
        "engine_version": "1.19.0",
        "source_commit": "fe40349ea12c5ccb89aae9f304b979c4fb410f66",
        "pack_manifest_sha256": "",
        "file_count": 0,
        "total_bytes": 0,
        "binary_authenticode_signed": False,
        "code_signing_verified": False,
        "public_binary_ready": False,
        "transitive_dependency_license_review_complete": False,
        "network_required": False,
        "analysis_available": False,
        "preparation_script_rel_path": "scripts/prepare_yara_x_toolpack.ps1",
    }
    assert [item["id"] for item in result["operator_guidance"]] == [
        "package_manifest",
        "embedded_runtime",
        "config_hygiene",
        "minimax_configuration",
        "admin_permission",
        "real_ssd_handoff_evidence",
        "operator_workflow_next",
    ]
    assert all(item["confirmed_fact"] is False for item in result["operator_guidance"])
    assert result["operator_guidance"][0]["evidence_key"] == "readiness_manifest_verified"
    assert result["operator_guidance"][5]["status"] == "manual_check"
    assert "REAL_SSD_HANDOFF_CHECKLIST.md" in result["operator_guidance"][5]["action"]
    assert result["side_effects"]["writes_files"] is False


def test_build_readiness_report_reports_missing_manifest_without_crashing(tmp_path):
    from app.services.readiness import build_readiness_report

    result = build_readiness_report(RuntimePaths.from_home(tmp_path))

    assert result["manifest"]["verified"] is False
    assert result["manifest"]["status"] == "warning"
    assert result["manifest"]["error"] == "missing_manifest"
    assert result["overall_status"] in {"warning", "error"}


def test_build_readiness_report_config_hygiene_and_minimax_do_not_leak_secret(
    tmp_path,
    monkeypatch,
):
    secret_key = "readiness-secret-value-that-must-not-leak"
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    config = tmp_path / "config"
    config.mkdir()
    (config / "local.env.example").write_text("MiniMax_API_KEY=\n", encoding="utf-8")
    (config / "local.env").write_text(
        "MiniMax_API_KEY=local-secret\n",
        encoding="utf-8",
    )
    (config / "extra.ini").write_text("token=also-secret\n", encoding="utf-8")

    from app.services.readiness import build_readiness_report

    result = build_readiness_report(RuntimePaths.from_home(tmp_path))
    text = json.dumps(result, ensure_ascii=False)

    assert result["minimax"]["configured"] is True
    assert isinstance(result["minimax"]["configured"], bool)
    assert "extra.ini" in result["config"]["file_names"]
    assert result["config"]["status"] == "warning"
    assert secret_key not in text
    assert "local-secret" not in text
    assert "MiniMax_API_KEY" not in text
    assert all("MiniMax_API_KEY" not in item["action"] for item in result["operator_guidance"])


def test_readiness_api_uses_traceusb_home_and_does_not_expose_key(
    tmp_path,
    monkeypatch,
):
    secret_key = "api-readiness-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)

    response = TestClient(app).get("/api/system/readiness")

    assert response.status_code == 200
    payload = response.json()
    assert payload["traceusb_home_abs"] == str(tmp_path.resolve())
    assert payload["minimax"]["configured"] is True
    assert payload["action_policy"]["profile"] == "prototype_full_access"
    assert payload["tshark_protocol_analysis"]["component"] == (
        "tshark_protocol_analysis"
    )
    assert payload["tshark_protocol_analysis"][
        "header_pcap_analysis_available"
    ] is True
    assert payload["tshark_protocol_analysis"][
        "deep_protocol_analysis_available"
    ] is False
    assert "path" not in payload["tshark_protocol_analysis"]
    assert payload["registry_hive_analysis"]["component"] == (
        "registry_hive_analysis"
    )
    assert payload["registry_hive_analysis"]["analysis_available"] is False
    assert payload["registry_hive_analysis"][
        "transaction_log_recovery_included"
    ] is False
    assert payload["registry_hive_analysis"]["network_required"] is False
    assert "path" not in payload["registry_hive_analysis"]
    assert payload["yara_x_scan"]["component"] == "yara_x_scan"
    assert payload["yara_x_scan"]["engine_version"] == "1.19.0"
    assert payload["yara_x_scan"]["binary_authenticode_signed"] is False
    assert payload["yara_x_scan"]["public_binary_ready"] is False
    assert payload["yara_x_scan"]["network_required"] is False
    assert "path" not in payload["yara_x_scan"]
    assert any(
        item["id"] == "operator_workflow_next"
        for item in payload["operator_guidance"]
    )
    assert payload["side_effects"]["calls_llm"] is False
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
