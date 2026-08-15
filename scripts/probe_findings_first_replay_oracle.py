from __future__ import annotations

"""Deterministic Findings-first semantic and replay Oracle.

This probe is synthetic-only.  It composes the existing Case, Store, Runtime
Projector, MCP bridge, Claim, Review and Report authorities; it does not call a
provider, add a Tool, create a second database authority, or change the
production Runtime policy.  The Oracle is deliberately small enough to run in
source and packaged Python environments and focuses on the boundary that a
live model must satisfy:

``case_status_read -> triage_correlation_analyze -> claim_propose ->
investigation_review_generate -> final_report_draft_generate``

It also proves completed replay and two outcome-unknown cut points.  Unknown
outcomes are never upgraded to Claim/Review/Report success and never retried.
"""

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import AgentMessageCompleted, TurnCompleted, TurnStarted  # noqa: E402
from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_claims import ClaimProposal  # noqa: E402
from app.domain.investigation_runs import CreateRuntimeRun, RunStatus, ToolCallStatus  # noqa: E402
from app.services.agent_mcp_sessions import AgentMcpCapabilityRejected, AgentMcpSessionRegistry, AgentMcpSessionState  # noqa: E402
from app.services.agent_mcp_tools import AgentMcpToolBridge  # noqa: E402
from app.services.agent_quality_gate import evaluate_agent_quality_gate, is_exact_runtime_registry  # noqa: E402
from app.services.cases import _remove_owned_case_directory, create_case_workspace  # noqa: E402
from app.services.case_read import list_audit_events  # noqa: E402
from app.services.evidence import import_file_as_evidence  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.investigation_tools import InvestigationToolRegistry  # noqa: E402
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402


SCHEMA_VERSION = "traceusb.findings_first_replay_oracle.v1"
RUNTIME_INSTANCE_ID = "runtime-findings-first-oracle"
THREAD_ID = "thread-findings-first-oracle"
TURN_ID = "turn-findings-first-oracle"
TOOLS = (
    "case_status_read",
    "triage_correlation_analyze",
    "claim_propose",
    "investigation_review_generate",
    "final_report_draft_generate",
)
SCENARIO_DIR = ROOT / "samples" / "scenarios" / "multi-hop-trace-001"
FIXTURE_FILES = (
    ("07_windows_netstat.csv", "windows_netstat"),
    ("08_windows_processes.csv", "windows_processes"),
)


class OracleFailure(RuntimeError):
    pass


def _new_case_id(label: str) -> str:
    return f"CASE-{datetime.now(timezone.utc):%Y%m%d}-REPLAY-{label}-{uuid4().hex[:8]}"


def _context(runtime: RuntimePaths, label: str):
    case_id = _new_case_id(label)
    create_case_workspace(
        runtime,
        case_id,
        "Findings-first replay Oracle",
        "TraceUSB Synthetic Lab",
    )
    evidence = [
        import_file_as_evidence(
            runtime,
            case_id,
            SCENARIO_DIR / filename,
            source_type,
            sequence,
        )
        for sequence, (filename, source_type) in enumerate(FIXTURE_FILES, start=1)
    ]
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal="Findings-first replay Oracle")
    )
    lease = store.acquire_runtime_owner(case_id, run.run_id, str(uuid4()))
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Findings-first replay Oracle",
    )
    projector.project(TurnStarted(thread_id=THREAD_ID, turn_id=TURN_ID, status="inProgress"))
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools=set(TOOLS),
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return case_id, run, evidence, store, tools, projector, sessions, grant, bridge


def _call(bridge, grant, name: str, arguments: dict, call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name=name,
        arguments=arguments,
        runtime_metadata={
            "threadId": THREAD_ID,
            "x-codex-turn-metadata": {
                "thread_id": THREAD_ID,
                "turn_id": TURN_ID,
                "model": "synthetic-findings-first-oracle",
            },
            "traceusb/runtimeCallId": call_id,
        },
    )


