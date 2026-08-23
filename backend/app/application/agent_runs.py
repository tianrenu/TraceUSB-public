from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Protocol

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import InvestigationRun, RunStatus
from app.services.agent_chat_response import (
    AgentChatResponseError,
    map_runtime_agent_chat_response,
)
from app.services.agent_runtime_composition import AgentRuntimeExecution
from app.services.cases import safe_case_managed_path, validate_case_id
from app.services.codex_runtime_turn import CodexRuntimeTurnDriver
from app.services.investigation_store import (
    RunDataCorruption,
    RunNotFound,
    RunStoreError,
    SQLiteRuntimeProjectionStore,
)
from app.services.runtime_conversation_context import (
    RuntimeConversationContext,
    resolve_runtime_conversation_context,
)
from app.services.runtime_graph_reconciliation import reconcile_case_runtime_graph
from app.services.runtime_failure_guidance import project_runtime_failure_guidance
from app.services.runtime_turn_materials import (
    resolve_runtime_turn_material_context,
)
from app.services.audit import append_deterministic_audit_event
from app.services.cases import safe_case_dir
from app.services.runtime_cancellation import (
    CANCEL_REQUEST_AUDIT_ACTION,
    cancel_request_audit_id,
    cancel_request_details,
)


AGENT_RUN_SCHEMA_VERSION = "traceusb.agent_run.v1"
AGENT_RUN_HISTORY_SCHEMA_VERSION = "traceusb.agent_run_history.v1"
DEFAULT_POLL_RETRY_AFTER_MS = 500
_TERMINAL_STATUSES = frozenset(
    {
        RunStatus.INTERRUPTED,
        RunStatus.COMPLETED,
        RunStatus.PLANNING_FAILED,
        RunStatus.MAX_STEPS_REACHED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    }
)
_RUN_ID_PATTERN = re.compile(r"^AGRUN-[0-9a-f]{32}$")


class AgentRunApplicationError(RuntimeError):
    pass


class AgentRunNotFound(AgentRunApplicationError):
    pass


class AgentRunStartupError(AgentRunApplicationError):
    pass


class RuntimeExecutionFactory(Protocol):
    def __call__(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        bootstrap_refs: dict[str, Any] | None = None,
        conversation_context: RuntimeConversationContext | None = None,
    ) -> AgentRuntimeExecution: ...


class RuntimeTurnDriverPort(Protocol):
    async def run(self) -> Any: ...


class RuntimeTurnDriverFactory(Protocol):
    def __call__(self, execution: AgentRuntimeExecution) -> RuntimeTurnDriverPort: ...


TaskFactory = Callable[[Coroutine[Any, Any, None]], asyncio.Task[None]]
CancelCallback = Callable[[], Awaitable[bool] | bool]
OwnerProvider = Callable[[], tuple[str, int]]


@dataclass(frozen=True, slots=True)
class AgentRunCancelSignal:
    phase: str
    callback_error: str = ""


