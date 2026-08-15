import csv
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
from app.services.field_mapping import (
    FieldMappingRequest,
    FieldMappingTemplateRequest,
    apply_field_mapping,
    get_mapping_template,
    list_mapping_templates,
    load_normalized_mapping_rows,
    preview_field_mapping,
    save_mapping_template,
)
from app.services.log_import import import_evidence_path


FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "samples"
    / "scenarios"
    / "multi-hop-trace-001"
    / "15_boundary_firewall_vendor_alt.csv"
)


def _create_imported_vendor_csv(tmp_path, case_id="CASE-20260624-map"):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, case_id, "Mapping Case", "Synthetic Lab")
    imported = import_evidence_path(runtime, case.case_id, FIXTURE, "generic_log")
    return runtime, case, imported


def _create_transform_vendor_csv(tmp_path, case_id="CASE-20260701-mapwizard"):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, case_id, "Mapping Wizard Case", "Synthetic Lab")
    source = tmp_path / f"{case_id}.csv"
    source.write_text(
        "事件时间,源地址,源端口,目的,NAT前缀,NAT后缀,协议动作\n"
        "2026/06/24 02:14:31,SRC=10.10.0.1,49812,203.0.113.23:443,203.0.113,10,TCP/允许\n"
        "2026/06/24 02:15:02,SRC=10.10.0.2,50001,198.51.100.8:53,203.0.113,10,UDP/允许\n",
        encoding="utf-8",
    )
    imported = import_evidence_path(runtime, case.case_id, source, "generic_log")
    return runtime, case, imported


def _mapping_request(evidence_id, **overrides):
    payload = {
        "evidence_id": evidence_id,
        "target_source_type": "firewall_log",
        "column_map": {
            "event_time": "事件时间",
            "protocol": "协议",
            "src_ip": "源地址",
            "src_port": "源端口",
            "dst_ip": "目的地址",
            "dst_port": "目的端口",
            "nat_src_ip": "NAT后地址",
        },
        "constants": {"timezone": "+08:00"},
        "time_format": "%Y/%m/%d %H:%M:%S",
        "preview_limit": 2,
    }
    payload.update(overrides)
    return FieldMappingRequest(**payload)


def _mapping_wizard_transform_request(evidence_id, **overrides):
    payload = {
        "evidence_id": evidence_id,
        "target_source_type": "firewall_log",
        "column_map": {
            "event_time": "事件时间",
            "src_port": "源端口",
        },
        "constants": {"timezone": "+08:00"},
        "time_format": "%Y/%m/%d %H:%M:%S",
        "transforms": {
            "src_ip": {
                "type": "regex_extract",
                "source_column": "源地址",
                "pattern": r"SRC=(\d+\.\d+\.\d+\.\d+)",
                "group": 1,
            },
            "dst_ip": {
                "type": "split_part",
                "source_column": "目的",
                "separator": ":",
                "index": 0,
            },
            "dst_port": {
                "type": "split_part",
                "source_column": "目的",
                "separator": ":",
                "index": 1,
            },
            "protocol": {
                "type": "value_map",
                "source_column": "协议动作",
                "mapping": {"TCP/允许": "TCP", "UDP/允许": "UDP"},
                "default": "UNKNOWN",
            },
            "nat_src_ip": {
                "type": "merge",
                "source_columns": ["NAT前缀", "NAT后缀"],
                "separator": ".",
            },
        },
        "preview_limit": 2,
    }
    payload.update(overrides)
    return FieldMappingRequest(**payload)


def _mapping_audits(case_dir):
    with create_session(case_dir / "case.db") as session:
        return session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "import.mapping.applied"
            )
        ).all()


def _assert_no_mapping_writes(case_dir):
    assert not (case_dir / "derived").exists()
    assert not (case_dir / "config").exists()
    assert _mapping_audits(case_dir) == []


def test_preview_maps_vendor_columns_without_writes(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path)

    result = preview_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id),
    )

    assert result["case_id"] == case.case_id
    assert result["source_evidence_id"] == imported.evidence_id
    assert result["target_source_type"] == "firewall_log"
    assert result["row_count_total"] == 4
    assert result["row_count_previewed"] == 2
    assert result["source_sha256"] == imported.sha256
    assert result["missing_required_fields"] == []
    assert result["unknown_canonical_fields"] == []
    assert result["missing_source_columns"] == []
    assert result["unmapped_source_columns"] == ["动作", "设备"]
    assert result["time_parse_warnings"] == []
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
    assert list(result["preview_rows"][0]) == [
        "event_time",
        "timezone",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "nat_src_ip",
        "protocol",
    ]
    assert not (case.case_dir_abs / "derived").exists()
    assert not (case.case_dir_abs / "config").exists()
    assert _mapping_audits(case.case_dir_abs) == []


def test_preview_reports_missing_required_fields_and_missing_source_columns(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-missmap")

    result = preview_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(
            imported.evidence_id,
            column_map={
                "event_time": "事件时间",
                "src_ip": "源地址",
                "src_port": "missing source header",
                "dst_ip": "目的地址",
                "dst_port": "目的端口",
                "nat_src_ip": "NAT后地址",
            },
        ),
    )

    assert set(result["missing_required_fields"]) == {"protocol", "src_port"}
    assert result["missing_source_columns"] == ["missing source header"]
    assert result["preview_rows"][0]["src_port"] == ""
    assert result["preview_rows"][0]["protocol"] == ""


