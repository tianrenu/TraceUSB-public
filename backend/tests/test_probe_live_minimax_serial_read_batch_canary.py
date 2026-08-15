from __future__ import annotations

import importlib.util
from pathlib import Path

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "probe_live_minimax_serial_read_batch_canary.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "probe_live_minimax_serial_read_batch_canary", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cleanup_case_workspace_handles_runtime_rollout_tree(tmp_path: Path):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case_id = "CASE-20260809-LIVE-SERIAL-CLEANUP"
    create_case_workspace(runtime, case_id, "cleanup fixture", "synthetic")

    rollout_dir = (
        runtime.case_dir(case_id)
        / "r"
        / ("A" * 40)
        / "c"
        / "sessions"
        / "2026"
        / "08"
        / "09"
    )
    rollout_file = rollout_dir / ("rollout-" + "B" * 80 + ".jsonl")
    io_path(rollout_dir).mkdir(parents=True, exist_ok=True)
    io_path(rollout_file).write_text("synthetic", encoding="utf-8")

    assert probe._cleanup_case_workspace(runtime, case_id) is True
    assert not io_path(runtime.case_dir(case_id)).exists()


def test_cleanup_case_workspace_is_idempotent_for_missing_case(tmp_path: Path):
    probe = _module()
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    assert probe._cleanup_case_workspace(
        runtime, "CASE-20260809-LIVE-SERIAL-MISSING"
    ) is True


def test_bounded_exception_code_does_not_persist_exception_detail():
    probe = _module()

    class ProviderFailure(RuntimeError):
        code = "provider_transport_error"

    assert probe._bounded_exception_code(ProviderFailure("secret detail")) == (
        "provider_transport_error"
    )
    assert probe._bounded_exception_code(RuntimeError("secret detail")) == (
        "RuntimeError"
    )
