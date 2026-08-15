from __future__ import annotations

"""Explicit, synthetic-only live MiniMax Findings-first quality Gate."""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.application.agent_runs import AgentRunApplicationService  # noqa: E402
from app.core.config import (  # noqa: E402
    MINIMAX_MODEL,
    get_minimax_api_key,
    get_minimax_api_key_values,
)
from app.core.io_paths import io_path  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER  # noqa: E402
from app.domain.investigation_runs import RunStatus  # noqa: E402
from app.services.agent_quality_gate import (  # noqa: E402
    evaluate_agent_quality_gate,
    is_exact_runtime_registry,
)
from app.services.cases import (  # noqa: E402
    _remove_owned_case_directory,
    create_case_workspace,
)
from app.services.evidence import import_file_as_evidence  # noqa: E402
from app.services.agent_runtime_composition import AgentRuntimeExecution  # noqa: E402
from app.services.agent_runtime_config import (  # noqa: E402
    resolve_agent_runtime_component,
)
from app.services.minimax_single_tool_turn_policy import (  # noqa: E402
    MiniMaxSingleToolTurnPolicy,
)
from app.services.minimax_gateway_diagnostics import (  # noqa: E402
    MiniMaxGatewayDiagnostics,
)
from app.services.runtime_event_stream_diagnostics import (  # noqa: E402
    MAX_EVENTS as MAX_RUNTIME_DIAGNOSTIC_EVENTS,
    MAX_MCP_OBSERVATIONS as MAX_RUNTIME_MCP_OBSERVATIONS,
    MCP_STAGE_KINDS,
    RUNTIME_EVENT_KINDS,
    RuntimeEventStreamDiagnostics,
)
from app.services.runtime_conversation_context import RuntimeConversationContext  # noqa: E402
from app.services.serial_read_batch_policy import SerialReadBatchPolicy  # noqa: E402
from app.services.codex_runtime_turn import (  # noqa: E402
    CodexRuntimeTurnDriver,
    RuntimeTurnBudget,
)
from app.services.investigation_store import (  # noqa: E402
    SQLiteRuntimeProjectionStore,
)
from app.services.runtime_failure_guidance import (  # noqa: E402
    UNKNOWN_RUNTIME_FAILURE_CODE,
    project_runtime_failure_guidance,
)


TEST_PROVIDER_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
SCENARIOS = {
    "independent_security_finding": {
        "directory": ROOT / "samples" / "scenarios" / "multi-hop-trace-001",
        "files": (
            ("07_windows_netstat.csv", "windows_netstat"),
            ("08_windows_processes.csv", "windows_processes"),
        ),
        "goal": (
            "这是授权的 TraceUSB synthetic 调查。请调查当前 Case 中已导入的 "
            "Windows netstat 与 process Evidence，判断目标 IOC 203.0.113.23 "
            "是否对应一个当前 Evidence 支持的独立安全发现。请自主选择适当的 "
            "TraceUSB 工具并保留 Evidence-backed 结论，生成 Investigation Review "
            "和 brief Final Report。独立安全发现不能升级为恶意性、感染或事件归因，"
            "不要执行 Windows 命令。"
        ),
    },
    "bounded_zero_hit": {
        "directory": ROOT / "samples" / "scenarios" / "human-ai-field-ir-001",
        "files": (
            ("04_short_window_observation.json", "short_window_observation"),
            ("10_short_window_netstat.csv", "windows_netstat"),
            ("11_short_window_processes.csv", "windows_process"),
        ),
        "goal": (
            "这是授权的 TraceUSB synthetic 调查。请调查当前 Case 中已导入的短时 "
            "观察、Windows netstat 与 process Evidence，判断目标 203.0.113.77:443 "
            "是否在这个明确的观察窗口内出现。若未出现，必须保留 bounded "
            "negative observation，写清时间范围、数据来源、目标、方法、采集位置和局限，"
            "不能声称历史不存在、主机安全或排除事件归因。请自主选择适当工具并生成 "
            "Investigation Review 和 brief Final Report，不要执行 Windows 命令。"
        ),
    },
}


class LiveQualityProbeError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _cleanup_case_workspace(runtime: RuntimePaths, case_id: str) -> bool:
    """Remove one probe-owned Case through the long-path-aware Case guard."""

    case_dir = runtime.case_dir(case_id)
    try:
        if io_path(case_dir).exists():
            _remove_owned_case_directory(runtime, case_id, case_dir)
        return not io_path(case_dir).exists()
    except (OSError, RuntimeError, ValueError):
        return False


_PROVIDER_UNAVAILABLE_CODES = frozenset(
    {
        "provider_timeout",
        "provider_transport_error",
    }
)

_CANDIDATE_ORDINAL = 1
_DURABLE_TOOL_STATUSES = frozenset(
    {
        "planned",
        "validated",
        "running",
        "completed",
        "blocked",
        "failed",
        "timed_out",
        "cancelled",
        "outcome_unknown",
    }
)