def test_preview_rejects_unknown_canonical_field(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-unknown")

    with pytest.raises(ValueError, match="unknown canonical fields"):
        preview_field_mapping(
            runtime,
            case.case_id,
            _mapping_request(
                imported.evidence_id,
                column_map={"not_a_field": "源地址"},
            ),
        )


def test_apply_missing_required_fields_does_not_write_artifact_or_audit(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-applybad")

    with pytest.raises(ValueError, match="missing required fields"):
        apply_field_mapping(
            runtime,
            case.case_id,
            _mapping_request(
                imported.evidence_id,
                column_map={
                    "event_time": "事件时间",
                    "src_ip": "源地址",
                    "src_port": "源端口",
                    "dst_ip": "目的地址",
                    "dst_port": "目的端口",
                    "nat_src_ip": "NAT后地址",
                },
            ),
        )

    assert not (case.case_dir_abs / "derived").exists()
    assert not (case.case_dir_abs / "config").exists()
    assert _mapping_audits(case.case_dir_abs) == []


def test_apply_unknown_canonical_fields_does_not_write_artifact_or_audit(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-applyunknown")

    with pytest.raises(ValueError, match="unknown canonical fields"):
        apply_field_mapping(
            runtime,
            case.case_id,
            _mapping_request(
                imported.evidence_id,
                column_map={"not_a_field": "源地址"},
            ),
        )

    _assert_no_mapping_writes(case.case_dir_abs)


def test_apply_missing_source_columns_does_not_write_artifact_or_audit(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-applymisssrc")

    with pytest.raises(ValueError, match="missing source columns"):
        apply_field_mapping(
            runtime,
            case.case_id,
            _mapping_request(
                imported.evidence_id,
                column_map={
                    "event_time": "事件时间",
                    "protocol": "协议",
                    "src_ip": "源地址",
                    "src_port": "源端口",
                    "dst_ip": "目的地址",
                    "dst_port": "目的端口",
                    "nat_src_ip": "missing source header",
                },
            ),
        )

    _assert_no_mapping_writes(case.case_dir_abs)


def test_apply_writes_normalized_csv_profile_hashes_lineage_audit_without_evidence(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-apply")

    result = apply_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id),
    )

    assert result["case_id"] == case.case_id
    assert result["source_evidence_id"] == imported.evidence_id
    assert result["target_source_type"] == "firewall_log"
    assert result["profile_id"].startswith("MAP-firewall_log-")
    assert result["normalized_rel_path"].startswith(
        f"cases/{case.case_id}/derived/normalized/{imported.evidence_id}.firewall_log."
    )
    assert result["profile_id"] in result["normalized_rel_path"]
    assert result["normalized_rel_path"].endswith(".normalized.csv")
    assert result["profile_rel_path"].startswith(f"cases/{case.case_id}/config/mappings/")
    assert result["lineage"] == {
        "kind": "derived_normalized_csv",
        "source_evidence_id": imported.evidence_id,
    }
    assert result["audit"]["action_type"] == "import.mapping.applied"
    assert len(result["audit"]["audit_id"]) > 8
    for key in ["normalized_sha256", "profile_sha256"]:
        assert len(result[key]) == 64
    assert result["row_count"] == 4

    normalized_path = Path(result["normalized_abs_path"])
    profile_path = Path(result["profile_abs_path"])
    assert normalized_path.is_file()
    assert profile_path.is_file()
    with normalized_path.open("r", encoding="utf-8", newline="") as csv_file:
        rows = list(csv.DictReader(csv_file))
    assert list(rows[0]) == [
        "event_time",
        "timezone",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "nat_src_ip",
        "protocol",
    ]
    assert rows[0]["event_time"] == "2026-06-24T02:14:31+08:00"
    assert rows[-1]["protocol"] == "UDP"

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert profile["profile_id"] == result["profile_id"]
    assert profile["canonical_schema_version"] == "v1"
    assert profile["normalized_rel_path"] == result["normalized_rel_path"]
    assert profile["normalized_sha256"] == result["normalized_sha256"]
    assert profile["source_sha256"] == imported.sha256
    assert profile["row_count"] == 4

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence_rows = session.exec(select(EvidenceRecord)).all()
        assert [record.evidence_id for record in evidence_rows] == [imported.evidence_id]
        audit = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "import.mapping.applied"
            )
        ).one()
        details = json.loads(audit.details_json)
        assert details["profile_id"] == result["profile_id"]
        assert details["normalized_rel_path"] == result["normalized_rel_path"]
        assert details["profile_sha256"] == result["profile_sha256"]


def test_load_normalized_mapping_rows_loads_applied_profiles_and_reports_bad_profiles(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-loadmap")
    applied = apply_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id),
    )
    bad_profile = case.case_dir_abs / "config" / "mappings" / "bad-profile.json"
    bad_profile.write_text(
        json.dumps(
            {
                "profile_id": "MAP-bad-profile",
                "source_evidence_id": imported.evidence_id,
                "target_source_type": "firewall_log",
                "normalized_rel_path": f"cases/{case.case_id}/derived/normalized/missing.csv",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows, blockers = load_normalized_mapping_rows(runtime, case.case_dir_abs)

    assert len(rows) == 1
    loaded = rows[0]
    assert loaded.source_evidence_id == imported.evidence_id
    assert loaded.target_source_type == "firewall_log"
    assert loaded.profile_id == applied["profile_id"]
    assert loaded.normalized_rel_path == applied["normalized_rel_path"]
    assert loaded.normalized_abs_path == str(runtime.abs_from_rel(applied["normalized_rel_path"]))
    assert len(loaded.rows) == 4
    assert loaded.rows[0]["event_time"] == "2026-06-24T02:14:31+08:00"
    assert loaded.rows[0]["src_ip"] == "10.10.0.1"
    assert len(blockers) == 1
    assert blockers[0]["type"] == "mapping_profile_load_failed"
    assert blockers[0]["severity"] == "warning"
    assert "missing.csv" in blockers[0]["message"]
    assert blockers[0]["profile_path"] == str(bad_profile)


def test_load_normalized_mapping_rows_rejects_tampered_normalized_csv_hash(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-tamper")
    applied = apply_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id),
    )
    normalized_path = Path(applied["normalized_abs_path"])
    with normalized_path.open("a", encoding="utf-8", newline="") as csv_file:
        csv_file.write("tampered,+08:00,192.0.2.1,1,192.0.2.2,2,192.0.2.3,TCP\n")

    rows, blockers = load_normalized_mapping_rows(runtime, case.case_dir_abs)

    assert rows == []
    assert len(blockers) == 1
    assert blockers[0]["type"] == "mapping_profile_load_failed"
    assert blockers[0]["severity"] == "warning"
    assert "sha256" in blockers[0]["message"].lower()
    assert blockers[0]["profile_path"] == applied["profile_abs_path"]


def test_load_normalized_mapping_rows_rejects_wrong_profile_case_id(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-wrongcase")
    applied = apply_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id),
    )
    profile_path = Path(applied["profile_abs_path"])
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    profile["case_id"] = "CASE-20260624-other"
    profile_path.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )

    rows, blockers = load_normalized_mapping_rows(runtime, case.case_dir_abs)

    assert rows == []
    assert len(blockers) == 1
    assert blockers[0]["type"] == "mapping_profile_load_failed"
    assert blockers[0]["severity"] == "warning"
    assert "case_id" in blockers[0]["message"]
    assert blockers[0]["profile_path"] == applied["profile_abs_path"]


