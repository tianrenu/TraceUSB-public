"""Fail-closed ownership and ready-file helpers for synthetic process-kill probes.

This module is intentionally probe-only.  It does not expose a production API,
launcher flag, HTTP fault hook, or arbitrary-PID kill primitive.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping
from uuid import uuid4


READY_SCHEMA_VERSION = "traceusb.process_ready.v1"
_UTC_SUFFIX = re.compile(r"Z$")
_REQUIRED_KEYS = frozenset(
    {
        "schema_version",
        "ready_id",
        "case_id",
        "run_id",
        "pid",
        "parent_pid",
        "executable",
        "process_created_at",
        "probe_started_at",
        "gateway_port",
        "mcp_port",
        "owner_generation",
        "lease_expires_at",
        "completed_prefix",
    }
)
_OPTIONAL_KEYS = frozenset({"backend_pid", "runtime_pid"})


class ProcessOwnershipError(ValueError):
    """Ready file or process identity cannot be proven to belong to this probe."""


@dataclass(frozen=True, slots=True)
class OwnedProcessIdentity:
    case_id: str
    run_id: str
    pid: int
    parent_pid: int
    executable: Path
    process_created_at: datetime
    probe_started_at: datetime
    gateway_port: int
    mcp_port: int
    owner_generation: int
    lease_expires_at: datetime
    completed_prefix: tuple[str, ...]
    ready_id: str


@dataclass(frozen=True, slots=True)
class LiveProcessIdentity:
    """Identity queried from the live Windows process table/handle."""

    pid: int
    parent_pid: int
    executable: Path
    process_created_at: datetime


class OwnedProcessHandle:
    """A query/terminate handle kept open across the final ownership check."""

    def __init__(self, handle: Any, identity: LiveProcessIdentity):
        self.handle = handle
        self.identity = identity
        self._closed = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if os.name != "nt":
            return
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle(self.handle)

    def __enter__(self) -> "OwnedProcessHandle":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _canonical_json_bytes(payload: Mapping[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )


def _parse_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ProcessOwnershipError(f"ready field {field!r} is not a timestamp")
    normalized = _UTC_SUFFIX.sub("+00:00", value)
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ProcessOwnershipError(f"ready field {field!r} is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ProcessOwnershipError(f"ready field {field!r} must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _positive_int(value: Any, field: str, *, allow_zero: bool = False) -> int:
    if type(value) is not int or (value < 0 if allow_zero else value <= 0):
        raise ProcessOwnershipError(f"ready field {field!r} is invalid")
    return value


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProcessOwnershipError(f"ready file contains duplicate field {key!r}")
        result[key] = value
    return result


def _validate_payload(
    payload: Mapping[str, Any],
    *,
    expected_case_id: str | None,
    expected_run_id: str | None,
    now: datetime,
    max_age: timedelta,
) -> OwnedProcessIdentity:
    if not _REQUIRED_KEYS.issubset(payload) or bool(set(payload) - _REQUIRED_KEYS - _OPTIONAL_KEYS):
        missing = sorted(_REQUIRED_KEYS - set(payload))
        extra = sorted(set(payload) - _REQUIRED_KEYS - _OPTIONAL_KEYS)
        raise ProcessOwnershipError(f"ready fields mismatch; missing={missing}, extra={extra}")
    if payload["schema_version"] != READY_SCHEMA_VERSION:
        raise ProcessOwnershipError("ready schema version is unsupported")
    ready_id = payload["ready_id"]
    if not isinstance(ready_id, str) or not ready_id:
        raise ProcessOwnershipError("ready_id is invalid")
    case_id = payload["case_id"]
    run_id = payload["run_id"]
    if not isinstance(case_id, str) or not case_id or not isinstance(run_id, str) or not run_id:
        raise ProcessOwnershipError("case_id/run_id are invalid")
    if expected_case_id is not None and case_id != expected_case_id:
        raise ProcessOwnershipError("ready Case does not match current probe")
    if expected_run_id is not None and run_id != expected_run_id:
        raise ProcessOwnershipError("ready Run does not match current probe")
    pid = _positive_int(payload["pid"], "pid")
    parent_pid = _positive_int(payload["parent_pid"], "parent_pid", allow_zero=True)
    executable = payload["executable"]
    if not isinstance(executable, str) or not executable or not Path(executable).is_absolute():
        raise ProcessOwnershipError("executable must be an absolute path")
    process_created_at = _parse_timestamp(payload["process_created_at"], "process_created_at")
    probe_started_at = _parse_timestamp(payload["probe_started_at"], "probe_started_at")
    if process_created_at < probe_started_at:
        raise ProcessOwnershipError("process was created before this probe")
    if process_created_at - now > timedelta(seconds=5):
        raise ProcessOwnershipError("process creation time is in the future")
    if now - probe_started_at > max_age:
        raise ProcessOwnershipError("ready file is stale")
    gateway_port = _positive_int(payload["gateway_port"], "gateway_port")
    mcp_port = _positive_int(payload["mcp_port"], "mcp_port")
    if gateway_port == mcp_port or gateway_port > 65535 or mcp_port > 65535:
        raise ProcessOwnershipError("listener ports are invalid")
    owner_generation = _positive_int(payload["owner_generation"], "owner_generation", allow_zero=True)
    lease_expires_at = _parse_timestamp(payload["lease_expires_at"], "lease_expires_at")
    prefix = payload["completed_prefix"]
    if type(prefix) is not list or any(not isinstance(item, str) or not item for item in prefix):
        raise ProcessOwnershipError("completed_prefix is invalid")
    return OwnedProcessIdentity(
        case_id=case_id,
        run_id=run_id,
        pid=pid,
        parent_pid=parent_pid,
        executable=Path(executable),
        process_created_at=process_created_at,
        probe_started_at=probe_started_at,
        gateway_port=gateway_port,
        mcp_port=mcp_port,
        owner_generation=owner_generation,
        lease_expires_at=lease_expires_at,
        completed_prefix=tuple(prefix),
        ready_id=ready_id,
    )


def write_ready_file(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically publish a strict ready payload owned by the current probe."""

    candidate = dict(payload)
    candidate.setdefault("schema_version", READY_SCHEMA_VERSION)
    candidate.setdefault("ready_id", f"READY-{uuid4().hex}")
    # Validate before publishing; a malformed readiness signal must never be
    # observable by the parent process.
    _validate_payload(
        candidate,
        expected_case_id=None,
        expected_run_id=None,
        now=datetime.now(timezone.utc),
        max_age=timedelta(days=365),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_bytes(_canonical_json_bytes(candidate))
    os.replace(temporary, path)


def read_ready_file(
    path: Path,
    *,
    expected_case_id: str,
    expected_run_id: str | None,
    now: datetime | None = None,
    max_age_seconds: int = 120,
) -> OwnedProcessIdentity:
    if max_age_seconds <= 0:
        raise ValueError("max_age_seconds must be positive")
    try:
        raw = path.read_bytes()
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_reject_duplicate_pairs)
    except ProcessOwnershipError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ProcessOwnershipError("ready file is unreadable") from exc
    if type(payload) is not dict:
        raise ProcessOwnershipError("ready file root must be an object")
    return _validate_payload(
        payload,
        expected_case_id=expected_case_id,
        expected_run_id=expected_run_id,
        now=(now or datetime.now(timezone.utc)).astimezone(timezone.utc),
        max_age=timedelta(seconds=max_age_seconds),
    )


