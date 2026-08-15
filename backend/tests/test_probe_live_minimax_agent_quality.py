from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.domain.investigation_runs import RunStatus, ToolCallStatus


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "probe_live_minimax_agent_quality.py"


def _module():
    spec = importlib.util.spec_from_file_location("probe_live_minimax_agent_quality", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _closed_runtime_observation(probe):
    diagnostics = probe.RuntimeEventStreamDiagnostics()
    diagnostics.record_event_seen(1, "turn_completed")
    diagnostics.record_projector_accepted("turn_completed")
    diagnostics.record_terminal_observed()
    diagnostics.close("turn_terminal")
    snapshot = diagnostics.snapshot()
    assert probe._runtime_diagnostics_is_closed_valid(snapshot) is True
    return "closed", snapshot, True


def test_live_preflight_rejects_test_provider(monkeypatch, tmp_path: Path):
    probe = _module()
    monkeypatch.setenv("TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT", "synthetic")
    with pytest.raises(probe.LiveQualityProbeError) as error:
        probe._preflight(RuntimePaths.from_home(tmp_path))
    assert error.value.code == "test_provider_environment_present"


def test_live_preflight_requires_minimax(monkeypatch, tmp_path: Path):
    probe = _module()
    monkeypatch.delenv("TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT", raising=False)
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    with pytest.raises(probe.LiveQualityProbeError) as error:
        probe._preflight(RuntimePaths.from_home(tmp_path))
    assert error.value.code == "provider_unavailable"


def test_live_preflight_rejects_missing_runtime_component_without_case_creation(
    monkeypatch, tmp_path: Path
):
    probe = _module()
    monkeypatch.delenv("TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT", raising=False)
    monkeypatch.setenv("MiniMax_API_KEY", "synthetic-key-for-preflight")

    def fail_component(_runtime):
        raise RuntimeError("path detail")

    monkeypatch.setattr(probe, "resolve_agent_runtime_component", fail_component)

    with pytest.raises(probe.LiveQualityProbeError) as error:
        probe._preflight(RuntimePaths.from_home(tmp_path))

    assert error.value.code == "runtime_component_unavailable"


def test_synthetic_goals_do_not_enumerate_tool_order_or_evidence_ids():
    probe = _module()
    for spec in probe.SCENARIOS.values():
        goal = spec["goal"]
        assert "claim_propose" not in goal
        assert "triage_correlation_analyze" not in goal
        assert "EV-" not in goal
        assert "call-" not in goal


def test_safe_payload_rejects_secret_marker():
    probe = _module()
    with pytest.raises(probe.LiveQualityProbeError) as error:
        probe._safe_payload({"message": "MiniMax_API_KEY=should-not-persist"})
    assert error.value.code == "secret_scan_failed"


def test_safe_payload_rejects_actual_configured_secret_and_paths():
    probe = _module()
    with pytest.raises(probe.LiveQualityProbeError) as error:
        probe._safe_payload(
            {"diagnostic": "synthetic-configured-secret"},
            secret_values=("synthetic-configured-secret",),
        )
    assert error.value.code == "secret_scan_failed"

    with pytest.raises(probe.LiveQualityProbeError) as error:
        probe._safe_payload({"diagnostic": "C:\\customer\\case.json"})
    assert error.value.code == "secret_scan_failed"


@pytest.mark.parametrize(
    "value",
    [
        "G:/customer/case.json",
        "G:customer\\case.json",
        "//server/share/case.json",
        "\\\\?\\C:\\customer\\case.json",
        "/var/log/case.json",
        "prefix C:\\customer\\case.json",
        "\\customer\\case.json",
    ],
)
def test_safe_payload_rejects_windows_and_posix_path_variants(value: str):
    probe = _module()
    with pytest.raises(probe.LiveQualityProbeError, match="secret_scan_failed"):
        probe._safe_payload({"diagnostic": value})


def test_safe_payload_allows_relative_evidence_names():
    probe = _module()
    payload = probe._safe_payload({"evidence": "evidence/01.json"})
    assert payload["evidence"] == "evidence/01.json"


def test_outer_scanner_failure_never_claims_secret_scan_passed(monkeypatch):
    probe = _module()

    def fail_scan(*_args, **_kwargs):
        raise probe.LiveQualityProbeError("secret_scan_failed")

    monkeypatch.setattr(probe, "_safe_payload", fail_scan)
    payload = probe._safe_outer_failure_artifact(
        status="transport_failed",
        failure_code="synthetic_failure",
    )
    assert payload["secret_scan_passed"] is False
    assert payload["failure_codes"] == ["secret_scan_failed"]


def test_durable_tool_sequence_is_allowlisted_and_bounded():
    probe = _module()
    aggregate = SimpleNamespace(
        tool_calls=[
            SimpleNamespace(tool_name="case_status_read", status=SimpleNamespace(value="completed")),
            SimpleNamespace(tool_name="C:\\secret\\tool", status=SimpleNamespace(value="failed")),
        ]
    )
    with pytest.raises(probe.LiveQualityProbeError, match="durable_tool_projection_invalid"):
        probe._durable_tool_sequence(aggregate)


def test_durable_tool_sequence_rejects_unknown_status_and_overflow():
    probe = _module()
    with pytest.raises(probe.LiveQualityProbeError, match="durable_tool_projection_invalid"):
        probe._durable_tool_sequence(
            SimpleNamespace(
                tool_calls=[
                    SimpleNamespace(tool_name="case_status_read", status="provider_raw")
                ]
            )
        )


def test_runtime_observation_distinguishes_not_started_closed_and_invalid():
    probe = _module()
    pristine = probe.RuntimeEventStreamDiagnostics()

    state, snapshot, valid = probe._runtime_diagnostics_observation(
        pristine,
        run_accepted=False,
    )
    assert state == "not_started"
    assert valid is True
    assert snapshot["closure_reason"] is None
    assert snapshot["closure_complete"] is False

    accepted_state, _, accepted_valid = probe._runtime_diagnostics_observation(
        pristine,
        run_accepted=True,
    )
    assert accepted_state == "invalid"
    assert accepted_valid is False

    closed = probe.RuntimeEventStreamDiagnostics()
    closed.record_event_seen(1, "turn_completed")
    closed.record_projector_accepted("turn_completed")
    closed.record_terminal_observed()
    closed.close("turn_terminal")
    closed_state, closed_snapshot, closed_valid = (
        probe._runtime_diagnostics_observation(closed, run_accepted=True)
    )
    assert closed_state == "closed"
    assert closed_valid is True
    assert closed_snapshot["server_failure_code"] is None


@pytest.mark.parametrize("fault", ["overflow", "unknown", "duplicate_close"])
def test_runtime_observation_faults_fail_closed(fault: str):
    probe = _module()
    diagnostics = probe.RuntimeEventStreamDiagnostics(max_events=1)
    if fault == "overflow":
        diagnostics.record_event_seen(1, "thread_started")
        diagnostics.record_event_seen(2, "turn_completed")
    elif fault == "unknown":
        diagnostics.record_event_seen(1, "provider_raw")
    else:
        diagnostics.close("stream_eof", "runtime_event_stream_failed")
        diagnostics.close("stream_eof", "runtime_event_stream_failed")
    state, _, valid = probe._runtime_diagnostics_observation(
        diagnostics,
        run_accepted=True,
    )
    assert state == "invalid"
    assert valid is False
    with pytest.raises(probe.LiveQualityProbeError, match="durable_tool_projection_overflow"):
        probe._durable_tool_sequence(
            SimpleNamespace(
                tool_calls=[
                    SimpleNamespace(tool_name="case_status_read", status="completed")
                ]
                * 11
            )
        )


def test_main_without_live_writes_not_run(tmp_path: Path, monkeypatch):
    probe = _module()
    output = tmp_path / "quality.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "probe_live_minimax_agent_quality.py",
            "--traceusb-home",
            str(tmp_path / "TraceUSB"),
            "--output",
            str(output),
        ],
    )
    assert probe.main() == 2
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "not_run"


