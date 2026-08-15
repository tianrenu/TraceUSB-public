from __future__ import annotations

"""Provider-free Runtime projector/failure-code coherence fault matrix."""

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, AsyncIterator
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runtime import AgentMessageCompleted, RuntimeEvent, TurnStarted  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    RuntimeCallDecision,
    SideEffects,
    ToolCallStatus,
    ToolOutcome,
)
from app.services.cases import _remove_owned_case_directory, create_case_workspace  # noqa: E402
from app.services.codex_runtime_turn import CodexRuntimeTurnDriver  # noqa: E402
from app.services.investigation_store import (  # noqa: E402
    RunConflict,
    SQLiteRuntimeProjectionStore,
)
from app.services.investigation_tools import InvestigationToolRegistry  # noqa: E402
from app.services.runtime_event_projector import (  # noqa: E402
    RuntimeEventProjector,
    RuntimePendingCheckpointConflict,
)
from app.services.runtime_event_stream_diagnostics import (  # noqa: E402
    RuntimeEventStreamDiagnostics,
)
from app.services.runtime_failure_guidance import project_runtime_failure_guidance  # noqa: E402
from app.services.serial_read_batch_policy import SerialReadBatchPolicy  # noqa: E402


SCHEMA_VERSION = "traceusb.runtime_projector_failure_coherence_probe.v1"
THREAD_ID = "thread-projector-coherence"
TURN_ID = "turn-projector-coherence"
SERVER_FAILURE_CODE = "runtime_event_stream_failed"
_MESSAGE_ONE = "synthetic bounded message one"
_MESSAGE_TWO = "synthetic bounded message two"
_RAW_MARKERS = (
    "MiniMax_API_KEY",
    "DASHSCOPE_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "provider_payload",
    "provider_raw",
    "raw_content",
    "raw_output",
    "stderr",
    "stdout",
    "TRACEUSB_HOME",
)


class _SyntheticProcess:
    def __init__(self, events: list[RuntimeEvent]):
        self._events = list(events)

    async def events(self) -> AsyncIterator[RuntimeEvent]:
        for event in self._events:
            yield event


def _context(root: Path, label: str):
    runtime = RuntimePaths.from_home(root)
    case_id = f"CASE-20260815-PROJECTOR-{label}-{uuid4().hex[:8].upper()}"
    create_case_workspace(
        runtime,
        case_id,
        "Runtime projector coherence",
        "TraceUSB Synthetic Lab",
    )
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal="projector coherence matrix")
    )
    lease = store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="synthetic projector coherence",
    )
    projector.project(
        TurnStarted(thread_id=THREAD_ID, turn_id=TURN_ID, status="inProgress")
    )
    return runtime, case_id, run.run_id, store, tools, lease, projector


def _cleanup(runtime: RuntimePaths, case_id: str) -> bool:
    try:
        case_dir = runtime.case_dir(case_id)
        if case_dir.exists():
            _remove_owned_case_directory(runtime, case_id, case_dir)
        return not case_dir.exists()
    except (OSError, RuntimeError, ValueError):
        return False


def _pending_path(runtime: RuntimePaths, case_id: str, run_id: str) -> Path:
    return (
        runtime.case_dir(case_id)
        / "ai"
        / "runtime"
        / "pending"
        / f"AGTURN-{run_id}.json"
    )


def _agent_message(item_id: str, text: str, *, completed_at_ms: int = 10):
    return AgentMessageCompleted(
        thread_id=THREAD_ID,
        turn_id=TURN_ID,
        item_id=item_id,
        text=text,
        completed_at_ms=completed_at_ms,
    )


