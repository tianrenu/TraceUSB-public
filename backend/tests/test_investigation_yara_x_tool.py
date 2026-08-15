from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import zipfile

import pytest

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import ToolCallStatus, ToolCategory
from app.services.cases import create_case_workspace
from app.services.investigation_tools import (
    DURABLE_TOOL_VERSION,
    InvestigationToolRegistry,
    ToolInputInvalid,
)
from app.services.log_import import import_evidence_path
from app.services.yara_ruleset_pack import (
    YaraRuleSource,
    YaraRulesetPolicyRejected,
    build_yara_ruleset_manifest,
)
from app.services.yara_x_analysis import YaraXAnalysisError
from app.services.yara_x_profile import YARA_X_SCAN_SCHEMA, YARA_X_TOOL_NAME
from app.services.yara_x_toolpack import YaraXToolPackUnavailable


CASE_ID = "CASE-20260730-YARA-X-TOOL"
LICENSE = b"Apache-2.0 synthetic fixture\n"
RULE = b'''rule TraceUSB_Yara_Tool_Test : synthetic benign {
  meta:
    author = "TraceUSB"
    license = "Apache-2.0"
  strings:
    $marker = "TRACEUSB_YARA_TOOL_TEST"
  condition:
    $marker
}
'''
SAMPLE = b"MZ\x00\x00TRACEUSB_YARA_TOOL_TEST"


def _ruleset_bytes() -> bytes:
    rule = YaraRuleSource(
        path="rules/synthetic.yar",
        size=len(RULE),
        sha256=sha256(RULE).hexdigest(),
        content=RULE,
    )
    manifest = build_yara_ruleset_manifest(
        name="TraceUSB Synthetic YARA Tool Rules",
        version="1.0",
        source_kind="local_curated",
        source_uri="https://example.invalid/traceusb-yara-tool",
        source_revision="synthetic-v1",
        license_expression="Apache-2.0",
        license_bytes=LICENSE,
        rules=[rule],
    )
    entries = [
        (
            "manifest.json",
            json.dumps(
                manifest,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode(),
        ),
        ("licenses/RULESET_LICENSE.txt", LICENSE),
        (rule.path, rule.content),
    ]
    value = io.BytesIO()
    with zipfile.ZipFile(
        value,
        "w",
        compression=zipfile.ZIP_STORED,
    ) as archive:
        for name, content in entries:
            info = zipfile.ZipInfo(
                name,
                date_time=(1980, 1, 1, 0, 0, 0),
            )
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return value.getvalue()


def _runtime(
    tmp_path: Path,
    *,
    sample_source_type: str = "file_sample",
    ruleset_source_type: str = "yara_ruleset",
):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "YARA-X Tool", "Synthetic lab")
    sample_path = tmp_path / "sample.bin"
    sample_path.write_bytes(SAMPLE)
    ruleset_path = tmp_path / "ruleset.zip"
    ruleset_path.write_bytes(_ruleset_bytes())
    sample = import_evidence_path(
        runtime,
        CASE_ID,
        sample_path,
        sample_source_type,
    )
    ruleset = import_evidence_path(
        runtime,
        CASE_ID,
        ruleset_path,
        ruleset_source_type,
    )
    return runtime, sample, ruleset


def _analysis(sample_id: str, ruleset_id: str) -> dict:
    return {
        "content_type": "yara_x_scan",
        "schema_version": YARA_X_SCAN_SCHEMA,
        "requested_evidence_ids": [sample_id, ruleset_id],
        "consumed_evidence_ids": [sample_id, ruleset_id],
        "sample": {
            "evidence_id": sample_id,
            "size": len(SAMPLE),
            "sha256": sha256(SAMPLE).hexdigest(),
        },
        "ruleset": {
            "evidence_id": ruleset_id,
            "name": "TraceUSB Synthetic YARA Tool Rules",
            "version": "1.0",
            "license": {
                "expression": "Apache-2.0",
                "review_status": "operator_declared_not_legally_verified",
            },
        },
        "engine": {
            "name": "yara-x",
            "version": "1.19.0",
            "source_commit": (
                "fe40349ea12c5ccb89aae9f304b979c4fb410f66"
            ),
            "pack_manifest_sha256": "1" * 64,
            "public_binary_ready": False,
        },
        "matching_rule_count": 1,
        "matches": [
            {
                "identifier": "TraceUSB_Yara_Tool_Test",
                "namespace": "traceusb_rules",
                "tags": ["synthetic", "benign"],
                "meta": [
                    {"key": "author", "value": "TraceUSB"},
                ],
                "strings": [
                    {
                        "identifier": "$marker",
                        "offset": 4,
                        "match_length": 23,
                        "matched_bytes_returned": False,
                    }
                ],
            }
        ],
        "coverage": {
            "sample_scan_complete": True,
            "result_truncated": False,
            "match_bytes_returned": False,
        },
        "limitations": ["Rule matches are advisory."],
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "network_used": False,
        "external_lookup_performed": False,
        "raw_sample_not_returned": True,
        "raw_rules_not_returned": True,
        "matched_bytes_not_returned": True,
        "host_path_not_returned": True,
        "rule_match_is_not_malware_verdict": True,
        "no_match_is_not_safety_or_absence_proof": True,
        "ruleset_provenance_is_operator_declaration": True,
        "license_legality_not_verified": True,
    }


