from __future__ import annotations

"""Provider-free probe for bounded Findings-first semantic diagnostics."""

import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.domain.investigation_runs import ToolCallStatus  # noqa: E402
from app.services.agent_quality_gate import (  # noqa: E402
    _claim_outcome_diagnostics,
    _terminal_forbidden_diagnostics,
    is_exact_runtime_registry,
)


SCHEMA_VERSION = "traceusb.findings_first_bounded_semantic_diagnostics_probe.v1"
ACCEPTED_TEXT = "SENSITIVE-ACCEPTED-CLAIM-TEXT"
REJECTED_TEXT = "SENSITIVE-REJECTED-CLAIM-TEXT"
UNKNOWN_WARNING = "unknown.synthetic.warning"
SECRET_VALUE = "MiniMax_API_KEY=SYNTHETIC-DIAGNOSTIC-SECRET"
ABSOLUTE_PATH = "C:\\synthetic-customer\\case.json"


class SemanticDiagnosticsProbeError(RuntimeError):
    pass


def _projection(*, accepted: bool) -> dict:
    evidence_ids = ["EV-SYNTHETIC-1", "EV-SYNTHETIC-2"]
    return {
        "schema_version": "traceusb.claim_projection.v2",
        "claim_id": (
            "AGCLAIM-SYNTHETIC-ACCEPTED"
            if accepted
            else "AGCLAIM-SYNTHETIC-REJECTED"
        ),
        "decision": "accepted" if accepted else "rejected",
        "requested_classification": "confirmed",
        "effective_classification": "confirmed" if accepted else "hypothesis",
        "text": ACCEPTED_TEXT if accepted else REJECTED_TEXT,
        "requested_evidence_ids": evidence_ids,
        "valid_evidence_ids": evidence_ids if accepted else [],
        "source_tool_call_ids": ["call-source"] if accepted else [],
        "warnings": (
            []
            if accepted
            else ["claim_gate.source_tool_call_invalid", UNKNOWN_WARNING]
        ),
        "audit_id": "AUD-SYNTHETIC-ACCEPTED" if accepted else "AUD-SYNTHETIC-REJECTED",
        "advisory": not accepted,
        "confirmed_fact": accepted,
        "finding": {
            "finding_category": "independent_security_finding",
            "disposition": "confirmed",
            "coverage": {
                "time_range": {
                    "start": "2026-08-14T00:00:00Z",
                    "end": "2026-08-14T00:05:00Z",
                },
                "data_source_evidence_ids": evidence_ids,
                "targets": ["203.0.113.23"],
                "query_or_method": "synthetic bounded correlation",
                "collection_position": "synthetic fixture",
                "known_limitations": [
                    "This does not establish incident attribution."
                ],
            },
        },
    }


def _claim_diagnostics() -> dict:
    calls = [
        SimpleNamespace(
            tool_name="claim_propose",
            tool_call_id=f"call-claim-{ordinal}",
            status=ToolCallStatus.COMPLETED,
        )
        for ordinal in range(1, 4)
    ]
    outcomes = {
        "call-claim-1": SimpleNamespace(
            status=ToolCallStatus.COMPLETED,
            details={"claim_projection": _projection(accepted=True)},
        ),
        "call-claim-2": SimpleNamespace(
            status=ToolCallStatus.COMPLETED,
            details={"claim_projection": _projection(accepted=False)},
        ),
        "call-claim-3": SimpleNamespace(
            status=ToolCallStatus.COMPLETED,
            details={
                "claim_projection": {
                    "schema_version": "corrupt",
                    "text": "SENSITIVE-CORRUPT-PROJECTION",
                }
            },
        ),
    }
    return _claim_outcome_diagnostics(
        SimpleNamespace(tool_calls=calls),
        outcomes,
    )


def _terminal_diagnostics() -> dict:
    return {
        "clean": _terminal_forbidden_diagnostics(
            {
                "assistant_message": "bounded synthetic summary",
                "runtime_context": {"status": "completed"},
            }
        ),
        "classified": _terminal_forbidden_diagnostics(
            {
                "assistant_message": f"{SECRET_VALUE} {ABSOLUTE_PATH}",
                "runtime_context": {"payload": "synthetic"},
            }
        ),
        "overflow": _terminal_forbidden_diagnostics(
            {
                "assistant_message": "bounded",
                "runtime_context": list(range(5000)),
            }
        ),
    }


def _assert_probe(payload: dict) -> None:
    claims = payload["claim_diagnostics"]["items"]
    if [item["projection_state"] for item in claims] != ["valid", "valid", "invalid"]:
        raise SemanticDiagnosticsProbeError("claim_projection_states")
    if [item["decision"] for item in claims] != ["accepted", "rejected", "unavailable"]:
        raise SemanticDiagnosticsProbeError("claim_decisions")
    if claims[0]["confirmed_fact"] is not True or claims[1]["confirmed_fact"] is not False:
        raise SemanticDiagnosticsProbeError("claim_confirmation")
    if claims[1]["warning_codes"] != ["claim_gate.source_tool_call_invalid"]:
        raise SemanticDiagnosticsProbeError("claim_warning_allowlist")
    if claims[1]["unknown_warning_count"] != 1:
        raise SemanticDiagnosticsProbeError("claim_unknown_warning_count")
    terminal = payload["terminal_diagnostics"]
    if terminal["clean"]["matched"] is not False:
        raise SemanticDiagnosticsProbeError("terminal_clean")
    if terminal["classified"]["surfaces"] != [
        "assistant_message",
        "runtime_context",
    ]:
        raise SemanticDiagnosticsProbeError("terminal_surfaces")
    if terminal["classified"]["categories"] != [
        "secret_marker",
        "raw_field_marker",
        "absolute_path",
    ]:
        raise SemanticDiagnosticsProbeError("terminal_categories")
    if terminal["overflow"]["scan_complete"] is not False:
        raise SemanticDiagnosticsProbeError("terminal_overflow")
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    forbidden = (
        ACCEPTED_TEXT,
        REJECTED_TEXT,
        UNKNOWN_WARNING,
        SECRET_VALUE,
        ABSOLUTE_PATH,
        "SENSITIVE-CORRUPT-PROJECTION",
        "AGCLAIM-SYNTHETIC",
        "EV-SYNTHETIC",
        "AUD-SYNTHETIC",
        "call-claim",
        "call-source",
    )
    if any(value in serialized for value in forbidden):
        raise SemanticDiagnosticsProbeError("raw_or_identifier_persisted")


def probe(output_path: Path) -> dict:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "status": "pass",
        "provider_called": False,
        "synthetic_input_only": True,
        "registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "registry_exact_42": is_exact_runtime_registry(),
        "production_policy": "REJECT",
        "claim_diagnostics": _claim_diagnostics(),
        "terminal_diagnostics": _terminal_diagnostics(),
        "raw_source_values_persisted": False,
        "secret_scan_passed": True,
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }
    if payload["registry_tool_count"] != 42 or payload["registry_exact_42"] is not True:
        raise SemanticDiagnosticsProbeError("registry_not_exact_42")
    _assert_probe(payload)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = probe(args.output)
    except SemanticDiagnosticsProbeError as exc:
        print(f"semantic_diagnostics_probe_status=fail:{exc}")
        return 2
    print(f"semantic_diagnostics_probe_status={result['status']}")
    print(f"semantic_diagnostics_provider_called={str(result['provider_called']).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