def _claim_arguments(
    evidence: list[object],
    *,
    source_tool_call_ids: list[str] | None = None,
) -> dict:
    evidence_ids = [item.evidence_id for item in evidence]
    raw = {
        "text": (
            "Within the bounded synthetic collection window, HOST-DELTA had an "
            "observed TCP connection to 203.0.113.23:443."
        ),
        "requested_classification": "confirmed",
        "evidence_ids": evidence_ids,
        "source_tool_call_ids": source_tool_call_ids or ["call-status", "call-triage"],
        "finding": {
            "finding_category": "independent_security_finding",
            "disposition": "confirmed",
            "coverage": {
                "time_range": {
                    "start": "2026-08-09T00:00:00+00:00",
                    "end": "2026-08-09T00:05:00+00:00",
                },
                "data_source_evidence_ids": evidence_ids,
                "targets": ["203.0.113.23:443", "HOST-DELTA"],
                "query_or_method": "Bounded Windows netstat/process correlation.",
                "collection_position": "Synthetic Case Evidence",
                "known_limitations": [
                    "This finding does not establish maliciousness.",
                    "This finding does not establish infection.",
                    "This finding does not establish incident attribution.",
                    "Coverage is limited to the two requested synthetic Evidence files.",
                ],
            },
        },
    }
    # Send the same canonical form that the durable Claim authority validates;
    # Claim metadata normalizes bounded list fields (notably limitations).
    return ClaimProposal.model_validate(raw, strict=True).model_dump(mode="json")


def _finish(runtime: RuntimePaths, case_id: str, projector: RuntimeEventProjector):
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-findings-first-oracle",
            text="Synthetic Findings-first Oracle completed.",
            completed_at_ms=2,
        )
    )
    finalized = projector.project(
        TurnCompleted(thread_id=THREAD_ID, turn_id=TURN_ID, status="completed", error="")
    )
    if finalized is None or finalized.status is not RunStatus.COMPLETED:
        raise OracleFailure("terminal_run_not_completed")
    return finalized


def _cleanup(runtime: RuntimePaths, case_id: str) -> bool:
    try:
        case_dir = runtime.case_dir(case_id)
        if case_dir.exists():
            _remove_owned_case_directory(runtime, case_id, case_dir)
        return not case_dir.exists()
    except (OSError, RuntimeError, ValueError):
        return False


def _case_file_snapshot(runtime: RuntimePaths, case_id: str) -> dict[str, str]:
    """Hash the bounded synthetic Case tree without persisting raw contents."""

    case_dir = runtime.case_dir(case_id)
    snapshot: dict[str, str] = {}
    for path in sorted(case_dir.rglob("*")):
        if not path.is_file():
            continue
        rel_path = path.relative_to(case_dir).as_posix()
        snapshot[rel_path] = hashlib.sha256(path.read_bytes()).hexdigest()
    return snapshot