def _classify_terminal_runtime_failure(aggregate: object) -> tuple[str, list[str]] | None:
    """Classify a non-quality terminal Run without consuming raw provider text.

    ``completed_quality_fail`` is reserved for a completed Runtime whose
    durable authorities fail the Findings-first checks.  An interrupted or
    failed Runtime is an infrastructure/transport result, even when the
    provider had already completed one or more read ToolCalls.  A provider
    timeout/transport error is only called ``provider_unavailable`` when no
    ToolCall was durably observed; after a ToolCall the source of the partial
    failure is not safe to collapse to provider availability.
    """

    run = getattr(aggregate, "run", None)
    if run is None:
        return "transport_failed", ["runtime_aggregate_unavailable"]
    status = getattr(run, "status", None)
    status_value = getattr(status, "value", status)
    raw_error_code = getattr(run, "error_code", "")
    error_code = raw_error_code if isinstance(raw_error_code, str) else ""
    tool_calls = getattr(aggregate, "tool_calls", ())
    tool_call_count = len(tool_calls) if hasattr(tool_calls, "__len__") else 0

    # Reaching the Runtime's bounded planning/step terminal is still a model
    # quality result.  Let the evaluator report the missing Findings-first
    # authorities instead of mislabelling it as provider transport failure.
    if status_value in {
        RunStatus.COMPLETED.value,
        RunStatus.MAX_STEPS_REACHED.value,
        RunStatus.PLANNING_FAILED.value,
    }:
        return None
    if error_code in _PROVIDER_UNAVAILABLE_CODES and tool_call_count == 0:
        return "provider_unavailable", [error_code]
    if error_code in _PROVIDER_UNAVAILABLE_CODES:
        # These two server-owned provider transport codes are an explicit
        # bounded allowlist.  They remain useful after a durable ToolCall,
        # while all other raw/legacy codes use the closed projector below.
        return "transport_failed", [error_code]
    # Reuse the production closed projector for every non-provider failure.
    # The raw/legacy error code must never become a probe artifact field.
    guidance = project_runtime_failure_guidance(aggregate)
    safe_code = (
        guidance.get("code")
        if isinstance(guidance, dict)
        else UNKNOWN_RUNTIME_FAILURE_CODE
    )
    return "transport_failed", [safe_code]


def _runtime_failure_payload(
    *,
    scenario_id: str,
    case_id: str,
    run_id: str,
    runtime_status: str,
    classification: tuple[str, list[str]],
    aggregate: object | None = None,
    tool_call_counts_authority: str = "pre_acceptance",
) -> dict:
    status, failure_codes = classification
    guidance = project_runtime_failure_guidance(aggregate) if aggregate is not None else None
    if guidance is None:
        counts = _aggregate_tool_call_counts(aggregate) if aggregate is not None else (0, 0, 0, 0)
        if tool_call_counts_authority in {"unavailable", "invalid"}:
            counts = (None, None, None, None)
        guidance = {
            "schema_version": "traceusb.agent_run_failure_guidance.v1",
            "code": UNKNOWN_RUNTIME_FAILURE_CODE,
            "category": "unknown_runtime_failure",
            "phase": "unknown",
            "diagnostic_reason": "unknown_runtime_failure_boundary",
            "durable_tool_call_count": counts[0],
            "completed_tool_call_count": counts[1],
            "outcome_unknown_tool_call_count": counts[2],
            "failed_tool_call_count": counts[3],
            "operator_next_action": "review_runtime_status",
            "automatic_retry": False,
            "advisory": True,
            "confirmed_fact": False,
            "raw_error_detail_exposed": False,
            "raw_error_detail_included": False,
        }
    else:
        guidance = dict(guidance)
    guidance["tool_call_counts_authority"] = tool_call_counts_authority
    return {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": status,
        "scenario_id": scenario_id,
        "case_id": case_id,
        "run_id": run_id,
        "model": MINIMAX_MODEL,
        "synthetic_input_only": True,
        "runtime_status": runtime_status,
        "failure_codes": failure_codes[:4],
        "tool_call_counts_authority": tool_call_counts_authority,
        "failure_guidance": guidance,
        "automatic_retry": False,
        "semantic_evaluator_entered": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }


def _probe_failure_payload(
    *,
    scenario_id: str,
    status: str,
    failure_code: str,
    case_id: str | None = None,
    run_id: str | None = None,
    runtime_status: str = "not_started",
    tool_call_counts_authority: str = "pre_acceptance",
) -> dict:
    """Build a bounded harness failure without copying exception text."""

    payload = _runtime_failure_payload(
        scenario_id=scenario_id,
        case_id=case_id or "",
        run_id=run_id or "",
        runtime_status=runtime_status,
        classification=(status, [failure_code]),
        tool_call_counts_authority=tool_call_counts_authority,
    )
    payload["probe_failure"] = True
    return payload


def _aggregate_tool_call_counts(aggregate: object) -> tuple[int, int, int, int]:
    """Count only bounded durable ToolCall status values; never copy raw fields."""

    calls = getattr(aggregate, "tool_calls", ())
    if not isinstance(calls, (list, tuple)):
        calls = ()
    statuses = [
        getattr(getattr(call, "status", None), "value", getattr(call, "status", ""))
        for call in calls
    ]
    durable = min(len(statuses), 10)
    completed = min(sum(item == "completed" for item in statuses), 10)
    unknown = min(sum(item == "outcome_unknown" for item in statuses), 10)
    failed = min(
        sum(item in {"failed", "timed_out", "cancelled", "blocked"} for item in statuses),
        10,
    )
    return durable, completed, unknown, failed


def _durable_tool_sequence(aggregate: object | None) -> list[dict[str, object]]:
    """Project only exact Registry/status durable ToolCall metadata.

    A probe artifact must never persist a synthetic ``unknown_tool`` placeholder
    while claiming durable aggregate authority.  Any malformed aggregate is a
    closed failure for the caller to project, not a value to sanitize.
    """

    if aggregate is None:
        return []
    calls = getattr(aggregate, "tool_calls", None)
    if not isinstance(calls, (list, tuple)):
        raise LiveQualityProbeError("durable_tool_projection_invalid")
    if len(calls) > 10:
        raise LiveQualityProbeError("durable_tool_projection_overflow")
    allowed = set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
    sequence: list[dict[str, object]] = []
    for ordinal, call in enumerate(calls, start=1):
        raw_name = getattr(call, "tool_name", "")
        raw_status = getattr(call, "status", "")
        if not isinstance(raw_name, str) or raw_name not in allowed:
            raise LiveQualityProbeError("durable_tool_projection_invalid")
        status = getattr(raw_status, "value", raw_status)
        if not isinstance(status, str) or status not in _DURABLE_TOOL_STATUSES:
            raise LiveQualityProbeError("durable_tool_projection_invalid")
        sequence.append({"ordinal": ordinal, "tool_name": raw_name, "status": status})
    return sequence


