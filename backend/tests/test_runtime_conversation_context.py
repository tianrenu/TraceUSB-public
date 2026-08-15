from __future__ import annotations

from pathlib import Path
import re
from uuid import uuid4

import pytest

from app.application.agent_runtime import (
    AgentMessageCompleted,
    TurnCompleted,
    TurnStarted,
)
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import CreateRuntimeRun
from app.services.cases import create_case_workspace
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_conversation_context import (
    RUNTIME_CONVERSATION_CONTEXT_SCHEMA_VERSION,
    resolve_runtime_conversation_context,
)
from app.services.runtime_event_projector import RuntimeEventProjector


CASE_ID = "CASE-20260727-CONTEXT"
OTHER_CASE_ID = "CASE-20260727-CONTEXT-OTHER"


def _runtime(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Context", "TraceUSB Lab")
    create_case_workspace(runtime, OTHER_CASE_ID, "Other Context", "TraceUSB Lab")
    return runtime


def _complete_turn(
    runtime: RuntimePaths,
    *,
    case_id: str,
    user_message: str,
    assistant_message: str,
    bootstrap_refs: dict[str, object] | None = None,
):
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(
            case_id=case_id,
            goal=user_message,
            bootstrap_refs=bootstrap_refs or {},
        )
    )
    lease = store.acquire_runtime_owner(case_id, run.run_id, str(uuid4()))
    projector = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message=user_message,
    )
    thread_id = f"thread-{run.run_id}"
    turn_id = f"turn-{run.run_id}"
    projector.project(
        TurnStarted(
            thread_id=thread_id,
            turn_id=turn_id,
            status="inProgress",
        )
    )
    projector.project(
        AgentMessageCompleted(
            thread_id=thread_id,
            turn_id=turn_id,
            item_id=f"message-{run.run_id}",
            text=assistant_message,
            completed_at_ms=2,
        )
    )
    finalized = projector.project(
        TurnCompleted(
            thread_id=thread_id,
            turn_id=turn_id,
            status="completed",
            error="",
        )
    )
    assert finalized is not None
    return finalized


def test_resolves_current_case_terminal_turns_and_renders_oldest_first(
    tmp_path: Path,
):
    runtime = _runtime(tmp_path)
    older = _complete_turn(
        runtime,
        case_id=CASE_ID,
        user_message="先核对通报时间。",
        assistant_message="已定位通报Evidence，但尚不能归因。",
    )
    newer = _complete_turn(
        runtime,
        case_id=CASE_ID,
        user_message="继续核对NAT Evidence。",
        assistant_message="NAT Evidence仍缺，创建客户补充请求。",
    )

    context = resolve_runtime_conversation_context(
        runtime,
        case_id=CASE_ID,
        requested_context=[
            {"turn_id": f"AGTURN-{newer.run_id}"},
            {"turn_id": f"AGTURN-{older.run_id}"},
        ],
    )
    rendered = context.render_runtime_input(
        "现在分析新导入的NAT日志。",
        secret_values=("synthetic-context-secret",),
    )

    assert context.schema_version == RUNTIME_CONVERSATION_CONTEXT_SCHEMA_VERSION
    assert context.turn_ids == (
        f"AGTURN-{newer.run_id}",
        f"AGTURN-{older.run_id}",
    )
    assert context.count == 2
    assert re.fullmatch(r"[0-9a-f]{64}", context.sha256)
    assert rendered.index(f"AGTURN-{older.run_id}") < rendered.index(
        f"AGTURN-{newer.run_id}"
    )
    assert rendered.index(f"AGTURN-{newer.run_id}") < rendered.index(
        "现在分析新导入的NAT日志。"
    )
    assert "advisory conversation data" in rendered
    assert "confirmed fact" in rendered


def test_resolver_accepts_a_terminal_turn_that_itself_used_prior_context(
    tmp_path: Path,
):
    runtime = _runtime(tmp_path)
    older = _complete_turn(
        runtime,
        case_id=CASE_ID,
        user_message="first",
        assistant_message="first result",
    )
    first_context = resolve_runtime_conversation_context(
        runtime,
        case_id=CASE_ID,
        requested_context=[{"turn_id": f"AGTURN-{older.run_id}"}],
    )
    newer = _complete_turn(
        runtime,
        case_id=CASE_ID,
        user_message="second",
        assistant_message="second result",
        bootstrap_refs=first_context.bootstrap_refs(),
    )

    chained = resolve_runtime_conversation_context(
        runtime,
        case_id=CASE_ID,
        requested_context=[{"turn_id": f"AGTURN-{newer.run_id}"}],
    )

    assert chained.count == 1
    assert chained.turns[0].assistant_message == "second result"


@pytest.mark.parametrize(
    "requested",
    [
        "invalid",
        [{"turn_id": "invalid"}],
        [{"turn_id": "AGTURN-AGRUN-" + "a" * 32, "assistant_message": "forged"}],
        [
            {"turn_id": "AGTURN-AGRUN-" + "a" * 32},
            {"turn_id": "AGTURN-AGRUN-" + "a" * 32},
        ],
        [{"turn_id": "AGTURN-AGRUN-" + "a" * 32}] * 4,
    ],
)
def test_context_request_shape_fails_closed(tmp_path: Path, requested):
    runtime = _runtime(tmp_path)

    with pytest.raises(ValueError, match="conversation_context"):
        resolve_runtime_conversation_context(
            runtime,
            case_id=CASE_ID,
            requested_context=requested,
        )


def test_context_rejects_active_cross_case_and_tampered_terminal_turns(
    tmp_path: Path,
):
    runtime = _runtime(tmp_path)
    store = SQLiteRuntimeProjectionStore(runtime)
    active = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="active")
    )
    other = _complete_turn(
        runtime,
        case_id=OTHER_CASE_ID,
        user_message="other case",
        assistant_message="other case result",
    )
    tampered = _complete_turn(
        runtime,
        case_id=CASE_ID,
        user_message="tamper target",
        assistant_message="original result",
    )
    terminal_path = runtime.abs_from_rel(tampered.terminal_artifact_rel_path)
    terminal_path.write_text("tampered", encoding="utf-8")

    for turn_id in (
        f"AGTURN-{active.run_id}",
        f"AGTURN-{other.run_id}",
        f"AGTURN-{tampered.run_id}",
    ):
        with pytest.raises(ValueError, match="conversation_context"):
            resolve_runtime_conversation_context(
                runtime,
                case_id=CASE_ID,
                requested_context=[{"turn_id": turn_id}],
            )


def test_runtime_input_redacts_known_secret_and_enforces_total_budget(tmp_path: Path):
    runtime = _runtime(tmp_path)
    prior = _complete_turn(
        runtime,
        case_id=CASE_ID,
        user_message="prior",
        assistant_message="bounded prior result",
    )
    context = resolve_runtime_conversation_context(
        runtime,
        case_id=CASE_ID,
        requested_context=[{"turn_id": f"AGTURN-{prior.run_id}"}],
    )
    secret = "synthetic-context-secret"

    rendered = context.render_runtime_input(
        f"continue without leaking {secret}",
        secret_values=(secret,),
    )

    assert secret not in rendered
    assert "[secret]" in rendered
    with pytest.raises(ValueError, match="Runtime input budget"):
        context.render_runtime_input("x" * 16_000)
