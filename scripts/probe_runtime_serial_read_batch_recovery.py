"""Deterministic durable-recovery matrix for the dormant serial-read candidate.

This probe composes the existing Store/Projector/MCP seams and one real pinned
Runtime sidecar scenario.  It is synthetic-only and deliberately does not
enable the production Gateway compatibility default or call MiniMax.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Callable
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import app.services.runtime_event_projector as projector_service  # noqa: E402
from app.application.agent_runtime import (  # noqa: E402
    AgentMessageCompleted,
    TurnCompleted,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    RuntimeCallDecision,
    RunStatus,
    ToolCallStatus,
)
from app.services.agent_mcp_sessions import (  # noqa: E402
    AgentMcpCapabilityRejected,
    AgentMcpSessionState,
)
from app.services.investigation_store import (  # noqa: E402
    RunConflict,
    SQLiteRuntimeProjectionStore,
)
from app.services.investigation_tools import InvestigationToolRegistry  # noqa: E402
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402
from probe_runtime_serial_read_batch_packaged import (  # noqa: E402
    READ_TOOL,
    _bridge_context,
    _cleanup_case_dir,
    _new_case_id,
    _run_packaged_runtime_unknown_barrier,
)
from app.services.agent_runtime_config import resolve_agent_runtime_component  # noqa: E402


SCHEMA_VERSION = "traceusb.serial_read_batch_durable_recovery.v1"
# ``_bridge_context`` is the shared fixture seam used by the packaged
# candidate; keep its server-owned binding identifiers exact.
RUNTIME_INSTANCE_ID = "runtime-serial-fault"
THREAD_ID = "thread-serial-fault"
TURN_ID = "turn-serial-fault"


class ProbeFailure(RuntimeError):
    pass


def _metadata(call_id: str) -> dict[str, Any]:
    return {
        "threadId": THREAD_ID,
        "x-codex-turn-metadata": {"thread_id": THREAD_ID, "turn_id": TURN_ID},
        "traceusb/runtimeCallId": call_id,
    }


def _read(bridge: Any, grant: Any, call_id: str) -> Any:
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name=READ_TOOL,
        arguments={},
        runtime_metadata=_metadata(call_id),
    )


def _artifact_path(runtime: RuntimePaths, case_id: str, run_id: str) -> Path:
    return runtime.cases_root / case_id / "ai" / "agent" / f"AGTURN-{run_id}.json"


def _pending_path(runtime: RuntimePaths, case_id: str, run_id: str) -> Path:
    return runtime.cases_root / case_id / "ai" / "runtime" / "pending" / f"AGTURN-{run_id}.json"


def _audit_mirror_count(runtime: RuntimePaths, case_id: str, audit_id: str) -> int:
    path = runtime.cases_root / case_id / "audit.log"
    if not path.is_file():
        return 0
    return sum(audit_id in line for line in path.read_text(encoding="utf-8").splitlines())


CaseRegistrar = Callable[[str], None]


def _call1_completion_failure(
    runtime: RuntimePaths,
    *,
    register_case: CaseRegistrar | None = None,
) -> tuple[dict[str, Any], str]:
    case_id = _new_case_id("REC-CALL1")
    if register_case is not None:
        register_case(case_id)
    store, _tools, projector, sessions, grant, bridge = _bridge_context(runtime, case_id)
    original = projector.complete_runtime_call
    calls = 0

    def fail_once(*args: Any, **kwargs: Any):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("synthetic call1 completion persistence failure")
        return original(*args, **kwargs)

    projector.complete_runtime_call = fail_once  # type: ignore[method-assign]
    first = _read(bridge, grant, "recovery-call1-persist-fail")
    blocked = False
    try:
        _read(bridge, grant, "recovery-call2-blocked")
    except AgentMcpCapabilityRejected:
        blocked = True
    aggregate = store.get_run(case_id, projector.run_id)
    result = {
        "status": first.status.value,
        "completion_attempts": calls,
        "call2_authorization_or_handler_zero": blocked,
        "tool_call_statuses": [call.status.value for call in aggregate.tool_calls],
        "run_status": aggregate.run.status.value,
        "terminal_artifact_absent": not bool(aggregate.run.terminal_artifact_rel_path),
        "session_revoked": sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED,
    }
    result["pass"] = (
        result["status"] == ToolCallStatus.OUTCOME_UNKNOWN.value
        and calls == 2
        and blocked
        and result["tool_call_statuses"] == [ToolCallStatus.OUTCOME_UNKNOWN.value]
        and result["run_status"] == "interrupted"
        and result["terminal_artifact_absent"]
        and result["session_revoked"]
    )
    return result, case_id


def _call2_completion_failure(
    runtime: RuntimePaths,
    *,
    register_case: CaseRegistrar | None = None,
) -> tuple[dict[str, Any], str]:
    case_id = _new_case_id("REC-CALL2")
    if register_case is not None:
        register_case(case_id)
    store, tools, projector, sessions, grant, bridge = _bridge_context(runtime, case_id)
    original_complete = projector.complete_runtime_call
    original_execute = tools.execute
    complete_calls = 0
    handler_calls: list[str] = []

    def fail_second(*args: Any, **kwargs: Any):
        nonlocal complete_calls
        complete_calls += 1
        if complete_calls == 2:
            raise RuntimeError("synthetic call2 completion persistence failure")
        return original_complete(*args, **kwargs)

    def observe(*args: Any, **kwargs: Any):
        call_id = kwargs.get("runtime_tool_call_id")
        if isinstance(call_id, str):
            handler_calls.append(call_id)
        return original_execute(*args, **kwargs)

    projector.complete_runtime_call = fail_second  # type: ignore[method-assign]
    tools.execute = observe  # type: ignore[method-assign]
    first = _read(bridge, grant, "recovery-prefix-call1")
    second = _read(bridge, grant, "recovery-prefix-call2")
    aggregate = store.get_run(case_id, projector.run_id)
    statuses = [call.status.value for call in aggregate.tool_calls]
    result = {
        "first_status": first.status.value,
        "second_status": second.status.value,
        "completion_attempts": complete_calls,
        "handler_call_count": len(handler_calls),
        "tool_call_statuses": statuses,
        "run_status": aggregate.run.status.value,
        "prefix_exact": statuses == [
            ToolCallStatus.COMPLETED.value,
            ToolCallStatus.OUTCOME_UNKNOWN.value,
        ],
        "terminal_artifact_absent": not bool(aggregate.run.terminal_artifact_rel_path),
        "session_revoked": sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED,
    }
    result["pass"] = (
        first.status is ToolCallStatus.COMPLETED
        and second.status is ToolCallStatus.OUTCOME_UNKNOWN
        and complete_calls == 3
        and len(handler_calls) == 2
        and result["prefix_exact"]
        and result["run_status"] == "interrupted"
        and result["terminal_artifact_absent"]
        and result["session_revoked"]
    )
    return result, case_id


def _lease_takeover(
    runtime: RuntimePaths,
    *,
    register_case: CaseRegistrar | None = None,
) -> tuple[dict[str, Any], str]:
    case_id = _new_case_id("REC-LEASE")
    if register_case is not None:
        register_case(case_id)
    store, _tools, projector, _sessions, grant, bridge = _bridge_context(runtime, case_id)
    first = _read(bridge, grant, "recovery-takeover-prefix")
    running = projector.ensure_mcp_request(
        {"name": READ_TOOL, "arguments": {}, "_meta": _metadata("recovery-running")}
    )
    projector.mark_runtime_call_running(running.tool_call_id)
    current = store.get_run(case_id, projector.run_id).run
    takeover_at = current.lease_expires_at + timedelta(seconds=1)  # type: ignore[operator]
    new_lease = store.acquire_runtime_owner(
        case_id,
        projector.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
        now=takeover_at,
    )
    stale_rejected = False
    try:
        store.complete_runtime_call(
            case_id,
            running.tool_call_id,
            projector.owner_instance_id,
            projector.owner_generation,
            first,
            now=takeover_at + timedelta(seconds=1),
        )
    except RunConflict:
        stale_rejected = True
    stale_artifact = _artifact_path(runtime, case_id, projector.run_id)
    stale_artifact.parent.mkdir(parents=True, exist_ok=True)
    stale_bytes = b'{"synthetic":"stale-finalize"}\n'
    stale_artifact.write_bytes(stale_bytes)
    stale_rel = runtime.rel_to_home(stale_artifact).as_posix()
    stale_sha = hashlib.sha256(stale_bytes).hexdigest()
    before_stale_finalize = store.get_run(case_id, projector.run_id).run
    stale_audit_log = runtime.case_dir(case_id) / "audit.log"
    stale_audit_before = (
        stale_audit_log.read_bytes() if stale_audit_log.is_file() else None
    )
    stale_finalize_rejected = False
    try:
        store.finalize_runtime_run(
            case_id,
            projector.run_id,
            projector.owner_instance_id,
            projector.owner_generation,
            RunStatus.COMPLETED,
            stale_rel,
            stale_sha,
        )
    except RunConflict:
        stale_finalize_rejected = True
    after_stale_finalize = store.get_run(case_id, projector.run_id).run
    terminal_projection_unchanged = (
        after_stale_finalize.status is before_stale_finalize.status
        and after_stale_finalize.terminal_artifact_rel_path
        == before_stale_finalize.terminal_artifact_rel_path
        and after_stale_finalize.terminal_artifact_sha256
        == before_stale_finalize.terminal_artifact_sha256
        and after_stale_finalize.terminal_audit_id == before_stale_finalize.terminal_audit_id
        and after_stale_finalize.owner_instance_id == new_lease.owner_instance_id
        and after_stale_finalize.owner_generation == new_lease.owner_generation
        and (
            stale_audit_log.read_bytes() if stale_audit_log.is_file() else None
        )
        == stale_audit_before
    )
    try:
        stale_artifact.unlink()
    except OSError:
        pass
    replacement = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=case_id,
        run_id=projector.run_id,
        owner_instance_id=new_lease.owner_instance_id,
        owner_generation=new_lease.owner_generation,
        user_message="serial fault matrix",
    )
    replay = replacement.ensure_mcp_request(
        {"name": READ_TOOL, "arguments": {}, "_meta": _metadata("recovery-takeover-prefix")}
    )
    aggregate = store.get_run(case_id, projector.run_id)
    statuses = [call.status.value for call in aggregate.tool_calls]
    result = {
        "first_status": first.status.value,
        "generation_increased": new_lease.owner_generation > projector.owner_generation,
        "stale_owner_rejected": stale_rejected,
        "stale_owner_finalize_rejected": stale_finalize_rejected,
        "terminal_projection_unchanged": terminal_projection_unchanged,
        "replay_decision": replay.decision.value,
        "replay_exact": replay.decision is RuntimeCallDecision.REPLAY_COMPLETED and replay.outcome == first,
        "tool_call_statuses": statuses,
        "run_owner_generation": aggregate.run.owner_generation,
        "pass": False,
    }
    result["pass"] = (
        first.status is ToolCallStatus.COMPLETED
        and result["generation_increased"]
        and stale_rejected
        and stale_finalize_rejected
        and terminal_projection_unchanged
        and result["replay_exact"]
        and statuses == [ToolCallStatus.COMPLETED.value, ToolCallStatus.OUTCOME_UNKNOWN.value]
        and aggregate.run.owner_generation == new_lease.owner_generation
    )
    return result, case_id


def _terminal_finalize_failure(
    runtime: RuntimePaths,
    *,
    register_case: CaseRegistrar | None = None,
) -> tuple[dict[str, Any], str]:
    case_id = _new_case_id("REC-FINALIZE")
    if register_case is not None:
        register_case(case_id)
    store, _tools, projector, _sessions, grant, bridge = _bridge_context(runtime, case_id)
    _read(bridge, grant, "recovery-terminal-prefix")
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="recovery-final-message",
            text="serial recovery final narrative",
            completed_at_ms=100,
        )
    )
    terminal = TurnCompleted(thread_id=THREAD_ID, turn_id=TURN_ID, status="completed", error="")
    original_finalize = store.finalize_runtime_run
    finalize_calls = 0

    def fail_once(*args: Any, **kwargs: Any):
        nonlocal finalize_calls
        finalize_calls += 1
        if finalize_calls == 1:
            raise RuntimeError("synthetic terminal finalize persistence failure")
        return original_finalize(*args, **kwargs)

    store.finalize_runtime_run = fail_once  # type: ignore[method-assign]
    try:
        projector.project(terminal)
    except RuntimeError:
        pass
    artifact = _artifact_path(runtime, case_id, projector.run_id)
    pending = _pending_path(runtime, case_id, projector.run_id)
    if not artifact.is_file() or not pending.is_file():
        raise ProbeFailure("terminal checkpoint/artifact was not created before injected finalize failure")
    first_bytes = artifact.read_bytes()
    first_hash = hashlib.sha256(first_bytes).hexdigest()
    current = store.get_run(case_id, projector.run_id).run
    takeover_at = current.lease_expires_at + timedelta(seconds=1)  # type: ignore[operator]
    lease = store.acquire_runtime_owner(
        case_id,
        projector.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
        now=takeover_at,
    )
    replacement = RuntimeEventProjector(
        runtime,
        store,
        InvestigationToolRegistry(runtime),
        case_id=case_id,
        run_id=projector.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="",
    )
    finalized = replacement.project(terminal)
    audit_id = finalized.terminal_audit_id if finalized is not None else ""
    result = {
        "finalize_calls": finalize_calls,
        "artifact_bytes_exact": artifact.read_bytes() == first_bytes,
        "artifact_hash_exact": hashlib.sha256(artifact.read_bytes()).hexdigest() == first_hash,
        "artifact_sha256": finalized.terminal_artifact_sha256 if finalized is not None else "",
        "pending_deleted": not pending.exists(),
        "terminal_status": finalized.status.value if finalized is not None else "",
        "audit_id": audit_id,
        "audit_mirror_count": _audit_mirror_count(runtime, case_id, audit_id) if audit_id else 0,
        "owner_released": bool(finalized is not None and finalized.owner_instance_id == ""),
        "pass": False,
    }
    result["pass"] = (
        finalize_calls == 2
        and result["artifact_bytes_exact"]
        and result["artifact_hash_exact"]
        and result["artifact_sha256"] == first_hash
        and result["pending_deleted"]
        and result["terminal_status"] == "completed"
        and result["audit_mirror_count"] == 1
        and result["owner_released"]
    )
    return result, case_id


def _terminal_mirror_failure(
    runtime: RuntimePaths,
    *,
    register_case: CaseRegistrar | None = None,
) -> tuple[dict[str, Any], str]:
    case_id = _new_case_id("REC-MIRROR")
    if register_case is not None:
        register_case(case_id)
    store, _tools, projector, _sessions, grant, bridge = _bridge_context(runtime, case_id)
    _read(bridge, grant, "recovery-mirror-prefix")
    terminal = TurnCompleted(thread_id=THREAD_ID, turn_id=TURN_ID, status="completed", error="")
    real_mirror = projector_service.mirror_existing_audit_event
    mirror_calls = 0

    def mirror_then_fail(*args: Any, **kwargs: Any):
        nonlocal mirror_calls
        result = real_mirror(*args, **kwargs)
        mirror_calls += 1
        if mirror_calls == 1:
            raise OSError("synthetic terminal Audit mirror failure")
        return result

    projector_service.mirror_existing_audit_event = mirror_then_fail  # type: ignore[assignment]
    try:
        try:
            projector.project(terminal)
        except OSError:
            pass
        durable = store.get_run(case_id, projector.run_id).run
        repaired = projector.project(terminal)
        audit_id = durable.terminal_audit_id
        result = {
            "terminal_status": durable.status.value,
            "repaired": repaired is not None and repaired.terminal_audit_id == audit_id,
            "mirror_calls": mirror_calls,
            "audit_mirror_count": _audit_mirror_count(runtime, case_id, audit_id),
            "artifact_present": bool(durable.terminal_artifact_rel_path),
        }
    finally:
        projector_service.mirror_existing_audit_event = real_mirror  # type: ignore[assignment]
    result["pass"] = (
        result["terminal_status"] == "completed"
        and result["repaired"]
        and result["mirror_calls"] == 2
        and result["audit_mirror_count"] == 1
        and result["artifact_present"]
    )
    return result, case_id


def _cleanup(runtime: RuntimePaths, case_ids: list[str]) -> bool:
    # Evaluate every Case even after the first failure.  ``all(generator)``
    # short-circuits and can leave later fixtures behind, which would pollute a
    # subsequent probe and hide the true cleanup result.
    results = [_cleanup_case_dir(runtime.case_dir(case_id)) for case_id in case_ids]
    return bool(results) and all(results)


async def _runtime_unknown(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    return await _run_packaged_runtime_unknown_barrier(runtime, case_id)


def _tree_sha256(root: Path) -> str:
    """Hash a disposable package deterministically without including caches."""

    digest = hashlib.sha256()
    if not root.is_dir():
        return ""
    for path in sorted(
        (
            item
            for item in root.rglob("*")
            if item.is_file()
            and ".pytest_cache" not in item.parts
            and "__pycache__" not in item.parts
            and not item.name.endswith(".pyc")
        ),
        key=lambda item: item.relative_to(root).as_posix(),
    ):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        data = path.read_bytes()
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def _prepare_packaged_fixture(runtime: RuntimePaths) -> Path:
    """Create a disposable child package containing current Python + pinned Runtime."""

    fixture = ROOT / "build" / "agent-runtime" / "serial-read-batch-recovery-packaged-fixture"
    if fixture.resolve() == runtime.traceusb_home.resolve():
        fixture = ROOT / "build" / "agent-runtime" / "serial-read-batch-recovery-packaged-child"
    fixture_root = fixture.resolve()
    allowed_root = (ROOT / "build" / "agent-runtime").resolve()
    fixture_root.relative_to(allowed_root)
    if fixture.exists():
        shutil.rmtree(fixture)
    fixture.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "backend", fixture / "backend")
    (fixture / "scripts").mkdir(parents=True, exist_ok=True)
    for name in (
        "probe_runtime_serial_read_batch_recovery.py",
        "probe_runtime_serial_read_batch_packaged.py",
    ):
        shutil.copy2(ROOT / "scripts" / name, fixture / "scripts" / name)
    source_runtime = runtime.traceusb_home / "runtime"
    if not source_runtime.is_dir():
        raise ProbeFailure(f"Pinned Runtime directory is missing: {source_runtime}")
    shutil.copytree(source_runtime, fixture / "runtime")
    (fixture / "cases").mkdir(parents=True, exist_ok=True)
    (fixture / "logs").mkdir(parents=True, exist_ok=True)
    return fixture


def _run_packaged_fault_matrix(runtime: RuntimePaths) -> dict[str, Any]:
    """Run the identical five-cut-point matrix in an isolated package process."""

    fixture = _prepare_packaged_fixture(runtime)
    output = fixture / "build" / "serial-read-batch-packaged-durable-recovery.json"
    child = fixture / "scripts" / "probe_runtime_serial_read_batch_recovery.py"
    env = os.environ.copy()
    # The child is synthetic-only.  Do not inherit provider credentials into the
    # disposable process or its captured diagnostics.
    env.pop("MiniMax_API_KEY", None)
    env.pop("DASHSCOPE_API_KEY", None)
    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(child),
            "--mode",
            "packaged-fault-matrix",
            "--traceusb-home",
            str(fixture),
            "--output",
            str(output),
        ],
        cwd=fixture,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    result: dict[str, Any] = {
        "status": "failed",
        "package_root": str(fixture.resolve()),
        "backend_tree_sha256": _tree_sha256(fixture / "backend"),
        "probe_tree_sha256": _tree_sha256(fixture / "scripts"),
        "child_returncode": completed.returncode,
        "child_stdout": completed.stdout[-2048:],
        "child_stderr": completed.stderr[-2048:],
    }
    if output.is_file():
        try:
            child_result = json.loads(output.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            result["failure_code"] = type(exc).__name__
            result["failure_detail"] = str(exc)[:512]
        else:
            result["child_evidence"] = child_result
            result["status"] = child_result.get("status", "failed")
            result["required"] = child_result.get("required", {})
            result["cleanup"] = child_result.get("cleanup") is True
    return result


def run_packaged_fault_matrix(traceusb_home: Path) -> dict[str, Any]:
    """Child-process entry point for the L4 disposable packaged fixture."""

    runtime = RuntimePaths.from_home(traceusb_home)
    component = resolve_agent_runtime_component(runtime)
    case_ids: list[str] = []
    result: dict[str, Any] = {
        "schema_version": "traceusb.serial_read_batch_durable_recovery.packaged.v1",
        "status": "failed",
        "synthetic_input_only": True,
        "compatibility_enabled": False,
        "server_policy_default": "reject",
        "package_root": str(traceusb_home.resolve()),
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "backend_tree_sha256": _tree_sha256(ROOT / "backend"),
        "probe_tree_sha256": _tree_sha256(ROOT / "scripts"),
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        cases: list[dict[str, Any]] = []
        for fn in (
            _call1_completion_failure,
            _call2_completion_failure,
            _lease_takeover,
            _terminal_finalize_failure,
            _terminal_mirror_failure,
        ):
            item, _case_id = fn(runtime, register_case=case_ids.append)
            cases.append(item)
        runtime_case = _new_case_id("REC-PACKAGED-RUNTIME")
        case_ids.append(runtime_case)
        runtime_result = asyncio.run(_runtime_unknown(runtime, runtime_case))
        result["fault_matrix"] = cases
        result["pinned_runtime_unknown_barrier"] = runtime_result
        result["required"] = {
            "fault_matrix": all(item.get("pass") is True for item in cases),
            "stale_owner_finalize_fencing": bool(
                cases[2].get("stale_owner_finalize_rejected")
                and cases[2].get("terminal_projection_unchanged")
            ),
            "runtime_unknown_barrier": (
                runtime_result.get("run_interrupted") is True
                and runtime_result.get("terminal_artifact_absent") is True
                and runtime_result.get("host_cleanup_observed") is True
            ),
            "compatibility_disabled": (
                result["compatibility_enabled"] is False
                and result["server_policy_default"] == "reject"
            ),
        }
        result["cleanup"] = _cleanup(runtime, case_ids)
        result["required"]["cleanup"] = result["cleanup"]
        result["status"] = "pass" if all(result["required"].values()) else "fail"
    except Exception as exc:  # noqa: BLE001 - child Gate is fail closed
        result["failure_code"] = type(exc).__name__
        result["failure_detail"] = str(exc)[:512]
        result["cleanup"] = _cleanup(runtime, case_ids)
    return result


def run_probe(traceusb_home: Path) -> dict[str, Any]:
    runtime = RuntimePaths.from_home(traceusb_home)
    component = resolve_agent_runtime_component(runtime)
    case_ids: list[str] = []
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "failed",
        "synthetic_input_only": True,
        "compatibility_enabled": False,
        "server_policy_default": "reject",
        "runtime_component_commit": component.commit,
        "runtime_component_sha256": component.binary_sha256,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        cases = []
        for fn in (
            _call1_completion_failure,
            _call2_completion_failure,
            _lease_takeover,
            _terminal_finalize_failure,
            _terminal_mirror_failure,
        ):
            item, _case_id = fn(runtime, register_case=case_ids.append)
            cases.append(item)
        runtime_case = _new_case_id("REC-RUNTIME")
        case_ids.append(runtime_case)
        runtime_result = asyncio.run(_runtime_unknown(runtime, runtime_case))
        result["source_fault_matrix"] = cases
        result["pinned_runtime_unknown_barrier"] = runtime_result
        packaged = _run_packaged_fault_matrix(runtime)
        result["packaged_fault_matrix"] = packaged
        result["required"] = {
            "source_fault_matrix": all(item.get("pass") is True for item in cases),
            "runtime_unknown_barrier": (
                runtime_result.get("run_interrupted") is True
                and runtime_result.get("terminal_artifact_absent") is True
                and runtime_result.get("host_cleanup_observed") is True
            ),
            "packaged_fault_matrix": (
                packaged.get("status") == "pass"
                and isinstance(packaged.get("required"), dict)
                and all(value is True for value in packaged["required"].values())
            ),
            "compatibility_disabled": result["compatibility_enabled"] is False
            and result["server_policy_default"] == "reject",
        }
        result["cleanup"] = _cleanup(runtime, case_ids)
        result["required"]["cleanup"] = result["cleanup"]
        result["status"] = "pass" if all(result["required"].values()) else "fail"
    except Exception as exc:  # noqa: BLE001 - deterministic gate is fail closed
        result["failure_code"] = type(exc).__name__
        result["failure_detail"] = str(exc)[:512]
        result["cleanup"] = _cleanup(runtime, case_ids)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=("source-and-packaged", "packaged-fault-matrix"),
        default="source-and-packaged",
    )
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "packaged-fault-matrix":
        result = run_packaged_fault_matrix(args.traceusb_home)
    else:
        result = run_probe(args.traceusb_home)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(f".{args.output.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(f"serial_read_batch_recovery_status={result['status']}")
    print(f"serial_read_batch_recovery_output={args.output.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
