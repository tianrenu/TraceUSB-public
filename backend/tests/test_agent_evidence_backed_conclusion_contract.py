from __future__ import annotations

import importlib.util
from pathlib import Path

from app.core.paths import RuntimePaths


ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / "scripts" / "check_agent_ioc_conclusion_runtime.py"


def _load_probe():
    spec = importlib.util.spec_from_file_location(
        "check_agent_ioc_conclusion_runtime_contract",
        PROBE,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _surfaces(probe, tmp_path: Path) -> tuple[RuntimePaths, dict]:
    runtime = RuntimePaths.from_home(tmp_path)
    claim = {
        "schema_version": "traceusb.claim_projection.v2",
        "claim_id": "CLM-CONTRACT-001",
        "valid_evidence_ids": ["EV-CONTRACT-NET", "EV-CONTRACT-PROCESS"],
        "source_tool_call_ids": ["TC-CONTRACT-PROMOTE", "TC-CONTRACT-TRIAGE"],
        "audit_id": "AUD-CONTRACT-CLAIM",
        "decision": "accepted",
        "effective_classification": "confirmed",
        "confirmed_fact": True,
        "advisory": False,
    }
    identity = {
        "claim_id": claim["claim_id"],
        "evidence_ids": sorted(claim["valid_evidence_ids"]),
        "source_tool_call_ids": sorted(claim["source_tool_call_ids"]),
        "audit_id": claim["audit_id"],
    }
    authority = {
        "schema_version": "traceusb.verified_claim_authority.v1",
        "source": "verified_claim_projection",
        "verified_claim_ids": [identity["claim_id"]],
        "verified_claim_count": 1,
        "evidence_ids": identity["evidence_ids"],
        "claim_audit_ids": [identity["audit_id"]],
        "source_tool_call_ids": identity["source_tool_call_ids"],
    }
    findings = {
        "case_id": probe.CASE_ID,
        "findings": [
            {
                "claim_id": identity["claim_id"],
                "confirmed_fact": True,
                "evidence_refs": identity["evidence_ids"],
                "source_tool_call_ids": identity["source_tool_call_ids"],
                "audit_id": identity["audit_id"],
                "authority": {
                    "case_id": probe.CASE_ID,
                    "run_id": "RUN-CONTRACT",
                    "tool_call_id": "TC-CONTRACT-CLAIM",
                    "claim_id": identity["claim_id"],
                },
            }
        ]
    }
    dossier = {
        "summary": {
            "refs": {
                "confirmed_claim_ids": [identity["claim_id"]],
                "evidence_ids": identity["evidence_ids"],
            }
        },
        "latest_handoff": {
            "claim_refs": [identity["claim_id"]],
            "evidence_refs": identity["evidence_ids"],
            "audit_refs": [identity["audit_id"], "AUD-HANDOFF"],
        },
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }
    readiness = {
        "status": "ready",
        "claim_refs": [identity["claim_id"]],
        "evidence_refs": identity["evidence_ids"],
        "audit_refs": [identity["audit_id"]],
        "advisory": True,
        "confirmed_fact": False,
    }
    surfaces = {
        "claim_projection": claim,
        "agent_chat": {
            "case_id": probe.CASE_ID,
            "advisory": True,
            "confirmed_fact": False,
            "evidence_refs": identity["evidence_ids"],
            "tool_calls": [
                {
                    "tool_name": "claim_propose",
                    "evidence_refs": identity["evidence_ids"],
                    "audit_refs": [identity["audit_id"]],
                }
            ],
        },
        "findings": findings,
        "review": {"case_id": probe.CASE_ID, "claim_authority": authority},
        "report_model": {
            "case": {"case_id": probe.CASE_ID},
            "claim_authority": authority,
        },
        "dossier": {"case_id": probe.CASE_ID, **dossier},
        "handoff_snapshot": {
            "case_id": probe.CASE_ID,
            "authority": {"verified_claim_authority": authority}
        },
        "handoff_item": {
            "case_id": probe.CASE_ID,
            "continuation_readiness": readiness,
        },
        "handoff_history": {
            "case_id": probe.CASE_ID,
            "side_effects": {
                "writes_files": False,
                "writes_audit": False,
                "writes_case_db": False,
                "writes_graph": False,
                "writes_tasks": False,
                "writes_evidence_record": False,
                "writes_command": False,
                "calls_llm": False,
                "executes_commands": False,
                "creates_confirmed_fact": False,
            }
        },
    }
    return runtime, surfaces


def _evaluate(probe, runtime, surfaces):
    return probe._surface_contract(
        runtime,
        **surfaces,
        handoff_download_verified=True,
        read_side_effects_unchanged=True,
        secret_values=("synthetic-probe-secret",),
    )


def test_cross_surface_contract_requires_one_verified_claim_authority(tmp_path):
    probe = _load_probe()
    runtime, surfaces = _surfaces(probe, tmp_path)

    result = _evaluate(probe, runtime, surfaces)

    assert result["status"] == "pass"
    assert result["schema_version"] == (
        "traceusb.agent_evidence_backed_conclusion_contract.v1"
    )
    assert all(result["checks"].values())
    assert result["claim_authority"] == {
        "claim_id": "CLM-CONTRACT-001",
        "evidence_ids": ["EV-CONTRACT-NET", "EV-CONTRACT-PROCESS"],
        "source_tool_call_ids": ["TC-CONTRACT-PROMOTE", "TC-CONTRACT-TRIAGE"],
        "audit_id": "AUD-CONTRACT-CLAIM",
    }


def test_cross_surface_contract_fails_closed_on_authority_or_advisory_tamper(
    tmp_path,
):
    probe = _load_probe()
    runtime, surfaces = _surfaces(probe, tmp_path)

    surfaces["handoff_snapshot"]["authority"]["verified_claim_authority"][
        "evidence_ids"
    ] = ["EV-FAKE-UNOBSERVED"]
    surfaces["agent_chat"]["confirmed_fact"] = True
    surfaces["handoff_item"]["continuation_readiness"]["advisory"] = False

    result = _evaluate(probe, runtime, surfaces)

    assert result["status"] == "fail"
    assert result["checks"]["handoff_snapshot_authority_parity"] is False
    assert result["checks"]["agent_chat_advisory_only"] is False
    assert result["checks"]["handoff_readiness_refs_parity"] is False


def test_cross_surface_contract_rejects_missing_source_or_empty_claim(tmp_path):
    probe = _load_probe()
    runtime, surfaces = _surfaces(probe, tmp_path)
    surfaces["claim_projection"]["source_tool_call_ids"] = []
    surfaces["claim_projection"]["valid_evidence_ids"] = []

    result = _evaluate(probe, runtime, surfaces)

    assert result["status"] == "fail"
    assert result["checks"]["claim_authority_available"] is False
    assert result["checks"]["findings_claim_authority_parity"] is False


def test_cross_surface_contract_rejects_case_or_chat_secret_leak(tmp_path):
    probe = _load_probe()
    runtime, surfaces = _surfaces(probe, tmp_path)

    surfaces["dossier"]["case_id"] = "CASE-CROSS-CASE"
    surfaces["agent_chat"]["assistant_message"] = (
        "MiniMax_API_KEY=synthetic-secret"
    )

    result = _evaluate(probe, runtime, surfaces)

    assert result["status"] == "fail"
    assert result["checks"]["surface_case_provenance_parity"] is False
    assert result["checks"]["agent_chat_secret_absent"] is False


def test_negative_contract_fixtures_are_fail_closed_without_writing_authority(
    tmp_path,
):
    probe = _load_probe()
    _runtime, surfaces = _surfaces(probe, tmp_path)

    result = probe._negative_contract_fixtures(surfaces["claim_projection"])

    assert result == {
        "missing_evidence_rejected": True,
        "stale_claim_rejected": True,
        "cross_case_rejected": True,
        "outcome_unknown_not_confirmed": True,
        "advisory_not_confirmed": True,
        "secret_payload_rejected": True,
    }
