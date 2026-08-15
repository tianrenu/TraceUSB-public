from __future__ import annotations

"""Bounded, read-only operator guidance for terminal Runtime failures.

The durable Run and ToolCall records remain the only source of truth.  This
module deliberately returns a closed projection: a provider payload, local
path, stderr fragment, exception text or secret can never become part of the
guidance consumed by the API or frontend.
"""

from typing import Any, Final

from app.domain.investigation_runs import (
    InvestigationRunAggregate,
    RunStatus,
    ToolCallStatus,
)


FAILURE_GUIDANCE_SCHEMA_VERSION: Final = "traceusb.agent_run_failure_guidance.v1"
UNKNOWN_RUNTIME_FAILURE_CODE: Final = "unknown_runtime_failure"
_AFTER_DURABLE_TOOL_REASON: Final = "runtime_failure_after_durable_tool"

_TERMINAL_FAILURE_STATUSES: Final[frozenset[str]] = frozenset(
    {
        RunStatus.INTERRUPTED.value,
        RunStatus.PLANNING_FAILED.value,
        RunStatus.FAILED.value,
    }
)

_FAILURE_METADATA: Final[dict[str, tuple[str, str, str]]] = {
    # code: (category, phase, bounded diagnostic reason)
    "runtime_composition_failed": (
        "runtime_setup",
        "unknown",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_component_resolve_failed": (
        "runtime_setup",
        "component_resolve",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_gateway_listener_start_failed": (
        "runtime_listener",
        "gateway_listener_start",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_mcp_listener_start_failed": (
        "runtime_listener",
        "mcp_listener_start",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_config_materialization_failed": (
        "runtime_setup",
        "config_materialization",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_process_initialize_failed": (
        "runtime_setup",
        "process_initialize",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_host_start_failed": (
        "runtime_setup",
        "unknown",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_durable_store_failed": (
        "runtime_persistence",
        "durable_store",
        "runtime_persistence_failure_before_durable_tool",
    ),
    "runtime_reservation_failed": (
        "runtime_persistence",
        "durable_store",
        "runtime_persistence_failure_before_durable_tool",
    ),
    "runtime_task_registration_failed": (
        "runtime_background",
        "task_registration",
        "runtime_background_failure_before_durable_tool",
    ),
    "runtime_background_task_failed": (
        "runtime_background",
        "unknown",
        "runtime_background_failure_before_durable_tool",
    ),
    "runtime_background_task_cancelled": (
        "runtime_background",
        "unknown",
        "runtime_background_failure_before_durable_tool",
    ),
    "runtime_thread_start_failed": (
        "runtime_turn_control",
        "thread_start",
        "runtime_turn_control_failure_before_durable_tool",
    ),
    "runtime_turn_start_failed": (
        "runtime_turn_control",
        "turn_start",
        "runtime_turn_control_failure_before_durable_tool",
    ),
    "runtime_turn_failed": (
        "runtime_turn_control",
        "turn_control",
        "runtime_turn_control_failure_before_durable_tool",
    ),
    "runtime_request_error": (
        "runtime_transport",
        "unknown",
        "runtime_request_failure_before_durable_tool",
    ),
    "runtime_request_timeout": (
        "runtime_transport",
        "unknown",
        "runtime_request_failure_before_durable_tool",
    ),
    "runtime_gateway_listener_failed": (
        "runtime_listener",
        "gateway_listener",
        "runtime_listener_failure_before_durable_tool",
    ),
    "runtime_mcp_listener_failed": (
        "runtime_listener",
        "mcp_listener",
        "runtime_listener_failure_before_durable_tool",
    ),
    "runtime_event_stream_failed": (
        "runtime_protocol",
        "event_stream",
        "runtime_event_stream_failure_before_durable_tool",
    ),
    "runtime_process_exited": (
        "runtime_process",
        "process",
        "runtime_process_failure_before_terminal_state",
    ),
    "runtime_execution_closed": (
        "runtime_process",
        "process",
        "runtime_process_failure_before_terminal_state",
    ),
    "runtime_turn_interrupted": (
        "runtime_turn_control",
        "unknown",
        "runtime_turn_interrupted_before_terminal_state",
    ),
    "runtime_hard_ceiling_exceeded": (
        "runtime_turn_control",
        "turn_control",
        "runtime_bounded_stop",
    ),
    "runtime_error": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_protocol_failure": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_response_error": (
        "runtime_protocol",
        "unknown",
        "provider_response_rejected_before_durable_tool",
    ),
    "runtime_wire_invalid": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_jsonl_malformed": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_jsonl_oversized": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_jsonl_partial_eof": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_jsonl_utf8": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_stdout_eof": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_stdout_read": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_request_unsupported": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_response_id": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_response_shape": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_response_unmatched": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_closed": (
        "runtime_process",
        "process",
        "runtime_process_failure_before_terminal_state",
    ),
    "runtime_exit_nonzero": (
        "runtime_process",
        "process",
        "runtime_process_failure_before_terminal_state",
    ),
    "runtime_initialize_failed": (
        "runtime_setup",
        "process_initialize",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_not_initialized": (
        "runtime_turn_control",
        "turn_start",
        "runtime_turn_control_failure_before_durable_tool",
    ),
    "runtime_not_restartable": (
        "runtime_process",
        "process",
        "runtime_process_failure_before_terminal_state",
    ),
    "runtime_not_started": (
        "runtime_setup",
        "process_initialize",
        "runtime_setup_failed_before_provider_turn",
    ),
    "runtime_request_oversized": (
        "runtime_protocol",
        "unknown",
        "runtime_protocol_failure_before_durable_tool",
    ),
    "runtime_stdin_closed": (
        "runtime_transport",
        "unknown",
        "runtime_request_failure_before_durable_tool",
    ),
    "runtime_stdin_timeout": (
        "runtime_transport",
        "unknown",
        "runtime_request_failure_before_durable_tool",
    ),
}

