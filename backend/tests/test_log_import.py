import json
import struct
import zipfile
from io import BytesIO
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
from app.services.bundle_import import (
    MAX_BUNDLE_UPLOAD_BYTES,
    import_uploaded_bundle,
)
from app.services.log_import import (
    import_evidence_path,
    import_pasted_text,
    promote_ioc_to_graph,
)
from app.services.upload_import import (
    MAX_UPLOAD_BYTES,
    import_uploaded_file,
    safe_upload_filename,
)


def _zip_bytes(entries: dict[str, bytes]) -> BytesIO:
    payload = BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    payload.seek(0)
    return payload


def test_import_evidence_path_persists_ioc_summary_preview_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path / "traceusb")
    case = create_case_workspace(runtime, "CASE-20260625-import", "Import Case", "Lab")
    source = tmp_path / "external.log"
    source.write_text(
        "203.0.113.23 https://c2.example.net/a.exe ir@example.org "
        "d41d8cd98f00b204e9800998ecf8427e",
        encoding="utf-8",
    )

    result = import_evidence_path(runtime, case.case_id, source, "generic_log")

    assert result.evidence_id == "EV-20260625-0001"
    assert result.parser_status == "parsed"
    assert result.detected_format == "txt"
    assert result.ioc_summary["ipv4"] == ["203.0.113.23"]
    assert result.source_rel_path is None
    assert Path(result.stored_abs_path).is_file()

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence = session.get(EvidenceRecord, result.evidence_id)
        assert evidence is not None
        assert evidence.parser_status == "parsed"
        notes = json.loads(evidence.notes)
        assert notes["ioc_summary"]["url"] == ["https://c2.example.net/a.exe"]
        assert notes["raw_preview"]["format"] == "txt"

        audit_actions = [
            item.action_type
            for item in session.exec(select(AuditEventRecord)).all()
        ]
        assert "evidence.imported" in audit_actions
        assert "ioc.extracted" in audit_actions


def test_import_evtx_evidence_records_binary_safe_preview(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260628-evtximport", "EVTX Import", "Lab")
    source = tmp_path / "security.evtx"
    source.write_bytes(b"ElfFile\x00\x01\xff\xfeTraceUSB")

    result = import_evidence_path(runtime, case.case_id, source, "windows_event_log")

    assert result.evidence_id == "EV-20260628-0001"
    assert result.source_type == "windows_event_log"
    assert result.detected_format == "evtx"
    assert result.parser_status == "parsed"
    assert result.raw_preview == {
        "format": "evtx",
        "binary": True,
        "size": source.stat().st_size,
        "message": "Native Windows Event Log Evidence; use parse-evtx to derive event-level Timeline observations.",
    }
    assert all(values == [] for values in result.ioc_summary.values())

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence = session.get(EvidenceRecord, result.evidence_id)
        assert evidence is not None
        assert evidence.parser_status == "parsed"
        notes = json.loads(evidence.notes)
        assert notes["detected_format"] == "evtx"
        assert notes["raw_preview"]["binary"] is True
        audit = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type == "ioc.extracted"
            )
        ).one()
        audit_details = json.loads(audit.details_json)
        assert audit_details["detected_format"] == "evtx"
        assert audit_details["ioc_counts"] == {
            key: 0 for key in result.ioc_summary
        }


def test_import_file_sample_uses_binary_safe_preview_without_ioc_scan(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260628-sample",
        "File Sample Import",
        "Lab",
    )
    source = tmp_path / "sample.bin"
    source.write_bytes(
        b"MZ\x00\xff https://should-not-import.example.test 203.0.113.23"
    )

    result = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "file_sample",
    )

    assert result.source_type == "file_sample"
    assert result.detected_format == "binary"
    assert result.parser_status == "parsed"
    assert result.raw_preview["binary"] is True
    assert result.raw_preview["sample_executed"] is False
    assert result.raw_preview["malware_confirmed"] is False
    assert all(values == [] for values in result.ioc_summary.values())
    assert "should-not-import" not in str(result.raw_preview)


