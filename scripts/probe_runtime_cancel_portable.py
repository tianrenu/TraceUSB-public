from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import sys

sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_runtime_cancel_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    RuntimeToolCallCorrelation,
    ToolCategory,
    ToolCallStatus,
    RunStatus,
    StepStatus,
)
from app.services.audit import append_deterministic_audit_event  # noqa: E402
from app.services.cases import create_case_workspace, safe_case_dir  # noqa: E402
from app.services.investigation_store import SQLiteRuntimeProjectionStore  # noqa: E402
from app.services.runtime_cancellation import (  # noqa: E402
    CANCEL_REQUEST_AUDIT_ACTION,
    cancel_request_audit_id,
    cancel_request_details,
)


DEFAULT_CASE_ID = "CASE-20260802-PORTABLE-CANCEL"
OWNER = "11111111-1111-4111-8111-111111111111"


def _request_audit(runtime: RuntimePaths, case_id: str, run_id: str) -> str:
    audit_id = cancel_request_audit_id(case_id, run_id)
    append_deterministic_audit_event(
        safe_case_dir(runtime, case_id),
        audit_id=audit_id,
        action_type=CANCEL_REQUEST_AUDIT_ACTION,
        target=run_id,
        details=cancel_request_details(case_id, run_id),
    )
    return audit_id


