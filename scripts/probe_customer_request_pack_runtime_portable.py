from __future__ import annotations

import argparse
from hashlib import sha256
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
    "traceusb_customer_request_pack_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260728-PORTABLE-REQUEST-PACK"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-REQUEST-PACK"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an offline deterministic Customer Request Pack Runtime Tool "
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
        "threadId": "thread-portable-request-pack",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-request-pack",
            "turn_id": "turn-portable-request-pack",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _case_files(case_dir: Path) -> dict[str, tuple[int, str]]:
    return {
        path.relative_to(case_dir).as_posix(): (
            path.stat().st_size,
            sha256(path.read_bytes()).hexdigest(),
        )
        for path in case_dir.rglob("*")
        if path.is_file()
    }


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
        "request_pack_tool_boundary_exact_42": False,
        "request_pack_structured_task_created": False,
        "request_pack_durable_completed": False,
        "request_pack_artifacts_hash_valid": False,
        "request_pack_portable_paths_valid": False,
        "request_pack_audit_authority_valid": False,
        "request_pack_completed_replay_exact": False,
        "request_pack_no_fact_side_effects": False,
        "request_pack_secret_boundary_valid": False,
        "request_pack_cleanup_owned_case": not args.keep_case,
        "request_pack_synthetic_local_only": True,
    }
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
        from app.services.runtime_event_projector import RuntimeEventProjector

        runtime = RuntimePaths.from_home(home)
        case = create_case_workspace(
            runtime,
            args.case_id,
            "Portable Request Pack Probe",
            "TraceUSB Local Synthetic Lab",
        )
        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["request_pack_tool_boundary_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and "ioc_candidate_promote" in manifest_names
            and "customer_request_pack_generate" in manifest_names
        )

        store = SQLiteRuntimeProjectionStore(runtime)
        run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=args.case_id,
                goal="Create a structured field action and its Customer Request Pack.",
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
            user_message="Prepare a synthetic customer field-action request.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-request-pack",
                turn_id="turn-portable-request-pack",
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

        task_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="task_create",
            arguments={
                "title": "Collect synthetic router session logs",
                "priority": 90,
                "initial_status": "waiting_customer",
                "blocker_reason": "Historical NAT attribution needs customer logs.",
                "field_action": {
                    "schema_version": "traceusb.field_action.v1",
                    "why_human_required": (
                        "The router console requires an authorized onsite operator."
                    ),
                    "target": "SYNTHETIC-ROUTER-01 / management console",
                    "preservation_warning": (
                        "Do not clear logs, reboot, or change retention before export."
                    ),
                    "steps": [
                        "Confirm the displayed device identity and system time.",
                        "Export the bounded synthetic session-log interval.",
                    ],
                    "stop_conditions": [
                        "Stop if the device identity does not match.",
                        "Stop if export would change device state.",
                    ],
                    "required_returns": [
                        "Original exported log file with collection time.",
                        "Screenshot showing device identity and time range.",
                    ],
                    "authorization_requirements": (
                        "Customer approval and authorized console access are required."
                    ),
                    "failure_recording": (
                        "Record the blocker and any Evidence loss without claiming success."
                    ),
                },
            },
            runtime_metadata=_runtime_metadata("call-portable-request-task"),
        )
        results["request_pack_structured_task_created"] = (
            task_outcome.status is ToolCallStatus.COMPLETED
            and task_outcome.details.get("content_type") == "workflow_task_mutation"
            and len(task_outcome.audit_refs) == 1
        )

        graph_before = read_graph(runtime, args.case_id)
        tasks_before = list_tasks(runtime, args.case_id)
        commands_before = list_commands(runtime, args.case_id)
        evidence_before = list_evidence(runtime, args.case_id)
        audits_before = list_audit_events(runtime, args.case_id)
        metadata = _runtime_metadata("call-portable-request-pack")
        first = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="customer_request_pack_generate",
            arguments={},
            runtime_metadata=metadata,
        )
        structured = bridge.structured_outcome(
            "customer_request_pack_generate",
            first,
        )
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(structured, ensure_ascii=False),
            strict=True,
        )
        files_after_first = _case_files(case.case_dir_abs)
        audits_after_first = list_audit_events(runtime, args.case_id)
        results["request_pack_durable_completed"] = (
            first.status is ToolCallStatus.COMPLETED
            and first.details.get("content_type") == "customer_request_pack"
            and first.details.get("schema_version")
            == "traceusb.customer_request_pack.v2"
            and first.details.get("item_count") == 1
            and first.details.get("structured_field_action_count") == 1
            and first.details.get("advisory_only") is True
            and first.details.get("confirmed_fact") is False
            and first.evidence_refs == []
            and first.side_effects.writes_files is True
            and first.side_effects.writes_audit is True
            and first.side_effects.writes_case_db is False
            and first.side_effects.executes_command is False
            and first.side_effects.calls_llm is False
        )

        artifacts_by_kind = {item.kind: item for item in first.artifact_refs}
        artifact_contents = {
            kind: runtime.abs_from_rel(item.rel_path).read_bytes()
            for kind, item in artifacts_by_kind.items()
        }
        results["request_pack_artifacts_hash_valid"] = (
            set(artifacts_by_kind)
            == {
                "customer_request_pack_markdown",
                "customer_request_pack_json",
            }
            and all(
                sha256(artifact_contents[kind]).hexdigest() == item.sha256
                for kind, item in artifacts_by_kind.items()
            )
            and b"<!-- end-of-customer-request-pack -->"
            in artifact_contents["customer_request_pack_markdown"]
            and json.loads(
                artifact_contents["customer_request_pack_json"].decode("utf-8")
            )["schema_version"]
            == "traceusb.customer_request_pack.v2"
        )
        results["request_pack_portable_paths_valid"] = all(
            item.rel_path.startswith(
                f"cases/{args.case_id}/reports/request-packs/"
            )
            and runtime.abs_from_rel(item.rel_path).resolve().is_relative_to(
                case.case_dir_abs.resolve()
            )
            for item in first.artifact_refs
        )

        new_audits = audits_after_first[len(audits_before) :]
        results["request_pack_audit_authority_valid"] = (
            len(first.audit_refs) == 1
            and len(new_audits) == 1
            and new_audits[0]["audit_id"] == first.audit_refs[0]
            and new_audits[0]["action_type"] == "report.request_pack.saved"
        )

        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="customer_request_pack_generate",
            arguments={},
            runtime_metadata=metadata,
        )
        durable = store.get_run(args.case_id, run.run_id)
        results["request_pack_completed_replay_exact"] = (
            replay == first
            and _case_files(case.case_dir_abs) == files_after_first
            and list_audit_events(runtime, args.case_id) == audits_after_first
            and len(durable.tool_calls) == 2
            and durable.tool_calls[-1].attempt_no == 1
            and durable.tool_calls[-1].status is ToolCallStatus.COMPLETED
        )
        results["request_pack_no_fact_side_effects"] = (
            read_graph(runtime, args.case_id) == graph_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and list_commands(runtime, args.case_id) == commands_before
            and list_evidence(runtime, args.case_id) == evidence_before
        )

        combined = b"\n".join(artifact_contents.values()).decode(
            "utf-8",
            errors="replace",
        ) + json.dumps(structured, ensure_ascii=False)
        configured_secrets = get_minimax_api_key_values(runtime.config_dir)
        results["request_pack_secret_boundary_valid"] = (
            "MiniMax_API_KEY" not in combined
            and all(secret not in combined for secret in configured_secrets)
        )

        required = [
            value
            for key, value in results.items()
            if key != "request_pack_synthetic_local_only"
        ]
        results["request_pack_portable_probe_pass"] = all(required)
        _print_results(results)
        return 0 if results["request_pack_portable_probe_pass"] else 1
    finally:
        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
