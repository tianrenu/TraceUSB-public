from __future__ import annotations

"""Server-owned Runtime failure codes and safe durable descriptions.

The pinned Runtime process is an untrusted boundary.  Its protocol errors may
contain provider payloads, local paths or stderr.  This module is deliberately
data-only so the process, event projector and Turn driver share one allowlist
without sharing raw exception text.
"""

from typing import Final


SERVER_OWNED_RUNTIME_FAILURE_CODES: Final[frozenset[str]] = frozenset(
    {
        "runtime_closed",
        "runtime_exit_nonzero",
        "runtime_initialize_failed",
        "runtime_jsonl_malformed",
        "runtime_jsonl_oversized",
        "runtime_jsonl_partial_eof",
        "runtime_jsonl_utf8",
        "runtime_not_initialized",
        "runtime_not_restartable",
        "runtime_not_started",
        "runtime_request_error",
        "runtime_request_oversized",
        "runtime_request_timeout",
        "runtime_request_unsupported",
        "runtime_response_error",
        "runtime_response_id",
        "runtime_response_shape",
        "runtime_response_unmatched",
        "runtime_stdin_closed",
        "runtime_stdin_timeout",
        "runtime_stdout_eof",
        "runtime_stdout_read",
        "runtime_wire_invalid",
    }
)


_SAFE_DETAILS: Final[dict[str, str]] = {
    "runtime_closed": "Runtime process was closed before the Turn reached a terminal state.",
    "runtime_exit_nonzero": "Runtime process exited with a non-zero status.",
    "runtime_initialize_failed": "Runtime initialization did not complete.",
    "runtime_jsonl_malformed": "Runtime emitted malformed JSONL.",
    "runtime_jsonl_oversized": "Runtime emitted an oversized JSONL record.",
    "runtime_jsonl_partial_eof": "Runtime stdout ended inside a JSONL record.",
    "runtime_jsonl_utf8": "Runtime emitted non-UTF-8 JSONL bytes.",
    "runtime_not_initialized": "Runtime process was not initialized.",
    "runtime_not_restartable": "Runtime process cannot be restarted.",
    "runtime_not_started": "Runtime process was not started.",
    "runtime_request_error": "Runtime request failed.",
    "runtime_request_oversized": "Runtime request exceeded the JSONL byte limit.",
    "runtime_request_timeout": "Runtime request timed out.",
    "runtime_request_unsupported": "Runtime issued an unsupported server request.",
    "runtime_response_error": "Runtime returned an error response.",
    "runtime_response_id": "Runtime response identifier was invalid.",
    "runtime_response_shape": "Runtime response shape was invalid.",
    "runtime_response_unmatched": "Runtime response did not match a pending request.",
    "runtime_stdin_closed": "Runtime stdin closed while a request was in flight.",
    "runtime_stdin_timeout": "Runtime stdin did not accept a request in time.",
    "runtime_stdout_eof": "Runtime stdout closed before an expected shutdown.",
    "runtime_stdout_read": "Runtime stdout could not be read.",
    "runtime_wire_invalid": "Runtime wire message failed bounded validation.",
    # These codes are emitted by the server-owned event projector rather than
    # by the Runtime protocol parser.  Their accompanying event text is still
    # untrusted and must never become durable failure detail.
    "runtime_process_exited": "Runtime process exited before a durable terminal state.",
    "runtime_turn_interrupted": "Runtime Turn was interrupted before a durable terminal state.",
    # Legacy fixed code emitted by the event projector's protocol boundary;
    # it is retained as a safe compatibility label but is not added to the
    # server-owned protocol allowlist above.
    "runtime_protocol_failure": "Runtime protocol boundary failed.",
}

_SAFE_INTERRUPTION_DETAILS: Final[frozenset[str]] = frozenset(
    {
        "operator interrupted the runtime",
        "soft budget stop",
    }
)


def is_server_owned_runtime_failure_code(code: str) -> bool:
    return type(code) is str and code in SERVER_OWNED_RUNTIME_FAILURE_CODES


def safe_runtime_failure_detail(code: str, *, fallback: str) -> str:
    """Return a deterministic description, never the untrusted detail."""

    return _SAFE_DETAILS.get(code, fallback)


def safe_runtime_interruption_detail(detail: str) -> str:
    """Keep only server-authored interruption labels; discard event text otherwise."""

    if type(detail) is str and detail in _SAFE_INTERRUPTION_DETAILS:
        return detail
    return safe_runtime_failure_detail(
        "runtime_turn_interrupted",
        fallback="Runtime Turn was interrupted before a durable terminal state.",
    )


__all__ = [
    "SERVER_OWNED_RUNTIME_FAILURE_CODES",
    "is_server_owned_runtime_failure_code",
    "safe_runtime_failure_detail",
    "safe_runtime_interruption_detail",
]
