"""Probe-only bounded diagnostics for the MiniMax gateway.

The collector is deliberately non-authoritative.  It stores only closed metadata and
must never be allowed to change the provider stream or Runtime outcome.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


SCHEMA_VERSION = "traceusb.minimax_gateway_diagnostics.v1"
MAX_REQUEST_OBSERVATIONS = 11
MAX_PROVIDER_EVENTS_PER_REQUEST = 4096
MAX_TRANSLATED_TOOL_CALLS_PER_REQUEST = 10

_RESULT_CODES = frozenset(
    {
        "completed",
        "invalid_provider_stream",
        "provider_timeout",
        "provider_transport_error",
        "cancelled",
        "gateway_error",
        "unknown",
    }
)
_PROVIDER_ERROR_CODES = frozenset(
    {
        "invalid_provider_stream",
        "provider_timeout",
        "provider_transport_error",
        "gateway_error",
    }
)


@dataclass(slots=True)
class _RequestObservation:
    ordinal: int
    response_started: bool = False
    provider_event_count: int = 0
    translated_tool_call_count: int = 0
    result_code: str = "unknown"
    closed: bool = False


class MiniMaxGatewayDiagnostics:
    """A bounded, best-effort observation collector for an explicit probe.

    Public methods intentionally accept only event objects long enough to inspect their
    closed type markers.  No event or exception object is retained.
    """

    def __init__(
        self,
        *,
        candidate_ordinal: int = 1,
        max_requests: int = MAX_REQUEST_OBSERVATIONS,
        max_provider_events: int = MAX_PROVIDER_EVENTS_PER_REQUEST,
    ) -> None:
        if type(candidate_ordinal) is not int or candidate_ordinal < 1:
            raise ValueError("candidate_ordinal must be a positive integer.")
        if type(max_requests) is not int or not 1 <= max_requests <= MAX_REQUEST_OBSERVATIONS:
            raise ValueError("max_requests is outside the bounded diagnostics contract.")
        if (
            type(max_provider_events) is not int
            or not 1 <= max_provider_events <= MAX_PROVIDER_EVENTS_PER_REQUEST
        ):
            raise ValueError("max_provider_events is outside the bounded diagnostics contract.")
        self._max_requests = max_requests
        self._max_provider_events = max_provider_events
        self._candidate_ordinal = candidate_ordinal
        self._observations: list[_RequestObservation] = []
        self._active: dict[int, _RequestObservation] = {}
        self._overflow = False
        self._observer_failed = False

    def begin_request(self) -> int | None:
        try:
            if len(self._observations) >= self._max_requests:
                self._overflow = True
                return None
            observation = _RequestObservation(ordinal=len(self._observations) + 1)
            self._observations.append(observation)
            self._active[observation.ordinal] = observation
            return observation.ordinal
        except Exception:  # pragma: no cover - defensive observer boundary
            self._observer_failed = True
            return None

    def record_provider_event(self, handle: int | None, event_type: str | None) -> None:
        """Record one provider event type without receiving the event object."""

        self._guarded(
            handle,
            lambda observation: self._record_provider_event(observation, event_type),
        )

    def record_translated_event(
        self,
        handle: int | None,
        event_type: str | None,
        *,
        is_tool_call: bool = False,
        result_code: str | None = None,
    ) -> None:
        """Record bounded translated metadata; never accept the translated event."""

        self._guarded(
            handle,
            lambda observation: self._record_translated_event(
                observation,
                event_type,
                is_tool_call=is_tool_call,
                result_code=result_code,
            ),
        )

    def finish(self, handle: int | None, result_code: str | None = None) -> None:
        def close(observation: _RequestObservation) -> None:
            normalized = _normalize_result_code(result_code)
            if normalized is not None:
                observation.result_code = normalized
            observation.closed = True
            self._active.pop(observation.ordinal, None)

        self._guarded(handle, close)

    def mark_observer_failed(self) -> None:
        self._observer_failed = True

    def snapshot(self) -> dict[str, Any]:
        try:
            observations = [
                {
                    "ordinal": item.ordinal,
                    "response_started": item.response_started,
                    "provider_event_count": item.provider_event_count,
                    "translated_tool_call_count": item.translated_tool_call_count,
                    "result_code": item.result_code,
                }
                for item in self._observations[: self._max_requests]
            ]
            closure_complete = not self._active and all(
                item.closed for item in self._observations[: self._max_requests]
            )
            return {
                "schema_version": SCHEMA_VERSION,
                "candidate_ordinal": self._candidate_ordinal,
                "observer_enabled": True,
                "observer_failed": bool(self._observer_failed),
                "overflow": bool(self._overflow),
                "closure_complete": closure_complete,
                "request_observations": observations,
            }
        except Exception:  # pragma: no cover - defensive observer boundary
            self._observer_failed = True
            return {
                "schema_version": SCHEMA_VERSION,
                "candidate_ordinal": self._candidate_ordinal,
                "observer_enabled": True,
                "observer_failed": True,
                "overflow": True,
                "closure_complete": False,
                "request_observations": [],
            }

    def _guarded(self, handle: int | None, callback) -> None:
        if handle is None:
            return
        try:
            observation = self._active.get(handle)
            if observation is None or observation.closed:
                self._observer_failed = True
                return
            callback(observation)
        except Exception:  # pragma: no cover - observer must never affect Runtime
            self._observer_failed = True

    def _record_provider_event(
        self,
        observation: _RequestObservation,
        event_type: str | None,
    ) -> None:
        if observation.provider_event_count < self._max_provider_events:
            observation.provider_event_count += 1
        else:
            self._overflow = True
        if event_type == "message_start":
            observation.response_started = True

    def _record_translated_event(
        self,
        observation: _RequestObservation,
        event_type: str | None,
        *,
        is_tool_call: bool,
        result_code: str | None,
    ) -> None:
        if event_type == "response.created":
            observation.response_started = True
        if is_tool_call:
            if observation.translated_tool_call_count < MAX_TRANSLATED_TOOL_CALLS_PER_REQUEST:
                observation.translated_tool_call_count += 1
            else:
                self._overflow = True
        if event_type == "response.completed":
            observation.result_code = "completed"
        elif event_type == "response.failed":
            observation.result_code = _normalize_result_code(result_code) or "gateway_error"


def _normalize_result_code(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and value in _RESULT_CODES:
        return value
    if isinstance(value, str) and value in _PROVIDER_ERROR_CODES:
        return value
    return "gateway_error" if value else None


__all__ = [
    "MAX_PROVIDER_EVENTS_PER_REQUEST",
    "MAX_REQUEST_OBSERVATIONS",
    "MAX_TRANSLATED_TOOL_CALLS_PER_REQUEST",
    "MiniMaxGatewayDiagnostics",
    "SCHEMA_VERSION",
]
