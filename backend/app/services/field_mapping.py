from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha1
from pathlib import Path
from typing import Any

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.cases import safe_case_dir
from app.services.evidence import sha256_file
from app.services.importers import detect_format, load_csv_rows, load_text
from app.services.nat_schema import NatSourceSchema, get_nat_schema


CANONICAL_SCHEMA_VERSION = "v1"


@dataclass(frozen=True)
class FieldMappingRequest:
    evidence_id: str
    target_source_type: str
    column_map: dict[str, str]
    constants: dict[str, str] | None = None
    time_format: str | None = None
    preview_limit: int = 20
    transforms: dict[str, dict[str, Any]] | None = None


@dataclass(frozen=True)
class FieldMappingTemplateRequest:
    name: str
    target_source_type: str
    column_map: dict[str, str]
    constants: dict[str, str] | None = None
    time_format: str | None = None
    transforms: dict[str, dict[str, Any]] | None = None


@dataclass(frozen=True)
class NormalizedMappingRows:
    source_evidence_id: str
    target_source_type: str
    profile_id: str
    normalized_rel_path: str
    normalized_abs_path: str
    rows: list[dict[str, str]]


@dataclass(frozen=True)
class _MappingContext:
    case_dir: Path
    db_path: Path
    evidence: EvidenceRecord
    source_path: Path
    schema: NatSourceSchema
    source_headers: list[str]
    source_rows: list[dict[str, str]]
    column_map: dict[str, str]
    constants: dict[str, str]
    transforms: dict[str, dict[str, Any]]
    missing_source_columns: list[str]
    missing_required_fields: list[str]
    unmapped_source_columns: list[str]
    normalized_rows: list[dict[str, str]]
    time_parse_warnings: list[dict[str, Any]]
    transform_preview: list[dict[str, Any]]
    transform_warnings: list[dict[str, Any]]


def preview_field_mapping(
    runtime: RuntimePaths,
    case_id: str,
    request: FieldMappingRequest,
) -> dict[str, Any]:
    context = _build_mapping_context(runtime, case_id, request)
    safe_preview_limit = max(int(request.preview_limit), 0)
    preview_rows = context.normalized_rows[:safe_preview_limit]
    return {
        "case_id": case_id,
        "source_evidence_id": context.evidence.evidence_id,
        "target_source_type": context.schema.source_type,
        "preview_rows": preview_rows,
        "transforms": context.transforms,
        "transform_preview": context.transform_preview,
        "transform_warnings": context.transform_warnings,
        "missing_required_fields": context.missing_required_fields,
        "unknown_canonical_fields": [],
        "missing_source_columns": context.missing_source_columns,
        "unmapped_source_columns": context.unmapped_source_columns,
        "time_parse_warnings": context.time_parse_warnings,
        "row_count_total": len(context.source_rows),
        "row_count_previewed": len(preview_rows),
        "source_sha256": context.evidence.sha256,
    }


