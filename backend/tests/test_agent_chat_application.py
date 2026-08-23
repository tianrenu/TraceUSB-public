from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.application.agent_chat import (
    AgentChatApplicationService,
    AgentChatBackendUnavailable,
    AgentChatConfigurationError,
    AgentChatMode,
    CodexRuntimeUnavailableBackend,
    LegacyDeterministicAgentChatBackend,
    resolve_agent_chat_mode,
)
from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace


class RecordingBackend:
    def __init__(self, name: str):
        self.name = name
        self.calls: list[dict[str, object]] = []

    async def run_turn(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, object]] | None = None,
        material_refs: list[dict[str, object]] | None = None,
    ) -> dict[str, object]:
        self.calls.append(
            {
                "runtime": runtime,
                "case_id": case_id,
                "user_message": user_message,
                "conversation_context": conversation_context,
                "material_refs": material_refs,
            }
        )
        return {"backend": self.name}


def test_application_service_calls_only_selected_backend_once(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    legacy = RecordingBackend("legacy")
    codex = RecordingBackend("codex")
    service = AgentChatApplicationService(
        {
            AgentChatMode.LEGACY_DETERMINISTIC: legacy,
            AgentChatMode.CODEX_RUNTIME: codex,
        }
    )

    response = asyncio.run(
        service.run_turn(
            AgentChatMode.CODEX_RUNTIME,
            runtime,
            case_id="CASE-20260718-FACADE",
            user_message="分析当前案件",
            conversation_context=[{"role": "user", "content": "earlier"}],
            material_refs=[
                {"kind": "attachment", "id": "ATT-" + "A" * 32}
            ],
        )
    )

    assert response == {"backend": "codex"}
    assert legacy.calls == []
    assert len(codex.calls) == 1
    assert codex.calls[0]["case_id"] == "CASE-20260718-FACADE"
    assert codex.calls[0]["material_refs"] == [
        {"kind": "attachment", "id": "ATT-" + "A" * 32}
    ]


def test_application_service_missing_backend_fails_without_fallback(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    legacy = RecordingBackend("legacy")
    service = AgentChatApplicationService(
        {AgentChatMode.LEGACY_DETERMINISTIC: legacy}
    )

    with pytest.raises(AgentChatBackendUnavailable):
        asyncio.run(
            service.run_turn(
                AgentChatMode.CODEX_RUNTIME,
                runtime,
                case_id="CASE-20260718-FACADE",
                user_message="分析当前案件",
            )
        )

    assert legacy.calls == []


def test_backend_mode_defaults_to_codex_runtime_and_unknown_value_fails_closed():
    assert resolve_agent_chat_mode({}) is AgentChatMode.CODEX_RUNTIME
    assert (
        resolve_agent_chat_mode({"TRACEUSB_AGENT_BACKEND": "legacy_deterministic"})
        is AgentChatMode.LEGACY_DETERMINISTIC
    )

    with pytest.raises(AgentChatConfigurationError) as exc_info:
        resolve_agent_chat_mode({"TRACEUSB_AGENT_BACKEND": "not-a-backend"})

    assert "not-a-backend" not in str(exc_info.value)


def test_unavailable_codex_backend_never_calls_legacy(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    backend = CodexRuntimeUnavailableBackend()

    with pytest.raises(AgentChatBackendUnavailable, match="not available"):
        asyncio.run(
            backend.run_turn(
                runtime,
                case_id="CASE-20260718-FACADE",
                user_message="分析当前案件",
            )
        )


def test_legacy_backend_preserves_existing_contract(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(
        runtime,
        "CASE-20260718-FACADE",
        "Facade Case",
        "TraceUSB Lab",
    )

    response = asyncio.run(
        LegacyDeterministicAgentChatBackend().run_turn(
            runtime,
            case_id="CASE-20260718-FACADE",
            user_message="分析当前案件",
        )
    )

    assert response["schema_version"] == "traceusb.agent_chat.v1"
    assert response["planner"]["mode"] == "deterministic_phase1"
    assert response["side_effects"]["executes_commands"] is False
    assert "runtime_context" not in response


def test_legacy_backend_rejects_material_refs_without_silent_ignore(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)

    with pytest.raises(ValueError, match="require the Codex Runtime"):
        asyncio.run(
            LegacyDeterministicAgentChatBackend().run_turn(
                runtime,
                case_id="CASE-20260718-FACADE",
                user_message="分析本次材料",
                material_refs=[
                    {"kind": "attachment", "id": "ATT-" + "A" * 32}
                ],
            )
        )
