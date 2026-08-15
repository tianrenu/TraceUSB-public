from __future__ import annotations

import contextlib
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Event
import time
from typing import Mapping, Sequence

from app.services.agent_runtime_process import _WindowsJobObject


@dataclass(frozen=True, slots=True)
class CommandProcessResult:
    pid: int
    return_code: int
    stdout: bytes
    stderr: bytes
    cancelled: bool
    timed_out: bool
    job_object_used: bool


def run_command_process(
    invocation: Sequence[str],
    *,
    cwd: Path,
    environment: Mapping[str, str],
    timeout_seconds: float,
    cancellation: Event | None = None,
    job_object_enabled: bool | None = None,
    poll_interval_seconds: float = 0.05,
) -> CommandProcessResult:
    """Run a Command with a kill-on-close process-tree boundary.

    Cancellation and timeout return captured partial output instead of raising;
    the durable caller decides whether the domain outcome is cancelled,
    timed_out, or outcome_unknown.
    """

    if not invocation or any(type(item) is not str or not item for item in invocation):
        raise ValueError("Command invocation must contain non-empty strings.")
    if timeout_seconds <= 0 or poll_interval_seconds <= 0:
        raise ValueError("Command process timeouts must be positive.")
    enabled = os.name == "nt" if job_object_enabled is None else job_object_enabled
    if enabled and os.name != "nt":
        raise RuntimeError("Windows Command Job Object is unavailable on this platform.")

    creationflags = 0x00000200 if os.name == "nt" else 0
    with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
        process = subprocess.Popen(
            list(invocation),
            cwd=str(Path(cwd).resolve()),
            env=dict(environment),
            stdin=subprocess.DEVNULL,
            stdout=stdout_file,
            stderr=stderr_file,
            creationflags=creationflags,
        )
        job = None
        cancelled = False
        timed_out = False
        deadline = time.monotonic() + float(timeout_seconds)
        try:
            if enabled:
                try:
                    job = _WindowsJobObject(process.pid)
                except BaseException:
                    with contextlib.suppress(Exception):
                        process.kill()
                    with contextlib.suppress(Exception):
                        process.wait(timeout=5)
                    raise
            while process.poll() is None:
                if cancellation is not None and cancellation.wait(poll_interval_seconds):
                    cancelled = True
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                if cancellation is None:
                    time.sleep(poll_interval_seconds)
            if cancelled or timed_out:
                if job is not None:
                    job.close()
                    job = None
                elif process.poll() is None:
                    with contextlib.suppress(Exception):
                        process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(Exception):
                        process.kill()
                    process.wait(timeout=5)
            else:
                process.wait()
        finally:
            if job is not None:
                job.close()
            if process.poll() is None:
                with contextlib.suppress(Exception):
                    process.kill()
                with contextlib.suppress(Exception):
                    process.wait(timeout=5)
        stdout_file.seek(0)
        stderr_file.seek(0)
        return CommandProcessResult(
            pid=process.pid,
            return_code=int(process.returncode if process.returncode is not None else -1),
            stdout=stdout_file.read(),
            stderr=stderr_file.read(),
            cancelled=cancelled,
            timed_out=timed_out,
            job_object_used=bool(enabled),
        )


__all__ = ["CommandProcessResult", "run_command_process"]