def test_import_file_sample_rejects_pasted_text(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260628-sample-paste",
        "File Sample Paste Reject",
        "Lab",
    )

    with pytest.raises(ValueError, match="actual file"):
        import_pasted_text(
            runtime,
            case.case_id,
            "MZ not an actual uploaded file",
            "file_sample",
        )


def test_import_image_file_is_binary_safe_and_defers_ocr_ioc_scan(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260730-image",
        "Image Import",
        "Lab",
    )
    source = tmp_path / "screen-with-ioc.png"
    source.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">IIBBBBB", 1200, 360, 8, 2, 0, 0, 0)
        + b"203.0.113.23 c2.example.test"
    )

    result = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "image_file",
    )

    assert result.source_type == "image_file"
    assert result.detected_format == "png"
    assert result.parser_status == "parsed"
    assert result.raw_preview["binary"] is True
    assert result.raw_preview["header_valid"] is True
    assert result.raw_preview["width"] == 1200
    assert result.raw_preview["height"] == 360
    assert result.raw_preview["pixel_count"] == 432_000
    assert "OCR has not run" in result.raw_preview["message"]
    assert all(values == [] for values in result.ioc_summary.values())
    assert "203.0.113.23" not in str(result.raw_preview)
    assert "c2.example.test" not in str(result.raw_preview)


def test_import_image_file_rejects_pasted_text(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260730-image-paste",
        "Image Paste Reject",
        "Lab",
    )

    with pytest.raises(ValueError, match="actual file"):
        import_pasted_text(
            runtime,
            case.case_id,
            "not an actual PNG or JPEG file",
            "image_file",
        )


def test_import_registry_hive_is_binary_safe_and_defers_key_ioc_scan(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260730-registry",
        "Registry Hive Import",
        "Lab",
    )
    header = bytearray(4096)
    header[0:4] = b"regf"
    struct.pack_into("<I", header, 0x4, 7)
    struct.pack_into("<I", header, 0x8, 7)
    struct.pack_into("<I", header, 0x14, 1)
    struct.pack_into("<I", header, 0x18, 5)
    struct.pack_into("<I", header, 0x1C, 0)
    struct.pack_into("<I", header, 0x20, 1)
    name = r"\??\C:\Users\Default\NTUSER.DAT".encode("utf-16le")
    header[0x30 : 0x30 + len(name)] = name
    checksum = 0
    for offset in range(0, 0x1FC, 4):
        checksum ^= struct.unpack_from("<I", header, offset)[0]
    struct.pack_into("<I", header, 0x1FC, checksum or 1)
    source = tmp_path / "NTUSER.DAT"
    source.write_bytes(bytes(header) + b"203.0.113.23 c2.example.test")

    result = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "registry_hive",
    )

    assert result.source_type == "registry_hive"
    assert result.detected_format == "registry_hive"
    assert result.parser_status == "parsed"
    assert result.raw_preview["binary"] is True
    assert result.raw_preview["header_valid"] is True
    assert result.raw_preview["checksum_valid"] is True
    assert result.raw_preview["transaction_logs_applied"] is False
    assert "key/value analysis has not run" in result.raw_preview["message"]
    assert all(values == [] for values in result.ioc_summary.values())
    assert "203.0.113.23" not in str(result.raw_preview)
    assert "c2.example.test" not in str(result.raw_preview)


def test_import_registry_hive_rejects_pasted_text(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260730-registry-paste",
        "Registry Hive Paste Reject",
        "Lab",
    )

    with pytest.raises(ValueError, match="actual file"):
        import_pasted_text(
            runtime,
            case.case_id,
            "regf not an actual Registry hive",
            "registry_hive",
        )


