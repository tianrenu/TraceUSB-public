from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Mapping, Sequence


HOST = "127.0.0.1"
PORT = "8765"
ROOT_URL = f"http://{HOST}:{PORT}/"
HEALTH_URL = f"http://{HOST}:{PORT}/api/health"
PORTABLE_PYTHON_CANDIDATES = (
    Path("runtime/python/python.exe"),
    Path("runtime/python/Scripts/python.exe"),
    Path("python/python.exe"),
    Path(".venv/Scripts/python.exe"),
)
BACKEND_HOST_ENV_ALLOWLIST = frozenset(
    {
        "ALLUSERSPROFILE",
        "APPDATA",
        "COMMONPROGRAMFILES",
        "COMMONPROGRAMFILES(X86)",
        "COMMONPROGRAMW6432",
        "COMPUTERNAME",
        "COMSPEC",
        "HOMEDRIVE",
        "HOMEPATH",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "LANG",
        "LC_ALL",
        "LOCALAPPDATA",
        "LOGONSERVER",
        "MINIMAX_API_KEY",
        "NO_PROXY",
        "NUMBER_OF_PROCESSORS",
        "OS",
        "PATH",
        "PATHEXT",
        "PROCESSOR_ARCHITECTURE",
        "PROCESSOR_IDENTIFIER",
        "PROCESSOR_LEVEL",
        "PROCESSOR_REVISION",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "PYTHONIOENCODING",
        "PYTHONUTF8",
        "REQUESTS_CA_BUNDLE",
        "SSL_CERT_FILE",
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TRACEUSB_AGENT_BACKEND",
        "TRACEUSB_ACTION_POLICY_PROFILE",
        "USERDOMAIN",
        "USERNAME",
        "USERPROFILE",
        "WINDIR",
    }
)
TEST_ONLY_BACKEND_ENV_ALLOWLIST = frozenset(
    {
        "TRACEUSB_FAKE_MINIMAX_RESPONSES",
        "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT",
    }
)
TEST_CODEX_PROVIDER_SCRIPT_ARGUMENT = "--traceusb-test-codex-provider-script"
MAX_TEST_CODEX_PROVIDER_SCRIPT_BYTES = 64 * 1024


