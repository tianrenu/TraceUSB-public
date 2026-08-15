from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.field_mapping import CANONICAL_SCHEMA_VERSION
from app.services.nat_schema import get_nat_schema


BUILTIN_TEMPLATE_ID_RE = re.compile(r"^BMAPT-[A-Za-z0-9_.-]+$")


def list_builtin_mapping_templates(runtime: RuntimePaths) -> dict[str, Any]:
    template_dir = runtime.traceusb_home / "templates" / "mapping" / "builtin"
    if not template_dir.is_dir():
        return {
            "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
            "templates": [],
            "warnings": [
                {
                    "type": "builtin_template_directory_missing",
                    "severity": "warning",
                    "message": (
                        "Built-in mapping template directory not found: "
                        f"{template_dir}"
                    ),
                }
            ],
        }

    templates: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for template_path in sorted(template_dir.glob("*.json")):
        try:
            templates.append(_load_builtin_template(template_path))
        except Exception as exc:
            warnings.append(
                {
                    "type": "builtin_mapping_template_load_failed",
                    "severity": "warning",
                    "message": str(exc),
                    "template_path": str(template_path),
                }
            )

    templates.sort(key=lambda item: (item["target_source_type"], item["name"]))
    return {
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "templates": templates,
        "warnings": warnings,
    }


def _load_builtin_template(template_path: Path) -> dict[str, Any]:
    payload = json.loads(template_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{template_path} must contain a JSON object.")

    template_id = _required_string(payload, "template_id", template_path)
    if not BUILTIN_TEMPLATE_ID_RE.fullmatch(template_id):
        raise ValueError(f"{template_path} has invalid template_id: {template_id}")
    if template_path.name != f"{template_id}.json":
        raise ValueError(
            f"{template_path} filename does not match template_id: {template_id}"
        )

    if _required_string(payload, "source", template_path) != "builtin":
        raise ValueError(f"{template_path} source must be builtin.")
    if _required_string(payload, "kind", template_path) != "builtin_generic":
        raise ValueError(f"{template_path} kind must be builtin_generic.")
    if payload.get("verified_vendor") is not False:
        raise ValueError(f"{template_path} verified_vendor must be false.")

    schema_version = _required_string(
        payload,
        "canonical_schema_version",
        template_path,
    )
    if schema_version != CANONICAL_SCHEMA_VERSION:
        raise ValueError(
            "built-in mapping template canonical schema version mismatch: "
            f"expected {CANONICAL_SCHEMA_VERSION}, got {schema_version}"
        )

    target_source_type = _required_string(
        payload,
        "target_source_type",
        template_path,
    )
    schema = get_nat_schema(target_source_type)
    column_map = _string_dict(payload.get("column_map"), "column_map", template_path)
    constants = _string_dict(payload.get("constants"), "constants", template_path)
    unknown = sorted((set(column_map) | set(constants)) - schema.accepted_fields)
    if unknown:
        raise ValueError("unknown canonical fields: " + ", ".join(unknown))

    return {
        "template_id": template_id,
        "name": _required_string(payload, "name", template_path),
        "description": _required_string(payload, "description", template_path),
        "source": "builtin",
        "kind": "builtin_generic",
        "verified_vendor": False,
        "target_source_type": schema.source_type,
        "column_map": column_map,
        "constants": constants,
        "time_format": _optional_string(payload.get("time_format")),
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "sample_basis": _required_string(payload, "sample_basis", template_path),
        "warnings": _string_list(payload.get("warnings"), "warnings", template_path),
    }


def _required_string(payload: dict[str, Any], key: str, template_path: Path) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{template_path} missing required template field: {key}")
    return value.strip()


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("time_format must be a string or null.")
    stripped = value.strip()
    return stripped or None


def _string_dict(value: Any, key: str, template_path: Path) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError(f"{template_path} template field must be an object: {key}")
    normalized: dict[str, str] = {}
    for item_key, item_value in value.items():
        field_name = str(item_key).strip()
        source_name = str(item_value).strip()
        if field_name and source_name:
            normalized[field_name] = source_name
    return normalized


def _string_list(value: Any, key: str, template_path: Path) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{template_path} template field must be a list: {key}")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{template_path} {key} entries must be strings.")
        result.append(item.strip())
    return result