def _same_millisecond_matrix(root: Path) -> dict[str, Any]:
    runtime, case_id, run_id, _store, _tools, _lease, projector = _context(
        root, "DISTINCT"
    )
    distinct_advanced = False
    distinct_conflict = False
    distinct_cleanup = False
    try:
        projector.project(_agent_message("message-one", _MESSAGE_ONE))
        before = _pending_path(runtime, case_id, run_id).read_bytes()
        try:
            projector.project(_agent_message("message-two", _MESSAGE_TWO))
        except RuntimePendingCheckpointConflict:
            distinct_conflict = True
        pending = _pending_path(runtime, case_id, run_id)
        if pending.is_file():
            payload = json.loads(pending.read_text(encoding="utf-8"))
            distinct_advanced = (
                payload.get("assistant_message") == _MESSAGE_TWO
                and pending.read_bytes() != before
            )
    finally:
        distinct_cleanup = _cleanup(runtime, case_id)

    runtime, case_id, run_id, _store, _tools, _lease, projector = _context(
        root, "MUTATION"
    )
    same_item_rejected = False
    original_preserved = False
    mutation_cleanup = False
    try:
        projector.project(_agent_message("message-same", _MESSAGE_ONE))
        pending = _pending_path(runtime, case_id, run_id)
        before = pending.read_bytes()
        try:
            projector.project(_agent_message("message-same", _MESSAGE_TWO))
        except RuntimePendingCheckpointConflict:
            same_item_rejected = True
        original_preserved = pending.read_bytes() == before
    finally:
        mutation_cleanup = _cleanup(runtime, case_id)

    passed = (
        distinct_advanced
        and not distinct_conflict
        and same_item_rejected
        and original_preserved
        and distinct_cleanup
        and mutation_cleanup
    )
    return {
        "scenario": "same_millisecond_checkpoint",
        "status": "pass" if passed else "fail",
        "distinct_item_advanced": distinct_advanced,
        "distinct_item_conflict_observed": distinct_conflict,
        "same_item_mutation_rejected": same_item_rejected,
        "same_item_original_checkpoint_preserved": original_preserved,
        "case_cleanup": distinct_cleanup and mutation_cleanup,
    }


def _ensure_call(
    projector: RuntimeEventProjector,
    *,
    runtime_call_id: str,
    tool_name: str,
    arguments: dict[str, Any],
):
    return projector.ensure_runtime_call(
        runtime_thread_id=THREAD_ID,
        runtime_turn_id=TURN_ID,
        runtime_call_id=runtime_call_id,
        tool_name=tool_name,
        arguments=arguments,
    )


def _complete_call(
    projector: RuntimeEventProjector,
    *,
    runtime_call_id: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> None:
    claim = _ensure_call(
        projector,
        runtime_call_id=runtime_call_id,
        tool_name=tool_name,
        arguments=arguments,
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="synthetic completed outcome",
            side_effects=SideEffects(),
        ),
    )