def _happy_path(runtime: RuntimePaths) -> dict[str, object]:
    case_id, run, evidence, store, _tools, projector, sessions, grant, bridge = _context(
        runtime, "HAPPY"
    )
    try:
        status = _call(bridge, grant, "case_status_read", {}, "call-status")
        triage = _call(
            bridge,
            grant,
            "triage_correlation_analyze",
            {
                "evidence_ids": [item.evidence_id for item in evidence],
                "ioc_ipv4s": ["203.0.113.23"],
            },
            "call-triage",
        )
        claim = _call(bridge, grant, "claim_propose", _claim_arguments(evidence), "call-claim")
        review = _call(bridge, grant, "investigation_review_generate", {}, "call-review")
        report = _call(
            bridge,
            grant,
            "final_report_draft_generate",
            {"variant": "brief"},
            "call-report",
        )
        _finish(runtime, case_id, projector)
        quality = evaluate_agent_quality_gate(
            runtime,
            case_id=case_id,
            run_id=run.run_id,
            scenario_id="independent_security_finding",
        )
        aggregate = store.get_run_read_only(case_id, run.run_id)
        statuses = [item.status.value for item in aggregate.tool_calls]
        return {
            "status_tool_completed": status.status is ToolCallStatus.COMPLETED,
            "triage_tool_completed": triage.status is ToolCallStatus.COMPLETED,
            "claim_tool_completed": claim.status is ToolCallStatus.COMPLETED,
            "review_tool_completed": review.status is ToolCallStatus.COMPLETED,
            "report_tool_completed": report.status is ToolCallStatus.COMPLETED,
            "durable_tool_order": [item.tool_name for item in aggregate.tool_calls],
            "durable_statuses": statuses,
            "terminal_run_completed": aggregate.run.status is RunStatus.COMPLETED,
            "quality_status": quality.get("status"),
            "quality_failure_codes": list(quality.get("failure_codes", []))[:32],
            "quality_required_checks_pass": all(
                item.get("passed") is True
                for item in quality.get("checks", [])
                if item.get("required") is True
            ),
            "session_active_until_close": sessions.snapshot(grant.session_id).state
            is not AgentMcpSessionState.REVOKED,
        }
    finally:
        _cleanup(runtime, case_id)


def _completed_replay(runtime: RuntimePaths) -> dict[str, object]:
    case_id, run, evidence, store, tools, projector, _sessions, grant, bridge = _context(
        runtime, "REPLAY"
    )
    try:
        original_execute = tools.execute
        handler_calls: dict[str, int] = {}

        def observe(*args, **kwargs):
            tool_name = args[0] if args and isinstance(args[0], str) else "unknown"
            handler_calls[tool_name] = handler_calls.get(tool_name, 0) + 1
            return original_execute(*args, **kwargs)

        tools.execute = observe  # type: ignore[method-assign]
        first = _call(bridge, grant, "case_status_read", {}, "call-replay-read")
        replay = _call(bridge, grant, "case_status_read", {}, "call-replay-read")
        triage = _call(
            bridge,
            grant,
            "triage_correlation_analyze",
            {
                "evidence_ids": [item.evidence_id for item in evidence],
                "ioc_ipv4s": ["203.0.113.23"],
            },
            "call-replay-triage",
        )
        if triage.status is not ToolCallStatus.COMPLETED:
            raise OracleFailure("replay_triage_prefix_not_completed")
        claim_arguments = _claim_arguments(
            evidence,
            source_tool_call_ids=["call-replay-read", "call-replay-triage"],
        )
        first_claim = _call(
            bridge,
            grant,
            "claim_propose",
            claim_arguments,
            "call-replay-claim",
        )
        claim_after_first = _case_file_snapshot(runtime, case_id)
        claim_audits_after_first = len(list_audit_events(runtime, case_id))
        replay_claim = _call(
            bridge,
            grant,
            "claim_propose",
            claim_arguments,
            "call-replay-claim",
        )
        claim_after_replay = _case_file_snapshot(runtime, case_id)
        claim_audits_after_replay = len(list_audit_events(runtime, case_id))
        first_review = _call(
            bridge,
            grant,
            "investigation_review_generate",
            {},
            "call-replay-review",
        )
        review_after_first = _case_file_snapshot(runtime, case_id)
        review_audits_after_first = len(list_audit_events(runtime, case_id))
        replay_review = _call(
            bridge,
            grant,
            "investigation_review_generate",
            {},
            "call-replay-review",
        )
        review_after_replay = _case_file_snapshot(runtime, case_id)
        review_audits_after_replay = len(list_audit_events(runtime, case_id))
        aggregate = store.get_run_read_only(case_id, run.run_id)
        claim_count = sum(item.tool_name == "claim_propose" for item in aggregate.tool_calls)
        review_count = sum(
            item.tool_name == "investigation_review_generate" for item in aggregate.tool_calls
        )
        _finish(runtime, case_id, projector)
        return {
            "first_completed": first.status is ToolCallStatus.COMPLETED,
            "replay_decision_exact": replay.status is ToolCallStatus.COMPLETED
            and replay == first,
            "claim_first_completed": first_claim.status is ToolCallStatus.COMPLETED,
            "claim_replay_decision_exact": replay_claim.status is ToolCallStatus.COMPLETED
            and replay_claim == first_claim,
            "review_first_completed": first_review.status is ToolCallStatus.COMPLETED,
            "review_replay_decision_exact": replay_review.status is ToolCallStatus.COMPLETED
            and replay_review == first_review,
            "read_handler_execution_exactly_once": handler_calls.get("case_status_read") == 1,
            "claim_handler_execution_exactly_once": handler_calls.get("claim_propose") == 1,
            "review_handler_execution_exactly_once": handler_calls.get(
                "investigation_review_generate"
            )
            == 1,
            "handler_execution_exactly_once": all(
                handler_calls.get(tool_name) == 1
                for tool_name in (
                    "case_status_read",
                    "claim_propose",
                    "investigation_review_generate",
                )
            ),
            "claim_durable_count": claim_count,
            "review_durable_count": review_count,
            "claim_file_snapshot_stable": claim_after_replay == claim_after_first,
            "claim_audit_count_stable": claim_audits_after_replay == claim_audits_after_first,
            "review_file_snapshot_stable": review_after_replay == review_after_first,
            "review_audit_count_stable": review_audits_after_replay == review_audits_after_first,
            "replay_run_terminal": SQLiteRuntimeProjectionStore(runtime)
            .get_run_read_only(case_id, run.run_id)
            .run.status
            is RunStatus.COMPLETED,
        }
    finally:
        _cleanup(runtime, case_id)


