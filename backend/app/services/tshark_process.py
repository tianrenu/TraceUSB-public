from __future__ import annotations

from pathlib import Path
from threading import Event
from typing import Mapping, Sequence

from app.services.bounded_process import (
    BoundedProcessLimits,
    BoundedProcessResult,
    BoundedProcessStartError,
    run_bounded_process,
)


DEFAULT_TIMEOUT_SECONDS = 120.0
DEFAULT_STDOUT_LIMIT_BYTES = 64 * 1024 * 1024
DEFAULT_STDERR_LIMIT_BYTES = 256 * 1024
DEFAULT_STDOUT_LINE_LIMIT_BYTES = 1024 * 1024
DEFAULT_MEMORY_SOFT_LIMIT_BYTES = 960 * 1024 * 1024
DEFAULT_MEMORY_HARD_LIMIT_BYTES = 1024 * 1024 * 1024
DEFAULT_POLL_INTERVAL_SECONDS = 0.02


class TsharkProcessStartError(RuntimeError):
    pass


# Compatibility aliases keep the proven PCAP contract stable while the same
# bounded process primitive is reused by non-TShark deterministic tools.
TsharkProcessLimits = BoundedProcessLimits
TsharkProcessResult = BoundedProcessResult


def run_tshark_process(
    invocation: Sequence[str],
    *,
    cwd: Path,
    environment: Mapping[str, str],
    limits: TsharkProcessLimits | None = None,
    cancellation: Event | None = None,
    job_object_enabled: bool | None = None,
) -> TsharkProcessResult:
    try:
        return run_bounded_process(
            invocation,
            cwd=cwd,
            environment=environment,
            limits=limits or TsharkProcessLimits(),
            cancellation=cancellation,
            job_object_enabled=job_object_enabled,
        )
    except BoundedProcessStartError as exc:
        raise TsharkProcessStartError("TShark process could not be started.") from exc


__all__ = [
    "DEFAULT_MEMORY_HARD_LIMIT_BYTES",
    "DEFAULT_MEMORY_SOFT_LIMIT_BYTES",
    "DEFAULT_STDERR_LIMIT_BYTES",
    "DEFAULT_STDOUT_LIMIT_BYTES",
    "DEFAULT_STDOUT_LINE_LIMIT_BYTES",
    "DEFAULT_TIMEOUT_SECONDS",
    "TsharkProcessLimits",
    "TsharkProcessResult",
    "TsharkProcessStartError",
    "run_tshark_process",
]
