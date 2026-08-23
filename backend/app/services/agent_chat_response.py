from __future__ import annotations

import hashlib
import hmac
import json
import math
from pathlib import Path
import re
from typing import Any

from app.core.config import get_minimax_api_key_values
from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    InvestigationRun,
    RunStatus,
    ToolCall,
    ToolOutcome,
)
from app.services.cases import safe_case_managed_path
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.runtime_failure_guidance import project_runtime_failure_guidance
from app.services.runtime_failure_taxonomy import safe_runtime_failure_detail
from app.services.runtime_turn_materials import runtime_turn_material_metadata


AGENT_CHAT_SCHEMA_VERSION = "traceusb.agent_chat.v1"
RUNTIME_TURN_SCHEMA_VERSION = "traceusb.agent_turn.v1"
MAX_AGENT_CHAT_TOOL_CALLS = 100
RUNTIME_CONVERSATION_CONTEXT_SCHEMA_VERSION = (
    "traceusb.runtime_conversation_context.v1"
)
_RUNTIME_CONTEXT_TURN_ID_PATTERN = re.compile(
    r"^AGTURN-AGRUN-[0-9a-f]{32}$"
)

_MAPPABLE_RUN_STATUSES = frozenset(
    {
        RunStatus.INTERRUPTED,
        RunStatus.COMPLETED,
        RunStatus.PLANNING_FAILED,
        RunStatus.MAX_STEPS_REACHED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    }
)
_ARTIFACT_REQUIRED_RUN_STATUSES = frozenset(
    {
        RunStatus.COMPLETED,
        RunStatus.MAX_STEPS_REACHED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    }
)


class AgentChatResponseError(RuntimeError):
    pass


