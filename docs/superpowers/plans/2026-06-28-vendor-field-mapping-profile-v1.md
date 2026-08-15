# Vendor Field Mapping Profile v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a backend-first vendor CSV field mapping layer that converts alternate-header Evidence into canonical normalized CSV artifacts, then lets NAT Trace consume those artifacts while preserving original Evidence ID lineage.

**Architecture:** Introduce a single canonical NAT schema module, a deterministic field mapping service, a dedicated mapping API router under `/api/cases/{case_id}/imports/mapping`, and a NAT Trace loader extension for case-local mapping profiles. Normalized files are derived artifacts under the case workspace, not new Evidence records.

**Tech Stack:** Python stdlib (`csv`, `json`, `hashlib`, `datetime`, `zoneinfo`-free fixed offset parsing), FastAPI, Pydantic, SQLModel, pytest, existing portable smoke script and design docs.

---

## Current Constraints

- Workspace is not a Git repository; replace commit steps with file checkpoints.
- Do not add command whitelists, dangerous-command blocking, approval gates, or default redaction.
- Do not call MiniMax or any LLM in this slice.
- Do not log, display, write, or echo real `MiniMax_API_KEY`, `.env`, token, password, or private key content.
- Do not create new case.db tables or alter existing database schema.
- Do not create EvidenceRecord rows for normalized CSV artifacts.
- Do not write Graph, Task, Command, or confirmed fact records during mapping preview/apply.
- Preview must be read-only: no files, no audit, no database writes.
- Apply must write normalized CSV, mapping profile JSON, and `import.mapping.applied` audit only after validation passes.
- NAT Trace result evidence refs for normalized rows must point to the original raw `source_evidence_id`.
- UI wizard, vendor template library, auto detection, regex transforms, split/merge fields, value mapping, native `.evtx`, and cross-case profile reuse remain outside this slice.

## Files

- Create: `D:\Projects\TraceUSB\backend\app\services\nat_schema.py`
- Create: `D:\Projects\TraceUSB\backend\app\services\field_mapping.py`
- Create: `D:\Projects\TraceUSB\backend\app\api\mapping.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_nat_schema.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_field_mapping.py`
- Create: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-001\15_boundary_firewall_vendor_alt.csv`
- Modify: `D:\Projects\TraceUSB\backend\app\services\log_import.py`
- Modify: `D:\Projects\TraceUSB\backend\app\services\nat_trace.py`
- Modify: `D:\Projects\TraceUSB\backend\app\main.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_nat_trace.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`
- Modify: `D:\Projects\TraceUSB\docs\design\08_LOG_IMPORT_AND_PARSING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

## Task 1: Canonical NAT Schema

**Files:**
- Create: `D:\Projects\TraceUSB\backend\tests\test_nat_schema.py`
- Create: `D:\Projects\TraceUSB\backend\app\services\nat_schema.py`
- Modify: `D:\Projects\TraceUSB\backend\app\services\log_import.py`

- [ ] **Step 1: Write the failing schema tests**

Create `backend/tests/test_nat_schema.py`:

```python
from app.services import nat_schema
from app.services.log_import import REQUIRED_COLUMNS_BY_SOURCE_TYPE


def test_nat_schema_preserves_current_import_requirements():
    assert nat_schema.REQUIRED_COLUMNS_BY_SOURCE_TYPE == {
        "firewall_log": {
            "event_time",
            "src_ip",
            "src_port",
            "dst_ip",
            "dst_port",
            "protocol",
        },
        "router_nat": {
            "event_time",
            "inside_local_ip",
            "inside_local_port",
            "inside_global_ip",
            "inside_global_port",
            "outside_global_ip",
            "outside_global_port",
            "protocol",
        },
        "dhcp_inventory": {"ip"},
    }
    assert REQUIRED_COLUMNS_BY_SOURCE_TYPE == nat_schema.REQUIRED_COLUMNS_BY_SOURCE_TYPE


def test_nat_schema_separates_import_required_from_nat_trace_consumed_fields():
    firewall = nat_schema.NAT_SOURCE_SCHEMAS["firewall_log"]
    router = nat_schema.NAT_SOURCE_SCHEMAS["router_nat"]
    dhcp = nat_schema.NAT_SOURCE_SCHEMAS["dhcp_inventory"]

    assert firewall.consumed_by_nat_trace == (
        "event_time",
        "timezone",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "nat_src_ip",
        "protocol",
    )
    assert "inside_local_port" in router.required_for_import
    assert "inside_local_port" not in router.consumed_by_nat_trace
    assert router.normalized_csv_fields == (
        "event_time",
        "timezone",
        "inside_local_ip",
        "inside_local_port",
        "inside_global_ip",
        "inside_global_port",
        "outside_global_ip",
        "outside_global_port",
        "protocol",
    )
    assert dhcp.normalized_csv_fields == (
        "ip",
        "hostname",
        "mac",
        "user",
        "department",
        "asset_owner",
    )


def test_nat_schema_rejects_unknown_target_source_type():
    try:
        nat_schema.get_nat_schema("generic_log")
    except ValueError as exc:
        assert "target_source_type must be one of" in str(exc)
    else:
        raise AssertionError("generic_log must not be accepted as a NAT mapping target")
```

- [ ] **Step 2: Run schema tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_nat_schema.py -q
Pop-Location
```

Expected: fail with `ImportError` because `app.services.nat_schema` does not exist.

- [ ] **Step 3: Implement `nat_schema.py`**

Create `backend/app/services/nat_schema.py`:

```python
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NatSourceSchema:
    source_type: str
    required_for_import: tuple[str, ...]
    consumed_by_nat_trace: tuple[str, ...]
    optional: tuple[str, ...]
    normalized_csv_fields: tuple[str, ...]

    @property
    def accepted_fields(self) -> frozenset[str]:
        return frozenset(self.normalized_csv_fields)


NAT_SOURCE_SCHEMAS: dict[str, NatSourceSchema] = {
    "firewall_log": NatSourceSchema(
        source_type="firewall_log",
        required_for_import=(
            "event_time",
            "src_ip",
            "src_port",
            "dst_ip",
            "dst_port",
            "protocol",
        ),
        consumed_by_nat_trace=(
            "event_time",
            "timezone",
            "src_ip",
            "src_port",
            "dst_ip",
            "dst_port",
            "nat_src_ip",
            "protocol",
        ),
        optional=("timezone", "nat_src_ip"),
        normalized_csv_fields=(
            "event_time",
            "timezone",
            "src_ip",
            "src_port",
            "dst_ip",
            "dst_port",
            "nat_src_ip",
            "protocol",
        ),
    ),
    "router_nat": NatSourceSchema(
        source_type="router_nat",
        required_for_import=(
            "event_time",
            "inside_local_ip",
            "inside_local_port",
            "inside_global_ip",
            "inside_global_port",
            "outside_global_ip",
            "outside_global_port",
            "protocol",
        ),
        consumed_by_nat_trace=(
            "event_time",
            "timezone",
            "inside_local_ip",
            "inside_global_ip",
            "inside_global_port",
            "outside_global_ip",
            "outside_global_port",
            "protocol",
        ),
        optional=("timezone",),
        normalized_csv_fields=(
            "event_time",
            "timezone",
            "inside_local_ip",
            "inside_local_port",
            "inside_global_ip",
            "inside_global_port",
            "outside_global_ip",
            "outside_global_port",
            "protocol",
        ),
    ),
    "dhcp_inventory": NatSourceSchema(
        source_type="dhcp_inventory",
        required_for_import=("ip",),
        consumed_by_nat_trace=(
            "ip",
            "hostname",
            "mac",
            "user",
            "department",
            "asset_owner",
        ),
        optional=("hostname", "mac", "user", "department", "asset_owner"),
        normalized_csv_fields=(
            "ip",
            "hostname",
            "mac",
            "user",
            "department",
            "asset_owner",
        ),
    ),
}

