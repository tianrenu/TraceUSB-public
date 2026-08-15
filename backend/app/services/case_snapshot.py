from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
from typing import Any, Iterator

from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import Session, select

from app.application.ports import SnapshotReaderPort
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    CaseRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    InvestigationRunRecord,
    InvestigationStepRecord,
    SchemaMigrationRecord,
    TaskRecord,
)
from app.db.session import create_sqlite_engine
from app.db.migrations.runner import ensure_case_schema
from app.domain.investigation_runs import ArtifactRef, Blocker, CaseSnapshot, sanitize_bounded
from app.services.cases import safe_case_dir


class SnapshotBuildError(RuntimeError):
    code = "case_snapshot_failed"


class CaseSnapshotBuilder(SnapshotReaderPort):
    MAX_ITEMS = 200
    MAX_TEXT_CHARS = 4_000
    MAX_SERIALIZED_CHARS = 256_000
    MAX_ARTIFACT_HASH_BYTES = 64 * 1024 * 1024
    MAX_ARTIFACT_CANDIDATES = 1_000
    MAX_ARTIFACT_TOTAL_HASH_BYTES = 128 * 1024 * 1024
    MAX_AUDIT_DETAILS_CHARS = 1_000_000

    def __init__(self, runtime: RuntimePaths):
        self.runtime = runtime

    def read(self, case_id: str, run_id: str | None = None) -> CaseSnapshot:
        case_dir = safe_case_dir(self.runtime, case_id)
        db_path = case_dir / "case.db"
        if not db_path.is_file():
            raise SnapshotBuildError("Case database was not found.")
        ensure_case_schema(self.runtime, case_id)
        secrets = get_minimax_api_key_values(self.runtime.config_dir)

        with self._read_transaction(db_path) as session:
            case = session.exec(
                select(CaseRecord).where(CaseRecord.case_id == case_id)
            ).first()
            if case is None:
                raise SnapshotBuildError("Case was not found in the current Case database.")

            evidence_rows, evidence_truncated = self._case_rows(
                session,
                EvidenceRecord,
                case_id,
                EvidenceRecord.evidence_id,
            )
            node_rows, nodes_truncated = self._case_rows(
                session,
                GraphNodeRecord,
                case_id,
                GraphNodeRecord.node_id,
            )
            edge_rows, edges_truncated = self._case_rows(
                session,
                GraphEdgeRecord,
                case_id,
                GraphEdgeRecord.edge_id,
            )
            task_rows, tasks_truncated = self._case_rows(
                session,
                TaskRecord,
                case_id,
                TaskRecord.task_id,
            )
            command_rows, commands_truncated = self._case_rows(
                session,
                CommandRecord,
                case_id,
                CommandRecord.command_id,
            )
            audit_rows, audits_truncated = self._audit_rows(session, case_id)
            blocker_rows, blocker_total = self._blocker_rows(session, case_id)

            warnings: list[str] = []
            truncated_counts = {
                key: value
                for key, value in {
                    "evidence": evidence_truncated,
                    "graph_nodes": nodes_truncated,
                    "graph_edges": edges_truncated,
                    "tasks": tasks_truncated,
                    "commands": commands_truncated,
                    "audit_events": audits_truncated,
                    "blockers": max(0, blocker_total - len(blocker_rows)),
                }.items()
                if value
            }
            warnings.extend(
                f"snapshot.section_truncated.{key}"
                for key in sorted(truncated_counts)
            )

            graph_nodes = [
                self._graph_node(item, warnings, truncated_counts) for item in node_rows
            ]
            artifacts, artifact_truncation = self._artifacts(
                audit_rows,
                case_dir,
                warnings,
            )
            for key, value in artifact_truncation.items():
                if value:
                    truncated_counts[key] = truncated_counts.get(key, 0) + value
            current_run = self._current_run(
                session,
                case_id,
                run_id,
                warnings,
                truncated_counts,
            )
            blockers = self._blockers(blocker_rows)
            schema_version = session.exec(select(func.max(SchemaMigrationRecord.version))).one()

            payload: dict[str, Any] = {
                "case_id": case_id,
                "schema_version": "traceusb.case_snapshot.v1",
                "case_db_schema_version": int(schema_version or 0),
                "case_metadata": {
                    "case_id": case.case_id,
                    "name": case.name,
                    "customer_name": case.customer_name,
                    "status": case.status,
                    "case_dir_rel": _safe_portable_rel(case.case_dir_rel),
                    "created_at": case.created_at.isoformat(),
                    "updated_at": case.updated_at.isoformat(),
                },
                "evidence": [self._evidence(item) for item in evidence_rows],
                "artifacts": artifacts,
                "graph_nodes": graph_nodes,
                "graph_edges": [self._graph_edge(item) for item in edge_rows],
                "tasks": [self._task(item) for item in task_rows],
                "blockers": blockers,
                "commands": [self._command(item) for item in command_rows],
                "notebook_summary": (
                    f"Evidence {len(evidence_rows)}; Graph {len(node_rows)} nodes/"
                    f"{len(edge_rows)} edges; Tasks {len(task_rows)}; "
                    f"Commands {len(command_rows)}; Blockers {len(blockers)}."
                ),
                "investigation_status": "blocked" if blocker_total else case.status,
                "current_run": current_run,
                "warnings": warnings,
                "truncated_counts": truncated_counts,
            }

        sanitized = _sanitize_snapshot_payload(payload, secrets)
        return self._fit_serialized_budget(sanitized)

    @contextmanager
    def _read_transaction(self, db_path: Path) -> Iterator[Session]:
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("BEGIN")
                try:
                    yield session
                finally:
                    session.rollback()
        finally:
            engine.dispose()

    def _case_rows(self, session, model, case_id, order_column):
        total = session.exec(
            select(func.count()).select_from(model).where(model.case_id == case_id)
        ).one()
        rows = session.exec(
            select(model)
            .where(model.case_id == case_id)
            .order_by(order_column)
            .limit(self.MAX_ITEMS)
        ).all()
        return rows, max(0, int(total) - len(rows))

    def _audit_rows(self, session, case_id):
        total = session.exec(
            select(func.count())
            .select_from(AuditEventRecord)
            .where(AuditEventRecord.case_id == case_id)
        ).one()
        rows = session.exec(
            select(AuditEventRecord)
            .where(AuditEventRecord.case_id == case_id)
            .order_by(AuditEventRecord.audit_id)
            .limit(self.MAX_ITEMS)
        ).all()
        return rows, max(0, int(total) - len(rows))

    def _blocker_rows(self, session, case_id):
        blocked_statuses = ("blocked", "waiting_customer", "waiting_authorization")
        total = session.exec(
            select(func.count())
            .select_from(TaskRecord)
            .where(
                TaskRecord.case_id == case_id,
                TaskRecord.status.in_(blocked_statuses),
            )
        ).one()
        rows = session.exec(
            select(TaskRecord)
            .where(
                TaskRecord.case_id == case_id,
                TaskRecord.status.in_(blocked_statuses),
            )
            .order_by(TaskRecord.task_id)
            .limit(self.MAX_ITEMS)
        ).all()
        return rows, int(total)

    @staticmethod
    def _evidence(record: EvidenceRecord) -> dict[str, Any]:
        return {
            "evidence_id": record.evidence_id,
            "source_type": record.source_type,
            "original_filename": record.original_filename,
            "stored_rel_path": _safe_portable_rel(record.stored_rel_path),
            "sha256": record.sha256,
            "size": record.size,
            "parser_status": record.parser_status,
            "related_task_id": record.related_task_id or "",
            "related_command_id": record.related_command_id or "",
            "created_at": record.created_at.isoformat(),
            "notes": record.notes,
        }

    @staticmethod
    def _graph_node(
        record: GraphNodeRecord,
        warnings: list[str],
        truncated_counts: dict[str, int],
    ) -> dict[str, Any]:
        properties = _json_mapping(
            record.properties_json,
            "snapshot.graph_node_json_invalid",
            warnings,
            truncated_counts,
        )
        return {
            "node_id": record.node_id,
            "node_type": record.node_type,
            "label": record.label,
            "status": record.status,
            "properties": properties,
        }

    @staticmethod
    def _graph_edge(record: GraphEdgeRecord) -> dict[str, Any]:
        return {
            "edge_id": record.edge_id,
            "source_node_id": record.source_node_id,
            "target_node_id": record.target_node_id,
            "edge_type": record.edge_type,
            "evidence_id": record.evidence_id or "",
        }

    @staticmethod
    def _task(record: TaskRecord) -> dict[str, Any]:
        return {
            "task_id": record.task_id,
            "title": record.title,
            "status": record.status,
            "priority": record.priority,
            "blocker_reason": record.blocker_reason,
            "related_evidence_id": record.related_evidence_id or "",
            "source": record.source,
            "source_ref": record.source_ref,
            "created_at": record.created_at.isoformat(),
            "updated_at": record.updated_at.isoformat(),
        }

    @staticmethod
    def _blockers(records: list[TaskRecord]) -> list[Blocker]:
        blocked_statuses = {"blocked", "waiting_customer", "waiting_authorization"}
        blockers: list[Blocker] = []
        for record in records:
            if record.status not in blocked_statuses:
                continue
            blockers.append(
                Blocker(
                    code=record.status,
                    reason=record.blocker_reason or "Task is blocked.",
                    required_evidence=(
                        [record.related_evidence_id] if record.related_evidence_id else []
                    ),
                )
            )
        return blockers

    @staticmethod
    def _command(record: CommandRecord) -> dict[str, Any]:
        return {
            "command_id": record.command_id,
            "task_id": record.task_id or "",
            "generated_by": record.generated_by,
            "command_text": record.command_text,
            "shell_type": record.shell_type,
            "cwd_rel": _safe_portable_rel(record.cwd_rel),
            "stdout_rel_path": _safe_portable_rel(record.stdout_rel_path),
            "stderr_rel_path": _safe_portable_rel(record.stderr_rel_path),
            "evidence_rel_path": _safe_portable_rel(record.evidence_rel_path),
            "output_sha256": record.output_sha256,
            "exit_code": record.exit_code,
            "started_at": record.started_at.isoformat() if record.started_at else "",
            "finished_at": record.finished_at.isoformat() if record.finished_at else "",
            "evidence_id": record.evidence_id or "",
        }

    def _artifacts(
        self,
        audits,
        case_dir,
        warnings,
    ) -> tuple[list[ArtifactRef], dict[str, int]]:
        candidates: list[tuple[str, str, str]] = []
        candidate_limit_reached = False
        audit_details_limit_hit = 0
        for audit in audits:
            if len(audit.details_json) > self.MAX_AUDIT_DETAILS_CHARS:
                audit_details_limit_hit += 1
                if "snapshot.audit_json_too_large" not in warnings:
                    warnings.append("snapshot.audit_json_too_large")
                continue
            if candidate_limit_reached:
                continue
            details = _json_mapping(
                audit.details_json,
                "snapshot.audit_json_invalid",
                warnings,
            )
            for candidate in _artifact_candidates(audit.action_type, details):
                if len(candidates) >= self.MAX_ARTIFACT_CANDIDATES:
                    candidate_limit_reached = True
                    break
                candidates.append(candidate)

        unique_candidates = sorted(
            set(candidates),
            key=lambda item: (item[1], item[0], item[2]),
        )
        valid_candidates: list[tuple[str, str, str]] = []
        hash_cache: dict[Path, str] = {}
        hashed_bytes = 0
        hash_budget_skipped = 0
        for candidate in unique_candidates:
            resolved = self._resolve_case_artifact(candidate, case_dir)
            if resolved is None:
                if "snapshot.artifact_invalid" not in warnings:
                    warnings.append("snapshot.artifact_invalid")
                continue
            actual_sha = hash_cache.get(resolved)
            if actual_sha is None:
                try:
                    size = resolved.stat().st_size
                except OSError:
                    if "snapshot.artifact_invalid" not in warnings:
                        warnings.append("snapshot.artifact_invalid")
                    continue
                if hashed_bytes + size > self.MAX_ARTIFACT_TOTAL_HASH_BYTES:
                    hash_budget_skipped += 1
                    continue
                try:
                    actual_sha = _sha256_file(resolved)
                except OSError:
                    if "snapshot.artifact_invalid" not in warnings:
                        warnings.append("snapshot.artifact_invalid")
                    continue
                hash_cache[resolved] = actual_sha
                hashed_bytes += size
            if actual_sha.lower() == candidate[2].lower():
                valid_candidates.append(candidate)
            elif "snapshot.artifact_invalid" not in warnings:
                warnings.append("snapshot.artifact_invalid")

        kept_candidates = valid_candidates[: self.MAX_ITEMS]
        artifacts = [
            ArtifactRef(kind=item[0][:128], rel_path=item[1], sha256=item[2])
            for item in kept_candidates
        ]
        artifact_truncated = len(valid_candidates) - len(kept_candidates)
        truncation = {
            "artifacts": artifact_truncated,
            "artifact_candidates_limit_hit": int(candidate_limit_reached),
            "artifact_audit_details_limit_hit": audit_details_limit_hit,
            "artifact_hash_budget": hash_budget_skipped,
        }
        if artifact_truncated:
            warnings.append("snapshot.section_truncated.artifacts")
        if candidate_limit_reached:
            warnings.append("snapshot.section_truncated.artifact_candidates_limit_hit")
        if hash_budget_skipped:
            warnings.append("snapshot.artifact_hash_budget_exceeded")
        return artifacts, truncation

    def _resolve_case_artifact(
        self,
        candidate: tuple[str, str, str],
        case_dir: Path,
    ) -> Path | None:
        try:
            resolved = self.runtime.abs_from_rel(candidate[1])
            resolved.relative_to(case_dir.resolve())
            if not resolved.is_file():
                return None
            if resolved.stat().st_size > self.MAX_ARTIFACT_HASH_BYTES:
                return None
            return resolved
        except (OSError, ValueError):
            return None

    def _current_run(
        self,
        session,
        case_id,
        run_id,
        warnings,
        truncated_counts,
    ) -> dict[str, Any]:
        if run_id is None:
            return {}
        run = session.exec(
            select(InvestigationRunRecord).where(
                InvestigationRunRecord.case_id == case_id,
                InvestigationRunRecord.run_id == run_id,
            )
        ).first()
        if run is None:
            warnings.append("snapshot.run_not_found")
            return {}
        step_total = session.exec(
            select(func.count())
            .select_from(InvestigationStepRecord)
            .where(
                InvestigationStepRecord.case_id == case_id,
                InvestigationStepRecord.run_id == run_id,
            )
        ).one()
        call_total = session.exec(
            select(func.count())
            .select_from(AgentToolCallRecord)
            .where(
                AgentToolCallRecord.case_id == case_id,
                AgentToolCallRecord.run_id == run_id,
            )
        ).one()
        steps = session.exec(
            select(InvestigationStepRecord)
            .where(
                InvestigationStepRecord.case_id == case_id,
                InvestigationStepRecord.run_id == run_id,
            )
            .order_by(InvestigationStepRecord.sequence)
            .limit(10)
        ).all()
        calls = session.exec(
            select(AgentToolCallRecord)
            .where(
                AgentToolCallRecord.case_id == case_id,
                AgentToolCallRecord.run_id == run_id,
            )
            .order_by(AgentToolCallRecord.step_id, AgentToolCallRecord.attempt_no)
            .limit(100)
        ).all()
        if int(step_total) > len(steps):
            truncated_counts["current_run_steps"] = int(step_total) - len(steps)
            warnings.append("snapshot.section_truncated.current_run_steps")
        if int(call_total) > len(calls):
            truncated_counts["current_run_tool_calls"] = int(call_total) - len(calls)
            warnings.append("snapshot.section_truncated.current_run_tool_calls")
        return {
            "run_id": run.run_id,
            "status": run.status,
            "goal": run.goal,
            "planner_mode": run.planner_mode,
            "plan_revision": run.plan_revision,
            "max_steps": run.max_steps,
            "completed_step_count": run.completed_step_count,
            "error_code": run.error_code,
            "error_detail": run.error_detail,
            "steps": [
                {
                    "step_id": step.step_id,
                    "sequence": step.sequence,
                    "title": step.title,
                    "tool_name": step.tool_name,
                    "tool_version": step.tool_version,
                    "arguments": _json_mapping(
                        step.arguments_json,
                        "snapshot.run_json_invalid",
                        warnings,
                    ),
                    "status": step.status,
                    "result_summary": step.result_summary,
                    "error_code": step.error_code,
                }
                for step in steps
            ],
            "tool_calls": [
                {
                    "tool_call_id": call.tool_call_id,
                    "step_id": call.step_id,
                    "attempt_no": call.attempt_no,
                    "tool_name": call.tool_name,
                    "tool_version": call.tool_version,
                    "category": call.category,
                    "status": call.status,
                    "result_summary": _json_mapping(
                        call.result_summary_json,
                        "snapshot.run_json_invalid",
                        warnings,
                    ),
                    "evidence_refs": _json_list(
                        call.evidence_refs_json,
                        "snapshot.run_json_invalid",
                        warnings,
                    ),
                    "artifact_refs": _portable_artifact_list(
                        call.artifact_refs_json,
                        "snapshot.run_json_invalid",
                        warnings,
                    ),
                    "evidence_gate_status": call.evidence_gate_status,
                    "error_code": call.error_code,
                }
                for call in calls
            ],
        }

    def _fit_serialized_budget(self, payload: dict[str, Any]) -> CaseSnapshot:
        section_order = (
            "tasks",
            "commands",
            "graph_nodes",
            "graph_edges",
            "evidence",
            "artifacts",
            "blockers",
        )
        while True:
            snapshot = CaseSnapshot.model_validate(payload)
            if len(snapshot.model_dump_json().encode("utf-8")) <= self.MAX_SERIALIZED_CHARS:
                return snapshot
            candidate_sizes = {
                name: len(json.dumps(payload[name], ensure_ascii=False, default=str))
                for name in section_order
                if payload[name]
            }
            current_run = payload.get("current_run") or {}
            for name in ("tool_calls", "steps"):
                if current_run.get(name):
                    candidate_sizes[f"current_run.{name}"] = len(
                        json.dumps(current_run[name], ensure_ascii=False, default=str)
                    )
            if not candidate_sizes:
                raise SnapshotBuildError("Case Snapshot cannot fit the serialized size limit.")
            section = max(candidate_sizes, key=lambda name: (candidate_sizes[name], name))
            if section.startswith("current_run."):
                nested = section.split(".", 1)[1]
                _shrink_current_run_items(payload, nested)
                continue
            payload[section].pop()
            payload["truncated_counts"][section] = (
                payload["truncated_counts"].get(section, 0) + 1
            )
            warning = f"snapshot.section_truncated.{section}"
            if warning not in payload["warnings"]:
                payload["warnings"].append(warning)
            payload["warnings"] = sorted(payload["warnings"])