def test_probe_cleanup_handles_runtime_rollout_tree(tmp_path: Path):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case_id = "CASE-20260809-LIVE-QUALITY-CLEANUP"
    create_case_workspace(runtime, case_id, "cleanup fixture", "synthetic")
    rollout_dir = runtime.case_dir(case_id) / "r" / ("A" * 40) / "c" / "sessions"
    rollout_file = rollout_dir / ("rollout-" + "B" * 80 + ".jsonl")
    io_path(rollout_dir).mkdir(parents=True, exist_ok=True)
    io_path(rollout_file).write_text("synthetic", encoding="utf-8")

    assert probe._cleanup_case_workspace(runtime, case_id) is True
    assert not io_path(runtime.case_dir(case_id)).exists()


@pytest.mark.parametrize(
    ("status", "error_code", "tool_call_count", "expected"),
    [
        (RunStatus.INTERRUPTED, "runtime_error", 1, ("transport_failed", ["runtime_error"])),
        (RunStatus.INTERRUPTED, "provider_timeout", 0, ("provider_unavailable", ["provider_timeout"])),
        (RunStatus.INTERRUPTED, "provider_transport_error", 1, ("transport_failed", ["provider_transport_error"])),
    ],
)
def test_terminal_runtime_failure_classification_is_bounded(
    status: RunStatus,
    error_code: str,
    tool_call_count: int,
    expected: tuple[str, list[str]],
):
    probe = _module()
    aggregate = SimpleNamespace(
        run=SimpleNamespace(status=status, error_code=error_code),
        tool_calls=[object()] * tool_call_count,
    )
    assert probe._classify_terminal_runtime_failure(aggregate) == expected