def _print_results(results: dict[str, object]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def _install_no_replay_or_command_spy(store: object) -> list[str]:
    """Record any execution/replay method invoked during cancellation.

    The cancellation path must only settle durable state.  Patching the
    concrete store methods turns that invariant into an executable portable
    probe instead of a hard-coded success flag.
    """

    observed: list[str] = []
    for name in (
        "complete_call",
        "complete_runtime_call",
        "reconcile_call",
        "reconcile_runtime_call_completed",
        "reconcile_runtime_command",
    ):
        original = getattr(store, name, None)
        if not callable(original):
            continue

        def guarded(*args, _name=name, _original=original, **kwargs):
            observed.append(_name)
            return _original(*args, **kwargs)

        setattr(store, name, guarded)
    return observed


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run deterministic Runtime operator-cancel portable smoke."
    )
    parser.add_argument("--home", default="dist/TraceUSB-portable")
    parser.add_argument("--case-id", default=DEFAULT_CASE_ID)
    parser.add_argument("--keep-case", action="store_true")
    parser.add_argument("--skip-manifest-verify", action="store_true")
    args = parser.parse_args()

    home = Path(args.home).resolve()
    if not home.is_dir():
        raise FileNotFoundError(f"TraceUSB home not found: {home}")
    if not args.skip_manifest_verify:
        manifest = verify_package_manifest_before_smoke(home)
        if not manifest["manifest_verified"]:
            _print_results(manifest)
            return 1
    prepare_smoke_case_target(home, args.case_id)
    owned = True
    results: dict[str, object] = {
        "runtime_cancel_portable_probe": True,
        "runtime_cancel_tool_boundary_exact_42": False,
        "runtime_cancel_planning_terminal_authority": False,
        "runtime_cancel_running_read_outcome_unknown": False,
        "runtime_cancel_duplicate_idempotent": False,
        "runtime_cancel_no_replay_or_command": False,
        "runtime_cancel_read_projection_valid": False,
        "runtime_cancel_cleanup": not args.keep_case,
    }
    try:
        runtime = RuntimePaths.from_home(home)
        create_case_workspace(runtime, args.case_id, "Portable Runtime Cancel", "Synthetic Lab")
        from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER

        results["runtime_cancel_tool_boundary_exact_42"] = (
            len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) == 42
            and len(set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)) == 42
        )
        store = SQLiteRuntimeProjectionStore(runtime)

        planning, planning_lease = store.reserve_runtime_run(
            CreateRuntimeRun(case_id=args.case_id, goal="portable planning cancellation"),
            OWNER,
        )
        planning_request = _request_audit(runtime, args.case_id, planning.run_id)
        planning_execution_spy = _install_no_replay_or_command_spy(store)
        planning_result = store.cancel_runtime_run(
            args.case_id,
            planning.run_id,
            request_audit_id=planning_request,
            owner_instance_id=OWNER,
            owner_generation=planning_lease.owner_generation,
        )
        planning_projection = store.get_runtime_cancellation_projection(
            args.case_id, planning.run_id
        )
        results["runtime_cancel_planning_terminal_authority"] = (
            planning_result.disposition == "cancelled"
            and planning_result.run.status is RunStatus.CANCELLED
            and bool(planning_result.terminal_artifact_sha256)
            and planning_projection is not None
            and planning_projection.get("disposition") == "cancelled"
        )

        running, running_lease = store.reserve_runtime_run(
            CreateRuntimeRun(case_id=args.case_id, goal="portable read cancellation"),
            OWNER,
        )
        store.bind_runtime_turn(
            args.case_id,
            running.run_id,
            OWNER,
            running_lease.owner_generation,
            "thread-portable-cancel",
            "turn-portable-cancel",
        )
        claim = store.ensure_runtime_call(
            RuntimeToolCallCorrelation(
                case_id=args.case_id,
                run_id=running.run_id,
                runtime_thread_id="thread-portable-cancel",
                runtime_turn_id="turn-portable-cancel",
                runtime_call_id="call-portable-cancel-read",
                tool_name="portable_cancel_read",
                tool_version="1.0.0",
                category=ToolCategory.READ,
                arguments={},
            ),
            OWNER,
            running_lease.owner_generation,
        )
        store.mark_runtime_call_running(
            args.case_id,
            claim.tool_call_id,
            OWNER,
            running_lease.owner_generation,
        )
        running_request = _request_audit(runtime, args.case_id, running.run_id)
        running_execution_spy = _install_no_replay_or_command_spy(store)
        running_result = store.cancel_runtime_run(
            args.case_id,
            running.run_id,
            request_audit_id=running_request,
            owner_instance_id=OWNER,
            owner_generation=running_lease.owner_generation,
        )
        running_aggregate = store.get_run(args.case_id, running.run_id)
        results["runtime_cancel_running_read_outcome_unknown"] = (
            running_result.disposition == "interrupted"
            and running_result.run.status is RunStatus.INTERRUPTED
            and not running_result.terminal_artifact_rel_path
            and running_aggregate.steps[0].status is StepStatus.OUTCOME_UNKNOWN
            and running_aggregate.tool_calls[0].status is ToolCallStatus.OUTCOME_UNKNOWN
        )
        duplicate = store.cancel_runtime_run(
            args.case_id,
            planning.run_id,
            request_audit_id=planning_request,
        )
        results["runtime_cancel_duplicate_idempotent"] = (
            duplicate.disposition == "cancelled"
            and duplicate.disposition_audit_id == planning_result.disposition_audit_id
        )
        results["runtime_cancel_read_projection_valid"] = (
            store.get_runtime_cancellation_projection(args.case_id, running.run_id)
            is not None
        )
        results["runtime_cancel_no_replay_or_command"] = not (
            planning_execution_spy or running_execution_spy
        )
        results["observed_cancel_execution_methods"] = [
            *planning_execution_spy,
            *running_execution_spy,
        ]
        results["observed_at"] = datetime.now(timezone.utc).isoformat()
        results["case_id"] = args.case_id
        results["planning_run_id"] = planning.run_id
        results["running_run_id"] = running.run_id
        _print_results(results)
        return 0 if all(
            value is True
            for key, value in results.items()
            if key.startswith("runtime_cancel_")
            and key not in {"runtime_cancel_portable_probe", "runtime_cancel_cleanup"}
        ) else 1
    finally:
        remove_smoke_case(home, args.case_id, owned_by_this_run=owned and not args.keep_case)


if __name__ == "__main__":
    raise SystemExit(main())