def assert_owned_process(
    identity: OwnedProcessIdentity,
    *,
    expected_executable: Path,
    expected_parent_pid: int,
    fixture_started_at: datetime,
    now: datetime | None = None,
) -> None:
    """Apply the final path/parent/creation-time fence before an OS kill."""

    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    canonical_identity = os.path.normcase(os.path.realpath(identity.executable))
    canonical_expected = os.path.normcase(os.path.realpath(expected_executable))
    if canonical_identity != canonical_expected:
        raise ProcessOwnershipError("process executable does not match owned fixture")
    if identity.parent_pid != expected_parent_pid:
        raise ProcessOwnershipError("process parent does not match owned fixture")
    started = fixture_started_at.astimezone(timezone.utc)
    if identity.process_created_at < started:
        raise ProcessOwnershipError("process predates the current fixture")
    if identity.process_created_at - current > timedelta(seconds=5):
        raise ProcessOwnershipError("process creation time is in the future")


class _FileTime(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class _ProcessEntry32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def _require_windows() -> Any:
    if os.name != "nt":
        raise ProcessOwnershipError("live process identity requires Windows")
    return ctypes.WinDLL("kernel32", use_last_error=True)


def _filetime_datetime(value: _FileTime) -> datetime:
    ticks = (int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)
    unix_ticks = ticks - 116444736000000000
    if unix_ticks <= 0:
        raise ProcessOwnershipError("live process creation time is invalid")
    return datetime.fromtimestamp(unix_ticks / 10_000_000, tz=timezone.utc)


def _parent_pid_from_snapshot(pid: int) -> int:
    kernel32 = _require_windows()
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    invalid = wintypes.HANDLE(-1).value
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snapshot or snapshot == invalid:
        raise ProcessOwnershipError("process snapshot could not be opened")
    try:
        entry = _ProcessEntry32W()
        entry.dwSize = ctypes.sizeof(_ProcessEntry32W)
        found = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while found:
            if int(entry.th32ProcessID) == pid:
                return int(entry.th32ParentProcessID)
            found = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    raise ProcessOwnershipError("live process parent was not found")


def _query_identity_from_handle(handle: Any, pid: int) -> LiveProcessIdentity:
    kernel32 = _require_windows()
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_FileTime),
        ctypes.POINTER(_FileTime),
        ctypes.POINTER(_FileTime),
        ctypes.POINTER(_FileTime),
    ]
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    buffer = ctypes.create_unicode_buffer(32_768)
    length = wintypes.DWORD(len(buffer))
    if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
        raise ProcessOwnershipError("live process executable could not be queried")
    creation = _FileTime()
    exit_time = _FileTime()
    kernel_time = _FileTime()
    user_time = _FileTime()
    if not kernel32.GetProcessTimes(
        handle,
        ctypes.byref(creation),
        ctypes.byref(exit_time),
        ctypes.byref(kernel_time),
        ctypes.byref(user_time),
    ):
        raise ProcessOwnershipError("live process creation time could not be queried")
    return LiveProcessIdentity(
        pid=pid,
        parent_pid=_parent_pid_from_snapshot(pid),
        executable=Path(buffer.value[: int(length.value)]).resolve(),
        process_created_at=_filetime_datetime(creation),
    )


