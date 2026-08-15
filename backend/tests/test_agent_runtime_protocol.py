from __future__ import annotations

import pytest

from app.application.agent_runtime import (
    AgentMessageCompleted,
    McpToolCallCompleted,
    McpToolCallStarted,
    ProtocolError,
    RuntimeMessageKind,
    RuntimeProtocolFailure,
    TRACEUSB_DOMAIN_MCP_TOOL_NAMES,
    TRACEUSB_RESOURCE_BOOKKEEPING_TOOL_NAMES,
    ThreadStarted,
    TurnCompleted,
    TurnStarted,
    classify_runtime_message,
    parse_runtime_notification,
    redact_runtime_secrets,
)


def _mcp_item(
    *,
    status: str,
    result=None,
    error=None,
    server: str = "traceusb",
    tool: str = "windows_command_execute",
) -> dict:
    return {
        "type": "mcpToolCall",
        "id": "call-runtime-1",
        "server": server,
        "tool": tool,
        "status": status,
        "arguments": {"shell": "powershell", "command": "whoami"},
        "appContext": None,
        "pluginId": None,
        "result": result,
        "error": error,
        "durationMs": 12,
    }


def test_classifies_response_request_and_notification_without_guessing() -> None:
    response = classify_runtime_message({"id": 1, "result": {"ok": True}})
    request = classify_runtime_message(
        {"id": "approval-1", "method": "item/commandExecution/requestApproval", "params": {}}
    )
    notification = classify_runtime_message(
        {
            "method": "thread/started",
            "params": {"thread": {"id": "thread-1"}},
            "emittedAtMs": 100,
        }
    )

    assert response.kind is RuntimeMessageKind.RESPONSE
    assert request.kind is RuntimeMessageKind.REQUEST
    assert notification.kind is RuntimeMessageKind.NOTIFICATION


@pytest.mark.parametrize(
    "payload,code",
    [
        ([], "wire_not_object"),
        ({}, "wire_empty_object"),
        ({"method": "x", "params": [], "extra": True}, "wire_unknown_fields"),
        ({"method": "x", "params": []}, "wire_params"),
        ({"id": True, "result": {}}, "wire_id"),
        ({"id": 1, "result": {}, "error": {}}, "wire_response_shape"),
        ({"id": 1}, "wire_response_shape"),
        ({"jsonrpc": "1.0", "id": 1, "result": {}}, "wire_jsonrpc_version"),
    ],
)
def test_wire_classifier_fails_closed(payload, code: str) -> None:
    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        classify_runtime_message(payload)
    assert exc_info.value.code == code


def test_parses_stable_thread_and_turn_lifecycle_facts() -> None:
    thread = parse_runtime_notification(
        {
            "method": "thread/started",
            "params": {"thread": {"id": "thread-1", "path": "ignored"}},
        }
    )
    started = parse_runtime_notification(
        {
            "method": "turn/started",
            "params": {
                "threadId": "thread-1",
                "turn": {"id": "turn-1", "status": "inProgress"},
            },
        }
    )
    completed = parse_runtime_notification(
        {
            "method": "turn/completed",
            "params": {
                "threadId": "thread-1",
                "turn": {
                    "id": "turn-1",
                    "status": "completed",
                    "error": None,
                },
            },
        }
    )

    assert thread == ThreadStarted(thread_id="thread-1")
    assert started == TurnStarted(
        thread_id="thread-1", turn_id="turn-1", status="inProgress"
    )
    assert completed == TurnCompleted(
        thread_id="thread-1", turn_id="turn-1", status="completed"
    )


