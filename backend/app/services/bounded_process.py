from __future__ import annotations

from dataclasses import dataclass
import contextlib
import os
from pathlib import Path
import subprocess
from threading import Event, Lock, Thread
import time
from typing import Mapping, Sequence

from app.services.agent_runtime_process import _WindowsJobObject


DEFAULT_TIMEOUT_SECONDS = 120.0
DEFAULT_STDOUT_LIMIT_BYTES = 64 * 1024 * 1024
DEFAULT_STDERR_LIMIT_BYTES = 256 * 1024
DEFAULT_STDOUT_LINE_LIMIT_BYTES = 1024 * 1024
DEFAULT_MEMORY_SOFT_LIMIT_BYTES = 960 * 1024 * 1024
DEFAULT_MEMORY_HARD_LIMIT_BYTES = 1024 * 1024 * 1024
DEFAULT_POLL_INTERVAL_SECONDS = 0.02
_READ_CHUNK_BYTES = 64 * 1024


class BoundedProcessStartError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BoundedProcessLimits:
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    stdout_limit_bytes: int = DEFAULT_STDOUT_LIMIT_BYTES
    stderr_limit_bytes: int = DEFAULT_STDERR_LIMIT_BYTES
    stdout_line_limit_bytes: int = DEFAULT_STDOUT_LINE_LIMIT_BYTES
    memory_soft_limit_bytes: int = DEFAULT_MEMORY_SOFT_LIMIT_BYTES
    memory_hard_limit_bytes: int = DEFAULT_MEMORY_HARD_LIMIT_BYTES
    poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS

    def __post_init__(self) -> None:
        if self.timeout_seconds <= 0 or self.poll_interval_seconds <= 0:
            raise ValueError("Bounded process timeouts must be positive.")
        for name in (
            "stdout_limit_bytes",
            "stderr_limit_bytes",
            "stdout_line_limit_bytes",
            "memory_soft_limit_bytes",
            "memory_hard_limit_bytes",
        ):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer.")
        if self.memory_soft_limit_bytes >= self.memory_hard_limit_bytes:
            raise ValueError(
                "Bounded process soft memory limit must be below the hard limit."
            )


@dataclass(frozen=True, slots=True)
class BoundedProcessResult:
    pid: int
    return_code: int
    stdout: bytes
    stderr: bytes
    stdout_bytes_observed: int
    stderr_bytes_observed: int
    peak_private_commit_bytes: int
    elapsed_seconds: float
    cancelled: bool
    timed_out: bool
    memory_limit_exceeded: bool
    stdout_limit_exceeded: bool
    stderr_limit_exceeded: bool
    stdout_line_limit_exceeded: bool
    job_object_used: bool

    @property
    def output_limit_exceeded(self) -> bool:
        return (
            self.stdout_limit_exceeded
            or self.stderr_limit_exceeded
            or self.stdout_line_limit_exceeded
        )


class _BoundedCollector:
    def __init__(self, *, byte_limit: int, line_limit: int | None):
        self._byte_limit = byte_limit
        self._line_limit = line_limit
        self._buffer = bytearray()
        self._observed = 0
        self._current_line = 0
        self._byte_overflow = False
        self._line_overflow = False
        self._lock = Lock()

    def consume(self, chunk: bytes) -> None:
        if not chunk:
            return
        with self._lock:
            self._observed += len(chunk)
            remaining = max(0, self._byte_limit - len(self._buffer))
            if remaining:
                self._buffer.extend(chunk[:remaining])
            if len(chunk) > remaining:
                self._byte_overflow = True
            if self._line_limit is not None:
                for value in chunk:
                    if value == 0x0A:
                        self._current_line = 0
                    else:
                        self._current_line += 1
                        if self._current_line > self._line_limit:
                            self._line_overflow = True

    def snapshot(self) -> tuple[bytes, int, bool, bool]:
        with self._lock:
            return (
                bytes(self._buffer),
                self._observed,
                self._byte_overflow,
                self._line_overflow,
            )

    @property
    def overflowed(self) -> bool:
        with self._lock:
            return self._byte_overflow or self._line_overflow


