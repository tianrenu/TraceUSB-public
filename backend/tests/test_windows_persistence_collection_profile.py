from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.action_policy import ActionRiskTier, assess_windows_command
from app.services.parsers.persistence import (
    parse_run_keys_text,
    parse_wmi_persistence_json,
)
from app.services.windows_persistence_collection import (
    WindowsPersistenceCollectionError,
    parse_windows_persistence_collector_output,
)
from app.services.windows_persistence_collection_profile import (
    WINDOWS_PERSISTENCE_COLLECTOR_OUTPUT_SCHEMA,
    WINDOWS_PERSISTENCE_COLLECTOR_PROFILES,
)


def _payload(collector: str) -> dict:
    rows = {
        "scheduled_tasks": [
            {
                "TaskName": "CacheUpdate",
                "TaskPath": "\\Synthetic\\",
                "Action": (
                    '"C:\\Users\\analyst\\AppData\\Roaming\\cache.exe" --task'
                ),
                "RunAsUser": "SYSTEM",
                "Author": "Synthetic Lab",
                "State": "Ready",
                "RunLevel": "Highest",
                "LogonType": "ServiceAccount",
                "ActionCount": 1,
                "TriggerCount": 1,
            }
        ],
        "startup_commands": [
            {
                "Name": "SyntheticUpdater",
                "Command": (
                    "C:\\Users\\analyst\\AppData\\Roaming\\updater.exe --silent"
                ),
                "Location": (
                    "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run"
                ),
                "User": "WIN-SYNTHETIC\\analyst",
                "UserSID": "S-1-5-21-1000",
            }
        ],
        "run_keys": [
            {
                "KeyPath": (
                    "HKEY_USERS\\S-1-5-21-1000\\Software\\Microsoft\\Windows"
                    "\\CurrentVersion\\RunOnce"
                ),
                "Name": "SyntheticBeacon",
                "ValueType": "String",
                "Data": (
                    "powershell.exe -NoProfile -File "
                    "C:\\Users\\analyst\\AppData\\Roaming\\beacon.ps1"
                ),
                "UserSID": "S-1-5-21-1000",
            }
        ],
        "wmi_persistence": [
            {
                "Kind": "consumer",
                "Namespace": "root\\subscription",
                "Name": "SyntheticConsumer",
                "ConsumerType": "CommandLineEventConsumer",
                "Query": "",
                "QueryLanguage": "",
                "EventNamespace": "",
                "CommandLineTemplate": (
                    "C:\\Users\\analyst\\AppData\\Roaming\\consumer.exe"
                ),
                "ExecutablePath": (
                    "C:\\Users\\analyst\\AppData\\Roaming\\consumer.exe"
                ),
                "ScriptingEngine": "",
                "ScriptText": "",
                "FilterRef": "",
                "ConsumerRef": "",
            }
        ],
    }[collector]
    profile = next(
        item
        for item in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
        if item.collector == collector
    )
    return {
        "schema_version": WINDOWS_PERSISTENCE_COLLECTOR_OUTPUT_SCHEMA,
        "collector": collector,
        "host_name": "WIN-SYNTHETIC",
        "observed_at": "2026-07-29T06:00:00.0000000Z",
        "row_limit": profile.row_limit,
        "row_count": len(rows),
        "has_more": False,
        "rows": rows,
    }


def test_persistence_collection_profiles_are_exact_auto_collect() -> None:
    assert [
        item.collector for item in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
    ] == [
        "scheduled_tasks",
        "startup_commands",
        "run_keys",
        "wmi_persistence",
    ]
    assert len(
        {
            item.collection_id
            for item in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES
        }
    ) == 4
    for profile in WINDOWS_PERSISTENCE_COLLECTOR_PROFILES:
        assessment = assess_windows_command(
            profile.command_text,
            "powershell",
        )
        assert assessment.risk_tier is ActionRiskTier.AUTO_COLLECT
        assert assessment.vetted_collection_id == profile.collection_id
        assert 0 < profile.row_limit <= 10_000
        assert len(profile.command_text) < 32_768


@pytest.mark.parametrize(
    "profile",
    WINDOWS_PERSISTENCE_COLLECTOR_PROFILES,
    ids=lambda item: item.collector,
)
def test_strict_persistence_collector_parser_accepts_locked_envelope(
    tmp_path: Path,
    profile,
) -> None:
    path = tmp_path / f"{profile.collector}.json"
    path.write_text(
        json.dumps(_payload(profile.collector), ensure_ascii=False),
        encoding="utf-8",
    )
    parsed = parse_windows_persistence_collector_output(path, profile)
    assert parsed.collector == profile.collector
    assert parsed.host_name == "WIN-SYNTHETIC"
    assert parsed.row_limit == profile.row_limit
    assert parsed.row_count == 1
    assert parsed.has_more is False
    assert parsed.observed_at.endswith("+00:00")


