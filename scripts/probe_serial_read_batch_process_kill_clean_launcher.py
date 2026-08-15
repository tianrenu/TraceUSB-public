"""3B process-failure and clean-launcher Gate for the dormant serial-read policy.

This is a probe-only orchestrator.  It deliberately runs the existing failure
probes as child processes and then exercises a freshly built local
``TraceUSB.exe`` with the closed synthetic provider.  It never changes the
production serial-read default (``REJECT``), never accepts an arbitrary PID,
and never sends a live provider request.

The evidence emitted by this file is local synthetic evidence only.  It is not
a customer, Windows 10, SSD, signing, or public-release verification.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import RunStatus  # noqa: E402
from app.services.cases import safe_case_dir  # noqa: E402
from app.services.agent_runtime_config import agent_runtime_state_root  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from process_kill_guard import (  # noqa: E402
    ProcessOwnershipError,
    assert_owned_process,
    open_owned_process,
    read_ready_file,
    query_live_process_identity,
    terminate_owned_process,
    wait_owned_process,
    write_ready_file,
)


SCHEMA_VERSION = "traceusb.serial_read_batch_process_kill_clean_launcher.v1"
CANDIDATE_SCHEMA_VERSION = "traceusb.serial_read_batch_compatibility_lifecycle.v1"
PROBE_SCHEMA_VERSION = "traceusb.test_codex_provider_script.v1"
DEFAULT_POLICY = "REJECT"
CANDIDATE_POLICY = "SERIAL_READ_BATCH_V1"
REQUIRED_RUNTIME_PROBES = (
    "runtime_kill",
    "backend_kill",
    "gateway_listener_crash",
    "mcp_listener_crash",
)
REQUIRED_EVIDENCE_KEYS = (
    *REQUIRED_RUNTIME_PROBES,
    "source_case_cleanup",
    "clean_launcher",
    "default_reject",
    "backend_process_killed",
    "startup_recovery",
    "terminal_artifact_absent",
    "package_immutable_baseline_equal",
    "case_cleanup",
    "serial_cutpoint_matrix",
)
REQUIRED_CANDIDATE_EVIDENCE_KEYS = tuple(
    "default_enabled" if key == "default_reject" else key
    for key in REQUIRED_EVIDENCE_KEYS
)
MUTABLE_PACKAGE_PREFIXES = ("cases/", "logs/", "audit/", "exports/")
MUTABLE_PACKAGE_FILES = {"config/runtime_settings.json"}
PORT_RE = re.compile(r"(?:gateway|mcp)[_-]port[= ]+(\d+)|127\.0\.0\.1:(\d+)", re.I)


class GateFailure(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(code if not detail else f"{code}: {detail}")


@dataclass(frozen=True, slots=True)
class ProcessRecord:
    pid: int
    parent_pid: int
    executable: Path
    command_line: str
    created_at: datetime


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _case_id(prefix: str) -> str:
    return f"CASE-{_utc_now():%Y%m%d}-3B-{prefix}-{uuid4().hex[:8].upper()}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _redact(value: str, home: Path) -> str:
    result = value.replace("MiniMax_API_KEY", "[SECRET_NAME]")
    for candidate in (
        os.environ.get("MiniMax_API_KEY", ""),
        os.environ.get("DASHSCOPE_API_KEY", ""),
    ):
        if candidate:
            result = result.replace(candidate, "[SECRET]")
    local_env = home / "config" / "local.env"
    if local_env.is_file():
        for line in local_env.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            if "=" in line:
                _, value = line.split("=", 1)
                if value.strip():
                    result = result.replace(value.strip().strip('"\''), "[SECRET]")
    return result[-4000:]


def _run_command(
    command: list[str],
    *,
    cwd: Path = ROOT,
    timeout: float,
    home: Path,
) -> tuple[int, str]:
    environment = dict(os.environ)
    environment.pop("MiniMax_API_KEY", None)
    environment.pop("DASHSCOPE_API_KEY", None)
    completed = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return completed.returncode, _redact(completed.stdout, home)


def _is_pid_alive(pid: int) -> bool:
    if os.name != "nt" or type(pid) is not int or pid <= 0:
        return False
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
    finally:
        kernel32.CloseHandle(handle)


def _port_closed(port: int) -> bool:
    if type(port) is not int or port <= 0 or port > 65535:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.4)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _port_accepting(port: int) -> bool:
    if type(port) is not int or port <= 0 or port > 65535:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.4)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _parse_wmi_datetime(value: Any) -> datetime:
    if isinstance(value, str) and value.startswith("/Date(") and value.endswith(")/"):
        try:
            milliseconds = int(value[6:-2])
            return datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
        except (TypeError, ValueError, OSError):
            pass
    if isinstance(value, str) and len(value) >= 14 and value[:14].isdigit():
        try:
            return datetime.strptime(value[:14], "%Y%m%d%H%M%S").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            pass
    return _utc_now()


def _process_snapshot() -> dict[int, ProcessRecord]:
    """Read an immutable process snapshot without broad kill/enumeration APIs."""

    if os.name != "nt":
        return {}
    script = (
        "Get-CimInstance Win32_Process | "
        "Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine,CreationDate | "
        "ConvertTo-Json -Compress"
    )
    completed = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=30,
    )
    if completed.returncode != 0:
        raise GateFailure("process_snapshot_failed", _redact(completed.stderr, ROOT))
    raw = json.loads(completed.stdout or "[]")
    items = raw if isinstance(raw, list) else [raw]
    snapshot: dict[int, ProcessRecord] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            pid = int(item.get("ProcessId"))
            parent = int(item.get("ParentProcessId") or 0)
        except (TypeError, ValueError):
            continue
        executable = Path(str(item.get("ExecutablePath") or ""))
        snapshot[pid] = ProcessRecord(
            pid=pid,
            parent_pid=parent,
            executable=executable,
            command_line=str(item.get("CommandLine") or ""),
            created_at=_parse_wmi_datetime(item.get("CreationDate")),
        )
    return snapshot


def _descendants(snapshot: dict[int, ProcessRecord], root_pid: int) -> set[int]:
    found: set[int] = set()
    changed = True
    while changed:
        changed = False
        for record in snapshot.values():
            if record.pid == root_pid or record.pid in found:
                continue
            if record.parent_pid == root_pid or record.parent_pid in found:
                found.add(record.pid)
                changed = True
    return found


def _process_ports(records: Iterable[ProcessRecord]) -> set[int]:
    ports = {8765}
    for record in records:
        for match in PORT_RE.finditer(record.command_line):
            value = int(match.group(1) or match.group(2))
            if 1 <= value <= 65535:
                ports.add(value)
    return ports


def _prepare_probe_home(target: Path) -> tuple[Path, str]:
    """Create a disposable home with the current pinned Runtime sidecar."""

    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    lock_path = ROOT / "runtime" / "agent" / "codex-source.lock.json"
    config_path = ROOT / "runtime" / "agent" / "config" / "traceusb-runtime.toml"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    commit = str(lock["commit"])
    source_component = ROOT / "build" / "agent-runtime" / commit
    if not (source_component / "traceusb-agent-runtime.exe").is_file():
        raise GateFailure("pinned_runtime_missing", str(source_component))
    agent_root = target / "runtime" / "agent"
    (agent_root / "config").mkdir(parents=True)
    shutil.copy2(lock_path, agent_root / lock_path.name)
    shutil.copy2(config_path, agent_root / "config" / config_path.name)
    target_component = agent_root / commit
    (target_component / "licenses").mkdir(parents=True)
    for relative in (
        "traceusb-agent-runtime.exe",
        "component.json",
        "licenses/LICENSE",
        "licenses/NOTICE",
    ):
        source_path = source_component / relative
        if not source_path.is_file():
            raise GateFailure("pinned_runtime_component_file_missing", str(source_path))
        shutil.copy2(source_path, target_component / relative)
    for relative in ("cases", "logs", "audit", "exports", "config"):
        (target / relative).mkdir(parents=True, exist_ok=True)
    return target, commit


def _owned_case_cleanup(home: Path, case_ids: Iterable[str]) -> bool:
    cases_root = (home / "cases").resolve()
    if not cases_root.is_dir():
        return True
    ok = True
    for case_id in case_ids:
        try:
            case_dir = safe_case_dir(RuntimePaths.from_home(home), case_id).resolve()
            if case_dir.parent != cases_root:
                ok = False
                continue
            if not _cleanup_case_dir(case_dir):
                ok = False
        except Exception:
            ok = False
    return ok and all(
        not (cases_root / case_id).exists() for case_id in set(case_ids)
    )


def _cleanup_case_dir(case_dir: Path) -> bool:
    """Remove one owned Case, including Runtime rollout files over MAX_PATH."""

    cleanup_target = case_dir
    if os.name == "nt":
        cleanup_target = Path("\\\\?\\" + str(case_dir.resolve()))
    for _ in range(30):
        if not cleanup_target.exists() and not case_dir.exists():
            return True
        try:
            shutil.rmtree(cleanup_target)
        except OSError:
            pass
        if not cleanup_target.exists() and not case_dir.exists():
            return True
        time.sleep(0.25)
    return not cleanup_target.exists() and not case_dir.exists()


def _probe_child(
    script_name: str,
    *,
    home: Path,
    output: Path,
    case_id: str,
    extra: list[str] | None = None,
    timeout: float,
) -> dict[str, Any]:
    command = [
        sys.executable,
        "-B",
        str(ROOT / "scripts" / script_name),
        "--traceusb-home",
        str(home),
        "--case-id",
        case_id,
        "--output",
        str(output),
    ]
    if extra:
        command.extend(extra)
    returncode, output_text = _run_command(command, timeout=timeout, home=home)
    try:
        payload = json.loads(output.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - evidence parser is fail closed
        raise GateFailure("probe_evidence_missing", f"{script_name}: {exc}; {output_text}")
    if returncode != 0 or payload.get("status") != "pass":
        raise GateFailure(
            "probe_failed",
            f"{script_name}: rc={returncode}, payload={json.dumps(payload, ensure_ascii=False)[:1000]}; {output_text}",
        )
    return payload


def _provider_script(*, batch: bool = False, long_command: bool = False) -> str:
    if batch:
        steps: list[dict[str, Any]] = [
            {
                "kind": "tool_batch",
                "calls": [
                    {"tool_name": "case_status_read", "call_id": "three-batch-1", "arguments": {}},
                    {"tool_name": "case_status_read", "call_id": "three-batch-2", "arguments": {}},
                ],
            },
            {"kind": "text", "text": "TRACEUSB_3B_BATCH_DONE"},
        ]
        marker = "TRACEUSB_3B_DEFAULT_REJECT"
    elif long_command:
        steps = [
            {
                "kind": "tool",
                "tool_name": "windows_command_execute",
                "call_id": "three-long-command",
                "arguments": {
                    "shell_type": "powershell",
                    "command_text": "Start-Sleep -Seconds 120; Write-Output 'TRACEUSB_3B_BACKEND_KILL_COMMAND'",
                },
            },
            {"kind": "text", "text": "TRACEUSB_3B_LONG_COMMAND_DONE"},
        ]
        marker = "TRACEUSB_3B_BACKEND_KILL"
    else:
        raise ValueError("provider script mode is required")
    return json.dumps(
        {
            "schema_version": PROBE_SCHEMA_VERSION,
            "required_request_text": marker,
            "steps": steps,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _serial_probe_contract(payload: dict[str, Any], *, name: str) -> bool:
    expected = {
        "runtime_kill": ("serial-runtime-call-1", "serial-runtime-call-2"),
        "backend_kill": ("serial-backend-call-1", "serial-backend-call-2"),
        "gateway_listener_crash": ("serial-listener-call-1", "serial-listener-call-2"),
        "mcp_listener_crash": ("serial-listener-call-1", "serial-listener-call-2"),
    }.get(name)
    if expected is None:
        return False
    return (
        payload.get("serial_policy") == "serial_read_batch_v1"
        and payload.get("provider_call_ids") == list(expected)
        and payload.get("call1_completed_before_kill", payload.get("call1_completed_before_fault")) is True
        and payload.get("call2_running_before_kill", payload.get("call2_running_before_fault")) is True
        and payload.get("call2_outcome_unknown_after_kill", payload.get("call2_outcome_unknown_after_fault", payload.get("call2_outcome_unknown_after_recovery"))) is True
        and payload.get("completed_prefix_before_kill", payload.get("completed_prefix_before_fault")) == [expected[0]]
        and payload.get("completed_prefix_after_kill", payload.get("completed_prefix_after_fault", payload.get("completed_prefix_after_recovery"))) == [expected[0]]
    )


def _http_json(url: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    body = None
    headers: dict[str, str] = {}
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=5) as response:
            return int(response.status), json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        return int(exc.code), json.loads(exc.read().decode("utf-8"))


def _wait_health(url: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            status, payload = _http_json(url)
            if status == 200 and isinstance(payload, dict):
                return
        except (OSError, URLError, ValueError):
            pass
        time.sleep(0.1)
    raise GateFailure("launcher_health_timeout", url)


def _wait_terminal(base_url: str, accepted: dict[str, Any], timeout: float) -> dict[str, Any]:
    run_id = str(accepted.get("run_id") or "")
    poll_url = str(accepted.get("poll_url") or "")
    if not run_id or poll_url != f"/api/agent/runs/{run_id}":
        raise GateFailure("launcher_run_identity_invalid")
    deadline = time.monotonic() + timeout
    latest: dict[str, Any] = {}
    while time.monotonic() < deadline:
        status, payload = _http_json(base_url + poll_url)
        if status != 200:
            raise GateFailure("launcher_poll_failed", str(status))
        latest = payload
        if payload.get("terminal") is True:
            return payload
        time.sleep(0.2)
    raise GateFailure("launcher_run_timeout", json.dumps(latest, ensure_ascii=False)[:1000])


def _package_files(home: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for item in home.rglob("*"):
        if not item.is_file():
            continue
        relative = item.relative_to(home).as_posix()
        if relative.startswith(MUTABLE_PACKAGE_PREFIXES) or relative in MUTABLE_PACKAGE_FILES:
            continue
        files[relative] = _sha256(item)
    return files


def _package_immutable_equal(home: Path, baseline: dict[str, str]) -> bool:
    current = _package_files(home)
    return current == baseline


def _terminate_owned_pid(pid: int) -> int:
    if os.name != "nt":
        raise GateFailure("windows_required")
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateProcess.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x0001 | 0x00100000 | 0x1000, False, pid)
    if not handle:
        raise GateFailure("backend_open_process_failed", str(ctypes.get_last_error()))
    try:
        if not kernel32.TerminateProcess(handle, 0x5A):
            raise GateFailure("backend_terminate_failed", str(ctypes.get_last_error()))
        if kernel32.WaitForSingleObject(handle, 20_000) != 0:
            raise GateFailure("backend_exit_wait_timeout")
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            raise GateFailure("backend_exit_code_unavailable")
        return int(exit_code.value)
    finally:
        kernel32.CloseHandle(handle)


def _stop_owned_launcher_tree(
    process: subprocess.Popen[Any],
    home: Path,
) -> bool:
    """Stop only the launcher tree created for this QA package."""

    root_pid = int(process.pid)
    try:
        snapshot = _process_snapshot()
    except Exception:
        snapshot = {}
    owned_ids = {root_pid} | _descendants(snapshot, root_pid)
    home_resolved = home.resolve()
    records = [snapshot[pid] for pid in owned_ids if pid in snapshot]
    safe_records: list[ProcessRecord] = []
    for record in records:
        try:
            record.executable.resolve().relative_to(home_resolved)
        except (ValueError, OSError):
            # The root may already have exited and have no snapshot record; an
            # unknown executable is never terminated by this helper.
            if record.pid != root_pid:
                continue
        safe_records.append(record)
    # Children first: this prevents a still-running backend from outliving the
    # bootloader and recreating a stale listener after the parent is gone.
    safe_records.sort(key=lambda item: len(_ancestor_chain(snapshot, item.pid)), reverse=True)
    for record in safe_records:
        if _is_pid_alive(record.pid):
            try:
                _terminate_owned_pid(record.pid)
            except GateFailure:
                # The process can exit between the probe's liveness check and
                # OpenProcess.  Re-check the owned set before treating that
                # race as a cleanup failure.
                if _is_pid_alive(record.pid):
                    return False
    if process.poll() is None:
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            return False
    return not any(_is_pid_alive(pid) for pid in owned_ids)


def _ancestor_chain(snapshot: dict[int, ProcessRecord], pid: int) -> list[int]:
    chain: list[int] = []
    current = pid
    seen: set[int] = set()
    while current and current not in seen:
        seen.add(current)
        chain.append(current)
        record = snapshot.get(current)
        if record is None:
            break
        current = record.parent_pid
    return chain


def _qa_processes_alive(home: Path) -> bool:
    try:
        snapshot = _process_snapshot()
    except Exception:
        return True
    root = home.resolve()
    for record in snapshot.values():
        try:
            record.executable.resolve().relative_to(root)
        except (ValueError, OSError):
            continue
        if _is_pid_alive(record.pid):
            return True
    return False


def _stop_and_verify_launcher_tree(process: subprocess.Popen[Any], home: Path) -> bool:
    stopped = _stop_owned_launcher_tree(process, home)
    if stopped:
        return True
    # Process exit and WMI snapshot publication are racy on Windows.  The
    # independent ownership/port Oracle is authoritative for cleanup.
    return not _qa_processes_alive(home) and _port_closed(8765)


def _launcher_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("MiniMax_API_KEY", None)
    env.pop("DASHSCOPE_API_KEY", None)
    env["TRACEUSB_NO_BROWSER"] = "1"
    env.pop("TRACEUSB_AGENT_BACKEND", None)
    return env


def _run_clean_launcher_gate(
    *,
    package: Path,
    output_dir: Path,
    component_commit: str,
    candidate_mode: bool = False,
) -> dict[str, Any]:
    if os.name != "nt":
        return {"status": "skipped", "windows_required": True}
    launcher = package / "TraceUSB.exe"
    if not launcher.is_file():
        raise GateFailure("launcher_missing", str(launcher))
    baseline_files = _package_files(package)
    if not baseline_files:
        raise GateFailure("package_baseline_empty")
    qa = output_dir / "qa-home"
    if qa.exists():
        shutil.rmtree(qa)
    shutil.copytree(package, qa)
    qa_launcher = qa / "TraceUSB.exe"
    qa_logs = qa / "logs" / "architecture_spikes"
    qa_logs.mkdir(parents=True, exist_ok=True)
    health_url = "http://127.0.0.1:8765/api/health"
    case_ids: list[str] = []
    launcher_process: subprocess.Popen[bytes] | None = None
    observed_ports: set[int] = {8765}
    backend_pid: int | None = None
    backend_exit_code: int | None = None
    run_id: str | None = None
    run_case_id: str | None = None
    recovery_status = "not_started"
    try:
        if not _port_closed(8765):
            raise GateFailure("launcher_port_preoccupied", "127.0.0.1:8765")
        # Session A: actual launcher, no compatibility/fault/lease option.  In
        # candidate mode the reviewed product composition default must complete
        # the two-read frame; the legacy mode keeps the explicit REJECT oracle.
        default_case = _case_id("LAUNCHER-CANDIDATE" if candidate_mode else "LAUNCHER-REJECT")
        case_ids.append(default_case)
        script_path = qa_logs / (
            "3b-default-enabled.provider.json"
            if candidate_mode
            else "3b-default-reject.provider.json"
        )
        script_path.write_text(_provider_script(batch=True), encoding="utf-8")
        runtime = RuntimePaths.from_home(qa)
        launcher_process = subprocess.Popen(
            [str(qa_launcher), "--traceusb-test-codex-provider-script", str(script_path)],
            cwd=qa,
            env=_launcher_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _wait_health(health_url, 30)
        case_status, case_payload = _http_json(
            "http://127.0.0.1:8765/api/cases",
            method="POST",
            payload={
                "case_id": default_case,
                 "name": "3B Launcher Default Candidate" if candidate_mode else "3B Launcher Default Reject",
                "customer_name": "TraceUSB Synthetic Lab",
            },
        )
        if case_status != 200:
            raise GateFailure("launcher_default_case_create_failed", json.dumps(case_payload, ensure_ascii=False)[:1000])
        default_db = qa / "cases" / default_case / "case.db"
        if not default_db.is_file():
            raise GateFailure(
                "launcher_default_case_path_mismatch",
                json.dumps({"expected": str(default_db), "api": case_payload}, ensure_ascii=False)[:1500],
            )
        status, accepted = _http_json(
            "http://127.0.0.1:8765/api/agent/runs",
            method="POST",
            payload={
                "case_id": default_case,
                "message": "TRACEUSB_3B_DEFAULT_REJECT: run the two read-only tools in the supplied provider batch.",
            },
        )
        if status != 202:
            raise GateFailure(
                "launcher_default_candidate_not_accepted"
                if candidate_mode
                else "launcher_default_reject_not_accepted",
                f"status={status}, payload={json.dumps(accepted, ensure_ascii=False)[:1500]}",
            )
        terminal = _wait_terminal("http://127.0.0.1:8765", accepted, 90)
        durable_default = SQLiteRuntimeProjectionStore(runtime).get_run(
            default_case, str(accepted["run_id"])
        )
        result = terminal.get("result") if isinstance(terminal, dict) else None
        tool_calls = list(durable_default.tool_calls)
        if candidate_mode:
            if terminal.get("status") != "completed" or durable_default.run.status is not RunStatus.COMPLETED:
                raise GateFailure("launcher_default_enabled_not_completed")
            if [item.status.value for item in tool_calls] != ["completed", "completed"]:
                raise GateFailure("launcher_default_enabled_tool_calls_invalid")
            if not durable_default.run.terminal_artifact_rel_path or not durable_default.run.terminal_audit_id:
                raise GateFailure("launcher_default_enabled_terminal_artifact_missing")
            default_result = {
                "status": "pass",
                "run_status": terminal.get("status"),
                "tool_call_count": len(tool_calls),
                "terminal_artifact_absent": False,
                "terminal_artifact_present": True,
                "compatibility_enabled": True,
                "default_policy": CANDIDATE_POLICY,
            }
        else:
            if terminal.get("status") == "completed" or durable_default.run.status is not RunStatus.INTERRUPTED:
                raise GateFailure("launcher_default_reject_completed")
            if len(tool_calls) > 1:
                raise GateFailure("launcher_default_reject_prefix_invalid")
            if durable_default.run.terminal_artifact_rel_path or durable_default.run.terminal_artifact_sha256:
                raise GateFailure("launcher_default_reject_terminal_artifact")
            default_result = {
                "status": "pass",
                "run_status": terminal.get("status"),
                "tool_call_count": len(tool_calls),
                "terminal_artifact_absent": True,
                "compatibility_enabled": False,
                "default_policy": DEFAULT_POLICY,
            }

        # Stop the first launcher before the kill/recovery session.  This is a
        # probe-owned process and not a global taskkill operation.
        if not _stop_and_verify_launcher_tree(launcher_process, qa):
            raise GateFailure("launcher_default_cleanup_failed")
        launcher_process = None
        time.sleep(0.5)
        if not _port_closed(8765):
            raise GateFailure("launcher_default_cleanup_failed")
        script_path.unlink(missing_ok=True)
        _owned_case_cleanup(qa, [default_case])

        # Session B: actual launcher, a long synthetic command provides a
        # durable RUNNING cut-point before we kill the exact backend PID.
        run_case_id = _case_id("LAUNCHER-KILL")
        case_ids.append(run_case_id)
        long_script = qa_logs / "3b-backend-kill.provider.json"
        long_script.write_text(_provider_script(long_command=True), encoding="utf-8")
        launcher_started = _utc_now()
        launcher_process = subprocess.Popen(
            [str(qa_launcher), "--traceusb-test-codex-provider-script", str(long_script)],
            cwd=qa,
            env=_launcher_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _wait_health(health_url, 30)
        case_status, case_payload = _http_json(
            "http://127.0.0.1:8765/api/cases",
            method="POST",
            payload={
                "case_id": run_case_id,
                "name": "3B Launcher Backend Kill",
                "customer_name": "TraceUSB Synthetic Lab",
            },
        )
        if case_status != 200:
            raise GateFailure("launcher_kill_case_create_failed", json.dumps(case_payload, ensure_ascii=False)[:1000])
        kill_db = qa / "cases" / run_case_id / "case.db"
        if not kill_db.is_file():
            raise GateFailure(
                "launcher_kill_case_path_mismatch",
                json.dumps({"expected": str(kill_db), "api": case_payload}, ensure_ascii=False)[:1500],
            )
        status, accepted = _http_json(
            "http://127.0.0.1:8765/api/agent/runs",
            method="POST",
            payload={
                "case_id": run_case_id,
                "message": "TRACEUSB_3B_BACKEND_KILL: execute the supplied long command once and wait.",
            },
        )
        if status != 202:
            raise GateFailure("launcher_kill_run_not_accepted", str(status))
        run_id = str(accepted.get("run_id") or "")
        if not run_id:
            raise GateFailure("launcher_kill_run_id_missing")
        store = SQLiteRuntimeProjectionStore(runtime)
        deadline = time.monotonic() + 30
        current: Any = None
        while time.monotonic() < deadline:
            current = store.get_run(run_case_id, run_id).run
            if current.status is RunStatus.RUNNING and current.owner_instance_id:
                break
            time.sleep(0.15)
        if current is None or current.status is not RunStatus.RUNNING:
            observed = store.get_run(run_case_id, run_id)
            raise GateFailure(
                "launcher_kill_run_not_running",
                json.dumps(
                    {
                        "status": current.status.value if current is not None else None,
                        "owner_instance_id": current.owner_instance_id if current is not None else None,
                        "steps": [
                            {
                                "sequence": step.sequence,
                                "status": step.status.value,
                                "runtime_call_id": step.runtime_call_id,
                            }
                            for step in observed.steps
                        ],
                        "tool_calls": [
                            {
                                "tool_name": call.tool_name,
                                "status": call.status.value,
                                "runtime_call_id": call.runtime_call_id,
                                "error_code": call.error_code,
                            }
                            for call in observed.tool_calls
                        ],
                        "terminal_artifact_rel_path": current.terminal_artifact_rel_path
                        if current is not None
                        else None,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            )
        stable_deadline = time.monotonic() + 45.0
        stable: dict[str, Any] | None = None
        while time.monotonic() < stable_deadline:
            current = store.get_run(run_case_id, run_id).run
            snapshot = _process_snapshot()
            launcher_records = {launcher_process.pid} | _descendants(snapshot, launcher_process.pid)
            backend_candidates = [
                record
                for record in snapshot.values()
                if record.pid in launcher_records
                and record.executable.resolve().name.lower() == "python.exe"
                and "uvicorn" in record.command_line.lower()
                and "app.main:app" in record.command_line.lower()
            ]
            runtime_candidates = [
                record
                for record in snapshot.values()
                if record.pid in launcher_records
                and record.executable.resolve().name.lower() == "traceusb-agent-runtime.exe"
            ]
            command_candidates = [
                record
                for record in snapshot.values()
                if record.pid in launcher_records
                and record.executable.resolve().name.lower() == "powershell.exe"
                and "TRACEUSB_3B_BACKEND_KILL_COMMAND" in record.command_line
            ]
            state_root = agent_runtime_state_root(runtime, run_case_id, run_id)
            config_text = (state_root / "config.toml").read_text(encoding="utf-8") if (state_root / "config.toml").is_file() else ""
            configured_ports = {
                int(value)
                for value in re.findall(r"127\.0\.0\.1:(\d+)", config_text)
                if 1 <= int(value) <= 65535
            }
            candidate_ports = {8765, *configured_ports}
            if (
                current.status is RunStatus.RUNNING
                and current.owner_instance_id
                and any(call.status.value == "running" and call.tool_name == "windows_command_execute" for call in store.get_run(run_case_id, run_id).tool_calls)
                and len(backend_candidates) == 1
                and len(runtime_candidates) == 1
                and len(command_candidates) >= 1
                and len(candidate_ports) >= 3
                and all(_port_accepting(port) for port in candidate_ports)
                and all(_is_pid_alive(record.pid) for record in (*backend_candidates, *runtime_candidates, *command_candidates))
            ):
                stable = {
                    "current": current,
                    "snapshot": snapshot,
                    "launcher_records": launcher_records,
                    "backend": backend_candidates[0],
                    "runtime": runtime_candidates[0],
                    "command": command_candidates[0],
                    "ports": sorted(candidate_ports),
                }
                break
            time.sleep(0.15)
        if stable is None:
            raise GateFailure("launcher_kill_stable_cutpoint_missing")
        # The stability loop snapshot is only a cut-point witness.  Refresh the
        # durable Run immediately before publishing the kill claim so the ready
        # file carries the latest owner generation/lease, not a heartbeat that
        # may already have been renewed while querying OS identities.
        current = SQLiteRuntimeProjectionStore(runtime).get_run(run_case_id, run_id).run
        if current.status is not RunStatus.RUNNING or not current.owner_instance_id:
            raise GateFailure("launcher_kill_run_lost_before_kill", current.status.value)
        if current.lease_expires_at is None:
            raise GateFailure("launcher_kill_lease_missing_before_kill")
        snapshot = stable["snapshot"]
        launcher_records = stable["launcher_records"]
        backend = stable["backend"]
        runtime_record = stable["runtime"]
        command_record = stable["command"]
        observed_ports.update(stable["ports"])
        backend_pid = backend.pid
        live_backend = query_live_process_identity(backend.pid)
        live_runtime = query_live_process_identity(runtime_record.pid)
        live_command = query_live_process_identity(command_record.pid)
        pre_kill_processes = [
            {
                "pid": item.pid,
                "parent_pid": item.parent_pid,
                "executable": str(item.executable.resolve()),
                "created_at": item.created_at.isoformat(),
            }
            for item in (backend, runtime_record, command_record)
        ]
        pre_kill_live_identities = [
            {
                "pid": item.pid,
                "parent_pid": item.parent_pid,
                "executable": str(item.executable),
                "created_at": item.process_created_at.isoformat(),
            }
            for item in (live_backend, live_runtime, live_command)
        ]
        ready_path = qa / "logs" / "architecture_spikes" / "3b-backend.ready.json"
        prefix = [
            step.runtime_call_id
            for step in sorted(store.get_run(run_case_id, run_id).steps, key=lambda item: item.sequence)
            if step.status.value == "completed" and step.runtime_call_id
        ]
        ready_payload = {
            "case_id": run_case_id,
            "run_id": run_id,
            "pid": backend.pid,
            "parent_pid": live_backend.parent_pid,
            "executable": str(live_backend.executable),
            "process_created_at": live_backend.process_created_at.isoformat(),
            "probe_started_at": launcher_started.isoformat(),
            "gateway_port": 8765,
            "mcp_port": next((port for port in sorted(observed_ports) if port != 8765), 8766),
            "owner_generation": current.owner_generation,
            "lease_expires_at": current.lease_expires_at.isoformat() if current.lease_expires_at else (_utc_now() + timedelta(seconds=60)).isoformat(),
            "completed_prefix": prefix,
        }
        write_ready_file(ready_path, ready_payload)
        identity = read_ready_file(
            ready_path,
            expected_case_id=run_case_id,
            expected_run_id=run_id,
            max_age_seconds=120,
        )
        assert_owned_process(
            identity,
            expected_executable=backend.executable,
            expected_parent_pid=backend.parent_pid,
            fixture_started_at=launcher_started,
        )
        with open_owned_process(
            identity,
            expected_executable=live_backend.executable,
            expected_parent_pid=live_backend.parent_pid,
            fixture_started_at=launcher_started,
        ) as owned_backend:
            terminate_owned_process(owned_backend)
            backend_exit_code = wait_owned_process(owned_backend, timeout_seconds=20.0)
        if backend_exit_code == 0:
            raise GateFailure("launcher_backend_exit_code_zero")
        kill_deadline = time.monotonic() + 20
        while time.monotonic() < kill_deadline and (_is_pid_alive(identity.pid) or _is_pid_alive(launcher_process.pid)):
            if launcher_process.poll() is not None:
                break
            time.sleep(0.2)
        launcher_survived_after_backend_kill = launcher_process.poll() is None
        if not _stop_and_verify_launcher_tree(launcher_process, qa):
            raise GateFailure("launcher_backend_tree_cleanup_failed")
        launcher_process = None
        post_snapshot = _process_snapshot()
        residual_owned = [
            record.pid
            for record in post_snapshot.values()
            if record.pid in launcher_records and _is_pid_alive(record.pid)
        ]
        if residual_owned:
            raise GateFailure("launcher_process_tree_residual", str(residual_owned))
        if not all(_port_closed(port) for port in observed_ports):
            raise GateFailure("launcher_listener_port_residual", str(sorted(observed_ports)))
        post_processes = [
            {
                "pid": record.pid,
                "parent_pid": record.parent_pid,
                "executable": str(record.executable.resolve()),
                "alive": _is_pid_alive(record.pid),
            }
            for record in post_snapshot.values()
            if record.pid in launcher_records
        ]
        ready_path.unlink(missing_ok=True)

        # Session C: use a *post-kill* durable snapshot.  The backend heartbeat
        # can renew the lease between the stable cut-point and the OS kill; the
        # pre-kill ``current`` value is therefore not a valid wait target.
        # Waiting on the stale value was the reason the old aggregator could
        # restart too early and observe ``running`` instead of startup recovery.
        post_kill_run = SQLiteRuntimeProjectionStore(runtime).get_run(run_case_id, run_id).run
        if post_kill_run.status is not RunStatus.RUNNING:
            raise GateFailure(
                "launcher_post_kill_run_state_invalid",
                f"status={post_kill_run.status.value}",
            )
        if not post_kill_run.owner_instance_id:
            raise GateFailure("launcher_post_kill_owner_missing")
        expiry = post_kill_run.lease_expires_at
        if expiry is None:
            raise GateFailure("launcher_lease_expiry_missing")
        wait_started_at = _utc_now()
        wait_seconds = max(0.0, (expiry - wait_started_at).total_seconds() + 2.0)
        if wait_seconds > 330:
            raise GateFailure("launcher_production_lease_unbounded", str(wait_seconds))
        # The expiry itself, rather than a fixed sleep, is the recovery gate.
        # A small post-expiry cushion avoids clock/SQLite timestamp rounding
        # races while keeping the observed wait bounded by the production lease.
        while _utc_now() < expiry:
            time.sleep(min(1.0, max(0.05, (expiry - _utc_now()).total_seconds())))
        time.sleep(2.0)
        launcher_process = subprocess.Popen(
            [str(qa_launcher)],
            cwd=qa,
            env=_launcher_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _wait_health(health_url, 30)
        recovery_deadline = time.monotonic() + 10.0
        recovered = SQLiteRuntimeProjectionStore(runtime).get_run(run_case_id, run_id).run
        while recovered.status is not RunStatus.INTERRUPTED and time.monotonic() < recovery_deadline:
            time.sleep(0.25)
            recovered = SQLiteRuntimeProjectionStore(runtime).get_run(run_case_id, run_id).run
        recovery_status = recovered.status.value
        if recovered.status is not RunStatus.INTERRUPTED:
            raise GateFailure(
                "launcher_startup_recovery_invalid",
                json.dumps(
                    {
                        "status": recovered.status.value,
                        "owner_instance_id": recovered.owner_instance_id,
                        "lease_expires_at": recovered.lease_expires_at.isoformat()
                        if recovered.lease_expires_at
                        else None,
                        "now": _utc_now().isoformat(),
                        "wait_started_at": wait_started_at.isoformat(),
                        "wait_target": expiry.isoformat(),
                        "launcher_pid": launcher_process.pid,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            )
        if recovered.owner_instance_id or recovered.terminal_artifact_rel_path:
            raise GateFailure("launcher_startup_recovery_artifact_or_owner")
        if not _stop_and_verify_launcher_tree(launcher_process, qa):
            raise GateFailure("launcher_recovery_cleanup_failed")
        launcher_process = None
        if not _port_closed(8765):
            raise GateFailure("launcher_recovery_cleanup_failed")
        long_script.unlink(missing_ok=True)
        case_cleanup = _owned_case_cleanup(qa, case_ids)
        if not case_cleanup:
            raise GateFailure("launcher_case_cleanup_failed")
        if not _package_immutable_equal(qa, baseline_files):
            raise GateFailure("launcher_package_mutated")
        shutil.rmtree(qa)
        if qa.exists():
            raise GateFailure("launcher_qa_cleanup_failed")
        return {
            "status": "pass",
            "package_root": str(package.resolve()),
            "package_baseline_file_count": len(baseline_files),
            "default_reject": None if candidate_mode else default_result,
            "default_enabled": default_result if candidate_mode else None,
            "backend_process_killed": True,
            "backend_exit_code_nonzero": backend_exit_code is not None and backend_exit_code != 0,
            "stable_serial_command_cutpoint": True,
            "pre_kill_processes": pre_kill_processes,
            "pre_kill_live_identities": pre_kill_live_identities,
            "pre_kill_ports": sorted(observed_ports),
            "post_kill_processes": post_processes,
            "post_kill_ports_closed": True,
            "runtime_pid_observed": runtime_record.pid,
            "command_child_pid_observed": command_record.pid,
            "process_tree_cleaned": True,
            "ports_cleaned": True,
            "production_lease_expiry_wait_seconds": round(wait_seconds, 3),
            "production_lease_wait_started_at": wait_started_at.isoformat(),
            "production_lease_expiry_after_kill": expiry.isoformat(),
            "production_lease_expired_before_restart": _utc_now() >= expiry,
            "startup_recovery_status": recovery_status,
            "terminal_artifact_absent": True,
            "package_immutable_baseline_equal": True,
            "case_cleanup": True,
            "compatibility_enabled": candidate_mode,
            "component_commit": component_commit,
        }
    finally:
        if launcher_process is not None:
            try:
                _stop_owned_launcher_tree(launcher_process, qa)
            except Exception:
                pass
        for case_id in case_ids:
            _owned_case_cleanup(qa, [case_id])
        if qa.exists():
            try:
                shutil.rmtree(qa)
            except OSError:
                pass


def _build_clean_package(output_dir: Path, component_source: Path) -> tuple[Path, str]:
    package = ROOT / "dist" / "TraceUSB-3b-process-kill-clean-launcher-v1"
    if package.exists():
        shutil.rmtree(package)
    command = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(ROOT / "scripts" / "build_portable.ps1"),
        "-OutputDir",
        str(package.relative_to(ROOT)),
        "-Clean",
        "-RuntimePythonSource",
        str(ROOT / "build" / "embedded-python-runtime" / "python"),
        "-RequireEmbeddedRuntime",
        "-AgentRuntimeSource",
        str(component_source),
        "-RequireAgentRuntime",
    ]
    returncode, output_text = _run_command(command, timeout=900, home=ROOT)
    if returncode != 0:
        raise GateFailure("clean_package_build_failed", output_text)
    if not (package / "TraceUSB.exe").is_file():
        raise GateFailure("clean_package_launcher_missing")
    return package, output_text


def run_gate(
    *,
    output: Path,
    package_override: Path | None = None,
    candidate_mode: bool = False,
) -> dict[str, Any]:
    if os.name != "nt":
        payload = {
            "schema_version": CANDIDATE_SCHEMA_VERSION if candidate_mode else SCHEMA_VERSION,
            "status": "skipped",
            "synthetic_input_only": True,
            "windows_required": True,
            "compatibility_enabled": candidate_mode,
            "default_policy": CANDIDATE_POLICY if candidate_mode else DEFAULT_POLICY,
        }
        _atomic_json(output, payload)
        return payload
    timestamp = _utc_now().strftime("%Y%m%dT%H%M%SZ")
    work = ROOT / "build" / "agent-runtime" / f"3b-process-kill-clean-launcher-{timestamp}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    source_home, commit = _prepare_probe_home(work / "source-home")
    verification = work / "source-component-verify.json"
    verify_rc, verify_output = _run_command(
        [
            sys.executable,
            "-B",
            str(ROOT / "scripts" / "verify_agent_runtime_component.py"),
            "--home",
            str(source_home),
            "--strict-package-scan",
            "--secret-env",
            "MiniMax_API_KEY",
            "--secret-env",
            "OPENAI_API_KEY",
        ],
        timeout=60,
        home=source_home,
    )
    if verify_rc != 0:
        raise GateFailure("source_component_verification_failed", verify_output)
    source_results: dict[str, Any] = {}
    source_cases: list[str] = []
    for name, script_name, extra in (
        ("runtime_kill", "probe_pinned_runtime_kill.py", []),
        ("backend_kill", "probe_backend_process_crash.py", []),
        ("gateway_listener_crash", "probe_gateway_listener_crash.py", ["--listener", "gateway"]),
        ("mcp_listener_crash", "probe_gateway_listener_crash.py", ["--listener", "mcp"]),
    ):
        case_id = _case_id(name.upper())
        source_cases.append(case_id)
        evidence_path = work / f"{name}.json"
        source_results[name] = _probe_child(
            script_name,
            home=source_home,
            output=evidence_path,
            case_id=case_id,
            extra=extra,
            timeout=180 if name != "backend_kill" else 120,
        )
        if not _serial_probe_contract(source_results[name], name=name):
            raise GateFailure("serial_probe_contract_missing", name)
        if not _owned_case_cleanup(source_home, [case_id]):
            raise GateFailure("source_case_cleanup_failed", case_id)
    source_cleanup = _owned_case_cleanup(source_home, source_cases)
    if not source_cleanup:
        raise GateFailure("source_case_cleanup_failed")

    if package_override is None:
        package, build_output = _build_clean_package(
            work, ROOT / "build" / "agent-runtime" / commit
        )
    else:
        package = package_override.resolve()
        build_output = "package_override"
        if not package.is_dir():
            raise GateFailure("package_override_missing", str(package))
    clean_launcher = _run_clean_launcher_gate(
        package=package,
        output_dir=work,
        component_commit=commit,
        candidate_mode=candidate_mode,
    )
    expected_keys = REQUIRED_CANDIDATE_EVIDENCE_KEYS if candidate_mode else REQUIRED_EVIDENCE_KEYS
    required = {
        **{name: source_results[name].get("status") == "pass" for name in REQUIRED_RUNTIME_PROBES},
        "source_case_cleanup": source_cleanup,
        "clean_launcher": clean_launcher.get("status") == "pass",
        (
            "default_enabled"
            if candidate_mode
            else "default_reject"
        ): (
            clean_launcher.get("default_enabled", {}).get("default_policy") == CANDIDATE_POLICY
            if candidate_mode
            else clean_launcher.get("default_reject", {}).get("default_policy") == DEFAULT_POLICY
        ),
        "backend_process_killed": clean_launcher.get("backend_process_killed") is True,
        "startup_recovery": clean_launcher.get("startup_recovery_status") == RunStatus.INTERRUPTED.value,
        "terminal_artifact_absent": clean_launcher.get("terminal_artifact_absent") is True,
        "package_immutable_baseline_equal": clean_launcher.get("package_immutable_baseline_equal") is True,
        "case_cleanup": clean_launcher.get("case_cleanup") is True,
        "serial_cutpoint_matrix": all(
            _serial_probe_contract(source_results[name], name=name)
            for name in REQUIRED_RUNTIME_PROBES
        ),
    }
    if tuple(required) != expected_keys:
        raise GateFailure(
            "required_evidence_schema_invalid",
            f"expected={expected_keys!r}, actual={tuple(required)!r}",
        )
    results = {
        "schema_version": CANDIDATE_SCHEMA_VERSION if candidate_mode else SCHEMA_VERSION,
        "status": "pass" if all(required.values()) else "failed",
        "observed_at": _utc_now().isoformat(),
        "synthetic_input_only": True,
        "compatibility_enabled": candidate_mode,
        "default_policy": CANDIDATE_POLICY if candidate_mode else DEFAULT_POLICY,
        "runtime_component_commit": commit,
        "source_component_verification": {"status": "pass", "stdout_tail": verify_output[-1000:]},
        "source_failure_matrix": source_results,
        "clean_launcher": clean_launcher,
        "required": required,
        "required_count": len(required),
        "required_true_count": sum(1 for value in required.values() if value),
        "build_output_tail": _redact(build_output, ROOT)[-2000:],
        "evidence_sha256_excludes_api_keys": True,
    }
    _atomic_json(output, results)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="TraceUSB 3B process-kill/clean-launcher Gate")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build" / "agent-runtime" / "serial-read-batch-process-kill-clean-launcher-v1.json",
    )
    parser.add_argument("--package", type=Path, help="Reuse an already-built local package for probe debugging.")
    parser.add_argument(
        "--mode",
        choices=("legacy-reject", "compatibility-candidate"),
        default="legacy-reject",
    )
    args = parser.parse_args()
    try:
        candidate_mode = args.mode == "compatibility-candidate"
        result = run_gate(
            output=args.output,
            package_override=args.package,
            candidate_mode=candidate_mode,
        )
    except Exception as exc:  # noqa: BLE001 - top-level Gate is fail closed
        failure = {
            "schema_version": CANDIDATE_SCHEMA_VERSION if args.mode == "compatibility-candidate" else SCHEMA_VERSION,
            "status": "failed",
            "observed_at": _utc_now().isoformat(),
            "synthetic_input_only": True,
            "compatibility_enabled": args.mode == "compatibility-candidate",
            "default_policy": CANDIDATE_POLICY if args.mode == "compatibility-candidate" else DEFAULT_POLICY,
            "failure_code": exc.code if isinstance(exc, GateFailure) else "aggregator_exception",
            "failure_detail": _redact(str(exc), ROOT),
        }
        _atomic_json(args.output, failure)
        print(f"serial_read_batch_3b_status=failed")
        print(f"serial_read_batch_3b_failure_code={failure['failure_code']}")
        print(f"serial_read_batch_3b_output={args.output.resolve()}")
        return 1
    _atomic_json(args.output, result)
    print(f"serial_read_batch_3b_status={result['status']}")
    print(f"serial_read_batch_3b_output={args.output.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
