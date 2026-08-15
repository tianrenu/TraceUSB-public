from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.cases import safe_case_dir
from app.services.field_mapping import CANONICAL_SCHEMA_VERSION
from app.services.importers import detect_format, load_text
from app.services.mapping_header_aliases import aliases_for_source_type, normalize_header
from app.services.nat_schema import NAT_SOURCE_SCHEMAS, NatSourceSchema


GENERIC_WARNING = "Generic sample-backed suggestion only; not verified vendor support."
PREVIEW_GATE_WARNING = (
    "Header Assist only prefills the form; review Preview before Apply Mapping."
)
NO_SUGGESTION_WARNING = (
    "No confident mapping suggestion from current CSV headers; fill Field Mapping manually."
)
DEFAULT_CONSTANTS = {"timezone": "+08:00"}
SOURCE_TYPE_ORDER = ("firewall_log", "router_nat", "dhcp_inventory")


def suggest_field_mapping(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database does not exist: {case_id}")

    evidence = _load_evidence(db_path, case_id, evidence_id)
    source_path = _resolve_evidence_path(runtime, evidence)
    text = load_text(source_path)
    detected_format = detect_format(source_path, text)
    if detected_format != "csv":
        raise ValueError("source Evidence must be CSV for mapping suggestion.")
    source_headers = _read_csv_headers(source_path)
    if not source_headers:
        raise ValueError("CSV header is empty.")

    candidates = [
        _candidate_for_schema(schema, source_headers)
        for schema in NAT_SOURCE_SCHEMAS.values()
    ]
    candidates.sort(
        key=lambda item: (
            -int(item["matched_required_count"]),
            -float(item["score"]),
            SOURCE_TYPE_ORDER.index(str(item["target_source_type"])),
        )
    )
    top = candidates[0] if candidates else None
    if top is None or top["confidence"] == "none":
        suggested_target_source_type = None
        suggested_confidence = "none"
        column_map: dict[str, str] = {}
        field_suggestions: list[dict[str, str]] = []
        warnings = [NO_SUGGESTION_WARNING, GENERIC_WARNING, PREVIEW_GATE_WARNING]
    else:
        suggested_target_source_type = top["target_source_type"]
        suggested_confidence = top["confidence"]
        column_map = dict(top["column_map"])
        field_suggestions = list(top["field_suggestions"])
        warnings = [GENERIC_WARNING, PREVIEW_GATE_WARNING]

    mapped_columns = set(column_map.values())
    return {
        "case_id": case_id,
        "source_evidence_id": evidence.evidence_id,
        "source_sha256": evidence.sha256,
        "detected_format": detected_format,
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "suggested_target_source_type": suggested_target_source_type,
        "suggested_confidence": suggested_confidence,
        "source_headers": source_headers,
        "column_map": column_map,
        "constants": dict(DEFAULT_CONSTANTS),
        "time_format": None,
        "field_suggestions": field_suggestions,
        "candidate_source_types": candidates,
        "unmatched_source_columns": [
            header for header in source_headers if header not in mapped_columns
        ],
        "warnings": warnings,
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
        },
    }


def _load_evidence(db_path: Path, case_id: str, evidence_id: str) -> EvidenceRecord:
    with create_session(db_path) as session:
        evidence = session.exec(
            select(EvidenceRecord).where(
                EvidenceRecord.evidence_id == evidence_id,
                EvidenceRecord.case_id == case_id,
            )
        ).first()
        if evidence is None:
            raise FileNotFoundError(f"Evidence not found in case: {evidence_id}")
        return evidence


def _resolve_evidence_path(runtime: RuntimePaths, evidence: EvidenceRecord) -> Path:
    if evidence.stored_rel_path:
        try:
            rel_path = runtime.abs_from_rel(evidence.stored_rel_path)
            if rel_path.is_file():
                return rel_path
        except ValueError:
            pass
    abs_path = Path(evidence.stored_abs_path)
    if abs_path.is_file():
        return abs_path
    raise FileNotFoundError(f"Evidence file not found: {evidence.evidence_id}")


def _read_csv_headers(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        return [str(header) for header in (reader.fieldnames or []) if str(header)]


def _candidate_for_schema(
    schema: NatSourceSchema,
    source_headers: list[str],
) -> dict[str, Any]:
    alias_index = _alias_index(schema.source_type)
    normalized_headers = {
        normalize_header(header): header for header in source_headers if header
    }
    column_map: dict[str, str] = {}
    field_suggestions: list[dict[str, str]] = []

    for canonical_field in schema.normalized_csv_fields:
        for normalized_alias in alias_index.get(canonical_field, ()):
            source_column = normalized_headers.get(normalized_alias)
            if source_column:
                column_map[canonical_field] = source_column
                field_suggestions.append(
                    {
                        "canonical_field": canonical_field,
                        "source_column": source_column,
                        "confidence": "high",
                        "matched_by": "alias_exact",
                        "rationale": "header normalized match",
                    }
                )
                break

    matched_required = [
        field for field in schema.required_for_import if field in column_map
    ]
    matched_optional = [field for field in schema.optional if field in column_map]
    missing_required = [
        field for field in schema.required_for_import if field not in column_map
    ]
    confidence = _confidence_for_counts(
        matched_required_count=len(matched_required),
        required_count=len(schema.required_for_import),
    )
    score = float(len(matched_required)) + (0.5 * len(matched_optional))
    return {
        "target_source_type": schema.source_type,
        "confidence": confidence,
        "matched_required_count": len(matched_required),
        "required_count": len(schema.required_for_import),
        "matched_optional_count": len(matched_optional),
        "score": score,
        "missing_required_fields": missing_required,
        "column_map": column_map,
        "field_suggestions": field_suggestions,
    }


def _alias_index(source_type: str) -> dict[str, tuple[str, ...]]:
    return {
        field: tuple(normalize_header(alias) for alias in aliases)
        for field, aliases in aliases_for_source_type(source_type).items()
    }


def _confidence_for_counts(matched_required_count: int, required_count: int) -> str:
    if matched_required_count <= 0:
        return "none"
    if matched_required_count == required_count:
        return "high"
    if matched_required_count >= max(1, required_count // 2):
        return "medium"
    return "low"