def apply_field_mapping(
    runtime: RuntimePaths,
    case_id: str,
    request: FieldMappingRequest,
) -> dict[str, Any]:
    context = _build_mapping_context(runtime, case_id, request)
    blockers: list[str] = []
    if context.missing_source_columns:
        blockers.append(
            "missing source columns: " + ", ".join(context.missing_source_columns)
        )
    if context.missing_required_fields:
        blockers.append(
            "missing required fields: " + ", ".join(context.missing_required_fields)
        )
    if blockers:
        raise ValueError("; ".join(blockers))

    profile_id = _profile_id(
        case_id=case_id,
        source_evidence_id=context.evidence.evidence_id,
        target_source_type=context.schema.source_type,
        column_map=context.column_map,
        constants=context.constants,
        transforms=context.transforms,
        time_format=request.time_format,
    )
    normalized_path = (
        context.case_dir
        / "derived"
        / "normalized"
        / (
            f"{context.evidence.evidence_id}.{context.schema.source_type}."
            f"{profile_id}.normalized.csv"
        )
    )
    profile_path = context.case_dir / "config" / "mappings" / f"{profile_id}.json"
    normalized_path.parent.mkdir(parents=True, exist_ok=True)
    profile_path.parent.mkdir(parents=True, exist_ok=True)

    _write_normalized_csv(
        normalized_path,
        context.schema.normalized_csv_fields,
        context.normalized_rows,
    )
    normalized_sha256 = sha256_file(normalized_path)
    normalized_rel_path = runtime.rel_to_home(normalized_path).as_posix()

    profile = {
        "profile_id": profile_id,
        "case_id": case_id,
        "source_evidence_id": context.evidence.evidence_id,
        "target_source_type": context.schema.source_type,
        "column_map": context.column_map,
        "constants": context.constants,
        "transforms": context.transforms,
        "time_format": request.time_format,
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "normalized_rel_path": normalized_rel_path,
        "normalized_sha256": normalized_sha256,
        "source_sha256": context.evidence.sha256,
        "row_count": len(context.normalized_rows),
        "time_parse_warnings": context.time_parse_warnings,
        "transform_warnings": context.transform_warnings,
    }
    profile_path.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )
    profile_sha256 = sha256_file(profile_path)
    profile_rel_path = runtime.rel_to_home(profile_path).as_posix()

    audit_details = {
        "case_id": case_id,
        "source_evidence_id": context.evidence.evidence_id,
        "target_source_type": context.schema.source_type,
        "profile_id": profile_id,
        "column_map": context.column_map,
        "constants": context.constants,
        "transforms": context.transforms,
        "time_format": request.time_format,
        "normalized_abs_path": str(normalized_path.resolve()),
        "normalized_rel_path": normalized_rel_path,
        "normalized_sha256": normalized_sha256,
        "profile_abs_path": str(profile_path.resolve()),
        "profile_rel_path": profile_rel_path,
        "profile_sha256": profile_sha256,
        "row_count": len(context.normalized_rows),
        "source_sha256": context.evidence.sha256,
        "transform_warnings": context.transform_warnings,
    }
    audit_id = append_audit_event(
        context.case_dir,
        "import.mapping.applied",
        audit_details,
    )

    return {
        "case_id": case_id,
        "source_evidence_id": context.evidence.evidence_id,
        "target_source_type": context.schema.source_type,
        "profile_id": profile_id,
        "normalized_abs_path": str(normalized_path.resolve()),
        "normalized_rel_path": normalized_rel_path,
        "normalized_sha256": normalized_sha256,
        "profile_abs_path": str(profile_path.resolve()),
        "profile_rel_path": profile_rel_path,
        "profile_sha256": profile_sha256,
        "row_count": len(context.normalized_rows),
        "transforms": context.transforms,
        "transform_preview": context.transform_preview,
        "transform_warnings": context.transform_warnings,
        "lineage": {
            "kind": "derived_normalized_csv",
            "source_evidence_id": context.evidence.evidence_id,
        },
        "time_parse_warnings": context.time_parse_warnings,
        "audit": {
            "action_type": "import.mapping.applied",
            "audit_id": audit_id,
        },
    }