class AgentRunTaskRegistry:
    """Own process-local background tasks; durable state remains in the Store."""

    def __init__(self, *, task_factory: TaskFactory = asyncio.create_task):
        self._task_factory = task_factory
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_callbacks: dict[str, CancelCallback] = {}
        self._owner_providers: dict[str, OwnerProvider] = {}
        self._operator_cancel_signalled: set[str] = set()

    def register(
        self,
        run_id: str,
        runner_factory: Callable[[], Coroutine[Any, Any, None]],
        *,
        cancel_callback: CancelCallback | None = None,
        owner_provider: OwnerProvider | None = None,
    ) -> None:
        current = self._tasks.get(run_id)
        if current is not None and not current.done():
            raise AgentRunStartupError("Runtime Run already has a background task.")
        coroutine = runner_factory()
        try:
            task = self._task_factory(coroutine)
        except BaseException:
            coroutine.close()
            raise
        self._tasks[run_id] = task
        if cancel_callback is not None:
            self._cancel_callbacks[run_id] = cancel_callback
        if owner_provider is not None:
            self._owner_providers[run_id] = owner_provider
        task.add_done_callback(lambda completed: self._task_done(run_id, completed))

    def active_run_ids(self) -> tuple[str, ...]:
        return tuple(
            sorted(run_id for run_id, task in self._tasks.items() if not task.done())
        )

    def operator_cancel_signalled(self, run_id: str) -> bool:
        return run_id in self._operator_cancel_signalled

    async def shutdown(self) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._cancel_callbacks.clear()
        self._owner_providers.clear()
        self._operator_cancel_signalled.clear()

    async def request_operator_cancel(self, run_id: str) -> AgentRunCancelSignal:
        task = self._tasks.get(run_id)
        if task is None or task.done():
            return AgentRunCancelSignal("unavailable")
        if run_id in self._operator_cancel_signalled:
            return AgentRunCancelSignal("duplicate")
        callback = self._cancel_callbacks.get(run_id)
        if callback is None:
            return AgentRunCancelSignal("unavailable")
        try:
            result = callback()
            if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
                # Preserve the callback's resolved boolean.  Checking the
                # coroutine object itself would make every real async Runtime
                # callback look like ``False`` and would silently prevent the
                # cooperative cancel signal from ever reaching the Store.
                result = await result
        except BaseException as exc:
            # A failed cooperative signal must not be treated as a successful
            # cancellation.  The Store is deliberately not allowed to settle a
            # Run while the Runtime process may still be executing.
            return AgentRunCancelSignal("unavailable", type(exc).__name__)
        if result is not True:
            # ``False`` (including a missing Thread/Turn binding) is a fail-closed
            # result, not an instruction to mark the durable Run cancelled.
            return AgentRunCancelSignal("unavailable", "callback_returned_false")
        self._operator_cancel_signalled.add(run_id)
        return AgentRunCancelSignal("signalled")

    def owner_for(self, run_id: str) -> tuple[str, int]:
        provider = self._owner_providers.get(run_id)
        if provider is None:
            return "", 0
        try:
            owner, generation = provider()
        except BaseException:
            return "", 0
        return owner, generation

    def _task_done(self, run_id: str, task: asyncio.Task[None]) -> None:
        if self._tasks.get(run_id) is task:
            self._tasks.pop(run_id, None)
            self._cancel_callbacks.pop(run_id, None)
            self._owner_providers.pop(run_id, None)
        if not task.cancelled():
            task.exception()


@dataclass(frozen=True, slots=True)
class AgentRunAccepted:
    case_id: str
    run_id: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": AGENT_RUN_SCHEMA_VERSION,
            "case_id": self.case_id,
            "run_id": self.run_id,
            "status": RunStatus.PLANNING.value,
            "terminal": False,
            "poll_url": f"/api/agent/runs/{self.run_id}",
            "retry_after_ms": DEFAULT_POLL_RETRY_AFTER_MS,
        }


