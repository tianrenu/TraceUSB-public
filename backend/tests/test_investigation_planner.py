import asyncio
import json
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    CaseSnapshot,
    PlanDraft,
    PlanStepDraft,
    PlannerMode,
)
from app.services.investigation_planner import (
    DeterministicPlanner,
    MiniMaxPlanner,
    PlanInvalid,
    PlannerUnavailable,
    PlanValidator,
)
from app.services.investigation_tools import InvestigationToolRegistry


CASE_ID = "CASE-20260714-PLAN"


@pytest.fixture()
def snapshot() -> CaseSnapshot:
    return CaseSnapshot(case_id=CASE_ID, case_db_schema_version=1)


@pytest.fixture()
def registry(tmp_path: Path) -> InvestigationToolRegistry:
    return InvestigationToolRegistry(RuntimePaths.from_home(tmp_path))


def _step(
    key: str,
    tool: str,
    *,
    arguments: dict | None = None,
    depends_on: list[str] | None = None,
    version: str = "1.0.0",
) -> PlanStepDraft:
    return PlanStepDraft(
        client_step_key=key,
        title=key,
        tool_name=tool,
        tool_version=version,
        arguments=arguments or {},
        depends_on=depends_on or [],
    )


def _valid_plan_json() -> str:
    return json.dumps(
        {
            "goal_summary": "分析当前案件",
            "steps": [
                {
                    "client_step_key": "s1",
                    "title": "读取案件状态",
                    "tool_name": "case_status_read",
                    "tool_version": "1.0.0",
                    "arguments": {},
                    "depends_on": [],
                }
            ],
            "stop_reason": "",
        },
        ensure_ascii=False,
    )


def test_minimax_valid_plan_is_typed_and_validated(snapshot: CaseSnapshot, registry: InvestigationToolRegistry):
    async def fake_create_message(_prompt: str) -> str:
        return f"```json\n{_valid_plan_json()}\n```"

    planner = MiniMaxPlanner(fake_create_message)
    draft = asyncio.run(planner.plan(snapshot, "分析当前案件", registry.manifest(), 10))
    validated = PlanValidator(registry).validate(snapshot.case_id, draft)

    assert planner.mode is PlannerMode.MINIMAX
    assert validated.steps[0].tool_name == "case_status_read"


def test_minimax_invalid_json_does_not_fallback(snapshot: CaseSnapshot, registry: InvestigationToolRegistry):
    async def fake_create_message(_prompt: str) -> str:
        return "not-json"

    with pytest.raises(PlanInvalid):
        asyncio.run(MiniMaxPlanner(fake_create_message).plan(snapshot, "分析", registry.manifest(), 10))


def test_minimax_transport_timeout_is_planner_unavailable(snapshot: CaseSnapshot, registry: InvestigationToolRegistry):
    async def fake_create_message(_prompt: str) -> str:
        raise TimeoutError("provider timeout details")

    with pytest.raises(PlannerUnavailable, match="MiniMax planner unavailable"):
        asyncio.run(MiniMaxPlanner(fake_create_message).plan(snapshot, "分析", registry.manifest(), 10))


def test_validator_rejects_unknown_tool_cycle_and_client_case_override(
    snapshot: CaseSnapshot,
    registry: InvestigationToolRegistry,
):
    validator = PlanValidator(registry)
    drafts = [
        PlanDraft(goal_summary="x", steps=[_step("s1", "unknown")]),
        PlanDraft(
            goal_summary="x",
            steps=[
                _step("s1", "case_status_read", depends_on=["s2"]),
                _step("s2", "notebook_summary", depends_on=["s1"]),
            ],
        ),
        PlanDraft(
            goal_summary="x",
            steps=[_step("s1", "case_status_read", arguments={"case_id": "other"})],
        ),
    ]

    for draft in drafts:
        with pytest.raises(PlanInvalid):
            validator.validate(snapshot.case_id, draft)


@pytest.mark.parametrize(
    "draft",
    [
        PlanDraft.model_construct(goal_summary="x", steps=[], stop_reason=""),
        PlanDraft.model_construct(
            goal_summary="x",
            steps=[_step(f"s{i}", "case_status_read") for i in range(11)],
            stop_reason="",
        ),
        PlanDraft(goal_summary="x", steps=[_step("s1", "case_status_read", version="9.9.9")]),
        PlanDraft(goal_summary="x", steps=[_step("s1", "evidence_search", arguments={"query": ""})]),
        PlanDraft(goal_summary="x", steps=[_step("s1", "case_status_read", depends_on=["missing"])]),
        PlanDraft(
            goal_summary="x",
            steps=[
                _step("s1", "case_status_read"),
                _step("s2", "notebook_summary"),
            ],
        ),
    ],
)
def test_validator_rejects_invalid_counts_version_arguments_dependencies_and_non_linear_plan(
    snapshot: CaseSnapshot,
    registry: InvestigationToolRegistry,
    draft: PlanDraft,
):
    with pytest.raises(PlanInvalid):
        PlanValidator(registry).validate(snapshot.case_id, draft)


def test_minimax_prompt_is_bounded_and_does_not_contain_key_name(
    snapshot: CaseSnapshot,
    registry: InvestigationToolRegistry,
    monkeypatch: pytest.MonkeyPatch,
):
    captured: list[str] = []
    secret_value = "minimax-secret-value-for-test"
    monkeypatch.setenv("MiniMax_API_KEY", secret_value)

    async def fake_create_message(prompt: str) -> str:
        captured.append(prompt)
        return _valid_plan_json()

    goal = f"分析 MiniMax_API_KEY={secret_value}" + ("x" * 8_000)
    asyncio.run(MiniMaxPlanner(fake_create_message).plan(snapshot, goal, registry.manifest(), 10))

    assert len(captured[0]) < 32_000
    assert "MiniMax_API_KEY" not in captured[0]
    assert secret_value not in captured[0]
    assert "[secret]" in captured[0]


