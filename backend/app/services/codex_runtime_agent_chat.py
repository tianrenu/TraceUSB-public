from __future__ import annotations

from typing import Any, Protocol

from app.core.paths import RuntimePaths
from app.services.agent_chat_response import map_runtime_agent_chat_response
from app.services.agent_runtime_composition import AgentRuntimeExecution
from app.services.codex_runtime_turn import CodexRuntimeTurnDriver, CodexRuntimeTurnResult
from app.services.runtime_conversation_context import (
    RuntimeConversationContext,
    resolve_runtime_conversation_context,
)
from app.services.runtime_graph_reconciliation import reconcile_case_runtime_graph


class RuntimeExecutionFactory(Protocol):
    def __call__(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: RuntimeConversationContext | None = None,
    ) -> AgentRuntimeExecution: ...


class RuntimeTurnDriverPort(Protocol):
    async def run(self) -> CodexRuntimeTurnResult: ...


class RuntimeTurnDriverFactory(Protocol):
    def __call__(
        self,
        execution: AgentRuntimeExecution,
    ) -> RuntimeTurnDriverPort: ...


class RuntimeResponseMapper(Protocol):
    def __call__(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        run_id: str,
        conversation_context_count: int = 0,
    ) -> dict[str, Any]: ...


class RuntimeGraphReconciler(Protocol):
    def __call__(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
    ) -> dict[str, Any]: ...


class CodexRuntimeAgentChatBackend:
    """Run exactly one durable Codex Runtime Turn without fallback.

    This backend is intentionally not registered in the production application
    service until the live MiniMax, real process-kill, and confirmed-surface
    migration Gates have passed.
    """

    def __init__(
        self,
        *,
        execution_factory: RuntimeExecutionFactory = AgentRuntimeExecution,
        turn_driver_factory: RuntimeTurnDriverFactory = CodexRuntimeTurnDriver,
        response_mapper: RuntimeResponseMapper = map_runtime_agent_chat_response,
        runtime_graph_reconciler: RuntimeGraphReconciler = (
            reconcile_case_runtime_graph
        ),
    ):
        self._execution_factory = execution_factory
        self._turn_driver_factory = turn_driver_factory
        self._response_mapper = response_mapper
        self._runtime_graph_reconciler = runtime_graph_reconciler

    async def run_turn(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        resolved_context = resolve_runtime_conversation_context(
            runtime,
            case_id=case_id,
            requested_context=conversation_context,
        )
        execution = self._execution_factory(
            runtime,
            case_id=case_id,
            user_message=user_message,
            conversation_context=resolved_context,
        )
        driver = self._turn_driver_factory(execution)
        result = await driver.run()
        self._runtime_graph_reconciler(runtime, case_id=case_id)
        return self._response_mapper(
            runtime,
            case_id=case_id,
            run_id=result.run.run_id,
            conversation_context_count=resolved_context.count,
        )


__all__ = [
    "CodexRuntimeAgentChatBackend",
    "RuntimeExecutionFactory",
    "RuntimeResponseMapper",
    "RuntimeGraphReconciler",
    "RuntimeTurnDriverFactory",
    "RuntimeTurnDriverPort",
]
