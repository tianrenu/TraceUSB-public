import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import (
    AuditEventRecord,
    CommandRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    TaskRecord,
)
from app.db.session import create_session
from app.main import app
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.mapping_suggest import suggest_field_mapping


def _import_csv(tmp_path, case_id, content, filename="headers.csv"):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, case_id, "Mapping Suggest Case", "Synthetic Lab")
    source = tmp_path / filename
    source.write_text(content, encoding="utf-8-sig")
    imported = import_evidence_path(runtime, case.case_id, source, "generic_log")
    return runtime, case, imported


def _assert_no_suggest_side_effects(case_dir: Path, baseline_audit_count: int = 1):
    assert not (case_dir / "derived").exists()
    assert not (case_dir / "config").exists()
    with create_session(case_dir / "case.db") as session:
        assert len(session.exec(select(EvidenceRecord)).all()) == 1
        assert len(session.exec(select(AuditEventRecord)).all()) == baseline_audit_count
        assert session.exec(select(GraphNodeRecord)).all() == []
        assert session.exec(select(GraphEdgeRecord)).all() == []
        assert session.exec(select(TaskRecord)).all() == []
        assert session.exec(select(CommandRecord)).all() == []


def _audit_count(case_dir: Path) -> int:
    with create_session(case_dir / "case.db") as session:
        return len(session.exec(select(AuditEventRecord)).all())


def test_suggest_firewall_headers_high_confidence_without_writes(tmp_path):
    runtime, case, imported = _import_csv(
        tmp_path,
        "CASE-20260630-suggest-firewall",
        "事件时间,协议,源地址,源端口,目的地址,目的端口,NAT后地址,动作\n"
        "2026/06/24 02:14:31,TCP,10.10.0.1,49812,203.0.113.23,443,203.0.113.10,allow\n",
    )

    baseline_audit_count = _audit_count(case.case_dir_abs)

    result = suggest_field_mapping(runtime, case.case_id, imported.evidence_id)

    assert result["case_id"] == case.case_id
    assert result["source_evidence_id"] == imported.evidence_id
    assert result["source_sha256"] == imported.sha256
    assert result["detected_format"] == "csv"
    assert result["canonical_schema_version"] == "v1"
    assert result["suggested_target_source_type"] == "firewall_log"
    assert result["suggested_confidence"] == "high"
    assert result["column_map"]["event_time"] == "事件时间"
    assert result["column_map"]["src_ip"] == "源地址"
    assert result["column_map"]["src_port"] == "源端口"
    assert result["column_map"]["dst_ip"] == "目的地址"
    assert result["column_map"]["dst_port"] == "目的端口"
    assert result["column_map"]["protocol"] == "协议"
    assert result["constants"] == {"timezone": "+08:00"}
    assert result["time_format"] is None
    assert result["candidate_source_types"][0]["target_source_type"] == "firewall_log"
    assert result["candidate_source_types"][0]["missing_required_fields"] == []
    assert any(
        item["canonical_field"] == "src_ip"
        and item["source_column"] == "源地址"
        and item["confidence"] == "high"
        and item["matched_by"] == "alias_exact"
        for item in result["field_suggestions"]
    )
    assert "动作" in result["unmatched_source_columns"]
    warnings = " ".join(result["warnings"])
    assert "not verified vendor support" in warnings
    assert "Preview before Apply" in warnings
    assert result["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
    }
    _assert_no_suggest_side_effects(case.case_dir_abs, baseline_audit_count)


def test_suggest_router_nat_headers(tmp_path):
    runtime, case, imported = _import_csv(
        tmp_path,
        "CASE-20260630-suggest-router",
        "时间,内网IP,内网端口,公网IP,公网端口,对端地址,对端端口,协议\n"
        "2026/06/24 02:14:31,10.10.5.23,49812,203.0.113.10,62001,203.0.113.23,443,TCP\n",
    )

    result = suggest_field_mapping(runtime, case.case_id, imported.evidence_id)

    assert result["suggested_target_source_type"] == "router_nat"
    assert result["suggested_confidence"] == "high"
    assert result["column_map"]["inside_local_ip"] == "内网IP"
    assert result["column_map"]["inside_global_ip"] == "公网IP"
    assert result["column_map"]["outside_global_ip"] == "对端地址"
    assert result["candidate_source_types"][0]["missing_required_fields"] == []


def test_suggest_dhcp_inventory_headers(tmp_path):
    runtime, case, imported = _import_csv(
        tmp_path,
        "CASE-20260630-suggest-dhcp",
        "主机IP,主机名,MAC地址,使用人,部门,资产负责人\n"
        "10.10.5.23,PC-023,00-11-22-33-44-55,alice,研发部,bob\n",
    )

    result = suggest_field_mapping(runtime, case.case_id, imported.evidence_id)

    assert result["suggested_target_source_type"] == "dhcp_inventory"
    assert result["suggested_confidence"] == "high"
    assert result["column_map"]["ip"] == "主机IP"
    assert result["column_map"]["hostname"] == "主机名"
    assert result["column_map"]["asset_owner"] == "资产负责人"


