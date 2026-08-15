from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    InvestigationRun,
    InvestigationStep,
    ToolCall,
)
from app.services.cases import safe_case_managed_path


CANCEL_REQUEST_AUDIT_ACTION = "agent.runtime.cancel.requested"
CANCEL_DISPOSITION_AUDIT_ACTION = "agent.runtime.cancel.disposition"
CANCEL_REQUEST_SCHEMA_VERSION = "traceusb.agent_run_cancel.v1"
CANCEL_STATE_SCHEMA_VERSION = "traceusb.runtime_cancellation.v1"
RUNTIME_TURN_SCHEMA_VERSION = "traceusb.agent_turn.v1"


def cancel_request_audit_id(case_id: str, run_id: str) -> str:
    digest = hashlib.sha256(f"{case_id}|{run_id}".encode("utf-8")).hexdigest()[:24]
    return f"AUD-AGCANCEL-{digest}"


def cancel_disposition_audit_id(request_audit_id: str, disposition: str) -> str:
    digest = hashlib.sha256(
        f"{request_audit_id}|{disposition}".encode("utf-8")
    ).hexdigest()[:24]
    return f"AUD-AGCANCEL-DISP-{digest}"


def cancel_request_details(case_id: str, run_id: str) -> dict[str, Any]:
    return {
        "schema_version": CANCEL_REQUEST_SCHEMA_VERSION,
        "case_id": case_id,
        "run_id": run_id,
        "source": "operator",
        "automatic_replay": False,
    }


def cancel_disposition_details(
    case_id: str,
    run_id: str,
    *,
    request_audit_id: str,
    disposition: str,
    active_child_ids: list[str],
    active_side_effecting_child: bool,
    error_code: str,
) -> dict[str, Any]:
    return {
        "schema_version": CANCEL_STATE_SCHEMA_VERSION,
        "case_id": case_id,
        "run_id": run_id,
        "source": "operator",
        "request_audit_id": request_audit_id,
        "disposition": disposition,
        "active_child_ids": sorted(set(active_child_ids))[:10],
        "active_side_effecting_child": bool(active_side_effecting_child),
        "error_code": error_code,
        "retry_allowed": False,
        "automatic_replay": False,
        "confirmed_fact": False,
    }


def validate_cancel_disposition_details(
    details: Any,
    *,
    case_id: str,
    run_id: str,
    request_audit_id: str,
    disposition_audit_id: str,
) -> dict[str, Any]:
    """Validate the durable disposition identity without trusting its payload.

    Cancellation projections are replayed by GET/list and by duplicate POSTs.
    They therefore need the same deterministic identity checks as the write path;
    merely checking the disposition string would allow a foreign or altered Audit
    row to be adopted as the result of the current request.
    """

    if type(details) is not dict:
        raise ValueError("Runtime cancellation disposition must be a JSON object.")
    expected_keys = {
        "schema_version",
        "case_id",
        "run_id",
        "source",
        "request_audit_id",
        "disposition",
        "active_child_ids",
        "active_side_effecting_child",
        "error_code",
        "retry_allowed",
        "automatic_replay",
        "confirmed_fact",
    }
    if set(details) != expected_keys:
        raise ValueError("Runtime cancellation disposition fields are not canonical.")
    disposition = details.get("disposition")
    if disposition not in {
        "cancelled",
        "interrupted",
        "completed_race",
        "unavailable",
    }:
        raise ValueError("Runtime cancellation disposition is invalid.")
    expected_id = cancel_disposition_audit_id(request_audit_id, disposition)
    if (
        disposition_audit_id != expected_id
        or details.get("schema_version") != CANCEL_STATE_SCHEMA_VERSION
        or details.get("case_id") != case_id
        or details.get("run_id") != run_id
        or details.get("source") != "operator"
        or details.get("request_audit_id") != request_audit_id
        or details.get("retry_allowed") is not False
        or details.get("automatic_replay") is not False
        or details.get("confirmed_fact") is not False
    ):
        raise ValueError("Runtime cancellation disposition identity conflicts.")
    active_child_ids = details.get("active_child_ids")
    if (
        type(active_child_ids) is not list
        or len(active_child_ids) > 10
        or any(type(item) is not str or not item or len(item) > 256 for item in active_child_ids)
        or active_child_ids != sorted(set(active_child_ids))
    ):
        raise ValueError("Runtime cancellation child references are invalid.")
    if type(details.get("active_side_effecting_child")) is not bool:
        raise ValueError("Runtime cancellation side-effect flag is invalid.")
    error_code = details.get("error_code")
    if type(error_code) is not str or len(error_code) > 256:
        raise ValueError("Runtime cancellation error code is invalid.")
    return details