NAT_CONSUMED_SOURCE_TYPES = frozenset(NAT_SOURCE_SCHEMAS)
REQUIRED_COLUMNS_BY_SOURCE_TYPE = {
    source_type: set(schema.required_for_import)
    for source_type, schema in NAT_SOURCE_SCHEMAS.items()
}


def get_nat_schema(target_source_type: str) -> NatSourceSchema:
    normalized = target_source_type.strip().lower()
    schema = NAT_SOURCE_SCHEMAS.get(normalized)
    if schema is None:
        raise ValueError(
            "target_source_type must be one of: "
            + ", ".join(sorted(NAT_SOURCE_SCHEMAS))
        )
    return schema
```

- [ ] **Step 4: Refactor `log_import.py` to re-export schema constants**

In `backend/app/services/log_import.py`, add this import near the service imports:

```python
from app.services.nat_schema import NAT_CONSUMED_SOURCE_TYPES, REQUIRED_COLUMNS_BY_SOURCE_TYPE
```

Remove the local definitions of `NAT_CONSUMED_SOURCE_TYPES` and `REQUIRED_COLUMNS_BY_SOURCE_TYPE`. Keep `ALLOWED_SOURCE_TYPES` in `log_import.py`.

- [ ] **Step 5: Run schema and log import tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_nat_schema.py tests/test_log_import.py -q
Pop-Location
```

Expected: pass.

## Task 2: Field Mapping Service RED Tests

**Files:**
- Create: `D:\Projects\TraceUSB\samples\scenarios\multi-hop-trace-001\15_boundary_firewall_vendor_alt.csv`
- Create: `D:\Projects\TraceUSB\backend\tests\test_field_mapping.py`
- Later create: `D:\Projects\TraceUSB\backend\app\services\field_mapping.py`

- [ ] **Step 1: Add alternate-header firewall fixture**

Create `samples/scenarios/multi-hop-trace-001/15_boundary_firewall_vendor_alt.csv`:

```csv
事件时间,协议,源地址,源端口,目的地址,目的端口,NAT后地址,设备,动作
2026/06/24 02:14:31,TCP,10.10.0.1,49812,203.0.113.23,443,203.0.113.10,FW-EDGE-01,allow
2026/06/24 02:16:05,TCP,10.10.0.1,49844,203.0.113.23,443,203.0.113.10,FW-EDGE-01,allow
2026/06/24 02:18:49,TCP,10.10.0.1,49901,203.0.113.23,443,203.0.113.10,FW-EDGE-01,allow
2026/06/24 02:19:30,UDP,10.10.0.22,51110,198.51.100.8,53,203.0.113.10,FW-EDGE-01,allow
```

- [ ] **Step 2: Write mapping service tests**

Create `backend/tests/test_field_mapping.py`:

