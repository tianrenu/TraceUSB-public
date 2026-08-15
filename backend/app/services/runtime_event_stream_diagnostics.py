"""Probe-only Runtime event-stream handoff diagnostics.

The collector is intentionally non-authoritative.  It receives only bounded
primitive metadata from the Turn driver and MCP bridge; it must never receive a
Runtime event, Tool arguments/result, identifier, provider payload or exception
object.  Production composition leaves the collector as ``None``.
"""

from __future__ import annotations

from threading import RLock
from typing import Any, Final, Protocol


SCHEMA_VERSION: Final = "traceusb.runtime_event_stream_diagnostics.v1"
MAX_EVENTS: Final = 256
MAX_MCP_OBSERVATIONS: Final = 128

RUNTIME_EVENT_KINDS: Final[frozenset[str]] = frozenset(
    {
        "thread_started",
        "turn_started",
        "mcp_tool_call_started",
        "mcp_tool_call_completed",
        "agent_message_completed",
        "turn_completed",
        "process_exited",
        "protocol_error",
    }
)
MCP_STAGE_KINDS: Final[frozenset[str]] = frozenset(
    {
        "request_accepted",
        "running",
        "completed",
        "settled",
        "replay_completed",
        "outcome_unknown",
    }
)
CLOSURE_REASONS: Final[frozenset[str]] = frozenset(
    {
        "turn_terminal",
        "protocol_error",
        "process_exit",
        "stream_eof",
        "projector_error",
    }
)
SERVER_FAILURE_CODES: Final[frozenset[str]] = frozenset(
    {
        "runtime_event_stream_failed",
        "runtime_protocol_failure",
        "runtime_process_exited",
        "runtime_turn_interrupted",
    }
)


class RuntimeEventStreamDiagnosticsPort(Protocol):
    """The deliberately narrow observer surface used by Runtime seams."""

    def record_event_seen(self, event_ordinal: int, event_kind: str) -> None: ...

    def record_projector_accepted(self, event_kind: str) -> None: ...

    def record_mcp_stage(self, stage: str) -> None: ...

    def record_terminal_observed(self) -> None: ...

    def close(self, closure_reason: str, server_failure_code: str | None = None) -> None: ...

    def mark_observer_failed(self) -> None: ...


