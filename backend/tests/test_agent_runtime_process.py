from __future__ import annotations

import asyncio
import json
import os
import sys
import textwrap
from dataclasses import replace
from pathlib import Path

import pytest

from app.application.agent_runtime import (
    AgentMessageCompleted,
    ProcessExited,
    ProtocolError,
    RuntimeProtocolFailure,
    ThreadStarted,
    TurnCompleted,
    TurnStarted,
)
from app.core.io_paths import io_path
from app.services.agent_runtime_process import (
    AgentRuntimeProcess,
    AgentRuntimeProcessConfig,
    build_runtime_environment,
)


_FAKE_RUNTIME = r"""
import json
import os
import sys

mode = sys.argv[1]
capture_path = sys.argv[2]


def emit(payload):
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    sys.stdout.buffer.write(data + b"\n")
    sys.stdout.buffer.flush()


def capture(payload):
    record = {
        "payload": payload,
        "environment": {
            key: value
            for key, value in os.environ.items()
            if key.startswith("TRACEUSB_MCP_") or key in {"CODEX_HOME", "CODEX_EXEC_SERVER_URL"}
        },
    }
    with open(capture_path, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, separators=(",", ":")) + "\n")


for raw in sys.stdin.buffer:
    payload = json.loads(raw.decode("utf-8"))
    capture(payload)
    method = payload.get("method")
    if method == "initialize":
        if mode == "malformed":
            sys.stdout.buffer.write(b'{"id":1,"id":2,"result":{}}\n')
            sys.stdout.buffer.flush()
            continue
        if mode == "invalid-utf8":
            sys.stdout.buffer.write(b"\xff\n")
            sys.stdout.buffer.flush()
            continue
        if mode == "oversized":
            sys.stdout.buffer.write(b'{' + (b'x' * 512) + b'}\n')
            sys.stdout.buffer.flush()
            continue
        if mode == "partial-eof":
            sys.stdout.buffer.write(b'{"id":1')
            sys.stdout.buffer.flush()
            raise SystemExit(0)
        if mode == "eof":
            raise SystemExit(0)
        if mode == "nonzero":
            sys.stderr.write(
                ("prefix-" * 80)
                + " MiniMax_API_KEY=runtime-value"
                + " TRACEUSB_MCP_CAPABILITY=cap-secret"
                + " customer_password=keep customer_token=keep-tail"
            )
            sys.stderr.flush()
            raise SystemExit(7)
        if mode == "secret-boundary":
            sys.stderr.write(
                "prefix MiniMax_API_KEY="
                + ("S" * 300)
                + " customer_token=keep-tail"
            )
            sys.stderr.flush()
            raise SystemExit(8)
        if mode == "server-request":
            emit({
                "id": "approval-1",
                "method": "item/commandExecution/requestApproval",
                "params": {},
            })
            continue
        emit({"id": payload["id"], "result": {"userAgent": "fake"}})
    elif method == "initialized":
        continue
    elif method == "thread/start":
        emit({"method": "thread/started", "params": {"thread": {"id": "thread-1"}}})
        emit({
            "id": payload["id"],
            "result": {
                "thread": {"id": "thread-1", "turns": []},
                "model": payload["params"]["model"],
                "modelProvider": payload["params"]["modelProvider"],
            },
        })
    elif method == "thread/resume":
        emit({
            "id": payload["id"],
            "result": {"thread": {"id": payload["params"]["threadId"], "turns": []}},
        })
    elif method == "turn/start":
        thread_id = payload["params"]["threadId"]
        emit({
            "method": "turn/started",
            "params": {
                "threadId": thread_id,
                "turn": {"id": "turn-1", "status": "inProgress"},
            },
        })
        emit({
            "id": payload["id"],
            "result": {"turn": {"id": "turn-1", "status": "inProgress", "items": []}},
        })
        if mode == "burst-exit":
            for index in range(200):
                emit({
                    "method": "item/completed",
                    "params": {
                        "threadId": thread_id,
                        "turnId": "turn-1",
                        "completedAtMs": 22 + index,
                        "item": {
                            "type": "agentMessage",
                            "id": f"message-{index}",
                            "text": f"阶段结论-{index}",
                        },
                    },
                })
            emit({
                "method": "turn/completed",
                "params": {
                    "threadId": thread_id,
                    "turn": {"id": "turn-1", "status": "completed", "error": None},
                },
            })
            raise SystemExit(0)
        emit({
            "method": "item/completed",
            "params": {
                "threadId": thread_id,
                "turnId": "turn-1",
                "completedAtMs": 22,
                "item": {"type": "agentMessage", "id": "message-1", "text": "阶段结论"},
            },
        })
        emit({
            "method": "turn/completed",
            "params": {
                "threadId": thread_id,
                "turn": {"id": "turn-1", "status": "completed", "error": None},
            },
        })
    elif method == "turn/interrupt":
        emit({"id": payload["id"], "result": {}})
"""