def test_completed_run_is_evaluated_as_quality_not_transport_failure():
    probe = _module()
    aggregate = SimpleNamespace(
        run=SimpleNamespace(status=RunStatus.COMPLETED, error_code=""),
        tool_calls=[],
    )
    assert probe._classify_terminal_runtime_failure(aggregate) is None


def test_planning_diagnostic_is_allowlisted_and_secret_free():
    probe = _module()
    aggregate = SimpleNamespace(
        run=SimpleNamespace(error_code="runtime_response_error"),
        tool_calls=[],
    )

    diagnostic = probe._planning_diagnostic(aggregate)

    assert diagnostic == {
        "code": "runtime_response_error",
        "reason": "provider_response_rejected_before_durable_tool",
        "phase": "unknown",
        "durable_tool_call_count": 0,
        "raw_error_detail_exposed": False,
        "raw_error_detail_included": False,
    }
    assert "error_detail" not in diagnostic


def test_terminal_failure_classification_uses_closed_code_for_unknown_error_code():
    probe = _module()
    aggregate = SimpleNamespace(
        run=SimpleNamespace(
            status=RunStatus.INTERRUPTED,
            error_code="provider-path-secret-raw-code",
            error_detail="C:\\customer\\runtime.json",
        ),
        tool_calls=[],
    )

    assert probe._classify_terminal_runtime_failure(aggregate) == (
        "transport_failed",
        ["unknown_runtime_failure"],
    )


def test_planning_diagnostic_classifies_runtime_setup_failure_without_raw_detail():
    probe = _module()
    aggregate = SimpleNamespace(
        run=SimpleNamespace(error_code="runtime_composition_failed"),
        tool_calls=[],
    )

    diagnostic = probe._planning_diagnostic(aggregate)

    assert diagnostic["code"] == "runtime_composition_failed"
    assert diagnostic["reason"] == "runtime_setup_failed_before_provider_turn"
    assert diagnostic["phase"] == "unknown"
    assert diagnostic["durable_tool_call_count"] == 0
    assert diagnostic["raw_error_detail_exposed"] is False
    assert diagnostic["raw_error_detail_included"] is False