```python
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, EvidenceRecord
from app.db.session import create_session
from app.main import app
from app.services.cases import create_case_workspace
from app.services.field_mapping import FieldMappingRequest, apply_field_mapping, preview_field_mapping
from app.services.log_import import import_evidence_path


ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = ROOT / "samples" / "scenarios" / "multi-hop-trace-001"
ALT_FIREWALL = SCENARIO_DIR / "15_boundary_firewall_vendor_alt.csv"
ROUTER_NAT = SCENARIO_DIR / "05_router_nat.csv"
DHCP = SCENARIO_DIR / "06_dhcp_inventory.csv"


FIREWALL_COLUMN_MAP = {
    "event_time": "事件时间",
    "src_ip": "源地址",
    "src_port": "源端口",
    "dst_ip": "目的地址",
    "dst_port": "目的端口",
    "protocol": "协议",
    "nat_src_ip": "NAT后地址",
}


def _case_with_alt_firewall(tmp_path: Path, case_id: str = "CASE-20260628-map"):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, case_id, "Mapping Case", "Synthetic Lab")
    evidence = import_evidence_path(runtime, case_id, ALT_FIREWALL, "generic_log")
    return runtime, case_id, evidence


def _mapping_request(evidence_id: str, **overrides) -> FieldMappingRequest:
    payload = {
        "evidence_id": evidence_id,
        "target_source_type": "firewall_log",
        "column_map": FIREWALL_COLUMN_MAP,
        "constants": {"timezone": "+08:00"},
        "time_format": "%Y/%m/%d %H:%M:%S",
        "preview_limit": 2,
    }
    payload.update(overrides)
    return FieldMappingRequest(**payload)


def test_preview_maps_vendor_columns_without_writes(tmp_path: Path):
    runtime, case_id, evidence = _case_with_alt_firewall(tmp_path)

    result = preview_field_mapping(runtime, case_id, _mapping_request(evidence.evidence_id))

    case_dir = tmp_path / "cases" / case_id
    assert result["case_id"] == case_id
    assert result["source_evidence_id"] == evidence.evidence_id
    assert result["target_source_type"] == "firewall_log"
    assert result["row_count_total"] == 4
    assert result["row_count_previewed"] == 2
    assert result["missing_required_fields"] == []
    assert result["unknown_canonical_fields"] == []
    assert result["missing_source_columns"] == []
    assert result["unmapped_source_columns"] == ["动作", "设备"]
    assert result["preview_rows"][0] == {
        "event_time": "2026-06-24T02:14:31+08:00",
        "timezone": "+08:00",
        "src_ip": "10.10.0.1",
        "src_port": "49812",
        "dst_ip": "203.0.113.23",
        "dst_port": "443",
        "nat_src_ip": "203.0.113.10",
        "protocol": "TCP",
    }
    assert not (case_dir / "derived" / "normalized").exists()
    assert not (case_dir / "config" / "mappings").exists()
    with create_session(case_dir / "case.db") as session:
        assert session.exec(
            select(AuditEventRecord).where(AuditEventRecord.action_type == "import.mapping.applied")
        ).all() == []


def test_preview_reports_missing_required_fields_and_missing_source_columns(tmp_path: Path):
    runtime, case_id, evidence = _case_with_alt_firewall(tmp_path)
    column_map = {
        "event_time": "事件时间",
        "src_ip": "源地址",
        "src_port": "源端口",
        "dst_ip": "missing-column",
        "protocol": "协议",
    }

    result = preview_field_mapping(
        runtime,
        case_id,
        _mapping_request(evidence.evidence_id, column_map=column_map),
    )

    assert result["missing_required_fields"] == ["dst_port"]
    assert result["missing_source_columns"] == ["missing-column"]
    assert result["preview_rows"][0]["dst_ip"] == ""
    assert result["time_parse_warnings"] == []


def test_preview_rejects_unknown_canonical_field(tmp_path: Path):
    runtime, case_id, evidence = _case_with_alt_firewall(tmp_path)
    column_map = {**FIREWALL_COLUMN_MAP, "src_geo": "国家"}

    with pytest.raises(ValueError, match="unknown canonical fields"):
        preview_field_mapping(
            runtime,
            case_id,
            _mapping_request(evidence.evidence_id, column_map=column_map),
        )


def test_apply_missing_required_fields_does_not_write_artifact_or_audit(tmp_path: Path):
    runtime, case_id, evidence = _case_with_alt_firewall(tmp_path)
    column_map = {
        "event_time": "事件时间",
        "src_ip": "源地址",
        "src_port": "源端口",
        "dst_ip": "目的地址",
        "protocol": "协议",
    }

    with pytest.raises(ValueError, match="missing required fields"):
        apply_field_mapping(
            runtime,
            case_id,
            _mapping_request(evidence.evidence_id, column_map=column_map),
        )

    case_dir = tmp_path / "cases" / case_id
    assert not (case_dir / "derived" / "normalized").exists()
    assert not (case_dir / "config" / "mappings").exists()
    with create_session(case_dir / "case.db") as session:
        assert session.exec(
            select(AuditEventRecord).where(AuditEventRecord.action_type == "import.mapping.applied")
        ).all() == []


def test_apply_writes_normalized_csv_profile_hashes_paths_and_audit(tmp_path: Path):
    runtime, case_id, evidence = _case_with_alt_firewall(tmp_path)

    result = apply_field_mapping(runtime, case_id, _mapping_request(evidence.evidence_id))

    normalized_path = Path(result["normalized_abs_path"])
    profile_path = Path(result["profile_abs_path"])
    assert result["case_id"] == case_id
    assert result["source_evidence_id"] == evidence.evidence_id
    assert result["target_source_type"] == "firewall_log"
    assert result["profile_id"].startswith("MAP-firewall_log-")
    assert normalized_path.is_file()
    assert profile_path.is_file()
    assert result["normalized_rel_path"].startswith(f"cases/{case_id}/derived/normalized/")
    assert result["profile_rel_path"].startswith(f"cases/{case_id}/config/mappings/")
    assert len(result["normalized_sha256"]) == 64
    assert len(result["profile_sha256"]) == 64
    assert result["row_count"] == 4
    assert result["lineage"] == {
        "kind": "derived_normalized_csv",
        "source_evidence_id": evidence.evidence_id,
    }
    with normalized_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        rows = list(csv.DictReader(csv_file))
    assert rows[0]["event_time"] == "2026-06-24T02:14:31+08:00"
    assert rows[0]["timezone"] == "+08:00"
    assert rows[0]["src_ip"] == "10.10.0.1"
    assert rows[0]["nat_src_ip"] == "203.0.113.10"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert profile["source_evidence_id"] == evidence.evidence_id
    assert profile["normalized_rel_path"] == result["normalized_rel_path"]
    assert profile["canonical_schema_version"] == "v1"
    with create_session(tmp_path / "cases" / case_id / "case.db") as session:
        evidence_records = session.exec(select(EvidenceRecord)).all()
        audits = session.exec(
            select(AuditEventRecord).where(AuditEventRecord.action_type == "import.mapping.applied")
        ).all()
    assert [record.evidence_id for record in evidence_records] == [evidence.evidence_id]
    assert len(audits) == 1
    assert json.loads(audits[0].details_json)["profile_id"] == result["profile_id"]


def test_api_preview_apply_and_error_behavior(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id, evidence = _case_with_alt_firewall(tmp_path, "CASE-20260628-map-api")
    client = TestClient(app)
    request = {
        "evidence_id": evidence.evidence_id,
        "target_source_type": "firewall_log",
        "column_map": FIREWALL_COLUMN_MAP,
        "constants": {"timezone": "+08:00"},
        "time_format": "%Y/%m/%d %H:%M:%S",
        "preview_limit": 2,
    }

    preview = client.post(f"/api/cases/{case_id}/imports/mapping/preview", json=request)
    apply = client.post(f"/api/cases/{case_id}/imports/mapping/apply", json=request)
    invalid_target = client.post(
        f"/api/cases/{case_id}/imports/mapping/preview",
        json={**request, "target_source_type": "generic_log"},
    )
    missing_evidence = client.post(
        f"/api/cases/{case_id}/imports/mapping/preview",
        json={**request, "evidence_id": "EV-20260628-9999"},
    )

    assert preview.status_code == 200
    assert preview.json()["missing_required_fields"] == []
    assert apply.status_code == 200
    assert apply.json()["normalized_rel_path"].startswith(f"cases/{case_id}/derived/normalized/")
    assert invalid_target.status_code == 400
    assert missing_evidence.status_code == 404
    assert "MiniMax_API_KEY" not in preview.text
    assert "MiniMax_API_KEY" not in apply.text
    _ = runtime


def test_api_rejects_non_csv_source_evidence(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260628-map-noncsv", "Non CSV", "Lab")
    source = tmp_path / "note.txt"
    source.write_text("not csv", encoding="utf-8")
    evidence = import_evidence_path(runtime, case.case_id, source, "generic_log")
    client = TestClient(app)

    response = client.post(
        f"/api/cases/{case.case_id}/imports/mapping/preview",
        json={
            "evidence_id": evidence.evidence_id,
            "target_source_type": "firewall_log",
            "column_map": FIREWALL_COLUMN_MAP,
        },
    )

    assert response.status_code == 400
    assert "CSV" in response.json()["detail"]
```

- [ ] **Step 3: Run mapping tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py -q
Pop-Location
```

Expected: fail with `ImportError` because `app.services.field_mapping` does not exist.

## Task 3: Field Mapping Service Implementation

**Files:**
- Create: `D:\Projects\TraceUSB\backend\app\services\field_mapping.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_field_mapping.py`

- [ ] **Step 1: Create service dataclasses and validation helpers**

Create `backend/app/services/field_mapping.py` with these imports and dataclasses:

```python
from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone, timedelta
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


@dataclass(frozen=True)
class NormalizedMappingRows:
    source_evidence_id: str
    target_source_type: str
    profile_id: str
    normalized_rel_path: str
    normalized_abs_path: str
    rows: list[dict[str, str]]


def preview_field_mapping(
    runtime: RuntimePaths,
    case_id: str,
    request: FieldMappingRequest,
) -> dict[str, Any]:
    case_dir = _require_case_workspace(runtime, case_id)
    schema = get_nat_schema(request.target_source_type)
    evidence, source_path, source_sha256 = _load_source_evidence(runtime, case_dir, case_id, request.evidence_id)
    rows = load_csv_rows(source_path)
    normalized_rows, validation = _normalize_rows(rows, schema, request)
    safe_limit = max(request.preview_limit, 0)
    return {
        "case_id": case_id,
        "source_evidence_id": evidence.evidence_id,
        "target_source_type": schema.source_type,
        "preview_rows": normalized_rows[:safe_limit],
        "missing_required_fields": validation["missing_required_fields"],
        "unknown_canonical_fields": validation["unknown_canonical_fields"],
        "missing_source_columns": validation["missing_source_columns"],
        "unmapped_source_columns": validation["unmapped_source_columns"],
        "time_parse_warnings": validation["time_parse_warnings"],
        "row_count_total": len(rows),
        "row_count_previewed": min(len(normalized_rows), safe_limit),
        "source_sha256": source_sha256,
    }