def _json_mapping(
    raw: str,
    warning: str,
    warnings: list[str],
    truncated_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            return value
    except RecursionError:
        if "snapshot.json_depth_truncated" not in warnings:
            warnings.append("snapshot.json_depth_truncated")
        if truncated_counts is not None:
            truncated_counts["json_depth_limit_hit"] = (
                truncated_counts.get("json_depth_limit_hit", 0) + 1
            )
        return {"truncated": "[truncated]"}
    except (TypeError, ValueError):
        pass
    if warning not in warnings:
        warnings.append(warning)
    return {}


def _json_list(raw: str, warning: str, warnings: list[str]) -> list[Any]:
    try:
        value = json.loads(raw)
        if isinstance(value, list):
            return value
    except (RecursionError, TypeError, ValueError):
        pass
    if warning not in warnings:
        warnings.append(warning)
    return []


def _portable_rel(value: str) -> str:
    return str(value or "").replace("\\", "/")


def _is_portable_rel(value: str) -> bool:
    if not value:
        return False
    normalized = _portable_rel(value)
    path = PurePosixPath(normalized)
    return (
        not path.is_absolute()
        and not re.match(r"^[A-Za-z]:", normalized)
        and all(part not in {"", ".", ".."} for part in path.parts)
    )


def _safe_portable_rel(value: str) -> str:
    return _portable_rel(value) if _is_portable_rel(value) else ""


def _portable_artifact_list(raw: str, warning: str, warnings: list[str]) -> list[dict[str, str]]:
    values = _json_list(raw, warning, warnings)
    result: list[dict[str, str]] = []
    for value in values:
        if not isinstance(value, dict):
            continue
        rel_path = _safe_portable_rel(str(value.get("rel_path") or ""))
        sha = str(value.get("sha256") or "")
        if not rel_path or not _valid_sha256(sha):
            continue
        result.append(
            {
                "kind": str(value.get("kind") or "artifact")[:128],
                "rel_path": rel_path,
                "sha256": sha,
            }
        )
    return result


def _valid_sha256(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-fA-F]{64}", str(value or "")))


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_candidates(
    action_type: str,
    details: dict[str, Any],
) -> Iterator[tuple[str, str, str]]:
    for key, value in details.items():
        if key == "rel_path":
            sha_key = "sha256"
            kind = action_type.replace(".", "_") or "artifact"
        elif key.endswith("_rel_path"):
            prefix = key[: -len("_rel_path")]
            sha_key = f"{prefix}_sha256"
            kind = prefix or "artifact"
        else:
            continue
        sha = details.get(sha_key)
        if _is_portable_rel(str(value or "")) and _valid_sha256(str(sha or "")):
            yield kind[:128], _portable_rel(str(value)), str(sha)


def _sanitize_snapshot_payload(
    payload: dict[str, Any],
    secret_values: tuple[str, ...],
) -> dict[str, Any]:
    sanitized = dict(payload)
    counts = payload["truncated_counts"]
    warnings = payload["warnings"]

    def clean(value: Any, section: str) -> Any:
        detail_count = _bounded_detail_count(value)
        if detail_count:
            count_key = f"{section}_details"
            counts[count_key] = counts.get(count_key, 0) + detail_count
            warning = f"snapshot.details_truncated.{section}"
            if warning not in warnings:
                warnings.append(warning)
        redacted = _redact_minimax_key_values(value)
        return sanitize_bounded(redacted, secret_values=secret_values)

    for key in ("case_metadata", "current_run"):
        sanitized[key] = clean(payload[key], key)
    for key in (
        "evidence",
        "artifacts",
        "graph_nodes",
        "graph_edges",
        "tasks",
        "blockers",
        "commands",
    ):
        sanitized[key] = [
            clean(item, key) for item in payload[key]
        ]
    for key in ("case_id", "schema_version", "notebook_summary", "investigation_status"):
        sanitized[key] = clean(payload[key], key)
    sanitized["truncated_counts"] = sanitize_bounded(counts, secret_values=secret_values)
    sanitized["warnings"] = [
        sanitize_bounded(item, secret_values=secret_values) for item in sorted(set(warnings))
    ]
    return sanitized


_MINIMAX_KEY_ASSIGNMENT = re.compile(
    r'''(?ix)\bMiniMax_API_KEY\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s;,]+)'''
)


def _redact_minimax_key_values(value: Any, depth: int = 0) -> Any:
    if depth >= 8:
        return "[truncated]"
    if isinstance(value, BaseModel):
        return _redact_minimax_key_values(value.model_dump(mode="json"), depth + 1)
    if isinstance(value, str):
        return _MINIMAX_KEY_ASSIGNMENT.sub("[secret]", value)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            original_key = str(key)
            normalized_key = re.sub(r"[^a-z0-9]", "", original_key.lower())
            redacted_key = _MINIMAX_KEY_ASSIGNMENT.sub("[secret]", original_key)
            result[redacted_key] = (
                "[secret]"
                if normalized_key == "minimaxapikey"
                else _redact_minimax_key_values(item, depth + 1)
            )
        return result
    if isinstance(value, (list, tuple)):
        return [_redact_minimax_key_values(item, depth + 1) for item in value]
    return value


def _bounded_detail_count(value: Any, depth: int = 0) -> int:
    if depth >= 8:
        return 1
    if isinstance(value, BaseModel):
        return _bounded_detail_count(value.model_dump(mode="json"), depth + 1)
    if isinstance(value, str):
        return int(len(value) > 4_000)
    if isinstance(value, dict):
        count = max(0, len(value) - 100)
        for index, item in enumerate(value.values()):
            if index >= 100:
                break
            count += _bounded_detail_count(item, depth + 1)
        return count
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        count = max(0, len(items) - 100)
        for item in items[:100]:
            count += _bounded_detail_count(item, depth + 1)
        return count
    return 0


def _shrink_current_run_items(payload: dict[str, Any], section: str) -> None:
    items = payload["current_run"][section]
    if section == "tool_calls":
        identity_keys = (
            "tool_call_id",
            "step_id",
            "attempt_no",
            "status",
            "evidence_gate_status",
        )
        detail_count_key = "current_run_tool_call_details"
        detail_warning = "snapshot.details_truncated.current_run_tool_calls"
        record_count_key = "current_run_tool_calls"
        record_warning = "snapshot.section_truncated.current_run_tool_calls"
    else:
        identity_keys = ("step_id", "sequence", "status")
        detail_count_key = "current_run_step_details"
        detail_warning = "snapshot.details_truncated.current_run_steps"
        record_count_key = "current_run_steps"
        record_warning = "snapshot.section_truncated.current_run_steps"

    for index in range(len(items) - 1, -1, -1):
        compact = {key: items[index][key] for key in identity_keys if key in items[index]}
        if items[index] != compact:
            items[index] = compact
            payload["truncated_counts"][detail_count_key] = (
                payload["truncated_counts"].get(detail_count_key, 0) + 1
            )
            if detail_warning not in payload["warnings"]:
                payload["warnings"].append(detail_warning)
            payload["warnings"] = sorted(payload["warnings"])
            return

    items.pop()
    payload["truncated_counts"][record_count_key] = (
        payload["truncated_counts"].get(record_count_key, 0) + 1
    )
    if record_warning not in payload["warnings"]:
        payload["warnings"].append(record_warning)
    payload["warnings"] = sorted(payload["warnings"])


__all__ = ["CaseSnapshotBuilder", "SnapshotBuildError"]