def _write_fake_runtime(tmp_path: Path) -> tuple[Path, Path]:
    script = tmp_path / "fake_runtime.py"
    capture = tmp_path / "runtime-input.jsonl"
    script.write_text(textwrap.dedent(_FAKE_RUNTIME), encoding="utf-8")
    return script, capture


def _config(
    tmp_path: Path,
    mode: str,
    *,
    max_jsonl_bytes: int = 4_096,
    max_stderr_bytes: int = 512,
    system_secret_values: tuple[str, ...] = (),
) -> AgentRuntimeProcessConfig:
    script, capture = _write_fake_runtime(tmp_path)
    return AgentRuntimeProcessConfig(
        executable=Path(sys.executable),
        state_root=tmp_path / "codex-home",
        capability="cap-secret",
        runtime_instance_id="runtime-instance-1",
        arguments=("-u", str(script), mode, str(capture)),
        request_timeout_seconds=3,
        shutdown_timeout_seconds=3,
        max_jsonl_bytes=max_jsonl_bytes,
        max_stderr_bytes=max_stderr_bytes,
        job_object_enabled=False,
        system_secret_values=system_secret_values,
    )


async def _drain_events(runtime: AgentRuntimeProcess):
    return [event async for event in runtime.events()]


def test_builds_allowlisted_environment_and_explicit_case_capability(tmp_path: Path) -> None:
    environment = build_runtime_environment(
        codex_home=tmp_path / "codex-home",
        capability="capability-value",
        runtime_instance_id="runtime-instance-1",
        host_environment={
            "Path": "C:/Windows/System32",
            "TEMP": "C:/Temp",
            "MiniMax_API_KEY": "must-not-inherit",
            "OPENAI_API_KEY": "must-not-inherit",
            "TRACEUSB_MCP_UNKNOWN": "must-not-inherit",
            "CUSTOM_HOST_VALUE": "must-not-inherit",
        },
    )

    assert environment["Path"] == "C:/Windows/System32"
    assert environment["TEMP"] == "C:/Temp"
    assert environment["CODEX_EXEC_SERVER_URL"] == "none"
    assert environment["TRACEUSB_MCP_CAPABILITY"] == "capability-value"
    assert environment["TRACEUSB_MCP_RUNTIME_INSTANCE_ID"] == "runtime-instance-1"
    assert environment["TRACEUSB_GATEWAY_CAPABILITY"] == "capability-value"
    assert "MiniMax_API_KEY" not in environment
    assert "OPENAI_API_KEY" not in environment
    assert "TRACEUSB_MCP_UNKNOWN" not in environment
    assert "CUSTOM_HOST_VALUE" not in environment


def test_runtime_environment_uses_extended_length_codex_home_on_windows(
    tmp_path: Path,
) -> None:
    codex_home = tmp_path / ("nested-" + ("x" * 80)) / "codex-home"

    environment = build_runtime_environment(
        codex_home=codex_home,
        capability="capability-value",
        runtime_instance_id="runtime-instance-1",
        host_environment={},
    )

    if os.name == "nt":
        assert environment["CODEX_HOME"] == str(io_path(codex_home))
        assert environment["CODEX_HOME"].startswith("\\\\?\\")
    else:
        assert environment["CODEX_HOME"] == str(codex_home.resolve())


def test_config_repr_does_not_expose_capability(tmp_path: Path) -> None:
    config = _config(tmp_path, "happy")
    assert "cap-secret" not in repr(config)


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object contract")
def test_default_windows_job_object_supervises_runtime(tmp_path: Path) -> None:
    async def exercise():
        config = replace(_config(tmp_path, "happy"), job_object_enabled=None)
        runtime = AgentRuntimeProcess(config)
        await runtime.initialize()
        await runtime.close()
        return await _drain_events(runtime)

    events = asyncio.run(exercise())
    assert isinstance(events[-1], ProcessExited)
    assert events[-1].expected is True
    assert events[-1].return_code == 0