def test_load_normalized_mapping_rows_rejects_cross_case_and_out_of_normalized_paths(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-pathiso")
    current_applied = apply_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id),
    )
    other_runtime, other_case, other_imported = _create_imported_vendor_csv(
        tmp_path,
        "CASE-20260624-othercase",
    )
    other_applied = apply_field_mapping(
        other_runtime,
        other_case.case_id,
        _mapping_request(other_imported.evidence_id),
    )
    assert other_runtime == runtime

    current_profile_path = Path(current_applied["profile_abs_path"])
    current_profile = json.loads(current_profile_path.read_text(encoding="utf-8"))
    current_profile.update(
        {
            "profile_id": "MAP-firewall_log-crosscase",
            "normalized_rel_path": other_applied["normalized_rel_path"],
            "normalized_sha256": other_applied["normalized_sha256"],
        }
    )
    current_profile_path.write_text(
        json.dumps(current_profile, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )

    out_of_normalized_profile = {
        **current_profile,
        "profile_id": "MAP-firewall_log-outside-normalized",
        "normalized_rel_path": imported.stored_rel_path,
        "normalized_sha256": imported.sha256,
    }
    outside_profile_path = (
        case.case_dir_abs / "config" / "mappings" / "outside-normalized.json"
    )
    outside_profile_path.write_text(
        json.dumps(out_of_normalized_profile, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )

    rows, blockers = load_normalized_mapping_rows(runtime, case.case_dir_abs)

    assert rows == []
    assert len(blockers) == 2
    assert {blocker["type"] for blocker in blockers} == {"mapping_profile_load_failed"}
    assert all(blocker["severity"] == "warning" for blocker in blockers)
    messages = " ".join(blocker["message"] for blocker in blockers)
    assert "derived" in messages
    assert "normalized" in messages
    assert other_applied["normalized_rel_path"] in messages
    assert imported.stored_rel_path in messages


def test_time_parse_failure_preserves_value_and_persists_warning_in_apply_profile(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260624-badtime",
        "Bad Time Mapping Case",
        "Synthetic Lab",
    )
    source = tmp_path / "bad-time.csv"
    source.write_text(
        "事件时间,协议,源地址,源端口,目的地址,目的端口,NAT后地址\n"
        "not-a-time,TCP,10.10.0.1,49812,203.0.113.23,443,203.0.113.10\n",
        encoding="utf-8",
    )
    imported = import_evidence_path(runtime, case.case_id, source, "generic_log")
    request = _mapping_request(imported.evidence_id, preview_limit=1)

    preview = preview_field_mapping(runtime, case.case_id, request)

    expected_warning = {
        "line_number": 2,
        "value": "not-a-time",
        "time_format": "%Y/%m/%d %H:%M:%S",
    }
    assert preview["preview_rows"][0]["event_time"] == "not-a-time"
    assert len(preview["time_parse_warnings"]) == 1
    for key, value in expected_warning.items():
        assert preview["time_parse_warnings"][0][key] == value
    assert "does not match format" in preview["time_parse_warnings"][0]["error"]

    applied = apply_field_mapping(runtime, case.case_id, request)

    assert applied["time_parse_warnings"] == preview["time_parse_warnings"]
    profile = json.loads(Path(applied["profile_abs_path"]).read_text(encoding="utf-8"))
    assert profile["time_parse_warnings"] == preview["time_parse_warnings"]
    with Path(applied["normalized_abs_path"]).open("r", encoding="utf-8", newline="") as csv_file:
        rows = list(csv.DictReader(csv_file))
    assert rows[0]["event_time"] == "not-a-time"


def test_mapping_wizard_preview_applies_deterministic_transforms_without_writes(tmp_path):
    runtime, case, imported = _create_transform_vendor_csv(tmp_path)

    result = preview_field_mapping(
        runtime,
        case.case_id,
        _mapping_wizard_transform_request(imported.evidence_id),
    )

    assert result["missing_required_fields"] == []
    assert result["missing_source_columns"] == []
    assert result["transform_warnings"] == []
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
    assert result["preview_rows"][1]["dst_port"] == "53"
    assert result["preview_rows"][1]["protocol"] == "UDP"
    preview_index = {
        (
            item["line_number"],
            item["canonical_field"],
            item["transform_type"],
        ): item
        for item in result["transform_preview"]
    }
    assert preview_index[(2, "src_ip", "regex_extract")]["input"] == {
        "源地址": "SRC=10.10.0.1"
    }
    assert preview_index[(2, "src_ip", "regex_extract")]["output"] == "10.10.0.1"
    assert preview_index[(2, "dst_ip", "split_part")]["output"] == "203.0.113.23"
    assert preview_index[(2, "dst_port", "split_part")]["output"] == "443"
    assert preview_index[(2, "protocol", "value_map")]["output"] == "TCP"
    assert preview_index[(2, "nat_src_ip", "merge")]["output"] == "203.0.113.10"
    assert len(result["transform_preview"]) == 10
    _assert_no_mapping_writes(case.case_dir_abs)


def test_mapping_wizard_preview_reports_transform_warnings_without_crashing(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260701-mapwizard-warn",
        "Mapping Wizard Warning Case",
        "Synthetic Lab",
    )
    source = tmp_path / "mapping-wizard-warning.csv"
    source.write_text(
        "事件时间,源地址,源端口,目的,NAT前缀,NAT后缀,协议动作\n"
        "2026/06/24 02:14:31,NO_IP,49812,203.0.113.23,203.0.113,10,ICMP/允许\n",
        encoding="utf-8",
    )
    imported = import_evidence_path(runtime, case.case_id, source, "generic_log")

    result = preview_field_mapping(
        runtime,
        case.case_id,
        _mapping_wizard_transform_request(imported.evidence_id),
    )

    assert result["preview_rows"][0]["src_ip"] == ""
    assert result["preview_rows"][0]["dst_port"] == ""
    assert result["preview_rows"][0]["protocol"] == "UNKNOWN"
    warnings = result["transform_warnings"]
    assert {
        (warning["canonical_field"], warning["transform_type"])
        for warning in warnings
    } == {
        ("src_ip", "regex_extract"),
        ("dst_port", "split_part"),
    }
    assert all(warning["line_number"] == 2 for warning in warnings)
    _assert_no_mapping_writes(case.case_dir_abs)


def test_mapping_wizard_missing_transform_source_column_blocks_apply_without_writes(tmp_path):
    runtime, case, imported = _create_transform_vendor_csv(
        tmp_path,
        "CASE-20260701-mapwizard-misssrc",
    )
    request = _mapping_wizard_transform_request(
        imported.evidence_id,
        transforms={
            "src_ip": {
                "type": "regex_extract",
                "source_column": "missing-source-column",
                "pattern": r"(\d+\.\d+\.\d+\.\d+)",
            },
            "dst_ip": {
                "type": "split_part",
                "source_column": "目的",
                "separator": ":",
                "index": 0,
            },
            "dst_port": {
                "type": "split_part",
                "source_column": "目的",
                "separator": ":",
                "index": 1,
            },
            "protocol": {
                "type": "value_map",
                "source_column": "协议动作",
                "mapping": {"TCP/允许": "TCP", "UDP/允许": "UDP"},
            },
        },
    )

    preview = preview_field_mapping(runtime, case.case_id, request)
    assert preview["missing_source_columns"] == ["missing-source-column"]
    assert preview["missing_required_fields"] == ["src_ip"]

    with pytest.raises(ValueError, match="missing source columns"):
        apply_field_mapping(runtime, case.case_id, request)

    _assert_no_mapping_writes(case.case_dir_abs)


def test_mapping_wizard_apply_persists_transforms_in_profile_and_audit(tmp_path):
    runtime, case, imported = _create_transform_vendor_csv(
        tmp_path,
        "CASE-20260701-mapwizard-apply",
    )
    request = _mapping_wizard_transform_request(imported.evidence_id)

    result = apply_field_mapping(runtime, case.case_id, request)

    assert result["transforms"] == request.transforms
    assert result["transform_warnings"] == []
    assert result["transform_preview"][0]["canonical_field"] == "src_ip"
    profile = json.loads(Path(result["profile_abs_path"]).read_text(encoding="utf-8"))
    assert profile["transforms"] == request.transforms
    assert profile["canonical_schema_version"] == "v1"
    with create_session(case.case_dir_abs / "case.db") as session:
        audit = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "import.mapping.applied"
            )
        ).one()
        details = json.loads(audit.details_json)
    assert details["transforms"] == request.transforms
    assert details["profile_id"] == result["profile_id"]
    assert details["source_evidence_id"] == imported.evidence_id