def test_yara_x_tool_manifest_and_exact_two_evidence_input(
    tmp_path: Path,
) -> None:
    runtime, _, _ = _runtime(tmp_path)
    registry = InvestigationToolRegistry(runtime)
    manifest = next(
        item for item in registry.manifest() if item.name == YARA_X_TOOL_NAME
    )

    assert manifest.version == DURABLE_TOOL_VERSION
    assert manifest.category == ToolCategory.COMMAND
    assert manifest.side_effects.executes_command is True
    assert manifest.side_effects.writes_case_db is False
    assert manifest.side_effects.writes_files is False
    assert manifest.side_effects.writes_audit is False

    valid = registry.validate(
        YARA_X_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        {
            "sample_evidence_id": "EV-SAMPLE-1",
            "ruleset_evidence_id": "EV-RULESET-1",
        },
    )
    assert valid.sample_evidence_id == "EV-SAMPLE-1"
    assert valid.ruleset_evidence_id == "EV-RULESET-1"

    for invalid in (
        {
            "sample_evidence_id": "EV-SAME",
            "ruleset_evidence_id": "EV-SAME",
        },
        {
            "sample_evidence_id": "EV-SAMPLE-1",
            "ruleset_evidence_id": "EV-RULESET-1",
            "path": r"C:\sample.bin",
        },
        {
            "sample_evidence_id": "EV-SAMPLE-1",
            "ruleset_evidence_id": "EV-RULESET-1",
            "inline_rule": "rule X { condition: true }",
        },
        {
            "sample_evidence_id": " EV-SAMPLE-1",
            "ruleset_evidence_id": "EV-RULESET-1",
        },
    ):
        with pytest.raises(ToolInputInvalid):
            registry.validate(
                YARA_X_TOOL_NAME,
                DURABLE_TOOL_VERSION,
                invalid,
            )


def test_yara_x_tool_returns_bounded_no_fact_projection(
    tmp_path: Path,
    monkeypatch,
) -> None:
    runtime, sample, ruleset = _runtime(tmp_path)
    registry = InvestigationToolRegistry(runtime)
    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_yara_x_scoped",
        lambda *_args, **_kwargs: _analysis(
            sample.evidence_id,
            ruleset.evidence_id,
        ),
    )
    request = registry.validate(
        YARA_X_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        {
            "sample_evidence_id": sample.evidence_id,
            "ruleset_evidence_id": ruleset.evidence_id,
        },
    )

    outcome = registry.execute(
        YARA_X_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        CASE_ID,
        request,
        runtime_tool_call_id="TC-YARA-X-1",
        runtime_secret_values=("must-not-leak",),
    )

    assert outcome.status == ToolCallStatus.COMPLETED, json.dumps(
        outcome.model_dump(),
        default=str,
        sort_keys=True,
    )
    assert outcome.evidence_refs == [
        sample.evidence_id,
        ruleset.evidence_id,
    ]
    assert outcome.details["schema_version"] == YARA_X_SCAN_SCHEMA
    assert outcome.details["matching_rule_count"] == 1
    assert outcome.details["confirmed_fact"] is False
    assert outcome.details["malware_confirmed"] is False
    assert outcome.details["host_infection_confirmed"] is False
    assert outcome.details["incident_attribution"] is False
    assert outcome.details["matched_bytes_not_returned"] is True
    assert RULE.decode() not in str(outcome)
    assert SAMPLE.decode(errors="ignore") not in str(outcome)
    assert str(runtime.traceusb_home) not in str(outcome)
    assert "must-not-leak" not in str(outcome)