def _complete_unknown_claim(projector: RuntimeEventProjector):
    arguments = {
        "text": "Synthetic advisory claim",
        "requested_classification": "advisory",
        "evidence_ids": [],
        "source_tool_call_ids": ["synthetic-source-call"],
    }
    claim = _ensure_call(
        projector,
        runtime_call_id="call-claim-unknown",
        tool_name="claim_propose",
        arguments=arguments,
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    outcome = projector.complete_runtime_call(
        claim.tool_call_id,
        ToolOutcome(
            status=ToolCallStatus.OUTCOME_UNKNOWN,
            summary="synthetic outcome remains unknown",
            error_code="tool_outcome_unknown",
            side_effects=SideEffects(
                writes_case_db=True,
                writes_files=True,
                writes_audit=True,
            ),
        ),
    )
    return arguments, claim, outcome


async def _project_tail_message(projector: RuntimeEventProjector):
    diagnostics = RuntimeEventStreamDiagnostics()
    terminal = asyncio.get_running_loop().create_future()
    await CodexRuntimeTurnDriver._project_events(
        _SyntheticProcess(
            [_agent_message("message-after-unknown", _MESSAGE_TWO, completed_at_ms=11)]
        ),
        projector,
        terminal,
        runtime_event_diagnostics=diagnostics,
    )
    projector_exception_observed = False
    if terminal.done() and not terminal.cancelled():
        projector_exception_observed = terminal.exception() is not None
    return diagnostics.snapshot(), projector_exception_observed


def _outcome_hash(outcome: ToolOutcome) -> str:
    return hashlib.sha256(
        json.dumps(
            outcome.model_dump(mode="json"),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def _outcome_unknown_coherence_matrix(root: Path) -> dict[str, Any]:
    runtime, case_id, run_id, store, tools, lease, projector = _context(
        root, "UNKNOWN"
    )
    cleanup = False
    try:
        _complete_call(
            projector,
            runtime_call_id="call-read-one",
            tool_name="case_status_read",
            arguments={},
        )
        _complete_call(
            projector,
            runtime_call_id="call-read-two",
            tool_name="case_status_read",
            arguments={},
        )
        claim_arguments, claim, unknown_outcome = _complete_unknown_claim(projector)
        before = store.get_run_read_only(case_id, run_id)
        before_outcome_hash = _outcome_hash(unknown_outcome)
        diagnostics, projector_exception_observed = asyncio.run(
            _project_tail_message(projector)
        )
        refined = projector.interrupt_runtime_run(
            error_code=SERVER_FAILURE_CODE,
            error_detail="Runtime event stream failed before a durable terminal state.",
        )
        after = store.get_run_read_only(case_id, run_id)
        guidance = project_runtime_failure_guidance(after)

        fresh_lease = store.acquire_runtime_owner(
            case_id,
            run_id,
            str(uuid4()),
            owner_observed_pid=4243,
        )
        recovered = RuntimeEventProjector(
            runtime,
            store,
            tools,
            case_id=case_id,
            run_id=run_id,
            owner_instance_id=fresh_lease.owner_instance_id,
            owner_generation=fresh_lease.owner_generation,
            user_message="",
        )
        replay_claim = _ensure_call(
            recovered,
            runtime_call_id="call-claim-unknown",
            tool_name="claim_propose",
            arguments=claim_arguments,
        )
        final = store.get_run_read_only(case_id, run_id)
        replay_outcome_hash = (
            _outcome_hash(replay_claim.outcome)
            if replay_claim.outcome is not None
            else ""
        )

        snapshot_code = diagnostics.get("server_failure_code")
        durable_code = after.run.error_code
        guidance_code = guidance.get("code") if isinstance(guidance, dict) else None
        no_replay = (
            replay_claim.decision is RuntimeCallDecision.UNRESOLVED
            and replay_claim.outcome is not None
            and replay_claim.outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
            and len(final.tool_calls) == len(before.tool_calls) == 3
            and replay_outcome_hash == before_outcome_hash
            and not final.run.terminal_artifact_rel_path
            and not final.run.terminal_artifact_sha256
            and not final.run.terminal_audit_id
        )
        coherence = (
            snapshot_code
            == durable_code
            == guidance_code
            == SERVER_FAILURE_CODE
        )
        passed = (
            projector_exception_observed
            and diagnostics.get("closure_reason") == "projector_error"
            and diagnostics.get("projector_accepted_counts", {}).get(
                "agent_message_completed"
            )
            == 0
            and before.run.error_code == ""
            and refined.error_code == SERVER_FAILURE_CODE
            and after.tool_calls[-1].status is ToolCallStatus.OUTCOME_UNKNOWN
            and no_replay
            and coherence
        )
        result = {
            "scenario": "projector_failure_after_outcome_unknown",
            "status": "pass" if passed else "fail",
            "projector_exception_observed": projector_exception_observed,
            "runtime_closure_reason": diagnostics.get("closure_reason"),
            "runtime_server_failure_code": snapshot_code,
            "durable_run_code_before_refinement": (
                "empty" if before.run.error_code == "" else "non_empty"
            ),
            "durable_run_code_after_refinement": durable_code or "empty",
            "failure_guidance_code": guidance_code or "unavailable",
            "failure_code_coherent": coherence,
            "durable_tool_call_count": len(after.tool_calls),
            "durable_completed_count": sum(
                item.status is ToolCallStatus.COMPLETED for item in after.tool_calls
            ),
            "durable_outcome_unknown_count": sum(
                item.status is ToolCallStatus.OUTCOME_UNKNOWN
                for item in after.tool_calls
            ),
            "outcome_unknown_no_replay": no_replay,
            "fresh_owner_generation_advanced": (
                fresh_lease.owner_generation > lease.owner_generation
            ),
            "automatic_retry": False,
            "terminal_artifact_absent": not bool(final.run.terminal_artifact_rel_path),
        }
    finally:
        cleanup = _cleanup(runtime, case_id)
    result["case_cleanup"] = cleanup
    if not cleanup:
        result["status"] = "fail"
    return result


def _stale_owner_matrix(root: Path) -> dict[str, Any]:
    runtime, case_id, run_id, store, _tools, lease, projector = _context(
        root, "STALE"
    )
    cleanup = False
    try:
        _arguments, _claim, _outcome = _complete_unknown_claim(projector)
        before = store.get_run_read_only(case_id, run_id)
        stale_rejected = False
        try:
            store.interrupt_runtime_run(
                case_id,
                run_id,
                str(uuid4()),
                lease.owner_generation - 1,
                error_code=SERVER_FAILURE_CODE,
                error_detail="bounded stale-owner probe",
            )
        except RunConflict:
            stale_rejected = True
        after = store.get_run_read_only(case_id, run_id)
        unchanged = (
            before.run.error_code == after.run.error_code == ""
            and before.run.error_detail == after.run.error_detail == ""
            and [item.model_dump(mode="json") for item in before.tool_calls]
            == [item.model_dump(mode="json") for item in after.tool_calls]
        )
        result = {
            "scenario": "stale_owner_failure_refinement",
            "status": "pass" if stale_rejected and unchanged else "fail",
            "stale_owner_rejected": stale_rejected,
            "durable_state_unchanged": unchanged,
        }
    finally:
        cleanup = _cleanup(runtime, case_id)
    result["case_cleanup"] = cleanup
    if not cleanup:
        result["status"] = "fail"
    return result


def build_probe() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="traceusb-projector-coherence-") as raw:
        root = Path(raw)
        same_ms = _same_millisecond_matrix(root)
        coherence = _outcome_unknown_coherence_matrix(root)
        stale = _stale_owner_matrix(root)
    scenarios = [same_ms, coherence, stale]
    result = {
        "schema_version": SCHEMA_VERSION,
        "status": (
            "pass"
            if all(item.get("status") == "pass" for item in scenarios)
            else "fail"
        ),
        "synthetic_input_only": True,
        "provider_called": False,
        "executes_commands": False,
        "automatic_retry": False,
        "production_enablement": False,
        "production_policy": SerialReadBatchPolicy.REJECT.value.upper(),
        "runtime_registry_tool_count": 42,
        "scenarios": scenarios,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "source_package_parity": "pending",
        "live_root_cause": "undetermined_from_bounded_v1",
    }
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    result["secret_scan_passed"] = not any(
        marker.lower() in serialized.lower() for marker in _RAW_MARKERS
    )
    if not result["secret_scan_passed"]:
        result["status"] = "fail"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=(
            ROOT
            / "build"
            / "live-validation"
            / "20260815-runtime-projector-failure-coherence-v1"
            / "probe.json"
        ),
    )
    args = parser.parse_args()
    result = build_probe()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(f".{args.output.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, args.output)
    print(f"runtime_projector_failure_coherence_status={result['status']}")
    print(f"runtime_projector_failure_coherence_output={args.output.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
