from datetime import datetime, timezone
from typing import get_args

import pytest
from pydantic import ValidationError

from app.application.ports import RecoveryDecision, RunStorePort
from app.domain.investigation_runs import (
    RUN_TRANSITIONS,
    STEP_TRANSITIONS,
    TOOL_CALL_TRANSITIONS,
    ArtifactRef,
    CaseSnapshot,
    Claim,
    ClaimClassification,
    CreateRun,
    EvidenceGateStatus,
    GateResult,
    InvalidTransition,
    InvestigationRun,
    PlanDraft,
    PlanStepDraft,
    PlannerMode,
    RunStatus,
    SideEffects,
    StepStatus,
    ToolCallStatus,
    ToolCall,
    ToolCategory,
    ToolOutcome,
    canonical_json,
    make_idempotency_key,
    sanitize_bounded,
    terminal_call_status,
    transition_run,
    transition_step,
    transition_tool_call,
)


def plan_step(index: int) -> PlanStepDraft:
    return PlanStepDraft(
        client_step_key=f"step-{index}",
        title=f"Step {index}",
        tool_name="case_status_read",
        tool_version="1.0.0",
        arguments={"index": index},
        depends_on=[] if index == 0 else [f"step-{index - 1}"],
    )


def test_run_transition_map_accepts_every_declared_transition_and_rejects_all_others():
    expected = {
        RunStatus.CREATED: frozenset({RunStatus.PLANNING, RunStatus.CANCELLED}),
        RunStatus.PLANNING: frozenset(
            {RunStatus.RUNNING, RunStatus.PLANNING_FAILED, RunStatus.CANCELLED}
        ),
        RunStatus.RUNNING: frozenset(
            {
                RunStatus.WAITING_INPUT,
                RunStatus.INTERRUPTED,
                RunStatus.COMPLETED,
                RunStatus.MAX_STEPS_REACHED,
                RunStatus.FAILED,
                RunStatus.CANCELLED,
            }
        ),
        RunStatus.WAITING_INPUT: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
        RunStatus.INTERRUPTED: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
    }
    assert RUN_TRANSITIONS == expected
    for current in RunStatus:
        for target in RunStatus:
            if target in expected.get(current, frozenset()):
                assert transition_run(current, target) is target
            else:
                with pytest.raises(InvalidTransition):
                    transition_run(current, target)


def test_run_transition_rejects_resumed_as_durable_status():
    assert transition_run(RunStatus.WAITING_INPUT, RunStatus.RUNNING) is RunStatus.RUNNING
    with pytest.raises(InvalidTransition):
        transition_run(RunStatus.WAITING_INPUT, "resumed")


def test_step_transition_map_enforces_resume_and_reconciliation_policy():
    expected = {
        StepStatus.PLANNED: frozenset({StepStatus.READY, StepStatus.CANCELLED}),
        StepStatus.READY: frozenset({StepStatus.RUNNING, StepStatus.CANCELLED}),
        StepStatus.RUNNING: frozenset(
            {
                StepStatus.COMPLETED,
                StepStatus.BLOCKED,
                StepStatus.FAILED,
                StepStatus.CANCELLED,
                StepStatus.OUTCOME_UNKNOWN,
            }
        ),
        StepStatus.BLOCKED: frozenset({StepStatus.READY, StepStatus.CANCELLED}),
        StepStatus.OUTCOME_UNKNOWN: frozenset({StepStatus.READY, StepStatus.COMPLETED, StepStatus.FAILED}),
    }
    assert STEP_TRANSITIONS == expected
    policy_gated = {
        (StepStatus.BLOCKED, StepStatus.READY),
        (StepStatus.OUTCOME_UNKNOWN, StepStatus.READY),
        (StepStatus.OUTCOME_UNKNOWN, StepStatus.COMPLETED),
        (StepStatus.OUTCOME_UNKNOWN, StepStatus.FAILED),
    }
    for current in StepStatus:
        for target in StepStatus:
            declared = target in expected.get(current, frozenset())
            if declared and (current, target) not in policy_gated:
                assert transition_step(current, target) is target
                assert transition_step(current, target, via_reconciliation=True) is target
            elif declared:
                with pytest.raises(InvalidTransition):
                    transition_step(current, target)
                assert transition_step(current, target, via_reconciliation=True) is target
            else:
                with pytest.raises(InvalidTransition):
                    transition_step(current, target)
                with pytest.raises(InvalidTransition):
                    transition_step(current, target, via_reconciliation=True)