def test_mapping_wizard_reapply_different_transforms_keeps_profiles_loadable(tmp_path):
    runtime, case, imported = _create_transform_vendor_csv(
        tmp_path,
        "CASE-20260701-mapwizard-reapply",
    )
    first_request = _mapping_wizard_transform_request(imported.evidence_id)
    second_request = _mapping_wizard_transform_request(
        imported.evidence_id,
        transforms={
            **first_request.transforms,
            "protocol": {
                "type": "value_map",
                "source_column": "协议动作",
                "mapping": {"TCP/允许": "TCP-ALT", "UDP/允许": "UDP-ALT"},
            },
        },
    )

    first = apply_field_mapping(runtime, case.case_id, first_request)
    second = apply_field_mapping(runtime, case.case_id, second_request)

    assert first["profile_id"] != second["profile_id"]
    assert first["normalized_rel_path"] != second["normalized_rel_path"]
    rows, blockers = load_normalized_mapping_rows(runtime, case.case_dir_abs)
    loaded_by_profile = {item.profile_id: item for item in rows}
    assert blockers == []
    assert set(loaded_by_profile) == {first["profile_id"], second["profile_id"]}
    assert loaded_by_profile[first["profile_id"]].rows[0]["protocol"] == "TCP"
    assert loaded_by_profile[second["profile_id"]].rows[0]["protocol"] == "TCP-ALT"