def test_strict_persistence_collector_parser_rejects_contract_drift(
    tmp_path: Path,
) -> None:
    profile = WINDOWS_PERSISTENCE_COLLECTOR_PROFILES[0]
    invalid_payloads = []

    unknown_root = _payload(profile.collector)
    unknown_root["unexpected"] = True
    invalid_payloads.append(unknown_root)

    wrong_count = _payload(profile.collector)
    wrong_count["row_count"] = True
    invalid_payloads.append(wrong_count)

    unknown_row = _payload(profile.collector)
    unknown_row["rows"][0]["Unexpected"] = "value"
    invalid_payloads.append(unknown_row)

    too_long = _payload(profile.collector)
    too_long["rows"][0]["Action"] = "A" * 8193
    invalid_payloads.append(too_long)

    for index, payload in enumerate(invalid_payloads):
        path = tmp_path / f"invalid-{index}.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(WindowsPersistenceCollectionError):
            parse_windows_persistence_collector_output(path, profile)

    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text(
        (
            '{"schema_version":"traceusb.windows_persistence_collector_output.v1",'
            '"schema_version":"traceusb.windows_persistence_collector_output.v1"}'
        ),
        encoding="utf-8",
    )
    with pytest.raises(WindowsPersistenceCollectionError):
        parse_windows_persistence_collector_output(duplicate, profile)


def test_run_key_parser_accepts_legacy_text_and_canonical_json() -> None:
    legacy = (
        "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\n"
        "    Legacy    REG_SZ    C:\\Synthetic\\legacy.exe\n"
    )
    legacy_records = parse_run_keys_text(legacy, "EV-LEGACY")
    assert legacy_records[0]["name"] == "Legacy"
    assert legacy_records[0]["command"] == "C:\\Synthetic\\legacy.exe"

    canonical = json.dumps(_payload("run_keys")["rows"])
    records = parse_run_keys_text(canonical, "EV-CANONICAL")
    assert records[0]["kind"] == "run_key"
    assert records[0]["name"] == "SyntheticBeacon"
    assert records[0]["command"].startswith("powershell.exe")
    assert records[0]["location"].startswith("HKEY_USERS\\")


def test_wmi_persistence_parser_keeps_observation_semantics() -> None:
    rows = _payload("wmi_persistence")["rows"]
    rows.extend(
        [
            {
                **rows[0],
                "Kind": "filter",
                "Name": "SyntheticFilter",
                "ConsumerType": "",
                "Query": (
                    "SELECT * FROM __InstanceCreationEvent WITHIN 60 "
                    "WHERE TargetInstance ISA 'Win32_Process'"
                ),
                "CommandLineTemplate": "",
                "ExecutablePath": "",
            },
            {
                **rows[0],
                "Kind": "binding",
                "Name": "",
                "ConsumerType": "",
                "CommandLineTemplate": "",
                "ExecutablePath": "",
                "FilterRef": (
                    '__EventFilter.Name="SyntheticFilter"'
                ),
                "ConsumerRef": (
                    'CommandLineEventConsumer.Name="SyntheticConsumer"'
                ),
            },
        ]
    )
    records = parse_wmi_persistence_json(json.dumps(rows), "EV-WMI")
    assert [item["kind"] for item in records] == [
        "wmi_event_consumer",
        "wmi_event_filter",
        "wmi_filter_consumer_binding",
    ]
    assert records[0]["path"].endswith("consumer.exe")
    assert records[0]["source"] == "windows_wmi_persistence"
    assert records[1]["command"].startswith("SELECT *")
    assert records[2]["command"].startswith("CommandLineEventConsumer")


@pytest.mark.parametrize(
    "payload",
    [
        {},
        [{"Kind": "consumer"}],
        [{**_payload("wmi_persistence")["rows"][0], "Unexpected": ""}],
        [{**_payload("wmi_persistence")["rows"][0], "Kind": "unknown"}],
        [
            {
                **_payload("wmi_persistence")["rows"][0],
                "Namespace": "root\\cimv2",
            }
        ],
        [
            {
                **_payload("wmi_persistence")["rows"][0],
                "CommandLineTemplate": 7,
            }
        ],
        [None],
    ],
)
def test_wmi_persistence_parser_rejects_noncanonical_structure(payload) -> None:
    with pytest.raises(ValueError):
        parse_wmi_persistence_json(json.dumps(payload), "EV-WMI-INVALID")


def test_wmi_persistence_parser_rejects_duplicate_json_keys() -> None:
    row = json.dumps(_payload("wmi_persistence")["rows"][0])
    duplicate = (
        "["
        + row[:-1]
        + ',"Kind":"consumer"}'
        + "]"
    )
    with pytest.raises(ValueError, match="duplicate JSON key"):
        parse_wmi_persistence_json(duplicate, "EV-WMI-DUPLICATE")
