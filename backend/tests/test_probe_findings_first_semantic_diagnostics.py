from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "probe_findings_first_semantic_diagnostics.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "probe_findings_first_semantic_diagnostics", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_probe_is_provider_free_bounded_and_deterministic(tmp_path: Path):
    module = _module()
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    result = module.probe(first)
    module.probe(second)
    assert result["status"] == "pass"
    assert result["provider_called"] is False
    assert result["registry_tool_count"] == 42
    assert result["registry_exact_42"] is True
    assert result["production_policy"] == "REJECT"
    assert result["side_effects"] == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_commands": False,
    }
    assert first.read_bytes() == second.read_bytes()
    serialized = first.read_text(encoding="utf-8")
    for forbidden in (
        module.ACCEPTED_TEXT,
        module.REJECTED_TEXT,
        module.UNKNOWN_WARNING,
        module.SECRET_VALUE,
        module.ABSOLUTE_PATH,
        "SENSITIVE-CORRUPT-PROJECTION",
        "AGCLAIM-SYNTHETIC",
        "EV-SYNTHETIC",
        "AUD-SYNTHETIC",
        "call-claim",
        "call-source",
    ):
        assert forbidden not in serialized
    assert json.loads(serialized) == result
