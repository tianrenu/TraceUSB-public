from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, GraphEdgeRecord, GraphNodeRecord
from app.db.session import create_session
from app.domain.investigation_runs import ToolCallStatus, ToolCategory, canonical_json
from app.services.audit import mirror_existing_audit_event
from app.services.case_graph import (
    _upsert_graph_audit,
    reconcile_case_verified_claim_graph,
)
from app.services.cases import safe_case_dir
from app.services.investigation_claims import (
    verified_hypothesis_projection_from_durable_store,
)
from app.services.investigation_store import (
    RunStoreError,
    SQLiteRuntimeProjectionStore,
)
from app.services.runtime_graph import (
    RUNTIME_GRAPH_HYPOTHESIS_AUDIT,
    RUNTIME_GRAPH_HYPOTHESIS_COMMIT,
    RUNTIME_GRAPH_HYPOTHESIS_SCHEMA,
    RuntimeGraphError,
    _evidence_node,
    _graph_ids,
    _hypothesis_node,
    _require_exact_audit,
    _require_exact_edge,
    _require_exact_node,
    _support_edge,
)


RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT = (
    "agent.hypothesis.graph_invalidated"
)
RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_SCHEMA = (
    "traceusb.runtime_graph_hypothesis_invalidation.v1"
)


class RuntimeGraphReconciliationError(RuntimeError):
    """Advisory Graph state cannot be reconciled without ambiguous ownership."""


@dataclass(frozen=True, slots=True)
class _InvalidProjection:
    node: GraphNodeRecord
    claim_id: str
    graph_tool_call_id: str
    reasons: tuple[str, ...]


