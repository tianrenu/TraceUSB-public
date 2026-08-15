from __future__ import annotations

import argparse
import asyncio
from datetime import timedelta
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_cloud_evidence_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260727-PORTABLE-CLOUD-EGRESS"
RAW = (
    b"2026-07-27T01:02:03Z src=192.0.2.10 "
    b"dst=198.51.100.20 action=allowed\n"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an offline synthetic one-shot Cloud Evidence Egress probe "
            "against a TraceUSB portable layout."
        )
    )
    parser.add_argument(
        "--home",
        default="dist/TraceUSB-portable",
        help="TraceUSB portable root directory.",
    )
    parser.add_argument(
        "--case-id",
        default=DEFAULT_CASE_ID,
        help="Fresh synthetic Case ID owned by this probe.",
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the synthetic Case directory after the probe.",
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help="Skip strict package-manifest verification before mutation.",
    )
    return parser


def _provider_events() -> list[dict[str, Any]]:
    return [
        {
            "type": "message_start",
            "message": {
                "id": "msg_portable_cloud",
                "type": "message",
                "role": "assistant",
                "content": [],
                "usage": {"input_tokens": 8, "cache_read_input_tokens": 0},
            },
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "text", "text": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": "Synthetic analysis complete."},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn", "stop_sequence": None},
            "usage": {"output_tokens": 4},
        },
        {"type": "message_stop"},
    ]


async def _collect(gateway: Any, request: Any) -> list[dict[str, Any]]:
    return [event async for event in gateway.stream_events(request)]