def _diagnostics_snapshot(diagnostics: MiniMaxGatewayDiagnostics) -> dict[str, object]:
    try:
        return diagnostics.snapshot()
    except Exception:  # noqa: BLE001 - bounded probe artifact
        return {
            "schema_version": "traceusb.minimax_gateway_diagnostics.v1",
            "candidate_ordinal": _CANDIDATE_ORDINAL,
            "observer_enabled": True,
            "observer_failed": True,
            "overflow": True,
            "closure_complete": False,
            "request_observations": [],
        }


def _diagnostics_snapshot_is_valid(snapshot: dict[str, object]) -> bool:
    """Validate only the closed diagnostics contract, never provider content."""

    if snapshot.get("observer_enabled") is not True:
        return False
    if snapshot.get("observer_failed") is not False:
        return False
    if snapshot.get("overflow") is not False:
        return False
    if snapshot.get("closure_complete") is not True:
        return False
    if snapshot.get("candidate_ordinal") != _CANDIDATE_ORDINAL:
        return False
    observations = snapshot.get("request_observations")
    if not isinstance(observations, list) or len(observations) > 11:
        return False
    allowed_codes = {
        "completed",
        "invalid_provider_stream",
        "provider_timeout",
        "provider_transport_error",
        "cancelled",
        "gateway_error",
        "unknown",
    }
    for ordinal, observation in enumerate(observations, start=1):
        if not isinstance(observation, dict):
            return False
        if observation.get("ordinal") != ordinal:
            return False
        if observation.get("result_code") not in allowed_codes:
            return False
        for field, maximum in (
            ("provider_event_count", 4096),
            ("translated_tool_call_count", 10),
        ):
            value = observation.get(field)
            if type(value) is not int or not 0 <= value <= maximum:
                return False
        if type(observation.get("response_started")) is not bool:
            return False
    return True


_RUNTIME_DIAGNOSTIC_KEYS = frozenset(
    {
        "schema_version",
        "candidate_ordinal",
        "observer_enabled",
        "observer_failed",
        "overflow",
        "invalid",
        "closure_complete",
        "valid",
        "events",
        "event_counts",
        "projector_accepted_counts",
        "mcp_stage_counts",
        "terminal_observed",
        "closure_reason",
        "server_failure_code",
    }
)
_RUNTIME_DIAGNOSTICS_SCHEMA = "traceusb.runtime_event_stream_diagnostics.v1"
_RUNTIME_CLOSURE_CODES = {
    "turn_terminal": {None, "runtime_turn_interrupted"},
    "protocol_error": {"runtime_protocol_failure"},
    "process_exit": {"runtime_process_exited"},
    "stream_eof": {"runtime_event_stream_failed"},
    "projector_error": {"runtime_event_stream_failed"},
}


def _empty_runtime_event_diagnostics(*, observer_enabled: bool) -> dict[str, object]:
    """Return a canonical not-started snapshot without inventing a closure."""

    return {
        "schema_version": _RUNTIME_DIAGNOSTICS_SCHEMA,
        "candidate_ordinal": _CANDIDATE_ORDINAL,
        "observer_enabled": observer_enabled,
        "observer_failed": False,
        "overflow": False,
        "invalid": False,
        "closure_complete": False,
        "valid": False,
        "events": [],
        "event_counts": {kind: 0 for kind in sorted(RUNTIME_EVENT_KINDS)},
        "projector_accepted_counts": {
            kind: 0 for kind in sorted(RUNTIME_EVENT_KINDS)
        },
        "mcp_stage_counts": {stage: 0 for stage in sorted(MCP_STAGE_KINDS)},
        "terminal_observed": False,
        "closure_reason": None,
        "server_failure_code": None,
    }


def _runtime_diagnostics_snapshot(
    diagnostics: RuntimeEventStreamDiagnostics,
) -> dict[str, object]:
    try:
        return diagnostics.snapshot()
    except Exception:  # noqa: BLE001 - bounded probe artifact
        failed = _empty_runtime_event_diagnostics(observer_enabled=True)
        failed["observer_failed"] = True
        failed["overflow"] = True
        return failed


def _runtime_diagnostics_shape(
    snapshot: dict[str, object],
) -> tuple[
    list[dict[str, object]],
    dict[str, int],
    dict[str, int],
    dict[str, int],
] | None:
    """Validate exact bounded structure and return normalized primitive views."""

    if set(snapshot) != _RUNTIME_DIAGNOSTIC_KEYS:
        return None
    if snapshot.get("schema_version") != _RUNTIME_DIAGNOSTICS_SCHEMA:
        return None
    if snapshot.get("candidate_ordinal") != _CANDIDATE_ORDINAL:
        return None
    for key in (
        "observer_enabled",
        "observer_failed",
        "overflow",
        "invalid",
        "closure_complete",
        "valid",
        "terminal_observed",
    ):
        if type(snapshot.get(key)) is not bool:
            return None

    events = snapshot.get("events")
    event_counts = snapshot.get("event_counts")
    accepted_counts = snapshot.get("projector_accepted_counts")
    mcp_counts = snapshot.get("mcp_stage_counts")
    if not isinstance(events, list) or len(events) > MAX_RUNTIME_DIAGNOSTIC_EVENTS:
        return None
    expected_event_keys = set(RUNTIME_EVENT_KINDS)
    expected_mcp_keys = set(MCP_STAGE_KINDS)
    if not isinstance(event_counts, dict) or set(event_counts) != expected_event_keys:
        return None
    if not isinstance(accepted_counts, dict) or set(accepted_counts) != expected_event_keys:
        return None
    if not isinstance(mcp_counts, dict) or set(mcp_counts) != expected_mcp_keys:
        return None
    if not all(type(value) is int and value >= 0 for value in event_counts.values()):
        return None
    if not all(type(value) is int and value >= 0 for value in accepted_counts.values()):
        return None
    if not all(type(value) is int and value >= 0 for value in mcp_counts.values()):
        return None
    if sum(mcp_counts.values()) > MAX_RUNTIME_MCP_OBSERVATIONS:
        return None

    observed_counts = {kind: 0 for kind in sorted(RUNTIME_EVENT_KINDS)}
    normalized_events: list[dict[str, object]] = []
    for ordinal, item in enumerate(events, start=1):
        if not isinstance(item, dict) or set(item) != {"ordinal", "kind"}:
            return None
        if item.get("ordinal") != ordinal or item.get("kind") not in RUNTIME_EVENT_KINDS:
            return None
        kind = str(item["kind"])
        observed_counts[kind] += 1
        normalized_events.append({"ordinal": ordinal, "kind": kind})
    if event_counts != observed_counts:
        return None
    if any(accepted_counts[kind] > event_counts[kind] for kind in expected_event_keys):
        return None
    return normalized_events, event_counts, accepted_counts, mcp_counts


