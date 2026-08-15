import json
from hashlib import sha256
from pathlib import Path
from collections.abc import Mapping
from typing import Any, Iterable

from sqlmodel import Session, select

from app.core.paths import RuntimePaths
from app.db.models import (
    AuditEventRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    TaskRecord,
    utc_now,
)
from app.db.session import create_session, create_sqlite_read_only_engine
from app.domain.investigation_claims import (
    GraphConfirmedClaimInput,
    parse_claim_projection,
)
from app.domain.investigation_runs import canonical_json
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir, safe_case_managed_path
from app.services.investigation_claims import (
    CLAIM_AUDIT_ACTION,
    VerifiedClaimProjection,
    graph_confirmed_inputs,
    verified_claim_projection_from_durable_store,
    verified_claim_projections_for_case,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore


VERIFIED_CLAIM_GRAPH_SCHEMA = "traceusb.verified_claim_graph.v1"
VERIFIED_CLAIM_GRAPH_V2_SCHEMA = "traceusb.verified_claim_graph.v2"
VERIFIED_CLAIM_GRAPH_AUDIT = "agent.claim.graph_projected"
VERIFIED_CLAIM_GRAPH_INVALIDATED_AUDIT = "agent.claim.graph_invalidated"
_VERIFIED_CLAIM_GRAPH_SCHEMA_PREFIX = "traceusb.verified_claim_graph."


class VerifiedClaimGraphError(RuntimeError):
    """A verified Claim cannot be projected without weakening Graph authority."""


def filter_graph_to_verified_claim_authority(
    graph: dict[str, list[dict[str, Any]]],
    claims: Iterable[Any],
    *,
    expected_case_id: str,
    runtime: RuntimePaths | None = None,
    claim_runtime_authority: Mapping[str, tuple[str, str]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Fail-closed filter for Claim-derived Graph records.

    ``read_graph`` also contains legacy, operator-created Graph records.  A
    report/review/handoff read must retain those records, but a stale or
    tampered ``AGN-CLAIM-*`` projection must never be presented as a confirmed
    fact merely because it still carries an Evidence ID.  This pure helper
    validates the deterministic Claim node/edge shape against the already
    verified Claim adapter input and durable Claim Audit authority, while
    leaving unrelated Graph records untouched.
    """

    # A read projection must be bound to the Case selected by the caller.  The
    # Claim adapter deliberately does not carry a Case ID in its public shape,
    # therefore accepting a Claim node without this explicit binding would let
    # a foreign Case-shaped record look authoritative on a read surface.
    if type(expected_case_id) is not str or not expected_case_id:
        raise ValueError("Verified Claim Graph filtering requires a Case ID.")

    claims_by_id: dict[str, Any] = {}
    conflicting_claim_ids: set[str] = set()
    for item in claims:
        claim_id = str(item.claim_id)
        previous = claims_by_id.get(claim_id)
        if previous is not None and previous != item:
            conflicting_claim_ids.add(claim_id)
            continue
        claims_by_id[claim_id] = item
    for claim_id in conflicting_claim_ids:
        claims_by_id.pop(claim_id, None)
    authority_was_provided = claim_runtime_authority is not None
    normalized_authority = {
        str(claim_id): value
        for claim_id, value in (claim_runtime_authority or {}).items()
        if isinstance(value, tuple) and len(value) == 2
    }
    if runtime is not None:
        durable_authority = _load_claim_runtime_authority(
            runtime,
            expected_case_id,
            claims_by_id.values(),
        )
        # An injected map is test/adapter convenience only; when a Runtime is
        # available it must agree with the durable Audit authority rather than
        # becoming a caller-controlled bypass.
        claim_runtime_authority = (
            {
                claim_id: value
                for claim_id, value in normalized_authority.items()
                if durable_authority.get(claim_id) == value
            }
            if authority_was_provided
            else durable_authority
        )
    elif normalized_authority:
        claim_runtime_authority = normalized_authority
    else:
        raise ValueError(
            "Verified Claim Graph filtering requires durable Claim authority."
        )
    accepted_nodes: set[str] = set()
    filtered_nodes: list[dict[str, Any]] = []
    canonical_evidence_nodes: dict[str, dict[str, Any]] = {}
    seen_evidence_ids: set[str] = set()
    ambiguous_evidence_ids: set[str] = set()
    # Collect EvidenceNode authority first: Graph rows are ordered by
    # ``node_id`` and a Claim node normally sorts before its EvidenceNode.
    # Claim acceptance therefore cannot depend on list order.
    for node in graph.get("nodes", []):
        evidence_id = _verified_evidence_id_from_node(node)
        if evidence_id is None or not evidence_id:
            continue
        if evidence_id in seen_evidence_ids:
            # Any second deterministic EvidenceNode identity is ambiguous,
            # even when its serialized content is byte-for-byte identical.
            # Do not select one arbitrarily, and keep the ID revoked if a
            # third duplicate appears later in the read projection.
            ambiguous_evidence_ids.add(evidence_id)
            canonical_evidence_nodes.pop(evidence_id, None)
            continue
        seen_evidence_ids.add(evidence_id)
        if evidence_id in ambiguous_evidence_ids or not _evidence_node_matches(
            node,
            evidence_id,
            expected_case_id=expected_case_id,
        ):
            continue
        canonical_evidence_nodes[evidence_id] = node

    for node in graph.get("nodes", []):
        properties = node.get("properties")
        is_claim_node = _is_verified_claim_node(node)
        if is_claim_node:
            claim_id = str(properties.get("claim_id") or "") if isinstance(properties, dict) else ""
            claim = claims_by_id.get(claim_id)
            if claim is None or not _claim_node_matches(
                node,
                claim,
                expected_case_id=expected_case_id,
                runtime_authority=claim_runtime_authority.get(claim_id),
            ) or any(
                str(evidence_id) not in canonical_evidence_nodes
                for evidence_id in claim.evidence_ids
            ):
                # Claim-looking records are never allowed to fall through to
                # the generic Graph surface: their identifiers are reserved
                # for the verified Claim projection.
                continue
            accepted_nodes.add(str(node.get("node_id") or ""))
            filtered_nodes.append(node)
            continue

        evidence_id = _verified_evidence_id_from_node(node)
        if evidence_id is not None:
            # Evidence nodes are not Claim nodes.  Preserve them on the
            # generic Graph surface, but only a canonical one can support a
            # verified Claim edge below.
            filtered_nodes.append(node)
            continue

        filtered_nodes.append(node)

    expected_edges: dict[str, tuple[str, str, str]] = {}
    for claim in claims_by_id.values():
        claim_node_id, _ = _verified_claim_graph_ids(str(claim.claim_id))
        for evidence_id in claim.evidence_ids:
            edge_id = _verified_claim_edge_id(str(claim.claim_id), str(evidence_id))
            expected_edges[edge_id] = (
                _verified_evidence_node_id(str(evidence_id)),
                claim_node_id,
                str(evidence_id),
            )

    filtered_edges: list[dict[str, Any]] = []
    for edge in graph.get("edges", []):
        is_claim_edge = _is_verified_claim_edge(edge)
        if not is_claim_edge:
            filtered_edges.append(edge)
            continue
        edge_id = str(edge.get("edge_id") or "")
        expected = expected_edges.get(edge_id)
        if expected is None:
            continue
        source_id, target_id, evidence_id = expected
        if (
            not _edge_has_canonical_shape(edge)
            or str(edge.get("case_id") or "") != expected_case_id
            or target_id not in accepted_nodes
            or str(edge.get("source_node_id") or "") != source_id
            or str(edge.get("target_node_id") or "") != target_id
            or str(edge.get("edge_type") or "") != "evidence_supports_hypothesis"
            or str(edge.get("evidence_id") or "") != evidence_id
            or evidence_id not in canonical_evidence_nodes
        ):
            continue
        filtered_edges.append(edge)

    return {"nodes": filtered_nodes, "edges": filtered_edges}


def _is_verified_claim_node(node: dict[str, Any]) -> bool:
    properties = node.get("properties")
    return (
        str(node.get("node_id") or "").startswith("AGN-CLAIM-")
        or (
            isinstance(properties, dict)
            and str(properties.get("schema_version") or "").startswith(
                _VERIFIED_CLAIM_GRAPH_SCHEMA_PREFIX
            )
            and bool(str(properties.get("claim_id") or ""))
        )
    )


def _is_verified_claim_edge(edge: dict[str, Any]) -> bool:
    return str(edge.get("edge_id") or "").startswith("AGE-CLAIM-") or str(
        edge.get("target_node_id") or ""
    ).startswith("AGN-CLAIM-")


def _claim_node_matches(
    node: dict[str, Any],
    claim: GraphConfirmedClaimInput,
    *,
    expected_case_id: str,
    runtime_authority: tuple[str, str] | None,
) -> bool:
    properties = node.get("properties")
    if (
        type(expected_case_id) is not str
        or not expected_case_id
        or not isinstance(properties, dict)
        or set(node) != {
            "node_id",
            "case_id",
            "node_type",
            "label",
            "status",
            "properties",
        }
    ):
        return False
    claim_id = str(claim.claim_id)
    expected_node_id, expected_graph_audit_id = _verified_claim_graph_ids(claim_id)
    expected_schema = (
        VERIFIED_CLAIM_GRAPH_V2_SCHEMA
        if claim.finding is not None
        else VERIFIED_CLAIM_GRAPH_SCHEMA
    )
    expected_finding = (
        claim.finding.model_dump(mode="json") if claim.finding is not None else None
    )
    expected_property_keys = {
        "schema_version",
        "claim_id",
        "run_id",
        "claim_tool_call_id",
        "evidence_ids",
        "source_tool_call_ids",
        "claim_audit_id",
        "graph_audit_id",
        "confirmed_fact",
        "advisory",
    }
    if claim.finding is not None:
        expected_property_keys.add("finding")
    if set(properties) != expected_property_keys:
        return False

    if (
        runtime_authority is None
        or type(runtime_authority) is not tuple
        or len(runtime_authority) != 2
        or not _bounded_graph_ref(runtime_authority[0])
        or not _bounded_graph_ref(runtime_authority[1])
    ):
        return False
    expected_run_id, expected_claim_tool_call_id = runtime_authority
    return (
        str(node.get("node_id") or "") == expected_node_id
        and node.get("case_id") == expected_case_id
        and node.get("node_type") == "HypothesisNode"
        and node.get("label") == claim.text
        and node.get("status") == "confirmed"
        and properties.get("schema_version") == expected_schema
        and properties.get("claim_id") == claim_id
        and properties.get("run_id") == expected_run_id
        and properties.get("claim_tool_call_id") == expected_claim_tool_call_id
        and properties.get("evidence_ids") == list(claim.evidence_ids)
        and properties.get("source_tool_call_ids") == list(claim.source_tool_call_ids)
        and properties.get("claim_audit_id") == claim.audit_id
        and properties.get("graph_audit_id") == expected_graph_audit_id
        and properties.get("confirmed_fact") is True
        and properties.get("advisory") is False
        and properties.get("finding") == expected_finding
    )


def _bounded_graph_ref(value: Any) -> bool:
    return type(value) is str and 0 < len(value) <= 256


def _load_claim_runtime_authority(
    runtime: RuntimePaths,
    case_id: str,
    claims: Iterable[GraphConfirmedClaimInput],
) -> dict[str, tuple[str, str]]:
    """Read and cross-check the durable Claim Audit links for a read surface.

    ``GraphConfirmedClaimInput`` intentionally exposes only bounded Claim
    surface fields.  The runtime and proposal ToolCall IDs remain in the
    durable ``agent.claim.proposed`` Audit; resolving them here prevents a
    tampered Graph node from substituting an arbitrary run/call pair while
    keeping those internal IDs out of report/review payloads.
    """

    try:
        db_path = safe_case_managed_path(runtime, case_id, "case.db")
        if not db_path.is_file():
            return {}
        engine = create_sqlite_read_only_engine(db_path)
    except (OSError, ValueError):
        return {}

    authority: dict[str, tuple[str, str]] = {}
    try:
        with Session(engine) as session:
            for claim in claims:
                claim_id = str(claim.claim_id)
                audit = session.get(AuditEventRecord, claim.audit_id)
                if (
                    audit is None
                    or audit.case_id != case_id
                    or audit.action_type != CLAIM_AUDIT_ACTION
                    or audit.target != claim_id
                ):
                    continue
                try:
                    details = json.loads(audit.details_json)
                    if (
                        not isinstance(details, dict)
                        or set(details)
                        != {
                            "schema_version",
                            "case_id",
                            "run_id",
                            "proposal_tool_call_id",
                            "claim_projection",
                        }
                        or details["case_id"] != case_id
                    ):
                        continue
                    projection = parse_claim_projection(details["claim_projection"])
                    projection_finding = getattr(projection, "finding", None)
                    claim_finding = claim.finding
                    if (
                        projection.schema_version != details["schema_version"]
                        or projection.audit_id != claim.audit_id
                        or projection.claim_id != claim_id
                        or projection.text != claim.text
                        or list(projection.valid_evidence_ids)
                        != list(claim.evidence_ids)
                        or list(projection.source_tool_call_ids)
                        != list(claim.source_tool_call_ids)
                        or projection.confirmed_fact is not True
                        or projection.advisory is not False
                        or canonical_json(
                            projection_finding.model_dump(mode="json")
                            if projection_finding is not None
                            else None
                        )
                        != canonical_json(
                            claim_finding.model_dump(mode="json")
                            if claim_finding is not None
                            else None
                        )
                    ):
                        continue
                    run_id = details["run_id"]
                    proposal_tool_call_id = details["proposal_tool_call_id"]
                except (
                    KeyError,
                    TypeError,
                    ValueError,
                    json.JSONDecodeError,
                ):
                    continue
                if not _bounded_graph_ref(run_id) or not _bounded_graph_ref(
                    proposal_tool_call_id
                ):
                    continue
                previous = authority.get(claim_id)
                current = (run_id, proposal_tool_call_id)
                if previous is not None and previous != current:
                    authority.pop(claim_id, None)
                    continue
                authority[claim_id] = current
    except (OSError, ValueError):
        return {}
    finally:
        engine.dispose()
    return authority


def _verified_evidence_id_from_node(node: dict[str, Any]) -> str | None:
    node_id = node.get("node_id")
    if type(node_id) is not str or not node_id.startswith("AGN-EVIDENCE-"):
        return None
    properties = node.get("properties")
    if not isinstance(properties, dict):
        return ""
    evidence_id = properties.get("evidence_id")
    return evidence_id if _bounded_graph_ref(evidence_id) else ""


def _evidence_node_matches(
    node: dict[str, Any],
    evidence_id: str,
    *,
    expected_case_id: str,
) -> bool:
    if not evidence_id or type(expected_case_id) is not str or not expected_case_id:
        return False
    expected_node_id = _verified_evidence_node_id(evidence_id)
    properties = node.get("properties")
    return (
        set(node)
        == {
            "node_id",
            "case_id",
            "node_type",
            "label",
            "status",
            "properties",
        }
        and isinstance(properties, dict)
        and set(properties) == {"schema_version", "evidence_id"}
        and node.get("node_id") == expected_node_id
        and node.get("case_id") == expected_case_id
        and node.get("node_type") == "EvidenceNode"
        and node.get("label") == evidence_id
        and node.get("status") == "active"
        and properties.get("schema_version") == VERIFIED_CLAIM_GRAPH_SCHEMA
        and properties.get("evidence_id") == evidence_id
    )


def _edge_has_canonical_shape(edge: dict[str, Any]) -> bool:
    return set(edge) == {
        "edge_id",
        "case_id",
        "source_node_id",
        "target_node_id",
        "edge_type",
        "evidence_id",
    }


def reconcile_case_verified_claim_graph(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> dict[str, Any]:
    """Discover all valid Case Claims, project them, and revoke stale Graph facts."""

    store = SQLiteRuntimeProjectionStore(runtime)
    return project_verified_claims_to_graph(
        runtime,
        store,
        case_id,
        verified_claim_projections_for_case(
            runtime,
            store,
            case_id=case_id,
        ),
    )


def project_verified_claims_to_graph(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    case_id: str,
    projections: list[VerifiedClaimProjection | None],
) -> dict[str, Any]:
    """Idempotently project live verified Claims and reconcile stale projections."""

    if Path(runtime.traceusb_home).resolve() != Path(store.runtime.traceusb_home).resolve():
        raise VerifiedClaimGraphError("Graph projection requires one TRACEUSB_HOME authority.")
    case_dir = safe_case_dir(runtime, case_id)
    db_path = safe_case_managed_path(runtime, case_id, "case.db")
    audit_path = safe_case_managed_path(runtime, case_id, "audit.log")
    if not case_dir.is_dir() or not db_path.is_file():
        raise FileNotFoundError(f"Case workspace is unavailable: {case_id}")

    incoming = graph_confirmed_inputs(
        projections,
        expected_case_id=case_id,
        expected_runtime=runtime,
    )
    existing = _existing_verified_claim_graph_nodes(db_path, case_id)
    retained: list[GraphConfirmedClaimInput] = []
    stale_claim_ids: set[str] = set()
    for claim_id, properties in existing.items():
        wrapper = verified_claim_projection_from_durable_store(
            runtime,
            store,
            case_id=case_id,
            run_id=str(properties.get("run_id") or ""),
            tool_call_id=str(properties.get("claim_tool_call_id") or ""),
        )
        verified = graph_confirmed_inputs(
            [wrapper],
            expected_case_id=case_id,
            expected_runtime=runtime,
        )
        if len(verified) == 1 and verified[0].claim_id == claim_id:
            retained.extend(verified)
        else:
            stale_claim_ids.add(claim_id)

    desired: dict[str, GraphConfirmedClaimInput] = {}
    for item in [*retained, *incoming]:
        previous = desired.get(item.claim_id)
        if previous is not None and previous != item:
            raise VerifiedClaimGraphError("Conflicting verified Claim projection input.")
        desired[item.claim_id] = item

    authority = {
        item.claim_id: _claim_runtime_authority(db_path, case_id, item)
        for item in desired.values()
    }
    audit_ids: list[str] = []
    projected: list[str] = []
    repaired: list[str] = []
    invalidated: list[str] = []
    with create_session(db_path) as session:
        try:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            for claim_id in sorted(stale_claim_ids):
                node_id, graph_audit_id = _verified_claim_graph_ids(claim_id)
                edges = session.exec(
                    select(GraphEdgeRecord)
                    .where(GraphEdgeRecord.case_id == case_id)
                    .where(GraphEdgeRecord.target_node_id == node_id)
                    .where(GraphEdgeRecord.edge_type == "evidence_supports_hypothesis")
                ).all()
                evidence_node_ids = {edge.source_node_id for edge in edges}
                for edge in edges:
                    session.delete(edge)
                node = session.get(GraphNodeRecord, node_id)
                if node is not None and node.case_id == case_id:
                    session.delete(node)
                session.flush()
                for evidence_node_id in evidence_node_ids:
                    remaining = session.exec(
                        select(GraphEdgeRecord).where(
                            (GraphEdgeRecord.source_node_id == evidence_node_id)
                            | (GraphEdgeRecord.target_node_id == evidence_node_id)
                        )
                    ).first()
                    evidence_node = session.get(GraphNodeRecord, evidence_node_id)
                    if remaining is None and evidence_node is not None:
                        try:
                            evidence_properties = json.loads(
                                evidence_node.properties_json
                            )
                        except (TypeError, ValueError, json.JSONDecodeError):
                            evidence_properties = {}
                        if (
                            evidence_node.case_id == case_id
                            and evidence_node.node_type == "EvidenceNode"
                            and evidence_properties.get("schema_version")
                            == VERIFIED_CLAIM_GRAPH_SCHEMA
                        ):
                            session.delete(evidence_node)
                invalidation_id = _graph_invalidation_audit_id(claim_id)
                details = {
                    "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                    "case_id": case_id,
                    "claim_id": claim_id,
                    "graph_node_id": node_id,
                    "prior_graph_audit_id": graph_audit_id,
                    "reason": "verified_claim_authority_invalid",
                }
                _upsert_graph_audit(
                    session,
                    audit_id=invalidation_id,
                    case_id=case_id,
                    action_type=VERIFIED_CLAIM_GRAPH_INVALIDATED_AUDIT,
                    target=claim_id,
                    details=details,
                )
                audit_ids.append(invalidation_id)
                invalidated.append(claim_id)

            for claim_id in sorted(desired):
                item = desired[claim_id]
                finding = item.finding
                claim_graph_schema = (
                    VERIFIED_CLAIM_GRAPH_V2_SCHEMA
                    if finding is not None
                    else VERIFIED_CLAIM_GRAPH_SCHEMA
                )
                run_id, tool_call_id = authority[claim_id]
                node_id, graph_audit_id = _verified_claim_graph_ids(claim_id)
                properties = {
                    "schema_version": claim_graph_schema,
                    "claim_id": claim_id,
                    "run_id": run_id,
                    "claim_tool_call_id": tool_call_id,
                    "evidence_ids": list(item.evidence_ids),
                    "source_tool_call_ids": list(item.source_tool_call_ids),
                    "claim_audit_id": item.audit_id,
                    "graph_audit_id": graph_audit_id,
                    "confirmed_fact": True,
                    "advisory": False,
                }
                if finding is not None:
                    properties["finding"] = finding.model_dump(mode="json")
                expected_properties = canonical_json(properties)
                node = session.get(GraphNodeRecord, node_id)
                if node is None:
                    session.add(
                        GraphNodeRecord(
                            node_id=node_id,
                            case_id=case_id,
                            node_type="HypothesisNode",
                            label=item.text,
                            status="confirmed",
                            properties_json=expected_properties,
                        )
                    )
                    projected.append(claim_id)
                elif (
                    node.case_id != case_id
                    or node.node_type != "HypothesisNode"
                    or node.label != item.text
                    or node.status != "confirmed"
                    or canonical_json(json.loads(node.properties_json)) != expected_properties
                ):
                    raise VerifiedClaimGraphError("Verified Claim Graph node conflicts with durable authority.")

                for evidence_id in item.evidence_ids:
                    evidence_node_id = _verified_evidence_node_id(evidence_id)
                    evidence_properties = canonical_json(
                        {
                            "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                            "evidence_id": evidence_id,
                        }
                    )
                    evidence_node = session.get(GraphNodeRecord, evidence_node_id)
                    if evidence_node is None:
                        session.add(
                            GraphNodeRecord(
                                node_id=evidence_node_id,
                                case_id=case_id,
                                node_type="EvidenceNode",
                                label=evidence_id,
                                status="active",
                                properties_json=evidence_properties,
                            )
                        )
                    elif (
                        evidence_node.case_id != case_id
                        or evidence_node.node_type != "EvidenceNode"
                        or evidence_node.label != evidence_id
                        or canonical_json(json.loads(evidence_node.properties_json))
                        != evidence_properties
                    ):
                        raise VerifiedClaimGraphError("Verified Claim Evidence node conflicts with durable authority.")
                    edge_id = _verified_claim_edge_id(claim_id, evidence_id)
                    edge = session.get(GraphEdgeRecord, edge_id)
                    if edge is None:
                        session.add(
                            GraphEdgeRecord(
                                edge_id=edge_id,
                                case_id=case_id,
                                source_node_id=evidence_node_id,
                                target_node_id=node_id,
                                edge_type="evidence_supports_hypothesis",
                                evidence_id=evidence_id,
                            )
                        )
                        if claim_id not in projected:
                            repaired.append(claim_id)
                    elif (
                        edge.case_id != case_id
                        or edge.source_node_id != evidence_node_id
                        or edge.target_node_id != node_id
                        or edge.edge_type != "evidence_supports_hypothesis"
                        or edge.evidence_id != evidence_id
                    ):
                        raise VerifiedClaimGraphError("Verified Claim Graph edge conflicts with durable authority.")

                details = {
                    "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                    "case_id": case_id,
                    "claim_id": claim_id,
                    "run_id": run_id,
                    "claim_tool_call_id": tool_call_id,
                    "graph_node_id": node_id,
                    "graph_edge_ids": [
                        _verified_claim_edge_id(claim_id, evidence_id)
                        for evidence_id in item.evidence_ids
                    ],
                    "evidence_ids": list(item.evidence_ids),
                    "claim_audit_id": item.audit_id,
                }
                _upsert_graph_audit(
                    session,
                    audit_id=graph_audit_id,
                    case_id=case_id,
                    action_type=VERIFIED_CLAIM_GRAPH_AUDIT,
                    target=claim_id,
                    details=details,
                )
                audit_ids.append(graph_audit_id)
            session.commit()
        except Exception:
            session.rollback()
            raise

    for audit_id in sorted(set(audit_ids)):
        mirror_existing_audit_event(case_dir, audit_id)
    safe_case_managed_path(runtime, case_id, "case.db")
    safe_case_managed_path(runtime, case_id, "audit.log")
    return {
        "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
        "case_id": case_id,
        "projected_claim_ids": sorted(set(projected)),
        "repaired_claim_ids": sorted(set(repaired)),
        "invalidated_claim_ids": sorted(set(invalidated)),
        "active_claim_ids": sorted(desired),
        "audit_ids": sorted(set(audit_ids)),
    }


def _existing_verified_claim_graph_nodes(
    db_path: Path, case_id: str
) -> dict[str, dict[str, Any]]:
    values: dict[str, dict[str, Any]] = {}
    with create_session(db_path) as session:
        nodes = session.exec(
            select(GraphNodeRecord).where(GraphNodeRecord.case_id == case_id)
        ).all()
        for node in nodes:
            try:
                properties = json.loads(node.properties_json)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if (
                isinstance(properties, dict)
                and properties.get("schema_version")
                in {VERIFIED_CLAIM_GRAPH_SCHEMA, VERIFIED_CLAIM_GRAPH_V2_SCHEMA}
                and properties.get("claim_id")
            ):
                values[str(properties["claim_id"])] = properties
    return values


def _claim_runtime_authority(
    db_path: Path,
    case_id: str,
    item: GraphConfirmedClaimInput,
) -> tuple[str, str]:
    with create_session(db_path) as session:
        audit = session.get(AuditEventRecord, item.audit_id)
        if (
            audit is None
            or audit.case_id != case_id
            or audit.action_type != CLAIM_AUDIT_ACTION
            or audit.target != item.claim_id
        ):
            raise VerifiedClaimGraphError("Verified Claim Audit authority is unavailable.")
        try:
            details = json.loads(audit.details_json)
            run_id = details["run_id"]
            tool_call_id = details["proposal_tool_call_id"]
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            raise VerifiedClaimGraphError("Verified Claim Audit authority is invalid.") from None
    if not isinstance(run_id, str) or not run_id or not isinstance(tool_call_id, str) or not tool_call_id:
        raise VerifiedClaimGraphError("Verified Claim Audit authority is invalid.")
    return run_id, tool_call_id


def _upsert_graph_audit(
    session,
    *,
    audit_id: str,
    case_id: str,
    action_type: str,
    target: str,
    details: dict[str, Any],
) -> None:
    expected = canonical_json(details)
    existing = session.get(AuditEventRecord, audit_id)
    if existing is None:
        session.add(
            AuditEventRecord(
                audit_id=audit_id,
                case_id=case_id,
                action_type=action_type,
                target=target,
                details_json=expected,
                created_at=utc_now(),
            )
        )
    elif (
        existing.case_id != case_id
        or existing.action_type != action_type
        or existing.target != target
        or canonical_json(json.loads(existing.details_json)) != expected
    ):
        raise VerifiedClaimGraphError("Deterministic Graph Audit conflicts with durable state.")


def _verified_claim_graph_ids(claim_id: str) -> tuple[str, str]:
    digest = sha256(claim_id.encode("utf-8")).hexdigest()[:24]
    return f"AGN-CLAIM-{digest}", f"AUD-AGGRAPH-{digest}"


def _verified_evidence_node_id(evidence_id: str) -> str:
    digest = sha256(evidence_id.encode("utf-8")).hexdigest()[:24]
    return f"AGN-EVIDENCE-{digest}"


def _verified_claim_edge_id(claim_id: str, evidence_id: str) -> str:
    digest = sha256(f"{claim_id}\0{evidence_id}".encode("utf-8")).hexdigest()[:24]
    return f"AGE-CLAIM-{digest}"


def _graph_invalidation_audit_id(claim_id: str) -> str:
    digest = sha256(claim_id.encode("utf-8")).hexdigest()[:24]
    return f"AUD-AGGRAPH-INVALID-{digest}"


def upsert_graph_records(
    case_dir: str | Path,
    case_id: str,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    db_path = Path(case_dir) / "case.db"
    with create_session(db_path) as session:
        for node in nodes:
            existing = session.get(GraphNodeRecord, node["node_id"])
            properties_json = json.dumps(
                node.get("properties", {}), ensure_ascii=False, sort_keys=True
            )
            if existing is None:
                session.add(
                    GraphNodeRecord(
                        node_id=node["node_id"],
                        case_id=case_id,
                        node_type=node["node_type"],
                        label=node["label"],
                        status=node.get("status", "active"),
                        properties_json=properties_json,
                    )
                )
            else:
                existing.case_id = case_id
                existing.node_type = node["node_type"]
                existing.label = node["label"]
                existing.status = node.get("status", "active")
                existing.properties_json = properties_json
                session.add(existing)

        for edge in edges:
            existing = session.get(GraphEdgeRecord, edge["edge_id"])
            if existing is None:
                session.add(GraphEdgeRecord(case_id=case_id, **edge))
            else:
                existing.case_id = case_id
                existing.source_node_id = edge["source_node_id"]
                existing.target_node_id = edge["target_node_id"]
                existing.edge_type = edge["edge_type"]
                existing.evidence_id = edge.get("evidence_id")
                session.add(existing)
        session.commit()

    return {"nodes": nodes, "edges": edges}


def upsert_task_records(
    case_dir: str | Path, case_id: str, task_defs: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    now = utc_now()
    db_path = Path(case_dir) / "case.db"
    with create_session(db_path) as session:
        for task_def in task_defs:
            existing = session.get(TaskRecord, task_def["task_id"])
            if existing is None:
                session.add(
                    TaskRecord(
                        case_id=case_id,
                        created_at=now,
                        updated_at=now,
                        **task_def,
                    )
                )
            else:
                existing.case_id = case_id
                existing.title = task_def["title"]
                existing.status = task_def.get("status", existing.status)
                existing.priority = task_def.get("priority", existing.priority)
                existing.blocker_reason = task_def.get("blocker_reason", "")
                existing.related_evidence_id = task_def.get("related_evidence_id")
                existing.updated_at = now
                session.add(existing)
        session.commit()
    return task_defs


def complete_waiting_nat_tasks(case_dir: str | Path, case_id: str) -> list[str]:
    db_path = Path(case_dir) / "case.db"
    completed_task_ids: list[str] = []
    now = utc_now()
    with create_session(db_path) as session:
        records = session.exec(
            select(TaskRecord)
            .where(TaskRecord.case_id == case_id)
            .where(TaskRecord.status == "waiting_customer")
        ).all()
        for record in records:
            searchable = f"{record.task_id} {record.title} {record.blocker_reason}".lower()
            if "nat" not in searchable and "路由器" not in searchable:
                continue
            record.status = "completed"
            record.blocker_reason = ""
            record.updated_at = now
            session.add(record)
            completed_task_ids.append(record.task_id)
        session.commit()
    return completed_task_ids


def find_graph_node_id_by_label(
    case_dir: str | Path, case_id: str, label: str
) -> str | None:
    db_path = Path(case_dir) / "case.db"
    with create_session(db_path) as session:
        record = session.exec(
            select(GraphNodeRecord)
            .where(GraphNodeRecord.case_id == case_id)
            .where(GraphNodeRecord.label == label)
        ).first()
        return record.node_id if record is not None else None
