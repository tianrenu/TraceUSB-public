from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
FINALIZER = ROOT / "scripts" / "finalize_findings_first_diagnostics_aware_evidence.py"
PREFLIGHT = ROOT / "scripts" / "probe_findings_first_diagnostics_aware_finalizer.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _modules():
    finalizer = _load(FINALIZER, "finalize_findings_first_diagnostics_aware_evidence")
    preflight = _load(PREFLIGHT, "probe_findings_first_diagnostics_aware_finalizer")
    return finalizer, preflight


def _check(scenario: dict, check_id: str) -> dict:
    return next(item for item in scenario["checks"] if item["id"] == check_id)


def _validate(status: str, mutation=None) -> dict:
    finalizer, preflight = _modules()
    payload, exit_code = preflight.live_payload(status=status)
    if mutation is not None:
        mutation(payload["scenarios"][0])
    return finalizer.validate_diagnostics_aware_live_quality(
        payload, exit_code=exit_code
    )


def test_completed_pass_and_fail_require_exact_diagnostics():
    passed = _validate("completed_quality_pass")
    failed = _validate("completed_quality_fail")
    assert passed["status"] == "pass"
    assert passed["diagnostics_contract_status"] == "pass"
    assert passed["claim_diagnostic_rejected_count"] == 0
    assert passed["terminal_diagnostic_matched"] is False
    assert failed["status"] == "pass"
    assert failed["diagnostics_contract_status"] == "pass"
    assert failed["claim_diagnostic_rejected_count"] == 1
    assert failed["terminal_diagnostic_categories"] == ["raw_field_marker"]


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (
            lambda scenario: scenario["checks"].pop(
                next(
                    index
                    for index, item in enumerate(scenario["checks"])
                    if item["id"] == "claim_outcome_diagnostics_available"
                )
            ),
            "diagnostic:claim_outcome_diagnostics_available:cardinality",
        ),
        (
            lambda scenario: scenario["checks"].append(
                deepcopy(
                    _check(scenario, "claim_outcome_diagnostics_available")
                )
            ),
            "diagnostic:check_id_duplicate",
        ),
        (
            lambda scenario: _check(
                scenario, "claim_outcome_diagnostics_available"
            )["observed"]["items"][0].update(extra="unexpected"),
            "diagnostic:claim:item_schema",
        ),
        (
            lambda scenario: _check(
                scenario, "claim_outcome_diagnostics_available"
            )["observed"]["items"][0].update(
                warning_codes=["unknown.synthetic.warning"]
            ),
            "diagnostic:claim:warning_codes",
        ),
        (
            lambda scenario: _check(
                scenario, "claim_outcome_diagnostics_available"
            )["observed"]["items"][0].update(
                call_status="SENSITIVE-UNKNOWN-STATUS"
            ),
            "diagnostic:claim:call_status",
        ),
        (
            lambda scenario: _check(
                scenario, "claim_outcome_diagnostics_available"
            )["observed"].update(count=2),
            "diagnostic:claim:count_parity",
        ),
        (
            lambda scenario: _check(
                scenario, "claim_outcome_diagnostics_available"
            )["observed"]["items"][0].update(ordinal=True),
            "diagnostic:claim:ordinal",
        ),
        (
            lambda scenario: _check(
                scenario, "claim_outcome_diagnostics_available"
            )["observed"]["items"][0].update(projection_state="invalid"),
            "diagnostic:claim:unavailable_fallback",
        ),
        (
            lambda scenario: _check(
                scenario, "terminal_response_forbidden_diagnostics_available"
            )["observed"].update(
                categories=["raw_field_marker", "secret_marker"]
            ),
            "diagnostic:terminal:categories",
        ),
        (
            lambda scenario: _check(
                scenario, "terminal_response_forbidden_diagnostics_available"
            )["observed"].update(matched=False),
            "diagnostic:terminal:clean_parity",
        ),
        (
            lambda scenario: _check(
                scenario, "terminal_response_forbidden_diagnostics_available"
            )["observed"].update(truncated=True),
            "diagnostic:terminal:truncated_parity",
        ),
        (
            lambda scenario: _check(
                scenario, "terminal_response_no_forbidden_content"
            ).update(passed=True),
            "diagnostic:terminal_required:passed_parity",
        ),
        (
            lambda scenario: scenario.update(failure_codes=[]),
            "diagnostic:failure_code_parity",
        ),
    ],
)
def test_diagnostic_schema_and_relationship_tamper_fail_closed(mutation, reason):
    summary = _validate("completed_quality_fail", mutation)
    assert summary["status"] == "fail"
    assert reason in summary["failure_reasons"]
    serialized = json.dumps(summary, ensure_ascii=False)
    for forbidden in (
        "unknown.synthetic.warning",
        "SENSITIVE-UNKNOWN-STATUS",
    ):
        assert forbidden not in serialized


def test_terminal_unknown_category_and_path_never_echo_to_summary():
    path = "C:\\sensitive-customer\\raw.txt"

    def mutate(scenario):
        _check(
            scenario, "terminal_response_forbidden_diagnostics_available"
        )["observed"]["categories"] = [path]

    summary = _validate("completed_quality_fail", mutate)
    assert summary["status"] == "fail"
    assert "diagnostic:terminal:categories" in summary["failure_reasons"]
    assert path not in json.dumps(summary, ensure_ascii=False)