def reconcile_case_runtime_graph(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> dict[str, Any]:
    """Run confirmed then advisory reconciliation as independent fail-fast phases."""

    confirmed = reconcile_case_verified_claim_graph(runtime, case_id=case_id)
    advisory = reconcile_case_advisory_hypothesis_graph(
        runtime,
        case_id=case_id,
    )
    return {
        "schema_version": "traceusb.runtime_graph_reconciliation.v1",
        "case_id": case_id,
        "confirmed": confirmed,
        "advisory": advisory,
    }


def reconcile_case_advisory_hypothesis_graph(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> dict[str, Any]:
    """Remove invalid active advisory projections without auto-restoring them."""

    store = SQLiteRuntimeProjectionStore(runtime)
    if (
        Path(runtime.traceusb_home).resolve(strict=False)
        != Path(store.runtime.traceusb_home).resolve(strict=False)
    ):
        raise RuntimeGraphReconciliationError(
            "Graph reconciliation requires one canonical TRACEUSB_HOME."
        )
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not db_path.is_file():
        raise FileNotFoundError(f"Case workspace is unavailable: {case_id}")

    repaired_mirror_ids = _repair_invalidation_mirrors(case_dir, case_id)
    candidates = _advisory_nodes(db_path, case_id)
    retained: list[str] = []
    invalid: list[_InvalidProjection] = []
    for node in candidates:
        observed, reasons = _validate_projection(
            runtime,
            store,
            case_id=case_id,
            db_path=db_path,
            node=node,
        )
        if reasons:
            invalid.append(
                _InvalidProjection(
                    node=node,
                    claim_id=str(observed.get("claim_id") or node.node_id),
                    graph_tool_call_id=str(
                        observed.get("graph_tool_call_id") or ""
                    ),
                    reasons=tuple(sorted(set(reasons))),
                )
            )
        else:
            retained.append(str(observed["claim_id"]))

    invalidated: list[str] = []
    audit_ids: list[str] = []
    with create_session(db_path) as session:
        try:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            for item in invalid:
                current = session.get(GraphNodeRecord, item.node.node_id)
                if current is None:
                    continue
                if _node_snapshot(current) != _node_snapshot(item.node):
                    raise RuntimeGraphReconciliationError(
                        "Advisory Graph node changed during reconciliation."
                    )
                touching = session.exec(
                    select(GraphEdgeRecord).where(
                        (GraphEdgeRecord.source_node_id == current.node_id)
                        | (GraphEdgeRecord.target_node_id == current.node_id)
                    )
                ).all()
                unexpected = [
                    edge
                    for edge in touching
                    if not (
                        edge.case_id == case_id
                        and edge.edge_id.startswith("AGH-EDGE-")
                        and edge.target_node_id == current.node_id
                        and edge.source_node_id.startswith("AGH-EVIDENCE-")
                        and edge.edge_type == "evidence_supports_hypothesis"
                    )
                ]
                if unexpected:
                    raise RuntimeGraphReconciliationError(
                        "Advisory Graph node has edges outside Runtime ownership."
                    )
                evidence_node_ids = {edge.source_node_id for edge in touching}
                for edge in touching:
                    session.delete(edge)
                session.delete(current)
                session.flush()
                for evidence_node_id in evidence_node_ids:
                    remaining = session.exec(
                        select(GraphEdgeRecord).where(
                            (GraphEdgeRecord.source_node_id == evidence_node_id)
                            | (GraphEdgeRecord.target_node_id == evidence_node_id)
                        )
                    ).first()
                    evidence_node = session.get(GraphNodeRecord, evidence_node_id)
                    if (
                        remaining is None
                        and evidence_node is not None
                        and _owned_advisory_evidence_node(
                            evidence_node,
                            case_id=case_id,
                        )
                    ):
                        session.delete(evidence_node)

                audit_id = _invalidation_audit_id(
                    case_id=case_id,
                    node_id=item.node.node_id,
                    claim_id=item.claim_id,
                    graph_tool_call_id=item.graph_tool_call_id,
                )
                details = {
                    "schema_version": (
                        RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_SCHEMA
                    ),
                    "case_id": case_id,
                    "claim_id": item.claim_id,
                    "graph_node_id": item.node.node_id,
                    "graph_tool_call_id": item.graph_tool_call_id,
                    "prior_graph_audit_id": _observed_graph_audit_id(item.node),
                    "reasons": list(item.reasons),
                    "confirmed_fact": False,
                    "advisory": True,
                }
                _upsert_graph_audit(
                    session,
                    audit_id=audit_id,
                    case_id=case_id,
                    action_type=RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT,
                    target=item.claim_id,
                    details=details,
                )
                audit_ids.append(audit_id)
                invalidated.append(item.claim_id)
            session.commit()
        except Exception:
            session.rollback()
            raise

    for audit_id in sorted(set(audit_ids)):
        mirror_existing_audit_event(case_dir, audit_id)
    return {
        "schema_version": RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_SCHEMA,
        "case_id": case_id,
        "retained_claim_ids": sorted(set(retained)),
        "invalidated_claim_ids": sorted(set(invalidated)),
        "audit_ids": sorted(set(audit_ids)),
        "repaired_mirror_ids": sorted(set(repaired_mirror_ids)),
    }


def _validate_projection(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    *,
    case_id: str,
    db_path: Path,
    node: GraphNodeRecord,
) -> tuple[dict[str, Any], list[str]]:
    reasons: list[str] = []
    try:
        properties = json.loads(node.properties_json)
    except (TypeError, ValueError, json.JSONDecodeError):
        properties = {}
        reasons.append("graph_node_properties_invalid")
    if type(properties) is not dict:
        properties = {}
        reasons.append("graph_node_properties_invalid")
    if (
        node.case_id != case_id
        or node.node_type != "HypothesisNode"
        or not node.node_id.startswith("AGH-CLAIM-")
        or properties.get("schema_version") != RUNTIME_GRAPH_HYPOTHESIS_SCHEMA
    ):
        reasons.append("graph_node_authority_invalid")

    claim_id = str(properties.get("claim_id") or "")
    run_id = str(properties.get("run_id") or "")
    claim_tool_call_id = str(properties.get("claim_tool_call_id") or "")
    graph_tool_call_id = str(properties.get("graph_tool_call_id") or "")
    if not all((claim_id, run_id, claim_tool_call_id, graph_tool_call_id)):
        reasons.append("graph_node_authority_incomplete")
        return properties, reasons

    try:
        aggregate = store.get_run(case_id, run_id)
    except RunStoreError:
        reasons.append("runtime_run_authority_invalid")
        return properties, reasons
    graph_call = next(
        (
            call
            for call in aggregate.tool_calls
            if call.tool_call_id == graph_tool_call_id
        ),
        None,
    )
    if (
        graph_call is None
        or graph_call.case_id != case_id
        or graph_call.run_id != run_id
        or graph_call.tool_name != RUNTIME_GRAPH_HYPOTHESIS_COMMIT
        or graph_call.category is not ToolCategory.WRITE_CASE
        or graph_call.status is not ToolCallStatus.COMPLETED
        or graph_call.input != {"claim_id": claim_id}
    ):
        reasons.append("graph_tool_call_authority_invalid")
        return properties, reasons

    verified = verified_hypothesis_projection_from_durable_store(
        runtime,
        store,
        case_id=case_id,
        run_id=run_id,
        tool_call_id=claim_tool_call_id,
    )
    if verified is None:
        reasons.append("hypothesis_claim_authority_invalid")
        return properties, reasons
    projection = verified.projection
    ids = _graph_ids(
        case_id=case_id,
        run_id=run_id,
        graph_tool_call_id=graph_tool_call_id,
        projection=projection,
    )
    expected_node = _hypothesis_node(
        projection,
        run_id=run_id,
        claim_tool_call_id=claim_tool_call_id,
        graph_tool_call_id=graph_tool_call_id,
        graph_audit_id=ids["audit_id"],
        node_id=ids["node_id"],
    )
    expected_edges = {
        evidence_id: _support_edge(
            claim_id,
            evidence_id,
            node_id=ids["node_id"],
        )
        for evidence_id in projection.valid_evidence_ids
    }
    outcome = store.get_runtime_outcome(case_id, graph_tool_call_id)
    if (
        outcome is None
        or outcome.status is not ToolCallStatus.COMPLETED
        or outcome.evidence_refs != projection.valid_evidence_ids
        or outcome.audit_refs != [projection.audit_id, ids["audit_id"]]
        or outcome.details.get("claim_id") != claim_id
        or outcome.details.get("claim_tool_call_id") != claim_tool_call_id
        or outcome.details.get("graph_tool_call_id") != graph_tool_call_id
        or outcome.details.get("node_id") != ids["node_id"]
        or outcome.details.get("edge_ids")
        != sorted(edge["edge_id"] for edge in expected_edges.values())
        or outcome.details.get("evidence_ids")
        != projection.valid_evidence_ids
        or outcome.details.get("audit_id") != ids["audit_id"]
        or outcome.details.get("advisory") is not True
        or outcome.details.get("confirmed_fact") is not False
    ):
        reasons.append("graph_tool_outcome_authority_invalid")
        return properties, reasons

    audit_details = {
        "schema_version": RUNTIME_GRAPH_HYPOTHESIS_SCHEMA,
        "case_id": case_id,
        "run_id": run_id,
        "graph_tool_call_id": graph_tool_call_id,
        "claim_tool_call_id": claim_tool_call_id,
        "claim_id": claim_id,
        "claim_audit_id": projection.audit_id,
        "graph_node_id": ids["node_id"],
        "graph_edge_ids": sorted(
            edge["edge_id"] for edge in expected_edges.values()
        ),
        "evidence_ids": list(projection.valid_evidence_ids),
        "source_tool_call_ids": list(projection.source_tool_call_ids),
        "advisory": True,
        "confirmed_fact": False,
    }
    with create_session(db_path) as session:
        try:
            _require_exact_node(node, expected_node, case_id=case_id)
            for evidence_id in projection.valid_evidence_ids:
                expected_evidence = _evidence_node(evidence_id)
                _require_exact_node(
                    session.get(GraphNodeRecord, expected_evidence["node_id"]),
                    expected_evidence,
                    case_id=case_id,
                )
                _require_exact_edge(
                    session.get(
                        GraphEdgeRecord,
                        expected_edges[evidence_id]["edge_id"],
                    ),
                    expected_edges[evidence_id],
                    case_id=case_id,
                )
            audit = session.get(AuditEventRecord, ids["audit_id"])
            if audit is None:
                raise RuntimeGraphReconciliationError(
                    "Graph commit Audit is missing."
                )
            _require_exact_audit(
                audit,
                case_id=case_id,
                claim_id=claim_id,
                details=audit_details,
            )
        except (RuntimeGraphError, RuntimeGraphReconciliationError):
            reasons.append("graph_projection_state_invalid")
    return properties, reasons


def _advisory_nodes(db_path: Path, case_id: str) -> list[GraphNodeRecord]:
    with create_session(db_path) as session:
        return list(
            session.exec(
                select(GraphNodeRecord)
                .where(GraphNodeRecord.case_id == case_id)
                .where(GraphNodeRecord.node_id.startswith("AGH-CLAIM-"))
                .order_by(GraphNodeRecord.node_id)
            ).all()
        )


def _repair_invalidation_mirrors(case_dir: Path, case_id: str) -> list[str]:
    with create_session(case_dir / "case.db") as session:
        audit_ids = list(
            session.exec(
                select(AuditEventRecord.audit_id)
                .where(AuditEventRecord.case_id == case_id)
                .where(
                    AuditEventRecord.action_type
                    == RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT
                )
                .order_by(AuditEventRecord.audit_id)
            ).all()
        )
    for audit_id in audit_ids:
        mirror_existing_audit_event(case_dir, audit_id)
    return audit_ids


def _owned_advisory_evidence_node(
    node: GraphNodeRecord,
    *,
    case_id: str,
) -> bool:
    try:
        properties = json.loads(node.properties_json)
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    return (
        node.case_id == case_id
        and node.node_id.startswith("AGH-EVIDENCE-")
        and node.node_type == "EvidenceNode"
        and isinstance(properties, dict)
        and properties.get("schema_version") == RUNTIME_GRAPH_HYPOTHESIS_SCHEMA
        and properties.get("advisory_projection") is True
    )


def _node_snapshot(node: GraphNodeRecord) -> str:
    return canonical_json(
        {
            "node_id": node.node_id,
            "case_id": node.case_id,
            "node_type": node.node_type,
            "label": node.label,
            "status": node.status,
            "properties_json": node.properties_json,
        }
    )


def _observed_graph_audit_id(node: GraphNodeRecord) -> str:
    try:
        properties = json.loads(node.properties_json)
    except (TypeError, ValueError, json.JSONDecodeError):
        return ""
    if not isinstance(properties, dict):
        return ""
    return str(properties.get("graph_audit_id") or "")


def _invalidation_audit_id(
    *,
    case_id: str,
    node_id: str,
    claim_id: str,
    graph_tool_call_id: str,
) -> str:
    digest = sha256(
        canonical_json(
            {
                "case_id": case_id,
                "node_id": node_id,
                "claim_id": claim_id,
                "graph_tool_call_id": graph_tool_call_id,
            }
        ).encode("utf-8")
    ).hexdigest()[:24]
    return f"AUD-AGHGRAPH-INVALID-{digest}"


__all__ = [
    "RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT",
    "RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_SCHEMA",
    "RuntimeGraphReconciliationError",
    "reconcile_case_advisory_hypothesis_graph",
    "reconcile_case_runtime_graph",
]