def test_mapping_wizard_templates_preserve_transforms_without_source_evidence(tmp_path):
    runtime, case, imported = _create_transform_vendor_csv(
        tmp_path,
        "CASE-20260701-mapwizard-template",
    )
    request = _mapping_wizard_transform_request(imported.evidence_id)

    saved = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Generic transform wizard",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
            transforms=request.transforms,
        ),
    )
    listed = list_mapping_templates(runtime, case.case_id)
    fetched = get_mapping_template(runtime, case.case_id, saved["template_id"])

    assert saved["transforms"] == request.transforms
    assert listed["templates"][0]["transforms"] == request.transforms
    assert fetched["transforms"] == request.transforms
    saved_text = json.dumps(saved, ensure_ascii=False)
    fetched_text = json.dumps(fetched, ensure_ascii=False)
    assert "source_evidence_id" not in saved_text
    assert "source_evidence_id" not in fetched_text
    assert imported.sha256 not in saved_text + fetched_text


def test_mapping_without_transforms_remains_backward_compatible(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(
        tmp_path,
        "CASE-20260701-mapwizard-backcompat",
    )

    result = preview_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id, preview_limit=1),
    )

    assert result["preview_rows"][0]["src_ip"] == "10.10.0.1"
    assert result["preview_rows"][0]["protocol"] == "TCP"
    assert result["transforms"] == {}
    assert result["transform_preview"] == []
    assert result["transform_warnings"] == []


def test_preview_prefers_current_rel_path_when_stored_abs_path_is_stale(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-relpath")
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(EvidenceRecord, imported.evidence_id)
        record.stored_abs_path = str((tmp_path / "stale" / "missing.csv").resolve())
        session.add(record)
        session.commit()

    result = preview_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id, preview_limit=1),
    )

    assert result["preview_rows"][0]["src_ip"] == "10.10.0.1"


def test_preview_falls_back_to_stored_abs_path_when_rel_path_is_empty_or_stale(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-abspath")
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(EvidenceRecord, imported.evidence_id)
        record.stored_rel_path = ""
        session.add(record)
        session.commit()

    empty_rel = preview_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id, preview_limit=1),
    )
    assert empty_rel["preview_rows"][0]["src_ip"] == "10.10.0.1"

    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(EvidenceRecord, imported.evidence_id)
        record.stored_rel_path = f"cases/{case.case_id}/evidence/raw/missing.csv"
        session.add(record)
        session.commit()

    stale_rel = preview_field_mapping(
        runtime,
        case.case_id,
        _mapping_request(imported.evidence_id, preview_limit=1),
    )
    assert stale_rel["preview_rows"][0]["src_ip"] == "10.10.0.1"


