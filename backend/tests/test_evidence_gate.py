from hashlib import sha256
import json

import pytest
from sqlmodel import Session

from app.core.paths import RuntimePaths
from app.db.models import CommandRecord, EvidenceRecord
from app.db.session import create_sqlite_engine
from app.domain.investigation_runs import (
    Claim,
    ClaimClassification,
    EvidenceGateStatus,
    ToolCallStatus,
    ToolOutcome,
)
from app.services.cases import create_case_workspace
from app.services.evidence_gate import EvidenceGate


CASE_ID = "CASE-20260713-GATE"
OTHER_CASE_ID = "CASE-20260713-GATE-OTHER"


@pytest.fixture
def case_runtime(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Gate case", "Customer")
    create_case_workspace(runtime, OTHER_CASE_ID, "Other gate case", "Customer")
    _add_evidence(runtime, CASE_ID, "EV-VALID", b"valid evidence")
    _add_evidence(runtime, OTHER_CASE_ID, "EV-CROSS-CASE", b"other evidence")
    return runtime


def test_gate_accepts_confirmed_claim_with_current_case_evidence(case_runtime):
    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, ["EV-VALID"]),
    )

    assert result.status is EvidenceGateStatus.PASSED
    assert result.outcome.claims[0].classification is ClaimClassification.CONFIRMED
    assert result.evidence_refs == ["EV-VALID"]
    assert result.warnings == []


@pytest.mark.parametrize(
    ("evidence_id", "warning"),
    [
        ("EV-FAKE", "evidence_gate.evidence_not_found"),
        ("EV-CROSS-CASE", "evidence_gate.cross_case_evidence"),
    ],
)
def test_gate_rejects_fake_or_cross_case_evidence(case_runtime, evidence_id, warning):
    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, [evidence_id]),
    )

    assert result.status is EvidenceGateStatus.REJECTED
    assert not [
        claim
        for claim in result.outcome.claims
        if claim.classification is ClaimClassification.CONFIRMED
    ]
    assert result.outcome.claims[0].classification is ClaimClassification.HYPOTHESIS
    assert warning in result.warnings


@pytest.mark.parametrize(
    ("mutation", "warning"),
    [
        ({"source_type": ""}, "evidence_gate.metadata_incomplete"),
        ({"sha256": ""}, "evidence_gate.metadata_incomplete"),
        ({"sha256": "not-a-sha256"}, "evidence_gate.metadata_incomplete"),
        ({"size": -1}, "evidence_gate.metadata_incomplete"),
        ({"stored_rel_path": "../outside.log"}, "evidence_gate.path_unrecoverable"),
        ({"stored_rel_path": "missing/file.log"}, "evidence_gate.path_unrecoverable"),
        ({"sha256": "0" * 64}, "evidence_gate.sha256_mismatch"),
        ({"size": 9999}, "evidence_gate.size_mismatch"),
    ],
)
def test_gate_downgrades_current_case_incomplete_or_unrecoverable_evidence(
    case_runtime,
    mutation,
    warning,
):
    _mutate_evidence(case_runtime, "EV-VALID", mutation)

    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, ["EV-VALID"]),
    )

    assert result.status is EvidenceGateStatus.DOWNGRADED
    assert result.outcome.claims[0].classification is ClaimClassification.HYPOTHESIS
    assert warning in result.warnings


def test_gate_is_not_applicable_without_confirmed_claims_and_preserves_default_advisory(case_runtime):
    empty = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        ToolOutcome(status=ToolCallStatus.COMPLETED, summary="No claims"),
    )
    advisory_claim = Claim(
        claim_id="CL-ADVISORY",
        text="LLM advisory by default",
        evidence_ids=["EV-VALID"],
        source_tool_call_id="AGTC-1",
    )
    advisory = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Advisory",
            claims=[advisory_claim],
        ),
    )

    assert empty.status is EvidenceGateStatus.NOT_APPLICABLE
    assert advisory.status is EvidenceGateStatus.NOT_APPLICABLE
    assert advisory.outcome.claims[0].classification is ClaimClassification.ADVISORY