@pytest.mark.parametrize("error_code", ["runtime_request_error", "runtime_request_timeout"])
def test_planning_diagnostic_preserves_allowlisted_request_failure(error_code: str):
    probe = _module()
    diagnostic = probe._planning_diagnostic(
        SimpleNamespace(run=SimpleNamespace(error_code=error_code), tool_calls=[])
    )

    assert diagnostic == {
        "code": error_code,
        "reason": "runtime_request_failure_before_durable_tool",
        "phase": "unknown",
        "durable_tool_call_count": 0,
        "raw_error_detail_exposed": False,
        "raw_error_detail_included": False,
    }


def test_planning_diagnostic_keeps_background_failure_distinct_from_setup():
    probe = _module()
    aggregate = SimpleNamespace(
        run=SimpleNamespace(error_code="runtime_background_task_failed"),
        tool_calls=[],
    )

    diagnostic = probe._planning_diagnostic(aggregate)

    assert diagnostic["code"] == "runtime_background_task_failed"
    assert diagnostic["reason"] == "runtime_background_failure_before_durable_tool"
    assert diagnostic["phase"] == "unknown"
    assert diagnostic["raw_error_detail_exposed"] is False
    assert diagnostic["raw_error_detail_included"] is False


@pytest.mark.parametrize(
    ("code", "phase"),
    [
        ("runtime_component_resolve_failed", "component_resolve"),
        ("runtime_gateway_listener_start_failed", "gateway_listener_start"),
        ("runtime_mcp_listener_start_failed", "mcp_listener_start"),
        ("runtime_config_materialization_failed", "config_materialization"),
        ("runtime_process_initialize_failed", "process_initialize"),
    ],
)
def test_planning_diagnostic_exposes_only_allowlisted_start_phase(code: str, phase: str):
    probe = _module()
    diagnostic = probe._planning_diagnostic(
        SimpleNamespace(run=SimpleNamespace(error_code=code), tool_calls=[])
    )

    assert diagnostic["code"] == code
    assert diagnostic["phase"] == phase
    assert "error_detail" not in diagnostic


def test_live_quality_gate_rejects_unknown_scenario_without_provider_call(tmp_path: Path):
    probe = _module()

    async def run():
        with pytest.raises(probe.LiveQualityProbeError, match="scenario_invalid"):
            await probe.run_live_quality_gate(
                RuntimePaths.from_home(tmp_path),
                scenario_ids=("unknown",),
            )

    import asyncio

    asyncio.run(run())


@pytest.mark.parametrize("scenario_ids", [None, (), ("independent_security_finding", "bounded_zero_hit")])
def test_live_quality_gate_requires_one_explicit_scenario_before_preflight(
    monkeypatch, tmp_path: Path, scenario_ids
):
    probe = _module()
    preflight_called = False
    run_called = False

    def fail_preflight(_runtime):
        nonlocal preflight_called
        preflight_called = True
        raise AssertionError("preflight must not run before one-shot selection")

    async def fail_run(*args, **kwargs):
        nonlocal run_called
        run_called = True
        raise AssertionError("scenario must not run before one-shot selection")

    monkeypatch.setattr(probe, "_preflight", fail_preflight)
    monkeypatch.setattr(probe, "_run_scenario", fail_run)

    async def run():
        with pytest.raises(probe.LiveQualityProbeError, match="scenario_selection_required"):
            await probe.run_live_quality_gate(
                RuntimePaths.from_home(tmp_path),
                scenario_ids=scenario_ids,
            )

    import asyncio

    asyncio.run(run())
    assert preflight_called is False
    assert run_called is False


def test_cli_selection_error_is_not_run_and_does_not_call_provider(tmp_path: Path, monkeypatch):
    probe = _module()
    output = tmp_path / "quality.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "probe_live_minimax_agent_quality.py",
            "--live",
            "--traceusb-home",
            str(tmp_path / "TraceUSB"),
            "--output",
            str(output),
        ],
    )
    assert probe.main() == 2
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "not_run"
    assert payload["failure_codes"] == ["scenario_selection_required"]
    assert payload["semantic_evaluator_entered"] is False


