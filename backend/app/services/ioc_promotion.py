from __future__ import annotations

from hashlib import sha1
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, EvidenceRecord, GraphNodeRecord, utc_now
from app.db.session import create_session
from app.domain.investigation_runs import canonical_json
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir


IOC_CANDIDATE_TYPES = ("ipv4", "domain", "url", "hash", "email")
IOC_PROMOTION_AUDIT = "ioc.promoted_to_graph"
IOC_PROMOTION_SCHEMA = "traceusb.ioc_candidate_promotion.v1"
MANUAL_IOC_PROMOTION_SOURCE = "manual_ioc_promotion"
RUNTIME_IOC_PROMOTION_SOURCE = "codex_runtime_ioc_promotion"


class IocPromotionError(RuntimeError):
    """The IOC candidate promotion could not preserve its durable authority."""


class IocPromotionConflict(IocPromotionError):
    pass


class IocPromotionValidationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def promote_ioc_candidate_to_graph(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    ioc_type: str,
    value: str,
    *,
    audit_id: str | None = None,
    promotion_source: str = MANUAL_IOC_PROMOTION_SOURCE,
    source_ref: str = "",
) -> dict[str, Any]:
    normalized_type, normalized_value = _normalized_candidate(ioc_type, value)
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database does not exist: {db_path}")
    if not evidence_id:
        raise IocPromotionValidationError(
            "ioc_evidence_required",
            "IOC candidate promotion requires one Evidence ID.",
        )
    if promotion_source not in {
        MANUAL_IOC_PROMOTION_SOURCE,
        RUNTIME_IOC_PROMOTION_SOURCE,
    }:
        raise IocPromotionValidationError(
            "ioc_promotion_source_invalid",
            "IOC promotion source is invalid.",
        )
    durable_audit_id = audit_id or f"AUD-{uuid4().hex}"
    node_id = ioc_candidate_node_id(normalized_type, normalized_value)
    details = {
        "schema_version": IOC_PROMOTION_SCHEMA,
        "case_id": case_id,
        "evidence_id": evidence_id,
        "ioc_type": normalized_type,
        "ioc_value": normalized_value,
        "node_id": node_id,
        "promotion_source": promotion_source,
        "source_ref": source_ref,
        "candidate_only": True,
        "reputation_checked": False,
        "confirmed_fact": False,
        "incident_attribution": False,
    }

    replayed = False
    node_properties: dict[str, Any] = {}
    with create_session(db_path) as session:
        try:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            evidence = session.get(EvidenceRecord, evidence_id)
            if evidence is None or evidence.case_id != case_id:
                raise FileNotFoundError(f"Evidence not found in case: {evidence_id}")
            _require_candidate_in_evidence(
                evidence,
                ioc_type=normalized_type,
                value=normalized_value,
            )

            existing_node = session.get(GraphNodeRecord, node_id)
            existing_audit = session.get(AuditEventRecord, durable_audit_id)
            if existing_audit is not None:
                _require_exact_audit(
                    existing_audit,
                    case_id=case_id,
                    evidence_id=evidence_id,
                    details=details,
                )
                node_properties = _require_compatible_node(
                    existing_node,
                    case_id=case_id,
                    ioc_type=normalized_type,
                    value=normalized_value,
                    evidence_id=evidence_id,
                )
                replayed = True
                session.commit()
            else:
                if existing_node is None:
                    node_properties = {
                        "ioc_type": normalized_type,
                        "evidence_ids": [evidence_id],
                        "source": promotion_source,
                        **({"source_refs": [source_ref]} if source_ref else {}),
                    }
                    existing_node = GraphNodeRecord(
                        node_id=node_id,
                        case_id=case_id,
                        node_type="ClueNode",
                        label=normalized_value,
                        status="candidate",
                        properties_json=canonical_json(node_properties),
                    )
                else:
                    node_properties = _require_compatible_node(
                        existing_node,
                        case_id=case_id,
                        ioc_type=normalized_type,
                        value=normalized_value,
                    )
                    node_properties["evidence_ids"] = sorted(
                        {
                            *(
                                str(item)
                                for item in node_properties.get("evidence_ids", [])
                                if item
                            ),
                            evidence_id,
                        }
                    )
                    if source_ref:
                        node_properties["source_refs"] = sorted(
                            {
                                *(
                                    str(item)
                                    for item in node_properties.get("source_refs", [])
                                    if item
                                ),
                                source_ref,
                            }
                        )
                    existing_node.properties_json = canonical_json(node_properties)
                session.add(existing_node)
                session.add(
                    AuditEventRecord(
                        audit_id=durable_audit_id,
                        case_id=case_id,
                        action_type=IOC_PROMOTION_AUDIT,
                        target=evidence_id,
                        details_json=canonical_json(details),
                        created_at=utc_now(),
                    )
                )
                session.commit()
        except Exception:
            session.rollback()
            raise

    mirror_existing_audit_event(case_dir, durable_audit_id)
    return {
        "schema_version": IOC_PROMOTION_SCHEMA,
        "node_id": node_id,
        "node_type": "ClueNode",
        "node_status": "candidate",
        "ioc_type": normalized_type,
        "ioc_value": normalized_value,
        "evidence_id": evidence_id,
        "evidence_ids": sorted(
            str(item) for item in node_properties.get("evidence_ids", []) if item
        ),
        "audit_id": durable_audit_id,
        "replayed": replayed,
        "candidate_only": True,
        "reputation_checked": False,
        "confirmed_fact": False,
        "incident_attribution": False,
    }


