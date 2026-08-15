from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY

import pytest
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, GraphNodeRecord
from app.db.session import create_session
from app.services.cases import create_case_workspace
from app.services.codex_runtime_agent_chat import CodexRuntimeAgentChatBackend
from app.services.runtime_graph_reconciliation import (
    RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT,
)


def test_backend_composes_one_execution_driver_and_durable_response(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    observations: dict[str, object] = {}
    execution = object()

    def execution_factory(
        actual_runtime,
        *,
        case_id,
        user_message,
        conversation_context,
    ):
        observations["execution"] = (
            actual_runtime,
            case_id,
            user_message,
            conversation_context,
        )
        return execution

    class Driver:
        async def run(self):
            observations["driver_run_count"] = int(
                observations.get("driver_run_count", 0)
            ) + 1
            return SimpleNamespace(run=SimpleNamespace(run_id="RUN-RUNTIME-BACKEND"))

    def driver_factory(actual_execution):
        observations["driver_execution"] = actual_execution
        return Driver()

    def response_mapper(actual_runtime, **kwargs):
        observations["mapper"] = (actual_runtime, kwargs)
        return {"schema_version": "traceusb.agent_chat.v1"}

    def runtime_graph_reconciler(actual_runtime, **kwargs):
        observations["runtime_graph"] = (actual_runtime, kwargs)
        return {"confirmed": {}, "advisory": {}}

    backend = CodexRuntimeAgentChatBackend(
        execution_factory=execution_factory,
        turn_driver_factory=driver_factory,
        response_mapper=response_mapper,
        runtime_graph_reconciler=runtime_graph_reconciler,
    )

    response = asyncio.run(
        backend.run_turn(
            runtime,
            case_id="CASE-20260718-RUNTIME-BACKEND",
            user_message="继续调查",
        )
    )

    assert response == {"schema_version": "traceusb.agent_chat.v1"}
    assert observations["execution"] == (
        runtime,
        "CASE-20260718-RUNTIME-BACKEND",
        "继续调查",
        ANY,
    )
    assert observations["execution"][3].count == 0
    assert observations["driver_execution"] is execution
    assert observations["driver_run_count"] == 1
    assert observations["runtime_graph"] == (
        runtime,
        {"case_id": "CASE-20260718-RUNTIME-BACKEND"},
    )
    assert observations["mapper"] == (
        runtime,
        {
            "case_id": "CASE-20260718-RUNTIME-BACKEND",
            "run_id": "RUN-RUNTIME-BACKEND",
            "conversation_context_count": 0,
        },
    )


def test_backend_does_not_map_or_retry_when_driver_fails(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    mapper_called = False
    execution_count = 0

    def execution_factory(*args, **kwargs):
        nonlocal execution_count
        execution_count += 1
        return object()

    class FailingDriver:
        async def run(self):
            raise RuntimeError("bounded runtime failure")

    def response_mapper(*args, **kwargs):
        nonlocal mapper_called
        mapper_called = True
        return {}

    backend = CodexRuntimeAgentChatBackend(
        execution_factory=execution_factory,
        turn_driver_factory=lambda execution: FailingDriver(),
        response_mapper=response_mapper,
    )

    with pytest.raises(RuntimeError, match="bounded runtime failure"):
        asyncio.run(
            backend.run_turn(
                runtime,
                case_id="CASE-20260718-RUNTIME-BACKEND",
                user_message="继续调查",
            )
        )

    assert execution_count == 1
    assert mapper_called is False


def test_backend_fails_closed_before_response_when_runtime_graph_reconciliation_fails(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    mapper_called = False

    class Driver:
        async def run(self):
            return SimpleNamespace(run=SimpleNamespace(run_id="RUN-SURFACE-FAIL"))

    def fail_projection(*_args, **_kwargs):
        raise RuntimeError("runtime graph reconciliation failed")

    def response_mapper(*_args, **_kwargs):
        nonlocal mapper_called
        mapper_called = True
        return {}

    backend = CodexRuntimeAgentChatBackend(
        execution_factory=lambda *_args, **_kwargs: object(),
        turn_driver_factory=lambda _execution: Driver(),
        response_mapper=response_mapper,
        runtime_graph_reconciler=fail_projection,
    )

    with pytest.raises(RuntimeError, match="runtime graph reconciliation failed"):
        asyncio.run(
            backend.run_turn(
                runtime,
                case_id="CASE-20260718-RUNTIME-BACKEND",
                user_message="继续调查",
            )
        )
    assert mapper_called is False


def test_backend_default_post_turn_reconciles_advisory_graph_before_mapping(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    case_id = "CASE-20260723-RUNTIME-GRAPH-SYNC"
    case = create_case_workspace(
        runtime,
        case_id,
        "Runtime Graph Sync",
        "TraceUSB Lab",
    )
    node_id = "AGH-CLAIM-SYNC-STALE"
    with create_session(case.case_dir_abs / "case.db") as session:
        session.add(
            GraphNodeRecord(
                node_id=node_id,
                case_id=case_id,
                node_type="HypothesisNode",
                label="Stale advisory projection",
                status="unverified",
                properties_json="{}",
            )
        )
        session.commit()
    observations: list[str] = []

    class Driver:
        async def run(self):
            observations.append("driver")
            return SimpleNamespace(run=SimpleNamespace(run_id="RUN-GRAPH-SYNC"))

    def response_mapper(actual_runtime, **kwargs):
        assert actual_runtime is runtime
        assert kwargs["case_id"] == case_id
        with create_session(case.case_dir_abs / "case.db") as session:
            assert session.get(GraphNodeRecord, node_id) is None
        observations.append("mapper")
        return {"schema_version": "traceusb.agent_chat.v1"}

    response = asyncio.run(
        CodexRuntimeAgentChatBackend(
            execution_factory=lambda *_args, **_kwargs: object(),
            turn_driver_factory=lambda _execution: Driver(),
            response_mapper=response_mapper,
        ).run_turn(
            runtime,
            case_id=case_id,
            user_message="Reconcile stale advisory projection",
        )
    )

    assert response == {"schema_version": "traceusb.agent_chat.v1"}
    assert observations == ["driver", "mapper"]
    with create_session(case.case_dir_abs / "case.db") as session:
        audits = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type
                == RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT
            )
        ).all()
    assert len(audits) == 1


def test_backend_rejects_invalid_conversation_context_before_runtime_start(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    execution_called = False

    def execution_factory(*args, **kwargs):
        nonlocal execution_called
        execution_called = True
        return object()

    backend = CodexRuntimeAgentChatBackend(execution_factory=execution_factory)

    with pytest.raises(ValueError, match="conversation_context"):
        asyncio.run(
            backend.run_turn(
                runtime,
                case_id="CASE-20260718-RUNTIME-BACKEND",
                user_message="继续调查",
                conversation_context="invalid",  # type: ignore[arg-type]
            )
        )

    assert execution_called is False