class AgentRunApplicationService:
    def __init__(
        self,
        *,
        registry: AgentRunTaskRegistry | None = None,
        execution_factory: RuntimeExecutionFactory = AgentRuntimeExecution,
        driver_factory: RuntimeTurnDriverFactory = CodexRuntimeTurnDriver,
        runtime_graph_reconciler: Callable[..., dict[str, Any]] = (
            reconcile_case_runtime_graph
        ),
    ):
        self.registry = registry or AgentRunTaskRegistry()
        self._execution_factory = execution_factory
        self._driver_factory = driver_factory
        self._runtime_graph_reconciler = runtime_graph_reconciler

    async def start_run(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        conversation_context: list[dict[str, Any]] | None = None,
        material_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        resolved_context = resolve_runtime_conversation_context(
            runtime,
            case_id=case_id,
            requested_context=conversation_context,
        )
        resolved_materials = resolve_runtime_turn_material_context(
            runtime,
            case_id=case_id,
            requested_materials=material_refs,
        )
        bootstrap_refs = {"entrypoint": "agent_chat_async_runtime"}
        bootstrap_refs.update(resolved_materials.bootstrap_refs())
        execution = self._execution_factory(
            runtime,
            case_id=case_id,
            user_message=user_message,
            bootstrap_refs=bootstrap_refs,
            conversation_context=resolved_context,
        )
        reservation = execution.reserve()
        try:
            self.registry.register(
                reservation.run.run_id,
                lambda: self._run_background(
                    runtime,
                    execution=execution,
                    case_id=case_id,
                ),
                cancel_callback=getattr(execution, "cancel_for_operator", None),
                owner_provider=lambda: _execution_owner(execution),
            )
        except BaseException as exc:
            await execution.abort_reservation(
                error_code="runtime_task_registration_failed",
                error_detail="Runtime background task registration failed.",
            )
            raise AgentRunStartupError(
                "Runtime background task registration failed."
            ) from exc
        return AgentRunAccepted(case_id, reservation.run.run_id).as_dict()

    def get_run(self, runtime: RuntimePaths, *, run_id: str) -> dict[str, Any]:
        case_id, aggregate = _locate_run(runtime, run_id)
        run = aggregate.run
        background_active = run.run_id in self.registry.active_run_ids()
        terminal = run.status in _TERMINAL_STATUSES and not background_active
        response: dict[str, Any] = {
            "schema_version": AGENT_RUN_SCHEMA_VERSION,
            "case_id": case_id,
            "run_id": run.run_id,
            "status": run.status.value,
            "terminal": terminal,
            "runtime_context": {
                "run_id": run.run_id,
                "thread_id": run.runtime_thread_id,
                "turn_id": run.runtime_turn_id,
                "status": run.status.value,
            },
        }
        cancellation = self._cancellation_projection(
            runtime,
            case_id=case_id,
            run=run,
            active=background_active,
        )
        if cancellation is not None:
            response["cancellation"] = cancellation
        failure_guidance = project_runtime_failure_guidance(aggregate)
        if failure_guidance is not None:
            response["failure_guidance"] = failure_guidance
        if terminal:
            if run.status is RunStatus.INTERRUPTED and not run.terminal_artifact_rel_path:
                # An interrupted Run intentionally has no terminal artifact: its
                # last execution boundary is outcome-unknown.  Expose that
                # durable state instead of converting it into a polling error.
                response["result_status"] = "outcome_unknown"
            else:
                response["result"] = map_runtime_agent_chat_response(
                    runtime,
                    case_id=case_id,
                    run_id=run.run_id,
                    conversation_context_count=_conversation_context_count(run),
                    strict_read_only=True,
                )
        else:
            response["retry_after_ms"] = DEFAULT_POLL_RETRY_AFTER_MS
        return response

    def list_runs(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        limit: int = 20,
    ) -> dict[str, Any]:
        validate_case_id(case_id)
        runs, total = SQLiteRuntimeProjectionStore(
            runtime
        ).list_runtime_runs_read_only(case_id, limit=limit)
        active_run_ids = set(self.registry.active_run_ids())
        invalid_run_ids: list[str] = []
        items: list[dict[str, Any]] = []
        for run in runs:
            terminal = run.status in _TERMINAL_STATUSES and run.run_id not in active_run_ids
            item: dict[str, Any] = {
                "schema_version": AGENT_RUN_SCHEMA_VERSION,
                "case_id": case_id,
                "run_id": run.run_id,
                "status": run.status.value,
                "terminal": terminal,
                "created_at": run.created_at.isoformat(),
                "updated_at": run.updated_at.isoformat(),
                "finished_at": (
                    run.finished_at.isoformat() if run.finished_at is not None else None
                ),
                "runtime_context": {
                    "run_id": run.run_id,
                    "thread_id": run.runtime_thread_id,
                    "turn_id": run.runtime_turn_id,
                    "status": run.status.value,
                },
            }
            cancellation = self._cancellation_projection(
                runtime,
                case_id=case_id,
                run=run,
                active=run.run_id in active_run_ids,
            )
            if cancellation is not None:
                item["cancellation"] = cancellation
            failure_guidance = None
            if terminal:
                try:
                    aggregate = SQLiteRuntimeProjectionStore(runtime).get_run_read_only(
                        case_id,
                        run.run_id,
                    )
                    failure_guidance = project_runtime_failure_guidance(aggregate)
                except (RunDataCorruption, RunNotFound, OSError, ValueError):
                    # The existing result mapper below remains the authority for
                    # marking history degraded; guidance is advisory only.
                    failure_guidance = None
            if failure_guidance is not None:
                item["failure_guidance"] = failure_guidance
            if not terminal:
                item["result_status"] = "not_terminal"
                item["retry_after_ms"] = DEFAULT_POLL_RETRY_AFTER_MS
            else:
                if run.status is RunStatus.INTERRUPTED and not run.terminal_artifact_rel_path:
                    item["result_status"] = "outcome_unknown"
                else:
                    try:
                        item["result"] = map_runtime_agent_chat_response(
                            runtime,
                            case_id=case_id,
                            run_id=run.run_id,
                            conversation_context_count=_conversation_context_count(run),
                            strict_read_only=True,
                        )
                    except (
                        AgentChatResponseError,
                        RunDataCorruption,
                        FileNotFoundError,
                        OSError,
                        ValueError,
                    ):
                        item["result_status"] = "invalid"
                        invalid_run_ids.append(run.run_id)
                    else:
                        item["result_status"] = "available"
            items.append(item)
        return {
            "schema_version": AGENT_RUN_HISTORY_SCHEMA_VERSION,
            "case_id": case_id,
            "limit": limit,
            "total": total,
            "returned": len(items),
            "truncated": total > len(items),
            "history_integrity_status": (
                "degraded" if invalid_run_ids else "pass"
            ),
            "invalid_count": len(invalid_run_ids),
            "invalid_run_ids": invalid_run_ids,
            "runs": items,
        }

    async def cancel_run(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        run_id: str,
    ) -> tuple[int, dict[str, Any]]:
        validate_case_id(case_id)
        if _RUN_ID_PATTERN.fullmatch(run_id) is None:
            raise AgentRunNotFound("Runtime Run was not found.")
        store = SQLiteRuntimeProjectionStore(runtime)
        try:
            aggregate = store.get_run_read_only(case_id, run_id)
        except RunNotFound as exc:
            raise AgentRunNotFound("Runtime Run was not found.") from exc
        run = aggregate.run
        request_id = cancel_request_audit_id(case_id, run_id)
        append_deterministic_audit_event(
            safe_case_dir(runtime, case_id),
            audit_id=request_id,
            action_type=CANCEL_REQUEST_AUDIT_ACTION,
            target=run_id,
            details=cancel_request_details(case_id, run_id),
        )
        signal = await self.registry.request_operator_cancel(run_id)
        if signal.phase == "unavailable" and run.status not in _TERMINAL_STATUSES:
            payload = _cancellation_response(
                run,
                phase="unavailable",
                request_audit_id=request_id,
            )
            if signal.callback_error:
                payload["cancellation"]["callback_error"] = "runtime_cancel_signal_failed"
            return 200, payload
        owner, generation = self.registry.owner_for(run_id)
        result = store.cancel_runtime_run(
            case_id,
            run_id,
            request_audit_id=request_id,
            owner_instance_id=owner,
            owner_generation=generation,
        )
        payload = _cancellation_response(
            result.run,
            phase=result.disposition,
            request_audit_id=request_id,
            disposition_audit_id=result.disposition_audit_id,
            audit_refs=result.audit_refs,
            active_side_effecting_child=result.active_side_effecting_child,
            audit_mirror_status=result.audit_mirror_status,
            background_active=run_id in self.registry.active_run_ids(),
        )
        if signal.callback_error:
            payload["cancellation"]["callback_error"] = "runtime_cancel_signal_failed"
        if result.audit_mirror_status != "pass":
            payload["cancellation"]["decision_committed"] = True
            payload["cancellation"]["retry_requires_exact_payload"] = True
            return 500, payload
        return (202 if not payload["terminal"] else 200), payload

    def _cancellation_projection(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        run: InvestigationRun,
        active: bool,
    ) -> dict[str, Any] | None:
        store = SQLiteRuntimeProjectionStore(runtime)
        projection = store.get_runtime_cancellation_projection(case_id, run.run_id)
        if projection is None:
            return None
        request_id = projection["request_audit_id"]
        disposition = projection.get("disposition")
        if disposition:
            phase = disposition
        elif active:
            phase = (
                "cancelling"
                if self.registry.operator_cancel_signalled(run.run_id)
                else "requested"
            )
        else:
            phase = "requested"
        return {
            "schema_version": "traceusb.runtime_cancellation.v1",
            "phase": phase,
            "source": "operator",
            "request_audit_id": request_id,
            "disposition_audit_id": projection.get("disposition_audit_id", ""),
            "audit_refs": list(projection.get("audit_refs", (request_id,))),
            "active_side_effecting_child": bool(
                projection.get("active_side_effecting_child", False)
            ),
            "retry_allowed": False,
            "automatic_replay": False,
            "confirmed_fact": False,
        }

    def recover_expired_owners(self, runtime: RuntimePaths) -> list[str]:
        """Best-effort startup recovery with a fail-closed per-Case boundary.

        A failed recovery transaction must leave the durable owner/lease snapshot
        untouched so a later startup can retry it.  The caller only receives the
        successfully recovered Run IDs; the unresolved owner remains observable
        through the read-only runtime health projection.  Raw store details are
        intentionally not returned or persisted.
        """

        recovered: list[str] = []
        now = datetime.now(timezone.utc)
        for case_id in _case_ids(runtime):
            try:
                recovered.extend(
                    SQLiteRuntimeProjectionStore(runtime).recover_expired_runtime_owners(
                        case_id,
                        now=now,
                    )
                )
            except RunStoreError:
                # Keep the expired owner durable and retry on the next startup;
                # never leak SQLite/path/secret details through application startup.
                continue
        return sorted(recovered)

    async def _run_background(
        self,
        runtime: RuntimePaths,
        *,
        execution: AgentRuntimeExecution,
        case_id: str,
    ) -> None:
        try:
            driver = self._driver_factory(execution)
            await driver.run()
            self._runtime_graph_reconciler(runtime, case_id=case_id)
        except asyncio.CancelledError:
            await execution.fail(
                error_code="runtime_background_task_cancelled",
                error_detail="Runtime background task was cancelled during shutdown.",
            )
            raise
        except BaseException:
            await execution.fail(
                error_code="runtime_background_task_failed",
                error_detail="Runtime background task failed before a terminal response.",
            )


def _conversation_context_count(run: InvestigationRun) -> int:
    value = run.bootstrap_refs.get("conversation_context_count", 0)
    return value if type(value) is int and value >= 0 else 0


def _execution_owner(execution: Any) -> tuple[str, int]:
    reservation = getattr(execution, "_reservation", None)
    if reservation is None:
        reservation = getattr(execution, "reservation", None)
    if reservation is None:
        return "", 0
    owner = getattr(reservation, "owner_instance_id", "")
    lease = getattr(reservation, "lease", None)
    generation = getattr(lease, "owner_generation", 0)
    if type(owner) is not str or type(generation) is not int:
        return "", 0
    return owner, generation


def _cancellation_response(
    run: InvestigationRun,
    *,
    phase: str,
    request_audit_id: str,
    disposition_audit_id: str = "",
    audit_refs: tuple[str, ...] | list[str] = (),
    active_side_effecting_child: bool = False,
    audit_mirror_status: str = "pass",
    background_active: bool = False,
    callback_error: str = "",
) -> dict[str, Any]:
    terminal = run.status in _TERMINAL_STATUSES and not background_active
    payload: dict[str, Any] = {
        "schema_version": "traceusb.agent_run_cancel.v1",
        "case_id": run.case_id,
        "run_id": run.run_id,
        "status": run.status.value,
        "terminal": terminal,
        "cancellation": {
            "schema_version": "traceusb.runtime_cancellation.v1",
            "phase": phase,
            "source": "operator",
            "request_audit_id": request_audit_id,
            "disposition_audit_id": disposition_audit_id,
            "audit_refs": list(dict.fromkeys((*audit_refs, request_audit_id)))[:10],
            "active_side_effecting_child": bool(active_side_effecting_child),
            "retry_allowed": False,
            "automatic_replay": False,
            "confirmed_fact": False,
        },
    }
    if audit_mirror_status != "pass":
        payload["cancellation"]["audit_mirror_status"] = audit_mirror_status
    if callback_error:
        payload["cancellation"]["callback_error"] = callback_error
    if not terminal:
        payload["poll_url"] = f"/api/agent/runs/{run.run_id}"
        payload["retry_after_ms"] = DEFAULT_POLL_RETRY_AFTER_MS
    return payload


def _case_ids(runtime: RuntimePaths) -> tuple[str, ...]:
    if not runtime.cases_root.is_dir():
        return ()
    result: list[str] = []
    for candidate in sorted(runtime.cases_root.iterdir(), key=lambda item: item.name):
        try:
            validate_case_id(candidate.name)
            db_path = safe_case_managed_path(
                runtime,
                candidate.name,
                "case.db",
            )
        except (FileNotFoundError, OSError, RuntimeError, ValueError):
            continue
        if db_path.is_file():
            result.append(candidate.name)
    return tuple(result)


def _locate_run(
    runtime: RuntimePaths,
    run_id: str,
) -> tuple[str, Any]:
    if _RUN_ID_PATTERN.fullmatch(run_id) is None:
        raise AgentRunNotFound("Runtime Run was not found.")
    matches: list[tuple[str, Any]] = []
    store = SQLiteRuntimeProjectionStore(runtime)
    for case_id in _case_ids(runtime):
        try:
            aggregate = store.get_run_read_only(case_id, run_id)
        except RunNotFound:
            continue
        matches.append((case_id, aggregate))
    if len(matches) != 1:
        raise AgentRunNotFound("Runtime Run was not found.")
    return matches[0]


_DEFAULT_AGENT_RUN_SERVICE = AgentRunApplicationService()


def get_agent_run_application_service() -> AgentRunApplicationService:
    return _DEFAULT_AGENT_RUN_SERVICE


__all__ = [
    "AGENT_RUN_HISTORY_SCHEMA_VERSION",
    "AGENT_RUN_SCHEMA_VERSION",
    "AgentRunAccepted",
    "AgentRunCancelSignal",
    "AgentRunApplicationError",
    "AgentRunApplicationService",
    "AgentRunNotFound",
    "AgentRunStartupError",
    "AgentRunTaskRegistry",
    "DEFAULT_POLL_RETRY_AFTER_MS",
    "get_agent_run_application_service",
]
