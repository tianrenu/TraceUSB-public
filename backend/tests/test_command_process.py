from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
from threading import Event, Thread
import time

import pytest

from app.services.command_process import run_command_process


def _pid_alive(pid: int) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
    finally:
        kernel32.CloseHandle(handle)


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object contract")
def test_cancellation_kills_real_command_process_tree_and_preserves_partial_output(
    tmp_path: Path,
):
    child_pid_path = tmp_path / "child.pid"
    escaped = str(child_pid_path).replace("'", "''")
    command = (
        "$child=Start-Process powershell -ArgumentList "
        "'-NoProfile','-Command','Start-Sleep -Seconds 120' -PassThru; "
        "[Console]::Out.WriteLine('command-started'); "
        "[Console]::Out.Flush(); "
        f"Set-Content -LiteralPath '{escaped}' -Value $child.Id; "
        "Start-Sleep -Seconds 120"
    )
    cancellation = Event()
    captured = []

    def run() -> None:
        captured.append(
            run_command_process(
                ["powershell", "-NoProfile", "-Command", command],
                cwd=tmp_path,
                environment=os.environ,
                timeout_seconds=60,
                cancellation=cancellation,
            )
        )

    worker = Thread(target=run, name="traceusb-command-kill-test")
    worker.start()
    deadline = time.monotonic() + 15
    while not child_pid_path.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert child_pid_path.is_file()
    child_pid = int(child_pid_path.read_text(encoding="utf-8").strip())
    assert _pid_alive(child_pid)

    cancellation.set()
    worker.join(timeout=15)

    assert not worker.is_alive()
    assert len(captured) == 1
    result = captured[0]
    assert result.cancelled is True
    assert result.timed_out is False
    assert result.job_object_used is True
    assert b"command-started" in result.stdout
    assert not _pid_alive(result.pid)
    assert not _pid_alive(child_pid)


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object contract")
def test_timeout_kills_real_command_process(tmp_path: Path):
    result = run_command_process(
        ["powershell", "-NoProfile", "-Command", "Start-Sleep -Seconds 30"],
        cwd=tmp_path,
        environment=os.environ,
        timeout_seconds=0.2,
    )

    assert result.timed_out is True
    assert result.cancelled is False
    assert not _pid_alive(result.pid)