def test_missing_fixture_is_checked_before_case_creation(monkeypatch, tmp_path: Path):
    probe = _module()
    missing_id = "missing_fixture"
    monkeypatch.setitem(
        probe.SCENARIOS,
        missing_id,
        {"directory": tmp_path / "does-not-exist", "files": (("missing.csv", "synthetic"),), "goal": "test"},
    )
    monkeypatch.setattr(probe, "_preflight", lambda _runtime: None)
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")

    async def run():
        result = await probe.run_live_quality_gate(runtime, scenario_ids=(missing_id,))
        assert result["status"] == "transport_failed"
        assert result["scenarios"][0]["case_cleanup"] is True
        assert list(runtime.cases_root.glob("CASE-*-LIVE-QUALITY-*")) == []

    import asyncio

    asyncio.run(run())


def test_import_failure_cleans_probe_case_and_projects_bounded_failure(monkeypatch, tmp_path: Path):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    shutdown_called = False

    class FakeRegistry:
        async def shutdown(self):
            nonlocal shutdown_called
            shutdown_called = True

    class FakeService:
        def __init__(self, **kwargs):
            self.registry = FakeRegistry()

    def fail_import(*args, **kwargs):
        raise RuntimeError("customer path and provider payload must not persist")

    monkeypatch.setattr(probe, "AgentRunApplicationService", FakeService)
    monkeypatch.setattr(probe, "import_file_as_evidence", fail_import)

    import asyncio

    result = asyncio.run(
        probe._run_scenario(
            runtime,
            scenario_id="independent_security_finding",
        )
    )
    assert shutdown_called is True
    assert result["case_cleanup"] is True
    assert result["semantic_evaluator_entered"] is False
    assert result["failure_guidance"]["code"] == probe.UNKNOWN_RUNTIME_FAILURE_CODE
    assert result["failure_guidance"]["outcome_unknown_tool_call_count"] == 0
    assert not list(runtime.cases_root.glob("CASE-*-LIVE-QUALITY-*"))


def test_runtime_failure_payload_contains_closed_guidance_counts():
    probe = _module()
    aggregate = SimpleNamespace(
        run=SimpleNamespace(status=RunStatus.INTERRUPTED, error_code="runtime_error"),
        tool_calls=[
            SimpleNamespace(tool_name="case_status_read", status=ToolCallStatus.COMPLETED),
            SimpleNamespace(tool_name="evidence_search", status=ToolCallStatus.OUTCOME_UNKNOWN),
        ],
    )
    payload = probe._runtime_failure_payload(
        scenario_id="independent_security_finding",
        case_id="CASE-SYNTHETIC",
        run_id="run-1",
        runtime_status=RunStatus.INTERRUPTED.value,
        classification=("transport_failed", ["runtime_error"]),
        aggregate=aggregate,
    )
    assert payload["automatic_retry"] is False
    assert payload["semantic_evaluator_entered"] is False
    assert payload["failure_guidance"]["durable_tool_call_count"] == 2
    assert payload["failure_guidance"]["completed_tool_call_count"] == 1
    assert payload["failure_guidance"]["outcome_unknown_tool_call_count"] == 1
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "customer path" not in serialized
    assert "provider payload" not in serialized


def test_cli_help_matches_exact_one_scenario_contract(monkeypatch, capsys):
    probe = _module()
    monkeypatch.setattr(sys, "argv", ["probe_live_minimax_agent_quality.py", "--help"])
    with pytest.raises(SystemExit) as error:
        probe.main()
    assert error.value.code == 0
    output = capsys.readouterr().out
    assert "exactly one selected synthetic scenario" in output
    assert "repeat for multiple scenarios" not in output


