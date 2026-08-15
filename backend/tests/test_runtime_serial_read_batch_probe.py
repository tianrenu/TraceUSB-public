from __future__ import annotations

import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "probe_runtime_serial_read_batch.py"


def _module():
    spec = importlib.util.spec_from_file_location("probe_runtime_serial_read_batch", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _trial(*, status: str, ordered: bool) -> dict[str, object]:
    return {
        "status": status,
        "synthetic_input_only": True,
        "mcp_calls_ordered": ordered,
        "max_in_flight_is_one": True,
        "model_request_count_is_two": True,
        "probe_error_absent": True,
        "all_tool_calls_completed": True,
        "mcp_call_order": ["serial-read-call-1", "serial-read-call-2"]
        if ordered
        else ["serial-read-call-2", "serial-read-call-1"],
        "runtime_status": "completed",
        "durable_run_completed": True,
    }


def test_aggregate_requires_stable_order_across_all_trials():
    probe = _module()
    result = probe._aggregate_probe_results(
        [_trial(status="pass", ordered=True), _trial(status="fail", ordered=False)]
    )
    assert result["status"] == "fail"
    assert result["iteration_count"] == 2
    assert result["all_mcp_calls_ordered"] is False


def test_aggregate_accepts_only_all_valid_trials():
    probe = _module()
    result = probe._aggregate_probe_results(
        [_trial(status="pass", ordered=True), _trial(status="pass", ordered=True)]
    )
    assert result["status"] == "pass"
    assert result["all_mcp_calls_ordered"] is True
    assert result["all_model_request_count_is_two"] is True
    assert result["all_probe_errors_absent"] is True


def test_aggregate_rejects_wire_terminal_without_durable_terminal_projection():
    probe = _module()
    trial = _trial(status="pass", ordered=True)
    trial["runtime_status"] = "running"
    trial["durable_run_completed"] = False

    result = probe._aggregate_probe_results([trial])

    assert result["status"] == "fail"
    assert result["all_runtime_runs_completed"] is False