def test_async_lifecycle_uses_stable_wire_shapes_and_projects_events(tmp_path: Path) -> None:
    async def exercise() -> tuple[list, list[dict]]:
        runtime = AgentRuntimeProcess(_config(tmp_path, "happy"))
        await runtime.initialize()
        assert runtime.initialized is True
        assert runtime.pid is not None
        thread = await runtime.start_thread(
            model="MiniMax-M3",
            model_provider="traceusb_gateway",
            base_instructions="Use TraceUSB MCP tools.",
            developer_instructions="Keep evidence references.",
            ephemeral=False,
        )
        turn = await runtime.start_turn(
            thread.thread_id,
            "继续调查",
            client_user_message_id="client-message-1",
        )
        resumed = await runtime.resume_thread(thread.thread_id)
        await runtime.cancel_turn(turn.thread_id, turn.turn_id)
        await runtime.close()
        events = await _drain_events(runtime)
        capture_path = tmp_path / "runtime-input.jsonl"
        records = [
            json.loads(line)
            for line in capture_path.read_text(encoding="utf-8").splitlines()
        ]
        assert resumed == thread
        return events, records

    events, records = asyncio.run(exercise())

    assert any(event == ThreadStarted(thread_id="thread-1") for event in events)
    assert any(
        event == TurnStarted(thread_id="thread-1", turn_id="turn-1", status="inProgress")
        for event in events
    )
    assert any(
        isinstance(event, AgentMessageCompleted) and event.text == "阶段结论"
        for event in events
    )
    assert any(isinstance(event, TurnCompleted) and event.status == "completed" for event in events)
    assert isinstance(events[-1], ProcessExited)
    assert events[-1].expected is True
    assert events[-1].return_code == 0

    messages = [record["payload"] for record in records]
    by_method = {message["method"]: message for message in messages}
    assert by_method["initialize"]["params"]["capabilities"] == {"experimentalApi": False}
    assert by_method["initialized"] == {"method": "initialized"}
    assert by_method["thread/start"]["params"] == {
        "model": "MiniMax-M3",
        "modelProvider": "traceusb_gateway",
        "cwd": str((tmp_path / "codex-home").resolve()),
        "approvalPolicy": "never",
        "sandbox": "read-only",
        "ephemeral": False,
        "baseInstructions": "Use TraceUSB MCP tools.",
        "developerInstructions": "Keep evidence references.",
    }
    assert by_method["turn/start"]["params"]["input"] == [
        {"type": "text", "text": "继续调查", "textElements": []}
    ]
    assert by_method["thread/resume"]["params"] == {"threadId": "thread-1"}
    assert by_method["turn/interrupt"]["params"] == {
        "threadId": "thread-1",
        "turnId": "turn-1",
    }
    runtime_environment = records[0]["environment"]
    assert runtime_environment["TRACEUSB_MCP_CAPABILITY"] == "cap-secret"
    assert runtime_environment["TRACEUSB_MCP_RUNTIME_INSTANCE_ID"] == "runtime-instance-1"
    assert set(key for key in runtime_environment if key.startswith("TRACEUSB_MCP_")) == {
        "TRACEUSB_MCP_CAPABILITY",
        "TRACEUSB_MCP_RUNTIME_INSTANCE_ID",
    }


def test_process_exit_drains_stdout_events_before_closing_stream(tmp_path: Path) -> None:
    class SlowRuntimeEventQueue(asyncio.Queue):
        async def put(self, item) -> None:
            if isinstance(item, AgentMessageCompleted):
                await asyncio.sleep(0.001)
            await super().put(item)

    async def exercise() -> list:
        runtime = AgentRuntimeProcess(
            _config(tmp_path, "burst-exit", max_jsonl_bytes=1_048_576)
        )
        runtime._events_queue = SlowRuntimeEventQueue()
        await runtime.initialize()
        thread = await runtime.start_thread(
            model="MiniMax-M3",
            model_provider="traceusb_gateway",
            base_instructions="Use TraceUSB MCP tools.",
        )
        await runtime.start_turn(thread.thread_id, "继续调查")
        events = await _drain_events(runtime)
        await runtime.close()
        return events

    events = asyncio.run(exercise())

    messages = [event for event in events if isinstance(event, AgentMessageCompleted)]
    assert [event.item_id for event in messages] == [f"message-{index}" for index in range(200)]
    assert any(isinstance(event, TurnCompleted) for event in events)
    assert isinstance(events[-1], ProcessExited)
    assert events[-1].return_code == 0
    assert events[-1].expected is False