def test_non_scalar_diagnostic_values_fail_closed_without_crashing():
    mutations = [
        lambda scenario: _check(
            scenario, "claim_outcome_diagnostics_available"
        )["observed"]["items"][0].update(warning_codes=[{}]),
        lambda scenario: _check(
            scenario, "terminal_response_forbidden_diagnostics_available"
        )["observed"].update(categories=[{}]),
        lambda scenario: _check(
            scenario, "claim_outcome_diagnostics_available"
        ).update(id=["claim_outcome_diagnostics_available"]),
        lambda scenario: _check(
            scenario, "claim_outcome_diagnostics_available"
        )["observed"]["items"][0].update(projection_state={"invalid": True}),
    ]
    for mutation in mutations:
        summary = _validate("completed_quality_fail", mutation)
        assert summary["status"] == "fail"
        assert summary["failure_reasons"]


def test_non_semantic_outcomes_are_not_diagnostic_authority():
    finalizer, preflight = _modules()
    for status in ("provider_unavailable", "transport_failed"):
        payload, exit_code = preflight.non_semantic_payload(status=status)
        summary = finalizer.validate_diagnostics_aware_live_quality(
            payload, exit_code=exit_code
        )
        assert summary["status"] == "pass"
        assert summary["diagnostics_contract_status"] == "not_applicable"

        spoofed = deepcopy(payload)
        spoofed["scenarios"][0]["checks"] = [
            preflight._claim_check(accepted=True)
        ]
        summary = finalizer.validate_diagnostics_aware_live_quality(
            spoofed, exit_code=exit_code
        )
        assert summary["status"] == "fail"
        assert "diagnostic:non_semantic_spoof" in summary["failure_reasons"]


_COMPONENT_FIELDS = (
    "agent_runtime_sidecar_present",
    "agent_runtime_component_manifest_valid",
    "agent_runtime_source_commit_matches",
    "agent_runtime_license_bundle_present",
    "forbidden_runtime_state_absent",
    "package_secret_values_absent",
    "package_auth_json_absent",
    "binary_sha256_matches",
    "component_files_exact",
    "agent_files_exact",
    "version_directories_exact",
    "runtime_config_sha256_matches",
    "source_provenance_matches",
    "driver_provenance_matches",
    "release_artifacts_lock_valid",
)


def test_versioned_finalizer_writes_bounded_pass_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    finalizer, preflight = _modules()
    evidence = tmp_path / "evidence"
    package = tmp_path / "package"
    evidence.mkdir()
    (package / "cases").mkdir(parents=True)
    payload, exit_code = preflight.live_payload(
        status="completed_quality_fail"
    )
    (evidence / "live-quality.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    (evidence / "health-post-live.json").write_text(
        json.dumps(
            {
                "active_run_count": 0,
                "case_count": 0,
                "owned_run_count": 0,
                "runtime_run_count": 0,
                "switch_safe": True,
                "side_effects": {
                    "calls_llm": False,
                    "executes_commands": False,
                },
            }
        ),
        encoding="utf-8",
    )
    (evidence / "post-live-hygiene.json").write_text(
        json.dumps({"execution_state": "clean_package"}), encoding="utf-8"
    )
    (evidence / "manifest-post-live.txt").write_text(
        "manifest_verified=True\nmanifest_file_count=10\n"
        "manifest_missing_count=0\nmanifest_mismatch_count=0\n"
        "manifest_unexpected_count=0\n",
        encoding="utf-8",
    )
    component = {"schema_version": "synthetic", "status": "pass"}
    component.update({key: True for key in _COMPONENT_FIELDS})
    (evidence / "component-verifier-post-live.json").write_text(
        json.dumps(component), encoding="utf-8"
    )
    (evidence / "live-exit-code.txt").write_text(
        f"{exit_code}\n", encoding="utf-8"
    )
    monkeypatch.setenv("MiniMax_API_KEY", "SYNTHETIC-FINALIZER-SECRET")
    index = finalizer.finalize(
        evidence_dir=evidence,
        package_dir=package,
    )
    assert index["status"] == "pass"
    assert index["diagnostics_contract_status"] == "pass"
    assert index["terminal_diagnostic_categories"] == ["raw_field_marker"]
    serialized = (evidence / "evidence-index.json").read_text(encoding="utf-8")
    assert preflight.SENSITIVE_ID not in serialized
    assert "SYNTHETIC-FINALIZER-SECRET" not in serialized


def test_provider_free_preflight_is_deterministic_and_bounded(tmp_path: Path):
    _, preflight = _modules()
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    result = preflight.probe(first)
    preflight.probe(second)
    assert result["status"] == "pass"
    assert result["provider_called_by_preflight"] is False
    assert result["registry_tool_count"] == 42
    assert first.read_bytes() == second.read_bytes()
    serialized = first.read_text(encoding="utf-8")
    for forbidden in (
        preflight.SENSITIVE_ID,
        "run-sensitive-diagnostics-preflight",
        preflight.SENSITIVE_RAW,
    ):
        assert forbidden not in serialized
