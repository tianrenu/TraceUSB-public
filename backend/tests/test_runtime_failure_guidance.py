import json
from types import SimpleNamespace

from app.domain.investigation_runs import RunStatus, ToolCallStatus
from app.services.runtime_failure_guidance import (
    FAILURE_GUIDANCE_SCHEMA_VERSION,
    project_runtime_failure_guidance,
)
from app.services.runtime_failure_taxonomy import SERVER_OWNED_RUNTIME_FAILURE_CODES
import app.services.runtime_failure_guidance as runtime_failure_guidance


_EXPECTED_GUIDANCE_CATEGORIES = {
    "runtime_setup",
    "runtime_listener",
    "runtime_persistence",
    "runtime_background",
    "runtime_turn_control",
    "runtime_transport",
    "runtime_protocol",
    "runtime_process",
}
_EXPECTED_GUIDANCE_PHASES = {
    "unknown",
    "component_resolve",
    "gateway_listener_start",
    "mcp_listener_start",
    "config_materialization",
    "process_initialize",
    "durable_store",
    "task_registration",
    "thread_start",
    "turn_start",
    "turn_control",
    "gateway_listener",
    "mcp_listener",
    "event_stream",
    "process",
}
_EXPECTED_GUIDANCE_REASONS = {
    "runtime_setup_failed_before_provider_turn",
    "runtime_persistence_failure_before_durable_tool",
    "runtime_background_failure_before_durable_tool",
    "runtime_turn_control_failure_before_durable_tool",
    "runtime_request_failure_before_durable_tool",
    "runtime_listener_failure_before_durable_tool",
    "runtime_event_stream_failure_before_durable_tool",
    "runtime_process_failure_before_terminal_state",
    "runtime_turn_interrupted_before_terminal_state",
    "runtime_bounded_stop",
    "runtime_protocol_failure_before_durable_tool",
    "provider_response_rejected_before_durable_tool",
    "runtime_failure_after_durable_tool",
}


def _aggregate(
    *,
    status=RunStatus.INTERRUPTED,
    error_code="runtime_request_timeout",
    tool_statuses=(),
    error_detail="C:\\customer\\secret\\provider-payload",
):
    return SimpleNamespace(
        run=SimpleNamespace(
            status=status,
            error_code=error_code,
            error_detail=error_detail,
        ),
        tool_calls=[SimpleNamespace(status=item) for item in tool_statuses],
    )


def test_guidance_is_closed_and_counts_durable_tool_outcomes():
    projection = project_runtime_failure_guidance(
        _aggregate(
            tool_statuses=(
                ToolCallStatus.COMPLETED,
                ToolCallStatus.OUTCOME_UNKNOWN,
                ToolCallStatus.FAILED,
            )
        )
    )

    assert projection == {
        "schema_version": FAILURE_GUIDANCE_SCHEMA_VERSION,
        "code": "runtime_request_timeout",
        "category": "runtime_transport",
        "phase": "unknown",
        "diagnostic_reason": "runtime_failure_after_durable_tool",
        "durable_tool_call_count": 3,
        "completed_tool_call_count": 1,
        "outcome_unknown_tool_call_count": 1,
        "failed_tool_call_count": 1,
        "operator_next_action": "review_unknown_outcome",
        "automatic_retry": False,
        "advisory": True,
        "confirmed_fact": False,
        "raw_error_detail_exposed": False,
        "raw_error_detail_included": False,
    }


def test_server_owned_runtime_taxonomy_has_bounded_guidance_metadata():
    assert SERVER_OWNED_RUNTIME_FAILURE_CODES.issubset(
        runtime_failure_guidance._FAILURE_METADATA
    )


def test_failure_code_inventory_stays_closed_and_server_owned_codes_project():
    metadata = runtime_failure_guidance._FAILURE_METADATA
    assert metadata
    assert set(metadata).issuperset(SERVER_OWNED_RUNTIME_FAILURE_CODES)
    for code, entry in metadata.items():
        assert type(code) is str and code
        assert type(entry) is tuple and len(entry) == 3
        category, phase, reason = entry
        assert category in _EXPECTED_GUIDANCE_CATEGORIES
        assert phase in _EXPECTED_GUIDANCE_PHASES
        assert reason in _EXPECTED_GUIDANCE_REASONS

    for code in sorted(SERVER_OWNED_RUNTIME_FAILURE_CODES):
        projection = project_runtime_failure_guidance(
            _aggregate(error_code=code, error_detail="untrusted path/provider secret")
        )
        assert projection["code"] == code
        assert projection["category"] != "unknown_runtime_failure"
        assert projection["diagnostic_reason"] in _EXPECTED_GUIDANCE_REASONS
        assert projection["automatic_retry"] is False


def test_malformed_aggregate_fields_fail_closed_without_unbounded_counts():
    aggregate = SimpleNamespace(
        run=SimpleNamespace(
            status=SimpleNamespace(value=RunStatus.INTERRUPTED.value),
            error_code=object(),
            error_detail="C:\\customer\\raw-provider-secret",
        ),
        tool_calls=[
            SimpleNamespace(status=ToolCallStatus.COMPLETED),
        ]
        * 50,
    )

    projection = project_runtime_failure_guidance(aggregate)
    serialized = json.dumps(projection, ensure_ascii=False)
    assert projection["code"] == "unknown_runtime_failure"
    assert projection["durable_tool_call_count"] == 10
    assert projection["completed_tool_call_count"] == 10
    assert "raw-provider-secret" not in serialized
    assert "customer" not in serialized


def test_unknown_code_fails_closed_without_echoing_raw_detail():
    projection = project_runtime_failure_guidance(
        _aggregate(
            status=RunStatus.PLANNING_FAILED,
            error_code="provider-path-secret-raw-code",
            error_detail="MiniMax_API_KEY=secret C:\\customer\\runtime.json",
        )
    )

    serialized = json.dumps(projection, ensure_ascii=False)
    assert projection["code"] == "unknown_runtime_failure"
    assert projection["category"] == "unknown_runtime_failure"
    assert projection["phase"] == "unknown"
    assert projection["operator_next_action"] == "review_runtime_status"
    assert "provider-path-secret-raw-code" not in serialized
    assert "MiniMax_API_KEY" not in serialized
    assert "runtime.json" not in serialized
    assert "secret" not in serialized.lower()


def test_planning_failure_without_tool_calls_has_no_automatic_retry():
    projection = project_runtime_failure_guidance(
        _aggregate(
            status=RunStatus.PLANNING_FAILED,
            error_code="runtime_composition_failed",
        )
    )

    assert projection["category"] == "runtime_setup"
    assert projection["phase"] == "unknown"
    assert projection["durable_tool_call_count"] == 0
    assert projection["operator_next_action"] == "review_runtime_status"
    assert projection["automatic_retry"] is False


def test_clean_completed_run_has_no_failure_guidance():
    assert (
        project_runtime_failure_guidance(
            _aggregate(status=RunStatus.COMPLETED, error_code="", tool_statuses=())
        )
        is None
    )


def test_unknown_tool_status_is_not_promoted_to_completed_or_unknown():
    projection = project_runtime_failure_guidance(
        _aggregate(tool_statuses=("attacker-controlled-status",))
    )

    assert projection["durable_tool_call_count"] == 1
    assert projection["completed_tool_call_count"] == 0
    assert projection["outcome_unknown_tool_call_count"] == 0
    assert projection["failed_tool_call_count"] == 0