def save_mapping_template(
    runtime: RuntimePaths,
    case_id: str,
    request: FieldMappingTemplateRequest,
) -> dict[str, Any]:
    case_dir, _ = _require_case_db(runtime, case_id)
    template_payload = _build_template_payload(case_id, request)
    template_id = str(template_payload["template_id"])
    template_path = _template_dir(case_dir) / f"{template_id}.json"
    template_path.parent.mkdir(parents=True, exist_ok=True)
    template_path.write_text(
        json.dumps(template_payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )
    template_sha256 = sha256_file(template_path)
    template_rel_path = runtime.rel_to_home(template_path).as_posix()

    audit_details = {
        "case_id": case_id,
        "template_id": template_id,
        "name": template_payload["name"],
        "target_source_type": template_payload["target_source_type"],
        "column_map": template_payload["column_map"],
        "constants": template_payload["constants"],
        "transforms": template_payload["transforms"],
        "time_format": template_payload["time_format"],
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "template_abs_path": str(template_path.resolve()),
        "template_rel_path": template_rel_path,
        "template_sha256": template_sha256,
    }
    audit_id = append_audit_event(
        case_dir,
        "mapping.template.saved",
        audit_details,
    )

    return {
        **template_payload,
        "template_abs_path": str(template_path.resolve()),
        "template_rel_path": template_rel_path,
        "template_sha256": template_sha256,
        "audit": {
            "action_type": "mapping.template.saved",
            "audit_id": audit_id,
        },
    }


def list_mapping_templates(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir, _ = _require_case_db(runtime, case_id)
    templates_dir = _template_dir(case_dir)
    if not templates_dir.is_dir():
        return {"case_id": case_id, "templates": [], "warnings": []}

    templates: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for template_path in sorted(templates_dir.glob("*.json")):
        try:
            templates.append(
                _load_template_response(runtime, case_dir, template_path)
            )
        except Exception as exc:
            warnings.append(
                {
                    "type": "mapping_template_load_failed",
                    "severity": "warning",
                    "message": str(exc),
                    "template_path": str(template_path),
                }
            )
    return {"case_id": case_id, "templates": templates, "warnings": warnings}


def get_mapping_template(
    runtime: RuntimePaths,
    case_id: str,
    template_id: str,
) -> dict[str, Any]:
    case_dir, _ = _require_case_db(runtime, case_id)
    safe_template_id = _safe_template_id(template_id)
    template_path = _template_dir(case_dir) / f"{safe_template_id}.json"
    if not template_path.is_file():
        raise FileNotFoundError(f"Mapping template not found: {safe_template_id}")
    return _load_template_response(runtime, case_dir, template_path)


def load_normalized_mapping_rows(
    runtime: RuntimePaths,
    case_dir: str | Path,
) -> tuple[list[NormalizedMappingRows], list[dict[str, Any]]]:
    case_dir_path = Path(case_dir).resolve()
    mapping_dir = case_dir_path / "config" / "mappings"
    if not mapping_dir.is_dir():
        return [], []

    loaded: list[NormalizedMappingRows] = []
    blockers: list[dict[str, Any]] = []
    normalized_root = (case_dir_path / "derived" / "normalized").resolve()
    for profile_path in sorted(mapping_dir.glob("*.json")):
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
            normalized_rel_path = _required_profile_string(
                profile,
                "normalized_rel_path",
                profile_path,
            )
            normalized_abs_path = runtime.abs_from_rel(normalized_rel_path).resolve()
            if not normalized_abs_path.is_file():
                raise FileNotFoundError(
                    f"normalized CSV not found: {normalized_rel_path}"
                )
            _validate_profile_case_id(profile, case_dir_path, profile_path)
            _validate_normalized_path(
                normalized_abs_path,
                normalized_root,
                normalized_rel_path,
            )
            expected_sha256 = _required_profile_string(
                profile,
                "normalized_sha256",
                profile_path,
            )
            actual_sha256 = sha256_file(normalized_abs_path)
            if actual_sha256 != expected_sha256:
                raise ValueError(
                    "normalized CSV sha256 mismatch for "
                    f"{normalized_rel_path}: expected {expected_sha256}, got {actual_sha256}"
                )
            rows = load_csv_rows(normalized_abs_path)
            loaded.append(
                NormalizedMappingRows(
                    source_evidence_id=_required_profile_string(
                        profile,
                        "source_evidence_id",
                        profile_path,
                    ),
                    target_source_type=_required_profile_string(
                        profile,
                        "target_source_type",
                        profile_path,
                    ),
                    profile_id=_required_profile_string(
                        profile,
                        "profile_id",
                        profile_path,
                    ),
                    normalized_rel_path=normalized_rel_path,
                    normalized_abs_path=str(normalized_abs_path),
                    rows=rows,
                )
            )
        except Exception as exc:
            blockers.append(
                {
                    "type": "mapping_profile_load_failed",
                    "severity": "warning",
                    "message": str(exc),
                    "profile_path": str(profile_path),
                }
            )
    return loaded, blockers


def _build_mapping_context(
    runtime: RuntimePaths,
    case_id: str,
    request: FieldMappingRequest,
) -> _MappingContext:
    case_dir, db_path = _require_case_db(runtime, case_id)
    evidence = _load_evidence(db_path, case_id, request.evidence_id)
    source_path = _resolve_evidence_path(runtime, evidence)
    _require_csv_source(source_path)

    schema = get_nat_schema(request.target_source_type)
    column_map = dict(request.column_map or {})
    constants = dict(request.constants or {})
    transforms = _clean_transforms(request.transforms)
    unknown = sorted(
        (set(column_map) | set(constants) | set(transforms)) - schema.accepted_fields
    )
    if unknown:
        raise ValueError("unknown canonical fields: " + ", ".join(unknown))

    source_headers, source_rows = _read_csv(source_path)
    header_set = set(source_headers)
    referenced_source_columns = {value for value in column_map.values() if value}
    for transform in transforms.values():
        referenced_source_columns.update(_transform_source_columns(transform))
    missing_source_columns = sorted(referenced_source_columns - header_set)
    missing_required_fields = _missing_required_fields(
        schema=schema,
        column_map=column_map,
        constants=constants,
        transforms=transforms,
        available_headers=header_set,
    )
    unmapped_source_columns = sorted(header_set - referenced_source_columns)
    (
        normalized_rows,
        time_parse_warnings,
        transform_preview,
        transform_warnings,
    ) = _normalize_rows(
        schema=schema,
        source_rows=source_rows,
        column_map=column_map,
        constants=constants,
        transforms=transforms,
        time_format=request.time_format,
        preview_limit=request.preview_limit,
    )
    return _MappingContext(
        case_dir=case_dir,
        db_path=db_path,
        evidence=evidence,
        source_path=source_path,
        schema=schema,
        source_headers=source_headers,
        source_rows=source_rows,
        column_map=column_map,
        constants=constants,
        transforms=transforms,
        missing_source_columns=missing_source_columns,
        missing_required_fields=missing_required_fields,
        unmapped_source_columns=unmapped_source_columns,
        normalized_rows=normalized_rows,
        time_parse_warnings=time_parse_warnings,
        transform_preview=transform_preview,
        transform_warnings=transform_warnings,
    )


def _build_template_payload(
    case_id: str,
    request: FieldMappingTemplateRequest,
) -> dict[str, Any]:
    schema = get_nat_schema(request.target_source_type)
    name = str(request.name or "").strip()
    if not name:
        raise ValueError("mapping template name is required.")
    column_map = {
        str(field): str(source_column)
        for field, source_column in dict(request.column_map or {}).items()
        if str(field).strip() and str(source_column).strip()
    }
    constants = {
        str(field): str(value)
        for field, value in dict(request.constants or {}).items()
        if str(field).strip() and str(value).strip()
    }
    transforms = _clean_transforms(request.transforms)
    _validate_mapping_fields(schema, column_map, constants, transforms)
    time_format = request.time_format.strip() if request.time_format else None
    created_at = datetime.now(timezone.utc).isoformat()
    template_id = _template_id(
        case_id=case_id,
        name=name,
        target_source_type=schema.source_type,
        column_map=column_map,
        constants=constants,
        transforms=transforms,
        time_format=time_format,
    )
    return {
        "template_id": template_id,
        "case_id": case_id,
        "name": name,
        "target_source_type": schema.source_type,
        "column_map": column_map,
        "constants": constants,
        "transforms": transforms,
        "time_format": time_format,
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "created_at": created_at,
    }


def _load_template_response(
    runtime: RuntimePaths,
    case_dir: Path,
    template_path: Path,
) -> dict[str, Any]:
    payload = json.loads(template_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{template_path} must contain a JSON object.")
    template_id = _required_template_string(payload, "template_id", template_path)
    if f"{template_id}.json" != template_path.name:
        raise ValueError(
            f"{template_path} filename does not match template_id: {template_id}"
        )
    template_case_id = _required_template_string(payload, "case_id", template_path)
    if template_case_id != case_dir.name:
        raise ValueError(
            f"template case_id mismatch: expected {case_dir.name}, got {template_case_id}"
        )
    schema_version = _required_template_string(
        payload,
        "canonical_schema_version",
        template_path,
    )
    if schema_version != CANONICAL_SCHEMA_VERSION:
        raise ValueError(
            "mapping template canonical schema version mismatch: "
            f"expected {CANONICAL_SCHEMA_VERSION}, got {schema_version}"
        )
    target_source_type = _required_template_string(
        payload,
        "target_source_type",
        template_path,
    )
    schema = get_nat_schema(target_source_type)
    column_map = _string_dict(payload.get("column_map"), "column_map", template_path)
    constants = _string_dict(payload.get("constants"), "constants", template_path)
    transforms = _clean_transforms(payload.get("transforms"))
    _validate_mapping_fields(schema, column_map, constants, transforms)
    _required_template_string(payload, "name", template_path)
    _required_template_string(payload, "created_at", template_path)
    return {
        **payload,
        "column_map": column_map,
        "constants": constants,
        "transforms": transforms,
        "template_abs_path": str(template_path.resolve()),
        "template_rel_path": runtime.rel_to_home(template_path).as_posix(),
        "template_sha256": sha256_file(template_path),
    }


def _template_dir(case_dir: Path) -> Path:
    return case_dir / "config" / "mappings" / "templates"


def _safe_template_id(template_id: str) -> str:
    safe_value = str(template_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", safe_value):
        raise FileNotFoundError(f"Mapping template not found: {template_id}")
    return safe_value


def _template_id(
    *,
    case_id: str,
    name: str,
    target_source_type: str,
    column_map: dict[str, str],
    constants: dict[str, str],
    transforms: dict[str, dict[str, Any]],
    time_format: str | None,
) -> str:
    digest_payload = {
        "case_id": case_id,
        "name": name,
        "target_source_type": target_source_type,
        "column_map": column_map,
        "constants": constants,
        "transforms": transforms,
        "time_format": time_format,
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
    }
    digest = sha1(
        json.dumps(
            digest_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()[:12]
    return f"MAPT-{target_source_type}-{digest}"


def _validate_mapping_fields(
    schema: NatSourceSchema,
    column_map: dict[str, str],
    constants: dict[str, str],
    transforms: dict[str, dict[str, Any]] | None = None,
) -> None:
    transform_map = transforms or {}
    unknown = sorted(
        (set(column_map) | set(constants) | set(transform_map)) - schema.accepted_fields
    )
    if unknown:
        raise ValueError("unknown canonical fields: " + ", ".join(unknown))
    for transform in transform_map.values():
        _transform_source_columns(transform)


def _required_template_string(
    payload: dict[str, Any],
    key: str,
    template_path: Path,
) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{template_path} missing required template field: {key}")
    return value


def _string_dict(value: Any, key: str, template_path: Path) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{template_path} template field must be an object: {key}")
    return {
        str(item_key): str(item_value)
        for item_key, item_value in value.items()
        if str(item_key).strip() and str(item_value).strip()
    }


def _require_case_db(runtime: RuntimePaths, case_id: str) -> tuple[Path, Path]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database does not exist: {case_id}")
    return case_dir, db_path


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


def _require_csv_source(path: Path) -> None:
    detected_format = detect_format(path, load_text(path))
    if detected_format != "csv":
        raise ValueError("source Evidence must be CSV for field mapping.")


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def _missing_required_fields(
    *,
    schema: NatSourceSchema,
    column_map: dict[str, str],
    constants: dict[str, str],
    transforms: dict[str, dict[str, Any]],
    available_headers: set[str],
) -> list[str]:
    missing: list[str] = []
    for field_name in schema.required_for_import:
        if field_name in constants:
            continue
        if field_name in transforms and all(
            source_column in available_headers
            for source_column in _transform_source_columns(transforms[field_name])
        ):
            continue
        source_column = column_map.get(field_name)
        if not source_column or source_column not in available_headers:
            missing.append(field_name)
    return missing


def _normalize_rows(
    *,
    schema: NatSourceSchema,
    source_rows: list[dict[str, str]],
    column_map: dict[str, str],
    constants: dict[str, str],
    transforms: dict[str, dict[str, Any]],
    time_format: str | None,
    preview_limit: int,
) -> tuple[list[dict[str, str]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    normalized_rows: list[dict[str, str]] = []
    warnings: list[dict[str, Any]] = []
    transform_preview: list[dict[str, Any]] = []
    transform_warnings: list[dict[str, Any]] = []
    fixed_offset = _parse_fixed_offset(constants.get("timezone", ""))
    safe_preview_limit = max(int(preview_limit), 0)

    for row_index, source_row in enumerate(source_rows, start=2):
        normalized: dict[str, str] = {}
        for canonical_field in schema.normalized_csv_fields:
            if canonical_field in constants:
                normalized[canonical_field] = str(constants[canonical_field])
                continue
            if canonical_field in transforms:
                value, warning, preview_item = _apply_transform(
                    source_row,
                    transforms[canonical_field],
                    row_index,
                    canonical_field,
                )
                normalized[canonical_field] = value
                if warning is not None:
                    transform_warnings.append(warning)
                if row_index - 1 <= safe_preview_limit:
                    transform_preview.append(preview_item)
                continue
            source_column = column_map.get(canonical_field, "")
            normalized[canonical_field] = (
                str(source_row.get(source_column, "")) if source_column else ""
            )

        if time_format:
            raw_time = normalized.get("event_time", "")
            try:
                parsed_time = datetime.strptime(raw_time, time_format)
                if parsed_time.tzinfo is None and fixed_offset is not None:
                    parsed_time = parsed_time.replace(tzinfo=fixed_offset)
                normalized["event_time"] = parsed_time.isoformat()
            except ValueError as exc:
                warnings.append(
                    {
                        "line_number": row_index,
                        "value": raw_time,
                        "time_format": time_format,
                        "error": str(exc),
                    }
                )

        normalized_rows.append(normalized)
    return normalized_rows, warnings, transform_preview, transform_warnings


def _clean_transforms(value: Any) -> dict[str, dict[str, Any]]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("transforms must be an object.")

    cleaned: dict[str, dict[str, Any]] = {}
    for raw_field, raw_config in value.items():
        field = str(raw_field or "").strip()
        if not field:
            continue
        if not isinstance(raw_config, dict):
            raise ValueError(f"transform for {field} must be an object.")
        transform_type = str(raw_config.get("type") or "").strip()
        if not transform_type:
            continue
        config = dict(raw_config)
        config["type"] = transform_type
        _transform_source_columns(config)
        if transform_type == "regex_extract":
            pattern = _required_transform_string(config, "pattern", transform_type)
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"invalid regex_extract pattern for {field}: {exc}") from exc
            if "group" in config:
                config["group"] = _transform_int(config.get("group"), "group", transform_type)
        elif transform_type == "split_part":
            separator = _required_transform_string(config, "separator", transform_type)
            if not separator:
                raise ValueError("split_part separator must not be empty.")
            config["index"] = _transform_int(config.get("index"), "index", transform_type)
        elif transform_type == "merge":
            config["separator"] = str(config.get("separator", ""))
        elif transform_type == "value_map":
            mapping = config.get("mapping")
            if not isinstance(mapping, dict):
                raise ValueError("value_map mapping must be an object.")
            config["mapping"] = {str(key): str(item) for key, item in mapping.items()}
            if "default" in config:
                config["default"] = str(config["default"])
        else:
            raise ValueError(f"unsupported transform type: {transform_type}")
        cleaned[field] = config
    return cleaned


def _transform_source_columns(config: dict[str, Any]) -> list[str]:
    transform_type = str(config.get("type") or "").strip()
    if transform_type in {"regex_extract", "split_part", "value_map"}:
        return [_required_transform_string(config, "source_column", transform_type)]
    if transform_type == "merge":
        source_columns = config.get("source_columns")
        if not isinstance(source_columns, list) or not source_columns:
            raise ValueError("merge source_columns must be a non-empty list.")
        result = [str(item).strip() for item in source_columns if str(item).strip()]
        if not result:
            raise ValueError("merge source_columns must contain at least one column.")
        return result
    raise ValueError(f"unsupported transform type: {transform_type}")


def _apply_transform(
    source_row: dict[str, str],
    config: dict[str, Any],
    line_number: int,
    canonical_field: str,
) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    transform_type = str(config["type"])
    input_values = {
        source_column: str(source_row.get(source_column, ""))
        for source_column in _transform_source_columns(config)
    }
    warning: dict[str, Any] | None = None

    if transform_type == "regex_extract":
        source_column = _required_transform_string(config, "source_column", transform_type)
        raw_value = str(source_row.get(source_column, ""))
        match = re.search(_required_transform_string(config, "pattern", transform_type), raw_value)
        group = int(config.get("group", 1))
        if not match:
            output = ""
            warning = _transform_warning(
                line_number,
                canonical_field,
                transform_type,
                "regex did not match source value",
                input_values,
            )
        else:
            try:
                output = str(match.group(group))
            except IndexError:
                output = ""
                warning = _transform_warning(
                    line_number,
                    canonical_field,
                    transform_type,
                    f"regex group {group} did not exist",
                    input_values,
                )
    elif transform_type == "split_part":
        source_column = _required_transform_string(config, "source_column", transform_type)
        raw_value = str(source_row.get(source_column, ""))
        separator = _required_transform_string(config, "separator", transform_type)
        index = int(config["index"])
        parts = raw_value.split(separator)
        if index < 0 or index >= len(parts):
            output = ""
            warning = _transform_warning(
                line_number,
                canonical_field,
                transform_type,
                f"split index {index} out of range",
                input_values,
            )
        else:
            output = parts[index].strip()
    elif transform_type == "merge":
        separator = str(config.get("separator", ""))
        output = separator.join(
            str(source_row.get(source_column, "")).strip()
            for source_column in _transform_source_columns(config)
        )
    elif transform_type == "value_map":
        source_column = _required_transform_string(config, "source_column", transform_type)
        raw_value = str(source_row.get(source_column, ""))
        mapping = config.get("mapping", {})
        if raw_value in mapping:
            output = str(mapping[raw_value])
        elif "default" in config:
            output = str(config["default"])
        else:
            output = raw_value
    else:
        raise ValueError(f"unsupported transform type: {transform_type}")

    preview_item = {
        "line_number": line_number,
        "canonical_field": canonical_field,
        "transform_type": transform_type,
        "input": input_values,
        "output": output,
    }
    return output, warning, preview_item


def _transform_warning(
    line_number: int,
    canonical_field: str,
    transform_type: str,
    message: str,
    input_values: dict[str, str],
) -> dict[str, Any]:
    return {
        "line_number": line_number,
        "canonical_field": canonical_field,
        "transform_type": transform_type,
        "message": message,
        "input": input_values,
    }


def _required_transform_string(
    config: dict[str, Any],
    key: str,
    transform_type: str,
) -> str:
    value = str(config.get(key) or "").strip()
    if not value:
        raise ValueError(f"{transform_type} requires {key}.")
    return value


def _transform_int(value: Any, key: str, transform_type: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{transform_type} requires integer {key}.") from exc


def _parse_fixed_offset(value: str) -> timezone | None:
    stripped = value.strip()
    if not stripped:
        return None
    if len(stripped) != 6 or stripped[0] not in {"+", "-"} or stripped[3] != ":":
        raise ValueError("timezone constant must be a fixed offset like +08:00.")
    try:
        hours = int(stripped[1:3])
        minutes = int(stripped[4:6])
    except ValueError as exc:
        raise ValueError(
            "timezone constant must be a fixed offset like +08:00."
        ) from exc
    sign = 1 if stripped[0] == "+" else -1
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def _profile_id(
    *,
    case_id: str,
    source_evidence_id: str,
    target_source_type: str,
    column_map: dict[str, str],
    constants: dict[str, str],
    transforms: dict[str, dict[str, Any]],
    time_format: str | None,
) -> str:
    digest_payload = {
        "case_id": case_id,
        "source_evidence_id": source_evidence_id,
        "target_source_type": target_source_type,
        "column_map": column_map,
        "constants": constants,
        "transforms": transforms,
        "time_format": time_format,
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
    }
    digest = sha1(
        json.dumps(
            digest_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()[:12]
    return f"MAP-{target_source_type}-{digest}"


def _write_normalized_csv(
    path: Path,
    fieldnames: tuple[str, ...],
    rows: list[dict[str, str]],
) -> None:
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _required_profile_string(
    profile: dict[str, Any],
    key: str,
    profile_path: Path,
) -> str:
    value = profile.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{profile_path} missing required profile field: {key}")
    return value


def _validate_profile_case_id(
    profile: dict[str, Any],
    case_dir: Path,
    profile_path: Path,
) -> None:
    profile_case_id = _required_profile_string(profile, "case_id", profile_path)
    if profile_case_id != case_dir.name:
        raise ValueError(
            f"profile case_id mismatch: expected {case_dir.name}, got {profile_case_id}"
        )


def _validate_normalized_path(
    normalized_abs_path: Path,
    normalized_root: Path,
    normalized_rel_path: str,
) -> None:
    try:
        normalized_abs_path.relative_to(normalized_root)
    except ValueError as exc:
        raise ValueError(
            "normalized_rel_path must stay under current case derived/normalized: "
            f"{normalized_rel_path}"
        ) from exc
