from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_minimax_api_key_values  # noqa: E402
from app.core.io_paths import io_path  # noqa: E402
from app.core.paths import RuntimePaths  # noqa: E402
from app.services.cases import create_case_workspace, safe_case_dir  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402


COMMAND_MARKER = "TRACEUSB_ASYNC_HTTP_COMMAND_OK"
FINAL_MARKER = "TRACEUSB_ASYNC_HTTP_TERMINAL_OK"


class AsyncHttpProbeError(RuntimeError):
    pass


def _case_id() -> str:
    date = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"CASE-{date}-ASYNC-HTTP-{uuid4().hex[:8]}"


def _stage_runtime_home(home: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(home)
    source_root = ROOT / "runtime" / "agent"
    lock = json.loads((source_root / "codex-source.lock.json").read_text(encoding="utf-8"))
    commit = str(lock["commit"])
    binary = (
        ROOT
        / "build"
        / "agent-runtime"
        / commit
        / "traceusb-agent-runtime.exe"
    )
    if not binary.is_file():
        raise AsyncHttpProbeError("Pinned Runtime binary is missing from build/agent-runtime.")
    target_root = runtime.traceusb_home / "runtime" / "agent"
    (target_root / commit).mkdir(parents=True, exist_ok=True)
    (target_root / "config").mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_root / "codex-source.lock.json", target_root)
    shutil.copy2(
        source_root / "config" / "traceusb-runtime.toml",
        target_root / "config" / "traceusb-runtime.toml",
    )
    shutil.copy2(binary, target_root / commit / binary.name)
    return runtime


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _request_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 5.0,
) -> tuple[int, dict[str, Any]]:
    body = None
    headers: dict[str, str] = {}
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
            status = int(response.status)
    except HTTPError as exc:
        raw = exc.read()
        status = int(exc.code)
    decoded = json.loads(raw.decode("utf-8"))
    if type(decoded) is not dict:
        raise AsyncHttpProbeError("HTTP response is not a JSON object.")
    return status, decoded


def _wait_ready(base_url: str, *, deadline: float) -> None:
    while time.monotonic() < deadline:
        try:
            status, _payload = _request_json(f"{base_url}/api/health", timeout=1.0)
            if status == 200:
                return
        except (OSError, ValueError, URLError):
            pass
        time.sleep(0.1)
    raise AsyncHttpProbeError("Backend did not become ready.")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with io_path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _remove_owned_external_probe_case(
    runtime: RuntimePaths,
    *,
    case_id: str,
) -> None:
    case_dir = safe_case_dir(runtime, case_id)
    cases_root = runtime.cases_root.resolve()
    if case_dir.parent != cases_root or not case_dir.is_dir():
        raise AsyncHttpProbeError("Owned external probe Case path is invalid.")
    shutil.rmtree(io_path(case_dir))


