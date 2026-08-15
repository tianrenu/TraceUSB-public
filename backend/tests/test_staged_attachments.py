from io import BytesIO
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.db.models import StagedAttachmentRecord
from app.db.session import create_session
from app.services.case_read import list_audit_events, list_evidence
from app.services.cases import create_case_workspace
from app.services.staged_attachments import (
    StagedAttachmentAuditMirrorFailed,
    list_staged_attachments,
    stage_attachment,
)
from app.services.log_import import import_evidence_path
from app.main import app


CASE_ID = "CASE-20260723-STAGED"


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Staged Attachment", "TraceUSB Lab")
    return runtime


def _api_runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Staged Attachment", "TraceUSB Lab")
    return runtime


def test_stage_attachment_persists_managed_file_record_and_durable_audit(tmp_path):
    runtime = _runtime(tmp_path)
    payload = b"staged attachment 203.0.113.23\n"

    result = stage_attachment(
        runtime,
        CASE_ID,
        r"..\customer firewall log.txt",
        BytesIO(payload),
    )

    assert result.attachment_id.startswith("ATT-")
    assert result.status == "staged"
    assert result.size == len(payload)
    assert len(result.sha256) == 64
    assert result.staged_rel_path.startswith(
        f"cases/{CASE_ID}/imports/staged/{result.attachment_id}/source/"
    )
    assert ".." not in result.stored_filename
    staged_path = runtime.abs_from_rel(result.staged_rel_path)
    assert staged_path.read_bytes() == payload
    assert list_evidence(runtime, CASE_ID) == []

    listed = list_staged_attachments(runtime, CASE_ID)
    assert [item.attachment_id for item in listed] == [result.attachment_id]
    audits = [
        item
        for item in list_audit_events(runtime, CASE_ID)
        if item["action_type"] == "agent.attachment.staged"
    ]
    assert len(audits) == 1
    assert audits[0]["target"] == result.attachment_id
    mirrored = [
        json.loads(line)
        for line in (runtime.case_dir(CASE_ID) / "audit.log")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert [item["audit_id"] for item in mirrored if item.get("audit_id") == result.audit_id] == [
        result.audit_id
    ]


def test_stage_attachment_uses_extended_length_io_for_long_case_root(tmp_path):
    long_home = tmp_path / ("traceusb-" + ("x" * 140))
    runtime = RuntimePaths.from_home(long_home)
    create_case_workspace(runtime, CASE_ID, "Long Staged Attachment", "TraceUSB Lab")

    result = stage_attachment(
        runtime,
        CASE_ID,
        "operator-firewall.log",
        BytesIO(b"long-path staged payload\n"),
    )

    staged_path = runtime.abs_from_rel(result.staged_rel_path)
    assert len(str(staged_path)) >= 260
    assert io_path(staged_path).read_bytes() == b"long-path staged payload\n"


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        (b"", "must not be empty"),
        (b"x" * 12, "exceeds maximum size"),
    ],
)
def test_stage_attachment_rejects_invalid_content_without_record_or_file(
    tmp_path,
    monkeypatch,
    payload,
    error,
):
    runtime = _runtime(tmp_path)
    if payload:
        monkeypatch.setattr("app.services.staged_attachments.MAX_UPLOAD_BYTES", 8)

    with pytest.raises(ValueError, match=error):
        stage_attachment(runtime, CASE_ID, "invalid.log", BytesIO(payload))

    assert list_staged_attachments(runtime, CASE_ID) == []
    stage_root = runtime.case_dir(CASE_ID) / "imports" / "staged"
    assert not stage_root.exists() or not any(stage_root.rglob("*"))


def test_stage_audit_mirror_failure_retains_recoverable_db_record_and_file(
    tmp_path,
    monkeypatch,
):
    runtime = _runtime(tmp_path)

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated mirror failure")

    monkeypatch.setattr(
        "app.services.staged_attachments.mirror_existing_audit_event",
        fail_mirror,
    )
    with pytest.raises(StagedAttachmentAuditMirrorFailed):
        stage_attachment(runtime, CASE_ID, "recoverable.log", BytesIO(b"recover me"))

    listed = list_staged_attachments(runtime, CASE_ID)
    assert len(listed) == 1
    assert runtime.abs_from_rel(listed[0].staged_rel_path).read_bytes() == b"recover me"
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        record = session.get(StagedAttachmentRecord, listed[0].attachment_id)
        assert record is not None and record.status == "staged"