```

- [ ] **Step 2: Add apply function and profile writers**

Continue `field_mapping.py` with:

```python
def apply_field_mapping(
    runtime: RuntimePaths,
    case_id: str,
    request: FieldMappingRequest,
) -> dict[str, Any]:
    case_dir = _require_case_workspace(runtime, case_id)
    schema = get_nat_schema(request.target_source_type)
    evidence, source_path, source_sha256 = _load_source_evidence(runtime, case_dir, case_id, request.evidence_id)
    rows = load_csv_rows(source_path)
    normalized_rows, validation = _normalize_rows(rows, schema, request)
    if validation["unknown_canonical_fields"]:
        raise ValueError("unknown canonical fields: " + ", ".join(validation["unknown_canonical_fields"]))
    if validation["missing_source_columns"]:
        raise ValueError("missing source columns: " + ", ".join(validation["missing_source_columns"]))
    if validation["missing_required_fields"]:
        raise ValueError("missing required fields: " + ", ".join(validation["missing_required_fields"]))

    profile_id = _profile_id(case_id, evidence.evidence_id, schema.source_type, request)
    normalized_path = case_dir / "derived" / "normalized" / f"{evidence.evidence_id}.{schema.source_type}.normalized.csv"
    profile_path = case_dir / "config" / "mappings" / f"{profile_id}.json"
    normalized_path.parent.mkdir(parents=True, exist_ok=True)
    profile_path.parent.mkdir(parents=True, exist_ok=True)

    _write_normalized_csv(normalized_path, schema, normalized_rows)
    normalized_sha256 = sha256_file(normalized_path)
    normalized_rel_path = runtime.rel_to_home(normalized_path).as_posix()
    profile = {
        "profile_id": profile_id,
        "case_id": case_id,
        "source_evidence_id": evidence.evidence_id,
        "target_source_type": schema.source_type,
        "column_map": dict(sorted(request.column_map.items())),
        "constants": dict(sorted((request.constants or {}).items())),
        "time_format": request.time_format or "",
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "normalized_rel_path": normalized_rel_path,
        "normalized_sha256": normalized_sha256,
        "source_sha256": source_sha256,
        "row_count": len(normalized_rows),
        "time_parse_warnings": validation["time_parse_warnings"],
    }
    profile_path.write_text(
        json.dumps(profile, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    profile_sha256 = sha256_file(profile_path)
    profile_rel_path = runtime.rel_to_home(profile_path).as_posix()
    audit_details = {
        "case_id": case_id,
        "source_evidence_id": evidence.evidence_id,
        "target_source_type": schema.source_type,
        "profile_id": profile_id,
        "column_map": dict(sorted(request.column_map.items())),
        "constants": dict(sorted((request.constants or {}).items())),
        "time_format": request.time_format or "",
        "normalized_abs_path": str(normalized_path.resolve()),
        "normalized_rel_path": normalized_rel_path,
        "normalized_sha256": normalized_sha256,
        "profile_abs_path": str(profile_path.resolve()),
        "profile_rel_path": profile_rel_path,
        "profile_sha256": profile_sha256,
        "row_count": len(normalized_rows),
        "source_sha256": source_sha256,
    }
    audit_id = append_audit_event(case_dir, "import.mapping.applied", audit_details)
    return {
        "case_id": case_id,
        "source_evidence_id": evidence.evidence_id,
        "target_source_type": schema.source_type,
        "profile_id": profile_id,
        "normalized_abs_path": str(normalized_path.resolve()),
        "normalized_rel_path": normalized_rel_path,
        "normalized_sha256": normalized_sha256,
        "profile_abs_path": str(profile_path.resolve()),
        "profile_rel_path": profile_rel_path,
        "profile_sha256": profile_sha256,
        "row_count": len(normalized_rows),
        "lineage": {
            "kind": "derived_normalized_csv",
            "source_evidence_id": evidence.evidence_id,
        },
        "time_parse_warnings": validation["time_parse_warnings"],
        "audit": {
            "action_type": "import.mapping.applied",
            "audit_id": audit_id,
        },
    }
```

- [ ] **Step 3: Add normalization, time parsing, and source Evidence loading**

Continue `field_mapping.py` with:

```python
def _normalize_rows(
    source_rows: list[dict[str, str]],
    schema: NatSourceSchema,
    request: FieldMappingRequest,
) -> tuple[list[dict[str, str]], dict[str, list[Any]]]:
    constants = request.constants or {}
    unknown = sorted((set(request.column_map) | set(constants)) - set(schema.normalized_csv_fields))
    if unknown:
        raise ValueError("unknown canonical fields: " + ", ".join(unknown))
    source_columns = set(source_rows[0].keys()) if source_rows else set()
    mapped_source_columns = {column for column in request.column_map.values() if column}
    missing_source_columns = sorted(mapped_source_columns - source_columns)
    provided_fields = {
        field
        for field, source_column in request.column_map.items()
        if source_column and source_column in source_columns
    } | {field for field, value in constants.items() if str(value) != ""}
    missing_required = sorted(set(schema.required_for_import) - provided_fields)
    unmapped_source_columns = sorted(source_columns - mapped_source_columns)
    warnings: list[dict[str, Any]] = []
    normalized_rows: list[dict[str, str]] = []

    for index, source_row in enumerate(source_rows, start=2):
        normalized: dict[str, str] = {}
        for field in schema.normalized_csv_fields:
            if field in constants:
                value = str(constants[field])
            else:
                source_column = request.column_map.get(field, "")
                value = source_row.get(source_column, "") if source_column in source_columns else ""
            if field == "event_time" and value and request.time_format:
                value, warning = _normalize_event_time(value, request.time_format, constants.get("timezone", ""), index)
                if warning:
                    warnings.append(warning)
            normalized[field] = value
        normalized_rows.append(normalized)

    return normalized_rows, {
        "missing_required_fields": missing_required,
        "unknown_canonical_fields": unknown,
        "missing_source_columns": missing_source_columns,
        "unmapped_source_columns": unmapped_source_columns,
        "time_parse_warnings": warnings,
    }


def _normalize_event_time(
    value: str,
    time_format: str,
    timezone_value: str,
    line_number: int,
) -> tuple[str, dict[str, Any] | None]:
    try:
        parsed = datetime.strptime(value, time_format)
    except ValueError as exc:
        return value, {
            "line_number": line_number,
            "value": value,
            "time_format": time_format,
            "error": str(exc),
        }
    if parsed.tzinfo is None and timezone_value:
        parsed = parsed.replace(tzinfo=_parse_fixed_timezone(timezone_value))
    return parsed.isoformat(), None


def _parse_fixed_timezone(value: str):
    stripped = value.strip()
    if stripped.upper() == "Z":
        return timezone.utc
    sign = 1
    if stripped.startswith("-"):
        sign = -1
        stripped = stripped[1:]
    elif stripped.startswith("+"):
        stripped = stripped[1:]
    hours_text, minutes_text = stripped.split(":", 1)
    delta = timedelta(hours=int(hours_text), minutes=int(minutes_text))
    return timezone(sign * delta)


def _load_source_evidence(
    runtime: RuntimePaths,
    case_dir: Path,
    case_id: str,
    evidence_id: str,
) -> tuple[EvidenceRecord, Path, str]:
    with create_session(case_dir / "case.db") as session:
        evidence = session.get(EvidenceRecord, evidence_id)
        if evidence is None or evidence.case_id != case_id:
            raise FileNotFoundError(f"Evidence not found in case: {evidence_id}")
    path = _resolve_evidence_path(runtime, evidence)
    if path is None or not path.is_file():
        raise FileNotFoundError(f"Evidence file not found: {evidence_id}")
    text = load_text(path)
    if detect_format(path, text) != "csv":
        raise ValueError("Mapping source Evidence must be CSV.")
    return evidence, path, sha256_file(path)
```

- [ ] **Step 4: Add profile loading for NAT Trace**

Finish `field_mapping.py` with:

```python
def load_normalized_mapping_rows(
    runtime: RuntimePaths,
    case_dir: Path,
) -> tuple[list[NormalizedMappingRows], list[dict[str, Any]]]:
    mapping_dir = case_dir / "config" / "mappings"
    if not mapping_dir.is_dir():
        return [], []
    loaded: list[NormalizedMappingRows] = []
    blockers: list[dict[str, Any]] = []
    for profile_path in sorted(mapping_dir.glob("*.json")):
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
            source_evidence_id = str(profile["source_evidence_id"])
            target_source_type = str(profile["target_source_type"])
            profile_id = str(profile["profile_id"])
            normalized_rel_path = str(profile["normalized_rel_path"])
            get_nat_schema(target_source_type)
            normalized_path = runtime.abs_from_rel(normalized_rel_path)
            rows = load_csv_rows(normalized_path)
        except Exception as exc:
            blockers.append(
                {
                    "type": "mapping_profile_load_failed",
                    "severity": "warning",
                    "message": f"Mapping profile could not be loaded: {profile_path.name}: {exc}",
                    "evidence_refs": [],
                }
            )
            continue
        loaded.append(
            NormalizedMappingRows(
                source_evidence_id=source_evidence_id,
                target_source_type=target_source_type,
                profile_id=profile_id,
                normalized_rel_path=normalized_rel_path,
                normalized_abs_path=str(normalized_path),
                rows=rows,
            )
        )
    return loaded, blockers


def _write_normalized_csv(path: Path, schema: NatSourceSchema, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(schema.normalized_csv_fields))
        writer.writeheader()
        writer.writerows(rows)


def _profile_id(case_id: str, evidence_id: str, target_source_type: str, request: FieldMappingRequest) -> str:
    payload = {
        "case_id": case_id,
        "evidence_id": evidence_id,
        "target_source_type": target_source_type,
        "column_map": dict(sorted(request.column_map.items())),
        "constants": dict(sorted((request.constants or {}).items())),
        "time_format": request.time_format or "",
        "schema_version": CANONICAL_SCHEMA_VERSION,
    }
    digest = sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return f"MAP-{target_source_type}-{digest}"


def _resolve_evidence_path(runtime: RuntimePaths, record: EvidenceRecord) -> Path | None:
    if record.stored_rel_path:
        try:
            rel_path = runtime.abs_from_rel(record.stored_rel_path)
            if rel_path.is_file():
                return rel_path
        except ValueError:
            pass
    abs_path = Path(record.stored_abs_path)
    return abs_path if abs_path.is_file() else None


def _require_case_workspace(runtime: RuntimePaths, case_id: str) -> Path:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database does not exist: {db_path}")
    return case_dir
```

- [ ] **Step 5: Run service tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py::test_preview_maps_vendor_columns_without_writes tests/test_field_mapping.py::test_preview_reports_missing_required_fields_and_missing_source_columns tests/test_field_mapping.py::test_preview_rejects_unknown_canonical_field tests/test_field_mapping.py::test_apply_missing_required_fields_does_not_write_artifact_or_audit tests/test_field_mapping.py::test_apply_writes_normalized_csv_profile_hashes_paths_and_audit -q
Pop-Location
```

Expected: service tests pass; API tests still fail because the router is not added yet.

## Task 4: Mapping API Router

**Files:**
- Create: `D:\Projects\TraceUSB\backend\app\api\mapping.py`
- Modify: `D:\Projects\TraceUSB\backend\app\main.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_field_mapping.py`

- [ ] **Step 1: Add mapping API router**

Create `backend/app/api/mapping.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.settings import resolve_runtime_paths
from app.services.field_mapping import FieldMappingRequest, apply_field_mapping, preview_field_mapping


router = APIRouter(prefix="/api/cases/{case_id}/imports/mapping", tags=["imports"])


class MappingRequest(BaseModel):
    evidence_id: str
    target_source_type: str
    column_map: dict[str, str]
    constants: dict[str, str] = Field(default_factory=dict)
    time_format: str | None = None
    preview_limit: int = Field(default=20, ge=0, le=100)

    def to_service_request(self) -> FieldMappingRequest:
        return FieldMappingRequest(
            evidence_id=self.evidence_id,
            target_source_type=self.target_source_type,
            column_map=self.column_map,
            constants=self.constants,
            time_format=self.time_format,
            preview_limit=self.preview_limit,
        )


@router.post("/preview")
def preview_mapping(case_id: str, request: MappingRequest):
    try:
        return preview_field_mapping(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            request=request.to_service_request(),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/apply")
def apply_mapping(case_id: str, request: MappingRequest):
    try:
        return apply_field_mapping(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            request=request.to_service_request(),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 2: Include router in `main.py`**

In `backend/app/main.py`, add import:

```python
from app.api.mapping import router as mapping_router
```

Add `mapping_router` after `imports_router`:

```python
    traceusb_app.include_router(imports_router)
    traceusb_app.include_router(mapping_router)
    traceusb_app.include_router(nat_trace_router)
```

- [ ] **Step 3: Run mapping API tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_field_mapping.py -q
Pop-Location
```

Expected: pass.

## Task 5: NAT Trace Reads Mapping Profiles

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\tests\test_nat_trace.py`
- Modify: `D:\Projects\TraceUSB\backend\app\services\nat_trace.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_nat_trace.py`

- [ ] **Step 1: Add NAT Trace mapping integration test**

Append to `backend/tests/test_nat_trace.py`:

```python
from pathlib import Path

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.services.cases import create_case_workspace
from app.services.field_mapping import FieldMappingRequest, apply_field_mapping
from app.services.log_import import import_evidence_path
from app.services.nat_trace import run_nat_trace


ROOT = Path(__file__).resolve().parents[2]
MAPPING_SCENARIO_DIR = ROOT / "samples" / "scenarios" / "multi-hop-trace-001"
ALT_FIREWALL = MAPPING_SCENARIO_DIR / "15_boundary_firewall_vendor_alt.csv"
ROUTER_NAT = MAPPING_SCENARIO_DIR / "05_router_nat.csv"
DHCP = MAPPING_SCENARIO_DIR / "06_dhcp_inventory.csv"


def test_nat_trace_loads_normalized_mapping_artifact_with_source_evidence_lineage(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260628-nat-map",
        "NAT Mapped",
        "Synthetic Lab",
    )
    firewall = import_evidence_path(runtime, case.case_id, ALT_FIREWALL, "generic_log")
    router = import_evidence_path(runtime, case.case_id, ROUTER_NAT, "router_nat")
    dhcp = import_evidence_path(runtime, case.case_id, DHCP, "dhcp_inventory")
    apply_field_mapping(
        runtime,
        case.case_id,
        FieldMappingRequest(
            evidence_id=firewall.evidence_id,
            target_source_type="firewall_log",
            column_map={
                "event_time": "事件时间",
                "src_ip": "源地址",
                "src_port": "源端口",
                "dst_ip": "目的地址",
                "dst_port": "目的端口",
                "protocol": "协议",
                "nat_src_ip": "NAT后地址",
            },
            constants={"timezone": "+08:00"},
            time_format="%Y/%m/%d %H:%M:%S",
        ),
    )

    result = run_nat_trace(
        runtime,
        case.case_id,
        NatTraceOptions(
            foreign_ioc="203.0.113.23",
            public_egress_ip="203.0.113.10",
            router_interface="10.10.0.1",
        ),
    )

    assert result["blockers"] == []
    assert len(result["matches"]) == 1
    match = result["matches"][0]
    assert match["downstream_host_ip"] == "192.168.50.23"
    assert match["evidence_refs"] == [
        firewall.evidence_id,
        router.evidence_id,
        dhcp.evidence_id,
    ]
    assert match["raw_rows"]["observations"][0]["firewall_evidence_id"] == firewall.evidence_id
    assert match["raw_rows"]["observations"][0]["firewall"]["src_ip"] == "10.10.0.1"
    with create_session(case.case_dir_abs / "case.db") as session:
        evidence_records = session.exec(select(EvidenceRecord)).all()
    assert [record.evidence_id for record in evidence_records] == [
        firewall.evidence_id,
        router.evidence_id,
        dhcp.evidence_id,
    ]
```

If this appended import block duplicates existing imports, merge the imported names at the top of the file instead of keeping repeated imports in the middle.

- [ ] **Step 2: Run new NAT Trace test to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_nat_trace.py::test_nat_trace_loads_normalized_mapping_artifact_with_source_evidence_lineage -q
Pop-Location
```

Expected: fail because `run_nat_trace` does not load mapping profiles.

- [ ] **Step 3: Extend `nat_trace.py` loader**

In `backend/app/services/nat_trace.py`, add import:

```python
from app.services.field_mapping import load_normalized_mapping_rows
```

Modify `run_nat_trace` to pass `case_dir`:

```python
    load_result = _load_case_evidence_rows(runtime, case_dir, db_path)
```

Change `_load_case_evidence_rows` signature and append normalized rows:

```python
def _load_case_evidence_rows(runtime: RuntimePaths, case_dir: Path, db_path: Path) -> dict[str, Any]:
    blockers: list[dict[str, Any]] = []
    loaded: dict[str, list[EvidenceRows]] = {
        "firewall_log": [],
        "router_nat": [],
        "dhcp_inventory": [],
    }
    with create_session(db_path) as session:
        records = session.exec(
            select(EvidenceRecord)
            .where(EvidenceRecord.source_type.in_(loaded.keys()))
            .order_by(EvidenceRecord.created_at, EvidenceRecord.evidence_id)
        ).all()

    for record in records:
        path = _resolve_evidence_path(runtime, record)
        if path is None or not path.is_file():
            blockers.append(
                _blocker(
                    "missing_evidence_file",
                    f"Evidence 文件不存在，无法解析: {record.evidence_id}",
                    evidence_refs=[record.evidence_id],
                )
            )
            continue
        try:
            rows = load_csv_rows(path)
        except Exception as exc:
            blockers.append(
                _blocker(
                    "csv_parse_failed",
                    f"Evidence CSV 解析失败: {record.evidence_id}: {exc}",
                    evidence_refs=[record.evidence_id],
                )
            )
            continue
        loaded[record.source_type].append(
            EvidenceRows(
                evidence_id=record.evidence_id,
                source_type=record.source_type,
                rows=rows,
            )
        )

    mapped_rows, mapping_blockers = load_normalized_mapping_rows(runtime, case_dir)
    blockers.extend(mapping_blockers)
    for mapped in mapped_rows:
        if mapped.target_source_type not in loaded:
            blockers.append(
                _blocker(
                    "mapping_profile_invalid_target",
                    f"Mapping profile target is not consumed by NAT Trace: {mapped.profile_id}",
                    evidence_refs=[mapped.source_evidence_id],
                    severity="warning",
                )
            )
            continue
        loaded[mapped.target_source_type].append(
            EvidenceRows(
                evidence_id=mapped.source_evidence_id,
                source_type=mapped.target_source_type,
                rows=mapped.rows,
            )
        )

    return {**loaded, "blockers": blockers}
```

- [ ] **Step 4: Run NAT Trace focused tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_nat_trace.py -q
Pop-Location
```

Expected: pass.

## Task 6: Portable Smoke Mapping Integration

**Files:**
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`
- Test: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`

- [ ] **Step 1: Add helper tests for mapping profile lineage**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python
def test_json_file_has_source_lineage_reads_profile(tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(
        json.dumps({"source_evidence_id": "EV-20260628-0009"}),
        encoding="utf-8",
    )

    assert smoke_portable.json_file_has_source_lineage(profile, "EV-20260628-0009")
    assert not smoke_portable.json_file_has_source_lineage(profile, "EV-20260628-0010")


def test_json_file_has_source_lineage_returns_false_for_bad_json(tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text("{bad json", encoding="utf-8")

    assert not smoke_portable.json_file_has_source_lineage(profile, "EV-20260628-0009")
```

- [ ] **Step 2: Add smoke helper function**

In `scripts/smoke_portable.py`, add near other helper functions:

```python
def json_file_has_source_lineage(path: Path, evidence_id: str) -> bool:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return payload.get("source_evidence_id") == evidence_id
```

- [ ] **Step 3: Add mapping preview/apply calls to smoke**

In `scripts/smoke_portable.py`, after the existing generic `log_import_status` request and before `nat_trace_after_import_status`, add:

```python
        mapping_source = home / "samples" / "scenarios" / "multi-hop-trace-001" / "15_boundary_firewall_vendor_alt.csv"
        mapping_import_status, _, mapping_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/evidence",
            {
                "case_id": args.case_id,
                "source_path": str(mapping_source),
                "source_type": "generic_log",
            },
        )
        mapping_import = json.loads(mapping_import_body.decode("utf-8"))
        mapping_request = {
            "evidence_id": mapping_import["evidence_id"],
            "target_source_type": "firewall_log",
            "column_map": {
                "event_time": "事件时间",
                "src_ip": "源地址",
                "src_port": "源端口",
                "dst_ip": "目的地址",
                "dst_port": "目的端口",
                "protocol": "协议",
                "nat_src_ip": "NAT后地址",
            },
            "constants": {"timezone": "+08:00"},
            "time_format": "%Y/%m/%d %H:%M:%S",
            "preview_limit": 2,
        }
        mapping_preview_status, _, mapping_preview_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/preview",
            mapping_request,
        )
        mapping_apply_status, _, mapping_apply_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/apply",
            mapping_request,
        )
        mapping_preview = json.loads(mapping_preview_body.decode("utf-8"))
        mapping_apply = json.loads(mapping_apply_body.decode("utf-8"))
```

- [ ] **Step 4: Add mapped NAT Trace call and derived checks**

After `nat_trace_after_import_status` request, add:

```python
        nat_trace_mapped_status, _, nat_trace_mapped_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/nat-trace",
            {
                "foreign_ioc": "203.0.113.23",
                "public_egress_ip": "203.0.113.10",
                "router_interface": "10.10.0.1",
                "time_window_minutes": 5,
                "commit": False,
            },
        )
        nat_trace_mapped = json.loads(nat_trace_mapped_body.decode("utf-8"))
```

After existing path checks, add:

```python
        mapping_normalized_path = Path(mapping_apply["normalized_abs_path"])
        mapping_profile_path = Path(mapping_apply["profile_abs_path"])
        mapping_normalized_artifact_exists = mapping_normalized_path.is_file()
        mapping_profile_artifact_exists = mapping_profile_path.is_file()
        mapping_normalized_rel_under_derived = rel_path_under_case_subdir(
            home,
            args.case_id,
            mapping_apply["normalized_rel_path"],
            "derived/normalized",
        )
        mapping_profile_rel_under_config = rel_path_under_case_subdir(
            home,
            args.case_id,
            mapping_apply["profile_rel_path"],
            "config/mappings",
        )
        mapping_normalized_has_source_lineage = json_file_has_source_lineage(
            mapping_profile_path,
            mapping_import["evidence_id"],
        )
        nat_trace_mapped_hosts = {
            match["downstream_host_ip"] for match in nat_trace_mapped["matches"]
        }
        nat_trace_mapped_evidence_refs = {
            ref
            for match in nat_trace_mapped["matches"]
            for ref in match.get("evidence_refs", [])
        }
        nat_trace_on_mapped_log_matches_expected = (
            "192.168.50.23" in nat_trace_mapped_hosts
            and mapping_import["evidence_id"] in nat_trace_mapped_evidence_refs
        )
        mapping_audit_present = any(
            item.get("action_type") == "import.mapping.applied"
            for item in audit_read["audit_events"]
        )
        mapping_does_not_create_evidence_record = (
            mapping_apply["normalized_rel_path"] not in {
                item.get("stored_rel_path", "") for item in evidence_read["evidence"]
            }
        )
```

- [ ] **Step 5: Print mapping smoke keys and add failure conditions**

Add these keys to the `checks` dict:

```python
            "mapping_import_status": mapping_import_status,
            "mapping_preview_status": mapping_preview_status,
            "mapping_preview_missing_required_empty": mapping_preview["missing_required_fields"] == [],
            "mapping_apply_status": mapping_apply_status,
            "mapping_normalized_artifact_exists": mapping_normalized_artifact_exists,
            "mapping_normalized_rel_under_derived": mapping_normalized_rel_under_derived,
            "mapping_profile_artifact_exists": mapping_profile_artifact_exists,
            "mapping_profile_rel_under_config": mapping_profile_rel_under_config,
            "mapping_normalized_has_source_lineage": mapping_normalized_has_source_lineage,
            "nat_trace_mapped_status": nat_trace_mapped_status,
            "nat_trace_on_mapped_log_matches_expected": nat_trace_on_mapped_log_matches_expected,
            "mapping_audit_present": mapping_audit_present,
            "mapping_does_not_create_evidence_record": mapping_does_not_create_evidence_record,
```

Add these failure conditions:

```python
            or mapping_import_status != 200
            or mapping_preview_status != 200
            or mapping_preview["missing_required_fields"] != []
            or mapping_apply_status != 200
            or not mapping_normalized_artifact_exists
            or not mapping_normalized_rel_under_derived
            or not mapping_profile_artifact_exists
            or not mapping_profile_rel_under_config
            or not mapping_normalized_has_source_lineage
            or nat_trace_mapped_status != 200
            or not nat_trace_on_mapped_log_matches_expected
            or not mapping_audit_present
            or not mapping_does_not_create_evidence_record
```

- [ ] **Step 6: Run smoke helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

## Task 7: Focused Backend Verification

**Files:**
- No source changes unless fixing focused failures.

- [ ] **Step 1: Run schema, mapping, import, NAT Trace, and smoke helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_nat_schema.py tests/test_field_mapping.py tests/test_log_import.py tests/test_nat_trace.py tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: pass.

- [ ] **Step 2: Run API smoke subset**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_api_p0.py tests/test_api_case_read.py -q
Pop-Location
```

Expected: pass. This guards router registration and existing read API behavior.

## Task 8: Documentation Updates

**Files:**
- Modify: `D:\Projects\TraceUSB\docs\design\08_LOG_IMPORT_AND_PARSING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update log import design**

In `docs/design/08_LOG_IMPORT_AND_PARSING.md`, add after section `4. 字段映射器`:

```markdown
### 4.1 P0 实现补充：Vendor Field Mapping Profile v1

P0 增加后端优先的 Vendor Field Mapping Profile v1，用于把厂商或中文表头 CSV Evidence 映射为 NAT Trace 可消费的 canonical normalized CSV derived artifact。

该能力不覆盖原始 Evidence，不创建新的 EvidenceRecord，不写 Graph / Task / Command，也不生成 confirmed fact。它只执行 deterministic import preparation。

支持目标 source_type：

* `firewall_log`
* `router_nat`
* `dhcp_inventory`

mapping profile 区分：

* `required_for_import`：固定列导入时仍需要满足的列契约。
* `consumed_by_nat_trace`：NAT Trace 实际读取的字段。
* `normalized_csv_fields`：写入 normalized CSV 的字段顺序。

artifact 路径：

* normalized CSV：`cases/<case_id>/derived/normalized/<source_evidence_id>.<target_source_type>.normalized.csv`
* mapping profile：`cases/<case_id>/config/mappings/<profile_id>.json`

时间处理：

* 若请求提供 `time_format`，`event_time` 按该格式解析。
* 若解析结果没有 timezone 且 `constants.timezone` 存在，写入带固定 offset 的 ISO 8601 时间。
* 解析失败时返回 `time_parse_warnings` 并保留原值，后续 NAT Trace 继续使用 `uncertain_time` blocker 行为。
```

- [ ] **Step 2: Update endpoint design**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, add after `3.0 通用 Evidence / Log Import`:

```markdown
## 3.0.1 Vendor Field Mapping Profile v1

`POST /api/cases/{case_id}/imports/mapping/preview`

读取一个已导入 CSV Evidence，按 `column_map` 和 `constants` 生成 bounded normalized preview。该 endpoint 只读，不写文件、不写 case.db、不写 audit、不写 Graph / Task / Command。

请求字段：

* `evidence_id`
* `target_source_type`：`firewall_log` / `router_nat` / `dhcp_inventory`
* `column_map`：canonical field -> source CSV column
* `constants`：固定填充字段，例如 `timezone`
* `time_format`：可选，例如 `%Y/%m/%d %H:%M:%S`
* `preview_limit`：默认 20，最大 100

返回：

* `preview_rows`
* `missing_required_fields`
* `unknown_canonical_fields`
* `missing_source_columns`
* `unmapped_source_columns`
* `time_parse_warnings`
* `row_count_total`
* `row_count_previewed`

`POST /api/cases/{case_id}/imports/mapping/apply`

执行同样验证，通过后写入 normalized CSV derived artifact 和 mapping profile JSON，并写入 `import.mapping.applied` audit。

返回：

* `profile_id`
* `normalized_abs_path`
* `normalized_rel_path`
* `normalized_sha256`
* `profile_abs_path`
* `profile_rel_path`
* `profile_sha256`
* `row_count`
* `lineage.source_evidence_id`
* `audit.action_type = import.mapping.applied`
* `audit.audit_id`

约束：

* normalized artifact 不创建 EvidenceRecord。
* NAT Trace 读取 mapping profile 后使用原始 `source_evidence_id` 作为 evidence ref。
* 该能力不调用 MiniMax，不默认脱敏，不写 confirmed fact。
```

- [ ] **Step 3: Update portable packaging design**

In `docs/design/21_PORTABLE_PACKAGING.md`, add a smoke step after generic Evidence import / NAT Trace isolation:

```markdown
* 导入 `15_boundary_firewall_vendor_alt.csv` 为 `generic_log`，调用 mapping preview/apply，确认 normalized CSV 位于 `cases/<case_id>/derived/normalized/`、profile JSON 位于 `cases/<case_id>/config/mappings/`，再运行 NAT Trace 确认 mapped Evidence ID 参与 `evidence_refs` 且定位 `192.168.50.23`。
```

Add acceptance item:

```markdown
* 便携 smoke 能执行 Vendor Field Mapping Profile v1，并确认 `mapping_preview_status=200`、`mapping_apply_status=200`、`mapping_normalized_has_source_lineage=True`、`nat_trace_on_mapped_log_matches_expected=True`。
```

- [ ] **Step 4: Update status matrix after smoke passes**

After portable smoke passes, update `docs/design/22_P0_STATUS_MATRIX.md` current snapshot with focused test and smoke evidence, and add this row to the P0 capability matrix:

```markdown
| Vendor Field Mapping Profile v1 | `POST /api/cases/{case_id}/imports/mapping/preview`, `POST /api/cases/{case_id}/imports/mapping/apply` | `backend/tests/test_nat_schema.py`, `backend/tests/test_field_mapping.py`, `backend/tests/test_nat_trace.py`, portable smoke | `mapping_preview_status=200`, `mapping_apply_status=200`, `mapping_normalized_has_source_lineage=True`, `nat_trace_on_mapped_log_matches_expected=True` | verified |
```

Update the known gap row from `多厂商防火墙 / 路由器字段映射向导` to:

```markdown
| Rich field mapping wizard and vendor template library | future | Backend Vendor Field Mapping Profile v1 is implemented; UI wizard, reusable templates, auto detection, and complex transforms remain future. |
```

## Task 9: Portable Build and Smoke

**Files:**
- Generated package: `D:\Projects\TraceUSB\dist\TraceUSB-portable\`

- [ ] **Step 1: Rebuild portable package**

Run:

```powershell
scripts\build_portable.ps1 -Clean
```

Expected: package generated at `dist\TraceUSB-portable`.

- [ ] **Step 2: Verify package manifest**

Run:

```powershell
python scripts\verify_package_manifest.py --home dist\TraceUSB-portable
```

Expected:

```text
manifest_verified=True
manifest_missing_count=0
manifest_mismatch_count=0
manifest_unexpected_count=0
```

- [ ] **Step 3: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --scenario-id multi-hop-trace-001 --case-id CASE-20260628-mapping-smoke
```

Expected new keys:

```text
mapping_preview_status=200
mapping_preview_missing_required_empty=True
mapping_apply_status=200
mapping_normalized_artifact_exists=True
mapping_normalized_rel_under_derived=True
mapping_profile_rel_under_config=True
mapping_normalized_has_source_lineage=True
nat_trace_on_mapped_log_matches_expected=True
mapping_audit_present=True
mapping_does_not_create_evidence_record=True
```

Existing key groups such as `nat_trace_status=200`, `event_parse_status=200`, `timeline_status=200`, `final_draft_docx_status=200`, `audit_export_status=200`, and `command_status=200` must remain green.

## Task 10: Full Regression, Hygiene, and Secret Scan

**Files:**
- No source changes unless fixing verification failures.

- [ ] **Step 1: Run full backend tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: no failures. Existing warning count is acceptable if it matches the known Starlette/httpx warning class.

- [ ] **Step 2: Run frontend UI-state tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state tests pass and build passes. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 3: Portable hygiene**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-mapping-smoke
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

- `config` contains only `local.env.example`.
- Smoke case directory is absent unless `--keep-case` was used.
- No `LISTENING` output for `8765`.

- [ ] **Step 4: Secret scan**

Run:

```powershell
rg -n --hidden --glob '!frontend/node_modules/**' --glob '!frontend/dist/**' --glob '!dist/TraceUSB-portable/runtime/**' --glob '!dist/TraceUSB-portable/frontend/dist/**' --glob '!dist/TraceUSB-portable/backend/.venv/**' --glob '!backend/.venv/**' --glob '!logs/claude_reviews/**' --glob '!*.map' '(?i)(api[_-]?key|secret|token|private[_-]?key)\s*[:=]\s*[A-Za-z0-9_\-]{20,}|-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----' .
```

Expected: no real secrets. Existing fake fixture `portable-secret-value` in `backend/tests/test_minimax_client.py` may appear.

## Task 11: Final File Checkpoint

**Files:**
- Review all changed files.

- [ ] **Step 1: File checkpoint**

Run:

```powershell
Get-ChildItem backend\app\services\nat_schema.py,backend\app\services\field_mapping.py,backend\app\api\mapping.py,backend\app\services\log_import.py,backend\app\services\nat_trace.py,backend\app\main.py,backend\tests\test_nat_schema.py,backend\tests\test_field_mapping.py,backend\tests\test_nat_trace.py,backend\tests\test_smoke_portable_helpers.py,scripts\smoke_portable.py,samples\scenarios\multi-hop-trace-001\15_boundary_firewall_vendor_alt.csv,docs\design\08_LOG_IMPORT_AND_PARSING.md,docs\design\20_P0_FASTAPI_ENDPOINTS.md,docs\design\21_PORTABLE_PACKAGING.md,docs\design\22_P0_STATUS_MATRIX.md | Select-Object FullName,Length,LastWriteTime
```

- [ ] **Step 2: Report exact verification status**

Final response must distinguish:

- Canonical NAT schema implemented and shared with log import validation.
- Mapping preview is read-only.
- Mapping apply writes normalized CSV, mapping profile JSON, SHA256, portable paths, and `import.mapping.applied` audit.
- Normalized artifacts do not create EvidenceRecord rows.
- NAT Trace consumes normalized artifacts and preserves original source Evidence IDs.
- Portable smoke status and mapping keys.
- UI wizard, vendor templates, auto detection, regex/split/merge transforms, native `.evtx`, and complex time normalization remain future.

## Self-Review Notes

- Spec coverage: Tasks cover canonical schema, preview, apply, artifact paths, SHA256, audit, source Evidence lineage, NAT Trace profile loading, alternate-header fixture, portable smoke keys, docs, and status matrix.
- Non-goals preserved: No UI wizard, template library, auto detection, regex transforms, split/merge fields, value mapping, native `.evtx`, Graph writes, Task writes, Command writes, or LLM calls.
- Type consistency: The service request object is `FieldMappingRequest`; API request converts to it; NAT Trace consumes `NormalizedMappingRows`.
- Path consistency: All artifact paths are under `cases/<case_id>/...` and are returned as current absolute paths plus `TRACEUSB_HOME` relative paths.
- Evidence consistency: Normalized artifacts are loaded with `source_evidence_id`; no EvidenceRecord is created for derived normalized CSV.
- Risk control: Time parsing failures preserve the original value and return `time_parse_warnings`; NAT Trace keeps existing `uncertain_time` blocker behavior.