def _runtime_diagnostics_is_pristine(snapshot: dict[str, object]) -> bool:
    shaped = _runtime_diagnostics_shape(snapshot)
    if shaped is None:
        return False
    events, event_counts, accepted_counts, mcp_counts = shaped
    return (
        snapshot.get("observer_failed") is False
        and snapshot.get("overflow") is False
        and snapshot.get("invalid") is False
        and snapshot.get("closure_complete") is False
        and snapshot.get("valid") is False
        and not events
        and not any(event_counts.values())
        and not any(accepted_counts.values())
        and not any(mcp_counts.values())
        and snapshot.get("terminal_observed") is False
        and snapshot.get("closure_reason") is None
        and snapshot.get("server_failure_code") is None
    )


def _runtime_diagnostics_is_closed_valid(snapshot: dict[str, object]) -> bool:
    shaped = _runtime_diagnostics_shape(snapshot)
    if shaped is None:
        return False
    _events, event_counts, _accepted_counts, _mcp_counts = shaped
    closure = snapshot.get("closure_reason")
    failure_code = snapshot.get("server_failure_code")
    if closure not in _RUNTIME_CLOSURE_CODES:
        return False
    if failure_code not in _RUNTIME_CLOSURE_CODES[str(closure)]:
        return False
    terminal_expected = closure in {"turn_terminal", "protocol_error", "process_exit"}
    if snapshot.get("terminal_observed") is not terminal_expected:
        return False
    required_event = {
        "turn_terminal": "turn_completed",
        "protocol_error": "protocol_error",
        "process_exit": "process_exited",
    }.get(str(closure))
    return (
        snapshot.get("observer_enabled") is True
        and snapshot.get("observer_failed") is False
        and snapshot.get("overflow") is False
        and snapshot.get("invalid") is False
        and snapshot.get("closure_complete") is True
        and snapshot.get("valid") is True
        and (required_event is None or event_counts[required_event] >= 1)
    )


def _runtime_diagnostics_observation(
    diagnostics: RuntimeEventStreamDiagnostics,
    *,
    run_accepted: bool,
) -> tuple[str, dict[str, object], bool]:
    """Project the collector without turning not-started into a fake EOF."""

    snapshot = _runtime_diagnostics_snapshot(diagnostics)
    if run_accepted:
        valid = _runtime_diagnostics_is_closed_valid(snapshot)
        return ("closed" if valid else "invalid"), snapshot, valid
    valid = _runtime_diagnostics_is_pristine(snapshot)
    return ("not_started" if valid else "invalid"), snapshot, valid


def _best_effort_read_aggregate(
    runtime: RuntimePaths,
    *,
    case_id: str,
    run_id: str,
) -> object | None:
    """Reload durable Run state without turning a read failure into raw output."""

    if not run_id:
        return None
    try:
        return SQLiteRuntimeProjectionStore(runtime).get_run_read_only(case_id, run_id)
    except Exception:  # noqa: BLE001 - bounded recovery probe
        return None


def _planning_diagnostic(aggregate: object) -> dict[str, object]:
    """Return the production failure-guidance projection in probe shape."""

    guidance = project_runtime_failure_guidance(aggregate)
    if guidance is None:
        return {
            "code": "unknown_runtime_failure",
            "reason": "unknown_runtime_failure_boundary",
            "phase": "unknown",
            "durable_tool_call_count": 0,
            "raw_error_detail_exposed": False,
            "raw_error_detail_included": False,
        }
    return {
        "code": guidance["code"],
        "reason": guidance["diagnostic_reason"],
        "phase": guidance["phase"],
        "durable_tool_call_count": guidance["durable_tool_call_count"],
        "raw_error_detail_exposed": guidance["raw_error_detail_exposed"],
        "raw_error_detail_included": guidance["raw_error_detail_included"],
    }


def _new_case_id(scenario_id: str) -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    suffix = uuid4().hex[:10]
    return f"CASE-{date}-LIVE-QUALITY-{scenario_id[:8].upper()}-{suffix}"