def run_probe(
    home: Path,
    *,
    case_id: str,
    timeout_seconds: float,
    use_default_backend: bool = False,
    external_base_url: str | None = None,
) -> dict[str, Any]:
    runtime = (
        RuntimePaths.from_home(home)
        if external_base_url is not None
        else _stage_runtime_home(home)
    )
    probe_case_dir = safe_case_dir(runtime, case_id)
    if probe_case_dir.exists():
        raise AsyncHttpProbeError("Async HTTP probe Case already exists.")
    create_case_workspace(
        runtime,
        case_id,
        "Async HTTP Long Command Probe",
        "TraceUSB Synthetic Lab",
    )
    probe_case_owned = True
    probe_succeeded = False
    process: subprocess.Popen[str] | None = None
    if external_base_url is None:
        port = _free_loopback_port()
        base_url = f"http://127.0.0.1:{port}"
        environment = dict(os.environ)
        environment["TRACEUSB_HOME"] = str(runtime.traceusb_home)
        if use_default_backend:
            environment.pop("TRACEUSB_AGENT_BACKEND", None)
        else:
            environment["TRACEUSB_AGENT_BACKEND"] = "codex_runtime"
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=BACKEND,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=(subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0),
        )
    else:
        base_url = external_base_url.rstrip("/")
    started = time.monotonic()
    try:
        _wait_ready(base_url, deadline=started + 20.0)
        post_started = time.monotonic()
        status, accepted = _request_json(
            f"{base_url}/api/agent/runs",
            method="POST",
            payload={
                "case_id": case_id,
                "message": (
                    "This is an authorized synthetic async HTTP probe. Call "
                    "windows_command_execute exactly once with shell_type powershell and "
                    "command_text exactly \"Start-Sleep -Seconds 4; Write-Output "
                    f"'{COMMAND_MARKER}'\". After the Tool result, finish with marker "
                    f"{FINAL_MARKER}. Do not call claim_propose or case_status_read."
                ),
            },
            timeout=10.0,
        )
        accepted_elapsed = time.monotonic() - post_started
        if status != 202 or accepted.get("terminal") is not False:
            raise AsyncHttpProbeError("POST did not return the async 202 contract.")
        run_id = str(accepted.get("run_id") or "")
        poll_url = str(accepted.get("poll_url") or "")
        if not run_id or poll_url != f"/api/agent/runs/{run_id}":
            raise AsyncHttpProbeError("POST polling identity is invalid.")

        observed_active: list[str] = []
        poll_count = 0
        terminal: dict[str, Any] | None = None
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            poll_count += 1
            poll_status, payload = _request_json(base_url + poll_url, timeout=5.0)
            if poll_status != 200:
                raise AsyncHttpProbeError("Polling returned a non-200 response.")
            if payload.get("terminal") is True:
                terminal = payload
                break
            current = str(payload.get("status") or "")
            if current:
                observed_active.append(current)
            time.sleep(0.25)
        if terminal is None:
            raise AsyncHttpProbeError("Polling did not reach a terminal state.")
        result = terminal.get("result")
        if type(result) is not dict or terminal.get("status") != "completed":
            raise AsyncHttpProbeError("Runtime Run did not complete successfully.")
        tool_calls = result.get("tool_calls")
        if type(tool_calls) is not list:
            raise AsyncHttpProbeError("Terminal Tool trace is missing.")
        command_calls = [
            item
            for item in tool_calls
            if type(item) is dict and item.get("tool_name") == "windows_command_execute"
        ]
        if len(command_calls) != 1 or command_calls[0].get("status") != "completed":
            raise AsyncHttpProbeError("Long Command was not completed exactly once.")
        if FINAL_MARKER not in str(result.get("assistant_message") or ""):
            raise AsyncHttpProbeError("Final assistant marker is missing.")
        aggregate = SQLiteRuntimeProjectionStore(runtime).get_run(case_id, run_id)
        durable_command = next(
            call for call in aggregate.tool_calls if call.tool_name == "windows_command_execute"
        )
        outcome = SQLiteRuntimeProjectionStore(runtime).get_runtime_outcome(
            case_id,
            durable_command.tool_call_id,
        )
        if outcome is None or COMMAND_MARKER not in json.dumps(
            outcome.model_dump(mode="json"), ensure_ascii=False
        ):
            raise AsyncHttpProbeError("Durable Command marker is missing.")
        if not observed_active:
            raise AsyncHttpProbeError("Polling never observed an active durable state.")

        evidence = {
            "schema_version": "traceusb.async_runtime_http_probe.v1",
            "status": "pass",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "backend_selection": (
                "external_packaged_launcher"
                if external_base_url is not None
                else "default" if use_default_backend else "explicit_runtime"
            ),
            "case_id": case_id,
            "run_id": run_id,
            "post_status": status,
            "post_elapsed_seconds": round(accepted_elapsed, 3),
            "poll_count": poll_count,
            "observed_active_statuses": sorted(set(observed_active)),
            "terminal_status": terminal["status"],
            "long_command_exactly_once": True,
            "command_marker_observed": True,
            "final_marker_observed": True,
            "terminal_artifact_sha256": result["terminal_artifact"]["sha256"],
        }
        artifact_path = runtime.abs_from_rel(result["terminal_artifact"]["rel_path"])
        if _sha256_file(artifact_path) != evidence["terminal_artifact_sha256"]:
            raise AsyncHttpProbeError("Terminal Artifact integrity check failed.")
        serialized = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
        secrets = get_minimax_api_key_values(config_dir=runtime.config_dir)
        if "MiniMax_API_KEY" in serialized or any(secret in serialized for secret in secrets):
            raise AsyncHttpProbeError("Probe evidence contains a protected secret.")
        probe_succeeded = True
        return evidence
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10.0)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10.0)
        if process is not None and process.stdout is not None:
            process.stdout.close()
        if process is not None and process.stderr is not None:
            process.stderr.close()
        if external_base_url is not None and probe_case_owned and probe_succeeded:
            _remove_owned_external_probe_case(runtime, case_id=case_id)


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _safe_failure_detail(message: str, *, home: Path) -> str:
    blocked = [
        "MiniMax_API_KEY",
        *get_minimax_api_key_values(
            config_dir=RuntimePaths.from_home(home).config_dir,
        ),
    ]
    safe = message
    for value in blocked:
        if value:
            safe = safe.replace(value, "[secret]")
    return safe


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--traceusb-home", type=Path, required=True)
    parser.add_argument("--case-id", default=_case_id())
    parser.add_argument("--timeout-seconds", type=float, default=240.0)
    parser.add_argument(
        "--use-default-backend",
        action="store_true",
        help="Remove TRACEUSB_AGENT_BACKEND and verify the compiled default path.",
    )
    parser.add_argument(
        "--external-base-url",
        help=(
            "Probe an already-running packaged launcher instead of starting a "
            "development Uvicorn process."
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "logs" / "architecture_spikes" / "async-runtime-http.json",
    )
    args = parser.parse_args()
    try:
        evidence = run_probe(
            args.traceusb_home,
            case_id=args.case_id,
            timeout_seconds=args.timeout_seconds,
            use_default_backend=args.use_default_backend,
            external_base_url=args.external_base_url,
        )
    except Exception as exc:
        failure = {
            "schema_version": "traceusb.async_runtime_http_probe.v1",
            "status": "failed",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "synthetic_input_only": True,
            "case_id": args.case_id,
            "failure_code": type(exc).__name__,
            "failure_detail": _safe_failure_detail(
                str(exc),
                home=args.traceusb_home,
            ),
        }
        _atomic_write(args.output, failure)
        print("async_runtime_http_status=failed")
        print(f"async_runtime_http_failure_code={type(exc).__name__}")
        print(f"async_runtime_http_output={args.output.resolve()}")
        return 1
    _atomic_write(args.output, evidence)
    print("async_runtime_http_status=pass")
    print(f"async_runtime_http_output={args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