def test_apply_does_not_create_graph_task_or_command_rows(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260624-sidefx")

    apply_field_mapping(runtime, case.case_id, _mapping_request(imported.evidence_id))

    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.exec(select(GraphNodeRecord)).all() == []
        assert session.exec(select(GraphEdgeRecord)).all() == []
        assert session.exec(select(TaskRecord)).all() == []
        assert session.exec(select(CommandRecord)).all() == []


def test_save_mapping_template_writes_case_local_json_hash_and_audit(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(tmp_path, "CASE-20260628-template")
    request = _mapping_request(imported.evidence_id)

    result = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Firewall CN headers",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
        ),
    )

    assert result["case_id"] == case.case_id
    assert result["template_id"].startswith("MAPT-firewall_log-")
    assert result["template_rel_path"].startswith(
        f"cases/{case.case_id}/config/mappings/templates/"
    )
    assert len(result["template_sha256"]) == 64
    assert result["audit"]["action_type"] == "mapping.template.saved"

    template_path = Path(result["template_abs_path"])
    assert template_path.is_file()
    template = json.loads(template_path.read_text(encoding="utf-8"))
    assert template["template_id"] == result["template_id"]
    assert template["name"] == "Firewall CN headers"
    assert template["target_source_type"] == "firewall_log"
    assert template["column_map"] == request.column_map
    assert template["constants"] == {"timezone": "+08:00"}
    assert template["canonical_schema_version"] == "v1"
    forbidden = json.dumps(template, ensure_ascii=False)
    assert "source_evidence_id" not in forbidden
    assert "normalized_rel_path" not in forbidden
    assert imported.sha256 not in forbidden

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence_rows = session.exec(select(EvidenceRecord)).all()
        assert [record.evidence_id for record in evidence_rows] == [imported.evidence_id]
        audit = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "mapping.template.saved"
            )
        ).one()
        details = json.loads(audit.details_json)
        assert details["template_id"] == result["template_id"]
        assert details["template_rel_path"] == result["template_rel_path"]
        assert details["template_sha256"] == result["template_sha256"]


def test_list_and_get_mapping_templates_are_case_local_and_ignore_profiles(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(
        tmp_path,
        "CASE-20260628-template-list",
    )
    request = _mapping_request(imported.evidence_id)
    saved = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Firewall CN headers",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
        ),
    )
    apply_field_mapping(runtime, case.case_id, request)

    listed = list_mapping_templates(runtime, case.case_id)
    fetched = get_mapping_template(runtime, case.case_id, saved["template_id"])

    assert [item["template_id"] for item in listed["templates"]] == [saved["template_id"]]
    assert listed["warnings"] == []
    assert fetched["template_id"] == saved["template_id"]
    assert fetched["column_map"] == request.column_map
    assert fetched["constants"] == {"timezone": "+08:00"}
    assert fetched["time_format"] == "%Y/%m/%d %H:%M:%S"
    assert "source_evidence_id" not in json.dumps(fetched, ensure_ascii=False)


def test_list_mapping_templates_reports_malformed_templates_without_failing_valid(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(
        tmp_path,
        "CASE-20260628-template-bad",
    )
    request = _mapping_request(imported.evidence_id)
    saved = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Firewall CN headers",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
        ),
    )
    bad_path = case.case_dir_abs / "config" / "mappings" / "templates" / "bad.json"
    bad_path.write_text("{bad json", encoding="utf-8")

    listed = list_mapping_templates(runtime, case.case_id)

    assert [item["template_id"] for item in listed["templates"]] == [saved["template_id"]]
    assert len(listed["warnings"]) == 1
    assert listed["warnings"][0]["type"] == "mapping_template_load_failed"
    assert "bad.json" in listed["warnings"][0]["template_path"]


def test_get_mapping_template_rejects_schema_mismatch(tmp_path):
    runtime, case, imported = _create_imported_vendor_csv(
        tmp_path,
        "CASE-20260628-template-schema",
    )
    request = _mapping_request(imported.evidence_id)
    saved = save_mapping_template(
        runtime,
        case.case_id,
        FieldMappingTemplateRequest(
            name="Firewall CN headers",
            target_source_type=request.target_source_type,
            column_map=request.column_map,
            constants=request.constants,
            time_format=request.time_format,
        ),
    )
    path = Path(saved["template_abs_path"])
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["canonical_schema_version"] = "v0"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="canonical schema version"):
        get_mapping_template(runtime, case.case_id, saved["template_id"])


def test_api_preview_and_apply_happy_path_and_errors(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260624-mapapi",
            "name": "Mapping API Case",
            "customer_name": "Synthetic Lab",
        },
    )
    imported = client.post(
        "/api/imports/evidence",
        json={
            "case_id": "CASE-20260624-mapapi",
            "source_path": str(FIXTURE),
            "source_type": "generic_log",
        },
    ).json()
    request = {
        "evidence_id": imported["evidence_id"],
        "target_source_type": "firewall_log",
        "column_map": _mapping_request(imported["evidence_id"]).column_map,
        "constants": {"timezone": "+08:00"},
        "time_format": "%Y/%m/%d %H:%M:%S",
        "preview_limit": 1,
    }

    preview = client.post(
        "/api/cases/CASE-20260624-mapapi/imports/mapping/preview",
        json=request,
    )
    assert preview.status_code == 200
    assert preview.json()["preview_rows"][0]["event_time"] == "2026-06-24T02:14:31+08:00"
    assert secret_key not in preview.text
    assert "MiniMax_API_KEY" not in preview.text

    applied = client.post(
        "/api/cases/CASE-20260624-mapapi/imports/mapping/apply",
        json=request,
    )
    assert applied.status_code == 200
    assert applied.json()["profile_id"].startswith("MAP-firewall_log-")
    assert secret_key not in applied.text
    assert "MiniMax_API_KEY" not in applied.text

    invalid_target = client.post(
        "/api/cases/CASE-20260624-mapapi/imports/mapping/preview",
        json={**request, "target_source_type": "generic_log"},
    )
    assert invalid_target.status_code == 400

    missing_evidence = client.post(
        "/api/cases/CASE-20260624-mapapi/imports/mapping/preview",
        json={**request, "evidence_id": "EV-20260624-9999"},
    )
    assert missing_evidence.status_code == 404

    too_large_preview = client.post(
        "/api/cases/CASE-20260624-mapapi/imports/mapping/preview",
        json={**request, "preview_limit": 101},
    )
    assert too_large_preview.status_code == 422


