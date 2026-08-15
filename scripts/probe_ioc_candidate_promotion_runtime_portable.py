from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
from typing import Any
from uuid import uuid4

sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_ioc_promotion_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260728-PORTABLE-IOC-PROMOTION"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-IOC-PROMOTION"
SYNTHETIC_IOC = "203.0.113.23"
SYNTHETIC_SECRET = "TRACEUSB-IOC-PROMOTION-SYNTHETIC-SECRET-20260728"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an offline deterministic IOC Candidate Promotion Runtime Tool "
            "probe against a TraceUSB portable layout."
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


def _runtime_metadata(call_id: str) -> dict[str, Any]:
    return {
        "threadId": "thread-portable-ioc-promotion",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-ioc-promotion",
            "turn_id": "turn-portable-ioc-promotion",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _promotion_audits(
    audits: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [
        item
        for item in audits
        if item.get("action_type") == "ioc.promoted_to_graph"
    ]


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
        "ioc_promotion_tool_boundary_exact_42": False,
        "ioc_promotion_evidence_gate_fail_closed": False,
        "ioc_promotion_completed": False,
        "ioc_promotion_graph_candidate_valid": False,
        "ioc_promotion_audit_authority_valid": False,
        "ioc_promotion_completed_replay_exact": False,
        "ioc_promotion_merge_evidence_valid": False,
        "ioc_promotion_no_confirmed_fact": False,
        "ioc_promotion_secret_boundary_valid": False,
        "ioc_promotion_cleanup_owned_case": not args.keep_case,
        "ioc_promotion_synthetic_local_only": True,
    }
    original_env_secret = os.environ.get("MiniMax_API_KEY")
    try:
        from app.application.agent_runtime import (
            TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
            TurnStarted,
        )
        from app.core.config import get_minimax_api_key_values
        from app.core.paths import RuntimePaths
        from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus
        from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
        from app.services.agent_mcp_tools import (
            AgentMcpSessionError,
            AgentMcpToolBridge,
            TraceUSBToolOutcomeV1,
        )
        from app.services.case_read import (
            list_audit_events,
            list_commands,
            list_evidence,
            list_tasks,
            read_graph,
        )
        from app.services.cases import create_case_workspace
        from app.services.investigation_store import SQLiteRuntimeProjectionStore
        from app.services.investigation_tools import InvestigationToolRegistry
        from app.services.log_import import import_pasted_text
        from app.services.runtime_event_projector import RuntimeEventProjector

        runtime = RuntimePaths.from_home(home)
        create_case_workspace(
            runtime,
            args.case_id,
            "Portable IOC Promotion Probe",
            "TraceUSB Local Synthetic Lab",
        )
        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["ioc_promotion_tool_boundary_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "ioc_candidate_promote" in manifest_names
        )

        tampered = import_pasted_text(
            runtime,
            args.case_id,
            f"Tamper-gate synthetic IOC {SYNTHETIC_IOC}.",
            "customer_note",
            "ioc-promotion-tampered.txt",
        )
        evidence_a = import_pasted_text(
            runtime,
            args.case_id,
            f"First synthetic documentation IOC {SYNTHETIC_IOC}.",
            "customer_note",
            "ioc-promotion-a.txt",
        )
        evidence_b = import_pasted_text(
            runtime,
            args.case_id,
            f"Second synthetic documentation IOC {SYNTHETIC_IOC}.",
            "customer_note",
            "ioc-promotion-b.txt",
        )
        Path(tampered.stored_abs_path).write_text(
            "tampered after import",
            encoding="utf-8",
        )

        store = SQLiteRuntimeProjectionStore(runtime)
        run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=args.case_id,
                goal="Promote one synthetic Evidence-backed IOC candidate.",
            )
        )
        lease = store.acquire_runtime_owner(
            args.case_id,
            run.run_id,
            str(uuid4()),
            owner_observed_pid=os.getpid(),
        )
        projector = RuntimeEventProjector(
            runtime,
            store,
            registry,
            case_id=args.case_id,
            run_id=run.run_id,
            owner_instance_id=lease.owner_instance_id,
            owner_generation=lease.owner_generation,
            user_message="Promote the selected synthetic IOC candidate.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-ioc-promotion",
                turn_id="turn-portable-ioc-promotion",
                status="inProgress",
            )
        )
        sessions = AgentMcpSessionRegistry()
        grant = sessions.issue(
            case_id=args.case_id,
            run_id=run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        bridge = AgentMcpToolBridge(
            runtime,
            sessions,
            tool_registry=registry,
            runtime_projector=projector,
        )

        graph_before = read_graph(runtime, args.case_id)
        audits_before = list_audit_events(runtime, args.case_id)
        tampered_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="ioc_candidate_promote",
            arguments={
                "evidence_id": tampered.evidence_id,
                "ioc_type": "ipv4",
                "value": SYNTHETIC_IOC,
            },
            runtime_metadata=_runtime_metadata("call-portable-ioc-tampered"),
        )
        results["ioc_promotion_evidence_gate_fail_closed"] = (
            tampered_outcome.status is ToolCallStatus.FAILED
            and tampered_outcome.error_code == "ioc_evidence_invalid"
            and read_graph(runtime, args.case_id) == graph_before
            and _promotion_audits(list_audit_events(runtime, args.case_id))
            == _promotion_audits(audits_before)
        )

        calls_before_secret = list(
            store.get_run(args.case_id, run.run_id).tool_calls
        )
        os.environ["MiniMax_API_KEY"] = SYNTHETIC_SECRET
        secret_rejected = False
        try:
            bridge.call_tool(
                grant.capability,
                runtime_instance_id=RUNTIME_INSTANCE_ID,
                tool_name="ioc_candidate_promote",
                arguments={
                    "evidence_id": evidence_a.evidence_id,
                    "ioc_type": "hash",
                    "value": SYNTHETIC_SECRET,
                },
                runtime_metadata=_runtime_metadata("call-portable-ioc-secret"),
            )
        except AgentMcpSessionError as exc:
            secret_rejected = exc.error_code == "runtime_correlation_invalid"
        finally:
            if original_env_secret is None:
                os.environ.pop("MiniMax_API_KEY", None)
            else:
                os.environ["MiniMax_API_KEY"] = original_env_secret
        calls_after_secret = list(
            store.get_run(args.case_id, run.run_id).tool_calls
        )

        arguments_a = {
            "evidence_id": evidence_a.evidence_id,
            "ioc_type": "ipv4",
            "value": SYNTHETIC_IOC,
        }
        metadata_a = _runtime_metadata("call-portable-ioc-promote-a")
        first = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="ioc_candidate_promote",
            arguments=arguments_a,
            runtime_metadata=metadata_a,
        )
        structured = bridge.structured_outcome("ioc_candidate_promote", first)
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(structured, ensure_ascii=False),
            strict=True,
        )
        graph_after_first = read_graph(runtime, args.case_id)
        audits_after_first = list_audit_events(runtime, args.case_id)
        results["ioc_promotion_completed"] = (
            first.status is ToolCallStatus.COMPLETED
            and first.details.get("content_type") == "ioc_candidate_promotion"
            and first.details.get("ioc_type") == "ipv4"
            and first.details.get("ioc_value") == SYNTHETIC_IOC
            and first.details.get("candidate_only") is True
            and first.details.get("reputation_checked") is False
            and first.details.get("confirmed_fact") is False
            and first.details.get("incident_attribution") is False
            and first.evidence_refs == [evidence_a.evidence_id]
            and len(first.audit_refs) == 1
            and first.artifact_refs == []
            and first.side_effects.writes_case_db is True
            and first.side_effects.writes_audit is True
            and first.side_effects.executes_command is False
            and first.side_effects.calls_llm is False
        )

        first_nodes = [
            item
            for item in graph_after_first["nodes"]
            if item.get("node_id") == first.details.get("node_id")
        ]
        results["ioc_promotion_graph_candidate_valid"] = (
            len(first_nodes) == 1
            and first_nodes[0]["node_type"] == "ClueNode"
            and first_nodes[0]["label"] == SYNTHETIC_IOC
            and first_nodes[0]["status"] == "candidate"
            and first_nodes[0]["properties"].get("ioc_type") == "ipv4"
            and first_nodes[0]["properties"].get("evidence_ids")
            == [evidence_a.evidence_id]
            and graph_after_first["edges"] == []
        )
        promotion_after_first = _promotion_audits(audits_after_first)
        results["ioc_promotion_audit_authority_valid"] = (
            len(promotion_after_first) == 1
            and promotion_after_first[0]["audit_id"] == first.audit_refs[0]
            and promotion_after_first[0]["target"] == evidence_a.evidence_id
            and promotion_after_first[0]["details"].get("node_id")
            == first.details.get("node_id")
            and promotion_after_first[0]["details"].get("candidate_only") is True
            and promotion_after_first[0]["details"].get("confirmed_fact") is False
        )

        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="ioc_candidate_promote",
            arguments=arguments_a,
            runtime_metadata=metadata_a,
        )
        durable_after_replay = store.get_run(args.case_id, run.run_id)
        results["ioc_promotion_completed_replay_exact"] = (
            replay == first
            and read_graph(runtime, args.case_id) == graph_after_first
            and list_audit_events(runtime, args.case_id) == audits_after_first
            and durable_after_replay.tool_calls[-1].attempt_no == 1
            and durable_after_replay.tool_calls[-1].status
            is ToolCallStatus.COMPLETED
        )

        second = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="ioc_candidate_promote",
            arguments={
                "evidence_id": evidence_b.evidence_id,
                "ioc_type": "ipv4",
                "value": SYNTHETIC_IOC,
            },
            runtime_metadata=_runtime_metadata("call-portable-ioc-promote-b"),
        )
        graph_after_merge = read_graph(runtime, args.case_id)
        audits_after_merge = list_audit_events(runtime, args.case_id)
        candidate_nodes = [
            item
            for item in graph_after_merge["nodes"]
            if item.get("label") == SYNTHETIC_IOC
        ]
        promotion_after_merge = _promotion_audits(audits_after_merge)
        results["ioc_promotion_merge_evidence_valid"] = (
            second.status is ToolCallStatus.COMPLETED
            and second.details.get("node_id") == first.details.get("node_id")
            and len(candidate_nodes) == 1
            and candidate_nodes[0]["properties"].get("evidence_ids")
            == sorted([evidence_a.evidence_id, evidence_b.evidence_id])
            and len(promotion_after_merge) == 2
            and {item["audit_id"] for item in promotion_after_merge}
            == {first.audit_refs[0], second.audit_refs[0]}
        )

        results["ioc_promotion_no_confirmed_fact"] = (
            all(item.get("status") == "candidate" for item in candidate_nodes)
            and graph_after_merge["edges"] == []
            and list_tasks(runtime, args.case_id) == []
            and list_commands(runtime, args.case_id) == []
            and len(list_evidence(runtime, args.case_id)) == 3
            and first.details.get("confirmed_fact") is False
            and second.details.get("confirmed_fact") is False
            and first.details.get("incident_attribution") is False
            and second.details.get("incident_attribution") is False
        )

        configured_secrets = get_minimax_api_key_values(runtime.config_dir)
        combined = json.dumps(
            {
                "graph": graph_after_merge,
                "audits": audits_after_merge,
                "first": structured,
                "second": bridge.structured_outcome(
                    "ioc_candidate_promote",
                    second,
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        results["ioc_promotion_secret_boundary_valid"] = (
            secret_rejected
            and calls_after_secret == calls_before_secret
            and SYNTHETIC_SECRET not in combined
            and "MiniMax_API_KEY" not in combined
            and all(secret not in combined for secret in configured_secrets)
        )

        required = [
            value
            for key, value in results.items()
            if key != "ioc_promotion_synthetic_local_only"
        ]
        results["ioc_promotion_portable_probe_pass"] = all(required)
        _print_results(results)
        return 0 if results["ioc_promotion_portable_probe_pass"] else 1
    finally:
        if original_env_secret is None:
            os.environ.pop("MiniMax_API_KEY", None)
        else:
            os.environ["MiniMax_API_KEY"] = original_env_secret
        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