async def _run_scenario(
    runtime: RuntimePaths,
    *,
    scenario_id: str,
    soft_seconds: float = 360.0,
    hard_seconds: float = 480.0,
    serial_read_batch_candidate: bool = False,
    single_tool_turn_candidate: bool = False,
) -> dict:
    spec = SCENARIOS[scenario_id]
    case_id = _new_case_id(scenario_id)
    diagnostics = MiniMaxGatewayDiagnostics(candidate_ordinal=_CANDIDATE_ORDINAL)
    runtime_diagnostics = RuntimeEventStreamDiagnostics(
        candidate_ordinal=_CANDIDATE_ORDINAL
    )
    sources: list[tuple[Path, str, int]] = []

    budget = RuntimeTurnBudget(
        soft_stop_seconds=float(soft_seconds),
        hard_ceiling_seconds=float(hard_seconds),
    )
    service_kwargs = {
        "driver_factory": lambda execution: CodexRuntimeTurnDriver(
            execution,
            budget=budget,
        )
    }
    serial_policy = (
        SerialReadBatchPolicy.SERIAL_READ_BATCH_V1
        if serial_read_batch_candidate
        else SerialReadBatchPolicy.REJECT
    )
    single_tool_policy = (
        MiniMaxSingleToolTurnPolicy.NATIVE_DISABLE_PARALLEL_V1
        if single_tool_turn_candidate
        else MiniMaxSingleToolTurnPolicy.REJECT
    )

    def probe_execution_factory(
        runtime_paths: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        bootstrap_refs: dict[str, object] | None = None,
        conversation_context: RuntimeConversationContext | None = None,
    ) -> AgentRuntimeExecution:
        return AgentRuntimeExecution(
            runtime_paths,
            case_id=case_id,
            user_message=user_message,
            bootstrap_refs=bootstrap_refs,
            conversation_context=conversation_context,
            serial_read_batch_policy=serial_policy,
            single_tool_turn_policy=single_tool_policy,
            gateway_diagnostics=diagnostics,
            runtime_event_diagnostics=runtime_diagnostics,
        )

    # The observer is injected only into this probe-owned execution factory;
    # production composition keeps the default ``None`` observer.
    service_kwargs["execution_factory"] = probe_execution_factory
    case_owned = False
    started = time.monotonic()
    result: dict | None = None
    service: AgentRunApplicationService | None = None
    run_id = ""
    run_accepted = False
    aggregate: object | None = None
    try:
        for sequence, (filename, source_type) in enumerate(spec["files"], start=1):
            source = spec["directory"] / filename
            if not source.is_file():
                raise LiveQualityProbeError("synthetic_fixture_missing")
            sources.append((source, source_type, sequence))
        service = AgentRunApplicationService(**service_kwargs)
        # Mark the generated Case as probe-owned before creation so a partial
        # filesystem setup is still cleaned up in the finally block.
        case_owned = True
        create_case_workspace(
            runtime,
            case_id,
            f"Live MiniMax Quality Gate - {scenario_id}",
            "TraceUSB Synthetic Lab",
        )
        for source, source_type, sequence in sources:
            import_file_as_evidence(
                runtime,
                case_id,
                source,
                source_type,
                sequence,
            )
        accepted = await service.start_run(
            runtime,
            case_id=case_id,
            user_message=spec["goal"],
        )
        run_id = str(accepted.get("run_id") or "")
        if not run_id:
            raise LiveQualityProbeError("run_acceptance_invalid")
        run_accepted = True
        deadline = time.monotonic() + hard_seconds + 30.0
        terminal = None
        while time.monotonic() < deadline:
            current = service.get_run(runtime, run_id=run_id)
            if current.get("terminal") is True:
                terminal = current
                break
            await asyncio.sleep(0.25)
        if terminal is None:
            raise LiveQualityProbeError("runtime_poll_timeout")

        aggregate = _best_effort_read_aggregate(runtime, case_id=case_id, run_id=run_id)
        if aggregate is None:
            raise LiveQualityProbeError("runtime_aggregate_unavailable")
        runtime_failure = _classify_terminal_runtime_failure(aggregate)
        if runtime_failure is not None:
            failure = _runtime_failure_payload(
                scenario_id=scenario_id,
                case_id=case_id,
                run_id=run_id,
                runtime_status=str(aggregate.run.status.value),
                classification=runtime_failure,
                aggregate=aggregate,
                tool_call_counts_authority="durable_aggregate",
            )
            failure["elapsed_ms"] = int((time.monotonic() - started) * 1000)
            result = failure
            return result

        quality = evaluate_agent_quality_gate(
            runtime,
            case_id=case_id,
            run_id=run_id,
            scenario_id=scenario_id,
        )
        quality["elapsed_ms"] = int((time.monotonic() - started) * 1000)
        quality["runtime_status"] = aggregate.run.status.value
        quality["semantic_evaluator_entered"] = True
        quality["tool_call_counts_authority"] = "durable_aggregate"
        quality["automatic_retry"] = False
        quality["raw_provider_content_persisted"] = False
        quality["secret_scan_passed"] = True
        if aggregate.run.status is RunStatus.PLANNING_FAILED:
            quality["planning_diagnostic"] = _planning_diagnostic(aggregate)
        result = quality
        return result
    except LiveQualityProbeError as exc:
        recovered = (
            _best_effort_read_aggregate(runtime, case_id=case_id, run_id=run_id)
            if run_accepted and run_id
            else None
        )
        if recovered is not None:
            aggregate = recovered
            classification = _classify_terminal_runtime_failure(recovered)
            if classification is None:
                classification = ("transport_failed", [UNKNOWN_RUNTIME_FAILURE_CODE])
            recovered_status = getattr(getattr(recovered, "run", None), "status", "unknown")
            recovered_status = getattr(recovered_status, "value", recovered_status)
            result = _runtime_failure_payload(
                scenario_id=scenario_id,
                case_id=case_id,
                run_id=run_id,
                runtime_status=str(recovered_status),
                classification=classification,
                aggregate=recovered,
                tool_call_counts_authority="durable_aggregate",
            )
        else:
            result = _probe_failure_payload(
                scenario_id=scenario_id,
                status="transport_failed",
                failure_code=exc.code,
                case_id=case_id,
                run_id=run_id,
                runtime_status="unknown" if run_accepted else "not_started",
                tool_call_counts_authority=("unavailable" if run_accepted else "pre_acceptance"),
            )
        result["elapsed_ms"] = int((time.monotonic() - started) * 1000)
        return result
    except Exception as exc:  # noqa: BLE001 - live Gate is observational
        # Do not persist exception text: it may contain provider payloads or
        # local paths.  The durable Run, when available, is the authority for
        # more specific classification.
        del exc
        recovered = (
            _best_effort_read_aggregate(runtime, case_id=case_id, run_id=run_id)
            if run_accepted and run_id
            else None
        )
        if recovered is not None:
            aggregate = recovered
            classification = _classify_terminal_runtime_failure(recovered)
            if classification is None:
                classification = ("transport_failed", [UNKNOWN_RUNTIME_FAILURE_CODE])
            recovered_status = getattr(getattr(recovered, "run", None), "status", "unknown")
            recovered_status = getattr(recovered_status, "value", recovered_status)
            result = _runtime_failure_payload(
                scenario_id=scenario_id,
                case_id=case_id,
                run_id=run_id,
                runtime_status=str(recovered_status),
                classification=classification,
                aggregate=recovered,
                tool_call_counts_authority="durable_aggregate",
            )
        else:
            result = _probe_failure_payload(
                scenario_id=scenario_id,
                status="transport_failed",
                failure_code=UNKNOWN_RUNTIME_FAILURE_CODE,
                case_id=case_id,
                run_id=run_id,
                runtime_status="unknown" if run_accepted else "not_started",
                tool_call_counts_authority=("unavailable" if run_accepted else "pre_acceptance"),
            )
        result["elapsed_ms"] = int((time.monotonic() - started) * 1000)
        return result
    finally:
        shutdown_ok = True
        if service is not None:
            try:
                await service.registry.shutdown()
            except Exception:  # noqa: BLE001 - bounded cleanup result
                shutdown_ok = False
        cleanup_ok = _cleanup_case_workspace(runtime, case_id) if case_owned else True
        if result is None:
            result = _probe_failure_payload(
                scenario_id=scenario_id,
                status="transport_failed",
                failure_code=UNKNOWN_RUNTIME_FAILURE_CODE,
                case_id=case_id,
                run_id=run_id,
                runtime_status="unknown" if run_accepted else "not_started",
                tool_call_counts_authority=("unavailable" if run_accepted else "pre_acceptance"),
            )
        result["case_cleanup"] = cleanup_ok
        if not shutdown_ok or not cleanup_ok:
            failure_code = "runtime_shutdown_failed" if not shutdown_ok else "case_cleanup_failed"
            cleanup_aggregate = aggregate
            if cleanup_aggregate is None and run_accepted and run_id:
                cleanup_aggregate = _best_effort_read_aggregate(
                    runtime,
                    case_id=case_id,
                    run_id=run_id,
                )
            if cleanup_aggregate is not None:
                aggregate = cleanup_aggregate
            if cleanup_aggregate is not None:
                cleanup_status = getattr(getattr(cleanup_aggregate, "run", None), "status", "unknown")
                cleanup_status = getattr(cleanup_status, "value", cleanup_status)
                bounded_failure = _runtime_failure_payload(
                    scenario_id=scenario_id,
                    case_id=case_id,
                    run_id=run_id,
                    runtime_status=str(cleanup_status),
                    classification=("transport_failed", [failure_code]),
                    aggregate=cleanup_aggregate,
                    tool_call_counts_authority="durable_aggregate",
                )
            else:
                authority = "unavailable" if run_accepted and run_id else "pre_acceptance"
                bounded_failure = _probe_failure_payload(
                    scenario_id=scenario_id,
                    status="transport_failed",
                    failure_code=failure_code,
                    case_id=case_id,
                    run_id=run_id,
                    runtime_status="unknown" if authority == "unavailable" else "not_started",
                    tool_call_counts_authority=authority,
                )
            bounded_failure["probe_failure"] = True
            bounded_failure["elapsed_ms"] = int((time.monotonic() - started) * 1000)
            bounded_failure["case_cleanup"] = cleanup_ok
            if isinstance(result, dict):
                # A return expression already holds the original dict while
                # finally executes; mutate it so cleanup failures replace the
                # observable quality result rather than only a local binding.
                result.clear()
                result.update(bounded_failure)
            else:
                result = bounded_failure
        sequence_authority = (
            "durable_aggregate"
            if aggregate is not None
            else ("unavailable" if run_accepted and run_id else "pre_acceptance")
        )
        try:
            durable_sequence = _durable_tool_sequence(aggregate)
        except LiveQualityProbeError as exc:
            prior_cleanup = bool(result.get("case_cleanup", cleanup_ok))
            invalid_status = getattr(getattr(aggregate, "run", None), "status", "unknown")
            invalid_status = getattr(invalid_status, "value", invalid_status)
            bounded_failure = _runtime_failure_payload(
                scenario_id=scenario_id,
                case_id=case_id,
                run_id=run_id,
                runtime_status=str(invalid_status),
                classification=("transport_failed", [exc.code]),
                aggregate=aggregate,
                tool_call_counts_authority="invalid",
            )
            bounded_failure["probe_failure"] = True
            bounded_failure["case_cleanup"] = prior_cleanup
            bounded_failure["elapsed_ms"] = int((time.monotonic() - started) * 1000)
            result.clear()
            result.update(bounded_failure)
            sequence_authority = "invalid"
            durable_sequence = []
        diagnostics_snapshot = _diagnostics_snapshot(diagnostics)
        result["provider_diagnostics"] = diagnostics_snapshot
        diagnostics_valid = _diagnostics_snapshot_is_valid(diagnostics_snapshot)
        if not diagnostics_valid:
            result["status"] = "transport_failed"
            result["failure_codes"] = ["provider_diagnostics_invalid"]
            result["probe_failure"] = True
            result["semantic_evaluator_entered"] = False
        result["provider_diagnostics_valid"] = diagnostics_valid
        result["provider_called"] = diagnostics_valid and bool(
            diagnostics_snapshot.get("request_observations")
        )
        runtime_state, runtime_snapshot, runtime_valid = (
            _runtime_diagnostics_observation(
                runtime_diagnostics,
                run_accepted=run_accepted,
            )
        )
        result["runtime_event_observation_state"] = runtime_state
        result["runtime_event_diagnostics"] = runtime_snapshot
        result["runtime_event_diagnostics_valid"] = runtime_valid
        if runtime_state == "invalid":
            result["status"] = "transport_failed"
            result["failure_codes"] = ["runtime_event_diagnostics_invalid"]
            result["probe_failure"] = True
            result["semantic_evaluator_entered"] = False
        result["durable_tool_sequence"] = durable_sequence
        result["durable_tool_sequence_authority"] = sequence_authority
        result["durable_tool_sequence_valid"] = sequence_authority != "invalid"
        result["durable_outcome_unknown"] = any(
            item.get("status") == "outcome_unknown" for item in durable_sequence
        )