def map_runtime_agent_chat_response(
    runtime: RuntimePaths,
    *,
    case_id: str,
    run_id: str,
    conversation_context_count: int | None = None,
    secret_values: tuple[str, ...] = (),
    strict_read_only: bool = False,
) -> dict[str, Any]:
    if conversation_context_count is not None and (
        type(conversation_context_count) is not int
        or conversation_context_count < 0
    ):
        raise ValueError("conversation_context_count must be non-negative.")
    store = SQLiteRuntimeProjectionStore(runtime)
    aggregate = (
        store.get_run_read_only(case_id, run_id)
        if strict_read_only
        else store.get_run(case_id, run_id)
    )
    run = aggregate.run
    if conversation_context_count is None:
        durable_count = run.bootstrap_refs.get("conversation_context_count", 0)
        conversation_context_count = (
            durable_count
            if type(durable_count) is int and durable_count >= 0
            else 0
        )
    if run.status not in _MAPPABLE_RUN_STATUSES:
        raise AgentChatResponseError(
            "Runtime Agent Chat response requires a terminal or interrupted Run."
        )
    terminal_payload, terminal_ref = _terminal_artifact(runtime, run)
    if run.status in _ARTIFACT_REQUIRED_RUN_STATUSES and terminal_payload is None:
        raise AgentChatResponseError(
            "Finalized Runtime Run is missing its terminal artifact."
        )
    if terminal_payload is not None:
        _validate_terminal_payload(terminal_payload, run)
    cancellation_projection = store.get_runtime_cancellation_projection(case_id, run_id)

    steps = sorted(aggregate.steps, key=lambda item: (item.sequence, item.step_id))
    step_by_id = {step.step_id: step for step in steps}
    calls = sorted(
        aggregate.tool_calls,
        key=lambda call: (
            step_by_id[call.step_id].sequence if call.step_id in step_by_id else 0,
            call.attempt_no,
            call.tool_call_id,
        ),
    )
    all_mapped_calls = [
        _map_tool_call(
            call,
            store.get_runtime_outcome(case_id, call.tool_call_id),
        )
        for call in calls
    ]
    mapped_calls = all_mapped_calls[:MAX_AGENT_CHAT_TOOL_CALLS]
    failure_guidance = project_runtime_failure_guidance(aggregate)
    blockers = _dedupe_mappings(
        blocker
        for call in all_mapped_calls
        for blocker in call["blockers"]
    )
    if run.error_code and not blockers:
        safe_code = (
            failure_guidance["code"]
            if failure_guidance is not None
            else "unknown_runtime_failure"
        )
        blockers.append(
            {
                "blocker_id": f"BLOCKER-{run.run_id}",
                "source": "runtime",
                "title": safe_code,
                "message": safe_runtime_failure_detail(
                    run.error_code,
                    fallback="Runtime Turn did not complete.",
                ),
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    evidence_refs = _ordered_unique(
        evidence_id for call in calls for evidence_id in call.evidence_refs
    )
    artifact_refs = _dedupe_mappings(
        artifact.model_dump(mode="json")
        for call in calls
        for artifact in call.artifact_refs
    )
    audit_refs = _ordered_unique(
        [
            *(audit_id for call in calls for audit_id in call.audit_refs),
            *([run.terminal_audit_id] if run.terminal_audit_id else []),
            *(
                terminal_payload.get("audit_refs", [])
                if terminal_payload is not None
                else []
            ),
            *(
                cancellation_projection.get("audit_refs", [])
                if cancellation_projection is not None
                else []
            ),
        ]
    )
    assistant_message = (
        _required_string(terminal_payload, "assistant_message")
        if terminal_payload is not None
        else _interrupted_message(run)
    )
    user_message = (
        _required_string(terminal_payload, "user_message")
        if terminal_payload is not None
        else run.goal
    )
    runtime_context: dict[str, Any] = {
        "run_id": run.run_id,
        "thread_id": run.runtime_thread_id,
        "turn_id": run.runtime_turn_id,
        "status": run.status.value,
    }
    conversation_context_metadata = _conversation_context_metadata(run)
    if conversation_context_metadata is not None:
        if conversation_context_metadata["count"] != conversation_context_count:
            raise AgentChatResponseError(
                "Durable conversation context count conflicts with the response."
            )
        runtime_context["conversation_context"] = conversation_context_metadata
    try:
        turn_materials_metadata = runtime_turn_material_metadata(run.bootstrap_refs)
    except ValueError as exc:
        raise AgentChatResponseError(
            "Durable current-turn material metadata is invalid."
        ) from exc
    if turn_materials_metadata is not None:
        runtime_context["turn_materials"] = turn_materials_metadata

    response: dict[str, Any] = {
        "schema_version": AGENT_CHAT_SCHEMA_VERSION,
        "case_id": case_id,
        "turn_id": f"AGTURN-{run.run_id}",
        "user_message": user_message,
        "assistant_message": assistant_message,
        "plan": [
            {
                "step": step.title,
                "tool_name": step.tool_name,
                "arguments": {},
                "status": step.status.value,
            }
            for step in steps
        ],
        "tool_calls": mapped_calls,
        "evidence_refs": evidence_refs,
        "artifact_refs": artifact_refs,
        "audit_refs": audit_refs,
        "blockers": blockers,
        "next_suggestions": _next_suggestions(run, blockers),
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": {
            "writes_case_db": any(call.side_effects.writes_case_db for call in calls),
            "writes_files": bool(terminal_ref)
            or any(call.side_effects.writes_files for call in calls),
            "writes_audit": bool(run.terminal_audit_id)
            or any(call.side_effects.writes_audit for call in calls),
            "calls_llm": True,
            "executes_commands": any(
                call.side_effects.executes_command for call in calls
            ),
        },
        "planner": {
            "mode": "codex_runtime",
            "calls_llm": True,
            "tool_budget": run.max_steps,
        },
        "conversation_context_count": conversation_context_count,
        "runtime_context": runtime_context,
        "truncated_counts": _truncated_counts(
            terminal_payload,
            total_tool_calls=len(all_mapped_calls),
        ),
    }
    if failure_guidance is not None:
        response["failure_guidance"] = failure_guidance
    if terminal_ref is not None:
        response["turn_artifact"] = terminal_ref
        response["terminal_artifact"] = dict(terminal_ref)

    secrets = tuple(
        dict.fromkeys(
            (
                *get_minimax_api_key_values(config_dir=runtime.config_dir),
                *(value for value in secret_values if value),
            )
        )
    )
    serialized = json.dumps(response, ensure_ascii=False, sort_keys=True)
    if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
        raise AgentChatResponseError(
            "Runtime Agent Chat response contains a protected secret value."
        )
    return response


def _conversation_context_metadata(
    run: InvestigationRun,
) -> dict[str, Any] | None:
    refs = run.bootstrap_refs
    metadata_keys = {
        "conversation_context_schema_version",
        "conversation_context_turn_ids",
        "conversation_context_sha256",
    }
    schema_version = refs.get("conversation_context_schema_version")
    if schema_version is None and not any(key in refs for key in metadata_keys):
        return None
    count = refs.get("conversation_context_count")
    turn_ids = refs.get("conversation_context_turn_ids")
    digest = refs.get("conversation_context_sha256")
    if (
        schema_version != RUNTIME_CONVERSATION_CONTEXT_SCHEMA_VERSION
        or type(count) is not int
        or not 0 <= count <= 3
        or type(turn_ids) is not list
        or len(turn_ids) != count
        or len(set(turn_ids)) != count
        or any(
            type(item) is not str
            or _RUNTIME_CONTEXT_TURN_ID_PATTERN.fullmatch(item) is None
            for item in turn_ids
        )
        or type(digest) is not str
        or re.fullmatch(r"[0-9a-f]{64}", digest) is None
    ):
        raise AgentChatResponseError(
            "Durable conversation context metadata is invalid."
        )
    return {
        "schema_version": schema_version,
        "count": count,
        "turn_ids": list(turn_ids),
        "sha256": digest,
    }


def _terminal_artifact(
    runtime: RuntimePaths,
    run: InvestigationRun,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not run.terminal_artifact_rel_path:
        if run.terminal_artifact_sha256 or run.terminal_audit_id:
            raise AgentChatResponseError(
                "Durable terminal artifact correlation is incomplete."
            )
        return None, None
    if not run.terminal_artifact_sha256 or not run.terminal_audit_id:
        raise AgentChatResponseError("Durable terminal artifact correlation is incomplete.")

    rel_path = Path(run.terminal_artifact_rel_path)
    prefix = Path("cases") / run.case_id
    try:
        case_relative = rel_path.relative_to(prefix)
    except ValueError as exc:
        raise AgentChatResponseError(
            "Durable terminal artifact path is outside the current Case."
        ) from exc
    path = safe_case_managed_path(runtime, run.case_id, case_relative)
    if not io_path(path).is_file():
        raise AgentChatResponseError("Durable terminal artifact is missing.")
    actual_sha256 = _sha256_file(path)
    if not hmac.compare_digest(actual_sha256, run.terminal_artifact_sha256):
        raise AgentChatResponseError("Durable terminal artifact integrity check failed.")
    try:
        payload = json.loads(io_path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AgentChatResponseError("Durable terminal artifact is unreadable.") from exc
    if type(payload) is not dict:
        raise AgentChatResponseError("Durable terminal artifact must be an object.")
    ref = {
        "kind": "agent_turn",
        "abs_path": str(path.resolve()),
        "rel_path": run.terminal_artifact_rel_path,
        "sha256": run.terminal_artifact_sha256,
    }
    return payload, ref


def _validate_terminal_payload(payload: dict[str, Any], run: InvestigationRun) -> None:
    expected = {
        "schema_version": RUNTIME_TURN_SCHEMA_VERSION,
        "case_id": run.case_id,
        "run_id": run.run_id,
        "turn_id": f"AGTURN-{run.run_id}",
        "runtime_thread_id": run.runtime_thread_id,
        "runtime_turn_id": run.runtime_turn_id,
        "status": run.status.value,
    }
    if any(payload.get(key) != value for key, value in expected.items()):
        raise AgentChatResponseError(
            "Durable terminal artifact conflicts with the finalized Run."
        )
    _required_string(payload, "user_message")
    _required_string(payload, "assistant_message")
    audit_refs = payload.get("audit_refs")
    if (
        type(audit_refs) is not list
        or len(audit_refs) > 10
        or any(type(item) is not str or not item or len(item) > 256 for item in audit_refs)
        or audit_refs != list(dict.fromkeys(audit_refs))
    ):
        raise AgentChatResponseError("Durable terminal audit references are invalid.")


def _map_tool_call(
    call: ToolCall,
    outcome: ToolOutcome | None = None,
) -> dict[str, Any]:
    summary = call.result_summary.get("summary")
    result_summary = (
        summary
        if isinstance(summary, str) and summary
        else call.error_detail or call.status.value
    )
    raw_blockers = call.result_summary.get("blockers", [])
    blockers: list[dict[str, Any]] = []
    if type(raw_blockers) is list:
        for index, blocker in enumerate(raw_blockers, start=1):
            if type(blocker) is not dict:
                continue
            code = blocker.get("code")
            reason = blocker.get("reason")
            if not isinstance(code, str) or not isinstance(reason, str):
                continue
            required = blocker.get("required_evidence", [])
            blockers.append(
                {
                    "blocker_id": f"BLOCKER-{call.tool_call_id}-{index:02d}",
                    "source": "runtime_tool",
                    "tool_name": call.tool_name,
                    "title": code,
                    "message": reason,
                    "required_evidence": (
                        required if type(required) is list else []
                    ),
                    "advisory": True,
                    "confirmed_fact": False,
                }
            )
    mapped = {
        "tool_call_id": call.tool_call_id,
        "tool_name": call.tool_name,
        "status": call.status.value,
        "arguments_summary": call.input,
        "result_summary": result_summary,
        "evidence_refs": list(call.evidence_refs),
        "artifact_refs": [
            artifact.model_dump(mode="json") for artifact in call.artifact_refs
        ],
        "audit_refs": list(call.audit_refs),
        "blockers": blockers,
    }
    if call.tool_name == "graph_hypothesis_commit" and outcome is not None:
        details = outcome.details
        node_id = details.get("node_id")
        edge_ids = details.get("edge_ids")
        if (
            outcome.status.value == "completed"
            and isinstance(node_id, str)
            and node_id
            and type(edge_ids) is list
            and all(isinstance(item, str) and item for item in edge_ids)
            and details.get("advisory") is True
            and details.get("confirmed_fact") is False
        ):
            mapped["graph_refs"] = {
                "node_id": node_id,
                "edge_ids": list(edge_ids),
                "classification": "hypothesis",
                "advisory": True,
                "confirmed_fact": False,
            }
    if call.tool_name == "confirmation_request" and outcome is not None:
        confirmation_request = _confirmation_request_projection(call, outcome)
        if confirmation_request is not None:
            mapped["confirmation_request"] = confirmation_request
    if call.tool_name == "pcap_protocol_analyze" and outcome is not None:
        protocol_result = _pcap_protocol_result_projection(call, outcome)
        if protocol_result is not None:
            mapped["pcap_protocol_result"] = protocol_result
    if call.tool_name == "windows_host_collect" and outcome is not None:
        host_result = _windows_host_collection_result_projection(call, outcome)
        if host_result is not None:
            mapped["windows_host_collection_result"] = host_result
    if call.tool_name == "windows_persistence_collect" and outcome is not None:
        persistence_result = (
            _windows_persistence_collection_result_projection(call, outcome)
        )
        if persistence_result is not None:
            mapped["windows_persistence_collection_result"] = persistence_result
    if call.tool_name == "windows_authenticode_analyze" and outcome is not None:
        authenticode_result = _windows_authenticode_result_projection(call, outcome)
        if authenticode_result is not None:
            mapped["windows_authenticode_result"] = authenticode_result
    if call.tool_name == "image_ocr_analyze" and outcome is not None:
        image_ocr_result = _image_ocr_result_projection(call, outcome)
        if image_ocr_result is not None:
            mapped["image_ocr_result"] = image_ocr_result
    if call.tool_name == "registry_hive_analyze" and outcome is not None:
        registry_hive_result = _registry_hive_result_projection(call, outcome)
        if registry_hive_result is not None:
            mapped["registry_hive_result"] = registry_hive_result
    if call.tool_name == "yara_x_scan" and outcome is not None:
        yara_x_result = _yara_x_result_projection(call, outcome)
        if yara_x_result is not None:
            mapped["yara_x_result"] = yara_x_result
    if call.tool_name == "safe_archive_inventory" and outcome is not None:
        archive_result = _safe_archive_inventory_result_projection(call, outcome)
        if archive_result is not None:
            mapped["safe_archive_inventory_result"] = archive_result
    return mapped


def _pcap_protocol_result_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    details = outcome.details
    if details.get("schema_version") != "traceusb.pcap_protocol_analysis.v1":
        return None

    coverage = _bounded_named_scalars(
        details.get("coverage"),
        integer_keys={
            "requested_packet_start",
            "page_packet_start",
            "page_packet_end",
            "page_packet_count",
            "page_size",
            "next_packet_start",
        },
        boolean_keys={
            "has_more",
            "capture_eof_observed",
            "scan_boundary_reached",
            "coverage_complete_for_capture",
            "page_start_beyond_last_packet",
            "page_boundary_may_limit_reassembly",
        },
    )
    page_request = _bounded_named_scalars(
        details.get("page_request"),
        integer_keys={"packet_start", "page_size", "page_end", "read_endpoint"},
        boolean_keys=set(),
    )
    count_sections = {
        "protocols": "protocol_counts",
        "flows": "flow_summary",
        "arp": "arp_observations",
        "icmp": "icmp_summary",
        "dns": "dns_observations",
        "tls": "tls_observations",
        "http": "http_observations",
        "hint_matches": "hint_matches",
    }
    observation_counts: dict[str, int] = {}
    for output_key, details_key in count_sections.items():
        section = details.get(details_key)
        total = section.get("total") if type(section) is dict else None
        if type(total) is int and total >= 0:
            observation_counts[output_key] = total

    raw_limitations = details.get("limitations")
    limitations = (
        [
            item
            for item in raw_limitations[:32]
            if isinstance(item, str) and 0 < len(item) <= 128
        ]
        if type(raw_limitations) is list
        else []
    )
    return {
        "schema_version": "traceusb.pcap_protocol_console_result.v1",
        "status": call.status.value,
        "error_code": outcome.error_code or call.error_code,
        "coverage": coverage,
        "page_request": page_request,
        "observation_counts": observation_counts,
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
    }


def _windows_host_collection_result_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    details = outcome.details
    if details.get("schema_version") != "traceusb.windows_host_collection.v1":
        return None
    raw_sections = details.get("sections")
    sections: list[dict[str, Any]] = []
    if type(raw_sections) is list:
        for raw in raw_sections[:3]:
            if type(raw) is not dict:
                continue
            collector = raw.get("collector")
            status = raw.get("status")
            if collector not in {
                "processes",
                "tcp_connections",
                "services",
            } or status not in {"completed", "failed"}:
                continue
            sections.append(
                {
                    "collector": collector,
                    "status": status,
                    "error_code": _bounded_string(
                        raw.get("error_code"),
                        128,
                    ),
                    "row_limit": _bounded_nonnegative_int(
                        raw.get("row_limit")
                    ),
                    "row_count": _bounded_nonnegative_int(
                        raw.get("row_count")
                    ),
                    "has_more": raw.get("has_more") is True,
                    "evidence_id": _bounded_string(
                        raw.get("evidence_id"),
                        256,
                    ),
                    "source_command_id": _bounded_string(
                        raw.get("source_command_id"),
                        256,
                    ),
                    "source_command_evidence_id": _bounded_string(
                        raw.get("source_command_evidence_id"),
                        256,
                    ),
                }
            )
    coverage = _bounded_named_scalars(
        details.get("coverage"),
        integer_keys={
            "requested_collectors",
            "completed_collectors",
            "failed_collectors",
        },
        boolean_keys={"row_limit_reached", "tcp_only"},
    )
    raw_limitations = details.get("limitations")
    limitations = (
        [
            item
            for item in raw_limitations[:16]
            if isinstance(item, str) and 0 < len(item) <= 128
        ]
        if type(raw_limitations) is list
        else []
    )
    return {
        "schema_version": "traceusb.windows_host_collection_console_result.v1",
        "status": call.status.value,
        "error_code": outcome.error_code or call.error_code,
        "collection_id": _bounded_string(
            details.get("collection_id"),
            128,
        ),
        "host_name": _bounded_string(details.get("host_name"), 255),
        "observed_start": _bounded_string(
            details.get("observed_start"),
            64,
        ),
        "observed_end": _bounded_string(
            details.get("observed_end"),
            64,
        ),
        "collection_status": _bounded_string(
            details.get("collection_status"),
            32,
        ),
        "sections": sections,
        "coverage": coverage,
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "host_compromise_confirmed": False,
        "incident_attribution": False,
        "raw_command_output_returned": False,
    }


def _windows_persistence_collection_result_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    details = outcome.details
    if (
        details.get("schema_version")
        != "traceusb.windows_persistence_collection.v1"
    ):
        return None

    source_types = {
        "scheduled_tasks": "windows_scheduled_tasks",
        "startup_commands": "windows_startup_commands",
        "run_keys": "windows_run_keys",
        "wmi_persistence": "windows_wmi_persistence",
    }
    raw_sections = details.get("sections")
    sections: list[dict[str, Any]] = []
    if type(raw_sections) is list:
        for raw in raw_sections[:4]:
            if type(raw) is not dict:
                continue
            collector = raw.get("collector")
            status = raw.get("status")
            if (
                collector not in source_types
                or status not in {"completed", "failed"}
            ):
                continue
            raw_source_type = raw.get("source_type")
            source_type = (
                raw_source_type
                if raw_source_type == source_types[collector]
                else ""
            )
            sections.append(
                {
                    "collector": collector,
                    "status": status,
                    "error_code": _bounded_string(
                        raw.get("error_code"),
                        128,
                    ),
                    "row_limit": _bounded_nonnegative_int(
                        raw.get("row_limit")
                    ),
                    "row_count": _bounded_nonnegative_int(
                        raw.get("row_count")
                    ),
                    "has_more": raw.get("has_more") is True,
                    "observed_at": _bounded_string(
                        raw.get("observed_at"),
                        64,
                    ),
                    "evidence_id": _bounded_string(
                        raw.get("evidence_id"),
                        256,
                    ),
                    "source_type": source_type,
                    "source_command_id": _bounded_string(
                        raw.get("source_command_id"),
                        256,
                    ),
                    "source_command_evidence_id": _bounded_string(
                        raw.get("source_command_evidence_id"),
                        256,
                    ),
                    "command_audit_id": _bounded_string(
                        raw.get("command_audit_id"),
                        256,
                    ),
                }
            )

    raw_coverage = details.get("coverage")
    coverage: dict[str, Any] = _bounded_named_scalars(
        raw_coverage,
        integer_keys={
            "requested_collectors",
            "completed_collectors",
            "failed_collectors",
        },
        boolean_keys={
            "row_limit_reached",
            "run_keys_loaded_hives_best_effort",
        },
    )
    if (
        type(raw_coverage) is dict
        and raw_coverage.get("wmi_namespace") == r"root\subscription"
    ):
        coverage["wmi_namespace"] = r"root\subscription"

    raw_limitations = details.get("limitations")
    limitations = (
        [
            item
            for item in raw_limitations[:20]
            if isinstance(item, str) and 0 < len(item) <= 128
        ]
        if type(raw_limitations) is list
        else []
    )
    raw_collection_status = details.get("collection_status")
    collection_status = (
        raw_collection_status
        if raw_collection_status in {"completed", "partial", "failed"}
        else ""
    )
    return {
        "schema_version": (
            "traceusb.windows_persistence_collection_console_result.v1"
        ),
        "status": call.status.value,
        "error_code": outcome.error_code or call.error_code,
        "collection_id": _bounded_string(
            details.get("collection_id"),
            128,
        ),
        "host_name": _bounded_string(details.get("host_name"), 255),
        "observed_start": _bounded_string(
            details.get("observed_start"),
            64,
        ),
        "observed_end": _bounded_string(
            details.get("observed_end"),
            64,
        ),
        "collection_status": collection_status,
        "sections": sections,
        "coverage": coverage,
        "limitations": limitations,
        "adopted": details.get("adopted") is True,
        "snapshot_only": True,
        "remote_execution": False,
        "credential_use": False,
        "host_state_changed": False,
        "raw_command_output_returned": False,
        "raw_stderr_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "host_compromise_confirmed": False,
    }


def _windows_authenticode_result_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    details = outcome.details
    if (
        details.get("schema_version")
        != "traceusb.windows_authenticode_analysis.v1"
    ):
        return None

    raw_trust = details.get("trust")
    trust: dict[str, Any] | None = None
    if type(raw_trust) is dict:
        raw_status = raw_trust.get("status")
        status = (
            raw_status
            if raw_status
            in {
                "valid",
                "not_signed",
                "hash_mismatch",
                "untrusted_root",
                "expired",
                "revoked",
                "wrong_usage",
                "explicit_distrust",
                "subject_not_trusted",
                "chain_error",
                "unsupported",
                "trust_error",
            }
            else ""
        )
        raw_hresult = raw_trust.get("hresult")
        hresult = (
            raw_hresult
            if isinstance(raw_hresult, str)
            and re.fullmatch(r"0x[0-9a-f]{8}", raw_hresult)
            else ""
        )
        raw_integrity = raw_trust.get("signature_integrity_valid")
        integrity = (
            raw_integrity if type(raw_integrity) is bool else None
        )
        trust = {
            "status": status,
            "hresult": hresult,
            "signature_present": raw_trust.get("signature_present") is True,
            "signature_integrity_valid": integrity,
            "current_host_trust_accepted": (
                raw_trust.get("current_host_trust_accepted") is True
            ),
        }

    raw_certificate = details.get("signer_certificate")
    certificate: dict[str, Any] | None = None
    if type(raw_certificate) is dict:
        raw_usages = raw_certificate.get("enhanced_key_usages")
        usages: list[dict[str, str]] = []
        if type(raw_usages) is list:
            for raw in raw_usages[:32]:
                if type(raw) is not dict:
                    continue
                oid = _bounded_string(raw.get("oid"), 128)
                name = _bounded_string(raw.get("name"), 512)
                if oid and re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", oid):
                    usages.append({"oid": oid, "name": name})
        certificate = {
            "subject": _bounded_string(raw_certificate.get("subject"), 2048),
            "issuer": _bounded_string(raw_certificate.get("issuer"), 2048),
            "thumbprint_sha1": _bounded_hex_string(
                raw_certificate.get("thumbprint_sha1"),
                40,
            ),
            "certificate_sha256": _bounded_hex_string(
                raw_certificate.get("certificate_sha256"),
                64,
            ),
            "serial_number": _bounded_hex_string(
                raw_certificate.get("serial_number"),
                512,
                exact=False,
            ),
            "not_before_utc": _bounded_string(
                raw_certificate.get("not_before_utc"),
                64,
            ),
            "not_after_utc": _bounded_string(
                raw_certificate.get("not_after_utc"),
                64,
            ),
            "signature_algorithm_oid": _bounded_oid_string(
                raw_certificate.get("signature_algorithm_oid"),
            ),
            "public_key_algorithm_oid": _bounded_oid_string(
                raw_certificate.get("public_key_algorithm_oid"),
            ),
            "enhanced_key_usages": usages,
        }

    raw_engine = details.get("engine")
    engine = (
        {
            "name": _bounded_string(raw_engine.get("name"), 128),
            "powershell_version": _bounded_string(
                raw_engine.get("powershell_version"),
                64,
            ),
            "script_sha256": _bounded_hex_string(
                raw_engine.get("script_sha256"),
                64,
            ),
            "job_object_used": raw_engine.get("job_object_used") is True,
        }
        if type(raw_engine) is dict
        else {}
    )
    coverage = _bounded_named_scalars(
        details.get("coverage"),
        integer_keys=set(),
        boolean_keys={
            "source_evidence_verified_before",
            "source_evidence_verified_after",
            "embedded_signature_checked",
            "catalog_signature_checked",
            "primary_signature_only",
            "network_retrieval_disabled",
            "revocation_checked",
            "current_host_trust_store_used",
            "sample_executed",
            "external_lookup_performed",
        },
    )
    raw_limitations = details.get("limitations")
    limitations = (
        [
            item
            for item in raw_limitations[:20]
            if isinstance(item, str) and 0 < len(item) <= 128
        ]
        if type(raw_limitations) is list
        else []
    )
    return {
        "schema_version": (
            "traceusb.windows_authenticode_console_result.v1"
        ),
        "status": call.status.value,
        "error_code": outcome.error_code or call.error_code,
        "observed_at": _bounded_string(details.get("observed_at"), 64),
        "trust": trust,
        "signer_certificate": certificate,
        "engine": engine,
        "coverage": coverage,
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "external_lookup_performed": False,
        "raw_payload_not_returned": True,
        "host_path_not_returned": True,
    }


def _image_ocr_result_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    details = outcome.details
    if details.get("schema_version") != "traceusb.image_ocr_analysis.v1":
        return None

    evidence_values = details.get("consumed_evidence_ids")
    if type(evidence_values) is not list or not evidence_values:
        evidence_values = details.get("requested_evidence_ids")
    evidence_id = (
        _bounded_string(evidence_values[0], 256)
        if type(evidence_values) is list and evidence_values
        else ""
    )

    raw_engine = details.get("engine")
    engine: dict[str, Any] = {}
    if type(raw_engine) is dict:
        raw_languages = raw_engine.get("available_recognizer_languages")
        engine = {
            "name": _bounded_string(raw_engine.get("name"), 128),
            "powershell_version": _bounded_string(
                raw_engine.get("powershell_version"),
                64,
            ),
            "script_sha256": _bounded_hex_string(
                raw_engine.get("script_sha256"),
                64,
            ),
            "recognizer_language": _bounded_string(
                raw_engine.get("recognizer_language"),
                64,
            ),
            "available_recognizer_languages": (
                [
                    item
                    for item in raw_languages[:32]
                    if isinstance(item, str) and 0 < len(item) <= 64
                ]
                if type(raw_languages) is list
                else []
            ),
            "max_image_dimension": _bounded_nonnegative_int(
                raw_engine.get("max_image_dimension")
            ),
            "job_object_used": raw_engine.get("job_object_used") is True,
        }

    raw_error_languages = details.get("available_recognizer_languages")
    error_languages = (
        [
            item
            for item in raw_error_languages[:32]
            if isinstance(item, str) and 0 < len(item) <= 64
        ]
        if type(raw_error_languages) is list
        else []
    )

    raw_image = details.get("image")
    image: dict[str, Any] | None = None
    if type(raw_image) is dict:
        image_format = _bounded_string(raw_image.get("format"), 16)
        if image_format in {"png", "jpeg"}:
            image = {
                "format": image_format,
                "width": _bounded_nonnegative_int(raw_image.get("width")),
                "height": _bounded_nonnegative_int(raw_image.get("height")),
                "pixel_count": _bounded_nonnegative_int(
                    raw_image.get("pixel_count")
                ),
            }

    raw_chunks = details.get("text_chunks")
    text_chunks = (
        [
            item
            for item in raw_chunks[:32]
            if isinstance(item, str) and len(item) <= 2_000
        ]
        if type(raw_chunks) is list
        else []
    )

    raw_lines = details.get("lines")
    lines: list[dict[str, Any]] = []
    if type(raw_lines) is list:
        for raw_line in raw_lines[:100]:
            if type(raw_line) is not dict:
                continue
            raw_words = raw_line.get("words")
            words: list[dict[str, Any]] = []
            if type(raw_words) is list:
                for raw_word in raw_words[:100]:
                    if type(raw_word) is not dict:
                        continue
                    region = _image_ocr_region_projection(
                        raw_word.get("region")
                    )
                    if region is None:
                        continue
                    words.append(
                        {
                            "word_index": _bounded_nonnegative_int(
                                raw_word.get("word_index")
                            ),
                            "text": _bounded_string(
                                raw_word.get("text"),
                                512,
                            ),
                            "region": region,
                        }
                    )
            lines.append(
                {
                    "line_index": _bounded_nonnegative_int(
                        raw_line.get("line_index")
                    ),
                    "text": _bounded_string(raw_line.get("text"), 2_000),
                    "text_truncated": (
                        raw_line.get("text_truncated") is True
                    ),
                    "region": _image_ocr_region_projection(
                        raw_line.get("region")
                    ),
                    "words": words,
                }
            )

    raw_candidates = details.get("ioc_candidates")
    candidates: list[dict[str, Any]] = []
    if type(raw_candidates) is list:
        for raw in raw_candidates[:100]:
            if type(raw) is not dict:
                continue
            kind = _bounded_string(raw.get("kind"), 16)
            region = _image_ocr_region_projection(raw.get("region"))
            if kind not in {"ipv4", "domain", "url", "hash", "email"}:
                continue
            candidates.append(
                {
                    "candidate_id": _bounded_string(
                        raw.get("candidate_id"),
                        32,
                    ),
                    "kind": kind,
                    "value": _bounded_string(raw.get("value"), 2_000),
                    "line_index": _bounded_nonnegative_int(
                        raw.get("line_index")
                    ),
                    "region": region,
                    "ocr_derived": True,
                    "confirmed_fact": False,
                }
            )

    coverage = _bounded_named_scalars(
        details.get("coverage"),
        integer_keys={
            "image_byte_limit",
            "image_dimension_limit",
            "image_pixel_limit",
            "text_character_limit",
            "line_limit",
            "word_limit",
            "line_word_limit",
        },
        boolean_keys={
            "source_evidence_verified_before",
            "source_evidence_verified_after",
            "network_used",
            "language_or_model_downloaded",
            "raw_image_returned",
        },
    )
    raw_limitations = details.get("limitations")
    limitations = (
        [
            item
            for item in raw_limitations[:20]
            if isinstance(item, str) and 0 < len(item) <= 128
        ]
        if type(raw_limitations) is list
        else []
    )
    raw_angle = details.get("text_angle_degrees")
    text_angle = (
        float(raw_angle)
        if type(raw_angle) in {int, float}
        and not isinstance(raw_angle, bool)
        and math.isfinite(float(raw_angle))
        and -360.0 <= float(raw_angle) <= 360.0
        else None
    )
    return {
        "schema_version": "traceusb.image_ocr_console_result.v1",
        "status": call.status.value,
        "error_code": outcome.error_code or call.error_code,
        "evidence_id": evidence_id,
        "observed_at": _bounded_string(details.get("observed_at"), 64),
        "engine": engine,
        "available_recognizer_languages": error_languages,
        "image": image,
        "text_chunks": text_chunks,
        "text_observed": details.get("text_observed") is True,
        "text_character_count": _bounded_nonnegative_int(
            details.get("text_character_count")
        ),
        "returned_text_character_count": _bounded_nonnegative_int(
            details.get("returned_text_character_count")
        ),
        "text_truncated": details.get("text_truncated") is True,
        "text_angle_degrees": text_angle,
        "line_count": _bounded_nonnegative_int(details.get("line_count")),
        "returned_line_count": _bounded_nonnegative_int(
            details.get("returned_line_count")
        ),
        "lines_truncated": details.get("lines_truncated") is True,
        "word_count": _bounded_nonnegative_int(details.get("word_count")),
        "returned_word_count": _bounded_nonnegative_int(
            details.get("returned_word_count")
        ),
        "words_truncated": details.get("words_truncated") is True,
        "lines": lines,
        "ioc_candidates": candidates,
        "coverage": coverage,
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "network_used": False,
        "raw_image_not_returned": True,
        "host_path_not_returned": True,
        "ocr_text_is_not_original_image_fact": True,
        "ioc_candidates_are_ocr_derived": True,
        "zero_text_is_not_absence_proof": True,
    }


def _image_ocr_region_projection(value: Any) -> dict[str, float] | None:
    if type(value) is not dict:
        return None
    region = {
        key: _bounded_nonnegative_float(value.get(key))
        for key in ("x", "y", "width", "height")
    }
    if any(item is None for item in region.values()):
        return None
    return {
        key: float(item)
        for key, item in region.items()
        if item is not None
    }


def _registry_hive_result_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    details = outcome.details
    if details.get("schema_version") != "traceusb.registry_hive_analysis.v1":
        return None
    requested_ids = details.get("requested_evidence_ids")
    evidence_id = (
        _bounded_string(requested_ids[0], 256)
        if type(requested_ids) is list and requested_ids
        else ""
    )
    raw_requested_paths = details.get("requested_key_paths")
    requested_paths = (
        [
            _bounded_string(value, 512)
            for value in raw_requested_paths[:8]
            if isinstance(value, str) and value
        ]
        if type(raw_requested_paths) is list
        else []
    )
    raw_engine = details.get("engine")
    engine: dict[str, Any] = {}
    if type(raw_engine) is dict:
        for key, limit in (
            ("name", 64),
            ("commit", 64),
            ("engine_commit", 64),
            ("pack_manifest_sha256", 64),
            ("pack_lock_sha256", 64),
            ("helper_sha256", 64),
            ("request_sha256", 64),
        ):
            value = _bounded_string(raw_engine.get(key), limit)
            if value:
                engine[key] = value
        if raw_engine.get("job_object_used") is True:
            engine["job_object_used"] = True
        peak = _bounded_nonnegative_int(
            raw_engine.get("peak_private_commit_bytes")
        )
        if peak is not None:
            engine["peak_private_commit_bytes"] = peak
    else:
        for key, limit in (("engine_commit", 64), ("helper_sha256", 64)):
            value = _bounded_string(details.get(key), limit)
            if value:
                engine[key] = value

    raw_hive = details.get("hive")
    hive: dict[str, Any] | None = None
    if type(raw_hive) is dict:
        hive = {
            "hive_type": _bounded_string(raw_hive.get("hive_type"), 64),
            "format_major": _bounded_nonnegative_int(
                raw_hive.get("format_major")
            ),
            "format_minor": _bounded_nonnegative_int(
                raw_hive.get("format_minor")
            ),
            "primary_file": raw_hive.get("primary_file") is True,
            "sequence1": _bounded_nonnegative_int(raw_hive.get("sequence1")),
            "sequence2": _bounded_nonnegative_int(raw_hive.get("sequence2")),
            "sequence_numbers_match": (
                raw_hive.get("sequence_numbers_match") is True
            ),
            "checksum_valid": raw_hive.get("checksum_valid") is True,
            "recovery_required_header": (
                raw_hive.get("recovery_required_header") is True
            ),
            "recovery_required_data": (
                raw_hive.get("recovery_required_data") is True
            ),
            "base_hive_may_be_stale_or_inconsistent": (
                raw_hive.get("base_hive_may_be_stale_or_inconsistent")
                is True
            ),
            "transaction_logs_applied": False,
            "modification_time_utc": _bounded_string(
                raw_hive.get("modification_time_utc"),
                64,
            ),
        }

    raw_keys = details.get("keys")
    keys: list[dict[str, Any]] = []
    if type(raw_keys) is list:
        for raw_key in raw_keys[:8]:
            if type(raw_key) is not dict:
                continue
            raw_values = raw_key.get("values")
            values: list[dict[str, Any]] = []
            if type(raw_values) is list:
                for raw_value in raw_values[:64]:
                    if type(raw_value) is not dict:
                        continue
                    kind = _bounded_string(raw_value.get("kind"), 32)
                    if kind not in {
                        "string",
                        "multi_string",
                        "integer",
                        "boolean",
                        "binary",
                        "opaque",
                    }:
                        continue
                    data: Any = None
                    if kind == "string":
                        data = _bounded_string(raw_value.get("data"), 2_048)
                    elif kind == "multi_string":
                        raw_multi = raw_value.get("data")
                        data = (
                            [
                                _bounded_string(item, 512)
                                for item in raw_multi[:32]
                                if isinstance(item, str)
                            ]
                            if type(raw_multi) is list
                            else []
                        )
                    elif kind == "integer" and type(raw_value.get("data")) is int:
                        data = raw_value["data"]
                    elif kind == "boolean" and type(raw_value.get("data")) is bool:
                        data = raw_value["data"]
                    values.append(
                        {
                            "name": _bounded_string(
                                raw_value.get("name"),
                                512,
                            ),
                            "name_truncated": (
                                raw_value.get("name_truncated") is True
                            ),
                            "type_code": _bounded_nonnegative_int(
                                raw_value.get("type_code")
                            ),
                            "type_name": _bounded_string(
                                raw_value.get("type_name"),
                                64,
                            ),
                            "kind": kind,
                            "data": data,
                            "data_length": _bounded_nonnegative_int(
                                raw_value.get("data_length")
                            ),
                            "data_sha256": _bounded_string(
                                raw_value.get("data_sha256"),
                                64,
                            ),
                            "truncated": raw_value.get("truncated") is True,
                        }
                    )
            raw_subkeys = raw_key.get("direct_subkeys")
            direct_subkeys = (
                [
                    _bounded_string(item, 512)
                    for item in raw_subkeys[:64]
                    if isinstance(item, str)
                ]
                if type(raw_subkeys) is list
                else []
            )
            keys.append(
                {
                    "requested_path": _bounded_string(
                        raw_key.get("requested_path"),
                        512,
                    ),
                    "found": raw_key.get("found") is True,
                    "last_write_time_utc": _bounded_string(
                        raw_key.get("last_write_time_utc"),
                        64,
                    ),
                    "total_subkey_count": _bounded_nonnegative_int(
                        raw_key.get("total_subkey_count")
                    ),
                    "returned_subkey_count": _bounded_nonnegative_int(
                        raw_key.get("returned_subkey_count")
                    ),
                    "subkeys_truncated": (
                        raw_key.get("subkeys_truncated") is True
                    ),
                    "direct_subkeys": direct_subkeys,
                    "total_value_count": _bounded_nonnegative_int(
                        raw_key.get("total_value_count")
                    ),
                    "returned_value_count": _bounded_nonnegative_int(
                        raw_key.get("returned_value_count")
                    ),
                    "values_truncated": (
                        raw_key.get("values_truncated") is True
                    ),
                    "values": values,
                }
            )

    raw_candidates = details.get("ioc_candidates")
    candidates: list[dict[str, Any]] = []
    if type(raw_candidates) is list:
        for raw in raw_candidates[:100]:
            if type(raw) is not dict:
                continue
            kind = _bounded_string(raw.get("kind"), 16)
            if kind not in {"ipv4", "domain", "url", "hash", "email"}:
                continue
            multi_index = raw.get("multi_string_index")
            candidates.append(
                {
                    "candidate_id": _bounded_string(
                        raw.get("candidate_id"),
                        32,
                    ),
                    "kind": kind,
                    "value": _bounded_string(raw.get("value"), 2_048),
                    "key_path": _bounded_string(
                        raw.get("key_path"),
                        512,
                    ),
                    "value_name": _bounded_string(
                        raw.get("value_name"),
                        512,
                    ),
                    "multi_string_index": (
                        _bounded_nonnegative_int(multi_index)
                        if multi_index is not None
                        else None
                    ),
                    "registry_string_derived": True,
                    "confirmed_fact": False,
                }
            )

    coverage = _bounded_named_scalars(
        details.get("coverage"),
        integer_keys={
            "requested_key_count",
            "found_key_count",
            "key_limit",
            "direct_subkey_limit_per_key",
            "value_limit_per_key",
            "total_value_limit",
            "ioc_candidate_limit",
        },
        boolean_keys={
            "source_evidence_verified_before",
            "source_evidence_verified_after",
            "tool_pack_verified_before",
            "tool_pack_verified_after",
            "helper_verified_before",
            "helper_verified_after",
            "request_verified_before",
            "request_verified_after",
            "transaction_logs_applied",
            "base_hive_may_be_stale_or_inconsistent",
            "network_used",
            "raw_hive_returned",
        },
    )
    raw_limitations = details.get("limitations")
    limitations = (
        [
            item
            for item in raw_limitations[:20]
            if isinstance(item, str) and 0 < len(item) <= 128
        ]
        if type(raw_limitations) is list
        else []
    )
    raw_gate_warnings = details.get("gate_warnings")
    gate_warnings = (
        [
            _bounded_string(item, 256)
            for item in raw_gate_warnings[:20]
            if isinstance(item, str)
        ]
        if type(raw_gate_warnings) is list
        else []
    )
    return {
        "schema_version": "traceusb.registry_hive_console_result.v1",
        "status": call.status.value,
        "error_code": outcome.error_code or call.error_code,
        "evidence_id": evidence_id,
        "requested_key_paths": requested_paths,
        "observed_at": _bounded_string(details.get("observed_at"), 64),
        "engine": engine,
        "hive": hive,
        "keys": keys,
        "ioc_candidates": candidates,
        "coverage": coverage,
        "limitations": limitations,
        "gate_warnings": gate_warnings,
        "captured_stdout_bytes": _bounded_nonnegative_int(
            details.get("captured_stdout_bytes")
        ),
        "captured_stderr_bytes": _bounded_nonnegative_int(
            details.get("captured_stderr_bytes")
        ),
        "peak_private_commit_bytes": _bounded_nonnegative_int(
            details.get("peak_private_commit_bytes")
        ),
        "partial_result_returned": False,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "persistence_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "network_used": False,
        "transaction_logs_applied": False,
        "raw_hive_not_returned": True,
        "raw_binary_values_not_returned": True,
        "host_path_not_returned": True,
        "internal_hive_path_not_returned": True,
        "missing_key_is_not_absence_proof": True,
        "registry_observation_is_not_malware_verdict": True,
    }


def _yara_x_result_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    details = outcome.details
    if details.get("schema_version") != "traceusb.yara_x_scan.v1":
        return None

    requested_ids = details.get("requested_evidence_ids")
    sample_evidence_id = ""
    ruleset_evidence_id = ""
    if type(requested_ids) is list:
        if requested_ids:
            sample_evidence_id = _bounded_string(requested_ids[0], 256)
        if len(requested_ids) > 1:
            ruleset_evidence_id = _bounded_string(requested_ids[1], 256)

    raw_sample = details.get("sample")
    sample: dict[str, Any] | None = None
    if type(raw_sample) is dict:
        sample = {
            "evidence_id": (
                _bounded_string(raw_sample.get("evidence_id"), 256)
                or sample_evidence_id
            ),
            "size": _bounded_nonnegative_int(raw_sample.get("size")),
            "sha256": _bounded_hex_string(raw_sample.get("sha256"), 64),
        }

    raw_ruleset = details.get("ruleset")
    ruleset: dict[str, Any] | None = None
    if type(raw_ruleset) is dict:
        raw_source = raw_ruleset.get("source")
        source: dict[str, str] = {}
        if type(raw_source) is dict:
            source = {
                "kind": _bounded_string(raw_source.get("kind"), 64),
                "uri": _bounded_string(raw_source.get("uri"), 2_048),
                "revision": _bounded_string(raw_source.get("revision"), 128),
                "provenance_status": _bounded_string(
                    raw_source.get("provenance_status"),
                    128,
                ),
            }
        raw_license = raw_ruleset.get("license")
        license_metadata: dict[str, Any] = {}
        if type(raw_license) is dict:
            license_metadata = {
                "expression": _bounded_string(
                    raw_license.get("expression"),
                    128,
                ),
                "review_status": _bounded_string(
                    raw_license.get("review_status"),
                    128,
                ),
                "sha256": _bounded_hex_string(
                    raw_license.get("sha256"),
                    64,
                ),
                "redistribution_in_traceusb": False,
            }
        raw_compile_policy = raw_ruleset.get("compile_policy")
        imported_modules: list[str] = []
        if type(raw_compile_policy) is dict:
            raw_modules = raw_compile_policy.get("imported_modules")
            if type(raw_modules) is list:
                imported_modules = [
                    item
                    for item in raw_modules[:16]
                    if isinstance(item, str) and 0 < len(item) <= 32
                ]
        ruleset = {
            "evidence_id": (
                _bounded_string(raw_ruleset.get("evidence_id"), 256)
                or ruleset_evidence_id
            ),
            "pack_size": _bounded_nonnegative_int(
                raw_ruleset.get("pack_size")
            ),
            "pack_sha256": _bounded_hex_string(
                raw_ruleset.get("pack_sha256"),
                64,
            ),
            "name": _bounded_string(raw_ruleset.get("name"), 128),
            "version": _bounded_string(raw_ruleset.get("version"), 64),
            "namespace": _bounded_string(raw_ruleset.get("namespace"), 128),
            "source": source,
            "license": license_metadata,
            "compile_policy": {
                "includes_allowed": False,
                "external_variables_allowed": False,
                "module_data_allowed": False,
                "imported_modules": imported_modules,
            },
            "rule_file_count": _bounded_nonnegative_int(
                raw_ruleset.get("rule_file_count")
            ),
            "total_rule_bytes": _bounded_nonnegative_int(
                raw_ruleset.get("total_rule_bytes")
            ),
            "payload_files_manifest_sha256": _bounded_hex_string(
                raw_ruleset.get("payload_files_manifest_sha256"),
                64,
            ),
            "operator_declaration_only": True,
            "license_legality_not_verified": True,
        }

    raw_engine = details.get("engine")
    engine: dict[str, Any] = {}
    if type(raw_engine) is dict:
        for key, limit in (
            ("name", 64),
            ("version", 32),
            ("tag", 32),
            ("source_commit", 64),
            ("pack_manifest_sha256", 64),
        ):
            value = _bounded_string(raw_engine.get(key), limit)
            if value:
                engine[key] = value
    else:
        pack_digest = _bounded_hex_string(
            details.get("pack_manifest_sha256"),
            64,
        )
        if pack_digest:
            engine["pack_manifest_sha256"] = pack_digest
    engine.update(
        {
            "binary_authenticode_signed": False,
            "public_binary_ready": False,
            "transitive_dependency_license_review_complete": False,
            "network_required": False,
        }
    )

    raw_matches = (
        details.get("matches")
        if call.status.value == "completed"
        and details.get("content_type") == "yara_x_scan"
        else []
    )
    matches: list[dict[str, Any]] = []
    if type(raw_matches) is list:
        for raw_rule in raw_matches[:256]:
            if type(raw_rule) is not dict:
                continue
            identifier = _bounded_string(raw_rule.get("identifier"), 128)
            namespace = _bounded_string(raw_rule.get("namespace"), 128)
            if not identifier or not namespace:
                continue
            raw_tags = raw_rule.get("tags")
            tags = (
                [
                    item
                    for item in raw_tags[:16]
                    if isinstance(item, str) and 0 < len(item) <= 128
                ]
                if type(raw_tags) is list
                else []
            )
            raw_meta = raw_rule.get("meta")
            meta: list[dict[str, Any]] = []
            if type(raw_meta) is list:
                for raw_item in raw_meta[:64]:
                    if type(raw_item) is not dict:
                        continue
                    key = _bounded_string(raw_item.get("key"), 128)
                    value = raw_item.get("value")
                    if not key or type(value) not in {str, int, bool}:
                        continue
                    if isinstance(value, str) and len(value) > 2_048:
                        continue
                    meta.append({"key": key, "value": value})
            raw_strings = raw_rule.get("strings")
            strings: list[dict[str, Any]] = []
            if type(raw_strings) is list:
                for raw_string in raw_strings[:128]:
                    if type(raw_string) is not dict:
                        continue
                    string_identifier = _bounded_string(
                        raw_string.get("identifier"),
                        128,
                    )
                    if not string_identifier:
                        continue
                    strings.append(
                        {
                            "identifier": string_identifier,
                            "offset": _bounded_nonnegative_int(
                                raw_string.get("offset")
                            ),
                            "match_length": _bounded_nonnegative_int(
                                raw_string.get("match_length")
                            ),
                            "matched_bytes_returned": False,
                        }
                    )
            matches.append(
                {
                    "identifier": identifier,
                    "namespace": namespace,
                    "tags": tags,
                    "meta": meta,
                    "strings": strings,
                }
            )

    coverage: dict[str, Any] = _bounded_named_scalars(
        details.get("coverage"),
        integer_keys={
            "sample_bytes",
            "rule_source_file_count",
            "rule_source_total_bytes",
            "max_matches_per_pattern",
            "matching_rule_limit",
            "string_occurrence_limit",
            "captured_stdout_bytes",
            "captured_stderr_bytes",
            "peak_private_commit_bytes",
        },
        boolean_keys={
            "include_allowed",
            "external_variables_used",
            "module_data_used",
            "match_bytes_returned",
            "sample_scan_complete",
            "result_truncated",
            "job_object_used",
        },
    )
    raw_coverage = details.get("coverage")
    if type(raw_coverage) is dict:
        for key in ("sample_sha256", "ruleset_pack_sha256"):
            digest = _bounded_hex_string(raw_coverage.get(key), 64)
            if digest:
                coverage[key] = digest
        namespace = _bounded_string(raw_coverage.get("namespace"), 128)
        if namespace:
            coverage["namespace"] = namespace
        raw_modules = raw_coverage.get("imported_modules")
        if type(raw_modules) is list:
            coverage["imported_modules"] = [
                item
                for item in raw_modules[:16]
                if isinstance(item, str) and 0 < len(item) <= 32
            ]

    raw_limitations = details.get("limitations")
    limitations = (
        [
            item
            for item in raw_limitations[:20]
            if isinstance(item, str) and 0 < len(item) <= 160
        ]
        if type(raw_limitations) is list
        else []
    )
    raw_gate_warnings = details.get("gate_warnings")
    gate_warnings = (
        [
            _bounded_string(item, 256)
            for item in raw_gate_warnings[:20]
            if isinstance(item, str)
        ]
        if type(raw_gate_warnings) is list
        else []
    )
    return {
        "schema_version": "traceusb.yara_x_console_result.v1",
        "status": call.status.value,
        "error_code": outcome.error_code or call.error_code,
        "sample_evidence_id": sample_evidence_id,
        "ruleset_evidence_id": ruleset_evidence_id,
        "sample": sample,
        "ruleset": ruleset,
        "engine": engine,
        "matching_rule_count": len(matches),
        "matches": matches,
        "coverage": coverage,
        "limitations": limitations,
        "gate_warnings": gate_warnings,
        "ruleset_pack_sha256": _bounded_hex_string(
            details.get("ruleset_pack_sha256"),
            64,
        ),
        "captured_stdout_bytes": _bounded_nonnegative_int(
            details.get("captured_stdout_bytes")
        ),
        "captured_stderr_bytes": _bounded_nonnegative_int(
            details.get("captured_stderr_bytes")
        ),
        "peak_private_commit_bytes": _bounded_nonnegative_int(
            details.get("peak_private_commit_bytes")
        ),
        "partial_results_discarded": (
            details.get("partial_results_discarded") is True
        ),
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "network_used": False,
        "external_lookup_performed": False,
        "raw_sample_not_returned": True,
        "raw_rules_not_returned": True,
        "matched_bytes_not_returned": True,
        "host_path_not_returned": True,
        "rule_match_is_not_malware_verdict": True,
        "no_match_is_not_safety_or_absence_proof": True,
        "ruleset_provenance_is_operator_declaration": True,
        "license_legality_not_verified": True,
        "partial_result_returned": False,
    }


def _safe_archive_inventory_result_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    details = outcome.details
    if details.get("schema_version") != "traceusb.safe_archive_inventory.v2":
        return None

    evidence_values = details.get("consumed_evidence_ids")
    if type(evidence_values) is not list or not evidence_values:
        evidence_values = details.get("requested_evidence_ids")
    evidence_id = (
        _bounded_string(evidence_values[0], 256)
        if type(evidence_values) is list and evidence_values
        else ""
    )

    raw_archive = details.get("archive")
    archive: dict[str, Any] = {}
    if type(raw_archive) is dict:
        archive = {
            "format": _bounded_string(raw_archive.get("format"), 32),
            **_bounded_named_scalars(
                raw_archive,
                integer_keys={
                    "member_count",
                    "file_count",
                    "directory_count",
                    "link_member_count",
                    "encrypted_member_count",
                    "nested_archive_candidate_count",
                    "unsafe_path_member_count",
                    "unsupported_compression_member_count",
                    "prefix_bytes",
                    "local_header_consistent_member_count",
                    "local_header_inconsistent_member_count",
                    "member_extent_overlap_count",
                    "data_descriptor_member_count",
                    "total_compressed_bytes",
                    "total_uncompressed_bytes",
                },
                boolean_keys={"zip64", "unbounded_compression_ratio_observed"},
            ),
            "max_compression_ratio": _bounded_nonnegative_float(
                raw_archive.get("max_compression_ratio")
            ),
        }
        raw_collision_counts = raw_archive.get("collision_group_counts")
        archive["collision_group_counts"] = _bounded_named_scalars(
            raw_collision_counts,
            integer_keys={"exact_duplicate", "casefold", "unicode_nfc"},
            boolean_keys=set(),
        )

    raw_members = details.get("members")
    members: list[dict[str, Any]] = []
    if type(raw_members) is list:
        for raw in raw_members[:40]:
            if type(raw) is not dict:
                continue
            entry_kind = raw.get("entry_kind")
            if entry_kind not in {"file", "directory", "link"}:
                continue
            raw_method = raw.get("compression_method")
            method = (
                {
                    "code": _bounded_nonnegative_int(raw_method.get("code")),
                    "name": _bounded_string(raw_method.get("name"), 64),
                    "supported_by_v1": (
                        raw_method.get("supported_by_v1") is True
                    ),
                }
                if type(raw_method) is dict
                else {"code": 0, "name": "", "supported_by_v1": False}
            )
            raw_issues = raw.get("path_issues")
            path_issues = (
                [
                    item
                    for item in raw_issues[:16]
                    if isinstance(item, str) and 0 < len(item) <= 128
                ]
                if type(raw_issues) is list
                else []
            )
            raw_local_header = raw.get("local_header")
            local_header_status = ""
            local_header_issues: list[str] = []
            uses_data_descriptor = False
            if type(raw_local_header) is dict:
                raw_local_status = raw_local_header.get("status")
                if raw_local_status in {"consistent", "inconsistent"}:
                    local_header_status = raw_local_status
                raw_local_issues = raw_local_header.get("issues")
                allowed_local_issues = {
                    "local_header_offset_invalid",
                    "local_header_truncated",
                    "local_header_signature_invalid",
                    "local_flag_bits_mismatch",
                    "local_compression_method_mismatch",
                    "local_filename_mismatch",
                    "local_crc32_mismatch",
                    "local_compressed_size_mismatch",
                    "local_uncompressed_size_mismatch",
                    "compressed_data_range_invalid",
                    "duplicate_local_header_offset",
                    "member_extent_overlap",
                }
                if type(raw_local_issues) is list:
                    local_header_issues = [
                        item
                        for item in raw_local_issues[:12]
                        if item in allowed_local_issues
                    ]
                uses_data_descriptor = (
                    raw_local_header.get("uses_data_descriptor") is True
                )
            members.append(
                {
                    "index": _bounded_nonnegative_int(raw.get("index")),
                    "normalized_path": _bounded_string(
                        raw.get("normalized_path"),
                        1_024,
                    ),
                    "entry_kind": entry_kind,
                    "compressed_size": _bounded_nonnegative_int(
                        raw.get("compressed_size")
                    ),
                    "uncompressed_size": _bounded_nonnegative_int(
                        raw.get("uncompressed_size")
                    ),
                    "compression_ratio": _bounded_nonnegative_float(
                        raw.get("compression_ratio")
                    ),
                    "compression_ratio_unbounded": (
                        raw.get("compression_ratio_unbounded") is True
                    ),
                    "compression_method": method,
                    "crc32": (
                        raw.get("crc32")
                        if isinstance(raw.get("crc32"), str)
                        and re.fullmatch(r"[0-9a-f]{8}", raw["crc32"])
                        else ""
                    ),
                    "encrypted": raw.get("encrypted") is True,
                    "nested_archive_candidate": (
                        raw.get("nested_archive_candidate") is True
                    ),
                    "path_issues": path_issues,
                    "exact_duplicate": raw.get("exact_duplicate") is True,
                    "casefold_collision": (
                        raw.get("casefold_collision") is True
                    ),
                    "unicode_nfc_collision": (
                        raw.get("unicode_nfc_collision") is True
                    ),
                    "local_header": {
                        "status": local_header_status,
                        "issues": local_header_issues,
                        "uses_data_descriptor": uses_data_descriptor,
                    },
                }
            )

    coverage = _bounded_named_scalars(
        details.get("coverage"),
        integer_keys={
            "members_total",
            "members_returned",
            "collision_groups_total",
            "collision_groups_returned",
            "local_headers_scanned",
            "local_header_name_bytes_read",
            "local_header_bytes_read",
            "local_extra_bytes_skipped",
            "local_header_read_limit_bytes",
        },
        boolean_keys={
            "central_directory_complete",
            "members_truncated",
            "collision_groups_truncated",
            "declared_expansion_threshold_exceeded",
            "local_headers_complete",
            "local_headers_consistent",
            "local_headers_validated",
            "member_content_read",
            "crc_verified",
            "nested_members_opened",
        },
    )
    raw_policy = details.get("extraction_policy")
    extraction_policy: dict[str, Any] = {
        "blocked": False,
        "reason_codes": [],
        "safe_to_extract_confirmed": False,
    }
    if type(raw_policy) is dict:
        raw_reasons = raw_policy.get("reason_codes")
        extraction_policy = {
            "blocked": raw_policy.get("blocked") is True,
            "reason_codes": (
                [
                    item
                    for item in raw_reasons[:16]
                    if isinstance(item, str) and 0 < len(item) <= 128
                ]
                if type(raw_reasons) is list
                else []
            ),
            "safe_to_extract_confirmed": False,
        }
    raw_limitations = details.get("limitations")
    limitations = (
        [
            item
            for item in raw_limitations[:16]
            if isinstance(item, str) and 0 < len(item) <= 128
        ]
        if type(raw_limitations) is list
        else []
    )
    return {
        "schema_version": "traceusb.safe_archive_inventory_console_result.v2",
        "status": call.status.value,
        "error_code": outcome.error_code or call.error_code,
        "evidence_id": evidence_id,
        "archive": archive,
        "members": members,
        "coverage": coverage,
        "extraction_policy": extraction_policy,
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "member_content_read": False,
        "members_extracted": False,
    }


def _bounded_string(value: Any, maximum: int) -> str:
    return value if isinstance(value, str) and len(value) <= maximum else ""


def _bounded_hex_string(
    value: Any,
    maximum: int,
    *,
    exact: bool = True,
) -> str:
    text = _bounded_string(value, maximum)
    if not text or re.fullmatch(r"[0-9a-f]+", text) is None:
        return ""
    if exact and len(text) != maximum:
        return ""
    return text


def _bounded_oid_string(value: Any) -> str:
    text = _bounded_string(value, 128)
    return text if re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", text) else ""


def _bounded_nonnegative_int(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


def _bounded_nonnegative_float(value: Any) -> float | None:
    if (
        type(value) in {int, float}
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= 0
    ):
        return float(value)
    return None


def _bounded_named_scalars(
    value: Any,
    *,
    integer_keys: set[str],
    boolean_keys: set[str],
) -> dict[str, int | bool | None]:
    if type(value) is not dict:
        return {}
    result: dict[str, int | bool | None] = {}
    for key in sorted(integer_keys | boolean_keys):
        item = value.get(key)
        if key in integer_keys and (
            item is None or (type(item) is int and item >= 0)
        ):
            result[key] = item
        elif key in boolean_keys and type(item) is bool:
            result[key] = item
    return result


def _confirmation_request_projection(
    call: ToolCall,
    outcome: ToolOutcome,
) -> dict[str, Any] | None:
    value = outcome.details.get("confirmation")
    if (
        outcome.status.value != "completed"
        or outcome.details.get("content_type")
        != "operator_confirmation_request"
        or type(value) is not dict
        or value.get("schema_version") != "traceusb.runtime_confirmation.v1"
        or value.get("status") != "pending"
        or value.get("source_run_id") != call.run_id
        or value.get("source_tool_call_id") != call.tool_call_id
        or value.get("advisory_only") is not True
        or value.get("confirmed_fact") is not False
        or value.get("workflow_state_not_confirmed_fact") is not True
    ):
        return None
    confirmation_id = value.get("confirmation_id")
    question = value.get("question")
    context = value.get("context")
    requested_action = value.get("requested_action")
    request_audit_id = value.get("request_audit_id")
    evidence_ids = value.get("evidence_ids")
    if (
        not isinstance(confirmation_id, str)
        or re.fullmatch(r"CONF-[0-9A-F]{24}", confirmation_id) is None
        or not isinstance(question, str)
        or not question
        or len(question) > 1_000
        or not isinstance(context, str)
        or len(context) > 2_000
        or not isinstance(requested_action, str)
        or not requested_action
        or len(requested_action) > 2_000
        or not isinstance(request_audit_id, str)
        or not request_audit_id
        or type(evidence_ids) is not list
        or len(evidence_ids) > 20
        or any(not isinstance(item, str) or not item for item in evidence_ids)
        or len(evidence_ids) != len(set(evidence_ids))
        or request_audit_id
        != f"AUD-CONF-REQ-{confirmation_id.removeprefix('CONF-')}"
        or evidence_ids != list(call.evidence_refs)
        or evidence_ids != list(outcome.evidence_refs)
        or list(call.audit_refs) != [request_audit_id]
        or list(outcome.audit_refs) != [request_audit_id]
    ):
        return None
    return {
        "schema_version": value.get("schema_version"),
        "confirmation_id": confirmation_id,
        "status": "pending",
        "question": question,
        "context": context,
        "requested_action": requested_action,
        "evidence_ids": list(evidence_ids),
        "source_run_id": call.run_id,
        "source_tool_call_id": call.tool_call_id,
        "request_audit_id": request_audit_id,
        "advisory_only": True,
        "confirmed_fact": False,
        "workflow_state_not_confirmed_fact": True,
    }


def _interrupted_message(run: InvestigationRun) -> str:
    detail = safe_runtime_failure_detail(
        run.error_code,
        fallback="Runtime Turn did not complete.",
    )
    return f"Runtime Turn 未完成：{detail}"


def _next_suggestions(
    run: InvestigationRun,
    blockers: list[dict[str, Any]],
) -> list[str]:
    if run.error_code:
        return [
            "查看 Runtime status 与 Audit，确认失败边界。",
            "处理 blocker 后显式发起新的调查 Turn；不要自动重放未知 Command。",
        ]
    if blockers:
        return [
            "补充 blocker 所需 Evidence 后继续调查。",
            "在 Evidence inspector 中复核当前 Tool outcome。",
        ]
    return [
        "复核本轮 Evidence ID、Tool trace 与 terminal artifact。",
        "针对未解决 hypothesis 继续发起下一轮调查。",
    ]


def _truncated_counts(
    payload: dict[str, Any] | None,
    *,
    total_tool_calls: int,
) -> dict[str, int]:
    expected_tool_calls = max(0, total_tool_calls - MAX_AGENT_CHAT_TOOL_CALLS)
    if payload is None:
        return {"tool_calls": expected_tool_calls}
    value = payload.get("truncated_counts", {})
    if type(value) is not dict:
        raise AgentChatResponseError("Terminal truncation metadata is invalid.")
    result: dict[str, int] = {}
    for key, count in value.items():
        if type(key) is not str or type(count) is not int or count < 0:
            raise AgentChatResponseError("Terminal truncation metadata is invalid.")
        result[key] = count
    if result.get("tool_calls", 0) != expected_tool_calls:
        raise AgentChatResponseError(
            "Terminal truncation metadata conflicts with the durable Run."
        )
    result.setdefault("tool_calls", expected_tool_calls)
    return result


def _required_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise AgentChatResponseError(f"Terminal artifact {key} is invalid.")
    return value


def _ordered_unique(values) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _dedupe_mappings(values) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in values:
        marker = json.dumps(value, ensure_ascii=False, sort_keys=True)
        if marker not in seen:
            seen.add(marker)
            result.append(value)
    return result


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with io_path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


__all__ = [
    "AGENT_CHAT_SCHEMA_VERSION",
    "AgentChatResponseError",
    "MAX_AGENT_CHAT_TOOL_CALLS",
    "map_runtime_agent_chat_response",
]
