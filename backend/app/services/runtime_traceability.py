from __future__ import annotations

import re
from typing import Any, Callable, Iterable

from app.core.paths import RuntimePaths
from app.services.traceability import build_evidence_traceability


TRACEABILITY_READ_SCHEMA_VERSION = "traceusb.evidence_traceability.v1"
TRACEABILITY_READ_MAX_EVIDENCE_IDS = 10
TRACEABILITY_READ_MAX_RELATIONS = 25

_WINDOWS_ABSOLUTE_PATH = re.compile(
    r"(?i)(?:[a-z]:[\\/][^\s\"'<>|]*|\\\\[^\s\"'<>|]+)"
)


def read_evidence_traceability(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_ids: Iterable[str],
    limit_per_relation: int,
) -> dict[str, Any]:
    requested_evidence_ids = sorted(set(evidence_ids))
    anchors = [
        _project_anchor(
            build_evidence_traceability(runtime, case_id, evidence_id),
            evidence_id=evidence_id,
            limit=limit_per_relation,
        )
        for evidence_id in requested_evidence_ids
    ]
    returned_evidence_ids = [
        str(anchor["evidence"]["evidence_id"])
        for anchor in anchors
    ]
    linkage_anchor_count = sum(
        1 for anchor in anchors if anchor["linkage_observed"] is True
    )
    return {
        "content_type": "evidence_traceability",
        "schema_version": TRACEABILITY_READ_SCHEMA_VERSION,
        "requested_evidence_ids": requested_evidence_ids,
        "returned_evidence_ids": returned_evidence_ids,
        "limit_per_relation": limit_per_relation,
        "anchor_count": len(anchors),
        "linkage_anchor_count": linkage_anchor_count,
        "anchors": anchors,
        "coverage": {
            "evidence_scope_explicit": True,
            "evidence_only_authority": True,
            "all_requested_evidence_returned": (
                returned_evidence_ids == requested_evidence_ids
            ),
            "current_store_scope_only": True,
            "negative_observation": linkage_anchor_count == 0,
            "absence_not_proven": True,
        },
        "advisory_only": True,
        "confirmed_fact": False,
        "raw_evidence_included": False,
        "absolute_paths_included": False,
        "command_payload_included": False,
        "audit_details_included": False,
        "graph_properties_included": False,
    }


def _project_anchor(
    trace: dict[str, Any],
    *,
    evidence_id: str,
    limit: int,
) -> dict[str, Any]:
    evidence = trace.get("evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    graph_edges, graph_edge_count = _project_relation(
        trace.get("related_edges"),
        limit=limit,
        key="edge_id",
        projector=lambda item: {
            "edge_id": _text(item.get("edge_id"), 256),
            "source_node_id": _text(item.get("source_node_id"), 256),
            "target_node_id": _text(item.get("target_node_id"), 256),
            "edge_type": _text(item.get("edge_type"), 128),
            "directly_supported_by_anchor": (
                str(item.get("evidence_id") or "") == evidence_id
            ),
            "linkage_basis": (
                "direct_evidence"
                if str(item.get("evidence_id") or "") == evidence_id
                else "related_node_evidence"
            ),
        },
    )
    graph_nodes, graph_node_count = _project_relation(
        trace.get("related_nodes"),
        limit=limit,
        key="node_id",
        projector=lambda item: {
            "node_id": _text(item.get("node_id"), 256),
            "node_type": _text(item.get("node_type"), 128),
            "label": _text(item.get("label"), 512),
            "status": _text(item.get("status"), 128),
        },
    )
    related_command_id = str(evidence.get("related_command_id") or "")
    commands, command_count = _project_relation(
        trace.get("related_commands"),
        limit=limit,
        key="command_id",
        projector=lambda item: {
            "command_id": _text(item.get("command_id"), 256),
            "task_id": _optional_text(item.get("task_id"), 256),
            "shell_type": _text(item.get("shell_type"), 64),
            "exit_code": (
                item.get("exit_code")
                if type(item.get("exit_code")) is int
                else None
            ),
            "started_at": _optional_text(item.get("started_at"), 64),
            "finished_at": _optional_text(item.get("finished_at"), 64),
            "output_sha256": _text(item.get("output_sha256"), 64),
            "evidence_ref": (
                evidence_id
                if str(item.get("evidence_id") or "") == evidence_id
                else None
            ),
            "linkage_basis": _command_linkage_basis(
                item,
                evidence_id=evidence_id,
                related_command_id=related_command_id,
            ),
        },
    )
    related_task_id = str(evidence.get("related_task_id") or "")
    command_task_ids = {
        str(item.get("task_id") or "")
        for item in (
            trace.get("related_commands")
            if isinstance(trace.get("related_commands"), list)
            else []
        )
        if isinstance(item, dict) and item.get("task_id")
    }
    tasks, task_count = _project_relation(
        trace.get("related_tasks"),
        limit=limit,
        key="task_id",
        projector=lambda item: {
            "task_id": _text(item.get("task_id"), 256),
            "status": _text(item.get("status"), 128),
            "priority": (
                item.get("priority")
                if type(item.get("priority")) is int
                else None
            ),
            "evidence_ref": (
                evidence_id
                if str(item.get("related_evidence_id") or "") == evidence_id
                else None
            ),
            "linkage_basis": _task_linkage_basis(
                item,
                evidence_id=evidence_id,
                related_task_id=related_task_id,
                command_task_ids=command_task_ids,
            ),
        },
    )
    audit_events, audit_count = _project_relation(
        trace.get("audit_events"),
        limit=limit,
        key="audit_id",
        projector=lambda item: {
            "audit_id": _text(item.get("audit_id"), 256),
            "action_type": _text(item.get("action_type"), 256),
            "created_at": _optional_text(item.get("created_at"), 64),
            "references_anchor": True,
        },
    )
    relation_counts = {
        "graph_edges": _count(graph_edge_count, len(graph_edges)),
        "graph_nodes": _count(graph_node_count, len(graph_nodes)),
        "commands": _count(command_count, len(commands)),
        "tasks": _count(task_count, len(tasks)),
        "audit_events": _count(audit_count, len(audit_events)),
    }
    linkage_observed = any(
        count["total"] > 0 for count in relation_counts.values()
    )
    return {
        "evidence": {
            "evidence_id": evidence_id,
            "source_type": _text(evidence.get("source_type"), 128),
            "stored_rel_path": _relative_path(evidence.get("stored_rel_path")),
            "sha256": _text(evidence.get("sha256"), 64),
            "size": (
                evidence.get("size")
                if type(evidence.get("size")) is int and evidence.get("size") >= 0
                else 0
            ),
            "parser_status": _text(evidence.get("parser_status"), 128),
            "created_at": _optional_text(evidence.get("created_at"), 64),
            "related_task_id": _optional_text(
                evidence.get("related_task_id"), 256
            ),
            "related_command_id": _optional_text(
                evidence.get("related_command_id"), 256
            ),
        },
        "graph_edges": graph_edges,
        "graph_nodes": graph_nodes,
        "commands": commands,
        "tasks": tasks,
        "audit_events": audit_events,
        "relation_counts": relation_counts,
        "linkage_observed": linkage_observed,
        "coverage": {
            "current_store_scope_only": True,
            "negative_observation": not linkage_observed,
            "absence_not_proven": True,
            "relation_limit_applied": any(
                count["truncated"] is True for count in relation_counts.values()
            ),
        },
        "advisory_only": True,
        "confirmed_fact": False,
    }


