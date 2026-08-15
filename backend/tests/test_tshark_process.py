from __future__ import annotations

import os
from pathlib import Path
import sys
import time
from threading import Event, Timer

import pytest

from app.services.tshark_process import (
    TsharkProcessLimits,
    run_tshark_process,
)


pytestmark = pytest.mark.skipif(
    os.name != "nt",
    reason="TShark process supervision contract requires Windows Job Objects.",
)


def _environment() -> dict[str, str]:
    value = dict(os.environ)
    value["PYTHONUNBUFFERED"] = "1"
    return value


def _limits(
    *,
    timeout: float = 5.0,
    stdout: int = 64 * 1024,
    stderr: int = 64 * 1024,
    line: int = 64 * 1024,
    memory_soft: int = 256 * 1024 * 1024,
    memory_hard: int = 512 * 1024 * 1024,
) -> TsharkProcessLimits:
    return TsharkProcessLimits(
        timeout_seconds=timeout,
        stdout_limit_bytes=stdout,
        stderr_limit_bytes=stderr,
        stdout_line_limit_bytes=line,
        memory_soft_limit_bytes=memory_soft,
        memory_hard_limit_bytes=memory_hard,
        poll_interval_seconds=0.01,
    )


def _windows_process_is_alive(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
    finally:
        kernel32.CloseHandle(handle)


def test_tshark_process_captures_bounded_stdout_and_stderr(tmp_path: Path) -> None:
    result = run_tshark_process(
        [
            sys.executable,
            "-c",
            (
                "import sys,time;"
                "sys.stdout.write('OUT\\n');sys.stdout.flush();"
                "sys.stderr.write('ERR\\n');sys.stderr.flush();"
                "time.sleep(0.1)"
            ),
        ],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(),
    )

    assert result.return_code == 0
    assert result.stdout.splitlines() == [b"OUT"]
    assert result.stderr.splitlines() == [b"ERR"]
    assert result.stdout_bytes_observed == len(result.stdout)
    assert result.stderr_bytes_observed == len(result.stderr)
    assert result.peak_private_commit_bytes > 0
    assert result.job_object_used is True
    assert result.cancelled is False
    assert result.timed_out is False
    assert result.memory_limit_exceeded is False
    assert result.output_limit_exceeded is False


def test_tshark_process_handles_rapid_successful_exit_without_job_race(
    tmp_path: Path,
) -> None:
    for _ in range(10):
        result = run_tshark_process(
            [sys.executable, "-c", "pass"],
            cwd=tmp_path,
            environment=_environment(),
            limits=_limits(timeout=2),
        )
        assert result.return_code == 0
        assert result.job_object_used is True
        assert result.cancelled is False
        assert result.timed_out is False


def test_tshark_process_timeout_terminates_job_child_tree(tmp_path: Path) -> None:
    child_pid_path = tmp_path / "child.pid"
    child_code = (
        "import subprocess,sys,time;"
        "from pathlib import Path;"
        "time.sleep(0.2);"
        "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
        f"Path({str(child_pid_path)!r}).write_text(str(child.pid),encoding='ascii');"
        "time.sleep(60)"
    )

    result = run_tshark_process(
        [sys.executable, "-c", child_code],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(timeout=1.0),
    )

    assert result.timed_out is True
    assert child_pid_path.is_file()
    child_pid = int(child_pid_path.read_text(encoding="ascii"))
    deadline = time.monotonic() + 5
    while _windows_process_is_alive(child_pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _windows_process_is_alive(child_pid) is False


@pytest.mark.parametrize(
    ("stream", "expected"),
    [
        ("stdout", "stdout_limit_exceeded"),
        ("stderr", "stderr_limit_exceeded"),
    ],
)
def test_tshark_process_enforces_total_output_limits(
    tmp_path: Path,
    stream: str,
    expected: str,
) -> None:
    target = "sys.stdout" if stream == "stdout" else "sys.stderr"
    result = run_tshark_process(
        [
            sys.executable,
            "-c",
            (
                f"import sys,time;{target}.write('X'*131072);"
                f"{target}.flush();time.sleep(2)"
            ),
        ],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(stdout=1024, stderr=1024),
    )

    assert getattr(result, expected) is True
    assert result.output_limit_exceeded is True
    assert len(result.stdout) <= 1024
    assert len(result.stderr) <= 1024
    assert result.return_code != 0


def test_tshark_process_enforces_stdout_line_limit(tmp_path: Path) -> None:
    result = run_tshark_process(
        [
            sys.executable,
            "-c",
            (
                "import sys,time;sys.stdout.write('X'*4096);"
                "sys.stdout.flush();time.sleep(2)"
            ),
        ],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(stdout=8192, line=1024),
    )

    assert result.stdout_line_limit_exceeded is True
    assert result.output_limit_exceeded is True
    assert len(result.stdout) <= 8192
    assert result.return_code != 0


def test_tshark_process_enforces_timeout(tmp_path: Path) -> None:
    result = run_tshark_process(
        [sys.executable, "-c", "import time;time.sleep(10)"],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(timeout=0.15),
    )

    assert result.timed_out is True
    assert result.cancelled is False
    assert result.return_code != 0
    assert result.elapsed_seconds < 5


def test_tshark_process_enforces_cancellation(tmp_path: Path) -> None:
    cancellation = Event()
    timer = Timer(0.15, cancellation.set)
    timer.start()
    try:
        result = run_tshark_process(
            [sys.executable, "-c", "import time;time.sleep(10)"],
            cwd=tmp_path,
            environment=_environment(),
            limits=_limits(timeout=5),
            cancellation=cancellation,
        )
    finally:
        timer.cancel()

    assert result.cancelled is True
    assert result.timed_out is False
    assert result.return_code != 0


def test_tshark_process_enforces_private_commit_limit(tmp_path: Path) -> None:
    result = run_tshark_process(
        [
            sys.executable,
            "-c",
            (
                "import time;"
                "blocks=[bytearray(1024*1024) for _ in range(80)];"
                "time.sleep(5)"
            ),
        ],
        cwd=tmp_path,
        environment=_environment(),
        limits=_limits(
            timeout=5,
            memory_soft=32 * 1024 * 1024,
            memory_hard=128 * 1024 * 1024,
        ),
    )

    assert result.memory_limit_exceeded is True
    assert result.peak_private_commit_bytes >= 32 * 1024 * 1024
    assert result.return_code != 0