def test_api_mapping_transforms_preview_apply_template_and_errors(tmp_path, monkeypatch):
    secret_key = "mapping-transform-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    source = tmp_path / "transform-api.csv"
    source.write_text(
        "事件时间,源地址,源端口,目的,NAT前缀,NAT后缀,协议动作\n"
        "2026/06/24 02:14:31,SRC=10.10.0.1,49812,203.0.113.23:443,203.0.113,10,TCP/允许\n"
        "2026/06/24 02:15:02,SRC=10.10.0.2,50001,198.51.100.8:53,203.0.113,10,UDP/允许\n",
        encoding="utf-8",
    )
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260701-maptransform-api",
            "name": "Mapping Transform API Case",
            "customer_name": "Synthetic Lab",
        },
    )
    imported = client.post(
        "/api/imports/evidence",
        json={
            "case_id": "CASE-20260701-maptransform-api",
            "source_path": str(source),
            "source_type": "generic_log",
        },
    ).json()
    request = {
        "evidence_id": imported["evidence_id"],
        "target_source_type": "firewall_log",
        "column_map": {"event_time": "事件时间", "src_port": "源端口"},
        "constants": {"timezone": "+08:00"},
        "time_format": "%Y/%m/%d %H:%M:%S",
        "transforms": {
            "src_ip": {
                "type": "regex_extract",
                "source_column": "源地址",
                "pattern": r"SRC=(\d+\.\d+\.\d+\.\d+)",
                "group": 1,
            },
            "dst_ip": {
                "type": "split_part",
                "source_column": "目的",
                "separator": ":",
                "index": 0,
            },
            "dst_port": {
                "type": "split_part",
                "source_column": "目的",
                "separator": ":",
                "index": 1,
            },
            "protocol": {
                "type": "value_map",
                "source_column": "协议动作",
                "mapping": {"TCP/允许": "TCP", "UDP/允许": "UDP"},
                "default": "UNKNOWN",
            },
            "nat_src_ip": {
                "type": "merge",
                "source_columns": ["NAT前缀", "NAT后缀"],
                "separator": ".",
            },
        },
        "preview_limit": 2,
    }

    preview = client.post(
        "/api/cases/CASE-20260701-maptransform-api/imports/mapping/preview",
        json=request,
    )
    assert preview.status_code == 200
    preview_payload = preview.json()
    assert preview_payload["preview_rows"][0]["src_ip"] == "10.10.0.1"
    assert preview_payload["preview_rows"][0]["dst_ip"] == "203.0.113.23"
    assert preview_payload["preview_rows"][0]["dst_port"] == "443"
    assert preview_payload["preview_rows"][0]["protocol"] == "TCP"
    assert preview_payload["preview_rows"][0]["nat_src_ip"] == "203.0.113.10"
    assert len(preview_payload["transform_preview"]) >= 5
    assert preview_payload["transform_warnings"] == []
    assert preview_payload["transforms"]["src_ip"]["type"] == "regex_extract"
    assert secret_key not in preview.text
    assert "MiniMax_API_KEY" not in preview.text

    applied = client.post(
        "/api/cases/CASE-20260701-maptransform-api/imports/mapping/apply",
        json=request,
    )
    assert applied.status_code == 200
    applied_payload = applied.json()
    assert applied_payload["transforms"]["nat_src_ip"]["source_columns"] == [
        "NAT前缀",
        "NAT后缀",
    ]
    assert applied_payload["profile_id"].startswith("MAP-firewall_log-")
    assert applied_payload["audit"]["action_type"] == "import.mapping.applied"
    assert secret_key not in applied.text
    assert "MiniMax_API_KEY" not in applied.text

    saved_template = client.post(
        "/api/cases/CASE-20260701-maptransform-api/imports/mapping/templates",
        json={
            "name": "Transform API Template",
            "target_source_type": request["target_source_type"],
            "column_map": request["column_map"],
            "constants": request["constants"],
            "time_format": request["time_format"],
            "transforms": request["transforms"],
        },
    )
    assert saved_template.status_code == 200
    saved_payload = saved_template.json()
    assert saved_payload["transforms"]["dst_port"]["type"] == "split_part"
    assert "source_evidence_id" not in saved_template.text

    listed = client.get(
        "/api/cases/CASE-20260701-maptransform-api/imports/mapping/templates"
    )
    assert listed.status_code == 200
    assert listed.json()["templates"][0]["transforms"]["protocol"]["mapping"] == {
        "TCP/允许": "TCP",
        "UDP/允许": "UDP",
    }

    fetched = client.get(
        f"/api/cases/CASE-20260701-maptransform-api/imports/mapping/templates/{saved_payload['template_id']}"
    )
    assert fetched.status_code == 200
    assert fetched.json()["transforms"]["src_ip"]["group"] == 1
    assert secret_key not in fetched.text
    assert "MiniMax_API_KEY" not in fetched.text

    invalid_transform = client.post(
        "/api/cases/CASE-20260701-maptransform-api/imports/mapping/preview",
        json={
            **request,
            "transforms": {
                **request["transforms"],
                "src_ip": {
                    "type": "regex_extract",
                    "source_column": "源地址",
                    "pattern": "[",
                },
            },
        },
    )
    assert invalid_transform.status_code == 400
    assert "invalid regex" in invalid_transform.json()["detail"]
    assert secret_key not in invalid_transform.text
    assert "MiniMax_API_KEY" not in invalid_transform.text