def test_import_dns_log_accepts_file_and_pasted_text(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(
        runtime,
        "CASE-20260728-dns-import",
        "DNS Import",
        "Lab",
    )
    source = tmp_path / "dns.csv"
    source.write_text(
        "timestamp,client_ip,query_name,response_code\n"
        "2026-07-28T01:02:03Z,192.0.2.10,update.example.test,NOERROR\n",
        encoding="utf-8",
    )

    imported_file = import_evidence_path(
        runtime,
        case.case_id,
        source,
        "dns_log",
    )
    imported_paste = import_pasted_text(
        runtime,
        case.case_id,
        '{"timestamp":"2026-07-28T01:02:04Z",'
        '"query_name":"missing.example.test","response_code":"NXDOMAIN"}\n',
        "dns_log",
        filename="dns.jsonl",
    )

    assert imported_file.source_type == "dns_log"
    assert imported_file.detected_format == "csv"
    assert imported_paste.source_type == "dns_log"
    assert imported_paste.detected_format == "json"
    assert Path(imported_file.stored_abs_path).is_file()
    assert Path(imported_paste.stored_abs_path).is_file()


def test_import_pasted_text_preserves_source_under_case_imports(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260625-paste", "Paste Case", "Lab")

    result = import_pasted_text(
        runtime,
        case.case_id,
        "Suspicious URL: http://evil.example.com/payload",
        "customer_note",
        filename="customer note.txt",
    )

    assert result.original_filename.startswith("customer-note-")
    assert result.source_rel_path is not None
    assert result.source_rel_path.startswith("cases/CASE-20260625-paste/imports/")
    assert result.ioc_summary["url"] == ["http://evil.example.com/payload"]
    assert Path(result.source_abs_path).read_text(encoding="utf-8").startswith("Suspicious URL")


def test_safe_upload_filename_ignores_paths_and_sanitizes_name():
    safe = safe_upload_filename(r"..\..\C:\tmp\evil file.csv")

    assert safe.endswith(".csv")
    assert "\\" not in safe
    assert "/" not in safe
    assert ".." not in safe
    assert "evil-file" in safe


def test_import_uploaded_file_streams_to_case_uploads_and_reuses_import_pipeline(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-upload", "Upload Case", "Lab")

    result = import_uploaded_file(
        runtime=runtime,
        case_id=case.case_id,
        source_type="generic_log",
        upload_filename="customer log.txt",
        file_obj=BytesIO(b"203.0.113.23 upload.example.net"),
    )

    assert result.evidence_id == "EV-20260630-0001"
    assert result.source_rel_path.startswith("cases/CASE-20260630-upload/imports/uploads/")
    assert result.stored_rel_path.startswith("cases/CASE-20260630-upload/evidence/raw/")
    assert result.ioc_summary["ipv4"] == ["203.0.113.23"]
    assert Path(result.source_abs_path).is_file()
    assert Path(result.stored_abs_path).is_file()
    assert Path(result.source_abs_path).resolve().is_relative_to(
        case.case_dir_abs.resolve()
    )

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence = session.get(EvidenceRecord, result.evidence_id)
        assert evidence is not None
        actions = [
            item.action_type
            for item in session.exec(select(AuditEventRecord)).all()
        ]
        assert "evidence.imported" in actions
        assert "ioc.extracted" in actions


def test_import_uploaded_file_deletes_stage_on_nat_contract_failure(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-uploadnat", "Upload NAT", "Lab")

    with pytest.raises(ValueError, match="missing required columns"):
        import_uploaded_file(
            runtime=runtime,
            case_id=case.case_id,
            source_type="firewall_log",
            upload_filename="bad-firewall.csv",
            file_obj=BytesIO(b"src_ip,dst_ip\n10.0.0.1,203.0.113.23\n"),
        )

    upload_dir = case.case_dir_abs / "imports" / "uploads"
    assert not list(upload_dir.glob("*"))
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.exec(select(EvidenceRecord)).all() == []


def test_import_uploaded_file_rejects_empty_upload(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-emptyup", "Upload Empty", "Lab")

    with pytest.raises(ValueError, match="uploaded file must not be empty"):
        import_uploaded_file(
            runtime=runtime,
            case_id=case.case_id,
            source_type="generic_log",
            upload_filename="empty.log",
            file_obj=BytesIO(b""),
        )


def test_import_uploaded_file_rejects_oversized_upload_and_deletes_partial(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bigup", "Upload Big", "Lab")

    with pytest.raises(ValueError, match="uploaded file exceeds maximum size"):
        import_uploaded_file(
            runtime=runtime,
            case_id=case.case_id,
            source_type="generic_log",
            upload_filename="too-big.log",
            file_obj=BytesIO(b"a" * (MAX_UPLOAD_BYTES + 1)),
        )

    upload_dir = case.case_dir_abs / "imports" / "uploads"
    assert not list(upload_dir.glob("*"))


def test_import_uploaded_bundle_imports_entries_and_writes_manifest(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bundle", "Bundle Case", "Lab")

    result = import_uploaded_bundle(
        runtime=runtime,
        case_id=case.case_id,
        source_type="generic_log",
        upload_filename="incident.zip",
        file_obj=_zip_bytes(
            {
                "firewall/day1.csv": b"time,src_ip,dst_ip\n2026-06-30T01:00:00Z,10.0.0.5,203.0.113.23\n",
                "notes/readme.txt": b"customer note for upload.example.net",
            }
        ),
    )

    assert result.status == "completed"
    assert result.bundle_id == "BUNDLE-20260630-0001"
    assert len(result.imported) == 2
    assert result.skipped == []
    assert result.zip_rel_path.startswith("cases/CASE-20260630-bundle/imports/bundles/")
    assert result.manifest_rel_path.endswith("/manifest.json")
    assert Path(result.manifest_abs_path).is_file()
    assert len(result.manifest_sha256) == 64
    assert {item.evidence_id for item in result.imported} == {
        "EV-20260630-0001",
        "EV-20260630-0002",
    }
    assert all(
        item.stored_rel_path.startswith("cases/CASE-20260630-bundle/evidence/raw/")
        for item in result.imported
    )

    manifest = json.loads(Path(result.manifest_abs_path).read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "zip_bundle_import_v1"
    assert manifest["bundle_id"] == result.bundle_id
    assert manifest["imported"][0]["evidence_id"] == "EV-20260630-0001"
    assert manifest["audit"]["action_type"] == "import.bundle.completed"

    with create_session(case.case_dir_abs / "case.db") as session:
        evidence = session.get(EvidenceRecord, "EV-20260630-0001")
        assert evidence is not None
        notes = json.loads(evidence.notes)
        assert notes["bundle_id"] == result.bundle_id
        assert notes["bundle_zip_entry"] == "firewall/day1.csv"
        assert notes["bundle_manifest_rel_path"] == result.manifest_rel_path
        actions = [
            item.action_type
            for item in session.exec(select(AuditEventRecord)).all()
        ]
        assert "evidence.imported" in actions
        assert "ioc.extracted" in actions
        assert "import.bundle.completed" in actions
        assert session.exec(select(GraphNodeRecord)).all() == []
        assert session.exec(select(GraphEdgeRecord)).all() == []
        assert session.exec(select(TaskRecord)).all() == []
        assert session.exec(select(CommandRecord)).all() == []


def test_import_uploaded_bundle_skips_unsafe_and_nested_entries(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bunsafe", "Bundle Unsafe", "Lab")
    nested = BytesIO()
    with zipfile.ZipFile(nested, "w") as archive:
        archive.writestr("inside.txt", b"nested")

    result = import_uploaded_bundle(
        runtime=runtime,
        case_id=case.case_id,
        source_type="generic_log",
        upload_filename="unsafe.zip",
        file_obj=_zip_bytes(
            {
                "../escape.txt": b"escape",
                "C:/escape.txt": b"drive",
                "nested/child.zip": nested.getvalue(),
                "ok/log.txt": b"203.0.113.23",
            }
        ),
    )

    assert result.status == "partial"
    assert len(result.imported) == 1
    skipped_reasons = {item.reason for item in result.skipped}
    assert "unsafe_path" in skipped_reasons
    assert "nested_zip_not_supported" in skipped_reasons
    assert not (case.case_dir_abs.parent / "escape.txt").exists()
    assert not (case.case_dir_abs / "imports" / "bundles" / result.bundle_id / "escape.txt").exists()


def test_import_uploaded_bundle_returns_empty_for_zip_without_importable_files(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bempty", "Bundle Empty", "Lab")

    result = import_uploaded_bundle(
        runtime=runtime,
        case_id=case.case_id,
        source_type="generic_log",
        upload_filename="empty.zip",
        file_obj=_zip_bytes({}),
    )

    assert result.status == "empty"
    assert result.imported == []
    assert result.skipped == []
    assert Path(result.manifest_abs_path).is_file()


def test_import_uploaded_bundle_rejects_damaged_zip(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bbadzip", "Bundle Bad", "Lab")

    with pytest.raises(ValueError, match="uploaded bundle must be a valid ZIP"):
        import_uploaded_bundle(
            runtime=runtime,
            case_id=case.case_id,
            source_type="generic_log",
            upload_filename="bad.zip",
            file_obj=BytesIO(b"not a zip"),
        )


def test_import_uploaded_bundle_rejects_oversized_upload_and_deletes_partial(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260630-bbig", "Bundle Big", "Lab")

    with pytest.raises(ValueError, match="uploaded bundle exceeds maximum size"):
        import_uploaded_bundle(
            runtime=runtime,
            case_id=case.case_id,
            source_type="generic_log",
            upload_filename="too-big.zip",
            file_obj=BytesIO(b"a" * (MAX_BUNDLE_UPLOAD_BYTES + 1)),
        )

    bundle_root = case.case_dir_abs / "imports" / "bundles"
    if bundle_root.exists():
        assert not [path for path in bundle_root.rglob("*") if path.is_file()]


def test_nat_consumed_source_type_requires_expected_csv_columns(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260625-nat", "NAT Case", "Lab")
    source = tmp_path / "bad-firewall.csv"
    source.write_text("src_ip,dst_ip\n10.10.0.1,203.0.113.23\n", encoding="utf-8")

    with pytest.raises(ValueError, match="missing required columns"):
        import_evidence_path(runtime, case.case_id, source, "firewall_log")

    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.exec(select(EvidenceRecord)).all() == []


def test_reimport_same_path_allocates_next_evidence_sequence(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260625-reimport", "Reimport Case", "Lab")
    source = tmp_path / "events.log"
    source.write_text("first 203.0.113.23", encoding="utf-8")

    first = import_evidence_path(runtime, case.case_id, source, "generic_log")
    second = import_evidence_path(runtime, case.case_id, source, "generic_log")

    assert first.evidence_id == "EV-20260625-0001"
    assert second.evidence_id == "EV-20260625-0002"


def test_promote_ioc_to_graph_creates_clue_node_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260625-ioc", "IOC Case", "Lab")
    source = tmp_path / "ioc.log"
    source.write_text("203.0.113.23", encoding="utf-8")
    imported = import_evidence_path(runtime, case.case_id, source, "generic_log")

    node = promote_ioc_to_graph(
        runtime,
        case.case_id,
        imported.evidence_id,
        "ipv4",
        "203.0.113.23",
    )

    assert node["node_type"] == "ClueNode"
    assert node["label"] == "203.0.113.23"
    with create_session(case.case_dir_abs / "case.db") as session:
        graph_node = session.get(GraphNodeRecord, node["node_id"])
        assert graph_node is not None
        assert graph_node.status == "candidate"
        assert imported.evidence_id in json.loads(graph_node.properties_json)["evidence_ids"]
        audit = session.exec(
            select(AuditEventRecord)
            .where(AuditEventRecord.action_type == "ioc.promoted_to_graph")
        ).one()
        assert audit.target == imported.evidence_id


def test_import_evidence_api_and_ioc_promotion_update_case_status(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    source = tmp_path / "api-import.log"
    source.write_text("203.0.113.23 api.example.net", encoding="utf-8")
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260625-apiimport",
            "name": "API Import Case",
            "customer_name": "Lab",
        },
    )

    response = client.post(
        "/api/imports/evidence",
        json={
            "case_id": "CASE-20260625-apiimport",
            "source_path": str(source),
            "source_type": "generic_log",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["evidence_id"] == "EV-20260625-0001"
    assert payload["ioc_summary"]["ipv4"] == ["203.0.113.23"]
    assert payload["raw_preview"]["format"] == "txt"

    promote_response = client.post(
        "/api/imports/iocs/promote",
        json={
            "case_id": "CASE-20260625-apiimport",
            "evidence_id": payload["evidence_id"],
            "ioc_type": "ipv4",
            "value": "203.0.113.23",
        },
    )

    assert promote_response.status_code == 200
    status = client.get("/api/cases/CASE-20260625-apiimport/status").json()
    assert status["summary_counts"]["evidence"] == 1
    assert status["summary_counts"]["ioc"] == 1


def test_upload_evidence_api_imports_file_and_preserves_lineage(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260630-apiupload",
            "name": "API Upload Case",
            "customer_name": "Lab",
        },
    )

    response = client.post(
        "/api/imports/upload",
        data={"case_id": "CASE-20260630-apiupload", "source_type": "generic_log"},
        files={
            "file": (
                "browser upload.log",
                b"203.0.113.23 upload.example.net",
                "text/plain",
            )
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["evidence_id"] == "EV-20260630-0001"
    assert payload["source_rel_path"].startswith(
        "cases/CASE-20260630-apiupload/imports/uploads/"
    )
    assert payload["stored_rel_path"].startswith(
        "cases/CASE-20260630-apiupload/evidence/raw/"
    )
    assert payload["sha256"]
    assert payload["ioc_summary"]["ipv4"] == ["203.0.113.23"]


def test_upload_bundle_api_imports_zip_and_returns_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260630-apibundle",
            "name": "API Bundle Case",
            "customer_name": "Lab",
        },
    )

    response = client.post(
        "/api/imports/upload-bundle",
        data={"case_id": "CASE-20260630-apibundle", "source_type": "generic_log"},
        files={
            "file": (
                "incident.zip",
                _zip_bytes({"a.log": b"203.0.113.23"}).getvalue(),
                "application/zip",
            )
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["bundle_id"] == "BUNDLE-20260630-0001"
    assert payload["status"] == "completed"
    assert payload["imported"][0]["evidence_id"] == "EV-20260630-0001"
    assert payload["manifest_rel_path"].startswith(
        "cases/CASE-20260630-apibundle/imports/bundles/"
    )


def test_upload_evidence_api_rejects_oversized_file_without_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260630-apiupbig",
            "name": "API Upload Big",
            "customer_name": "Lab",
        },
    )

    response = client.post(
        "/api/imports/upload",
        data={"case_id": "CASE-20260630-apiupbig", "source_type": "generic_log"},
        files={"file": ("too-big.log", b"a" * (MAX_UPLOAD_BYTES + 1), "text/plain")},
    )

    assert response.status_code == 413
    case_dir = tmp_path / "cases" / "CASE-20260630-apiupbig"
    with create_session(case_dir / "case.db") as session:
        assert session.exec(select(EvidenceRecord)).all() == []


def test_import_evidence_api_rejects_invalid_source_type(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    source = tmp_path / "api-import.log"
    source.write_text("203.0.113.23", encoding="utf-8")
    client = TestClient(app)
    client.post(
        "/api/cases",
        json={
            "case_id": "CASE-20260625-badtype",
            "name": "Bad Type Case",
            "customer_name": "Lab",
        },
    )

    response = client.post(
        "/api/imports/evidence",
        json={
            "case_id": "CASE-20260625-badtype",
            "source_path": str(source),
            "source_type": "freeform_type",
        },
    )

    assert response.status_code == 400
    assert "source_type must be one of" in response.json()["detail"]
