from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "probe_minimax_gateway_diagnostics.py"


def _module():
    spec = importlib.util.spec_from_file_location("probe_minimax_gateway_diagnostics", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_deterministic_gateway_diagnostics_probe_is_provider_free_and_bounded():
    probe = _module()
    payload = asyncio.run(probe._run())

    assert payload["status"] == "pass"
    assert payload["external_provider_called"] is False
    assert payload["registry_exact"] is True
    assert payload["registry_tool_count"] == 42
    assert payload["production_policy_is_reject"] is True
    assert payload["observer_parity"] is True
    assert payload["observer_primitive_boundary"] is True
    assert payload["overflow_boundary"] is True
    assert payload["unclosed_boundary"] is True
    assert all(item["status"] == "pass" for item in payload["scenarios"])
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    assert "synthetic-provider-raw" not in serialized
    assert "MiniMax_API_KEY" not in serialized
    assert "provider payload" not in serialized
