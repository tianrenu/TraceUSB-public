from __future__ import annotations

import asyncio
from pathlib import Path
import sys

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import probe_runtime_durable_persistence_fault as probe  # noqa: E402


@pytest.mark.parametrize("fault", probe.FAULTS)
def test_durable_persistence_fault_matrix_is_bounded_and_recoverable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fault: str,
):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    monkeypatch.setenv(probe.TEST_PROVIDER_ENV, probe._provider_script())
    case_id = f"CASE-20260810-PERSISTENCE-UNIT-{fault.upper()}"
    runtime = probe._runtime_home(tmp_path, case_id)

    result = asyncio.run(probe._run_scenario(runtime, case_id, fault))

    assert probe._validate(result), result
    assert result["provider_called"] is False
    assert result["raw_exception_persisted"] is False
    assert result["case_removed"] is True