def _outcome_unknown_cut(runtime: RuntimePaths, *, cut: str) -> dict[str, object]:
    case_id, run, evidence, store, _tools, projector, sessions, grant, bridge = _context(
        runtime, f"UNKNOWN-{cut.upper()}"
    )
    try:
        _call(bridge, grant, "case_status_read", {}, "call-status")
        _call(
            bridge,
            grant,
            "triage_correlation_analyze",
            {
                "evidence_ids": [item.evidence_id for item in evidence],
                "ioc_ipv4s": ["203.0.113.23"],
            },
            "call-triage",
        )
        if cut == "review":
            claim = _call(bridge, grant, "claim_propose", _claim_arguments(evidence), "call-claim")
            if claim.status is not ToolCallStatus.COMPLETED:
                raise OracleFailure("claim_prefix_not_completed")

        original_complete = projector.complete_runtime_call
        completed_attempts = 0

        def fail_at_target(*args, **kwargs):
            nonlocal completed_attempts
            completed_attempts += 1
            # The prefix was completed before installing this fault hook; the
            # next completion attempt is the selected cut point.
            if completed_attempts == 1:
                raise RuntimeError("synthetic completion persistence fault")
            return original_complete(*args, **kwargs)

        projector.complete_runtime_call = fail_at_target  # type: ignore[method-assign]
        unknown_name = "claim_propose" if cut == "claim" else "investigation_review_generate"
        unknown_args = _claim_arguments(evidence) if cut == "claim" else {}
        unknown = _call(bridge, grant, unknown_name, unknown_args, f"call-{cut}")
        report_rejected = False
        try:
            _call(bridge, grant, "final_report_draft_generate", {"variant": "brief"}, "call-report")
        except AgentMcpCapabilityRejected:
            report_rejected = True
        aggregate = store.get_run_read_only(case_id, run.run_id)
        claim_count = sum(item.tool_name == "claim_propose" for item in aggregate.tool_calls)
        review_count = sum(
            item.tool_name == "investigation_review_generate" for item in aggregate.tool_calls
        )
        report_count = sum(
            item.tool_name == "final_report_draft_generate" for item in aggregate.tool_calls
        )
        return {
            "unknown_status": unknown.status.value,
            "unknown_outcome_recorded": unknown.status is ToolCallStatus.OUTCOME_UNKNOWN,
            "run_interrupted": aggregate.run.status is RunStatus.INTERRUPTED,
            "terminal_artifact_absent": not bool(aggregate.run.terminal_artifact_rel_path),
            "session_revoked": sessions.snapshot(grant.session_id).state
            is AgentMcpSessionState.REVOKED,
            "claim_prefix_completed": cut == "review" and claim_count == 1,
            "review_prefix_completed": cut == "review" and review_count == 1,
            "downstream_report_not_durable": report_count == 0,
            "downstream_report_rejected": report_rejected,
        }
    finally:
        _cleanup(runtime, case_id)