def test_parses_mcp_started_and_completed_with_exact_runtime_call_id() -> None:
    started = parse_runtime_notification(
        {
            "method": "item/started",
            "params": {
                "threadId": "thread-1",
                "turnId": "turn-1",
                "startedAtMs": 123,
                "item": _mcp_item(status="inProgress"),
            },
        }
    )
    completed = parse_runtime_notification(
        {
            "method": "item/completed",
            "params": {
                "threadId": "thread-1",
                "turnId": "turn-1",
                "completedAtMs": 456,
                "item": _mcp_item(
                    status="completed",
                    result={
                        "content": [{"type": "text", "text": "ok"}],
                        "structuredContent": {"status": "completed"},
                        "_meta": None,
                    },
                ),
            },
        }
    )

    assert isinstance(started, McpToolCallStarted)
    assert started.runtime_call_id == "call-runtime-1"
    assert started.arguments == {"shell": "powershell", "command": "whoami"}
    assert started.started_at_ms == 123
    assert isinstance(completed, McpToolCallCompleted)
    assert completed.runtime_call_id == started.runtime_call_id
    assert completed.status == "completed"
    assert completed.result["structuredContent"] == {"status": "completed"}
    assert TRACEUSB_DOMAIN_MCP_TOOL_NAMES == {
            "case_status_read",
            "evidence_search",
            "ioc_candidate_promote",
            "evidence_excerpt_share",
            "staged_attachment_list",
        "evidence_import_staged",
        "evidence_import_staged_batch",
        "confirmation_request",
        "confirmation_status_read",
        "notebook_summary",
        "timeline_read",
        "traceability_read",
        "investigation_review_generate",
        "final_report_draft_generate",
        "final_report_export",
        "case_evidence_bundle_generate",
        "claim_propose",
        "graph_hypothesis_commit",
        "windows_command_execute",
        "task_create",
        "task_block",
        "task_resume",
        "task_transition",
        "customer_request_pack_generate",
        "nat_trace_analyze",
        "triage_correlation_analyze",
        "pcap_analyze",
        "pcap_protocol_analyze",
        "web_log_analyze",
        "linux_triage_analyze",
        "persistence_analyze",
        "windows_evtx_parse",
        "windows_event_analyze",
        "file_sample_analyze",
        "safe_archive_inventory",
        "dns_log_analyze",
        "windows_host_collect",
        "windows_persistence_collect",
        "windows_authenticode_analyze",
        "image_ocr_analyze",
        "registry_hive_analyze",
        "yara_x_scan",
    }


@pytest.mark.parametrize(
    "tool_name",
    sorted(TRACEUSB_RESOURCE_BOOKKEEPING_TOOL_NAMES),
)
def test_traceusb_resource_bookkeeping_items_do_not_become_domain_events(
    tool_name: str,
) -> None:
    started = parse_runtime_notification(
        {
            "method": "item/started",
            "params": {
                "threadId": "thread-1",
                "turnId": "turn-1",
                "startedAtMs": 123,
                "item": _mcp_item(
                    status="inProgress",
                    tool=tool_name,
                ),
            },
        }
    )
    completed = parse_runtime_notification(
        {
            "method": "item/completed",
            "params": {
                "threadId": "thread-1",
                "turnId": "turn-1",
                "completedAtMs": 456,
                "item": _mcp_item(
                    status="completed",
                    tool=tool_name,
                    result={"content": []},
                ),
            },
        }
    )

    assert started is None
    assert completed is None


@pytest.mark.parametrize("method,time_key", [("item/started", "startedAtMs"), ("item/completed", "completedAtMs")])
@pytest.mark.parametrize(
    "tool_name",
    [
        "case_status_reads",
        "claim_proposes",
        "list_mcp_resource",
        "read_mcp_resources",
        "traceusb_unknown_tool",
    ],
)
def test_unknown_or_near_traceusb_mcp_tool_identity_fails_closed(
    method: str,
    time_key: str,
    tool_name: str,
) -> None:
    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        parse_runtime_notification(
            {
                "method": method,
                "params": {
                    "threadId": "thread-1",
                    "turnId": "turn-1",
                    time_key: 123,
                    "item": _mcp_item(
                        status=(
                            "inProgress" if method == "item/started" else "completed"
                        ),
                        tool=tool_name,
                        result={} if method == "item/completed" else None,
                    ),
                },
            }
        )
    assert exc_info.value.code == "traceusb_mcp_tool"


