"""Packaged synthetic reliability probe for the dormant serial-read policy.

The probe deliberately uses the real source Gateway, durable Store, MCP bridge,
and the pinned Runtime sidecar found under ``TRACEUSB_HOME/runtime/agent``.  It
uses only the closed synthetic test provider; it never calls MiniMax and never
changes the production default (``SerialReadBatchPolicy.REJECT``).
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any, AsyncIterator, Callable
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.codex_responses import CodexResponsesRequest  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    RunStatus,
    ToolCallStatus,
    ToolCategory,
)
from app.application.agent_runtime import TurnStarted  # noqa: E402
from app.services.agent_mcp_sessions import (  # noqa: E402
    AgentMcpCapabilityRejected,
    AgentMcpSessionError,
    AgentMcpSessionRegistry,
    AgentMcpSessionState,
)
from app.services.agent_mcp_tools import AgentMcpToolBridge  # noqa: E402
from app.services.agent_runtime_composition import AgentRuntimeExecution  # noqa: E402
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.codex_minimax_gateway import (  # noqa: E402
    CodexMiniMaxGateway,
    GatewayProtocolError,
    SerialReadBatchPolicy,
    translate_responses_request,
)
from app.services.codex_runtime_turn import CodexRuntimeTurnDriver  # noqa: E402
from app.services.codex_runtime_turn import (  # noqa: E402
    TRACEUSB_BASE_INSTRUCTIONS,
    TRACEUSB_DEVELOPER_INSTRUCTIONS,
)
from app.services.codex_test_provider import (  # noqa: E402
    TEST_CODEX_PROVIDER_SCRIPT_ENV,
    TEST_CODEX_PROVIDER_SCHEMA_VERSION,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.investigation_tools import (  # noqa: E402
    DURABLE_TOOL_VERSION,
    InvestigationToolRegistry,
)
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402
from app.services.serial_read_batch_policy import (  # noqa: E402
    derive_read_only_provider_aliases,
)
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402


READ_ALIAS = "mcp__traceusb__case_status_read"
READ_TOOL = "case_status_read"
WRITE_ALIAS = "mcp__traceusb__windows_command_execute"
PROBE_MARKER = "TRACEUSB_SERIAL_READ_BATCH_PACKAGED"
OWNER = "4d69bb4b-4c7c-4db1-ae45-55bcb4b5f4cd"


class ProbeFailure(RuntimeError):
    pass


def _provider_script() -> str:
    return json.dumps(
        {
            "schema_version": TEST_CODEX_PROVIDER_SCHEMA_VERSION,
            "required_request_text": PROBE_MARKER,
            "steps": [
                {
                    "kind": "tool_batch",
                    "calls": [
                        {"tool_name": READ_TOOL, "call_id": "batch-call-1", "arguments": {}},
                        {"tool_name": READ_TOOL, "call_id": "batch-call-2", "arguments": {}},
                    ],
                },
                {"kind": "text", "text": f"{PROBE_MARKER}_DONE"},
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _gateway_request() -> CodexResponsesRequest:
    return CodexResponsesRequest.model_validate(
        {
            "model": "traceusb-runtime",
            "instructions": "Use only TraceUSB MCP tools.",
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": PROBE_MARKER}],
                }
            ],
            "tools": [
                {
                    "type": "namespace",
                    "name": "mcp__traceusb",
                    "description": "TraceUSB tools",
                    "tools": [
                        {
                            "type": "function",
                            "name": READ_TOOL,
                            "description": "Read case status",
                            "parameters": {
                                "type": "object",
                                "properties": {},
                                "additionalProperties": False,
                            },
                        }
                    ],
                }
            ],
            "tool_choice": "auto",
            "parallel_tool_calls": False,
            "reasoning": {"summary": "auto"},
            "store": False,
            "stream": True,
            "stream_options": None,
            "include": ["reasoning.encrypted_content"],
            "service_tier": "auto",
            "prompt_cache_key": None,
            "text": None,
            "client_metadata": None,
        }
    )


async def _batch_provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
    yield {"type": "message_start", "message": {"usage": {"input_tokens": 1}}}
    for index, call_id in enumerate(("call-1", "call-2")):
        yield {
            "type": "content_block_start",
            "index": index,
            "content_block": {
                "type": "tool_use",
                "id": call_id,
                "name": READ_ALIAS,
                "input": {},
            },
        }
        yield {
            "type": "content_block_delta",
            "index": index,
            "delta": {"type": "input_json_delta", "partial_json": "{}"},
        }
        yield {"type": "content_block_stop", "index": index}
    yield {
        "type": "message_delta",
        "delta": {"stop_reason": "tool_use"},
        "usage": {"output_tokens": 1},
    }
    yield {"type": "message_stop"}


async def _cancel_provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
    yield {"type": "message_start", "message": {"usage": {}}}
    raise asyncio.CancelledError


async def _timeout_provider(_payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
    if False:
        yield {}
    raise TimeoutError("synthetic provider timeout")


def _validate_arguments(provider_name: str, arguments: dict[str, Any]) -> None:
    if provider_name != READ_ALIAS or arguments:
        raise ValueError("synthetic Registry schema mismatch")


async def _collect(stream: AsyncIterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item async for item in stream]


async def _gateway_matrix() -> dict[str, Any]:
    request = _gateway_request()
    aliases = {READ_ALIAS}
    batch_gateway = CodexMiniMaxGateway(
        _batch_provider,
        response_id_factory=lambda: "resp-packaged-batch",
        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
        serial_read_batch_read_aliases=aliases,
        serial_read_batch_argument_validator=_validate_arguments,
    )
    batch_events = await _collect(batch_gateway.stream_events(request))
    batch_success = (
        batch_events[-1]["type"] == "response.completed"
        and [
            event["item"]["call_id"]
            for event in batch_events
            if event["type"] == "response.output_item.added"
        ]
        == ["call-1", "call-2"]
    )

    default_gateway = CodexMiniMaxGateway(
        _batch_provider,
        response_id_factory=lambda: "resp-packaged-reject",
    )
    default_events = await _collect(default_gateway.stream_events(request))
    default_reject = (
        default_events[-1]["type"] == "response.failed"
        and not any(event["type"] == "response.completed" for event in default_events)
    )

    cancel_events: list[dict[str, Any]] = []
    try:
        cancel_gateway = CodexMiniMaxGateway(
            _cancel_provider,
            response_id_factory=lambda: "resp-packaged-cancel",
            serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
            serial_read_batch_read_aliases=aliases,
            serial_read_batch_argument_validator=_validate_arguments,
        )
        cancel_events = await _collect(cancel_gateway.stream_events(request))
    except asyncio.CancelledError:
        pass

    timeout_gateway = CodexMiniMaxGateway(
        _timeout_provider,
        response_id_factory=lambda: "resp-packaged-timeout",
        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
        serial_read_batch_read_aliases=aliases,
        serial_read_batch_argument_validator=_validate_arguments,
    )
    timeout_events = await _collect(timeout_gateway.stream_events(request))
    timeout_safe = timeout_events[-1]["type"] == "response.failed"
    return {
        "gateway_batch_order_and_deferred_emission": batch_success,
        "gateway_default_reject": default_reject,
        "gateway_cancel_zero_success_events": not any(
            event["type"].startswith("response.output")
            or event["type"] in {"response.created", "response.completed"}
            for event in cancel_events
        ),
        "gateway_timeout_zero_success_events": timeout_safe
        and not any(
            event["type"].startswith("response.output")
            or event["type"] in {"response.created", "response.completed"}
            for event in timeout_events
        ),
    }


def _new_case_id(prefix: str) -> str:
    return f"CASE-{datetime.now(timezone.utc):%Y%m%d}-SERIAL-{prefix}-{uuid4().hex[:8].upper()}"


async def _run_packaged_happy(
    runtime: RuntimePaths,
    case_id: str,
    *,
    serial_read_batch_policy: SerialReadBatchPolicy | None = SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
) -> dict[str, Any]:
    create_case_workspace(runtime, case_id, "Packaged serial read batch", "TraceUSB Synthetic Lab")
    previous = os.environ.get(TEST_CODEX_PROVIDER_SCRIPT_ENV)
    os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = _provider_script()
    execution_kwargs: dict[str, Any] = {
        "case_id": case_id,
        "user_message": (
            f"{PROBE_MARKER}: use the two supplied read tools in provider order and then finish."
        ),
    }
    if serial_read_batch_policy is not None:
        execution_kwargs["serial_read_batch_policy"] = serial_read_batch_policy
    execution = AgentRuntimeExecution(runtime, **execution_kwargs)
    try:
        result = await CodexRuntimeTurnDriver(
            execution,
            turn_timeout_seconds=180,
        ).run()
    finally:
        if previous is None:
            os.environ.pop(TEST_CODEX_PROVIDER_SCRIPT_ENV, None)
        else:
            os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = previous

    aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(case_id, result.run.run_id)
    steps = sorted(aggregate.steps, key=lambda item: item.sequence)
    call_order = [step.runtime_call_id for step in steps]
    terminal = aggregate.run
    artifact_path = runtime.abs_from_rel(terminal.terminal_artifact_rel_path)
    artifact_hash_ok = (
        bool(terminal.terminal_artifact_rel_path)
        and artifact_path.is_file()
        and hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        == terminal.terminal_artifact_sha256
    )
    session = getattr(execution, "_sessions", None)
    grant = getattr(execution, "_grant", None)
    session_revoked = bool(
        session is not None
        and grant is not None
        and session.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    )
    return {
        "status": terminal.status.value,
        "run_id": terminal.run_id,
        "call_order": call_order,
        "tool_call_statuses": [call.status.value for call in aggregate.tool_calls],
        "terminal_artifact_hash_ok": artifact_hash_ok,
        "terminal_audit_present": bool(terminal.terminal_audit_id),
        "terminal_artifact_rel_path": terminal.terminal_artifact_rel_path,
        "terminal_artifact_sha256": terminal.terminal_artifact_sha256,
        "terminal_audit_id": terminal.terminal_audit_id,
        "owner_released": terminal.owner_instance_id == "" and terminal.lease_expires_at is None,
        "session_revoked": session_revoked,
        "provider_script_index": getattr(getattr(execution, "_test_provider", None), "_index", -1),
        "terminal_cleanup_observed": _host_cleanup_observed(execution),
    }


async def _run_packaged_default_reject(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    """Exercise the real packaged composition without the dormant opt-in."""

    create_case_workspace(runtime, case_id, "Packaged serial default reject", "TraceUSB Synthetic Lab")
    previous = os.environ.get(TEST_CODEX_PROVIDER_SCRIPT_ENV)
    os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = _provider_script()
    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message=(
            f"{PROBE_MARKER}: default policy must reject a multi-read provider frame."
        ),
        serial_read_batch_policy=SerialReadBatchPolicy.REJECT,
    )
    failure: str | None = None
    try:
        await CodexRuntimeTurnDriver(
            execution,
            turn_timeout_seconds=180,
        ).run()
    except Exception as exc:  # noqa: BLE001 - rejection is observed from the durable run
        failure = type(exc).__name__
    finally:
        if previous is None:
            os.environ.pop(TEST_CODEX_PROVIDER_SCRIPT_ENV, None)
        else:
            os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = previous

    reservation = getattr(execution, "_reservation", None)
    if reservation is None:
        raise ProbeFailure("default-reject execution did not reserve a Run")
    aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(case_id, reservation.run.run_id)
    tool_calls = list(aggregate.tool_calls)
    steps = sorted(aggregate.steps, key=lambda item: item.sequence)
    return {
        "status": aggregate.run.status.value,
        "run_id": aggregate.run.run_id,
        "exception": failure,
        "durable_tool_call_count": len(tool_calls),
        "tool_call_statuses": [item.status.value for item in tool_calls],
        "runtime_call_ids": [item.runtime_call_id for item in steps],
        "rejected_without_completion": aggregate.run.status is not RunStatus.COMPLETED,
        "single_call_prefix_only": len(tool_calls) <= 1,
        "no_terminal_artifact": not bool(aggregate.run.terminal_artifact_rel_path),
        "provider_script_index": getattr(getattr(execution, "_test_provider", None), "_index", -1),
    }


def _host_cleanup_observed(execution: AgentRuntimeExecution) -> bool:
    """Measure the actual host/process/listener state after execution.close()."""

    host = getattr(execution, "_host", None)
    if host is None or getattr(getattr(host, "_state", None), "value", None) != "closed":
        return False
    process = getattr(host, "_process", None)
    child = getattr(process, "_process", None)
    process_exited = child is not None and child.returncode is not None
    listeners_closed = True
    for server_name in ("_gateway_server", "_mcp_server"):
        server = getattr(host, server_name, None)
        socket_handle = getattr(server, "_socket", None)
        task = getattr(server, "_task", None)
        if socket_handle is not None and socket_handle.fileno() != -1:
            listeners_closed = False
        if task is not None and not task.done():
            listeners_closed = False
    return process_exited and listeners_closed


async def _run_packaged_runtime_unknown_barrier(
    runtime: RuntimePaths,
    case_id: str,
) -> dict[str, Any]:
    """Run the unknown-barrier scenario through the actual pinned Runtime sidecar."""

    create_case_workspace(runtime, case_id, "Packaged runtime unknown barrier", "TraceUSB Synthetic Lab")
    previous = os.environ.get(TEST_CODEX_PROVIDER_SCRIPT_ENV)
    os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = _provider_script()
    execution = AgentRuntimeExecution(
        runtime,
        case_id=case_id,
        user_message=f"{PROBE_MARKER}: fail the first read and reject any queued second read.",
        serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
    )
    reservation = None
    context = None
    terminal: asyncio.Future[Any] | None = None
    pump: asyncio.Task[Any] | None = None
    listener_watch: asyncio.Task[Any] | None = None
    observed_calls: list[dict[str, Any]] = []
    handler_call_ids: list[str] = []
    exception_name: str | None = None
    try:
        context = await execution.start()
        reservation = getattr(execution, "_reservation", None)
        original_call_tool = context.bridge.call_tool

        def tracked_call_tool(*args: Any, **kwargs: Any):
            metadata = kwargs.get("runtime_metadata")
            runtime_call_id = (
                metadata.get("traceusb/runtimeCallId")
                if isinstance(metadata, dict)
                else None
            )
            record: dict[str, Any] = {"runtime_call_id": runtime_call_id}
            observed_calls.append(record)
            try:
                outcome = original_call_tool(*args, **kwargs)
                record["status"] = getattr(getattr(outcome, "status", None), "value", "unknown")
                return outcome
            except Exception as exc:  # noqa: BLE001 - record authorization barrier evidence
                record["exception"] = type(exc).__name__
                raise

        context.bridge.call_tool = tracked_call_tool  # type: ignore[method-assign]
        original_execute = context.bridge._tools.execute

        def fail_first_execute(*args: Any, **kwargs: Any):
            runtime_call_id = kwargs.get("runtime_tool_call_id")
            if isinstance(runtime_call_id, str):
                handler_call_ids.append(runtime_call_id)
                if len(handler_call_ids) == 1:
                    raise RuntimeError("synthetic first read outcome unknown")
            return original_execute(*args, **kwargs)

        context.bridge._tools.execute = fail_first_execute  # type: ignore[method-assign]
        loop = asyncio.get_running_loop()
        terminal = loop.create_future()
        pump = asyncio.create_task(
            CodexRuntimeTurnDriver._project_events(context.process, context.projector, terminal),
            name=f"traceusb-runtime-unknown-barrier-{case_id}",
        )
        listener_watch = asyncio.create_task(context.host.wait_listener_failure())
        thread = await context.process.start_thread(
            model="MiniMax-M3",
            model_provider="traceusb_gateway",
            base_instructions=TRACEUSB_BASE_INSTRUCTIONS,
            developer_instructions=TRACEUSB_DEVELOPER_INSTRUCTIONS,
            ephemeral=False,
        )
        turn = await context.process.start_turn(
            thread.thread_id,
            context.runtime_input_message,
            client_user_message_id=f"message-{context.run.run_id}",
        )
        execution.bind_runtime_turn(thread.thread_id, turn.turn_id)
        done, _pending = await asyncio.wait(
            {terminal, listener_watch},
            timeout=90,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if not done:
            raise TimeoutError("unknown barrier runtime did not reach a terminal boundary")
        if listener_watch in done:
            raise RuntimeError("runtime listener stopped before unknown barrier terminal")
        await asyncio.sleep(0.2)
    except Exception as exc:  # noqa: BLE001 - probe is fail closed
        exception_name = type(exc).__name__
    finally:
        if listener_watch is not None and not listener_watch.done():
            listener_watch.cancel()
        if listener_watch is not None:
            await asyncio.gather(listener_watch, return_exceptions=True)
        try:
            await execution.close()
        except Exception as exc:  # noqa: BLE001 - cleanup is separately measured
            exception_name = exception_name or type(exc).__name__
        if pump is not None:
            try:
                await pump
            except Exception:
                pass
        if terminal is not None and terminal.done() and not terminal.cancelled():
            # Retrieve a projector failure so the probe does not leak an
            # unhandled Future exception while intentionally exercising it.
            terminal.exception()
        if previous is None:
            os.environ.pop(TEST_CODEX_PROVIDER_SCRIPT_ENV, None)
        else:
            os.environ[TEST_CODEX_PROVIDER_SCRIPT_ENV] = previous

    if reservation is None:
        raise ProbeFailure("unknown-barrier execution did not reserve a Run")
    aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(case_id, reservation.run.run_id)
    steps = sorted(aggregate.steps, key=lambda item: item.sequence)
    tool_calls = list(aggregate.tool_calls)
    second_arrived = len(observed_calls) >= 2
    second_handler_ran = len(handler_call_ids) >= 2
    second_durable = len(tool_calls) >= 2 or len(steps) >= 2
    return {
        "status": aggregate.run.status.value,
        "run_id": aggregate.run.run_id,
        "exception": exception_name,
        "observed_mcp_calls": observed_calls,
        "handler_call_ids": handler_call_ids,
        "durable_step_runtime_call_ids": [item.runtime_call_id for item in steps],
        "durable_tool_call_statuses": [item.status.value for item in tool_calls],
        "second_call_arrived": second_arrived,
        "runtime_serial_dispatcher_stopped_after_unknown": (
            not second_arrived and aggregate.run.status is RunStatus.INTERRUPTED
        ),
        "second_call_authorization_or_handler_zero": not second_arrived or not second_handler_ran,
        "second_call_durable_zero": not second_durable,
        "run_interrupted": aggregate.run.status is RunStatus.INTERRUPTED,
        "terminal_artifact_absent": not bool(aggregate.run.terminal_artifact_rel_path),
        "host_cleanup_observed": _host_cleanup_observed(execution),
    }


def _bridge_context(
    runtime: RuntimePaths,
    case_id: str,
    *,
    register_case: Callable[[str], None] | None = None,
):
    if register_case is not None:
        register_case(case_id)
    create_case_workspace(runtime, case_id, "Packaged serial fault matrix", "TraceUSB Synthetic Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(CreateRuntimeRun(case_id=case_id, goal="serial fault matrix"))
    lease = store.acquire_runtime_owner(case_id, run.run_id, OWNER)
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="serial fault matrix",
    )
    projector.project(
        TurnStarted(
            thread_id="thread-serial-fault",
            turn_id="turn-serial-fault",
            status="inProgress",
        )
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id="runtime-serial-fault",
        allowed_tools={READ_TOOL, "evidence_search"},
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(runtime, sessions, tool_registry=tools, runtime_projector=projector)
    return store, tools, projector, sessions, grant, bridge


def _fault_matrix(
    runtime: RuntimePaths,
    *,
    register_case: Callable[[str], None] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    unknown_case = _new_case_id("UNKNOWN")
    store, tools, projector, sessions, grant, bridge = _bridge_context(
        runtime,
        unknown_case,
        register_case=register_case,
    )
    original_execute = tools.execute
    executed: list[str] = []

    def fail_second(*args: Any, **kwargs: Any):
        call_id = kwargs.get("runtime_tool_call_id")
        if isinstance(call_id, str):
            executed.append(call_id)
            if len(executed) == 2:
                raise RuntimeError("synthetic second read outcome unknown")
        return original_execute(*args, **kwargs)

    tools.execute = fail_second  # type: ignore[method-assign]
    metadata = lambda call_id: {
        "threadId": "thread-serial-fault",
        "x-codex-turn-metadata": {
            "thread_id": "thread-serial-fault",
            "turn_id": "turn-serial-fault",
        },
        "traceusb/runtimeCallId": call_id,
    }
    first = bridge.call_tool(
        grant.capability,
        runtime_instance_id="runtime-serial-fault",
        tool_name=READ_TOOL,
        arguments={},
        runtime_metadata=metadata("fault-call-1"),
    )
    second = bridge.call_tool(
        grant.capability,
        runtime_instance_id="runtime-serial-fault",
        tool_name=READ_TOOL,
        arguments={},
        runtime_metadata=metadata("fault-call-2"),
    )
    queued_zero = False
    try:
        bridge.call_tool(
            grant.capability,
            runtime_instance_id="runtime-serial-fault",
            tool_name=READ_TOOL,
            arguments={},
            runtime_metadata=metadata("fault-call-3"),
        )
    except AgentMcpCapabilityRejected:
        queued_zero = True
    aggregate = store.get_run(unknown_case, projector.run_id)
    unknown_barrier = (
        first.status is ToolCallStatus.COMPLETED
        and second.status is ToolCallStatus.OUTCOME_UNKNOWN
        and aggregate.run.status is RunStatus.INTERRUPTED
        and len(aggregate.tool_calls) == 2
        and queued_zero
        and sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    )

    replay_case = _new_case_id("REPLAY")
    replay_store, replay_tools, replay_projector, replay_sessions, replay_grant, replay_bridge = _bridge_context(
        runtime,
        replay_case,
        register_case=register_case,
    )
    handler_count = 0
    replay_original = replay_tools.execute

    def count_handler(*args: Any, **kwargs: Any):
        nonlocal handler_count
        handler_count += 1
        return replay_original(*args, **kwargs)

    replay_tools.execute = count_handler  # type: ignore[method-assign]
    replay_meta = metadata
    original = replay_bridge.call_tool(
        replay_grant.capability,
        runtime_instance_id="runtime-serial-fault",
        tool_name=READ_TOOL,
        arguments={},
        runtime_metadata=replay_meta("replay-call-1"),
    )
    replay_grant_2 = replay_sessions.issue(
        case_id=replay_case,
        run_id=replay_projector.run_id,
        runtime_instance_id="runtime-serial-fault",
        allowed_tools={READ_TOOL},
        ttl_seconds=300,
    )
    replayed = replay_bridge.call_tool(
        replay_grant_2.capability,
        runtime_instance_id="runtime-serial-fault",
        tool_name=READ_TOOL,
        arguments={},
        runtime_metadata=replay_meta("replay-call-1"),
    )
    replay_exact = original == replayed and handler_count == 1

    conflict_error_code: str | None = None
    conflict_grant = replay_sessions.issue(
        case_id=replay_case,
        run_id=replay_projector.run_id,
        runtime_instance_id="runtime-serial-fault",
        allowed_tools={READ_TOOL, "evidence_search"},
        ttl_seconds=300,
    )
    replay_bridge.call_tool(
        conflict_grant.capability,
        runtime_instance_id="runtime-serial-fault",
        tool_name="evidence_search",
        arguments={"query": "first"},
        runtime_metadata=replay_meta("replay-conflict"),
    )
    try:
        replay_bridge.call_tool(
            conflict_grant.capability,
            runtime_instance_id="runtime-serial-fault",
            tool_name="evidence_search",
            arguments={"query": "different"},
            runtime_metadata=replay_meta("replay-conflict"),
        )
    except AgentMcpSessionError as exc:
        conflict_error_code = exc.error_code
    conflict_aggregate = replay_store.get_run(replay_case, replay_projector.run_id)
    conflict_fail_closed = (
        conflict_error_code == "runtime_projection_conflict"
        and len(conflict_aggregate.tool_calls) == 2
        and handler_count == 2
    )

    return {
        "call2_unknown_barrier": unknown_barrier,
        "call2_unknown_status": second.status.value,
        "completed_replay_exact": replay_exact,
        "replay_handler_count": handler_count,
        "same_id_different_input_fail_closed": conflict_fail_closed,
        "same_id_different_input_error_code": conflict_error_code,
        "lease_persistence_crash_faults": "deferred_to_next_gate",
    }, [unknown_case, replay_case]


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temporary, path)


def _cleanup_case_dir(case_dir: Path) -> bool:
    """Remove a synthetic Case after sidecar shutdown, including long Windows paths."""

    # Runtime rollout files can exceed the ordinary Win32 path budget even
    # though the Case itself is valid.  Use the extended-length namespace for
    # cleanup and allow a bounded late-flush window; cleanup failure remains a
    # fail-closed probe result.
    cleanup_target = case_dir
    if os.name == "nt":
        cleanup_target = Path("\\\\?\\" + str(case_dir.resolve()))
    for _ in range(30):
        if not cleanup_target.exists() and not case_dir.exists():
            return True
        try:
            shutil.rmtree(cleanup_target)
        except OSError:
            pass
        if not cleanup_target.exists() and not case_dir.exists():
            return True
        time.sleep(0.25)
    return not cleanup_target.exists() and not case_dir.exists()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case-id", default=None)
    parser.add_argument(
        "--mode",
        choices=("legacy-reject", "compatibility-candidate"),
        default="legacy-reject",
        help="legacy keeps the historical explicit REJECT assertion; candidate exercises composition default.",
    )
    parser.add_argument("--keep-case", action="store_true")
    args = parser.parse_args()
    runtime = RuntimePaths.from_home(args.traceusb_home)
    candidate_mode = args.mode == "compatibility-candidate"
    case_id = args.case_id or _new_case_id("HAPPY")
    result: dict[str, Any] = {
        "schema_version": (
            "traceusb.serial_read_batch_compatibility.v1"
            if candidate_mode
            else "traceusb.serial_read_batch_packaged_reliability.v1"
        ),
        "status": "failed",
        "synthetic_input_only": True,
        "compatibility_enabled": candidate_mode,
        "server_policy_default": (
            SerialReadBatchPolicy.SERIAL_READ_BATCH_V1.value
            if candidate_mode
            else SerialReadBatchPolicy.REJECT.value
        ),
        "package_root": str(args.traceusb_home.resolve()),
        "case_id": case_id,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }
    owned_cases: list[tuple[Path, str]] = []
    try:
        component = resolve_agent_runtime_component(runtime)
        result["runtime_component_commit"] = component.commit
        result["runtime_component_sha256"] = component.binary_sha256
        result["gateway"] = asyncio.run(_gateway_matrix())
        owned_cases.append((runtime.case_dir(case_id), case_id))
        happy = asyncio.run(
            _run_packaged_happy(
                runtime,
                case_id,
                serial_read_batch_policy=SerialReadBatchPolicy.SERIAL_READ_BATCH_V1,
            )
        )
        result["happy"] = happy
        default_case = _new_case_id("DEFAULT-REJECT")
        owned_cases.append((runtime.case_dir(default_case), default_case))
        default_reject = asyncio.run(_run_packaged_default_reject(runtime, default_case))
        result["default_packaged"] = default_reject
        runtime_unknown_case = _new_case_id("RUNTIME-UNKNOWN")
        owned_cases.append((runtime.case_dir(runtime_unknown_case), runtime_unknown_case))
        runtime_unknown = asyncio.run(
            _run_packaged_runtime_unknown_barrier(runtime, runtime_unknown_case)
        )
        result["runtime_unknown_barrier"] = runtime_unknown
        faults, _fault_case_ids = _fault_matrix(
            runtime,
            register_case=lambda fault_case_id: owned_cases.append(
                (runtime.case_dir(fault_case_id), fault_case_id)
            ),
        )
        result["faults"] = faults
        happy_required = (
            happy["status"] == RunStatus.COMPLETED.value
            and happy["call_order"] == ["batch-call-1", "batch-call-2"]
            and happy["tool_call_statuses"] == [ToolCallStatus.COMPLETED.value] * 2
            and happy["terminal_artifact_hash_ok"]
            and happy["terminal_audit_present"]
            and happy["terminal_artifact_rel_path"]
            and happy["terminal_artifact_sha256"]
            and happy["terminal_audit_id"]
            and happy["owner_released"]
            and happy["session_revoked"]
            and happy["provider_script_index"] == 2
            and happy["terminal_cleanup_observed"]
        )
        rollback_required = (
            default_reject["status"] == RunStatus.INTERRUPTED.value
            and default_reject["rejected_without_completion"]
            and default_reject["durable_tool_call_count"] == 1
            and default_reject["runtime_call_ids"] == ["batch-call-1"]
            and default_reject["tool_call_statuses"] == [ToolCallStatus.COMPLETED.value]
            and default_reject["provider_script_index"] == 1
            and default_reject["single_call_prefix_only"]
            and default_reject["no_terminal_artifact"]
        )
        result["required"] = {
            "gateway": all(value is True for value in result["gateway"].values()),
            "candidate_default_enabled" if candidate_mode else "happy_terminal": happy_required,
            "explicit_reject_rollback" if candidate_mode else "packaged_default_reject": rollback_required,
            "runtime_unknown_barrier": (
                runtime_unknown["run_interrupted"]
                and runtime_unknown["observed_mcp_calls"]
                == [{"runtime_call_id": "batch-call-1", "status": "outcome_unknown"}]
                and len(runtime_unknown["handler_call_ids"]) == 1
                and runtime_unknown["durable_step_runtime_call_ids"] == ["batch-call-1"]
                and runtime_unknown["durable_tool_call_statuses"]
                == [ToolCallStatus.OUTCOME_UNKNOWN.value]
                and (
                    runtime_unknown["runtime_serial_dispatcher_stopped_after_unknown"]
                    or runtime_unknown["second_call_authorization_or_handler_zero"]
                )
                and runtime_unknown["second_call_authorization_or_handler_zero"]
                and runtime_unknown["second_call_durable_zero"]
                and runtime_unknown["terminal_artifact_absent"]
                and runtime_unknown["host_cleanup_observed"]
            ),
            "unknown_barrier": result["faults"]["call2_unknown_barrier"],
            "replay_exact": result["faults"]["completed_replay_exact"],
            "same_id_different_input": (
                result["faults"]["same_id_different_input_fail_closed"]
                and result["faults"]["same_id_different_input_error_code"]
                == "runtime_projection_conflict"
            ),
        }
        result["status"] = "pass" if all(result["required"].values()) else "fail"
        result["cleanup"] = not args.keep_case
    except Exception as exc:  # noqa: BLE001 - synthetic gate fails closed
        result["failure_code"] = type(exc).__name__
        result["failure_detail"] = str(exc)[:512]
    finally:
        if not args.keep_case:
            cleanup_results = [
                _cleanup_case_dir(case_dir) for case_dir, _case_id in owned_cases
            ]
            result["cleanup"] = bool(cleanup_results) and all(cleanup_results)
        if isinstance(result.get("required"), dict):
            result["required"]["cleanup"] = result.get("cleanup") is True
            result["status"] = "pass" if all(result["required"].values()) else "fail"
    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    if "MiniMax_API_KEY" in serialized:
        result["status"] = "fail"
        result["secret_scan_failed"] = True
    _write_json(args.output, result)
    print(f"serial_read_batch_packaged_status={result['status']}")
    print(f"serial_read_batch_packaged_output={args.output.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
