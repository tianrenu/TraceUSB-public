from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord, StagedAttachmentRecord
from app.db.session import create_session
from app.services.cases import create_case_workspace, safe_case_dir
from app.services.runtime_turn_materials import (
    MAX_RUNTIME_TURN_MATERIALS,
    RUNTIME_TURN_MATERIALS_SCHEMA_VERSION,
    render_runtime_turn_material_input,
    resolve_runtime_turn_material_context,
    runtime_turn_material_metadata,
)
from app.services.staged_attachments import stage_attachment


CASE_ID = "CASE-20260823-TURN-MATERIALS"
OTHER_CASE_ID = "CASE-20260823-TURN-MATERIALS-OTHER"


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Turn Materials", "Synthetic")
    create_case_workspace(runtime, OTHER_CASE_ID, "Other", "Synthetic")
    return runtime


def _seed_evidence(
    runtime: RuntimePaths,
    *,
    case_id: str,
    evidence_id: str,
) -> None:
    case_dir = safe_case_dir(runtime, case_id)
    with create_session(case_dir / "case.db") as session:
        session.add(
            EvidenceRecord(
                evidence_id=evidence_id,
                case_id=case_id,
                source_type="generic_log",
                original_filename="bundle-entry.log",
                stored_abs_path=str(case_dir / "evidence" / "bundle-entry.log"),
                stored_rel_path=(
                    f"cases/{case_id}/evidence/bundle-entry.log"
                ),
                sha256="b" * 64,
                size=32,
                parser_status="completed",
            )
        )
        session.commit()


def test_resolves_current_case_attachment_and_evidence_into_bounded_metadata(
    tmp_path: Path,
):
    runtime = _runtime(tmp_path)
    attachment = stage_attachment(
        runtime,
        CASE_ID,
        "selected.log",
        BytesIO(b"synthetic material"),
    )
    evidence_id = "EV-20260823-0001"
    _seed_evidence(runtime, case_id=CASE_ID, evidence_id=evidence_id)

    context = resolve_runtime_turn_material_context(
        runtime,
        case_id=CASE_ID,
        requested_materials=[
            {"kind": "attachment", "id": attachment.attachment_id},
            {"kind": "evidence", "id": evidence_id},
        ],
    )
    bootstrap = context.bootstrap_refs()
    metadata = runtime_turn_material_metadata(bootstrap)
    rendered = render_runtime_turn_material_input(
        "分析本次材料",
        bootstrap_refs=bootstrap,
    )

    assert context.count == 2
    assert bootstrap["turn_materials_schema_version"] == (
        RUNTIME_TURN_MATERIALS_SCHEMA_VERSION
    )
    assert metadata == {
        "schema_version": RUNTIME_TURN_MATERIALS_SCHEMA_VERSION,
        "count": 2,
        "refs": [
            {"kind": "attachment", "id": attachment.attachment_id},
            {"kind": "evidence", "id": evidence_id},
        ],
        "sha256": bootstrap["turn_materials_sha256"],
        "advisory": True,
        "confirmed_fact": False,
    }
    assert "server_resolved_current_case_material_refs" in rendered
    assert attachment.attachment_id in rendered
    assert evidence_id in rendered
    assert "selected.log" not in rendered
    assert "stored_abs_path" not in rendered
    assert rendered.endswith("分析本次材料")


def test_empty_material_context_adds_no_bootstrap_or_prompt_wrapper(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)

    context = resolve_runtime_turn_material_context(
        runtime,
        case_id=CASE_ID,
        requested_materials=None,
    )

    assert context.count == 0
    assert context.bootstrap_refs() == {}
    assert runtime_turn_material_metadata({}) is None
    assert (
        render_runtime_turn_material_input("继续调查", bootstrap_refs={})
        == "继续调查"
    )


def test_rejects_cross_case_missing_and_unavailable_material_authority(
    tmp_path: Path,
):
    runtime = _runtime(tmp_path)
    other_attachment = stage_attachment(
        runtime,
        OTHER_CASE_ID,
        "other.log",
        BytesIO(b"other case"),
    )
    unavailable = stage_attachment(
        runtime,
        CASE_ID,
        "invalid.log",
        BytesIO(b"invalid material"),
    )
    with create_session(safe_case_dir(runtime, CASE_ID) / "case.db") as session:
        record = session.get(StagedAttachmentRecord, unavailable.attachment_id)
        assert record is not None
        record.status = "invalid"
        session.add(record)
        session.commit()

    rejected = [
        {"kind": "attachment", "id": other_attachment.attachment_id},
        {"kind": "attachment", "id": "ATT-" + "F" * 32},
        {"kind": "attachment", "id": unavailable.attachment_id},
        {"kind": "evidence", "id": "EV-MISSING"},
    ]
    for material in rejected:
        with pytest.raises(ValueError, match="current-Case authority"):
            resolve_runtime_turn_material_context(
                runtime,
                case_id=CASE_ID,
                requested_materials=[material],
            )


def test_rejects_forged_duplicate_oversized_and_tampered_metadata(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    attachment_id = "ATT-" + "A" * 32
    invalid_requests = [
        [{"kind": "attachment", "id": attachment_id, "path": "C:/raw"}],
        [{"kind": "attachment", "id": "ATT-invalid"}],
        [{"kind": "host_path", "id": attachment_id}],
        [
            {"kind": "attachment", "id": attachment_id},
            {"kind": "attachment", "id": attachment_id},
        ],
        [
            {"kind": "attachment", "id": f"ATT-{index:032X}"}
            for index in range(MAX_RUNTIME_TURN_MATERIALS + 1)
        ],
    ]
    for requested in invalid_requests:
        with pytest.raises(ValueError):
            resolve_runtime_turn_material_context(
                runtime,
                case_id=CASE_ID,
                requested_materials=requested,
            )

    bootstrap = {
        "turn_materials_schema_version": RUNTIME_TURN_MATERIALS_SCHEMA_VERSION,
        "turn_materials_count": 1,
        "turn_material_refs": [
            {"kind": "attachment", "id": attachment_id}
        ],
        "turn_materials_sha256": "0" * 64,
    }
    with pytest.raises(ValueError, match="metadata is invalid"):
        runtime_turn_material_metadata(bootstrap)
