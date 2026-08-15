from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "finalize_live_provider_quality_evidence.py"


def _module():
    spec = importlib.util.spec_from_file_location("finalize_live_provider_quality_evidence", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_fixture(tmp_path: Path, *, status: str = "transport_failed") -> tuple[Path, Path]:
    evidence = tmp_path / "evidence"
    package = tmp_path / "package"
    (package / "cases").mkdir(parents=True)
    evidence.mkdir()
    live = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": status,
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "registry_tool_count": 42,
        "transport_and_quality_separated": True,
        "scenarios": [
            {
                "scenario_id": "independent_security_finding",
                "status": status,
                "runtime_status": "interrupted",
                "case_cleanup": True,
                "automatic_retry": False,
                "raw_provider_content_persisted": False,
                "secret_scan_passed": True,
                "semantic_evaluator_entered": False,
                "provider_diagnostics_valid": True,
                "durable_tool_sequence_valid": True,
                "durable_outcome_unknown": False,
                "failure_codes": ["runtime_event_stream_failed"],
                "durable_tool_sequence": [
                    {"ordinal": 1, "tool_name": "case_status_read", "status": "completed"}
                ],
                "provider_diagnostics": {
                    "candidate_ordinal": 1,
                    "observer_enabled": True,
                    "observer_failed": False,
                    "overflow": False,
                    "closure_complete": True,
                    "request_observations": [
                        {
                            "ordinal": 1,
                            "response_started": True,
                            "provider_event_count": 2,
                            "translated_tool_call_count": 1,
                            "result_code": "provider_transport_error",
                        }
                    ],
                },
            }
        ],
    }
    (evidence / "live-quality.json").write_text(json.dumps(live), encoding="utf-8")
    health = {
        "active_run_count": 0,
        "case_count": 0,
        "owned_run_count": 0,
        "runtime_run_count": 0,
        "switch_safe": True,
        "side_effects": {"calls_llm": False, "executes_commands": False},
    }
    (evidence / "health-post-live.json").write_text(json.dumps(health), encoding="utf-8")
    hygiene = {"execution_state": "clean_package"}
    (evidence / "post-live-hygiene.json").write_text(json.dumps(hygiene), encoding="utf-8")
    (evidence / "manifest-post-live.txt").write_text(
        "manifest_verified=True\nmanifest_file_count=10\nmanifest_missing_count=0\n"
        "manifest_mismatch_count=0\nmanifest_unexpected_count=0\n",
        encoding="utf-8",
    )
    component = {"status": "pass", **{field: True for field in _module()._COMPONENT_BOOL_FIELDS}}
    (evidence / "component-verifier-post-live.json").write_text(json.dumps(component), encoding="utf-8")
    (evidence / "live-exit-code.txt").write_text("4\n", encoding="utf-8")
    return evidence, package


def test_live_evidence_finalizer_writes_bounded_index(tmp_path: Path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "get_minimax_api_key_values", lambda **_: ("fixture-secret",))
    evidence, package = _write_fixture(tmp_path)
    result = module.finalize(evidence_dir=evidence, package_dir=package)
    assert result["status"] == "pass"
    assert result["provider_called"] is True
    assert result["semantic_evaluation"] == "not_entered"
    index = json.loads((evidence / "evidence-index.json").read_text(encoding="utf-8"))
    assert index["status"] == "pass"
    assert all("\\" not in item["name"] for item in index["items"])
    assert json.loads((evidence / "artifact-scan.json").read_text(encoding="utf-8"))["status"] == "pass"


def test_live_evidence_finalizer_rejects_path_marker(tmp_path: Path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "get_minimax_api_key_values", lambda **_: ("fixture-secret",))
    evidence, package = _write_fixture(tmp_path)
    live = json.loads((evidence / "live-quality.json").read_text(encoding="utf-8"))
    live["scenarios"][0]["failure_codes"] = ["C:\\customer\\raw.log"]
    (evidence / "live-quality.json").write_text(json.dumps(live), encoding="utf-8")
    result = module.finalize(evidence_dir=evidence, package_dir=package)
    assert result["status"] == "fail"
    scan = json.loads((evidence / "artifact-scan.json").read_text(encoding="utf-8"))
    assert scan["secret_scan_passed"] is False


def test_live_evidence_finalizer_scans_actual_configured_secret(tmp_path: Path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "get_minimax_api_key_values", lambda **_: ("actual-secret-literal",))
    evidence, package = _write_fixture(tmp_path)
    live = json.loads((evidence / "live-quality.json").read_text(encoding="utf-8"))
    live["scenarios"][0]["failure_codes"] = ["actual-secret-literal"]
    (evidence / "live-quality.json").write_text(json.dumps(live), encoding="utf-8")
    result = module.finalize(evidence_dir=evidence, package_dir=package)
    assert result["status"] == "fail"
    assert result["secret_scan_passed"] is False


def test_live_evidence_finalizer_rejects_missing_provider_observation(tmp_path: Path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "get_minimax_api_key_values", lambda **_: ("fixture-secret",))
    evidence, package = _write_fixture(tmp_path)
    live = json.loads((evidence / "live-quality.json").read_text(encoding="utf-8"))
    live["scenarios"][0]["provider_diagnostics"]["request_observations"] = []
    (evidence / "live-quality.json").write_text(json.dumps(live), encoding="utf-8")
    result = module.finalize(evidence_dir=evidence, package_dir=package)
    assert result["status"] == "fail"
    assert result["provider_called"] is False