def test_no_claim_gate_filters_invalid_top_level_refs_but_remains_not_applicable(case_runtime):
    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            evidence_refs=["EV-VALID", "EV-FAKE"],
        ),
    )

    assert result.status is EvidenceGateStatus.NOT_APPLICABLE
    assert result.outcome.evidence_refs == ["EV-VALID"]
    assert result.evidence_refs == ["EV-VALID"]
    assert "evidence_gate.evidence_not_found" in result.warnings


def test_advisory_source_call_mismatch_remains_not_applicable(case_runtime):
    outcome = ToolOutcome(
        status=ToolCallStatus.COMPLETED,
        claims=[
            Claim(
                claim_id="CL-ADVISORY-MISMATCH",
                text="Advisory from another call",
                evidence_ids=["EV-FAKE"],
                source_tool_call_id="AGTC-OTHER",
            )
        ],
    )

    result = EvidenceGate(case_runtime).evaluate(CASE_ID, "AGTC-1", outcome)

    assert result.status is EvidenceGateStatus.NOT_APPLICABLE
    assert result.outcome.claims[0].classification is ClaimClassification.ADVISORY
    assert "evidence_gate.source_tool_call_mismatch" not in result.warnings


def test_gate_returns_deterministic_ordered_refs_and_warning_codes(case_runtime):
    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Mixed refs",
            evidence_refs=["EV-VALID", "EV-FAKE"],
            claims=[
                Claim(
                    claim_id="CL-2",
                    text="Second",
                    classification=ClaimClassification.CONFIRMED,
                    evidence_ids=["EV-FAKE", "EV-VALID"],
                    source_tool_call_id="AGTC-1",
                )
            ],
        ),
    )

    assert result.evidence_refs == ["EV-VALID"]
    assert result.outcome.evidence_refs == ["EV-VALID"]
    assert result.outcome.claims[0].evidence_ids == ["EV-FAKE", "EV-VALID"]
    assert result.warnings == sorted(set(result.warnings))


def test_rejected_gate_only_downgrades_invalid_claim_and_preserves_valid_confirmed(case_runtime):
    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            claims=[
                Claim(
                    claim_id="CL-VALID",
                    text="Valid claim",
                    classification=ClaimClassification.CONFIRMED,
                    evidence_ids=["EV-VALID"],
                    source_tool_call_id="AGTC-1",
                ),
                Claim(
                    claim_id="CL-FAKE",
                    text="Fake claim",
                    classification=ClaimClassification.CONFIRMED,
                    evidence_ids=["EV-FAKE"],
                    source_tool_call_id="AGTC-1",
                ),
            ],
        ),
    )

    assert result.status is EvidenceGateStatus.REJECTED
    by_id = {claim.claim_id: claim for claim in result.outcome.claims}
    assert by_id["CL-VALID"].classification is ClaimClassification.CONFIRMED
    assert by_id["CL-FAKE"].classification is ClaimClassification.HYPOTHESIS


@pytest.mark.parametrize(
    ("evidence_id", "warning"),
    [
        ("EV-FAKE", "evidence_gate.evidence_not_found"),
        ("EV-CROSS-CASE", "evidence_gate.cross_case_evidence"),
    ],
)
def test_gate_validates_standalone_outcome_evidence_refs(case_runtime, evidence_id, warning):
    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            evidence_refs=[evidence_id],
            claims=_outcome_with_claim(
                ClaimClassification.CONFIRMED,
                ["EV-VALID"],
            ).claims,
        ),
    )

    assert result.status is EvidenceGateStatus.REJECTED
    assert result.outcome.claims[0].classification is ClaimClassification.CONFIRMED
    assert warning in result.warnings
    assert evidence_id not in result.outcome.evidence_refs
    assert evidence_id not in result.evidence_refs
    assert result.evidence_refs == ["EV-VALID"]


