from __future__ import annotations

from pathlib import Path
import sys

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import probe_runtime_owner_lease_persistence_recovery as probe  # noqa: E402


@pytest.mark.parametrize(
    "scenario",
    [
        probe._scenario_takeover_and_stale_fence,
        probe._scenario_startup_recovery_retry,
    ],
)
def test_owner_lease_persistence_recovery_composition_is_fail_closed(
    tmp_path: Path,
    scenario,
):
    result = scenario(tmp_path)
    assert probe._validate(result), result
    assert result["provider_called"] is False
    assert result["raw_exception_persisted"] is False
    assert result["case_removed"] is True


def test_startup_recovery_store_failure_is_bounded_and_retryable(tmp_path: Path):
    case_id = "CASE-20260810-OWNER-APPLICATION-RECOVERY"
    runtime = probe._runtime_home(tmp_path, case_id)
    store = probe.RecoveryFaultStore(runtime, recovery_fail_once=True)
    run, _lease, _tool_call_id, _expiry = probe._seed_expired_run(
        runtime,
        case_id,
        store=store,
    )
    service = probe.AgentRunApplicationService()
    try:
        with probe._patched_store(store):
            assert service.recover_expired_owners(runtime) == []
            failed = store.get_run(case_id, run.run_id).run
            assert failed.owner_instance_id
            assert failed.status.value == "running"
            assert service.recover_expired_owners(runtime) == [run.run_id]
            recovered = store.get_run(case_id, run.run_id).run
            assert recovered.owner_instance_id == ""
            assert recovered.status.value == "interrupted"
            assert service.recover_expired_owners(runtime) == []
    finally:
        import shutil

        shutil.rmtree(runtime.case_dir(case_id), ignore_errors=True)