def test_constructor_failure_is_bounded_before_case_acceptance(monkeypatch, tmp_path: Path):
    probe = _module()

    class FailingService:
        def __init__(self, **kwargs):
            raise RuntimeError("provider payload and customer path")

    monkeypatch.setattr(probe, "AgentRunApplicationService", FailingService)
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")

    import asyncio

    result = asyncio.run(
        probe._run_scenario(runtime, scenario_id="independent_security_finding")
    )
    assert result["status"] == "transport_failed"
    assert result["run_id"] == ""
    assert result["tool_call_counts_authority"] == "pre_acceptance"
    assert result["failure_guidance"]["durable_tool_call_count"] == 0
    assert result["case_cleanup"] is True
    assert "provider payload" not in json.dumps(result, ensure_ascii=False)
    assert not list(runtime.cases_root.glob("CASE-*-LIVE-QUALITY-*"))


def test_invalid_acceptance_response_remains_pre_acceptance(monkeypatch, tmp_path: Path):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")

    class FakeRegistry:
        async def shutdown(self):
            return None

    class FakeService:
        def __init__(self, **kwargs):
            self.registry = FakeRegistry()

        async def start_run(self, *args, **kwargs):
            return {}

    monkeypatch.setattr(probe, "AgentRunApplicationService", FakeService)

    import asyncio

    result = asyncio.run(
        probe._run_scenario(runtime, scenario_id="independent_security_finding")
    )
    assert result["status"] == "transport_failed"
    assert result["failure_codes"] == ["run_acceptance_invalid"]
    assert result["run_id"] == ""
    assert result["runtime_status"] == "not_started"
    assert result["tool_call_counts_authority"] == "pre_acceptance"
    assert result["failure_guidance"]["durable_tool_call_count"] == 0
    assert result["case_cleanup"] is True


@pytest.mark.parametrize("reload_available", [True, False])
def test_poll_failure_preserves_run_id_and_count_authority(
    monkeypatch, tmp_path: Path, reload_available: bool
):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")

    class FakeRegistry:
        async def shutdown(self):
            return None

    class FakeService:
        def __init__(self, **kwargs):
            self.registry = FakeRegistry()

        async def start_run(self, *args, **kwargs):
            return {"run_id": "run-poll-fault"}

        def get_run(self, *args, **kwargs):
            raise RuntimeError("poll path and provider detail")

    aggregate = SimpleNamespace(
        run=SimpleNamespace(status=RunStatus.INTERRUPTED, error_code="runtime_error"),
        tool_calls=[
            SimpleNamespace(tool_name="case_status_read", status=ToolCallStatus.COMPLETED),
            SimpleNamespace(tool_name="evidence_search", status=ToolCallStatus.OUTCOME_UNKNOWN),
        ],
    )
    monkeypatch.setattr(probe, "AgentRunApplicationService", FakeService)
    monkeypatch.setattr(
        probe,
        "_best_effort_read_aggregate",
        lambda *args, **kwargs: aggregate if reload_available else None,
    )

    import asyncio

    result = asyncio.run(
        probe._run_scenario(
            runtime,
            scenario_id="independent_security_finding",
            soft_seconds=0.01,
            hard_seconds=0.01,
        )
    )
    assert result["status"] == "transport_failed"
    assert result["run_id"] == "run-poll-fault"
    assert result["case_cleanup"] is True
    if reload_available:
        assert result["tool_call_counts_authority"] == "durable_aggregate"
        assert result["failure_guidance"]["durable_tool_call_count"] == 2
        assert result["failure_guidance"]["outcome_unknown_tool_call_count"] == 1
    else:
        assert result["tool_call_counts_authority"] == "unavailable"
        assert result["failure_guidance"]["durable_tool_call_count"] is None
        assert result["failure_guidance"]["outcome_unknown_tool_call_count"] is None
    assert "poll path" not in json.dumps(result, ensure_ascii=False)
    assert not list(runtime.cases_root.glob("CASE-*-LIVE-QUALITY-*"))