class RuntimeEventStreamDiagnostics:
    """Thread-safe, bounded, primitive-only probe collector.

    Invalid input is retained only as a fail-closed flag.  No invalid value is
    copied into the snapshot, which keeps the artifact safe even when a test
    seam deliberately supplies unknown/overflow data.
    """

    def __init__(
        self,
        *,
        candidate_ordinal: int = 1,
        max_events: int = MAX_EVENTS,
        max_mcp_observations: int = MAX_MCP_OBSERVATIONS,
    ) -> None:
        if type(candidate_ordinal) is not int or candidate_ordinal < 1:
            raise ValueError("candidate_ordinal must be a positive integer.")
        if type(max_events) is not int or not 1 <= max_events <= MAX_EVENTS:
            raise ValueError("max_events is outside the bounded diagnostics contract.")
        if (
            type(max_mcp_observations) is not int
            or not 1 <= max_mcp_observations <= MAX_MCP_OBSERVATIONS
        ):
            raise ValueError(
                "max_mcp_observations is outside the bounded diagnostics contract."
            )
        self._candidate_ordinal = candidate_ordinal
        self._max_events = max_events
        self._max_mcp_observations = max_mcp_observations
        self._lock = RLock()
        self._events: list[dict[str, Any]] = []
        self._event_counts: dict[str, int] = {
            kind: 0 for kind in sorted(RUNTIME_EVENT_KINDS)
        }
        self._projector_accepted_counts: dict[str, int] = {
            kind: 0 for kind in sorted(RUNTIME_EVENT_KINDS)
        }
        self._mcp_stage_counts: dict[str, int] = {
            stage: 0 for stage in sorted(MCP_STAGE_KINDS)
        }
        self._next_event_ordinal = 1
        self._mcp_observations = 0
        self._terminal_observed = False
        self._closure_reason: str | None = None
        self._server_failure_code: str | None = None
        self._observer_failed = False
        self._overflow = False
        self._invalid = False

    def record_event_seen(self, event_ordinal: int, event_kind: str) -> None:
        with self._lock:
            if (
                type(event_ordinal) is not int
                or event_ordinal != self._next_event_ordinal
                or event_ordinal < 1
                or event_kind not in RUNTIME_EVENT_KINDS
            ):
                self._invalid = True
                return
            self._next_event_ordinal += 1
            self._event_counts[event_kind] += 1
            if len(self._events) >= self._max_events:
                self._overflow = True
                return
            self._events.append({"ordinal": event_ordinal, "kind": event_kind})

    def record_projector_accepted(self, event_kind: str) -> None:
        with self._lock:
            if event_kind not in RUNTIME_EVENT_KINDS:
                self._invalid = True
                return
            self._projector_accepted_counts[event_kind] += 1

    def record_mcp_stage(self, stage: str) -> None:
        with self._lock:
            if stage not in MCP_STAGE_KINDS:
                self._invalid = True
                return
            if self._mcp_observations >= self._max_mcp_observations:
                self._overflow = True
                return
            self._mcp_observations += 1
            self._mcp_stage_counts[stage] += 1

    def record_terminal_observed(self) -> None:
        with self._lock:
            if self._terminal_observed:
                self._invalid = True
                return
            self._terminal_observed = True

    def close(self, closure_reason: str, server_failure_code: str | None = None) -> None:
        with self._lock:
            if closure_reason not in CLOSURE_REASONS:
                self._invalid = True
                return
            if self._closure_reason is not None:
                self._invalid = True
                return
            self._closure_reason = closure_reason
            if server_failure_code is not None:
                if server_failure_code not in SERVER_FAILURE_CODES:
                    self._invalid = True
                    return
                self._server_failure_code = server_failure_code

    def mark_observer_failed(self) -> None:
        with self._lock:
            self._observer_failed = True

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            closure_complete = self._closure_reason is not None
            valid = not (
                self._observer_failed
                or self._overflow
                or self._invalid
                or not closure_complete
            )
            return {
                "schema_version": SCHEMA_VERSION,
                "candidate_ordinal": self._candidate_ordinal,
                "observer_enabled": True,
                "observer_failed": bool(self._observer_failed),
                "overflow": bool(self._overflow),
                "invalid": bool(self._invalid),
                "closure_complete": closure_complete,
                "valid": valid,
                "events": list(self._events),
                "event_counts": dict(self._event_counts),
                "projector_accepted_counts": dict(self._projector_accepted_counts),
                "mcp_stage_counts": dict(self._mcp_stage_counts),
                "terminal_observed": bool(self._terminal_observed),
                "closure_reason": self._closure_reason,
                "server_failure_code": self._server_failure_code,
            }


def safe_runtime_diagnostics_call(
    diagnostics: RuntimeEventStreamDiagnosticsPort | None,
    method: str,
    *args: Any,
    **kwargs: Any,
) -> Any:
    """Invoke a probe observer without changing Runtime behavior."""

    if diagnostics is None:
        return None
    try:
        return getattr(diagnostics, method)(*args, **kwargs)
    except Exception:  # noqa: BLE001 - probe observers are non-authoritative
        try:
            diagnostics.mark_observer_failed()
        except Exception:
            pass
        return None


def runtime_event_kind(event: Any) -> str:
    """Return an allowlisted kind, never arbitrary event text."""

    candidate = getattr(event, "event_type", None)
    return candidate if candidate in RUNTIME_EVENT_KINDS else "unknown"


__all__ = [
    "CLOSURE_REASONS",
    "MAX_EVENTS",
    "MAX_MCP_OBSERVATIONS",
    "MCP_STAGE_KINDS",
    "RUNTIME_EVENT_KINDS",
    "RuntimeEventStreamDiagnostics",
    "RuntimeEventStreamDiagnosticsPort",
    "SCHEMA_VERSION",
    "SERVER_FAILURE_CODES",
    "runtime_event_kind",
    "safe_runtime_diagnostics_call",
]
