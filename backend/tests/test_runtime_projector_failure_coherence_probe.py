from __future__ import annotations

import json
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.probe_runtime_projector_failure_coherence import (  # noqa: E402
    SCHEMA_VERSION,
    build_probe,
)


def test_projector_failure_coherence_probe_is_provider_free_and_bounded():
    result = build_probe()

    assert result["schema_version"] == SCHEMA_VERSION
    assert result["status"] == "pass"
    assert result["synthetic_input_only"] is True
    assert result["provider_called"] is False
    assert result["executes_commands"] is False
    assert result["automatic_retry"] is False
    assert result["production_enablement"] is False
    assert result["production_policy"] == "REJECT"
    assert result["runtime_registry_tool_count"] == 42
    assert result["live_root_cause"] == "undetermined_from_bounded_v1"

    scenarios = {item["scenario"]: item for item in result["scenarios"]}
    assert set(scenarios) == {
        "same_millisecond_checkpoint",
        "projector_failure_after_outcome_unknown",
        "stale_owner_failure_refinement",
    }
    checkpoint = scenarios["same_millisecond_checkpoint"]
    assert checkpoint["distinct_item_advanced"] is True
    assert checkpoint["distinct_item_conflict_observed"] is False
    assert checkpoint["same_item_mutation_rejected"] is True
    assert checkpoint["same_item_original_checkpoint_preserved"] is True

    coherence = scenarios["projector_failure_after_outcome_unknown"]
    assert coherence["runtime_closure_reason"] == "projector_error"
    assert coherence["runtime_server_failure_code"] == "runtime_event_stream_failed"
    assert coherence["durable_run_code_after_refinement"] == (
        "runtime_event_stream_failed"
    )
    assert coherence["failure_guidance_code"] == "runtime_event_stream_failed"
    assert coherence["failure_code_coherent"] is True
    assert coherence["outcome_unknown_no_replay"] is True
    assert coherence["terminal_artifact_absent"] is True

    stale = scenarios["stale_owner_failure_refinement"]
    assert stale["stale_owner_rejected"] is True
    assert stale["durable_state_unchanged"] is True

    serialized = json.dumps(result, ensure_ascii=False, sort_keys=True)
    for marker in (
        "CASE-",
        "AGRUN-",
        "AGSTEP-",
        "AGTC-",
        "MiniMax_API_KEY",
        "provider_payload",
        "raw_content",
        "stdout",
        "stderr",
    ):
        assert marker not in serialized
