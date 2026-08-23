from __future__ import annotations

import asyncio
import os
from collections.abc import Mapping
from enum import StrEnum
from typing import Any, Protocol

from app.core.paths import RuntimePaths


AGENT_CHAT_BACKEND_ENV = "TRACEUSB_AGENT_BACKEND"


class AgentChatMode(StrEnum):
    LEGACY_DETERMINISTIC = "legacy_deterministic"
    CODEX_RUNTIME = "codex_runtime"


class AgentChatApplicationError(RuntimeError):
    """Agent Chat application boundary failure safe to map at the API edge."""


class AgentChatConfigurationError(AgentChatApplicationError):
    """Deployment selected a backend outside the closed production contract."""


class AgentChatBackendUnavailable(AgentChatApplicationError):
    """The selected backend cannot serve the request and must not fall back."""


class AgentChatBackendPort(Protocol):
    async def run_turn(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
        material_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]: ...


class AgentChatApplicationService:
    """Select exactly one configured Agent backend for a Turn.

    The service intentionally has no fallback path. A selected backend may have
    executed a side-effecting Tool before failing, so trying another backend in
    the same request could duplicate Commands or durable writes.
    """

    def __init__(self, backends: Mapping[AgentChatMode, AgentChatBackendPort]):
        self._backends = dict(backends)

    async def run_turn(
        self,
        mode: AgentChatMode,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
        material_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        backend = self._backends.get(mode)
        if backend is None:
            raise AgentChatBackendUnavailable(
                "The selected Agent Chat backend is not available."
            )
        return await backend.run_turn(
            runtime,
            case_id=case_id,
            user_message=user_message,
            conversation_context=conversation_context,
            material_refs=material_refs,
        )

    async def dispatch_turn(
        self,
        mode: AgentChatMode,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
        material_refs: list[dict[str, Any]] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        payload = await self.run_turn(
            mode,
            runtime,
            case_id=case_id,
            user_message=user_message,
            conversation_context=conversation_context,
            material_refs=material_refs,
        )
        return (202 if mode is AgentChatMode.CODEX_RUNTIME else 200), payload

    async def start_async_run(
        self,
        mode: AgentChatMode,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
        material_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if mode is not AgentChatMode.CODEX_RUNTIME:
            raise AgentChatBackendUnavailable(
                "Async Agent Runs require the Codex Runtime backend."
            )
        return await self.run_turn(
            mode,
            runtime,
            case_id=case_id,
            user_message=user_message,
            conversation_context=conversation_context,
            material_refs=material_refs,
        )


class LegacyDeterministicAgentChatBackend:
    async def run_turn(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
        material_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if material_refs:
            raise ValueError("material_refs require the Codex Runtime backend.")
        # Keep the rollback implementation lazy so selecting another backend
        # never imports or initializes the legacy coordinator.
        from app.services.agent_coordinator import run_agent_chat_turn

        return await asyncio.to_thread(
            run_agent_chat_turn,
            runtime,
            case_id=case_id,
            user_message=user_message,
            conversation_context=conversation_context,
        )


class CodexRuntimeUnavailableBackend:
    async def run_turn(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
        material_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        del runtime, case_id, user_message, conversation_context, material_refs
        raise AgentChatBackendUnavailable(
            "The Codex Runtime Agent Chat backend is not available."
        )


class CodexRuntimeAsyncAgentChatBackend:
    async def run_turn(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
        material_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        from app.application.agent_runs import get_agent_run_application_service

        return await get_agent_run_application_service().start_run(
            runtime,
            case_id=case_id,
            user_message=user_message,
            conversation_context=conversation_context,
            material_refs=material_refs,
        )


def resolve_agent_chat_mode(
    environment: Mapping[str, str] | None = None,
) -> AgentChatMode:
    source = os.environ if environment is None else environment
    raw_mode = source.get(
        AGENT_CHAT_BACKEND_ENV,
        AgentChatMode.CODEX_RUNTIME.value,
    )
    try:
        return AgentChatMode(raw_mode)
    except ValueError as exc:
        raise AgentChatConfigurationError(
            "Agent Chat backend configuration is invalid."
        ) from exc


def create_agent_chat_application_service() -> AgentChatApplicationService:
    return AgentChatApplicationService(
        {
            AgentChatMode.LEGACY_DETERMINISTIC: LegacyDeterministicAgentChatBackend(),
            AgentChatMode.CODEX_RUNTIME: CodexRuntimeAsyncAgentChatBackend(),
        }
    )


__all__ = [
    "AGENT_CHAT_BACKEND_ENV",
    "AgentChatApplicationError",
    "AgentChatApplicationService",
    "AgentChatBackendPort",
    "AgentChatBackendUnavailable",
    "AgentChatConfigurationError",
    "AgentChatMode",
    "CodexRuntimeUnavailableBackend",
    "CodexRuntimeAsyncAgentChatBackend",
    "LegacyDeterministicAgentChatBackend",
    "create_agent_chat_application_service",
    "resolve_agent_chat_mode",
]