def _preflight(runtime: RuntimePaths) -> None:
    if os.environ.get(TEST_PROVIDER_ENV):
        raise LiveQualityProbeError("test_provider_environment_present")
    if MINIMAX_MODEL != "MiniMax-M3":
        raise LiveQualityProbeError("unexpected_minimax_model")
    if not is_exact_runtime_registry():
        raise LiveQualityProbeError("runtime_registry_not_exact_42")
    if get_minimax_api_key(config_dir=runtime.config_dir) is None:
        raise LiveQualityProbeError("provider_unavailable")
    try:
        resolve_agent_runtime_component(runtime)
    except Exception:
        # A live Gate must fail before creating a Case when the packaged sidecar
        # is absent or tampered.  Do not persist the underlying path/hash/error.
        raise LiveQualityProbeError("runtime_component_unavailable") from None


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _safe_payload(
    payload: dict,
    *,
    secret_values: tuple[str, ...] = (),
) -> dict:
    forbidden_key_names = {
        "prompt",
        "prompt_text",
        "arguments",
        "tool_arguments",
        "provider_payload",
        "sse",
        "sse_payload",
        "stderr",
        "stderr_text",
        "raw_exception",
        "raw_error",
    }
    secret_markers = {"minimax_api_key", "dashscope_api_key", "api_key"}
    raw_sentinels = {
        "synthetic-provider-raw",
        "synthetic-sse-raw",
        "synthetic-prompt-raw",
        "synthetic-arguments-raw",
        "synthetic-stderr-raw",
    }
    drive_pattern = re.compile(r"(?i)(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/]|[A-Za-z]:[^\\/\s])")
    unc_pattern = re.compile(r"(?:\\\\[^\\/\s]+[\\/]|//[^/\s]+/)")
    extended_pattern = re.compile(r"(?:\\\\\?\\|//\?/|\\\\\.\\)")
    root_pattern = re.compile(r"(?<![A-Za-z0-9_.-])/(?:[A-Za-z0-9_.~-]|/)")
    root_backslash_pattern = re.compile(r"(?<![A-Za-z0-9_])\\(?!\\)[^\\\s]")

    def strings(value: object):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for key, item in value.items():
                if isinstance(key, str):
                    yield key
                yield from strings(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                yield from strings(item)

    for value in strings(payload):
        lowered = value.lower()
        if any(marker in lowered for marker in secret_markers):
            raise LiveQualityProbeError("secret_scan_failed")
        if any(secret and secret in value for secret in secret_values):
            raise LiveQualityProbeError("secret_scan_failed")
        if lowered in raw_sentinels:
            raise LiveQualityProbeError("secret_scan_failed")
        if (
            drive_pattern.search(value)
            or unc_pattern.search(value)
            or extended_pattern.search(value)
            or root_pattern.search(value)
            or root_backslash_pattern.search(value)
        ):
            raise LiveQualityProbeError("secret_scan_failed")
        if lowered in forbidden_key_names:
            raise LiveQualityProbeError("secret_scan_failed")
    try:
        json.dumps(payload, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        raise LiveQualityProbeError("secret_scan_failed") from None
    return payload


def _empty_provider_diagnostics(*, observer_enabled: bool) -> dict[str, object]:
    return {
        "schema_version": "traceusb.minimax_gateway_diagnostics.v1",
        "candidate_ordinal": _CANDIDATE_ORDINAL,
        "observer_enabled": observer_enabled,
        "observer_failed": False,
        "overflow": False,
        "closure_complete": True,
        "request_observations": [],
    }


def _safe_outer_failure_artifact(
    *,
    status: str,
    failure_code: str,
    observer_enabled: bool = False,
    secret_values: tuple[str, ...] = (),
) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": status,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "synthetic_input_only": True,
        "failure_codes": [failure_code],
        "semantic_evaluator_entered": False,
        "case_cleanup": True,
        "provider_called": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "provider_diagnostics": _empty_provider_diagnostics(
            observer_enabled=observer_enabled,
        ),
        "runtime_event_observation_state": "not_started",
        "runtime_event_diagnostics": _empty_runtime_event_diagnostics(
            observer_enabled=observer_enabled,
        ),
    }
    try:
        return _safe_payload(payload, secret_values=secret_values)
    except LiveQualityProbeError:
        # Never claim a successful scan after the scan itself failed.  This
        # fallback contains no copied trigger value or path.
        return {
            "schema_version": "traceusb.live_minimax_agent_quality.v1",
            "status": "transport_failed",
            "synthetic_input_only": True,
            "failure_codes": ["secret_scan_failed"],
            "semantic_evaluator_entered": False,
            "case_cleanup": False,
            "provider_called": False,
            "raw_provider_content_persisted": False,
            "secret_scan_passed": False,
            "provider_diagnostics": _empty_provider_diagnostics(
                observer_enabled=False,
            ),
            "runtime_event_observation_state": "not_started",
            "runtime_event_diagnostics": _empty_runtime_event_diagnostics(
                observer_enabled=False,
            ),
        }


async def run_live_quality_gate(
    runtime: RuntimePaths,
    *,
    serial_read_batch_candidate: bool = False,
    single_tool_turn_candidate: bool = False,
    scenario_ids: tuple[str, ...] | None = None,
) -> dict:
    if serial_read_batch_candidate and single_tool_turn_candidate:
        raise LiveQualityProbeError("incompatible_candidate_flags")
    selected_ids = tuple(scenario_ids or ())
    if len(selected_ids) != 1:
        raise LiveQualityProbeError("scenario_selection_required")
    if any(item not in SCENARIOS for item in selected_ids):
        raise LiveQualityProbeError("scenario_invalid")
    _preflight(runtime)
    scenarios: list[dict] = []
    for scenario_id in selected_ids:
        try:
            result = await _run_scenario(
                runtime,
                scenario_id=scenario_id,
                serial_read_batch_candidate=serial_read_batch_candidate,
                single_tool_turn_candidate=single_tool_turn_candidate,
            )
        except LiveQualityProbeError as exc:
            result = {
                "schema_version": "traceusb.live_minimax_agent_quality.v1",
                "status": "transport_failed" if exc.code != "provider_unavailable" else "provider_unavailable",
                "scenario_id": scenario_id,
                "model": MINIMAX_MODEL,
                "synthetic_input_only": True,
                "failure_codes": [exc.code],
                "failure_guidance": {
                    "schema_version": "traceusb.agent_run_failure_guidance.v1",
                    "code": UNKNOWN_RUNTIME_FAILURE_CODE,
                    "category": "unknown_runtime_failure",
                    "phase": "unknown",
                    "diagnostic_reason": "unknown_runtime_failure_boundary",
                    "durable_tool_call_count": 0,
                    "completed_tool_call_count": 0,
                    "outcome_unknown_tool_call_count": 0,
                    "failed_tool_call_count": 0,
                    "operator_next_action": "review_runtime_status",
                    "automatic_retry": False,
                    "advisory": True,
                    "confirmed_fact": False,
                    "raw_error_detail_exposed": False,
                    "raw_error_detail_included": False,
                    "tool_call_counts_authority": "pre_acceptance",
                },
                "automatic_retry": False,
                "semantic_evaluator_entered": False,
                "tool_call_counts_authority": "pre_acceptance",
                "case_cleanup": True,
            }
        scenarios.append(result)
    statuses = {str(item.get("status") or "") for item in scenarios}
    if "transport_failed" in statuses:
        overall = "transport_failed"
    elif "provider_unavailable" in statuses:
        overall = "provider_unavailable"
    elif all(item.get("status") == "completed_quality_pass" for item in scenarios):
        overall = "completed_quality_pass"
    else:
        overall = "completed_quality_fail"
    payload = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": overall,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "model": MINIMAX_MODEL,
        "synthetic_input_only": True,
        "transport_and_quality_separated": True,
        "scenarios": scenarios,
        "provider_called": len(scenarios) == 1
        and scenarios[0].get("provider_called") is True,
        "registry_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
    }
    return _safe_payload(
        payload,
        secret_values=get_minimax_api_key_values(config_dir=runtime.config_dir),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--scenario",
        action="append",
        choices=tuple(SCENARIOS),
        help="Run exactly one selected synthetic scenario; do not repeat this option.",
    )
    candidate_group = parser.add_mutually_exclusive_group()
    candidate_group.add_argument(
        "--serial-read-batch-candidate",
        action="store_true",
        help="Use the explicit synthetic compatibility candidate; never changes product default.",
    )
    candidate_group.add_argument(
        "--single-tool-turn-candidate",
        action="store_true",
        help="Use the explicit MiniMax native single-tool-turn candidate; never changes product default.",
    )
    args = parser.parse_args()
    if not args.live:
        payload = {
            "schema_version": "traceusb.live_minimax_agent_quality.v1",
            "status": "not_run",
            "synthetic_input_only": True,
            "failure_codes": ["live_flag_required"],
            "provider_called": False,
            "provider_diagnostics": _empty_provider_diagnostics(observer_enabled=False),
            "runtime_event_observation_state": "not_started",
            "runtime_event_diagnostics": _empty_runtime_event_diagnostics(
                observer_enabled=False,
            ),
        }
        _atomic_write_json(args.output, payload)
        return 2
    try:
        result = asyncio.run(
            run_live_quality_gate(
                RuntimePaths.from_home(args.traceusb_home),
                serial_read_batch_candidate=args.serial_read_batch_candidate,
                single_tool_turn_candidate=args.single_tool_turn_candidate,
                scenario_ids=tuple(args.scenario) if args.scenario else None,
            )
        )
    except LiveQualityProbeError as exc:
        not_run = exc.code == "scenario_selection_required"
        runtime_for_scan = RuntimePaths.from_home(args.traceusb_home)
        result = _safe_outer_failure_artifact(
            status=(
                "not_run"
                if not_run
                else ("provider_unavailable" if exc.code == "provider_unavailable" else "transport_failed")
            ),
            failure_code=exc.code,
            observer_enabled=not not_run,
            secret_values=get_minimax_api_key_values(config_dir=runtime_for_scan.config_dir),
        )
    _atomic_write_json(args.output, result)
    print(f"live_minimax_agent_quality_status={result.get('status')}")
    print(f"live_minimax_agent_quality_output={args.output.resolve()}")
    return {
        "completed_quality_pass": 0,
        "completed_quality_fail": 1,
        "not_run": 2,
        "provider_unavailable": 3,
        "transport_failed": 4,
    }.get(str(result.get("status")), 4)


if __name__ == "__main__":
    raise SystemExit(main())