def test_outcome_unknown_reconciliation_has_only_three_resolutions():
    assert transition_step(StepStatus.OUTCOME_UNKNOWN, StepStatus.COMPLETED, via_reconciliation=True) is StepStatus.COMPLETED
    assert transition_step(StepStatus.OUTCOME_UNKNOWN, StepStatus.READY, via_reconciliation=True) is StepStatus.READY
    assert transition_step(StepStatus.OUTCOME_UNKNOWN, StepStatus.FAILED, via_reconciliation=True) is StepStatus.FAILED
    for target in set(StepStatus) - {StepStatus.COMPLETED, StepStatus.READY, StepStatus.FAILED}:
        with pytest.raises(InvalidTransition):
            transition_step(StepStatus.OUTCOME_UNKNOWN, target, via_reconciliation=True)


@pytest.mark.parametrize("invalid_flag", ["false", "true", 0, 1, None])
def test_step_transition_rejects_non_boolean_reconciliation_flags(invalid_flag):
    with pytest.raises((TypeError, ValueError)):
        transition_step(StepStatus.BLOCKED, StepStatus.READY, via_reconciliation=invalid_flag)


def test_tool_call_transition_map_accepts_every_declared_transition_and_rejects_all_others():
    expected = {
        ToolCallStatus.PLANNED: frozenset(
            {ToolCallStatus.VALIDATED, ToolCallStatus.CANCELLED}
        ),
        ToolCallStatus.VALIDATED: frozenset(
            {ToolCallStatus.RUNNING, ToolCallStatus.CANCELLED}
        ),
        ToolCallStatus.RUNNING: frozenset(
            {
                ToolCallStatus.COMPLETED,
                ToolCallStatus.BLOCKED,
                ToolCallStatus.FAILED,
                ToolCallStatus.TIMED_OUT,
                ToolCallStatus.CANCELLED,
                ToolCallStatus.OUTCOME_UNKNOWN,
            }
        ),
        ToolCallStatus.BLOCKED: frozenset({ToolCallStatus.CANCELLED}),
    }
    assert TOOL_CALL_TRANSITIONS == expected
    for current in ToolCallStatus:
        for target in ToolCallStatus:
            if target in expected.get(current, frozenset()):
                assert transition_tool_call(current, target) is target
            else:
                with pytest.raises(InvalidTransition):
                    transition_tool_call(current, target)


def test_completed_tool_call_is_terminal():
    for target in ToolCallStatus:
        with pytest.raises(InvalidTransition):
            transition_tool_call(ToolCallStatus.COMPLETED, target)


def test_write_timeout_with_uncertain_result_becomes_outcome_unknown():
    assert terminal_call_status(ToolCategory.WRITE_ARTIFACT, timed_out=True, side_effect_absence_proven=False) is ToolCallStatus.OUTCOME_UNKNOWN
    assert terminal_call_status(ToolCategory.WRITE_CASE, timed_out=True, side_effect_absence_proven=False) is ToolCallStatus.OUTCOME_UNKNOWN
    assert terminal_call_status(ToolCategory.COMMAND, timed_out=True, side_effect_absence_proven=False) is ToolCallStatus.OUTCOME_UNKNOWN
    assert terminal_call_status(ToolCategory.READ, timed_out=True, side_effect_absence_proven=True) is ToolCallStatus.TIMED_OUT
    assert terminal_call_status(ToolCategory.READ, timed_out=True, side_effect_absence_proven=False) is ToolCallStatus.OUTCOME_UNKNOWN
    assert terminal_call_status(ToolCategory.READ, timed_out=False, side_effect_absence_proven=False) is ToolCallStatus.COMPLETED