def query_live_process_identity(pid: int) -> LiveProcessIdentity:
    """Query path, parent and creation time from the current OS process table."""

    kernel32 = _require_windows()
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    if type(pid) is not int or pid <= 0:
        raise ProcessOwnershipError("live process PID is invalid")
    handle = kernel32.OpenProcess(0x00100000 | 0x00001000, False, pid)
    if not handle:
        raise ProcessOwnershipError("live process could not be opened for query")
    try:
        return _query_identity_from_handle(handle, pid)
    finally:
        kernel32.CloseHandle(handle)


def open_owned_process(
    identity: OwnedProcessIdentity,
    *,
    expected_executable: Path,
    expected_parent_pid: int,
    fixture_started_at: datetime,
    creation_tolerance_seconds: float = 2.0,
) -> OwnedProcessHandle:
    """Freshly query a PID and return the same handle used for termination.

    The ready file is only a claim.  This function re-queries the live process
    path/parent/creation time and keeps the query/terminate handle open to close
    the PID-reuse/TOCTOU gap between validation and kill.
    """

    if os.name != "nt":
        raise ProcessOwnershipError("live process identity requires Windows")
    if creation_tolerance_seconds <= 0:
        raise ValueError("creation_tolerance_seconds must be positive")
    kernel32 = _require_windows()
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    access = 0x0001 | 0x00100000 | 0x00001000  # TERMINATE | SYNCHRONIZE | QUERY_LIMITED
    handle = kernel32.OpenProcess(access, False, identity.pid)
    if not handle:
        raise ProcessOwnershipError("owned process could not be opened for termination")
    try:
        live = _query_identity_from_handle(handle, identity.pid)
        expected = os.path.normcase(os.path.realpath(expected_executable))
        observed = os.path.normcase(os.path.realpath(live.executable))
        claimed = os.path.normcase(os.path.realpath(identity.executable))
        if observed != expected or claimed != expected:
            raise ProcessOwnershipError("live process executable does not match owned fixture")
        if live.parent_pid != expected_parent_pid or live.parent_pid != identity.parent_pid:
            raise ProcessOwnershipError("live process parent does not match owned fixture")
        started = fixture_started_at.astimezone(timezone.utc)
        if live.process_created_at < started:
            raise ProcessOwnershipError("live process predates the current fixture")
        if abs((live.process_created_at - identity.process_created_at).total_seconds()) > creation_tolerance_seconds:
            raise ProcessOwnershipError("live process creation time differs from ready claim")
        return OwnedProcessHandle(handle, live)
    except BaseException:
        kernel32.CloseHandle(handle)
        raise


def terminate_owned_process(process: OwnedProcessHandle, *, exit_code: int = 0x5A) -> None:
    """Terminate only the already-validated, still-open owned process handle."""

    if process._closed or os.name != "nt":
        raise ProcessOwnershipError("owned process handle is closed or platform is unsupported")
    kernel32 = _require_windows()
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateProcess.restype = wintypes.BOOL
    if not kernel32.TerminateProcess(process.handle, exit_code):
        raise ProcessOwnershipError("owned process termination failed")


def wait_owned_process(
    process: OwnedProcessHandle,
    *,
    timeout_seconds: float = 20.0,
) -> int:
    """Wait on the same owned handle and return its OS exit code."""

    if process._closed or os.name != "nt":
        raise ProcessOwnershipError("owned process handle is closed or platform is unsupported")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    kernel32 = _require_windows()
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    result = kernel32.WaitForSingleObject(process.handle, int(timeout_seconds * 1000))
    if result != 0:
        raise ProcessOwnershipError("owned process did not exit before timeout")
    exit_code = wintypes.DWORD()
    if not kernel32.GetExitCodeProcess(process.handle, ctypes.byref(exit_code)):
        raise ProcessOwnershipError("owned process exit code could not be queried")
    return int(exit_code.value)


__all__ = [
    "LiveProcessIdentity",
    "OwnedProcessIdentity",
    "OwnedProcessHandle",
    "ProcessOwnershipError",
    "READY_SCHEMA_VERSION",
    "assert_owned_process",
    "open_owned_process",
    "query_live_process_identity",
    "read_ready_file",
    "terminate_owned_process",
    "wait_owned_process",
    "write_ready_file",
]