def test_gate_detects_same_size_evidence_tampering(case_runtime):
    path = case_runtime.case_dir(CASE_ID) / "evidence" / "raw" / "EV-VALID.log"
    original_size = path.stat().st_size
    path.write_bytes(b"x" * original_size)

    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, ["EV-VALID"]),
    )

    assert result.status is EvidenceGateStatus.DOWNGRADED
    assert result.outcome.claims[0].classification is ClaimClassification.HYPOTHESIS
    assert "evidence_gate.sha256_mismatch" in result.warnings


def test_gate_validates_command_output_with_composite_sha_semantics(case_runtime):
    evidence_id = _add_command_output_evidence(case_runtime)

    passed = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, [evidence_id]),
    )
    assert passed.status is EvidenceGateStatus.PASSED

    stdout_path = case_runtime.case_dir(CASE_ID) / "evidence" / "commands" / "CMD-GATE.stdout.txt"
    stdout_path.write_bytes(b"X" * stdout_path.stat().st_size)
    tampered = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, [evidence_id]),
    )
    assert tampered.status is EvidenceGateStatus.DOWNGRADED
    assert "evidence_gate.sha256_mismatch" in tampered.warnings


def test_gate_downgrades_hash_consistent_command_payload_with_wrong_identity(case_runtime):
    evidence_id = _add_command_output_evidence(case_runtime)
    _rewrite_command_evidence_identity(case_runtime, evidence_id, case_id=OTHER_CASE_ID)

    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, [evidence_id]),
    )

    assert result.status is EvidenceGateStatus.DOWNGRADED
    assert result.outcome.claims[0].classification is ClaimClassification.HYPOTHESIS
    assert "evidence_gate.command_identity_mismatch" in result.warnings


def test_gate_downgrades_command_evidence_with_missing_relation(case_runtime):
    evidence_id = _add_command_output_evidence(case_runtime)
    with Session(create_sqlite_engine(case_runtime.case_dir(CASE_ID) / "case.db")) as session:
        evidence = session.get(EvidenceRecord, evidence_id)
        evidence.related_command_id = None
        session.add(evidence)
        session.commit()

    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, [evidence_id]),
    )

    assert result.status is EvidenceGateStatus.DOWNGRADED
    assert "evidence_gate.command_identity_mismatch" in result.warnings


def test_gate_downgrades_command_evidence_with_missing_command_record(case_runtime):
    evidence_id = _add_command_output_evidence(case_runtime)
    with Session(create_sqlite_engine(case_runtime.case_dir(CASE_ID) / "case.db")) as session:
        command = session.get(CommandRecord, "CMD-GATE")
        session.delete(command)
        session.commit()

    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, [evidence_id]),
    )

    assert result.status is EvidenceGateStatus.DOWNGRADED
    assert "evidence_gate.command_identity_mismatch" in result.warnings


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("case_id", OTHER_CASE_ID),
        ("evidence_id", "EV-WRONG"),
        ("evidence_rel_path", f"cases/{CASE_ID}/evidence/commands/wrong.json"),
        ("command_id", "CMD-WRONG"),
    ],
)
def test_gate_downgrades_hash_consistent_command_payload_identity_field_mismatch(
    case_runtime,
    field,
    value,
):
    evidence_id = _add_command_output_evidence(case_runtime)
    _rewrite_command_evidence_identity(case_runtime, evidence_id, **{field: value})

    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, [evidence_id]),
    )

    assert result.status is EvidenceGateStatus.DOWNGRADED
    assert "evidence_gate.command_identity_mismatch" in result.warnings


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("case_id", OTHER_CASE_ID),
        ("evidence_id", "EV-WRONG"),
        ("evidence_rel_path", f"cases/{CASE_ID}/evidence/commands/wrong.json"),
        ("output_sha256", "0" * 64),
    ],
)
def test_gate_downgrades_command_record_identity_field_mismatch(
    case_runtime,
    field,
    value,
):
    evidence_id = _add_command_output_evidence(case_runtime)
    with Session(create_sqlite_engine(case_runtime.case_dir(CASE_ID) / "case.db")) as session:
        command = session.get(CommandRecord, "CMD-GATE")
        setattr(command, field, value)
        session.add(command)
        session.commit()

    result = EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, [evidence_id]),
    )

    assert result.status is EvidenceGateStatus.DOWNGRADED
    assert "evidence_gate.command_identity_mismatch" in result.warnings