def test_api_rejects_non_csv_source_evidence_with_csv_message(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    source = tmp_path / "not-csv.txt"
    source.write_text("plain text evidence", encoding="utf-8")
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260624-noncsv",
            "name": "Non CSV Mapping Case",
            "customer_name": "Synthetic Lab",
        },
    )
    imported = client.post(
        "/api/imports/evidence",
        json={
            "case_id": "CASE-20260624-noncsv",
            "source_path": str(source),
            "source_type": "generic_log",
        },
    ).json()

    response = client.post(
        "/api/cases/CASE-20260624-noncsv/imports/mapping/preview",
        json={
            "evidence_id": imported["evidence_id"],
            "target_source_type": "firewall_log",
            "column_map": {"event_time": "事件时间"},
        },
    )

    assert response.status_code == 400
    assert "CSV" in response.json()["detail"]


def test_api_mapping_schema_serializes_nat_schema_without_case_or_secret(tmp_path, monkeypatch):
    secret_key = "mapping-schema-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)

    response = client.get("/api/imports/mapping/schema")

    assert response.status_code == 200
    payload = response.json()
    assert payload["canonical_schema_version"] == "v1"
    assert set(payload["source_types"]) == {"firewall_log", "router_nat", "dhcp_inventory"}

    firewall = payload["source_types"]["firewall_log"]
    assert firewall["source_type"] == "firewall_log"
    assert firewall["required_for_import"] == [
        "event_time",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "protocol",
    ]
    assert firewall["normalized_csv_fields"] == [
        "event_time",
        "timezone",
        "src_ip",
        "src_port",
        "dst_ip",
        "dst_port",
        "nat_src_ip",
        "protocol",
    ]
    assert "timezone" in firewall["optional"]

    router_nat = payload["source_types"]["router_nat"]
    assert "inside_local_ip" in router_nat["required_for_import"]
    assert "inside_global_port" in router_nat["normalized_csv_fields"]

    dhcp = payload["source_types"]["dhcp_inventory"]
    assert dhcp["required_for_import"] == ["ip"]
    assert "asset_owner" in dhcp["normalized_csv_fields"]

    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
    assert not (tmp_path / "cases").exists()


def test_api_mapping_template_save_list_get_and_secret_boundary(tmp_path, monkeypatch):
    secret_key = "mapping-template-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260628-template-api",
            "name": "Mapping Template API Case",
            "customer_name": "Synthetic Lab",
        },
    )

    request = {
        "name": "Firewall CN headers",
        "target_source_type": "firewall_log",
        "column_map": {
            "event_time": "事件时间",
            "protocol": "协议",
            "src_ip": "源地址",
            "src_port": "源端口",
            "dst_ip": "目的地址",
            "dst_port": "目的端口",
            "nat_src_ip": "NAT后地址",
        },
        "constants": {"timezone": "+08:00"},
        "time_format": "%Y/%m/%d %H:%M:%S",
    }

    saved = client.post(
        "/api/cases/CASE-20260628-template-api/imports/mapping/templates",
        json=request,
    )
    assert saved.status_code == 200
    saved_payload = saved.json()
    assert saved_payload["template_id"].startswith("MAPT-firewall_log-")
    assert saved_payload["template_rel_path"].startswith(
        "cases/CASE-20260628-template-api/config/mappings/templates/"
    )
    assert saved_payload["audit"]["action_type"] == "mapping.template.saved"
    assert secret_key not in saved.text
    assert "MiniMax_API_KEY" not in saved.text
    assert "source_evidence_id" not in saved.text

    listed = client.get(
        "/api/cases/CASE-20260628-template-api/imports/mapping/templates"
    )
    assert listed.status_code == 200
    assert listed.json()["templates"][0]["template_id"] == saved_payload["template_id"]
    assert listed.json()["warnings"] == []
    assert secret_key not in listed.text
    assert "MiniMax_API_KEY" not in listed.text

    fetched = client.get(
        f"/api/cases/CASE-20260628-template-api/imports/mapping/templates/{saved_payload['template_id']}"
    )
    assert fetched.status_code == 200
    assert fetched.json()["column_map"]["event_time"] == "事件时间"
    assert fetched.json()["constants"] == {"timezone": "+08:00"}
    assert secret_key not in fetched.text
    assert "MiniMax_API_KEY" not in fetched.text
    assert "source_evidence_id" not in fetched.text

    missing = client.get(
        "/api/cases/CASE-20260628-template-api/imports/mapping/templates/MAPT-missing"
    )
    assert missing.status_code == 404

    invalid = client.post(
        "/api/cases/CASE-20260628-template-api/imports/mapping/templates",
        json={**request, "target_source_type": "generic_log"},
    )
    assert invalid.status_code == 400