def _project_relation(
    value: Any,
    *,
    limit: int,
    key: str,
    projector: Callable[[dict[str, Any]], dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    records = (
        [item for item in value if isinstance(item, dict)]
        if isinstance(value, list)
        else []
    )
    records.sort(key=lambda item: str(item.get(key) or ""))
    return [projector(item) for item in records[:limit]], len(records)


def _count(total: int, returned: int) -> dict[str, Any]:
    return {
        "total": total,
        "returned": returned,
        "truncated": total > returned,
    }


def _relative_path(value: Any) -> str:
    text = str(value or "").strip().replace("\\", "/")
    if not text or text.startswith("/") or re.match(r"(?i)^[a-z]:", text):
        return ""
    if any(part in {"", ".", ".."} for part in text.split("/")):
        return ""
    return text[:2_000]


def _command_linkage_basis(
    item: dict[str, Any],
    *,
    evidence_id: str,
    related_command_id: str,
) -> list[str]:
    basis: list[str] = []
    if str(item.get("evidence_id") or "") == evidence_id:
        basis.append("command_created_evidence")
    if (
        related_command_id
        and str(item.get("command_id") or "") == related_command_id
    ):
        basis.append("evidence_related_command")
    return basis or ["traceability_service_relation"]


def _task_linkage_basis(
    item: dict[str, Any],
    *,
    evidence_id: str,
    related_task_id: str,
    command_task_ids: set[str],
) -> list[str]:
    basis: list[str] = []
    task_id = str(item.get("task_id") or "")
    if str(item.get("related_evidence_id") or "") == evidence_id:
        basis.append("task_related_evidence")
    if related_task_id and task_id == related_task_id:
        basis.append("evidence_related_task")
    if task_id and task_id in command_task_ids:
        basis.append("related_command_task")
    return basis or ["traceability_service_relation"]


def _optional_text(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    return _text(value, limit)


def _text(value: Any, limit: int) -> str:
    text = str(value or "")
    text = _WINDOWS_ABSOLUTE_PATH.sub("[absolute-path]", text)
    return text[:limit]


__all__ = [
    "TRACEABILITY_READ_MAX_EVIDENCE_IDS",
    "TRACEABILITY_READ_MAX_RELATIONS",
    "TRACEABILITY_READ_SCHEMA_VERSION",
    "read_evidence_traceability",
]