class _WindowsJobObject:
    """Kill the backend and its descendants when the launcher releases the handle."""

    def __init__(self, pid: int):
        from ctypes import wintypes

        class IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class BasicLimitInformation(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class ExtendedLimitInformation(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimitInformation),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.AssignProcessToJobObject.argtypes = [
            wintypes.HANDLE,
            wintypes.HANDLE,
        ]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._kernel32 = kernel32
        self._handle = handle
        try:
            information = ExtendedLimitInformation()
            information.BasicLimitInformation.LimitFlags = 0x00002000
            if not kernel32.SetInformationJobObject(
                handle, 9, ctypes.byref(information), ctypes.sizeof(information)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            process_handle = kernel32.OpenProcess(0x0101, False, pid)
            if not process_handle:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                if not kernel32.AssignProcessToJobObject(handle, process_handle):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                kernel32.CloseHandle(process_handle)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        handle = getattr(self, "_handle", None)
        if handle:
            self._kernel32.CloseHandle(handle)
            self._handle = None


def resolve_traceusb_home(anchor: Path | None = None) -> Path:
    """Resolve TraceUSB root from the launcher script or executable location."""
    if anchor is None:
        if getattr(sys, "frozen", False):
            anchor_path = Path(sys.executable)
        else:
            anchor_path = Path(__file__)
    else:
        anchor_path = Path(anchor)

    resolved_anchor = anchor_path.resolve()
    launcher_location = (
        resolved_anchor.parent
        if resolved_anchor.suffix or resolved_anchor.name.lower() == "traceusb.exe"
        else resolved_anchor
    )

    if launcher_location.name.lower() == "launcher":
        return launcher_location.parent.resolve()
    return launcher_location.resolve()


def build_backend_env(
    traceusb_home: Path,
    *,
    host_environment: Mapping[str, str] | None = None,
    test_only_environment: Mapping[str, str] | None = None,
) -> dict[str, str]:
    source = os.environ if host_environment is None else host_environment
    env = {
        key: value
        for key, value in source.items()
        if key.upper() in BACKEND_HOST_ENV_ALLOWLIST and type(value) is str
    }
    env["TRACEUSB_HOME"] = str(traceusb_home.resolve())
    env["CODEX_EXEC_SERVER_URL"] = "none"
    if test_only_environment:
        unsupported = {
            key
            for key in test_only_environment
            if key not in TEST_ONLY_BACKEND_ENV_ALLOWLIST
        }
        if unsupported:
            raise ValueError(
                "Unsupported test-only backend environment keys: "
                + ", ".join(sorted(unsupported))
            )
        env.update(
            {
                key: value
                for key, value in test_only_environment.items()
                if type(value) is str
            }
        )
    return env


def _create_backend_process_tree_supervisor(
    process: subprocess.Popen,
) -> _WindowsJobObject | None:
    if os.name != "nt":
        return None
    pid = getattr(process, "pid", None)
    if type(pid) is not int or pid <= 0:
        return None
    return _WindowsJobObject(pid)


def _release_backend_process_tree_supervisor(process: subprocess.Popen) -> bool:
    supervisor = getattr(process, "_traceusb_process_tree_supervisor", None)
    if supervisor is None:
        return False
    try:
        supervisor.close()
    finally:
        setattr(process, "_traceusb_process_tree_supervisor", None)
    return True


def resolve_python_executable(
    traceusb_home: Path,
    environ: Mapping[str, str] | None = None,
) -> Path:
    env = os.environ if environ is None else environ
    configured_python = env.get("TRACEUSB_PYTHON")
    if configured_python:
        configured_python_path = Path(configured_python).resolve()
        if not configured_python_path.is_file():
            raise FileNotFoundError(
                f"TRACEUSB_PYTHON points to a missing Python executable: {configured_python_path}"
            )
        return configured_python_path

    if not getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()

    home = traceusb_home.resolve()
    for candidate in PORTABLE_PYTHON_CANDIDATES:
        candidate_path = home / candidate
        if candidate_path.exists():
            return candidate_path.resolve()

    candidate_list = ", ".join(str(path) for path in PORTABLE_PYTHON_CANDIDATES)
    raise FileNotFoundError(
        "Frozen TraceUSB launcher needs bundled Python or TRACEUSB_PYTHON. "
        f"Checked under TRACEUSB_HOME={home}: {candidate_list}"
    )


def backend_command(
    python_executable: Path | None = None,
    traceusb_home: Path | None = None,
) -> list[str]:
    if python_executable is None:
        home = resolve_traceusb_home() if traceusb_home is None else traceusb_home
        python_executable = resolve_python_executable(home)

    return [
        str(Path(python_executable).resolve()),
        "-B",
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        HOST,
        "--port",
        PORT,
    ]


def is_admin() -> bool:
    if os.name != "nt":
        return False

    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def wait_for_backend_ready(
    process: subprocess.Popen,
    health_url: str = HEALTH_URL,
    timeout_seconds: float = 10.0,
    interval_seconds: float = 0.2,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    last_error: Exception | None = None

    while time.monotonic() <= deadline:
        return_code = process.poll()
        if return_code is not None:
            raise RuntimeError(
                f"FastAPI backend exited before becoming ready, exit_code={return_code}"
            )

        try:
            with urllib.request.urlopen(health_url, timeout=interval_seconds) as response:
                status = getattr(response, "status", None)
                if status is None:
                    status = response.getcode()
                if 200 <= int(status) < 300:
                    return
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc

        time.sleep(interval_seconds)

    detail = f": {last_error}" if last_error else ""
    raise TimeoutError(f"FastAPI backend was not ready at {health_url}{detail}")


def terminate_backend_process(
    process: subprocess.Popen,
    *,
    wait_timeout_seconds: float = 5.0,
) -> None:
    tree_terminated = False
    try:
        tree_terminated = _release_backend_process_tree_supervisor(process)
    except Exception:
        tree_terminated = False

    if not tree_terminated:
        try:
            process.terminate()
        except Exception:
            pass

    try:
        process.wait(timeout=wait_timeout_seconds)
        return
    except subprocess.TimeoutExpired:
        pass
    except Exception:
        return

    try:
        process.kill()
    except Exception:
        pass

    try:
        process.wait(timeout=wait_timeout_seconds)
    except Exception:
        pass


def launch_backend(
    traceusb_home: Path | None = None,
    *,
    readiness_timeout_seconds: float = 10.0,
    open_url: str = ROOT_URL,
    test_only_environment: Mapping[str, str] | None = None,
) -> subprocess.Popen:
    home = resolve_traceusb_home() if traceusb_home is None else traceusb_home.resolve()
    backend_cwd = home / "backend"
    if not backend_cwd.is_dir():
        raise FileNotFoundError(f"TRACEUSB_HOME backend directory not found: {backend_cwd}")

    process = subprocess.Popen(
        backend_command(traceusb_home=home),
        cwd=backend_cwd,
        env=build_backend_env(home, test_only_environment=test_only_environment),
    )
    try:
        supervisor = _create_backend_process_tree_supervisor(process)
        setattr(process, "_traceusb_process_tree_supervisor", supervisor)
        wait_for_backend_ready(process, timeout_seconds=readiness_timeout_seconds)
        if open_url and os.environ.get("TRACEUSB_NO_BROWSER") != "1":
            webbrowser.open(open_url)
    except Exception:
        terminate_backend_process(process)
        raise
    return process


def load_test_only_environment(
    traceusb_home: Path,
    argv: Sequence[str] = (),
) -> dict[str, str]:
    arguments = list(argv)
    if not arguments:
        return {}
    if (
        len(arguments) != 2
        or arguments[0] != TEST_CODEX_PROVIDER_SCRIPT_ARGUMENT
    ):
        raise ValueError("Unsupported TraceUSB launcher arguments.")
    script_path = Path(arguments[1]).resolve()
    allowed_root = (
        traceusb_home.resolve() / "logs" / "architecture_spikes"
    ).resolve()
    if script_path.parent != allowed_root or not script_path.is_file():
        raise ValueError(
            "Test Codex provider script must be a file directly under "
            "TRACEUSB_HOME/logs/architecture_spikes."
        )
    if script_path.stat().st_size > MAX_TEST_CODEX_PROVIDER_SCRIPT_BYTES:
        raise ValueError("Test Codex provider script exceeds the size limit.")
    raw = script_path.read_text(encoding="utf-8-sig")
    parsed = json.loads(raw)
    if (
        not isinstance(parsed, dict)
        or parsed.get("schema_version")
        != "traceusb.test_codex_provider_script.v1"
    ):
        raise ValueError("Test Codex provider script schema is invalid.")
    return {"TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT": raw}


def main(
    anchor: Path | None = None,
    *,
    argv: Sequence[str] = (),
) -> int:
    traceusb_home = resolve_traceusb_home(anchor)
    print(f"TRACEUSB_HOME={traceusb_home}")

    if is_admin():
        print("当前为管理员权限运行。")
    else:
        print("当前为普通权限运行；不阻断启动，但部分 Windows 取证和命令执行能力可能受限。")
        print("建议以管理员权限重新运行 TraceUSB.exe。")

    test_only_environment = load_test_only_environment(traceusb_home, argv)
    process = launch_backend(
        traceusb_home,
        test_only_environment=test_only_environment or None,
    )
    print(f"FastAPI backend started on {HEALTH_URL}")

    try:
        try:
            return_code = process.wait()
        except KeyboardInterrupt:
            terminate_backend_process(process)
            return_code = process.poll()
            if return_code is None:
                return_code = process.wait()
    finally:
        _release_backend_process_tree_supervisor(process)

    return int(return_code or 0)


if __name__ == "__main__":
    raise SystemExit(main(argv=sys.argv[1:]))
