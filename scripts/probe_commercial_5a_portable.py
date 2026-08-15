from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_commercial_5a_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

BASE_URL = _SMOKE.BASE_URL
HOST = _SMOKE.HOST
PORT = _SMOKE.PORT
assert_port_available = _SMOKE.assert_port_available
classify_runtime = _SMOKE.classify_runtime
detect_runtime_python = _SMOKE.detect_runtime_python
enforce_runtime_gate = _SMOKE.enforce_runtime_gate
prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
read_runtime_settings_snapshot = _SMOKE.read_runtime_settings_snapshot
remove_smoke_case = _SMOKE.remove_smoke_case
request = _SMOKE.request
request_allow_http_error = _SMOKE.request_allow_http_error
restore_runtime_settings_snapshot = _SMOKE.restore_runtime_settings_snapshot
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke


DEFAULT_CASE_ID = "CASE-20260726-PORTABLE-5A"
REQUIRED_AUDIT_ACTIONS = {
    "policy.action.requested",
    "policy.action.resolved",
    "policy.action.consumed",
    "policy.action.result_recorded",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run a synthetic commercial_5a approval and process-termination probe "
            "against a TraceUSB portable layout."
        )
    )
    parser.add_argument(
        "--home",
        default="dist/TraceUSB-portable",
        help="TraceUSB portable root directory.",
    )
    parser.add_argument(
        "--python",
        default=None,
        help="Optional runtime Python executable to expose as TRACEUSB_PYTHON.",
    )
    parser.add_argument(
        "--case-id",
        default=DEFAULT_CASE_ID,
        help="Fresh synthetic Case ID owned by this probe.",
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the synthetic Case directory after the probe.",
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help="Skip strict package-manifest verification before mutation.",
    )
    parser.add_argument(
        "--require-embedded-runtime",
        action="store_true",
        help="Fail unless runtime/python/python.exe is an embedded runtime.",
    )
    return parser


def _json_object(body: bytes, *, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"{label} returned invalid JSON.") from exc
    if type(payload) is not dict:
        raise RuntimeError(f"{label} must return a JSON object.")
    return payload


def _process_is_running(process: subprocess.Popen[Any]) -> bool:
    return process.poll() is None


def _wait_for_process_exit(
    process: subprocess.Popen[Any],
    *,
    timeout_seconds: float = 10.0,
) -> bool:
    try:
        process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        return False
    return process.poll() is not None


def _spawn_synthetic_target() -> subprocess.Popen[Any]:
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(300)"],
        **kwargs,
    )


def _read_case_collection(case_id: str, collection: str) -> dict[str, Any]:
    status, _, body = request(
        "GET",
        f"{BASE_URL}/api/cases/{case_id}/{collection}",
    )
    if status != 200:
        raise RuntimeError(f"{collection} read returned HTTP {status}.")
    return _json_object(body, label=collection)


