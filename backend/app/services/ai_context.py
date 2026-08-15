from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.cases import safe_case_dir


SCHEMA_VERSION = "traceusb.ai_context.v1"
CONTEXT_ID_PATTERN = re.compile(r"^AICTX-\d{8}T\d{6}Z-[A-Za-z0-9_-]+$")


def save_agent_loop_context(runtime: RuntimePaths, loop_result: dict[str, Any]) -> dict[str, Any]:
    case_id = str(loop_result.get("case_id", "")).strip()
    case_dir = _existing_case_dir(runtime, case_id)
    context_dir = case_dir / "ai" / "context"
    context_dir.mkdir(parents=True, exist_ok=True)

    context_id = _new_context_id()
    packet = _build_packet(context_id, loop_result)
    abs_path = context_dir / f"{context_id}.json"
    _write_json(abs_path, packet)
    sha256 = _sha256_file(abs_path)
    rel_path = runtime.rel_to_home(abs_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "ai.context.saved",
        {
            "case_id": case_id,
            "context_id": context_id,
            "rel_path": rel_path,
            "sha256": sha256,
            "objective": packet["objective"],
            "status": packet["status"],
            "step_count": len(packet["steps"]),
            "evidence_ids": packet["evidence_ids"],
        },
    )

    return {
        "context_id": context_id,
        "abs_path": str(abs_path),
        "rel_path": rel_path,
        "sha256": sha256,
        "audit": {
            "action_type": "ai.context.saved",
            "audit_id": audit_id,
        },
    }


def list_agent_loop_contexts(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir = _existing_case_dir(runtime, case_id)
    context_dir = case_dir / "ai" / "context"
    contexts: list[dict[str, Any]] = []
    warnings: list[str] = []

    if context_dir.exists():
        for path in sorted(context_dir.glob("AICTX-*.json")):
            try:
                packet = _read_json(path)
                contexts.append(_summary_from_packet(runtime, path, packet))
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                warnings.append(f"{path.name}: {exc}")

    contexts.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    return {
        "case_id": case_id,
        "contexts": contexts,
        "warnings": warnings,
    }


def read_agent_loop_context(runtime: RuntimePaths, case_id: str, context_id: str) -> dict[str, Any]:
    case_dir = _existing_case_dir(runtime, case_id)
    safe_context_id = _validate_context_id(context_id)
    path = case_dir / "ai" / "context" / f"{safe_context_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"AI context not found: {safe_context_id}")
    return _read_json(path)


def _existing_case_dir(runtime: RuntimePaths, case_id: str) -> Path:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_id}")
    return case_dir


def _new_context_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"AICTX-{timestamp}-{uuid.uuid4().hex[:8]}"


def _build_packet(context_id: str, loop_result: dict[str, Any]) -> dict[str, Any]:
    steps = [_normalize_step(step) for step in _list_value(loop_result.get("steps"))]
    return {
        "schema_version": SCHEMA_VERSION,
        "context_id": context_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "case_id": str(loop_result.get("case_id", "")),
        "objective": str(loop_result.get("objective", "")),
        "status": str(loop_result.get("status", "")),
        "max_steps": int(loop_result.get("max_steps") or 0),
        "summary": str(loop_result.get("summary", "")),
        "evidence_ids": _string_list(loop_result.get("evidence_ids")),
        "steps": steps,
        "progress_note": str(loop_result.get("progress_note", "")),
        "review_notes": [
            "AI rationale and next_steps are advisory, not confirmed facts.",
            "Confirmed facts must be traced through Evidence IDs and Command records.",
        ],
        "side_effects": {
            "writes_context_artifact": True,
            "writes_audit": True,
            "writes_graph": False,
            "writes_task": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }


def _normalize_step(step: Any) -> dict[str, Any]:
    if not isinstance(step, dict):
        return {
            "action": "unknown",
            "raw": str(step),
            "advisory_fields": [],
        }

    action = str(step.get("action", "")).strip() or "unknown"
    normalized: dict[str, Any] = {
        "step_index": step.get("step_index"),
        "action": action,
    }

    if action == "run_command":
        for key in (
            "command_id",
            "command_text",
            "shell_type",
            "exit_code",
            "evidence_id",
            "stdout_rel_path",
            "stderr_rel_path",
            "evidence_rel_path",
            "output_sha256",
            "prompt_context_id",
            "stdout_head",
            "stdout_tail",
            "stderr_head",
            "stderr_tail",
        ):
            if key in step:
                normalized[key] = step.get(key)
        reason = str(step.get("ai_reason") or step.get("reason") or "").strip()
        if reason:
            normalized["ai_reason"] = reason
            normalized["advisory_fields"] = ["ai_reason"]
        else:
            normalized["advisory_fields"] = []
        return normalized

    if action == "stop":
        normalized["summary"] = str(step.get("summary", ""))
        normalized["next_steps"] = _string_list(step.get("next_steps"))
        normalized["advisory_fields"] = ["summary", "next_steps"]
        return normalized

    for key, value in step.items():
        if key not in normalized:
            normalized[key] = value
    normalized["advisory_fields"] = []
    return normalized


def _summary_from_packet(runtime: RuntimePaths, path: Path, packet: dict[str, Any]) -> dict[str, Any]:
    context_id = str(packet.get("context_id", ""))
    if not context_id:
        raise ValueError("Context packet missing context_id.")
    return {
        "context_id": context_id,
        "rel_path": runtime.rel_to_home(path).as_posix(),
        "abs_path": str(path),
        "sha256": _sha256_file(path),
        "objective": str(packet.get("objective", "")),
        "status": str(packet.get("status", "")),
        "step_count": len(_list_value(packet.get("steps"))),
        "evidence_ids": _string_list(packet.get("evidence_ids")),
        "created_at": str(packet.get("created_at", "")),
    }


def _validate_context_id(context_id: str) -> str:
    value = str(context_id).strip()
    if not CONTEXT_ID_PATTERN.fullmatch(value):
        raise ValueError("context_id must match AICTX-YYYYMMDDTHHMMSSZ-<suffix>.")
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Context packet must be a JSON object.")
    return payload


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _list_value(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]