def run_bounded_process(
    invocation: Sequence[str],
    *,
    cwd: Path,
    environment: Mapping[str, str],
    limits: BoundedProcessLimits | None = None,
    cancellation: Event | None = None,
    job_object_enabled: bool | None = None,
) -> BoundedProcessResult:
    """Run an argv-only child process under output/time/memory/tree bounds."""

    if not invocation or any(type(item) is not str or not item for item in invocation):
        raise ValueError("Bounded process invocation must contain non-empty strings.")
    actual_limits = limits or BoundedProcessLimits()
    enabled = os.name == "nt" if job_object_enabled is None else job_object_enabled
    if enabled and os.name != "nt":
        raise RuntimeError("Windows bounded-process Job Object is unavailable.")

    stdout_collector = _BoundedCollector(
        byte_limit=actual_limits.stdout_limit_bytes,
        line_limit=actual_limits.stdout_line_limit_bytes,
    )
    stderr_collector = _BoundedCollector(
        byte_limit=actual_limits.stderr_limit_bytes,
        line_limit=None,
    )
    started_at = time.monotonic()
    creationflags = 0x00000200 if os.name == "nt" else 0
    try:
        process = subprocess.Popen(
            list(invocation),
            cwd=str(Path(cwd).resolve()),
            env=dict(environment),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )
    except (OSError, ValueError) as exc:
        raise BoundedProcessStartError(
            "Bounded child process could not be started."
        ) from exc
    if process.stdout is None or process.stderr is None:
        with contextlib.suppress(Exception):
            process.kill()
        with contextlib.suppress(Exception):
            process.wait(timeout=5)
        raise BoundedProcessStartError("Bounded child process pipes are unavailable.")

    stdout_thread = Thread(
        target=_drain_stream,
        args=(process.stdout, stdout_collector),
        name="traceusb-bounded-stdout",
        daemon=True,
    )
    stderr_thread = Thread(
        target=_drain_stream,
        args=(process.stderr, stderr_collector),
        name="traceusb-bounded-stderr",
        daemon=True,
    )
    stdout_thread.start()
    stderr_thread.start()

    job: _WindowsJobObject | None = None
    memory_reader: _WindowsPrivateCommitReader | None = None
    cancelled = False
    timed_out = False
    memory_limit_exceeded = False
    peak_private_commit = 0
    try:
        if enabled:
            try:
                job = _WindowsJobObject(
                    process.pid,
                    process_memory_limit_bytes=actual_limits.memory_hard_limit_bytes,
                    job_memory_limit_bytes=actual_limits.memory_hard_limit_bytes,
                )
                memory_reader = _WindowsPrivateCommitReader(process.pid)
            except BaseException:
                _terminate_process_tree(process, job)
                job = None
                raise

        deadline = started_at + actual_limits.timeout_seconds
        while process.poll() is None:
            if cancellation is not None and cancellation.is_set():
                cancelled = True
                break
            if time.monotonic() >= deadline:
                timed_out = True
                break
            if stdout_collector.overflowed or stderr_collector.overflowed:
                break
            if memory_reader is not None:
                try:
                    current_commit = memory_reader.private_commit_bytes()
                except OSError:
                    if process.poll() is not None:
                        break
                    raise
                peak_private_commit = max(peak_private_commit, current_commit)
                if current_commit >= actual_limits.memory_soft_limit_bytes:
                    memory_limit_exceeded = True
                    break
            time.sleep(actual_limits.poll_interval_seconds)

        if (
            cancelled
            or timed_out
            or memory_limit_exceeded
            or stdout_collector.overflowed
            or stderr_collector.overflowed
        ):
            _terminate_process_tree(process, job)
            job = None
        else:
            process.wait()
            if memory_reader is not None:
                with contextlib.suppress(OSError):
                    peak_private_commit = max(
                        peak_private_commit,
                        memory_reader.private_commit_bytes(),
                    )
    finally:
        if memory_reader is not None:
            memory_reader.close()
        if job is not None:
            job.close()
        if process.poll() is None:
            with contextlib.suppress(Exception):
                process.kill()
            with contextlib.suppress(Exception):
                process.wait(timeout=5)
        stdout_thread.join(timeout=5)
        stderr_thread.join(timeout=5)
        with contextlib.suppress(Exception):
            process.stdout.close()
        with contextlib.suppress(Exception):
            process.stderr.close()
        if stdout_thread.is_alive():
            stdout_thread.join(timeout=1)
        if stderr_thread.is_alive():
            stderr_thread.join(timeout=1)

    stdout, stdout_observed, stdout_overflow, line_overflow = (
        stdout_collector.snapshot()
    )
    stderr, stderr_observed, stderr_overflow, _ = stderr_collector.snapshot()
    return BoundedProcessResult(
        pid=process.pid,
        return_code=int(process.returncode if process.returncode is not None else -1),
        stdout=stdout,
        stderr=stderr,
        stdout_bytes_observed=stdout_observed,
        stderr_bytes_observed=stderr_observed,
        peak_private_commit_bytes=peak_private_commit,
        elapsed_seconds=max(0.0, time.monotonic() - started_at),
        cancelled=cancelled,
        timed_out=timed_out,
        memory_limit_exceeded=memory_limit_exceeded,
        stdout_limit_exceeded=stdout_overflow,
        stderr_limit_exceeded=stderr_overflow,
        stdout_line_limit_exceeded=line_overflow,
        job_object_used=bool(enabled),
    )


def _drain_stream(stream, collector: _BoundedCollector) -> None:
    try:
        while True:
            read_chunk = getattr(stream, "read1", stream.read)
            chunk = read_chunk(_READ_CHUNK_BYTES)
            if not chunk:
                return
            collector.consume(chunk)
    except (OSError, ValueError):
        return


def _terminate_process_tree(
    process: subprocess.Popen[bytes],
    job: _WindowsJobObject | None,
) -> None:
    if job is not None:
        with contextlib.suppress(Exception):
            job.terminate()
        job.close()
    elif process.poll() is None:
        with contextlib.suppress(Exception):
            process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(Exception):
            process.kill()
        with contextlib.suppress(Exception):
            process.wait(timeout=5)


class _WindowsPrivateCommitReader:
    def __init__(self, pid: int):
        if os.name != "nt":
            raise RuntimeError("Windows process memory monitoring is unavailable.")
        import ctypes
        from ctypes import wintypes

        class ProcessMemoryCountersEx(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(ProcessMemoryCountersEx),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        handle = kernel32.OpenProcess(0x0410, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._ctypes = ctypes
        self._kernel32 = kernel32
        self._psapi = psapi
        self._counter_type = ProcessMemoryCountersEx
        self._handle = handle

    def private_commit_bytes(self) -> int:
        counter = self._counter_type()
        counter.cb = self._ctypes.sizeof(counter)
        if not self._psapi.GetProcessMemoryInfo(
            self._handle,
            self._ctypes.byref(counter),
            counter.cb,
        ):
            raise OSError("Bounded process memory information is unavailable.")
        return int(counter.PrivateUsage)

    def close(self) -> None:
        handle = getattr(self, "_handle", None)
        if handle:
            self._kernel32.CloseHandle(handle)
            self._handle = None


__all__ = [
    "BoundedProcessLimits",
    "BoundedProcessResult",
    "BoundedProcessStartError",
    "run_bounded_process",
]