@pytest.mark.parametrize("method,time_key", [("item/started", "startedAtMs"), ("item/completed", "completedAtMs")])
def test_non_traceusb_mcp_server_fails_closed(method: str, time_key: str) -> None:
    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        parse_runtime_notification(
            {
                "method": method,
                "params": {
                    "threadId": "thread-1",
                    "turnId": "turn-1",
                    time_key: 123,
                    "item": {
                        **_mcp_item(
                            status=(
                                "inProgress" if method == "item/started" else "completed"
                            ),
                            result={} if method == "item/completed" else None,
                        ),
                        "server": "ordinary",
                    },
                },
            }
        )
    assert exc_info.value.code == "mcp_server"


def test_parses_agent_message_only_from_completed_item() -> None:
    ignored = parse_runtime_notification(
        {
            "method": "item/started",
            "params": {
                "threadId": "thread-1",
                "turnId": "turn-1",
                "startedAtMs": 1,
                "item": {
                    "type": "agentMessage",
                    "id": "message-1",
                    "text": "",
                },
            },
        }
    )
    completed = parse_runtime_notification(
        {
            "method": "item/completed",
            "params": {
                "threadId": "thread-1",
                "turnId": "turn-1",
                "completedAtMs": 2,
                "item": {
                    "type": "agentMessage",
                    "id": "message-1",
                    "text": "阶段结论",
                },
            },
        }
    )

    assert ignored is None
    assert completed == AgentMessageCompleted(
        thread_id="thread-1",
        turn_id="turn-1",
        item_id="message-1",
        text="阶段结论",
        completed_at_ms=2,
    )


@pytest.mark.parametrize(
    "item_type",
    ["contextCompaction", "plan", "reasoning", "userMessage"],
)
@pytest.mark.parametrize("method,time_key", [("item/started", "startedAtMs"), ("item/completed", "completedAtMs")])
def test_exact_conversation_only_item_types_are_ignored(
    item_type: str,
    method: str,
    time_key: str,
) -> None:
    assert (
        parse_runtime_notification(
            {
                "method": method,
                "params": {
                    "threadId": "thread-1",
                    "turnId": "turn-1",
                    time_key: 123,
                    "item": {"type": item_type, "id": f"{item_type}-1"},
                },
            }
        )
        is None
    )


@pytest.mark.parametrize(
    "item_type",
    [
        "commandExecution",
        "fileChange",
        "dynamicToolCall",
        "collabAgentToolCall",
        "subAgentActivity",
        "webSearch",
        "imageView",
        "sleep",
        "imageGeneration",
        "hookPrompt",
        "enteredReviewMode",
        "exitedReviewMode",
        "futureUnknownItem",
    ],
)
@pytest.mark.parametrize("method,time_key", [("item/started", "startedAtMs"), ("item/completed", "completedAtMs")])
def test_tool_capability_and_unknown_item_types_fail_closed(
    item_type: str,
    method: str,
    time_key: str,
) -> None:
    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        parse_runtime_notification(
            {
                "method": method,
                "params": {
                    "threadId": "thread-1",
                    "turnId": "turn-1",
                    time_key: 123,
                    "item": {"type": item_type, "id": f"{item_type}-1"},
                },
            }
        )
    assert exc_info.value.code == "runtime_item_type"


def test_runtime_error_is_typed_and_system_secrets_are_removed() -> None:
    event = parse_runtime_notification(
        {
            "method": "error",
            "params": {
                "message": (
                    "MiniMax_API_KEY=server-value "
                    "TRACEUSB_MCP_CAPABILITY=capability-value customer_password=visible"
                )
            },
        },
        secret_values=("server-value", "capability-value"),
    )

    assert isinstance(event, ProtocolError)
    assert event.fatal is True
    assert "MiniMax_API_KEY" not in event.detail
    assert "server-value" not in event.detail
    assert "TRACEUSB_MCP_CAPABILITY" not in event.detail
    assert "capability-value" not in event.detail
    assert "customer_password=visible" in event.detail