def test_gate_caches_repeated_fake_ref_cross_case_lookup(case_runtime, monkeypatch):
    gate = EvidenceGate(case_runtime)
    calls = 0
    original = gate._exists_in_other_case

    def counting_lookup(case_id, evidence_id):
        nonlocal calls
        calls += 1
        return original(case_id, evidence_id)

    monkeypatch.setattr(gate, "_exists_in_other_case", counting_lookup)
    result = gate.evaluate(
        CASE_ID,
        "AGTC-1",
        ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            evidence_refs=["EV-FAKE"],
            claims=[
                Claim(
                    claim_id="CL-FAKE-1",
                    text="First fake",
                    classification=ClaimClassification.CONFIRMED,
                    evidence_ids=["EV-FAKE"],
                    source_tool_call_id="AGTC-1",
                ),
                Claim(
                    claim_id="CL-FAKE-2",
                    text="Second fake",
                    classification=ClaimClassification.CONFIRMED,
                    evidence_ids=["EV-FAKE"],
                    source_tool_call_id="AGTC-1",
                ),
            ],
        ),
    )

    assert result.status is EvidenceGateStatus.REJECTED
    assert calls == 1


def test_gate_rejects_claim_from_different_tool_call(case_runtime):
    outcome = ToolOutcome(
        status=ToolCallStatus.COMPLETED,
        claims=[
            Claim(
                claim_id="CL-WRONG-CALL",
                text="Wrong source call",
                classification=ClaimClassification.CONFIRMED,
                evidence_ids=["EV-VALID"],
                source_tool_call_id="AGTC-OTHER",
            )
        ],
    )

    result = EvidenceGate(case_runtime).evaluate(CASE_ID, "AGTC-1", outcome)

    assert result.status is EvidenceGateStatus.REJECTED
    assert result.outcome.claims[0].classification is ClaimClassification.HYPOTHESIS
    assert "evidence_gate.source_tool_call_mismatch" in result.warnings


def test_gate_has_no_database_file_or_audit_side_effect(case_runtime):
    before = _case_fingerprint(case_runtime)

    EvidenceGate(case_runtime).evaluate(
        CASE_ID,
        "AGTC-1",
        _outcome_with_claim(ClaimClassification.CONFIRMED, ["EV-VALID"]),
    )

    assert _case_fingerprint(case_runtime) == before


def _outcome_with_claim(classification, evidence_ids):
    return ToolOutcome(
        status=ToolCallStatus.COMPLETED,
        summary="Gate outcome",
        claims=[
            Claim(
                claim_id="CL-1",
                text="Claim requiring Evidence",
                classification=classification,
                evidence_ids=evidence_ids,
                source_tool_call_id="AGTC-1",
            )
        ],
    )


def _add_evidence(runtime, case_id, evidence_id, content):
    path = runtime.case_dir(case_id) / "evidence" / "raw" / f"{evidence_id}.log"
    path.write_bytes(content)
    with Session(create_sqlite_engine(runtime.case_dir(case_id) / "case.db")) as session:
        session.add(
            EvidenceRecord(
                evidence_id=evidence_id,
                case_id=case_id,
                source_type="firewall_log",
                original_filename=path.name,
                stored_abs_path=str(path),
                stored_rel_path=runtime.rel_to_home(path).as_posix(),
                sha256=sha256(content).hexdigest(),
                size=len(content),
            )
        )
        session.commit()