def test_yara_x_tool_accepts_semantic_sample_ruleset_order_after_sorted_gate(
    tmp_path: Path,
    monkeypatch,
) -> None:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "YARA-X Order", "Synthetic lab")
    ruleset_path = tmp_path / "ruleset-first.zip"
    ruleset_path.write_bytes(_ruleset_bytes())
    ruleset = import_evidence_path(
        runtime,
        CASE_ID,
        ruleset_path,
        "yara_ruleset",
    )
    sample_path = tmp_path / "sample-second.bin"
    sample_path.write_bytes(SAMPLE)
    sample = import_evidence_path(
        runtime,
        CASE_ID,
        sample_path,
        "file_sample",
    )
    assert sorted([sample.evidence_id, ruleset.evidence_id]) == [
        ruleset.evidence_id,
        sample.evidence_id,
    ]

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_yara_x_scoped",
        lambda *_args, **_kwargs: _analysis(
            sample.evidence_id,
            ruleset.evidence_id,
        ),
    )
    registry = InvestigationToolRegistry(runtime)
    request = registry.validate(
        YARA_X_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        {
            "sample_evidence_id": sample.evidence_id,
            "ruleset_evidence_id": ruleset.evidence_id,
        },
    )

    outcome = registry.execute(
        YARA_X_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        CASE_ID,
        request,
        runtime_tool_call_id="TC-YARA-X-SEMANTIC-ORDER",
    )

    assert outcome.status == ToolCallStatus.COMPLETED, json.dumps(
        outcome.model_dump(),
        default=str,
        sort_keys=True,
    )
    assert outcome.details["requested_evidence_ids"] == [
        sample.evidence_id,
        ruleset.evidence_id,
    ]


@pytest.mark.parametrize(
    ("failure", "status", "error_code"),
    [
        (
            YaraXToolPackUnavailable(
                "yara_x_tool_pack_unavailable",
                "host path must not escape",
            ),
            ToolCallStatus.BLOCKED,
            "yara_x_tool_pack_unavailable",
        ),
        (
            YaraXAnalysisError(
                "yara_x_engine_unavailable",
                "host path must not escape",
            ),
            ToolCallStatus.BLOCKED,
            "yara_x_engine_unavailable",
        ),
        (
            YaraXAnalysisError(
                "yara_x_cancelled",
                "host path must not escape",
            ),
            ToolCallStatus.CANCELLED,
            "yara_x_cancelled",
        ),
        (
            YaraXAnalysisError(
                "yara_x_timed_out",
                "host path must not escape",
            ),
            ToolCallStatus.TIMED_OUT,
            "yara_x_timed_out",
        ),
        (
            YaraXAnalysisError(
                "yara_x_output_limit_exceeded",
                "host path must not escape",
                stdout_bytes=1024,
            ),
            ToolCallStatus.FAILED,
            "yara_x_output_limit_exceeded",
        ),
        (
            YaraRulesetPolicyRejected(
                "yara_ruleset_policy_rejected",
                "host path must not escape",
            ),
            ToolCallStatus.FAILED,
            "yara_ruleset_policy_rejected",
        ),
    ],
)
def test_yara_x_tool_maps_controlled_failures_without_partial_results(
    tmp_path: Path,
    monkeypatch,
    failure: Exception,
    status: ToolCallStatus,
    error_code: str,
) -> None:
    runtime, sample, ruleset = _runtime(tmp_path)
    registry = InvestigationToolRegistry(runtime)

    def fail(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_yara_x_scoped",
        fail,
    )
    request = registry.validate(
        YARA_X_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        {
            "sample_evidence_id": sample.evidence_id,
            "ruleset_evidence_id": ruleset.evidence_id,
        },
    )

    outcome = registry.execute(
        YARA_X_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        CASE_ID,
        request,
        runtime_tool_call_id="TC-YARA-X-FAIL",
    )

    assert outcome.status == status
    assert outcome.error_code == error_code
    assert outcome.details["partial_results_discarded"] is True
    assert outcome.details["confirmed_fact"] is False
    assert "host path must not escape" not in str(outcome)