def ioc_candidate_node_id(ioc_type: str, value: str) -> str:
    digest = sha1(f"{ioc_type}:{value}".encode("utf-8")).hexdigest()[:16]
    return f"NODE-IOC-{digest.upper()}"


def _normalized_candidate(ioc_type: str, value: str) -> tuple[str, str]:
    if type(ioc_type) is not str or ioc_type != ioc_type.strip().lower():
        raise IocPromotionValidationError(
            "ioc_type_invalid",
            "IOC type must be a canonical closed value.",
        )
    if ioc_type not in IOC_CANDIDATE_TYPES:
        raise IocPromotionValidationError(
            "ioc_type_invalid",
            "IOC type is not supported by the deterministic extractor.",
        )
    if type(value) is not str or not value or value != value.strip():
        raise IocPromotionValidationError(
            "ioc_value_invalid",
            "IOC candidate value must be nonempty and must not be padded.",
        )
    return ioc_type, value


def _require_candidate_in_evidence(
    evidence: EvidenceRecord,
    *,
    ioc_type: str,
    value: str,
) -> None:
    notes = _json_object(evidence.notes)
    summary = notes.get("ioc_summary")
    values = summary.get(ioc_type) if isinstance(summary, dict) else None
    if not isinstance(values, list) or value not in values:
        raise IocPromotionValidationError(
            "ioc_candidate_not_in_evidence",
            "IOC value is not present in the selected Evidence ioc_summary.",
        )


def _require_compatible_node(
    node: GraphNodeRecord | None,
    *,
    case_id: str,
    ioc_type: str,
    value: str,
    evidence_id: str | None = None,
) -> dict[str, Any]:
    if (
        node is None
        or node.case_id != case_id
        or node.node_type != "ClueNode"
        or node.label != value
        or node.status != "candidate"
    ):
        raise IocPromotionConflict(
            "IOC candidate node identity conflicts with existing Graph state."
        )
    properties = _json_object(node.properties_json)
    evidence_ids = properties.get("evidence_ids")
    if (
        properties.get("ioc_type") != ioc_type
        or not isinstance(evidence_ids, list)
        or any(type(item) is not str or not item for item in evidence_ids)
        or (evidence_id is not None and evidence_id not in evidence_ids)
    ):
        raise IocPromotionConflict(
            "IOC candidate node properties conflict with durable promotion state."
        )
    source_refs = properties.get("source_refs")
    if source_refs is not None and (
        not isinstance(source_refs, list)
        or any(type(item) is not str or not item for item in source_refs)
    ):
        raise IocPromotionConflict(
            "IOC candidate node source refs are invalid."
        )
    return properties


def _require_exact_audit(
    audit: AuditEventRecord,
    *,
    case_id: str,
    evidence_id: str,
    details: dict[str, Any],
) -> None:
    if (
        audit.case_id != case_id
        or audit.action_type != IOC_PROMOTION_AUDIT
        or audit.target != evidence_id
        or audit.details_json != canonical_json(details)
    ):
        raise IocPromotionConflict(
            "IOC candidate promotion Audit conflicts with durable state."
        )


def _json_object(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value or "{}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