@pytest.mark.parametrize("invalid_flag", ["false", "true", 0, 1, None])
def test_terminal_call_status_rejects_non_boolean_policy_flags(invalid_flag):
    with pytest.raises((TypeError, ValueError)):
        terminal_call_status(ToolCategory.READ, timed_out=invalid_flag, side_effect_absence_proven=False)
    with pytest.raises((TypeError, ValueError)):
        terminal_call_status(ToolCategory.READ, timed_out=False, side_effect_absence_proven=invalid_flag)


def test_idempotency_key_and_canonical_json_are_stable_for_reordered_keys():
    left = make_idempotency_key("CASE-1", "RUN-1", "STEP-1", "tool", "1.0.0", {"b": 2, "a": 1})
    right = make_idempotency_key("CASE-1", "RUN-1", "STEP-1", "tool", "1.0.0", {"a": 1, "b": 2})
    assert left == right
    assert len(left) == 64
    assert canonical_json({"中文": "值", "b": 2, "a": 1}) == '{"a":1,"b":2,"中文":"值"}'


@pytest.mark.parametrize("step_count", [1, 10])
def test_plan_accepts_one_to_ten_steps(step_count):
    draft = PlanDraft(goal_summary="x", steps=[plan_step(i) for i in range(step_count)], stop_reason="")
    assert len(draft.steps) == step_count


@pytest.mark.parametrize("step_count", [0, 11])
def test_plan_rejects_step_count_outside_one_to_ten(step_count):
    with pytest.raises(ValidationError):
        PlanDraft(goal_summary="x", steps=[plan_step(i) for i in range(step_count)], stop_reason="")


def test_create_run_requires_literal_ten_and_bounded_goal():
    request = CreateRun(case_id="CASE-1", goal="triage", planner_mode=PlannerMode.DETERMINISTIC_TEST)
    assert request.max_steps == 10
    with pytest.raises(ValidationError):
        CreateRun(case_id="CASE-1", goal="triage", planner_mode=PlannerMode.DETERMINISTIC_TEST, max_steps=9)
    with pytest.raises(ValidationError):
        CreateRun(case_id="CASE-1", goal="x" * 4001, planner_mode=PlannerMode.DETERMINISTIC_TEST)


@pytest.mark.parametrize("invalid_max_steps", [True, 10.0, "10"])
def test_run_models_require_strict_integer_literal_ten(invalid_max_steps):
    now = datetime.now(timezone.utc)
    with pytest.raises(ValidationError):
        CreateRun(
            case_id="CASE-1",
            goal="triage",
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
            max_steps=invalid_max_steps,
        )
    with pytest.raises(ValidationError):
        InvestigationRun(
            run_id="AGRUN-1",
            case_id="CASE-1",
            goal="triage",
            status=RunStatus.CREATED,
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
            max_steps=invalid_max_steps,
            created_at=now,
            updated_at=now,
        )


def test_evidence_and_audit_refs_are_ordered_unique():
    claim = Claim(
        claim_id="CL-1",
        text="confirmed",
        classification=ClaimClassification.CONFIRMED,
        evidence_ids=["EV-2", "EV-1", "EV-2", "EV-1"],
        source_tool_call_id="AGTC-1",
    )
    outcome = ToolOutcome(
        status=ToolCallStatus.COMPLETED,
        summary="done",
        claims=[claim],
        evidence_refs=["EV-2", "EV-1", "EV-2"],
        audit_refs=["AUD-2", "AUD-1", "AUD-2"],
        artifact_refs=[
            ArtifactRef(kind="report", rel_path="cases/CASE-1/reports/a.md", sha256="a" * 64),
            ArtifactRef(kind="report", rel_path="cases/CASE-1/reports/a.md", sha256="a" * 64),
        ],
        side_effects=SideEffects(writes_files=True),
    )
    assert claim.evidence_ids == ["EV-2", "EV-1"]
    assert outcome.evidence_refs == ["EV-2", "EV-1"]
    assert outcome.audit_refs == ["AUD-2", "AUD-1"]
    assert len(outcome.artifact_refs) == 1