def _print_results(results: dict[str, Any]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def main() -> int:
    args = build_parser().parse_args()
    home = Path(args.home).resolve()
    if not home.is_dir():
        raise FileNotFoundError(f"TraceUSB home not found: {home}")

    if not args.skip_manifest_verify:
        manifest = verify_package_manifest_before_smoke(home)
        if not manifest["manifest_verified"]:
            _print_results(manifest)
            return 1

    prepare_smoke_case_target(home, args.case_id)
    case_owned = True
    sys.path.insert(0, str(home / "backend"))

    results: dict[str, Any] = {
        "cloud_evidence_tool_boundary_exact_42": False,
        "cloud_evidence_schema_v6": False,
        "cloud_evidence_tool_outcome_opaque": False,
        "cloud_evidence_first_provider_payload_exact_raw_once": False,
        "cloud_evidence_transfer_sent": False,
        "cloud_evidence_replay_raw_absent": False,
        "cloud_evidence_replay_marker_present": False,
        "cloud_evidence_audit_raw_absent": False,
        "cloud_evidence_synthetic_only": True,
    }
    try:
        from sqlmodel import Session

        from app.core.paths import RuntimePaths
        from app.db.migrations.registry import CURRENT_SCHEMA_VERSION
        from app.db.models import (
            AgentToolCallRecord,
            EvidenceRecord,
            InvestigationRunRecord,
            utc_now,
        )
        from app.db.session import create_sqlite_engine
        from app.domain.codex_responses import CodexResponsesRequest
        from app.services.agent_mcp_tools import AgentMcpToolBridge
        from app.services.cases import create_case_workspace
        from app.services.cloud_evidence_egress import (
            CLOUD_EVIDENCE_TOOL_NAME,
            CloudEvidenceEgressService,
            CloudEvidenceGatewayEgress,
        )
        from app.services.codex_minimax_gateway import CodexMiniMaxGateway
        from app.services.investigation_tools import (
            DURABLE_TOOL_VERSION,
            InvestigationToolRegistry,
        )

        runtime = RuntimePaths.from_home(home)
        create_case_workspace(
            runtime,
            args.case_id,
            "Portable Cloud Evidence Egress Probe",
            "Synthetic Lab",
        )
        case_dir = runtime.case_dir(args.case_id)
        evidence_id = "EV-PORTABLE-CLOUD-EGRESS"
        evidence_path = case_dir / "evidence" / "portable-cloud.log"
        evidence_path.write_bytes(RAW)
        run_id = "RUN-PORTABLE-CLOUD-EGRESS"
        call_id = "AGTC-PORTABLE-CLOUD-EGRESS"
        db_path = case_dir / "case.db"
        with Session(create_sqlite_engine(db_path)) as session:
            session.add(
                EvidenceRecord(
                    evidence_id=evidence_id,
                    case_id=args.case_id,
                    source_type="firewall_log",
                    original_filename=evidence_path.name,
                    stored_abs_path=str(evidence_path.resolve()),
                    stored_rel_path=runtime.rel_to_home(evidence_path).as_posix(),
                    sha256=sha256(RAW).hexdigest(),
                    size=len(RAW),
                    parser_status="parsed",
                )
            )
            session.add(
                InvestigationRunRecord(
                    run_id=run_id,
                    case_id=args.case_id,
                    goal="Verify bounded synthetic provider egress.",
                    status="running",
                    planner_mode="codex_runtime",
                    owner_instance_id="portable-cloud-owner",
                )
            )
            session.add(
                AgentToolCallRecord(
                    tool_call_id=call_id,
                    run_id=run_id,
                    step_id="STEP-PORTABLE-CLOUD-EGRESS",
                    case_id=args.case_id,
                    attempt_no=1,
                    tool_name=CLOUD_EVIDENCE_TOOL_NAME,
                    tool_version=DURABLE_TOOL_VERSION,
                    category="read_only",
                    status="running",
                    idempotency_key="portable-cloud-egress",
                    input_json="{}",
                    input_sha256=sha256(b"{}").hexdigest(),
                )
            )
            session.commit()

        service = CloudEvidenceEgressService(runtime)
        authorization = service.create_authorization(
            case_id=args.case_id,
            authorization_source="Synthetic portable authorization",
            authorization_source_ref="PORTABLE-SYNTHETIC-1",
            operator_label="portable-synthetic-operator",
            allowed_data_categories=["security_log"],
            allowed_evidence_ids=[evidence_id],
            expires_at=utc_now() + timedelta(hours=1),
            max_excerpt_bytes=1024,
            max_total_bytes=4096,
        )
        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["cloud_evidence_tool_boundary_exact_42"] = (
            len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "ioc_candidate_promote" in manifest_names
            and CLOUD_EVIDENCE_TOOL_NAME in manifest_names
            and "timeline_read" in manifest_names
            and "traceability_read" in manifest_names
            and "windows_evtx_parse" in manifest_names
            and "customer_request_pack_generate" in manifest_names
            and "windows_persistence_collect" in manifest_names
        )
        results["cloud_evidence_schema_v6"] = CURRENT_SCHEMA_VERSION == 6

        arguments = registry.validate(
            CLOUD_EVIDENCE_TOOL_NAME,
            DURABLE_TOOL_VERSION,
            {
                "authorization_id": authorization["authorization_id"],
                "evidence_id": evidence_id,
                "data_category": "security_log",
                "byte_start": 0,
                "byte_length": len(RAW),
                "purpose": "Inspect one complete synthetic firewall event.",
            },
        )
        outcome = registry.execute(
            CLOUD_EVIDENCE_TOOL_NAME,
            DURABLE_TOOL_VERSION,
            args.case_id,
            arguments,
            runtime_tool_call_id=call_id,
            runtime_run_id=run_id,
        )
        structured = AgentMcpToolBridge.structured_outcome(
            CLOUD_EVIDENCE_TOOL_NAME,
            outcome,
        )
        output = json.dumps(
            structured,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        results["cloud_evidence_tool_outcome_opaque"] = (
            RAW.decode().strip() not in output
            and structured["details"].get("raw_excerpt_in_outcome") is False
            and bool(structured["details"].get("transfer_id"))
        )

        request = CodexResponsesRequest.model_validate(
            {
                "model": "traceusb-runtime",
                "instructions": "Analyze only the managed authorized Evidence.",
                "input": [
                    {
                        "type": "message",
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": "Analyze the authorized Evidence excerpt.",
                            }
                        ],
                    },
                    {
                        "type": "function_call",
                        "namespace": "mcp__traceusb",
                        "name": CLOUD_EVIDENCE_TOOL_NAME,
                        "arguments": "{}",
                        "call_id": call_id,
                    },
                    {
                        "type": "function_call_output",
                        "call_id": call_id,
                        "output": output,
                    },
                ],
                "tools": [
                    {
                        "type": "namespace",
                        "name": "mcp__traceusb",
                        "description": "TraceUSB domain tools.",
                        "tools": [
                            {
                                "type": "function",
                                "name": CLOUD_EVIDENCE_TOOL_NAME,
                                "description": "Share authorized Evidence.",
                                "parameters": {
                                    "type": "object",
                                    "properties": {},
                                    "additionalProperties": False,
                                },
                                "strict": True,
                            }
                        ],
                    }
                ],
                "tool_choice": "auto",
                "parallel_tool_calls": False,
                "reasoning": {"summary": "auto"},
                "store": False,
                "stream": True,
                "include": ["reasoning.encrypted_content"],
            }
        )
        captured: list[dict[str, Any]] = []

        async def provider(payload: dict[str, Any]):
            captured.append(payload)
            for event in _provider_events():
                yield event

        gateway = CodexMiniMaxGateway(
            provider,
            response_id_factory=lambda: "resp_portable_cloud",
            evidence_egress=CloudEvidenceGatewayEgress(
                runtime,
                case_id=args.case_id,
                run_id=run_id,
            ),
        )
        first_events = asyncio.run(_collect(gateway, request))
        first_payload = json.dumps(captured[-1], ensure_ascii=False)
        transfer_id = str(structured["details"]["transfer_id"])
        results["cloud_evidence_first_provider_payload_exact_raw_once"] = (
            first_events[-1].get("type") == "response.completed"
            and first_payload.count(RAW.decode().strip()) == 1
        )
        results["cloud_evidence_transfer_sent"] = (
            service.get_transfer(args.case_id, transfer_id)["status"] == "sent"
        )

        replay_events = asyncio.run(_collect(gateway, request))
        replay_payload = json.dumps(captured[-1], ensure_ascii=False)
        results["cloud_evidence_replay_raw_absent"] = (
            replay_events[-1].get("type") == "response.completed"
            and RAW.decode().strip() not in replay_payload
        )
        results["cloud_evidence_replay_marker_present"] = (
            "already processed" in replay_payload
        )
        results["cloud_evidence_audit_raw_absent"] = RAW.decode().strip() not in (
            case_dir / "audit.log"
        ).read_text(encoding="utf-8")

        required = [
            value
            for key, value in results.items()
            if key != "cloud_evidence_synthetic_only"
        ]
        results["cloud_evidence_portable_probe_pass"] = all(required)
        _print_results(results)
        return 0 if results["cloud_evidence_portable_probe_pass"] else 1
    finally:
        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
