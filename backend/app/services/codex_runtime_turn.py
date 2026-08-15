from __future__ import annotations

import asyncio
from dataclasses import dataclass
import math

from app.domain.investigation_runs import InvestigationRun, RunStatus
from app.services.agent_runtime_composition import AgentRuntimeExecution
from app.services.runtime_failure_taxonomy import (
    SERVER_OWNED_RUNTIME_FAILURE_CODES,
)
from app.services.runtime_event_stream_diagnostics import (
    RuntimeEventStreamDiagnosticsPort,
    runtime_event_kind,
    safe_runtime_diagnostics_call,
)


DEFAULT_SOFT_STOP_SECONDS = 900.0
DEFAULT_HARD_CEILING_SECONDS = 1_800.0
# Compatibility name for probes that still pass one bounded timeout.
DEFAULT_TURN_TIMEOUT_SECONDS = DEFAULT_HARD_CEILING_SECONDS
TRACEUSB_BASE_INSTRUCTIONS = (
    "You are the TraceUSB AI investigation coordinator. Use only the TraceUSB MCP "
    "domain tools exposed by this runtime. Treat Tool outcomes and Evidence IDs as "
    "the durable authority. Never claim that free-form narrative is a confirmed fact. "
    "The provider turn supports one ToolCall at a time; after each Tool outcome, "
    "continue with the next step instead of emitting parallel ToolCalls. "
    "For investigation work, prefer the shortest Evidence-first path and do not "
    "spend steps on unrelated summaries."
)
TRACEUSB_DEVELOPER_INSTRUCTIONS = (
    "Plan and execute no more than 10 domain Tool steps. Emit at most one domain "
    "ToolCall in each provider response, wait for its Tool outcome, and only then "
    "choose the next step; never emit parallel ToolCalls or a batch. Use claim_propose for every "
    "candidate confirmed fact. For an evidence-backed investigation, follow this generic "
    "workflow: (1) read case_status_read only when Case/Evidence discovery is needed; "
    "(2) choose one matching deterministic analyzer such as triage_correlation_analyze "
    "or pcap_analyze with an explicit Evidence scope; (3) use only refs returned by "
    "completed Tool outcomes to submit Claim through claim_propose; (4) when delivery is "
    "requested, call investigation_review_generate and then final_report_draft_generate "
    "with the requested variant before final prose. Do not insert notebook_summary, "
    "timeline_read, or other unrelated read steps when the chosen analyzer already "
    "provides the needed bounded coverage. "
    "Do not finish an investigation or report request with prose-only output, and do not "
    "invent Case IDs, Evidence IDs, paths, arguments, or Tool outcomes. "
    "For incident attribution, independent security findings, "
    "negative observations, and control validation, include complete Finding coverage; "
    "a zero hit is bounded by its time, data sources, targets, method, collection position, "
    "and limitations. Distinguish confirmed facts, inferences, hypotheses, and required "
    "customer input."
)

_TERMINAL_STATUSES = frozenset(
    {
        RunStatus.COMPLETED,
        RunStatus.PLANNING_FAILED,
        RunStatus.MAX_STEPS_REACHED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
        RunStatus.INTERRUPTED,
    }
)