_KNOWN_TOOL_STATUSES: Final[frozenset[str]] = frozenset(
    item.value for item in ToolCallStatus
)
_UNKNOWN_TOOL_STATUS = ToolCallStatus.OUTCOME_UNKNOWN.value
_COMPLETED_TOOL_STATUS = ToolCallStatus.COMPLETED.value
_FAILED_TOOL_STATUSES: Final[frozenset[str]] = frozenset(
    {
        ToolCallStatus.FAILED.value,
        ToolCallStatus.TIMED_OUT.value,
        ToolCallStatus.CANCELLED.value,
        ToolCallStatus.BLOCKED.value,
    }
)


def project_runtime_failure_guidance(
    aggregate: InvestigationRunAggregate | Any,
) -> dict[str, Any] | None:
    """Project one durable aggregate into a closed operator-facing schema.

    ``aggregate`` is intentionally read-only and may be a light-weight test
    namespace.  No free-text field from the Run or ToolCall is copied.
    """

    run = getattr(aggregate, "run", None)
    if run is None:
        return None
    raw_status = getattr(getattr(run, "status", None), "value", getattr(run, "status", ""))
    status = raw_status if isinstance(raw_status, str) else ""
    raw_code = getattr(run, "error_code", "")
    raw_code = raw_code if isinstance(raw_code, str) else ""
    calls = getattr(aggregate, "tool_calls", ())
    if not isinstance(calls, (list, tuple)):
        calls = ()

    if not raw_code and status not in _TERMINAL_FAILURE_STATUSES:
        return None

    metadata = _FAILURE_METADATA.get(raw_code)
    if metadata is None:
        code = UNKNOWN_RUNTIME_FAILURE_CODE
        category, phase, reason = (
            "unknown_runtime_failure",
            "unknown",
            "unknown_runtime_failure_boundary",
        )
    else:
        code = raw_code
        category, phase, reason = metadata

    statuses = [_tool_status(item) for item in calls]
    durable_count = min(len(statuses), 10)
    completed_count = min(sum(item == _COMPLETED_TOOL_STATUS for item in statuses), 10)
    unknown_count = min(sum(item == _UNKNOWN_TOOL_STATUS for item in statuses), 10)
    failed_count = min(sum(item in _FAILED_TOOL_STATUSES for item in statuses), 10)

    # A startup/transport/protocol taxonomy entry normally means that no
    # durable ToolCall existed yet. A recovered aggregate may nevertheless
    # contain a completed or unknown prefix before the same bounded failure
    # code is projected. Do not claim the failure happened before a durable
    # tool in that case; use one closed, server-authored reason.
    if durable_count > 0 and reason.endswith("_before_durable_tool"):
        reason = _AFTER_DURABLE_TOOL_REASON

    if unknown_count > 0:
        operator_next_action = "review_unknown_outcome"
    elif category == "unknown_runtime_failure" or status in {
        RunStatus.FAILED.value,
        RunStatus.PLANNING_FAILED.value,
    }:
        operator_next_action = "review_runtime_status"
    else:
        operator_next_action = "start_new_turn_after_review"

    return {
        "schema_version": FAILURE_GUIDANCE_SCHEMA_VERSION,
        "code": code,
        "category": category,
        "phase": phase,
        "diagnostic_reason": reason,
        "durable_tool_call_count": durable_count,
        "completed_tool_call_count": completed_count,
        "outcome_unknown_tool_call_count": unknown_count,
        "failed_tool_call_count": failed_count,
        "operator_next_action": operator_next_action,
        "automatic_retry": False,
        "advisory": True,
        "confirmed_fact": False,
        # The projector does not inspect the durable store.  It can guarantee
        # only that raw detail is absent from this public projection, not that
        # an underlying record was never persisted.
        "raw_error_detail_exposed": False,
        "raw_error_detail_included": False,
    }


def _tool_status(call: Any) -> str:
    value = getattr(getattr(call, "status", None), "value", getattr(call, "status", ""))
    if not isinstance(value, str) or value not in _KNOWN_TOOL_STATUSES:
        return "unknown"
    return value


__all__ = [
    "FAILURE_GUIDANCE_SCHEMA_VERSION",
    "UNKNOWN_RUNTIME_FAILURE_CODE",
    "project_runtime_failure_guidance",
]
