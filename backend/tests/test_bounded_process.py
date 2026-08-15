from __future__ import annotations

import os
from pathlib import Path
import sys
from threading import Event, Timer

import pytest

from app.services.bounded_process import (
    BoundedProcessLimits,
    run_bounded_process,
)


def _environment() -> dict[str, str]:
    value = dict(os.environ)
    value["PYTHONUNBUFFERED"] = "1"
    return value


def _limits(
    *,
    timeout: float = 3,
    stdout: int = 64 * 1024,
    stderr: int = 64 * 1024,
    line: int = 64 * 1024,
) -> BoundedProcessLimits:
    return BoundedProcessLimits(
        timeout_seconds=timeout,
        stdout_limit_bytes=stdout,
        stderr_limit_bytes=stderr,
        stdout_line_limit_bytes=line,
        memory_soft_limit_bytes=128 * 1024 * 1024,
        memory_hard_limit_bytes=256 * 1024 * 1024,
        poll_interval_seconds=0.01,
    )


def test_bounded_process_captures_output_without_shell(tmp_path: Path) -> None:
    result = run_bounded_process(
        [
            sys.executable,
            "-c",
            "import sys;print('OUT');sys.stderr.write('ERR\\n')",
        ],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(),
        job_object_enabled=False,
    )

    assert result.return_code == 0
    assert result.stdout.splitlines() == [b"OUT"]
    assert result.stderr.splitlines() == [b"ERR"]
    assert result.job_object_used is False
    assert result.output_limit_exceeded is False


def test_bounded_process_enforces_output_and_timeout(tmp_path: Path) -> None:
    output = run_bounded_process(
        [
            sys.executable,
            "-c",
            "import sys,time;sys.stdout.write('x'*65536);sys.stdout.flush();time.sleep(2)",
        ],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(stdout=1024),
        job_object_enabled=False,
    )
    assert output.stdout_limit_exceeded is True
    assert len(output.stdout) <= 1024

    timed = run_bounded_process(
        [sys.executable, "-c", "import time;time.sleep(5)"],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(timeout=0.1),
        job_object_enabled=False,
    )
    assert timed.timed_out is True
    assert timed.cancelled is False


def test_bounded_process_enforces_cancellation(tmp_path: Path) -> None:
    cancellation = Event()
    timer = Timer(0.1, cancellation.set)
    timer.start()
    try:
        result = run_bounded_process(
            [sys.executable, "-c", "import time;time.sleep(5)"],
            cwd=tmp_path,
            environment=_environment(),
            limits=_limits(timeout=3),
            cancellation=cancellation,
            job_object_enabled=False,
        )
    finally:
        timer.cancel()
    assert result.cancelled is True
    assert result.timed_out is False


def test_bounded_process_limits_reject_unsafe_values() -> None:
    with pytest.raises(ValueError):
        BoundedProcessLimits(memory_soft_limit_bytes=2, memory_hard_limit_bytes=1)
    with pytest.raises(ValueError):
        BoundedProcessLimits(stdout_limit_bytes=0)