def build_cancel_terminal_payload(
    run: InvestigationRun,
    steps: list[InvestigationStep],
    calls: list[ToolCall],
    *,
    error_detail: str,
    cancellation_audit_refs: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    ordered_steps = sorted(steps, key=lambda item: (item.sequence, item.step_id))
    by_step = {step.step_id: step for step in ordered_steps}
    ordered_calls = sorted(
        calls,
        key=lambda item: (
            by_step.get(item.step_id).sequence if item.step_id in by_step else 0,
            item.attempt_no,
            item.tool_call_id,
        ),
    )
    evidence_refs = _ordered_unique(
        evidence_id for call in ordered_calls for evidence_id in call.evidence_refs
    )
    artifact_refs = _ordered_unique_mappings(
        artifact.model_dump(mode="json")
        for call in ordered_calls
        for artifact in call.artifact_refs
    )
    audit_refs = _ordered_unique(
        [
            *cancellation_audit_refs,
            *(audit_id for call in ordered_calls for audit_id in call.audit_refs),
        ]
    )[:10]
    tool_payloads = [
        {
            "tool_call_id": call.tool_call_id,
            "step_id": call.step_id,
            "attempt_no": call.attempt_no,
            "tool_name": call.tool_name,
            "tool_version": call.tool_version,
            "category": call.category.value,
            "status": call.status.value,
            "input": call.input,
            "input_sha256": call.input_sha256,
            "result_summary": call.result_summary,
            "evidence_refs": list(call.evidence_refs),
            "artifact_refs": [
                artifact.model_dump(mode="json") for artifact in call.artifact_refs
            ],
            "audit_refs": list(call.audit_refs),
            "side_effects": call.side_effects.model_dump(mode="json"),
            "error_code": call.error_code,
            "error_detail": call.error_detail,
        }
        for call in ordered_calls[:100]
    ]
    return {
        "schema_version": RUNTIME_TURN_SCHEMA_VERSION,
        "case_id": run.case_id,
        "run_id": run.run_id,
        "turn_id": f"AGTURN-{run.run_id}",
        "runtime_thread_id": run.runtime_thread_id,
        "runtime_turn_id": run.runtime_turn_id,
        "status": "cancelled",
        "user_message": run.goal,
        "assistant_message": (
            "Runtime Run was cancelled by the operator; this does not mean the host "
            "state has stopped. / Runtime Run 已由操作员取消；本结果不表示主机状态已停止。"
        ),
        "plan": [
            {
                "step_id": step.step_id,
                "sequence": step.sequence,
                "title": step.title,
                "tool_name": step.tool_name,
                "tool_version": step.tool_version,
                "status": step.status.value,
            }
            for step in ordered_steps
        ],
        "tool_calls": tool_payloads,
        "evidence_refs": evidence_refs,
        "artifact_refs": artifact_refs,
        "audit_refs": audit_refs,
        "blockers": [],
        "next_suggestions": [],
        "truncated_counts": {
            "tool_calls": max(0, len(ordered_calls) - 100),
        },
        "error_detail": error_detail,
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": {
            "writes_case_db": any(call.side_effects.writes_case_db for call in ordered_calls),
            "writes_files": True,
            "writes_audit": True,
            "calls_llm": True,
            "executes_commands": any(call.side_effects.executes_command for call in ordered_calls),
        },
    }


def write_cancel_terminal_artifact(
    runtime: RuntimePaths,
    run: InvestigationRun,
    steps: list[InvestigationStep],
    calls: list[ToolCall],
    *,
    error_detail: str,
    cancellation_audit_refs: list[str] | tuple[str, ...] = (),
) -> tuple[str, str]:
    """Write the deterministic synthetic cancel marker and return rel path/hash."""

    path = safe_case_managed_path(
        runtime,
        run.case_id,
        Path("ai") / "agent" / f"AGTURN-{run.run_id}.json",
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = build_cancel_terminal_payload(
        run,
        steps,
        calls,
        error_detail=error_detail,
        cancellation_audit_refs=cancellation_audit_refs,
    )
    encoded = _deterministic_json_bytes(payload)
    digest = hashlib.sha256(encoded).hexdigest()
    if path.exists():
        try:
            existing = path.read_bytes()
        except OSError as exc:
            raise RuntimeError("Existing cancel terminal Artifact is unreadable.") from exc
        if existing != encoded:
            raise RuntimeError(
                "Existing cancel terminal Artifact conflicts with the canonical payload."
            )
        return runtime.rel_to_home(path).as_posix(), digest
    with tempfile.NamedTemporaryFile(
        mode="wb",
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
        delete=False,
    ) as handle:
        temporary = Path(handle.name)
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        # Never replace an artifact that may have been finalized by a competing
        # completion path.  Re-check after the temporary write and adopt only
        # an exact existing byte sequence.
        if path.exists():
            existing = path.read_bytes()
            if existing != encoded:
                raise RuntimeError(
                    "Existing cancel terminal Artifact conflicts with the canonical payload."
                )
            return runtime.rel_to_home(path).as_posix(), hashlib.sha256(existing).hexdigest()
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return runtime.rel_to_home(path).as_posix(), digest


def _deterministic_json_bytes(payload: dict[str, Any]) -> bytes:
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def _ordered_unique(values) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _ordered_unique_mappings(values) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, dict):
            continue
        key = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if key in seen:
            continue
        seen.add(key)
        result.append(dict(value))
    return result


__all__ = [
    "CANCEL_DISPOSITION_AUDIT_ACTION",
    "CANCEL_REQUEST_AUDIT_ACTION",
    "CANCEL_REQUEST_SCHEMA_VERSION",
    "CANCEL_STATE_SCHEMA_VERSION",
    "build_cancel_terminal_payload",
    "cancel_disposition_audit_id",
    "cancel_disposition_details",
    "validate_cancel_disposition_details",
    "cancel_request_audit_id",
    "cancel_request_details",
    "write_cancel_terminal_artifact",
]