@pytest.mark.parametrize(
    ("cleanup_fault", "expected_case_cleanup", "quality_status"),
    [
        ("shutdown", True, "completed_quality_pass"),
        ("shutdown", True, "completed_quality_fail"),
        ("case", False, "completed_quality_pass"),
        ("case", False, "completed_quality_fail"),
    ],
)
def test_shutdown_or_case_cleanup_fault_rebuilds_bounded_failure_artifact(
    monkeypatch,
    tmp_path: Path,
    cleanup_fault: str,
    expected_case_cleanup: bool,
    quality_status: str,
):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")

    class FakeRegistry:
        async def shutdown(self):
            if cleanup_fault == "shutdown":
                raise RuntimeError("customer path and provider payload")

    class FakeService:
        def __init__(self, **kwargs):
            self.registry = FakeRegistry()

        async def start_run(self, *args, **kwargs):
            return {"run_id": "run-cleanup-fault"}

        def get_run(self, *args, **kwargs):
            return {"terminal": True}

    aggregate = SimpleNamespace(
        run=SimpleNamespace(status=RunStatus.COMPLETED, error_code=""),
        tool_calls=[
            SimpleNamespace(tool_name="case_status_read", status=ToolCallStatus.COMPLETED),
            SimpleNamespace(tool_name="evidence_search", status=ToolCallStatus.OUTCOME_UNKNOWN),
        ],
    )
    monkeypatch.setattr(probe, "AgentRunApplicationService", FakeService)
    monkeypatch.setattr(probe, "_best_effort_read_aggregate", lambda *args, **kwargs: aggregate)
    monkeypatch.setattr(
        probe,
        "evaluate_agent_quality_gate",
        lambda *args, **kwargs: {"status": quality_status},
    )
    monkeypatch.setattr(
        probe,
        "_runtime_diagnostics_observation",
        lambda *args, **kwargs: _closed_runtime_observation(probe),
    )
    if cleanup_fault == "case":
        monkeypatch.setattr(probe, "_cleanup_case_workspace", lambda *args, **kwargs: False)

    import asyncio

    result = asyncio.run(
        probe._run_scenario(
            runtime,
            scenario_id="independent_security_finding",
            soft_seconds=0.01,
            hard_seconds=0.01,
        )
    )
    assert result["status"] == "transport_failed"
    assert result["failure_codes"] == [
        "runtime_shutdown_failed" if cleanup_fault == "shutdown" else "case_cleanup_failed"
    ]
    assert result["run_id"] == "run-cleanup-fault"
    assert result["tool_call_counts_authority"] == "durable_aggregate"
    assert result["failure_guidance"]["durable_tool_call_count"] == 2
    assert result["failure_guidance"]["completed_tool_call_count"] == 1
    assert result["failure_guidance"]["outcome_unknown_tool_call_count"] == 1
    assert result["automatic_retry"] is False
    assert result["semantic_evaluator_entered"] is False
    assert result["raw_provider_content_persisted"] is False
    assert result["secret_scan_passed"] is True
    assert result["case_cleanup"] is expected_case_cleanup
    serialized = json.dumps(result, ensure_ascii=False)
    assert "customer path" not in serialized
    assert "provider payload" not in serialized


@pytest.mark.parametrize("quality_status", ["completed_quality_pass", "completed_quality_fail"])
def test_quality_evaluator_sets_explicit_semantic_marker(
    monkeypatch, tmp_path: Path, quality_status: str
):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")

    class FakeRegistry:
        async def shutdown(self):
            return None

    class FakeService:
        def __init__(self, **kwargs):
            self.registry = FakeRegistry()

        async def start_run(self, *args, **kwargs):
            return {"run_id": "run-quality"}

        def get_run(self, *args, **kwargs):
            return {"terminal": True}

    aggregate = SimpleNamespace(
        run=SimpleNamespace(status=RunStatus.COMPLETED, error_code=""),
        tool_calls=[],
    )
    monkeypatch.setattr(probe, "AgentRunApplicationService", FakeService)
    monkeypatch.setattr(probe, "_best_effort_read_aggregate", lambda *args, **kwargs: aggregate)
    monkeypatch.setattr(
        probe,
        "evaluate_agent_quality_gate",
        lambda *args, **kwargs: {"status": quality_status},
    )
    monkeypatch.setattr(
        probe,
        "_runtime_diagnostics_observation",
        lambda *args, **kwargs: _closed_runtime_observation(probe),
    )

    import asyncio

    result = asyncio.run(
        probe._run_scenario(
            runtime,
            scenario_id="independent_security_finding",
            soft_seconds=0.01,
            hard_seconds=0.01,
        )
    )
    assert result["status"] == quality_status
    assert result["semantic_evaluator_entered"] is True
    assert result["tool_call_counts_authority"] == "durable_aggregate"
    assert result["case_cleanup"] is True
    assert result["automatic_retry"] is False
    assert result["raw_provider_content_persisted"] is False
    assert result["secret_scan_passed"] is True
    assert result["runtime_event_observation_state"] == "closed"