class CodexRuntimeTurnError(RuntimeError):
    """A bounded Runtime Turn failure with server-owned diagnostics.

    The wrapped Runtime process is an untrusted boundary.  Callers may use
    ``code``/``phase`` for a deterministic diagnostic projection, while the
    exception message remains intentionally generic and never carries the
    process/provider detail.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "runtime_turn_failed",
        phase: str = "unknown",
    ):
        self.code = code
        self.phase = phase
        super().__init__(message)


class CodexRuntimeTurnTimeout(CodexRuntimeTurnError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "runtime_hard_ceiling_exceeded",
        phase: str = "hard_timeout",
    ):
        super().__init__(message, code=code, phase=phase)


_SAFE_RUNTIME_FAILURE_CODES = frozenset(
    {
        *SERVER_OWNED_RUNTIME_FAILURE_CODES,
        "runtime_error",
    }
)


_SAFE_RUNTIME_FAILURE_DETAILS = {
    "runtime_event_stream_failed": (
        "Runtime event stream failed before a durable terminal state."
    ),
    "runtime_thread_start_failed": (
        "Runtime Thread could not start before the Turn began."
    ),
    "runtime_turn_start_failed": "Runtime Turn could not start.",
}


def _safe_runtime_failure(
    exc: BaseException,
    *,
    fallback_code: str,
    fallback_phase: str,
) -> tuple[str, str, str]:
    """Return allowlisted ``(code, phase, detail)`` without raw exception text."""

    raw_code = getattr(exc, "code", "")
    code = (
        raw_code
        if type(raw_code) is str and raw_code in _SAFE_RUNTIME_FAILURE_CODES
        else fallback_code
    )
    detail = _SAFE_RUNTIME_FAILURE_DETAILS.get(
        fallback_code,
        "Runtime Turn stopped before a durable terminal state.",
    )
    return code, fallback_phase, detail


@dataclass(frozen=True, slots=True)
class CodexRuntimeTurnResult:
    run: InvestigationRun


@dataclass(frozen=True, slots=True)
class RuntimeTurnBudget:
    soft_stop_seconds: float = DEFAULT_SOFT_STOP_SECONDS
    hard_ceiling_seconds: float = DEFAULT_HARD_CEILING_SECONDS

    def __post_init__(self) -> None:
        if not math.isfinite(self.soft_stop_seconds) or self.soft_stop_seconds <= 0:
            raise ValueError("soft_stop_seconds must be positive.")
        if (
            not math.isfinite(self.hard_ceiling_seconds)
            or self.hard_ceiling_seconds < self.soft_stop_seconds
        ):
            raise ValueError(
                "hard_ceiling_seconds must be greater than or equal to soft_stop_seconds."
            )


class CodexRuntimeTurnDriver:
    """Drive one new Runtime Thread/Turn while projecting its only event stream."""

    def __init__(
        self,
        execution: AgentRuntimeExecution,
        *,
        budget: RuntimeTurnBudget | None = None,
        turn_timeout_seconds: float | None = None,
    ):
        if budget is not None and turn_timeout_seconds is not None:
            raise ValueError("Specify budget or turn_timeout_seconds, not both.")
        if turn_timeout_seconds is not None:
            if turn_timeout_seconds <= 0:
                raise ValueError("turn_timeout_seconds must be positive.")
            budget = RuntimeTurnBudget(
                soft_stop_seconds=float(turn_timeout_seconds),
                hard_ceiling_seconds=float(turn_timeout_seconds),
            )
        self._execution = execution
        self._budget = budget or RuntimeTurnBudget()

    async def run(self) -> CodexRuntimeTurnResult:
        loop = asyncio.get_running_loop()
        hard_deadline = loop.time() + self._budget.hard_ceiling_seconds
        try:
            context = await asyncio.wait_for(
                self._execution.start(),
                timeout=self._remaining(loop, hard_deadline),
            )
        except TimeoutError as exc:
            await self._execution.fail(
                error_code="runtime_hard_ceiling_exceeded",
                error_detail="Runtime startup exceeded the cumulative hard ceiling.",
            )
            raise CodexRuntimeTurnTimeout(
                "Codex Runtime Turn exceeded the cumulative hard ceiling."
            ) from exc
        terminal: asyncio.Future[InvestigationRun] = loop.create_future()
        pump = asyncio.create_task(
            self._project_events(
                context.process,
                context.projector,
                terminal,
                runtime_event_diagnostics=context.runtime_event_diagnostics,
            ),
            name=f"traceusb-runtime-events-{context.run.run_id}",
        )
        listener_watch = asyncio.create_task(
            context.host.wait_listener_failure(),
            name=f"traceusb-runtime-listeners-{context.run.run_id}",
        )
        thread_id = ""
        turn_id = ""
        try:
            try:
                thread = await asyncio.wait_for(
                    context.process.start_thread(
                        model="MiniMax-M3",
                        model_provider="traceusb_gateway",
                        base_instructions=TRACEUSB_BASE_INSTRUCTIONS,
                        developer_instructions=TRACEUSB_DEVELOPER_INSTRUCTIONS,
                        ephemeral=False,
                    ),
                    timeout=self._remaining(loop, hard_deadline),
                )
            except (TimeoutError, asyncio.CancelledError):
                raise
            except Exception as exc:
                code, phase, detail = _safe_runtime_failure(
                    exc,
                    fallback_code="runtime_thread_start_failed",
                    fallback_phase="thread_start",
                )
                await self._execution.fail(error_code=code, error_detail=detail)
                raise CodexRuntimeTurnError(
                    "Runtime Thread could not start.", code=code, phase=phase
                ) from None
            thread_id = thread.thread_id
            try:
                turn = await asyncio.wait_for(
                    context.process.start_turn(
                        thread.thread_id,
                        context.runtime_input_message,
                        client_user_message_id=f"message-{context.run.run_id}",
                    ),
                    timeout=self._remaining(loop, hard_deadline),
                )
            except (TimeoutError, asyncio.CancelledError):
                raise
            except Exception as exc:
                code, phase, detail = _safe_runtime_failure(
                    exc,
                    fallback_code="runtime_turn_start_failed",
                    fallback_phase="turn_start",
                )
                await self._execution.fail(error_code=code, error_detail=detail)
                raise CodexRuntimeTurnError(
                    "Runtime Turn could not start.", code=code, phase=phase
                ) from None
            turn_id = turn.turn_id
            self._execution.bind_runtime_turn(thread_id, turn_id)
            try:
                soft_deadline = min(
                    hard_deadline,
                    hard_deadline
                    - self._budget.hard_ceiling_seconds
                    + self._budget.soft_stop_seconds,
                )
                soft_remaining = max(0.0, soft_deadline - loop.time())
                done = (
                    await self._wait_for_boundary(
                        terminal,
                        listener_watch,
                        timeout=soft_remaining,
                    )
                    if soft_remaining > 0
                    else set()
                )
                if not done:
                    await asyncio.wait_for(
                        context.process.cancel_turn(thread_id, turn_id),
                        timeout=self._remaining(loop, hard_deadline),
                    )
                    done = await self._wait_for_boundary(
                        terminal,
                        listener_watch,
                        timeout=self._remaining(loop, hard_deadline),
                    )
                    if not done:
                        context.projector.interrupt_runtime_run(
                            error_code="runtime_hard_ceiling_exceeded",
                            error_detail=(
                                "Runtime Turn did not reach a terminal state before "
                                "the cumulative hard ceiling."
                            ),
                        )
                        raise TimeoutError
                if terminal in done:
                    try:
                        finalized = terminal.result()
                    except (asyncio.CancelledError, TimeoutError):
                        raise
                    except Exception as exc:
                        code, phase, detail = _safe_runtime_failure(
                            exc,
                            fallback_code="runtime_event_stream_failed",
                            fallback_phase="event_stream",
                        )
                        await self._execution.fail(
                            error_code=code,
                            error_detail=detail,
                        )
                        raise CodexRuntimeTurnError(
                            "Runtime event stream failed.", code=code, phase=phase
                        ) from None
                else:
                    service = listener_watch.result()
                    interrupted = context.projector.interrupt_runtime_run(
                        error_code=f"runtime_{service}_listener_failed",
                        error_detail=(
                            f"{service.upper()} listener stopped during the active Turn."
                        ),
                    )
                    if not terminal.done():
                        terminal.set_result(interrupted)
                    raise CodexRuntimeTurnError(
                        f"{service.upper()} listener stopped during the active Turn.",
                        code=f"runtime_{service}_listener_failed",
                        phase=f"{service}_listener",
                    )
            except TimeoutError as exc:
                context.projector.interrupt_runtime_run(
                    error_code="runtime_hard_ceiling_exceeded",
                    error_detail=(
                        "Runtime Turn did not reach a terminal state before "
                        "the cumulative hard ceiling."
                    ),
                )
                try:
                    await context.process.cancel_turn(thread_id, turn_id)
                except Exception:
                    pass
                raise CodexRuntimeTurnTimeout(
                    "Codex Runtime Turn exceeded the cumulative hard ceiling."
                ) from exc
            return CodexRuntimeTurnResult(run=finalized)
        except TimeoutError as exc:
            context.projector.interrupt_runtime_run(
                error_code="runtime_hard_ceiling_exceeded",
                error_detail="Runtime control stage exceeded the cumulative hard ceiling.",
            )
            raise CodexRuntimeTurnTimeout(
                "Codex Runtime Turn exceeded the cumulative hard ceiling."
            ) from exc
        except asyncio.CancelledError:
            if thread_id and turn_id:
                try:
                    await context.process.cancel_turn(thread_id, turn_id)
                except Exception:
                    pass
            raise
        finally:
            if not listener_watch.done():
                listener_watch.cancel()
            await asyncio.gather(listener_watch, return_exceptions=True)
            try:
                await self._execution.close()
            finally:
                try:
                    await pump
                except asyncio.CancelledError:
                    raise
                finally:
                    if terminal.done() and not terminal.cancelled():
                        terminal.exception()

    @staticmethod
    def _remaining(loop: asyncio.AbstractEventLoop, deadline: float) -> float:
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise TimeoutError
        return remaining

    @staticmethod
    async def _wait_for_boundary(terminal, listener_watch, *, timeout: float):
        done, _pending = await asyncio.wait(
            {terminal, listener_watch},
            timeout=timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        return done

    @staticmethod
    async def _project_events(
        process,
        projector,
        terminal,
        *,
        runtime_event_diagnostics: RuntimeEventStreamDiagnosticsPort | None = None,
    ) -> None:
        event_ordinal = 0
        projector_failed = False
        try:
            async for event in process.events():
                event_ordinal += 1
                event_kind = runtime_event_kind(event)
                safe_runtime_diagnostics_call(
                    runtime_event_diagnostics,
                    "record_event_seen",
                    event_ordinal,
                    event_kind,
                )
                try:
                    projected = projector.project(event)
                except Exception:
                    projector_failed = True
                    safe_runtime_diagnostics_call(
                        runtime_event_diagnostics,
                        "close",
                        "projector_error",
                        "runtime_event_stream_failed",
                    )
                    raise
                safe_runtime_diagnostics_call(
                    runtime_event_diagnostics,
                    "record_projector_accepted",
                    event_kind,
                )
                if (
                    isinstance(projected, InvestigationRun)
                    and projected.status in _TERMINAL_STATUSES
                    and not terminal.done()
                ):
                    if event_kind == "protocol_error":
                        safe_runtime_diagnostics_call(
                            runtime_event_diagnostics,
                            "record_terminal_observed",
                        )
                        safe_runtime_diagnostics_call(
                            runtime_event_diagnostics,
                            "close",
                            "protocol_error",
                            "runtime_protocol_failure",
                        )
                    elif event_kind == "process_exited":
                        safe_runtime_diagnostics_call(
                            runtime_event_diagnostics,
                            "record_terminal_observed",
                        )
                        safe_runtime_diagnostics_call(
                            runtime_event_diagnostics,
                            "close",
                            "process_exit",
                            "runtime_process_exited",
                        )
                    elif event_kind == "turn_completed":
                        safe_runtime_diagnostics_call(
                            runtime_event_diagnostics,
                            "record_terminal_observed",
                        )
                        safe_runtime_diagnostics_call(
                            runtime_event_diagnostics,
                            "close",
                            "turn_terminal",
                            "runtime_turn_interrupted"
                            if projected.status is RunStatus.INTERRUPTED
                            else None,
                        )
                    terminal.set_result(projected)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not projector_failed and not terminal.done():
                safe_runtime_diagnostics_call(
                    runtime_event_diagnostics,
                    "close",
                    "stream_eof",
                    "runtime_event_stream_failed",
                )
            if not terminal.done():
                terminal.set_exception(exc)
            return
        if not terminal.done():
            safe_runtime_diagnostics_call(
                runtime_event_diagnostics,
                "close",
                "stream_eof",
                "runtime_event_stream_failed",
            )
            terminal.set_exception(
                CodexRuntimeTurnError(
                    "Runtime event stream ended before a durable terminal state."
                )
            )


__all__ = [
    "CodexRuntimeTurnDriver",
    "CodexRuntimeTurnError",
    "CodexRuntimeTurnResult",
    "CodexRuntimeTurnTimeout",
    "DEFAULT_HARD_CEILING_SECONDS",
    "DEFAULT_SOFT_STOP_SECONDS",
    "DEFAULT_TURN_TIMEOUT_SECONDS",
    "RuntimeTurnBudget",
    "TRACEUSB_BASE_INSTRUCTIONS",
    "TRACEUSB_DEVELOPER_INSTRUCTIONS",
]