def test_claim_without_explicit_classification_defaults_to_advisory():
    claim = Claim(claim_id="CL-DEFAULT", text="model observation", source_tool_call_id="AGTC-1")
    assert claim.classification is ClaimClassification.ADVISORY


def test_snapshot_schema_and_gate_result_match_downstream_contracts():
    snapshot = CaseSnapshot(
        case_id="CASE-1",
        schema_version="traceusb.case_snapshot.v1",
        case_db_schema_version=1,
    )
    outcome = ToolOutcome(status=ToolCallStatus.COMPLETED, summary="done")
    result = GateResult(status=EvidenceGateStatus.NOT_APPLICABLE, outcome=outcome)

    assert snapshot.schema_version == "traceusb.case_snapshot.v1"
    assert snapshot.case_db_schema_version == 1
    assert result.outcome is outcome


def test_side_effects_uses_writes_case_db_contract_name():
    effects = SideEffects(writes_case_db=True)
    assert effects.writes_case_db is True
    with pytest.raises(ValidationError):
        SideEffects(writes_db=True)


def test_sanitize_bounded_removes_key_name_and_values_and_caps_nested_data():
    secret = "super-private-value"
    value = {
        "MiniMax_API_KEY": secret,
        "message": f"MiniMax_API_KEY={secret};" + ("x" * 5000),
        "items": list(range(150)),
        "mapping": {f"k-{index}": index for index in range(150)},
    }
    sanitized = sanitize_bounded(value, secret_values=[secret])
    serialized = canonical_json(sanitized)
    assert "MiniMax_API_KEY" not in serialized
    assert secret not in serialized
    assert "[secret]" in serialized
    assert len(sanitized["items"]) == 100
    assert len(sanitized["mapping"]) == 100
    assert len(sanitized["message"]) <= 4000


def test_domain_models_are_frozen_and_forbid_extra_fields():
    request = CreateRun(case_id="CASE-1", goal="triage", planner_mode=PlannerMode.DETERMINISTIC_TEST)
    with pytest.raises(ValidationError):
        CreateRun(case_id="CASE-1", goal="triage", planner_mode=PlannerMode.DETERMINISTIC_TEST, unknown=True)
    with pytest.raises(ValidationError):
        request.goal = "changed"


def test_recovery_decision_and_port_surface_are_stable():
    assert set(get_args(RecoveryDecision)) == {"completed", "retry_safe", "failed", "unresolved"}
    for method in (
        "create_run",
        "save_plan",
        "claim_step",
        "complete_call",
        "fail_call",
        "block_call",
        "mark_call_outcome_unknown",
        "transition_run",
        "get_run",
        "reconcile_call",
        "recover_expired",
        "resume_blocked_step",
    ):
        assert hasattr(RunStorePort, method)


@pytest.mark.parametrize(
    "bad_refs",
    [None, "EV-1", ("EV-1",), ["EV-1", 2], ["E" * 257]],
)
def test_string_ref_lists_reject_scalar_non_list_non_string_and_oversized_items(bad_refs):
    with pytest.raises(ValidationError):
        Claim(
            claim_id="CL-STRICT",
            text="claim",
            source_tool_call_id="AGTC-1",
            evidence_ids=bad_refs,
        )


