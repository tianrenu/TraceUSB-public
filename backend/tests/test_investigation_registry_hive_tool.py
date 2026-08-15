from __future__ import annotations

import struct
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import ToolCallStatus, ToolCategory
from app.services.cases import create_case_workspace
from app.services.investigation_tools import (
    DURABLE_TOOL_VERSION,
    InvestigationToolRegistry,
    ToolInputInvalid,
)
from app.services.log_import import import_evidence_path
from app.services.registry_hive_profile import (
    REGISTRY_HIVE_ANALYSIS_SCHEMA,
    REGISTRY_HIVE_TOOL_NAME,
)
from app.services.registry_toolpack import RegistryToolPackUnavailable


CASE_ID = "CASE-20260730-REGISTRY-TOOL"


def _header() -> bytes:
    value = bytearray(4096)
    value[0:4] = b"regf"
    struct.pack_into("<I", value, 0x4, 7)
    struct.pack_into("<I", value, 0x8, 7)
    struct.pack_into("<I", value, 0x14, 1)
    struct.pack_into("<I", value, 0x18, 5)
    struct.pack_into("<I", value, 0x1C, 0)
    struct.pack_into("<I", value, 0x20, 1)
    checksum = 0
    for offset in range(0, 0x1FC, 4):
        checksum ^= struct.unpack_from("<I", value, offset)[0]
    struct.pack_into("<I", value, 0x1FC, checksum or 1)
    return bytes(value)


def _runtime(tmp_path: Path, *, source_type: str = "registry_hive"):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "Registry Tool", "Synthetic lab")
    source = tmp_path / "NTUSER.DAT"
    source.write_bytes(_header())
    imported = import_evidence_path(runtime, CASE_ID, source, source_type)
    return runtime, imported


def _analysis(evidence_id: str) -> dict:
    return {
        "schema_version": REGISTRY_HIVE_ANALYSIS_SCHEMA,
        "requested_evidence_ids": [evidence_id],
        "consumed_evidence_ids": [evidence_id],
        "requested_key_paths": ["@ROOT"],
        "engine": {
            "name": "python-registry",
            "commit": "e649a288b8c62e341eee4a6b95a1337a41c1c163",
            "pack_manifest_sha256": "1" * 64,
            "helper_sha256": "2" * 64,
        },
        "hive": {
            "hive_type": "ntuser.dat",
            "base_hive_may_be_stale_or_inconsistent": False,
            "transaction_logs_applied": False,
        },
        "keys": [
            {
                "requested_path": "@ROOT",
                "found": True,
                "direct_subkeys": ["Software"],
                "values": [],
            }
        ],
        "ioc_candidates": [],
        "coverage": {
            "transaction_logs_applied": False,
            "source_tool_call_id": "TC-REGISTRY-1",
        },
        "limitations": ["Registry observations are advisory."],
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "persistence_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "network_used": False,
        "raw_hive_not_returned": True,
        "raw_binary_values_not_returned": True,
        "host_path_not_returned": True,
        "internal_hive_path_not_returned": True,
        "missing_key_is_not_absence_proof": True,
        "registry_observation_is_not_malware_verdict": True,
    }


def test_registry_hive_tool_manifest_and_strict_input(tmp_path: Path) -> None:
    runtime, _ = _runtime(tmp_path)
    registry = InvestigationToolRegistry(runtime)
    manifest = next(
        item for item in registry.manifest() if item.name == REGISTRY_HIVE_TOOL_NAME
    )

    assert manifest.version == DURABLE_TOOL_VERSION
    assert manifest.category == ToolCategory.COMMAND
    assert manifest.side_effects.executes_command is True
    assert manifest.side_effects.writes_case_db is False
    assert manifest.side_effects.writes_files is False
    assert manifest.side_effects.writes_audit is False

    valid = registry.validate(
        REGISTRY_HIVE_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        {"evidence_id": "EV-20260730-0001", "key_paths": ["@ROOT"]},
    )
    assert valid.key_paths == ["@ROOT"]

    for invalid in (
        {"evidence_id": "EV-20260730-0001", "key_paths": []},
        {
            "evidence_id": "EV-20260730-0001",
            "key_paths": ["@ROOT"],
            "path": r"C:\Users\Default\NTUSER.DAT",
        },
        {
            "evidence_id": "EV-20260730-0001",
            "key_paths": ["@ROOT"],
            "python": "python.exe",
        },
        {
            "evidence_id": "EV-20260730-0001",
            "key_paths": ["Software", "software"],
        },
    ):
        with pytest.raises(ToolInputInvalid):
            registry.validate(
                REGISTRY_HIVE_TOOL_NAME,
                DURABLE_TOOL_VERSION,
                invalid,
            )


def test_registry_hive_tool_returns_bounded_no_fact_projection(
    tmp_path: Path,
    monkeypatch,
) -> None:
    runtime, imported = _runtime(tmp_path)
    registry = InvestigationToolRegistry(runtime)
    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_registry_hive_scoped",
        lambda *_args, **_kwargs: _analysis(imported.evidence_id),
    )
    request = registry.validate(
        REGISTRY_HIVE_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        {"evidence_id": imported.evidence_id, "key_paths": ["@ROOT"]},
    )

    outcome = registry.execute(
        REGISTRY_HIVE_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        CASE_ID,
        request,
        runtime_tool_call_id="TC-REGISTRY-1",
        runtime_secret_values=("must-not-leak",),
    )

    assert outcome.status == ToolCallStatus.COMPLETED
    assert outcome.evidence_refs == [imported.evidence_id]
    assert outcome.details["schema_version"] == REGISTRY_HIVE_ANALYSIS_SCHEMA
    assert outcome.details["confirmed_fact"] is False
    assert outcome.details["persistence_confirmed"] is False
    assert outcome.details["incident_attribution"] is False
    assert outcome.details["host_path_not_returned"] is True
    assert "must-not-leak" not in str(outcome)


def test_registry_hive_tool_maps_pack_missing_to_blocked(
    tmp_path: Path,
    monkeypatch,
) -> None:
    runtime, imported = _runtime(tmp_path)
    registry = InvestigationToolRegistry(runtime)

    def unavailable(*_args, **_kwargs):
        raise RegistryToolPackUnavailable(
            "registry_tool_pack_unavailable",
            "host path must not escape",
        )

    monkeypatch.setattr(
        "app.services.investigation_tools.analyze_registry_hive_scoped",
        unavailable,
    )
    request = registry.validate(
        REGISTRY_HIVE_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        {"evidence_id": imported.evidence_id, "key_paths": ["@ROOT"]},
    )
    outcome = registry.execute(
        REGISTRY_HIVE_TOOL_NAME,
        DURABLE_TOOL_VERSION,
        CASE_ID,
        request,
        runtime_tool_call_id="TC-REGISTRY-2",
    )

    assert outcome.status == ToolCallStatus.BLOCKED
    assert outcome.error_code == "registry_tool_pack_unavailable"
    assert "host path must not escape" not in str(outcome)
    assert outcome.details["confirmed_fact"] is False