def test_list_staged_attachments_is_case_bound_and_limited(tmp_path):
    runtime = _runtime(tmp_path)
    other = create_case_workspace(
        runtime,
        "CASE-20260723-STAGED-OTHER",
        "Other",
        "Other Lab",
    )
    first = stage_attachment(runtime, CASE_ID, "first.log", BytesIO(b"first"))
    second = stage_attachment(runtime, CASE_ID, "second.log", BytesIO(b"second"))
    stage_attachment(runtime, other.case_id, "other.log", BytesIO(b"other"))

    listed = list_staged_attachments(runtime, CASE_ID, limit=1)

    assert len(listed) == 1
    assert listed[0].attachment_id in {first.attachment_id, second.attachment_id}
    assert listed[0].case_id == CASE_ID


def test_standard_case_import_lock_allocates_distinct_evidence_ids_concurrently(
    tmp_path,
):
    runtime = _runtime(tmp_path)
    sources = []
    for index in range(2):
        source = tmp_path / f"concurrent-{index}.log"
        source.write_text(f"concurrent import {index}\n", encoding="utf-8")
        sources.append(source)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda path: import_evidence_path(
                    runtime,
                    CASE_ID,
                    path,
                    "generic_log",
                ),
                sources,
            )
        )

    assert len({item.evidence_id for item in results}) == 2
    assert len(list_evidence(runtime, CASE_ID)) == 2


def test_attachment_api_stage_then_list_without_creating_evidence(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = _api_runtime(tmp_path)
    client = TestClient(app)

    response = client.post(
        "/api/agent/attachments",
        data={"case_id": CASE_ID},
        files={"file": ("operator-firewall.log", b"api staged payload\n")},
    )
    listed = client.get(
        "/api/agent/attachments",
        params={"case_id": CASE_ID, "limit": 10},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["attachment_id"].startswith("ATT-")
    assert payload["status"] == "staged"
    assert listed.status_code == 200
    assert [item["attachment_id"] for item in listed.json()["attachments"]] == [
        payload["attachment_id"]
    ]
    assert list_evidence(runtime, CASE_ID) == []


@pytest.mark.parametrize(
    ("payload", "expected_status"),
    [
        (b"", 400),
        (b"x" * 12, 413),
    ],
)
def test_attachment_api_rejects_empty_or_oversized(
    tmp_path,
    monkeypatch,
    payload,
    expected_status,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = _api_runtime(tmp_path)
    if payload:
        monkeypatch.setattr("app.services.staged_attachments.MAX_UPLOAD_BYTES", 8)

    response = TestClient(app).post(
        "/api/agent/attachments",
        data={"case_id": CASE_ID},
        files={"file": ("invalid.log", payload)},
    )

    assert response.status_code == expected_status
    assert list_staged_attachments(runtime, CASE_ID) == []


def test_attachment_api_mirror_failure_returns_500_but_get_recovers_record(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    _api_runtime(tmp_path)

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated mirror failure")

    monkeypatch.setattr(
        "app.services.staged_attachments.mirror_existing_audit_event",
        fail_mirror,
    )
    client = TestClient(app)
    response = client.post(
        "/api/agent/attachments",
        data={"case_id": CASE_ID},
        files={"file": ("recoverable.log", b"recoverable api stage\n")},
    )
    listed = client.get(
        "/api/agent/attachments",
        params={"case_id": CASE_ID},
    )

    assert response.status_code == 500
    assert listed.status_code == 200
    assert len(listed.json()["attachments"]) == 1
    assert listed.json()["attachments"][0]["status"] == "staged"


def test_stage_attachment_bounds_original_display_filename(tmp_path):
    runtime = _runtime(tmp_path)
    result = stage_attachment(
        runtime,
        CASE_ID,
        r"C:\operator\\" + ("a" * 500) + ".log",
        BytesIO(b"bounded filename\n"),
    )

    assert len(result.original_filename) <= 255
    assert "\\" not in result.original_filename
