from __future__ import annotations

import asyncio

from app.application.agent_runtime import TurnStarted
from app.services.codex_runtime_turn import CodexRuntimeTurnDriver
from app.services.runtime_event_stream_diagnostics import (
    RuntimeEventStreamDiagnostics,
    safe_runtime_diagnostics_call,
)


def test_diagnostics_happy_path_is_bounded_and_primitive() -> None:
    diagnostics = RuntimeEventStreamDiagnostics()
    diagnostics.record_event_seen(1, "turn_started")
    diagnostics.record_projector_accepted("turn_started")
    diagnostics.record_mcp_stage("request_accepted")
    diagnostics.record_mcp_stage("running")
    diagnostics.record_mcp_stage("completed")
    diagnostics.record_mcp_stage("settled")
    diagnostics.record_terminal_observed()
    diagnostics.close("turn_terminal", "runtime_turn_interrupted")

    snapshot = diagnostics.snapshot()
    assert snapshot["valid"] is True
    assert snapshot["closure_complete"] is True
    assert snapshot["events"] == [{"ordinal": 1, "kind": "turn_started"}]
    assert snapshot["mcp_stage_counts"]["completed"] == 1
    assert "MiniMax_API_KEY" not in str(snapshot)
    assert "C:\\customer" not in str(snapshot)


def test_unknown_kind_overflow_and_unclosed_fail_closed() -> None:
    unknown = RuntimeEventStreamDiagnostics()
    unknown.record_event_seen(1, "untrusted-provider-kind")
    unknown.close("stream_eof", "runtime_event_stream_failed")
    assert unknown.snapshot()["valid"] is False
    assert unknown.snapshot()["events"] == []

    overflow = RuntimeEventStreamDiagnostics(max_events=1)
    overflow.record_event_seen(1, "turn_started")
    overflow.record_event_seen(2, "turn_completed")
    overflow.close("stream_eof", "runtime_event_stream_failed")
    assert overflow.snapshot()["overflow"] is True
    assert overflow.snapshot()["valid"] is False

    unclosed = RuntimeEventStreamDiagnostics()
    unclosed.record_event_seen(1, "turn_started")
    assert unclosed.snapshot()["closure_complete"] is False
    assert unclosed.snapshot()["valid"] is False


def test_safe_observer_failure_does_not_escape_or_change_caller() -> None:
    class FailingObserver:
        def record_event_seen(self, *_args, **_kwargs):
            raise RuntimeError("raw path MiniMax_API_KEY=secret")

        def mark_observer_failed(self):
            raise RuntimeError("still failing")

    observer = FailingObserver()
    assert safe_runtime_diagnostics_call(observer, "record_event_seen", 1, "turn_started") is None


def test_projector_stream_eof_closes_probe_without_terminal_state() -> None:
    class Process:
        async def events(self):
            yield TurnStarted(thread_id="thread", turn_id="turn", status="inProgress")

    class Projector:
        def project(self, _event):
            return None

    async def run() -> tuple[dict, bool]:
        diagnostics = RuntimeEventStreamDiagnostics()
        terminal = asyncio.get_running_loop().create_future()
        await CodexRuntimeTurnDriver._project_events(
            Process(),
            Projector(),
            terminal,
            runtime_event_diagnostics=diagnostics,
        )
        return diagnostics.snapshot(), terminal.exception() is not None

    snapshot, failed = asyncio.run(run())
    assert failed is True
    assert snapshot["closure_reason"] == "stream_eof"
    assert snapshot["server_failure_code"] == "runtime_event_stream_failed"
    assert snapshot["terminal_observed"] is False