@pytest.mark.parametrize(
    "mode,expected_code",
    [
        ("malformed", "runtime_jsonl_malformed"),
        ("invalid-utf8", "runtime_jsonl_utf8"),
        ("oversized", "runtime_jsonl_oversized"),
        ("partial-eof", "runtime_jsonl_partial_eof"),
        ("eof", "runtime_stdout_eof"),
        ("server-request", "runtime_request_unsupported"),
    ],
)
def test_protocol_faults_fail_closed(
    tmp_path: Path, mode: str, expected_code: str
) -> None:
    async def exercise():
        runtime = AgentRuntimeProcess(
            _config(
                tmp_path,
                mode,
                max_jsonl_bytes=256 if mode == "oversized" else 4_096,
            )
        )
        with pytest.raises(RuntimeProtocolFailure):
            await runtime.initialize()
        await runtime.close()
        return await _drain_events(runtime)

    events = asyncio.run(exercise())

    errors = [event for event in events if isinstance(event, ProtocolError)]
    assert [event.code for event in errors] == [expected_code]
    assert errors[0].fatal is True
    assert isinstance(events[-1], ProcessExited)
    assert events[-1].expected is False


def test_nonzero_exit_has_bounded_system_secret_safe_stderr_tail(tmp_path: Path) -> None:
    async def exercise():
        runtime = AgentRuntimeProcess(
            _config(
                tmp_path,
                "nonzero",
                max_stderr_bytes=512,
                system_secret_values=("x",),
            )
        )
        with pytest.raises(RuntimeProtocolFailure) as exc_info:
            await runtime.initialize()
        await runtime.close()
        return exc_info.value, await _drain_events(runtime)

    failure, events = asyncio.run(exercise())

    assert failure.code == "runtime_exit_nonzero"
    error = next(event for event in events if isinstance(event, ProtocolError))
    exited = next(event for event in events if isinstance(event, ProcessExited))
    combined = error.detail + exited.stderr_tail
    assert "MiniMax_API_KEY" not in combined
    assert "runtime-value" not in combined
    assert "TRACEUSB_MCP_CAPABILITY" not in combined
    assert "cap-secret" not in combined
    assert "customer_password=keep" in combined
    assert "customer_token=keep-tail" in combined
    assert len(exited.stderr_tail.encode("utf-8")) <= 512
    assert exited.return_code == 7
    assert exited.expected is False


def test_stderr_tail_redacts_known_secret_crossing_visible_boundary(tmp_path: Path) -> None:
    secret = "S" * 300

    async def exercise():
        runtime = AgentRuntimeProcess(
            _config(
                tmp_path,
                "secret-boundary",
                max_stderr_bytes=128,
                system_secret_values=(secret,),
            )
        )
        with pytest.raises(RuntimeProtocolFailure):
            await runtime.initialize()
        await runtime.close()
        return await _drain_events(runtime)

    events = asyncio.run(exercise())

    error = next(event for event in events if isinstance(event, ProtocolError))
    exited = next(event for event in events if isinstance(event, ProcessExited))
    combined = error.detail + exited.stderr_tail
    assert "S" * 32 not in combined
    assert "MiniMax_API_KEY" not in combined
    assert "customer_token=keep-tail" in combined
    assert len(exited.stderr_tail.encode("utf-8")) <= 128


def test_calls_before_initialize_fail_without_spawning(tmp_path: Path) -> None:
    async def exercise() -> None:
        runtime = AgentRuntimeProcess(_config(tmp_path, "happy"))
        with pytest.raises(RuntimeProtocolFailure) as exc_info:
            await runtime.resume_thread("thread-1")
        assert exc_info.value.code == "runtime_not_initialized"
        assert runtime.pid is None

    asyncio.run(exercise())


def test_second_event_consumer_is_rejected(tmp_path: Path) -> None:
    async def exercise() -> None:
        runtime = AgentRuntimeProcess(_config(tmp_path, "happy"))
        await runtime.initialize()
        await runtime.close()
        await _drain_events(runtime)
        with pytest.raises(RuntimeError, match="already has a consumer"):
            await _drain_events(runtime)

    asyncio.run(exercise())