def test_validator_rejects_secret_name_in_plan(snapshot: CaseSnapshot, registry: InvestigationToolRegistry):
    draft = PlanDraft(
        goal_summary="MiniMax_API_KEY must stay private",
        steps=[_step("s1", "case_status_read")],
    )

    with pytest.raises(PlanInvalid):
        PlanValidator(registry).validate(snapshot.case_id, draft)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("deterministic_no_key", PlannerMode.DETERMINISTIC_NO_KEY),
        ("deterministic_test", PlannerMode.DETERMINISTIC_TEST),
    ],
)
def test_deterministic_modes_are_explicit_and_plan_is_linear(
    snapshot: CaseSnapshot,
    registry: InvestigationToolRegistry,
    mode: str,
    expected: PlannerMode,
):
    planner = DeterministicPlanner(mode)
    draft = asyncio.run(planner.plan(snapshot, "检查 198.51.100.8", registry.manifest(), 10))
    validated = PlanValidator(registry).validate(snapshot.case_id, draft)

    assert planner.mode is expected
    assert len(validated.steps) == 5
    assert validated.steps[1].arguments["query"] == "198.51.100.8"
    assert all(
        step.depends_on == ([] if index == 0 else [validated.steps[index - 1].client_step_key])
        for index, step in enumerate(validated.steps)
    )


def test_deterministic_planner_respects_max_steps(snapshot: CaseSnapshot, registry: InvestigationToolRegistry):
    draft = asyncio.run(
        DeterministicPlanner("deterministic_test").plan(snapshot, "分析", registry.manifest(), 3)
    )

    assert len(draft.steps) == 3


def test_planners_and_validator_redact_portable_and_rotated_secrets(
    snapshot: CaseSnapshot,
    registry: InvestigationToolRegistry,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    registry.runtime.config_dir.mkdir(parents=True, exist_ok=True)
    portable_secret = "portable-secret-value"
    (registry.runtime.config_dir / "local.env").write_text(
        f"MiniMax_API_KEY={portable_secret}\n",
        encoding="utf-8",
    )
    captured: list[str] = []

    async def fake_create_message(prompt: str) -> str:
        captured.append(prompt)
        return _valid_plan_json()

    goal = f"检查 {portable_secret}; MiniMax_API_KEY=rotated-old-value"
    asyncio.run(
        MiniMaxPlanner(fake_create_message, config_dir=registry.runtime.config_dir).plan(
            snapshot, goal, registry.manifest(), 10
        )
    )
    deterministic = asyncio.run(
        DeterministicPlanner(
            "deterministic_test",
            config_dir=registry.runtime.config_dir,
        ).plan(snapshot, goal, registry.manifest(), 10)
    )

    assert portable_secret not in captured[0]
    assert "rotated-old-value" not in captured[0]
    assert portable_secret not in deterministic.goal_summary
    assert "rotated-old-value" not in deterministic.goal_summary
    with pytest.raises(PlanInvalid):
        PlanValidator(registry).validate(
            snapshot.case_id,
            PlanDraft(goal_summary=portable_secret, steps=[_step("s1", "case_status_read")]),
        )


@pytest.mark.parametrize(
    "response",
    [
        "{" + ("x" * 70_000),
        "😀" * 20_000,
        ("[" * 1_100) + "0" + ("]" * 1_100),
    ],
    ids=["char_limit", "utf8_byte_limit", "deep_json"],
)
def test_minimax_oversize_or_deep_response_is_plan_invalid(
    snapshot: CaseSnapshot,
    registry: InvestigationToolRegistry,
    response: str,
):
    async def fake_create_message(_prompt: str) -> str:
        return response

    with pytest.raises(PlanInvalid):
        asyncio.run(MiniMaxPlanner(fake_create_message).plan(snapshot, "分析", registry.manifest(), 10))


def test_minimax_provider_cannot_exceed_requested_max_steps(
    snapshot: CaseSnapshot,
    registry: InvestigationToolRegistry,
):
    async def fake_create_message(_prompt: str) -> str:
        return json.dumps(
            {
                "goal_summary": "x",
                "steps": [
                    _step("s1", "case_status_read").model_dump(mode="json"),
                    _step("s2", "notebook_summary", depends_on=["s1"]).model_dump(mode="json"),
                ],
                "stop_reason": "",
            }
        )

    with pytest.raises(PlanInvalid):
        asyncio.run(MiniMaxPlanner(fake_create_message).plan(snapshot, "分析", registry.manifest(), 1))


def test_minimax_prompt_has_utf8_byte_bound_and_truncation_marker(
    snapshot: CaseSnapshot,
    registry: InvestigationToolRegistry,
):
    captured: list[str] = []

    async def fake_create_message(prompt: str) -> str:
        captured.append(prompt)
        return _valid_plan_json()

    emoji_snapshot = snapshot.model_copy(update={"notebook_summary": "😀" * 4_000})
    asyncio.run(
        MiniMaxPlanner(fake_create_message).plan(
            emoji_snapshot,
            "😀" * 8_000,
            registry.manifest(),
            10,
        )
    )

    assert len(captured[0]) <= 30_000
    assert len(captured[0].encode("utf-8")) <= 30_000
    assert "[truncated]" in captured[0]