def test_probe_execution_factory_injects_gateway_and_runtime_diagnostics(
    monkeypatch, tmp_path: Path
):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    captured = {}

    class FakeExecution:
        def __init__(self, *args, **kwargs):
            captured.update(kwargs)

    class FakeRegistry:
        async def shutdown(self):
            return None

    class FakeService:
        def __init__(self, **kwargs):
            self.registry = FakeRegistry()
            self.execution_factory = kwargs["execution_factory"]

        async def start_run(self, runtime_paths, **kwargs):
            self.execution_factory(
                runtime_paths,
                case_id=kwargs["case_id"],
                user_message=kwargs["user_message"],
            )
            runtime_diagnostics = captured["runtime_event_diagnostics"]
            runtime_diagnostics.record_event_seen(1, "turn_completed")
            runtime_diagnostics.record_projector_accepted("turn_completed")
            runtime_diagnostics.record_terminal_observed()
            runtime_diagnostics.close("turn_terminal")
            gateway_diagnostics = captured["gateway_diagnostics"]
            handle = gateway_diagnostics.begin_request()
            gateway_diagnostics.record_provider_event(handle, "message_start")
            gateway_diagnostics.finish(handle, "completed")
            return {"run_id": "run-injected-observers"}

        def get_run(self, *args, **kwargs):
            return {"terminal": True}

    aggregate = SimpleNamespace(
        run=SimpleNamespace(status=RunStatus.COMPLETED, error_code=""),
        tool_calls=[],
    )
    monkeypatch.setattr(probe, "AgentRuntimeExecution", FakeExecution)
    monkeypatch.setattr(probe, "AgentRunApplicationService", FakeService)
    monkeypatch.setattr(
        probe, "_best_effort_read_aggregate", lambda *args, **kwargs: aggregate
    )
    monkeypatch.setattr(
        probe,
        "evaluate_agent_quality_gate",
        lambda *args, **kwargs: {
            "schema_version": "traceusb.live_minimax_agent_quality.v1",
            "status": "completed_quality_fail",
            "scenario_id": "independent_security_finding",
            "failure_codes": ["synthetic_quality_fail"],
        },
    )

    import asyncio

    result = asyncio.run(
        probe._run_scenario(
            runtime,
            scenario_id="independent_security_finding",
            soft_seconds=0.01,
            hard_seconds=0.01,
        )
    )
    assert isinstance(captured["gateway_diagnostics"], probe.MiniMaxGatewayDiagnostics)
    assert isinstance(
        captured["runtime_event_diagnostics"], probe.RuntimeEventStreamDiagnostics
    )
    assert result["provider_called"] is True
    assert result["runtime_event_observation_state"] == "closed"
    assert result["runtime_event_diagnostics_valid"] is True


def test_bounded_model_terminal_is_evaluated_as_quality_not_transport_failure():
    probe = _module()
    aggregate = SimpleNamespace(
        run=SimpleNamespace(status=RunStatus.MAX_STEPS_REACHED, error_code=""),
        tool_calls=[object()] * 10,
    )
    assert probe._classify_terminal_runtime_failure(aggregate) is None
