from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, GraphEdgeRecord, GraphNodeRecord, utc_now
from app.db.session import create_session
from app.domain.investigation_claims import AnyClaimProjection, parse_claim_projection
from app.domain.investigation_runs import (
    ClaimClassification,
    ToolCallStatus,
    ToolCategory,
    canonical_json,
)
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir
from app.services.investigation_claims import (
    CLAIM_TOOL_NAME,
    verified_hypothesis_projection_from_durable_store,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore


RUNTIME_GRAPH_HYPOTHESIS_COMMIT = "graph_hypothesis_commit"
RUNTIME_GRAPH_HYPOTHESIS_AUDIT = "agent.hypothesis.graph_committed"
RUNTIME_GRAPH_HYPOTHESIS_SCHEMA = "traceusb.runtime_graph_hypothesis.v1"


class RuntimeGraphError(RuntimeError):
    """The server-bound Graph mutation cannot preserve authority."""


class RuntimeGraphConflict(RuntimeGraphError):
    pass


class RuntimeGraphValidationError(RuntimeGraphError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RuntimeGraphHypothesisService:
    def __init__(
        self,
        runtime: RuntimePaths,
        *,
        store: SQLiteRuntimeProjectionStore | None = None,
    ):
        self._runtime = runtime
        self._store = store or SQLiteRuntimeProjectionStore(runtime)
        self._authority_home = Path(runtime.traceusb_home).resolve(strict=False)
        if (
            Path(self._store.runtime.traceusb_home).resolve(strict=False)
            != self._authority_home
        ):
            raise RuntimeGraphConflict(
                "Graph authorities must share one canonical TRACEUSB_HOME."
            )

    def commit(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
    ) -> dict[str, Any]:
        normalized = _plain_mapping(arguments)
        claim_id = str(normalized.get("claim_id") or "")
        if not claim_id:
            raise RuntimeGraphValidationError(
                "graph_claim_required",
                "Graph hypothesis commit requires claim_id.",
            )
        aggregate, current_sequence = self._validate_context(
            case_id,
            run_id,
            tool_call_id,
            normalized,
        )
        claim_call_id = self._prior_hypothesis_claim_call_id(
            aggregate,
            case_id=case_id,
            run_id=run_id,
            current_sequence=current_sequence,
            claim_id=claim_id,
        )
        verified = verified_hypothesis_projection_from_durable_store(
            self._runtime,
            self._store,
            case_id=case_id,
            run_id=run_id,
            tool_call_id=claim_call_id,
        )
        if verified is None:
            raise RuntimeGraphValidationError(
                "graph_claim_authority_invalid",
                "Hypothesis Claim authority or current Evidence integrity is invalid.",
            )
        projection = verified.projection
        if (
            projection.claim_id != claim_id
            or projection.effective_classification
            is not ClaimClassification.HYPOTHESIS
            or not projection.valid_evidence_ids
            or not projection.advisory
            or projection.confirmed_fact
        ):
            raise RuntimeGraphValidationError(
                "graph_claim_not_eligible",
                "Only an accepted Evidence-backed hypothesis may enter Graph.",
            )

        ids = _graph_ids(
            case_id=case_id,
            run_id=run_id,
            graph_tool_call_id=tool_call_id,
            projection=projection,
        )
        case_dir = safe_case_dir(self._runtime, case_id)
        db_path = case_dir / "case.db"
        expected_node = _hypothesis_node(
            projection,
            run_id=run_id,
            claim_tool_call_id=claim_call_id,
            graph_tool_call_id=tool_call_id,
            graph_audit_id=ids["audit_id"],
            node_id=ids["node_id"],
        )
        expected_evidence_nodes = {
            evidence_id: _evidence_node(evidence_id)
            for evidence_id in projection.valid_evidence_ids
        }
        expected_edges = {
            evidence_id: _support_edge(
                claim_id,
                evidence_id,
                node_id=ids["node_id"],
            )
            for evidence_id in projection.valid_evidence_ids
        }
        audit_details = {
            "schema_version": RUNTIME_GRAPH_HYPOTHESIS_SCHEMA,
            "case_id": case_id,
            "run_id": run_id,
            "graph_tool_call_id": tool_call_id,
            "claim_tool_call_id": claim_call_id,
            "claim_id": claim_id,
            "claim_audit_id": projection.audit_id,
            "graph_node_id": ids["node_id"],
            "graph_edge_ids": sorted(
                item["edge_id"] for item in expected_edges.values()
            ),
            "evidence_ids": list(projection.valid_evidence_ids),
            "source_tool_call_ids": list(projection.source_tool_call_ids),
            "advisory": True,
            "confirmed_fact": False,
        }

        replayed = False
        with create_session(db_path) as session:
            try:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                existing_audit = session.get(AuditEventRecord, ids["audit_id"])
                existing_node = session.get(GraphNodeRecord, ids["node_id"])
                if existing_audit is not None:
                    _require_exact_audit(
                        existing_audit,
                        case_id=case_id,
                        claim_id=claim_id,
                        details=audit_details,
                    )
                    _require_exact_node(existing_node, expected_node, case_id=case_id)
                    for evidence_id, expected in expected_evidence_nodes.items():
                        _require_exact_node(
                            session.get(GraphNodeRecord, expected["node_id"]),
                            expected,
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
                    replayed = True
                    session.commit()
                else:
                    if existing_node is not None:
                        if _is_same_claim_hypothesis(
                            existing_node,
                            claim_id,
                            case_id=case_id,
                        ):
                            raise RuntimeGraphValidationError(
                                "graph_hypothesis_already_committed",
                                "Hypothesis Claim is already committed by another ToolCall.",
                            )
                        raise RuntimeGraphConflict(
                            "Graph hypothesis node ID conflicts with existing state."
                        )
                    session.add(_node_record(case_id, expected_node))
                    for evidence_id, expected in expected_evidence_nodes.items():
                        existing_evidence = session.get(
                            GraphNodeRecord,
                            expected["node_id"],
                        )
                        if existing_evidence is None:
                            session.add(_node_record(case_id, expected))
                        else:
                            _require_exact_node(
                                existing_evidence,
                                expected,
                                case_id=case_id,
                            )
                        expected_edge = expected_edges[evidence_id]
                        existing_edge = session.get(
                            GraphEdgeRecord,
                            expected_edge["edge_id"],
                        )
                        if existing_edge is None:
                            session.add(_edge_record(case_id, expected_edge))
                        else:
                            _require_exact_edge(
                                existing_edge,
                                expected_edge,
                                case_id=case_id,
                            )
                    session.add(
                        AuditEventRecord(
                            audit_id=ids["audit_id"],
                            case_id=case_id,
                            action_type=RUNTIME_GRAPH_HYPOTHESIS_AUDIT,
                            target=claim_id,
                            details_json=canonical_json(audit_details),
                            created_at=utc_now(),
                        )
                    )
                    session.commit()
            except Exception:
                session.rollback()
                raise

        mirror_existing_audit_event(case_dir, ids["audit_id"])
        return {
            "schema_version": RUNTIME_GRAPH_HYPOTHESIS_SCHEMA,
            "claim_id": claim_id,
            "claim_tool_call_id": claim_call_id,
            "graph_tool_call_id": tool_call_id,
            "node_id": ids["node_id"],
            "edge_ids": sorted(item["edge_id"] for item in expected_edges.values()),
            "evidence_ids": list(projection.valid_evidence_ids),
            "claim_audit_id": projection.audit_id,
            "audit_id": ids["audit_id"],
            "replayed": replayed,
            "advisory": True,
            "confirmed_fact": False,
            "workflow_state_not_confirmed_fact": True,
        }

    def _validate_context(
        self,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: dict[str, Any],
    ):
        if Path(self._runtime.traceusb_home).resolve(strict=False) != self._authority_home:
            raise RuntimeGraphConflict(
                "Graph TRACEUSB_HOME authority changed after service construction."
            )
        aggregate = self._store.get_run(case_id, run_id)
        current = next(
            (item for item in aggregate.tool_calls if item.tool_call_id == tool_call_id),
            None,
        )
        steps = {item.step_id: item for item in aggregate.steps}
        current_step = steps.get(current.step_id) if current is not None else None
        if (
            aggregate.run.case_id != case_id
            or aggregate.run.run_id != run_id
            or current is None
            or current.case_id != case_id
            or current.run_id != run_id
            or current.tool_name != RUNTIME_GRAPH_HYPOTHESIS_COMMIT
            or current.category is not ToolCategory.WRITE_CASE
            or current.status is not ToolCallStatus.RUNNING
            or current_step is None
            or canonical_json(current.input) != canonical_json(arguments)
        ):
            raise RuntimeGraphConflict(
                "Graph mutation requires the matching running durable ToolCall."
            )
        return aggregate, current_step.sequence

    def _prior_hypothesis_claim_call_id(
        self,
        aggregate,
        *,
        case_id: str,
        run_id: str,
        current_sequence: int,
        claim_id: str,
    ) -> str:
        steps = {item.step_id: item for item in aggregate.steps}
        matches: list[str] = []
        for call in aggregate.tool_calls:
            step = steps.get(call.step_id)
            if (
                call.case_id != case_id
                or call.run_id != run_id
                or call.tool_name != CLAIM_TOOL_NAME
                or call.category is not ToolCategory.WRITE_CASE
                or call.status is not ToolCallStatus.COMPLETED
                or step is None
                or step.sequence >= current_sequence
            ):
                continue
            outcome = self._store.get_runtime_outcome(case_id, call.tool_call_id)
            if outcome is None or set(outcome.details) != {"claim_projection"}:
                continue
            try:
                projection = parse_claim_projection(
                    outcome.details["claim_projection"]
                )
            except (TypeError, ValueError):
                continue
            if projection.claim_id == claim_id:
                matches.append(call.tool_call_id)
        if len(matches) != 1:
            raise RuntimeGraphValidationError(
                "graph_claim_not_from_current_run",
                "claim_id must identify one prior completed Claim in the current Run.",
            )
        return matches[0]


def _graph_ids(
    *,
    case_id: str,
    run_id: str,
    graph_tool_call_id: str,
    projection: AnyClaimProjection,
) -> dict[str, str]:
    node_digest = sha256(projection.claim_id.encode("utf-8")).hexdigest()[:24]
    audit_digest = sha256(
        canonical_json(
            {
                "case_id": case_id,
                "run_id": run_id,
                "tool_call_id": graph_tool_call_id,
                "tool_name": RUNTIME_GRAPH_HYPOTHESIS_COMMIT,
            }
        ).encode("utf-8")
    ).hexdigest()[:24]
    return {
        "node_id": f"AGH-CLAIM-{node_digest}",
        "audit_id": f"AUD-AGHGRAPH-{audit_digest}",
    }


def _evidence_node_id(evidence_id: str) -> str:
    return f"AGH-EVIDENCE-{sha256(evidence_id.encode('utf-8')).hexdigest()[:24]}"


def _edge_id(claim_id: str, evidence_id: str) -> str:
    digest = sha256(f"{claim_id}\0{evidence_id}".encode("utf-8")).hexdigest()[:24]
    return f"AGH-EDGE-{digest}"


def _hypothesis_node(
    projection: AnyClaimProjection,
    *,
    run_id: str,
    claim_tool_call_id: str,
    graph_tool_call_id: str,
    graph_audit_id: str,
    node_id: str,
) -> dict[str, Any]:
    return {
        "node_id": node_id,
        "node_type": "HypothesisNode",
        "label": projection.text,
        "status": "unverified",
        "properties": {
            "schema_version": RUNTIME_GRAPH_HYPOTHESIS_SCHEMA,
            "claim_id": projection.claim_id,
            "run_id": run_id,
            "claim_tool_call_id": claim_tool_call_id,
            "graph_tool_call_id": graph_tool_call_id,
            "evidence_ids": list(projection.valid_evidence_ids),
            "source_tool_call_ids": list(projection.source_tool_call_ids),
            "claim_audit_id": projection.audit_id,
            "graph_audit_id": graph_audit_id,
            "claim_decision_snapshot": projection.decision.value,
            "advisory": True,
            "confirmed_fact": False,
            **(
                {
                    "finding": projection.finding.model_dump(mode="json"),
                }
                if getattr(projection, "finding", None) is not None
                else {}
            ),
        },
    }


def _evidence_node(evidence_id: str) -> dict[str, Any]:
    return {
        "node_id": _evidence_node_id(evidence_id),
        "node_type": "EvidenceNode",
        "label": evidence_id,
        "status": "active",
        "properties": {
            "schema_version": RUNTIME_GRAPH_HYPOTHESIS_SCHEMA,
            "evidence_id": evidence_id,
            "advisory_projection": True,
        },
    }


def _support_edge(
    claim_id: str,
    evidence_id: str,
    *,
    node_id: str,
) -> dict[str, Any]:
    return {
        "edge_id": _edge_id(claim_id, evidence_id),
        "source_node_id": _evidence_node_id(evidence_id),
        "target_node_id": node_id,
        "edge_type": "evidence_supports_hypothesis",
        "evidence_id": evidence_id,
    }


def _node_record(case_id: str, value: dict[str, Any]) -> GraphNodeRecord:
    return GraphNodeRecord(
        node_id=value["node_id"],
        case_id=case_id,
        node_type=value["node_type"],
        label=value["label"],
        status=value["status"],
        properties_json=canonical_json(value["properties"]),
    )


def _edge_record(case_id: str, value: dict[str, Any]) -> GraphEdgeRecord:
    return GraphEdgeRecord(case_id=case_id, **value)


def _require_exact_node(
    record: GraphNodeRecord | None,
    expected: dict[str, Any],
    *,
    case_id: str,
) -> None:
    if record is None:
        raise RuntimeGraphConflict("Expected Graph node is missing.")
    try:
        properties = canonical_json(json.loads(record.properties_json))
    except (TypeError, ValueError, json.JSONDecodeError):
        raise RuntimeGraphConflict("Graph node properties are invalid.") from None
    if (
        record.case_id != case_id
        or record.node_id != expected["node_id"]
        or record.node_type != expected["node_type"]
        or record.label != expected["label"]
        or record.status != expected["status"]
        or properties != canonical_json(expected["properties"])
    ):
        raise RuntimeGraphConflict("Graph node conflicts with durable authority.")


def _require_exact_edge(
    record: GraphEdgeRecord | None,
    expected: dict[str, Any],
    *,
    case_id: str,
) -> None:
    if (
        record is None
        or record.case_id != case_id
        or record.edge_id != expected["edge_id"]
        or record.source_node_id != expected["source_node_id"]
        or record.target_node_id != expected["target_node_id"]
        or record.edge_type != expected["edge_type"]
        or record.evidence_id != expected["evidence_id"]
    ):
        raise RuntimeGraphConflict("Graph edge conflicts with durable authority.")


def _require_exact_audit(
    record: AuditEventRecord,
    *,
    case_id: str,
    claim_id: str,
    details: dict[str, Any],
) -> None:
    try:
        observed = canonical_json(json.loads(record.details_json))
    except (TypeError, ValueError, json.JSONDecodeError):
        raise RuntimeGraphConflict("Graph Audit details are invalid.") from None
    if (
        record.case_id != case_id
        or record.action_type != RUNTIME_GRAPH_HYPOTHESIS_AUDIT
        or record.target != claim_id
        or observed != canonical_json(details)
    ):
        raise RuntimeGraphConflict("Graph Audit conflicts with durable authority.")


def _is_same_claim_hypothesis(
    record: GraphNodeRecord,
    claim_id: str,
    *,
    case_id: str,
) -> bool:
    try:
        properties = json.loads(record.properties_json)
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    return (
        record.case_id == case_id
        and record.node_type == "HypothesisNode"
        and isinstance(properties, dict)
        and properties.get("schema_version") == RUNTIME_GRAPH_HYPOTHESIS_SCHEMA
        and properties.get("claim_id") == claim_id
    )


def _plain_mapping(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise RuntimeGraphValidationError(
            "graph_input_invalid",
            "Graph input must be an object.",
        )
    return json.loads(canonical_json(dict(value)))


__all__ = [
    "RUNTIME_GRAPH_HYPOTHESIS_AUDIT",
    "RUNTIME_GRAPH_HYPOTHESIS_COMMIT",
    "RUNTIME_GRAPH_HYPOTHESIS_SCHEMA",
    "RuntimeGraphConflict",
    "RuntimeGraphHypothesisService",
    "RuntimeGraphValidationError",
]