def _mutate_evidence(runtime, evidence_id, mutation):
    with Session(create_sqlite_engine(runtime.case_dir(CASE_ID) / "case.db")) as session:
        evidence = session.get(EvidenceRecord, evidence_id)
        for key, value in mutation.items():
            setattr(evidence, key, value)
        session.add(evidence)
        session.commit()


def _add_command_output_evidence(runtime):
    case_dir = runtime.case_dir(CASE_ID)
    stdout_path = case_dir / "evidence" / "commands" / "CMD-GATE.stdout.txt"
    stderr_path = case_dir / "evidence" / "commands" / "CMD-GATE.stderr.txt"
    evidence_path = case_dir / "evidence" / "commands" / "CMD-GATE.evidence.json"
    stdout_path.write_bytes(b"stdout-content")
    stderr_path.write_bytes(b"stderr-content")
    payload = {
        "command_id": "CMD-GATE",
        "case_id": CASE_ID,
        "stdout_rel_path": runtime.rel_to_home(stdout_path).as_posix(),
        "stderr_rel_path": runtime.rel_to_home(stderr_path).as_posix(),
        "evidence_rel_path": runtime.rel_to_home(evidence_path).as_posix(),
        "exit_code": 0,
        "evidence_id": "EV-COMMAND-GATE",
    }
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    composite_sha = sha256(stdout_path.read_bytes() + stderr_path.read_bytes() + canonical).hexdigest()
    evidence_path.write_text(
        json.dumps({**payload, "output_sha256": composite_sha}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with Session(create_sqlite_engine(case_dir / "case.db")) as session:
        session.add(
            CommandRecord(
                command_id="CMD-GATE",
                case_id=CASE_ID,
                command_text="Write command evidence",
                evidence_rel_path=runtime.rel_to_home(evidence_path).as_posix(),
                output_sha256=composite_sha,
                evidence_id="EV-COMMAND-GATE",
            )
        )
        session.add(
            EvidenceRecord(
                evidence_id="EV-COMMAND-GATE",
                case_id=CASE_ID,
                source_type="command_output",
                original_filename=evidence_path.name,
                stored_abs_path=str(evidence_path),
                stored_rel_path=runtime.rel_to_home(evidence_path).as_posix(),
                sha256=composite_sha,
                size=evidence_path.stat().st_size,
                related_command_id="CMD-GATE",
            )
        )
        session.commit()
    return "EV-COMMAND-GATE"


def _rewrite_command_evidence_identity(runtime, record_evidence_id, **updates):
    case_dir = runtime.case_dir(CASE_ID)
    evidence_path = case_dir / "evidence" / "commands" / "CMD-GATE.evidence.json"
    stdout_path = case_dir / "evidence" / "commands" / "CMD-GATE.stdout.txt"
    stderr_path = case_dir / "evidence" / "commands" / "CMD-GATE.stderr.txt"
    payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    payload.pop("output_sha256", None)
    payload.update(updates)
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    composite_sha = sha256(stdout_path.read_bytes() + stderr_path.read_bytes() + canonical).hexdigest()
    evidence_path.write_text(
        json.dumps({**payload, "output_sha256": composite_sha}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with Session(create_sqlite_engine(case_dir / "case.db")) as session:
        evidence = session.get(EvidenceRecord, record_evidence_id)
        evidence.sha256 = composite_sha
        evidence.size = evidence_path.stat().st_size
        session.add(evidence)
        session.commit()


def _case_fingerprint(runtime):
    case_dir = runtime.case_dir(CASE_ID)
    return {
        path.relative_to(case_dir).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in sorted(case_dir.rglob("*"))
        if path.is_file()
    }