def test_non_projection_deltas_are_ignored_but_unknown_methods_fail_closed() -> None:
    assert (
        parse_runtime_notification(
            {
                "method": "item/agentMessage/delta",
                "params": {"threadId": "thread-1", "turnId": "turn-1", "delta": "x"},
            }
        )
        is None
    )
    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        parse_runtime_notification({"method": "future/unknown", "params": {}})
    assert exc_info.value.code == "notification_method"


def test_remote_control_connection_status_is_ignored_by_exact_method_only() -> None:
    # Pinned app-server emits this immediately after initialize. It reports
    # only the app-server remote-control connection state/identity and has no
    # TraceUSB Case, Turn, ToolCall, Evidence, Command, or Audit semantics.
    assert (
        parse_runtime_notification(
            {
                "method": "remoteControl/status/changed",
                "params": {
                    "status": "disabled",
                    "serverName": "traceusb-runtime-probe",
                    "installationId": "installation-probe",
                    "environmentId": None,
                },
            }
        )
        is None
    )

    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        parse_runtime_notification(
            {
                "method": "remoteControl/status/changed/unknown",
                "params": {},
            }
        )
    assert exc_info.value.code == "notification_method"


def test_mcp_server_startup_status_is_ignored_by_exact_method_only() -> None:
    # Pinned app-server maps McpStartupUpdate into this connection telemetry.
    # It reports server startup state, not a domain ToolCall or Tool outcome.
    assert (
        parse_runtime_notification(
            {
                "method": "mcpServer/startupStatus/updated",
                "params": {
                    "threadId": "thread-1",
                    "name": "traceusb",
                    "status": "ready",
                    "error": None,
                    "failureReason": None,
                },
            }
        )
        is None
    )

    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        parse_runtime_notification(
            {
                "method": "mcpServer/startupStatus/updated/unknown",
                "params": {},
            }
        )
    assert exc_info.value.code == "notification_method"


def test_account_rate_limit_telemetry_is_ignored_by_exact_method_only() -> None:
    # Pinned app-server emits this from TokenCountEvent rate-limit metadata.
    # It is provider account telemetry, not TraceUSB investigation state.
    assert (
        parse_runtime_notification(
            {
                "method": "account/rateLimits/updated",
                "params": {
                    "rateLimits": {
                        "limitId": "codex",
                        "limitName": None,
                        "primary": None,
                        "secondary": None,
                        "credits": None,
                        "individualLimit": None,
                        "planType": None,
                        "rateLimitReachedType": None,
                    }
                },
            }
        )
        is None
    )

    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        parse_runtime_notification(
            {
                "method": "account/rateLimits/updated/unknown",
                "params": {},
            }
        )
    assert exc_info.value.code == "notification_method"


def test_malformed_relevant_event_fails_closed_instead_of_inference() -> None:
    with pytest.raises(RuntimeProtocolFailure) as exc_info:
        parse_runtime_notification(
            {
                "method": "item/started",
                "params": {
                    "threadId": "thread-1",
                    "turnId": "turn-1",
                    "startedAtMs": 1,
                    "item": {
                        **_mcp_item(status="inProgress"),
                        "arguments": "not-an-object",
                    },
                },
            }
        )
    assert exc_info.value.code == "mcp_arguments"


def test_secret_redaction_is_system_scoped_and_bounded() -> None:
    value = redact_runtime_secrets(
        "MiniMax_API_KEY: 'secret-key' TRACEUSB_MCP_TOKEN=secret-cap "
        "customer_token=keep customer_password=keep",
        secret_values=("secret-key", "secret-cap"),
    )
    assert "MiniMax_API_KEY" not in value
    assert "TRACEUSB_MCP_TOKEN" not in value
    assert "secret-key" not in value
    assert "secret-cap" not in value
    assert "customer_token=keep" in value
    assert "customer_password=keep" in value
