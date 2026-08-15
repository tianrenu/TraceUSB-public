"""Run the serial-read compatibility candidate's deterministic fixture matrix.

This is a test-only oracle probe.  It deliberately does not call MiniMax, start
the production Gateway, create durable batch state, or claim that compatibility
is enabled.  Its output is a bounded candidate evidence artifact consumed by
focused tests and release-hardening review.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from app.core.paths import RuntimePaths  # noqa: E402
from app.services.investigation_tools import (  # noqa: E402
    DURABLE_TOOL_VERSION,
    InvestigationToolRegistry,
)
from app.services.serial_read_batch_policy import (  # noqa: E402
    derive_read_only_provider_aliases,
)
from serial_read_batch_reliability_fixture import reliability_matrix  # noqa: E402


SCHEMA_VERSION = "traceusb.serial_read_batch_reliability_probe.v1"
EXPECTED_SCENARIOS = {
    "happy_two_read",
    "malformed_json",
    "duplicate_json_key",
    "non_finite_json",
    "duplicate_index",
    "duplicate_call_id",
    "unknown_alias",
    "mixed_read_write",
    "count_exceeds_two",
    "truncated",
    "stop_reason_mismatch",
    "cancel_during_buffer",
    "timeout_during_buffer",
}


def _registry_provider_aliases() -> tuple[str, str, int]:
    """Derive the fixture aliases from the actual Registry, not a duplicate list."""

    registry = InvestigationToolRegistry(
        RuntimePaths.from_home(ROOT / "build" / "agent-runtime" / "serial-read-oracle-home")
    )
    read_aliases = sorted(derive_read_only_provider_aliases(registry.manifest()))
    write_aliases: list[str] = []
    for manifest in registry.manifest():
        alias = f"mcp__traceusb__{manifest.name}"
        if manifest.category.value == "command":
            write_aliases.append(alias)
    if not read_aliases or not write_aliases:
        raise RuntimeError("actual Registry has no read-only or command alias")
    return read_aliases[0], write_aliases[0], len(read_aliases)


def run_probe() -> dict[str, Any]:
    read_tool, write_tool, read_tool_count = _registry_provider_aliases()
    registry = InvestigationToolRegistry(
        RuntimePaths.from_home(ROOT / "build" / "agent-runtime" / "serial-read-oracle-home")
    )

    def validate_arguments(provider_name: str, arguments: dict[str, Any]) -> None:
        prefix = "mcp__traceusb__"
        if not provider_name.startswith(prefix):
            raise ValueError("provider alias outside registry")
        registry.validate(
            provider_name[len(prefix) :],
            DURABLE_TOOL_VERSION,
            arguments,
        )

    observations = [
        item.as_dict()
        for item in reliability_matrix(
            read_tool=read_tool,
            write_tool=write_tool,
            argument_validator=validate_arguments,
        )
    ]
    happy = [item for item in observations if item["scenario"] == "happy_two_read"]
    invalid = [item for item in observations if item["scenario"] != "happy_two_read"]
    scenario_set_exact = {item["scenario"] for item in observations} == EXPECTED_SCENARIOS
    all_invalid_no_emit = all(
        item["status"] in {"reject", "cancelled", "timed_out"}
        and item["downstream_event_count"] == 0
        for item in invalid
    )
    happy_valid = (
        len(happy) == 1
        and happy[0]["status"] == "pass"
        and happy[0]["provider_tool_call_count"] == 2
        and happy[0]["ordered_call_ids"] == ["call-1", "call-2"]
        and happy[0]["downstream_event_count"] == 8
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "pass" if happy_valid and all_invalid_no_emit else "fail",
        "synthetic_input_only": True,
        "production_gateway_modified": True,
        "shared_validation_predicate": True,
        "server_policy_default": "reject",
        "deferred_emission_candidate": True,
        "compatibility_enabled": False,
        "durable_batch_schema_added": False,
        "provider_request_count": 0,
        "mcp_handler_count": 0,
        "durable_tool_call_count": 0,
        "registry_read_only_tool_count": read_tool_count,
        "registry_read_provider_alias": read_tool,
        "registry_write_provider_alias": write_tool,
        "scenario_set_exact": scenario_set_exact,
        "happy_order_and_emission_exact": happy_valid,
        "happy_two_read_valid": happy_valid,
        "invalid_cases_reject_before_emission": all_invalid_no_emit,
        "observations": observations,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-json", type=Path, required=True)
    args = parser.parse_args()
    result = run_probe()
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"serial_read_reliability_status={result['status']}")
    print(f"serial_read_reliability_output={args.output_json.resolve()}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