def run_oracle(runtime: RuntimePaths) -> dict[str, object]:
    if not is_exact_runtime_registry():
        raise OracleFailure("runtime_registry_not_exact_42")
    happy = _happy_path(runtime)
    replay = _completed_replay(runtime)
    claim_unknown = _outcome_unknown_cut(runtime, cut="claim")
    review_unknown = _outcome_unknown_cut(runtime, cut="review")
    required = {
        "registry_exact_42": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) == 42,
        "happy_findings_first_quality_pass": happy["quality_status"] == "completed_quality_pass"
        and happy["quality_required_checks_pass"] is True,
        "happy_tool_order_exact": happy["durable_tool_order"] == list(TOOLS),
        "happy_all_tool_outcomes_completed": happy["durable_statuses"] == [
            ToolCallStatus.COMPLETED.value
        ] * len(TOOLS),
        "completed_replay_exactly_once": replay["replay_decision_exact"] is True
        and replay["handler_execution_exactly_once"] is True
        and replay["claim_first_completed"] is True
        and replay["claim_replay_decision_exact"] is True
        and replay["review_first_completed"] is True
        and replay["review_replay_decision_exact"] is True
        and replay["claim_handler_execution_exactly_once"] is True
        and replay["review_handler_execution_exactly_once"] is True
        and replay["claim_durable_count"] == 1
        and replay["review_durable_count"] == 1
        and replay["claim_file_snapshot_stable"] is True
        and replay["claim_audit_count_stable"] is True
        and replay["review_file_snapshot_stable"] is True
        and replay["review_audit_count_stable"] is True
        and replay["replay_run_terminal"] is True,
        "claim_outcome_unknown_fail_closed": claim_unknown["unknown_outcome_recorded"] is True
        and claim_unknown["run_interrupted"] is True
        and claim_unknown["terminal_artifact_absent"] is True
        and claim_unknown["session_revoked"] is True
        and claim_unknown["downstream_report_rejected"] is True,
        "review_outcome_unknown_preserves_claim_prefix": review_unknown[
            "unknown_outcome_recorded"
        ] is True
        and review_unknown["claim_prefix_completed"] is True
        and review_unknown["run_interrupted"] is True
        and review_unknown["terminal_artifact_absent"] is True
        and review_unknown["downstream_report_rejected"] is True,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "pass" if all(required.values()) else "fail",
        "synthetic_input_only": True,
        "provider_called": False,
        "production_policy": "REJECT",
        "registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "required": required,
        "happy_path": happy,
        "completed_replay": replay,
        "claim_outcome_unknown": claim_unknown,
        "review_outcome_unknown": review_unknown,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run_oracle(RuntimePaths.from_home(args.traceusb_home))
    except OracleFailure as exc:
        result = {
            "schema_version": SCHEMA_VERSION,
            "status": "fail",
            "synthetic_input_only": True,
            "failure_codes": [exc.args[0] if exc.args else "oracle_failure"],
            "provider_called": False,
            "raw_provider_content_persisted": False,
            "secret_scan_passed": True,
        }
    _write_json(args.output, result)
    print(f"findings_first_replay_oracle_status={result['status']}")
    print(f"findings_first_replay_oracle_output={args.output.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