def test_suggest_partial_headers_returns_medium_confidence_and_missing_required(tmp_path):
    runtime, case, imported = _import_csv(
        tmp_path,
        "CASE-20260630-suggest-partial",
        "事件时间,源地址,目的地址\n2026/06/24 02:14:31,10.10.0.1,203.0.113.23\n",
    )

    result = suggest_field_mapping(runtime, case.case_id, imported.evidence_id)

    assert result["suggested_target_source_type"] == "firewall_log"
    assert result["suggested_confidence"] == "medium"
    top = result["candidate_source_types"][0]
    assert top["matched_required_count"] == 3
    assert set(top["missing_required_fields"]) == {"src_port", "dst_port", "protocol"}
    assert "src_port" not in result["column_map"]


def test_suggest_unknown_headers_returns_empty_suggestion(tmp_path):
    runtime, case, imported = _import_csv(
        tmp_path,
        "CASE-20260630-suggest-unknown",
        "alpha,beta,gamma\n1,2,3\n",
    )

    result = suggest_field_mapping(runtime, case.case_id, imported.evidence_id)

    assert result["suggested_target_source_type"] is None
    assert result["suggested_confidence"] == "none"
    assert result["column_map"] == {}
    assert result["field_suggestions"] == []
    assert set(result["unmatched_source_columns"]) == {"alpha", "beta", "gamma"}
    assert any("No confident mapping suggestion" in warning for warning in result["warnings"])


def test_suggest_rejects_non_csv_evidence(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260630-suggest-noncsv",
        "Mapping Suggest Non CSV",
        "Synthetic Lab",
    )
    source = tmp_path / "plain.txt"
    source.write_text("plain text evidence", encoding="utf-8")
    imported = import_evidence_path(runtime, case.case_id, source, "generic_log")

    with pytest.raises(ValueError, match="source Evidence must be CSV"):
        suggest_field_mapping(runtime, case.case_id, imported.evidence_id)


def test_suggest_prefers_current_rel_path_when_abs_path_is_stale(tmp_path):
    runtime, case, imported = _import_csv(
        tmp_path,
        "CASE-20260630-suggest-relpath",
        "事件时间,协议,源地址,源端口,目的地址,目的端口\n"
        "2026/06/24 02:14:31,TCP,10.10.0.1,49812,203.0.113.23,443\n",
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(EvidenceRecord, imported.evidence_id)
        record.stored_abs_path = str((tmp_path / "stale" / "missing.csv").resolve())
        session.add(record)
        session.commit()

    result = suggest_field_mapping(runtime, case.case_id, imported.evidence_id)

    assert result["column_map"]["src_ip"] == "源地址"


def test_api_mapping_suggest_contract_and_secret_boundary(tmp_path, monkeypatch):
    secret_key = "mapping-suggest-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260630-suggest-api",
            "name": "Mapping Suggest API Case",
            "customer_name": "Synthetic Lab",
        },
    )
    source = tmp_path / "api-headers.csv"
    source.write_text(
        "事件时间,协议,源地址,源端口,目的地址,目的端口\n"
        "2026/06/24 02:14:31,TCP,10.10.0.1,49812,203.0.113.23,443\n",
        encoding="utf-8-sig",
    )
    imported = client.post(
        "/api/imports/evidence",
        json={
            "case_id": "CASE-20260630-suggest-api",
            "source_path": str(source),
            "source_type": "generic_log",
        },
    ).json()

    response = client.post(
        "/api/cases/CASE-20260630-suggest-api/imports/mapping/suggest",
        json={"evidence_id": imported["evidence_id"], "preview_limit": 20},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["suggested_target_source_type"] == "firewall_log"
    assert payload["suggested_confidence"] == "high"
    assert payload["side_effects"]["writes_audit"] is False
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text

    non_csv = tmp_path / "api-noncsv.txt"
    non_csv.write_text("plain text evidence", encoding="utf-8")
    imported_text = client.post(
        "/api/imports/evidence",
        json={
            "case_id": "CASE-20260630-suggest-api",
            "source_path": str(non_csv),
            "source_type": "generic_log",
        },
    ).json()
    bad_response = client.post(
        "/api/cases/CASE-20260630-suggest-api/imports/mapping/suggest",
        json={"evidence_id": imported_text["evidence_id"]},
    )
    assert bad_response.status_code == 400
    assert "CSV" in bad_response.json()["detail"]
    assert secret_key not in bad_response.text
    assert "MiniMax_API_KEY" not in bad_response.text

    with create_session(tmp_path / "cases" / "CASE-20260630-suggest-api" / "case.db") as session:
        action_types = [
            record.action_type for record in session.exec(select(AuditEventRecord)).all()
        ]
    assert "import.mapping.suggested" not in action_types
    assert "import.mapping.applied" not in action_types
    assert json.dumps(payload, ensure_ascii=False).count("vendor") >= 1
