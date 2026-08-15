from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord, TaskRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.cases import safe_case_dir
from app.services.tasks import BLOCKING_STATUSES, ensure_task_schema_compatibility


SCHEMA_VERSION = "traceusb.blocker_recovery_link.v1"
REQUEST_PACK_SCHEMA_VERSION = "traceusb.customer_request_pack.v1"


class BlockerRecoveryNotFoundError(FileNotFoundError):
    """Raised when Evidence, Task, or Case cannot be found."""


class BlockerRecoveryValidationError(ValueError):
    """Raised when a blocker recovery link request is invalid."""


def link_reply_evidence_to_blocker(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    task_id: str,
    request_pack_rel_path: str = "",
    request_item_id: str = "",
    request_item_source_ref: str = "",
    operator_note: str = "",
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise BlockerRecoveryNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise BlockerRecoveryNotFoundError(f"Case database not found: {case_id}")
    ensure_task_schema_compatibility(db_path)

    with create_session(db_path) as session:
        evidence = session.get(EvidenceRecord, evidence_id)
        if evidence is None or evidence.case_id != case_id:
            raise BlockerRecoveryNotFoundError(f"Evidence not found in case: {evidence_id}")
        task = session.get(TaskRecord, task_id)
        if task is None or task.case_id != case_id:
            raise BlockerRecoveryNotFoundError(f"Task not found in case: {task_id}")

    request_item = _load_request_item(
        runtime=runtime,
        case_id=case_id,
        request_pack_rel_path=request_pack_rel_path,
        request_item_id=request_item_id,
    )
    timestamp = datetime.now(timezone.utc)
    link_id = f"BRLINK-{timestamp.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8].upper()}"
    link = _build_link_payload(
        case_id=case_id,
        link_id=link_id,
        created_at=timestamp.isoformat(),
        evidence=evidence,
        task=task,
        request_pack_rel_path=request_pack_rel_path.strip(),
        request_item_id=request_item_id.strip(),
        request_item_source_ref=request_item_source_ref.strip(),
        request_item=request_item,
        operator_note=operator_note.strip(),
    )

    output_dir = case_dir / "recovery" / "blocker-links"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = (
        output_dir
        / f"blocker-recovery-link-{timestamp.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}.json"
    )
    output_path.write_text(
        json.dumps(link, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    artifact_sha = _sha256_file(output_path)
    artifact_abs = str(output_path.resolve())
    artifact_rel = runtime.rel_to_home(output_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "blocker.recovery.linked",
        {
            "case_id": case_id,
            "link_id": link_id,
            "evidence_id": evidence_id,
            "task_id": task_id,
            "task_status": task.status,
            "request_pack_rel_path": link["target"]["request_pack_rel_path"],
            "request_item_id": link["target"]["request_item_id"],
            "request_item_source_ref": link["target"]["request_item_source_ref"],
            "artifact_abs_path": artifact_abs,
            "artifact_rel_path": artifact_rel,
            "artifact_sha256": artifact_sha,
            "resume_can_resume": link["resume_hint"]["can_resume"],
            "source": "deterministic_blocker_recovery_link",
        },
    )
    return {
        "case_id": case_id,
        "link": link,
        "abs_path": artifact_abs,
        "rel_path": artifact_rel,
        "sha256": artifact_sha,
        "audit": {
            "action_type": "blocker.recovery.linked",
            "audit_id": audit_id,
        },
    }


def _build_link_payload(
    *,
    case_id: str,
    link_id: str,
    created_at: str,
    evidence: EvidenceRecord,
    task: TaskRecord,
    request_pack_rel_path: str,
    request_item_id: str,
    request_item_source_ref: str,
    request_item: dict[str, Any] | None,
    operator_note: str,
) -> dict[str, Any]:
    category = ""
    if request_item:
        category = str(request_item.get("category") or "")
        request_item_source_ref = request_item_source_ref or str(
            request_item.get("source_ref") or ""
        )
    resume_hint = _build_resume_hint(case_id, task, evidence.evidence_id)
    return {
        "schema_version": SCHEMA_VERSION,
        "link_id": link_id,
        "case_id": case_id,
        "created_at": created_at,
        "reply_evidence": {
            "evidence_id": evidence.evidence_id,
            "source_type": evidence.source_type,
            "stored_rel_path": evidence.stored_rel_path,
            "sha256": evidence.sha256,
        },
        "target": {
            "task_id": task.task_id,
            "task_status": task.status,
            "blocker_reason": task.blocker_reason,
            "request_pack_rel_path": request_pack_rel_path,
            "request_item_id": request_item_id,
            "request_item_source_ref": request_item_source_ref,
            "request_item_category": category,
        },
        "resume_hint": resume_hint,
        "operator_note": operator_note,
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": {
            "writes_files": True,
            "writes_audit": True,
            "writes_task": False,
            "writes_graph": False,
            "writes_evidence_record": False,
            "writes_command": False,
            "creates_confirmed_fact": False,
            "calls_llm": False,
            "executes_commands": False,
            "auto_resumes_task": False,
        },
        "warnings": [],
    }


def _build_resume_hint(
    case_id: str,
    task: TaskRecord,
    evidence_id: str,
) -> dict[str, Any]:
    endpoint = f"/api/cases/{case_id}/tasks/{task.task_id}/transition"
    if task.status in BLOCKING_STATUSES:
        return {
            "can_resume": True,
            "reason": (
                f"Task 当前为 {task.status}，客户回复 Evidence 已关联，"
                "可由操作员显式 transition 到 ready。"
            ),
            "transition_endpoint": endpoint,
            "recommended_payload": {
                "to_status": "ready",
                "new_evidence_id": evidence_id,
                "note": "客户回复 Evidence 已关联，恢复 blocker Task。",
            },
        }
    return {
        "can_resume": False,
        "reason": f"Task 当前为 {task.status}，link 不会自动改变 Task 状态。",
        "transition_endpoint": endpoint,
        "recommended_payload": {},
    }


def _load_request_item(
    *,
    runtime: RuntimePaths,
    case_id: str,
    request_pack_rel_path: str,
    request_item_id: str,
) -> dict[str, Any] | None:
    rel = request_pack_rel_path.strip()
    if not rel:
        return None
    path = _resolve_case_local_rel_path(runtime, case_id, rel)
    if path.suffix.lower() != ".json":
        raise BlockerRecoveryValidationError("Request Pack path must point to a JSON artifact.")
    if not path.is_file():
        raise BlockerRecoveryNotFoundError(f"Request Pack artifact not found: {rel}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BlockerRecoveryValidationError("Request Pack JSON is invalid.") from exc
    if payload.get("schema_version") != REQUEST_PACK_SCHEMA_VERSION:
        raise BlockerRecoveryValidationError("Request Pack schema_version is invalid.")
    if payload.get("case_id") != case_id:
        raise BlockerRecoveryValidationError("Request Pack case_id does not match current case.")
    normalized_item_id = request_item_id.strip()
    if not normalized_item_id:
        return None
    for item in payload.get("items", []):
        if isinstance(item, dict) and item.get("item_id") == normalized_item_id:
            return item
    raise BlockerRecoveryValidationError(f"Request item not found: {normalized_item_id}")


def _resolve_case_local_rel_path(
    runtime: RuntimePaths,
    case_id: str,
    rel_path: str,
) -> Path:
    candidate = Path(rel_path)
    if candidate.is_absolute() or candidate.drive or candidate.root:
        raise BlockerRecoveryValidationError("Request Pack path must be case-local.")
    try:
        resolved = runtime.abs_from_rel(rel_path).resolve()
    except ValueError as exc:
        raise BlockerRecoveryValidationError("Request Pack path must be case-local.") from exc
    case_root = (runtime.cases_root / case_id).resolve()
    try:
        resolved.relative_to(case_root)
    except ValueError as exc:
        raise BlockerRecoveryValidationError("Request Pack path must be case-local.") from exc
    return resolved


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