def _print_results(results: dict[str, Any]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def main() -> int:
    args = build_parser().parse_args()
    home = Path(args.home).resolve()
    if not home.is_dir():
        raise FileNotFoundError(f"TraceUSB home not found: {home}")

    runtime_python = (
        Path(args.python).resolve() if args.python else detect_runtime_python(home)
    )
    runtime_info = classify_runtime(home, runtime_python)
    gate_exit = enforce_runtime_gate(
        runtime_info,
        require_embedded=args.require_embedded_runtime,
    )
    if gate_exit != 0:
        return gate_exit

    if not args.skip_manifest_verify:
        manifest = verify_package_manifest_before_smoke(home)
        if not manifest["manifest_verified"]:
            _print_results(manifest)
            return 1

    runtime_settings_file = home / "config" / "runtime_settings.json"
    runtime_settings_snapshot = read_runtime_settings_snapshot(runtime_settings_file)
    prepare_smoke_case_target(home, args.case_id)
    case_owned = True
    assert_port_available(HOST, int(PORT))

    previous_environment = {
        name: os.environ.get(name)
        for name in (
            "TRACEUSB_ACTION_POLICY_PROFILE",
            "TRACEUSB_NO_BROWSER",
            "TRACEUSB_PYTHON",
        )
    }
    os.environ["TRACEUSB_ACTION_POLICY_PROFILE"] = "commercial_5a"
    os.environ["TRACEUSB_NO_BROWSER"] = "1"
    if runtime_python is not None:
        os.environ["TRACEUSB_PYTHON"] = str(runtime_python)

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(home))
    from launcher import traceusb_launcher as launcher

    launcher.webbrowser.open = lambda _url: True
    backend_process: subprocess.Popen[Any] | None = None
    target_process: subprocess.Popen[Any] | None = None
    results: dict[str, Any] = {
        "commercial_5a_profile_visible": False,
        "commercial_5a_first_attempt_http_428": False,
        "commercial_5a_first_attempt_no_process": False,
        "commercial_5a_approval_pending": False,
        "commercial_5a_resolve_no_execution": False,
        "commercial_5a_exact_retry_executed": False,
        "commercial_5a_process_kill_verified": False,
        "commercial_5a_approval_consumed": False,
        "commercial_5a_result_refs_verified": False,
        "commercial_5a_one_use_replay_rejected": False,
        "commercial_5a_audit_chain_complete": False,
        "commercial_5a_synthetic_only": True,
    }
    try:
        backend_process = launcher.launch_backend(
            traceusb_home=home,
            readiness_timeout_seconds=30,
            open_url="",
        )
        readiness_status, _, readiness_body = request(
            "GET",
            f"{BASE_URL}/api/system/readiness",
        )
        readiness = _json_object(readiness_body, label="readiness")
        action_policy = readiness.get("action_policy")
        results["commercial_5a_profile_visible"] = (
            readiness_status == 200
            and type(action_policy) is dict
            and action_policy.get("profile") == "commercial_5a"
            and action_policy.get("commercial_5a_enabled") is True
        )

        scenario_status, _, _ = request(
            "POST",
            f"{BASE_URL}/api/imports/scenarios/multi-hop-trace-001/load",
            {
                "case_id": args.case_id,
                "case_name": "Commercial 5A Portable Probe",
                "customer_name": "Synthetic Lab",
            },
        )
        if scenario_status != 200:
            raise RuntimeError(f"Scenario load returned HTTP {scenario_status}.")
        task_status, _, task_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/tasks",
            {
                "title": "Terminate probe-owned synthetic process",
                "status": "ready",
                "priority": 90,
                "source": "manual",
                "source_ref": "probe_commercial_5a_portable.py",
            },
        )
        task_payload = _json_object(task_body, label="task create")
        task = task_payload.get("task")
        if task_status != 200 or type(task) is not dict or not task.get("task_id"):
            raise RuntimeError("Synthetic policy Task creation failed.")
        task_id = str(task["task_id"])

        target_process = _spawn_synthetic_target()
        time.sleep(0.2)
        if not _process_is_running(target_process):
            raise RuntimeError("Synthetic target exited before the policy probe.")

        command_id = f"CMD-PORTABLE-5A-{target_process.pid}"
        command_payload = {
            "case_id": args.case_id,
            "command_id": command_id,
            "command_text": f"Stop-Process -Id {target_process.pid} -Force",
            "shell_type": "powershell",
            "timeout_seconds": 30,
            "target": f"Probe-owned synthetic PID {target_process.pid}",
            "purpose": (
                "Verify commercial_5a exact one-use approval before terminating "
                "a probe-owned synthetic process."
            ),
            "evidence_ids": [],
            "task_ids": [task_id],
        }
        commands_before = _read_case_collection(args.case_id, "commands")
        first_status, _, first_body = request_allow_http_error(
            "POST",
            f"{BASE_URL}/api/commands/run",
            command_payload,
        )
        first = _json_object(first_body, label="first command attempt")
        first_detail = first.get("detail")
        commands_after_request = _read_case_collection(args.case_id, "commands")
        approval = (
            first_detail.get("approval")
            if type(first_detail) is dict
            else None
        )
        approval_id = (
            str(approval.get("approval_id") or "")
            if type(approval) is dict
            else ""
        )
        results["commercial_5a_first_attempt_http_428"] = (
            first_status == 428
            and type(first_detail) is dict
            and first_detail.get("code") == "action_approval_required"
            and first_detail.get("command_executed") is False
        )
        results["commercial_5a_first_attempt_no_process"] = (
            _process_is_running(target_process)
            and commands_before.get("commands") == commands_after_request.get("commands")
        )

        approval_status, _, approval_body = request(
            "GET",
            f"{BASE_URL}/api/agent/action-approvals/{approval_id}"
            f"?case_id={args.case_id}",
        )
        approval_detail = _json_object(approval_body, label="approval detail")
        pending = approval_detail.get("approval")
        results["commercial_5a_approval_pending"] = (
            approval_status == 200
            and type(pending) is dict
            and pending.get("status") == "pending"
            and pending.get("one_action") is True
            and pending.get("one_use") is True
            and pending.get("confirmed_fact") is False
        )

        resolve_status, _, resolve_body = request(
            "POST",
            f"{BASE_URL}/api/agent/action-approvals/{approval_id}/resolve",
            {
                "case_id": args.case_id,
                "decision": "approved",
                "operator_label": "portable-5a-synthetic-operator",
                "note": "Approve termination of the probe-owned synthetic process.",
            },
        )
        resolved = _json_object(resolve_body, label="approval resolve").get(
            "approval"
        )
        results["commercial_5a_resolve_no_execution"] = (
            resolve_status == 200
            and type(resolved) is dict
            and resolved.get("status") == "approved"
            and _process_is_running(target_process)
            and _read_case_collection(args.case_id, "commands").get("commands")
            == commands_before.get("commands")
        )

        retry_payload = {
            **command_payload,
            "policy_approval_id": approval_id,
        }
        retry_status, _, retry_body = request(
            "POST",
            f"{BASE_URL}/api/commands/run",
            retry_payload,
        )
        command_result = _json_object(retry_body, label="approved exact retry")
        process_killed = _wait_for_process_exit(target_process)
        results["commercial_5a_exact_retry_executed"] = (
            retry_status == 200
            and command_result.get("command_id") == command_id
            and command_result.get("exit_code") == 0
            and bool(command_result.get("evidence_id"))
        )
        results["commercial_5a_process_kill_verified"] = process_killed

        consumed_status, _, consumed_body = request(
            "GET",
            f"{BASE_URL}/api/agent/action-approvals/{approval_id}"
            f"?case_id={args.case_id}",
        )
        consumed = _json_object(consumed_body, label="consumed approval").get(
            "approval"
        )
        results["commercial_5a_approval_consumed"] = (
            consumed_status == 200
            and type(consumed) is dict
            and consumed.get("status") == "consumed"
            and consumed.get("result_status") == "completed"
        )
        results["commercial_5a_result_refs_verified"] = (
            type(consumed) is dict
            and consumed.get("result_command_id") == command_id
            and consumed.get("result_evidence_id") == command_result.get("evidence_id")
        )

        replay_status, _, replay_body = request_allow_http_error(
            "POST",
            f"{BASE_URL}/api/commands/run",
            retry_payload,
        )
        replay = _json_object(replay_body, label="approval one-use replay")
        replay_detail = replay.get("detail")
        results["commercial_5a_one_use_replay_rejected"] = (
            replay_status == 409
            and type(replay_detail) is dict
            and replay_detail.get("code") == "action_approval_conflict"
        )

        audit_payload = _read_case_collection(args.case_id, "audit")
        audit_actions = {
            str(item.get("action_type") or "")
            for item in audit_payload.get("audit_events", [])
            if type(item) is dict
        }
        results["commercial_5a_audit_chain_complete"] = (
            REQUIRED_AUDIT_ACTIONS.issubset(audit_actions)
        )
        _print_results(results)
        return 0 if all(value is True for value in results.values()) else 1
    finally:
        if target_process is not None and _process_is_running(target_process):
            target_process.kill()
            _wait_for_process_exit(target_process, timeout_seconds=5.0)
        if backend_process is not None:
            launcher.terminate_backend_process(backend_process)
        restore_runtime_settings_snapshot(
            runtime_settings_file,
            runtime_settings_snapshot,
        )
        if not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=case_owned,
            )
        for name, value in previous_environment.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


if __name__ == "__main__":
    raise SystemExit(main())