def test_snapshot_keeps_up_to_two_hundred_items_without_domain_truncation():
    evidence = [{"evidence_id": f"EV-{index}"} for index in range(150)]
    snapshot = CaseSnapshot(
        case_id="CASE-1",
        schema_version="traceusb.case_snapshot.v1",
        case_db_schema_version=1,
        evidence=evidence,
    )
    assert len(snapshot.evidence) == 150
    assert snapshot.evidence == evidence


@pytest.mark.parametrize(
    "arguments",
    [
        {"too_long": "x" * 4001},
        {"too_many": list(range(101))},
        {"not_json": b"bytes"},
        {"bad_key": {1: "collision"}},
        {"too_deep": {"a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": {"i": 1}}}}}}}}}},
    ],
)
def test_nested_arguments_reject_unbounded_or_non_json_values(arguments):
    with pytest.raises(ValidationError):
        PlanStepDraft(
            client_step_key="step-1",
            title="strict",
            tool_name="case_status_read",
            tool_version="1.0.0",
            arguments=arguments,
        )


def test_domain_construction_does_not_sanitize_or_rewrite_arguments():
    arguments = {"MiniMax_API_KEY": "explicit-value", "ordered": [3, 2, 1]}
    step = PlanStepDraft(
        client_step_key="step-1",
        title="strict",
        tool_name="case_status_read",
        tool_version="1.0.0",
        arguments=arguments,
    )
    assert step.arguments == arguments


def test_case_db_schema_version_and_side_effect_flags_are_strict():
    with pytest.raises(ValidationError):
        CaseSnapshot(
            case_id="CASE-1",
            schema_version="traceusb.case_snapshot.v1",
            case_db_schema_version=True,
        )
    with pytest.raises(ValidationError):
        SideEffects(writes_case_db="false")


@pytest.mark.parametrize("value", [{1: "one"}, {"nested": {2: "two"}}])
def test_canonical_json_rejects_non_string_dictionary_keys(value):
    with pytest.raises((TypeError, ValueError)):
        canonical_json(value)


@pytest.mark.parametrize(
    "rel_path",
    [
        "/cases/CASE-1/report.md",
        "C:/TraceUSB/cases/CASE-1/report.md",
        "cases\\CASE-1\\report.md",
        "cases/CASE-1/../CASE-2/report.md",
        "../outside.md",
    ],
)
def test_artifact_ref_rejects_non_portable_relative_paths(rel_path):
    with pytest.raises(ValidationError):
        ArtifactRef(kind="report", rel_path=rel_path, sha256="a" * 64)


@pytest.mark.parametrize("input_sha256", ["", "a" * 63, "g" * 64, "A" * 65])
def test_tool_call_input_sha256_requires_exact_hex(input_sha256):
    now = datetime.now(timezone.utc)
    with pytest.raises(ValidationError):
        ToolCall(
            tool_call_id="AGTC-1",
            run_id="AGRUN-1",
            step_id="AGSTEP-1",
            case_id="CASE-1",
            attempt_no=1,
            tool_name="case_status_read",
            tool_version="1.0.0",
            category=ToolCategory.READ,
            status=ToolCallStatus.RUNNING,
            idempotency_key="key",
            input={},
            input_sha256=input_sha256,
            started_at=now,
        )


def test_domain_timestamp_examples_remain_timezone_aware():
    now = datetime.now(timezone.utc)
    run = InvestigationRun(
        run_id="AGRUN-1",
        case_id="CASE-1",
        goal="triage",
        status=RunStatus.CREATED,
        planner_mode=PlannerMode.DETERMINISTIC_TEST,
        created_at=now,
        updated_at=now,
    )
    assert run.created_at.tzinfo is not None
    with pytest.raises(ValidationError):
        InvestigationRun(
            run_id="AGRUN-2",
            case_id="CASE-1",
            goal="triage",
            status=RunStatus.CREATED,
            planner_mode=PlannerMode.DETERMINISTIC_TEST,
            created_at=datetime(2026, 7, 13),
            updated_at=now,
        )
