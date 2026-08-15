from __future__ import annotations

import json
from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import GraphEdgeRecord, GraphNodeRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.case_read import list_audit_events
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.evtx_events import (
    EVTX_CONVERSION_SCRIPT,
    EVTX_CONVERTER_NAME,
    EvtxConversionResult,
    _run_get_winevent_converter,
    parse_evtx_event_evidence,
)
from app.services.windows_events import (
    WINDOWS_EVENT_PARSER_NAME,
    WindowsEventParseError,
    _authentication_failure_burst_analysis,
    _authentication_failure_then_success_analysis,
    _authentication_status_semantic,
    _normalize_authentication_field,
    analyze_windows_event_authentication_rows,
    analyze_windows_events_scoped,
    normalize_windows_event_rows,
    parse_windows_event_evidence,
)


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = (
    ROOT
    / "samples"
    / "scenarios"
    / "multi-hop-trace-001"
    / "14_windows_security_events.json"
)


def _failure_observation(
    index: int,
    event_time: str,
    *,
    source_ip: str | None = "203.0.113.10",
    target_user: str | None = "synthetic-user",
    evidence_id: str = "EV-SYNTHETIC-AUTH",
    category: str = "authentication_failure",
    time_uncertain: bool = False,
    computer: str = "TRACEUSB-AUTH-SYNTHETIC",
) -> dict:
    record_uid = f"synthetic-record-{index}"
    observation_id = "WEAUTH-" + __import__("hashlib").sha256(
        f"{record_uid}\x1f{category}".encode("utf-8")
    ).hexdigest()[:20].upper()
    details = {}
    if source_ip is not None:
        details["source_ip"] = source_ip
    if target_user is not None:
        details["target_user"] = target_user
    return {
        "observation_id": observation_id,
        "category": category,
        "record_anchor": {
            "evidence_id": evidence_id,
            "record_uid": record_uid,
            "event_time": event_time,
            "time_uncertain": time_uncertain,
            "event_id": 4625 if category == "authentication_failure" else 4624,
            "channel": "Security",
            "provider": "Microsoft-Windows-Security-Auditing",
            "computer": computer,
        },
        "details": details,
    }


def test_authentication_failure_then_success_uses_strict_300_second_context():
    observations = [
        _failure_observation(0, "2026-08-15T00:00:00Z"),
        _failure_observation(1, "2026-08-15T00:01:00Z"),
        _failure_observation(2, "2026-08-15T00:02:00Z"),
        _failure_observation(
            3,
            "2026-08-15T00:05:00Z",
            category="authentication_success",
        ),
    ]

    result = _authentication_failure_then_success_analysis(
        observations,
        source_observations_complete=True,
    )

    assert result["schema_version"] == (
        "traceusb.windows_authentication_failure_then_success_candidates.v1"
    )
    assert result["candidate_count"] == 1
    candidate = result["candidates"][0]
    assert candidate["target_computer"] == "TRACEUSB-AUTH-SYNTHETIC"
    assert candidate["source_ip"] == "203.0.113.10"
    assert candidate["target_user"] == "synthetic-user"
    assert candidate["failure_count"] == 3
    assert candidate["lookback_duration_seconds"] == 300
    assert candidate["supporting_observation_ids"][-1] == (
        observations[-1]["observation_id"]
    )
    assert candidate["advisory"] is True
    assert candidate["confirmed_fact"] is False
    assert result["strictly_ordered"] is True
    assert result["same_target_context_required"] is True
    assert result["scan_complete"] is True


def test_authentication_failure_then_success_excludes_301_and_same_timestamp():
    outside = [
        _failure_observation(0, "2026-08-15T00:00:00Z"),
        _failure_observation(1, "2026-08-15T00:01:00Z"),
        _failure_observation(2, "2026-08-15T00:02:00Z"),
        _failure_observation(
            3,
            "2026-08-15T00:05:01Z",
            category="authentication_success",
        ),
    ]
    same_time = [
        _failure_observation(index + 10, "2026-08-15T01:00:00Z")
        for index in range(3)
    ] + [
        _failure_observation(
            20,
            "2026-08-15T01:00:00Z",
            category="authentication_success",
        )
    ]

    outside_result = _authentication_failure_then_success_analysis(
        outside,
        source_observations_complete=True,
    )
    same_time_result = _authentication_failure_then_success_analysis(
        same_time,
        source_observations_complete=True,
    )

    assert outside_result["candidate_count"] == 0
    assert same_time_result["candidate_count"] == 0


def test_authentication_failure_then_success_requires_same_exact_context():
    failures = [
        _failure_observation(index, f"2026-08-15T00:00:0{index}Z")
        for index in range(3)
    ]
    mismatches = [
        _failure_observation(
            10,
            "2026-08-15T00:01:00Z",
            category="authentication_success",
            computer="TRACEUSB-OTHER-SYNTHETIC",
        ),
        _failure_observation(
            11,
            "2026-08-15T00:01:01Z",
            category="authentication_success",
            source_ip="203.0.113.11",
        ),
        _failure_observation(
            12,
            "2026-08-15T00:01:02Z",
            category="authentication_success",
            target_user="other-user",
        ),
    ]

    result = _authentication_failure_then_success_analysis(
        failures + mismatches,
        source_observations_complete=True,
    )

    assert result["candidate_count"] == 0
    assert result["eligible_observation_count"] == 6


def test_authentication_failure_then_success_duplicate_cannot_make_candidate():
    failure = _failure_observation(0, "2026-08-15T00:00:00Z")
    success = _failure_observation(
        1,
        "2026-08-15T00:01:00Z",
        category="authentication_success",
    )

    result = _authentication_failure_then_success_analysis(
        [failure, dict(failure), dict(failure), success],
        source_observations_complete=True,
    )

    assert result["duplicate_observation_id_count"] == 2
    assert result["candidate_count"] == 0
    assert result["scan_complete"] is False


def test_authentication_failure_then_success_bounds_support_and_candidates():
    failures = [
        _failure_observation(
            index,
            f"2026-08-15T00:00:{index:02d}Z",
        )
        for index in range(16)
    ]
    successes = [
        _failure_observation(
            100 + index,
            f"2026-08-15T00:01:{index:02d}Z",
            category="authentication_success",
        )
        for index in range(33)
    ]

    first = _authentication_failure_then_success_analysis(
        failures + successes,
        source_observations_complete=True,
    )
    second = _authentication_failure_then_success_analysis(
        list(reversed(failures + successes)),
        source_observations_complete=True,
    )

    assert first["candidate_count"] == 33
    assert first["returned_candidate_count"] == 32
    assert first["candidates_truncated"] is True
    assert first["scan_complete"] is False
    assert first["candidates"] == second["candidates"]
    assert all(
        len(item["supporting_observation_ids"]) == 16
        for item in first["candidates"]
    )
    assert all(
        item["supporting_observation_ids"][-1]
        in {success["observation_id"] for success in successes}
        for item in first["candidates"]
    )


def test_authentication_failure_bursts_use_three_overlapping_fixed_groups():
    observations = [
        _failure_observation(index, f"2026-08-15T00:0{index}:00Z")
        for index in range(3)
    ]

    result = _authentication_failure_burst_analysis(
        observations,
        source_observations_complete=True,
    )

    assert result["schema_version"] == (
        "traceusb.windows_authentication_failure_bursts.v1"
    )
    assert result["candidate_count"] == 3
    assert {item["group_type"] for item in result["candidates"]} == {
        "source_ip",
        "target_user",
        "source_ip_target_user",
    }
    assert all(item["event_count"] == 3 for item in result["candidates"])
    assert all(item["advisory"] is True for item in result["candidates"])
    assert all(item["confirmed_fact"] is False for item in result["candidates"])
    assert result["group_dimensions_overlap"] is True
    assert result["scan_complete"] is True


def test_authentication_failure_burst_fixed_window_includes_300_seconds_only():
    observations = [
        _failure_observation(0, "2026-08-15T00:00:00Z", target_user=None),
        _failure_observation(1, "2026-08-15T00:02:00Z", target_user=None),
        _failure_observation(2, "2026-08-15T00:05:00Z", target_user=None),
        _failure_observation(3, "2026-08-15T00:05:01Z", target_user=None),
        _failure_observation(4, "2026-08-15T00:06:00Z", target_user=None),
        _failure_observation(5, "2026-08-15T00:07:00Z", target_user=None),
    ]

    result = _authentication_failure_burst_analysis(
        observations,
        source_observations_complete=True,
    )

    assert result["candidate_count"] == 2
    assert [item["event_count"] for item in result["candidates"]] == [3, 3]
    assert [item["duration_seconds"] for item in result["candidates"]] == [300, 119]
    assert result["candidates"][1]["first_event_time"] == (
        "2026-08-15T00:05:01+00:00"
    )


def test_authentication_failure_bursts_reject_unusable_and_missing_inputs():
    observations = [
        _failure_observation(0, "2026-08-15T00:00:00Z"),
        _failure_observation(1, "2026-08-15T00:00:01Z"),
        _failure_observation(2, "2026-08-15T00:00:02Z", category="authentication_success"),
        _failure_observation(3, "2026-08-15T00:00:03", time_uncertain=False),
        _failure_observation(4, "2026-08-15T00:00:04Z", time_uncertain=True),
        _failure_observation(
            5,
            "2026-08-15T00:00:05Z",
            source_ip=None,
            target_user=None,
        ),
    ]

    result = _authentication_failure_burst_analysis(
        observations,
        source_observations_complete=True,
    )

    assert result["failure_observation_count"] == 5
    assert result["eligible_failure_observation_count"] == 2
    assert result["time_unusable_observation_count"] == 2
    assert result["group_key_missing_observation_count"] == 1
    assert result["candidate_count"] == 0
    assert result["scan_complete"] is False


def test_authentication_failure_bursts_deduplicate_exact_observation_id():
    first = _failure_observation(0, "2026-08-15T00:00:00Z", target_user=None)
    observations = [
        first,
        dict(first),
        _failure_observation(1, "2026-08-15T00:00:01Z", target_user=None),
    ]

    result = _authentication_failure_burst_analysis(
        observations,
        source_observations_complete=True,
    )

    assert result["duplicate_observation_id_count"] == 1
    assert result["candidate_count"] == 0
    assert result["same_observation_id_deduplicated"] is True
    assert result["duplicate_exports_not_deduplicated"] is True
    assert result["scan_complete"] is False


def test_authentication_failure_bursts_bound_support_and_candidate_count():
    support_observations = [
        _failure_observation(
            index,
            f"2026-08-15T00:00:{index:02d}Z",
            target_user=None,
        )
        for index in range(17)
    ]
    many_groups = [
        _failure_observation(
            1000 + group * 3 + offset,
            f"2026-08-15T01:{group:02d}:0{offset}Z",
            source_ip=f"198.51.100.{group + 1}",
            target_user=None,
        )
        for group in range(33)
        for offset in range(3)
    ]

    result = _authentication_failure_burst_analysis(
        support_observations + many_groups,
        source_observations_complete=True,
    )

    assert result["candidate_count"] == 34
    assert result["returned_candidate_count"] == 32
    assert result["candidates_truncated"] is True
    large = next(item for item in result["candidates"] if item["event_count"] == 17)
    assert len(large["supporting_observation_ids"]) == 16
    assert large["supporting_observations_truncated"] is True
    assert result["scan_complete"] is False
    assert result["candidates"] == sorted(
        result["candidates"],
        key=lambda item: (
            -item["event_count"],
            item["first_event_time"],
            item["group_type"],
            item.get("source_ip") or "",
            item.get("target_user") or "",
            item["candidate_id"],
        ),
    )


@pytest.mark.parametrize(
    ("raw_value", "expected_code", "expected_semantic"),
    [
        ("0xc000005e", "0xC000005E", "no_logon_servers_available"),
        ("0xC0000064", "0xC0000064", "bad_user_account"),
        ("0xC000006A", "0xC000006A", "bad_password"),
        (3221225581, "0xC000006D", "bad_username_or_authentication_information"),
        ("0xC000006F", "0xC000006F", "outside_authorized_hours"),
        ("0xC0000070", "0xC0000070", "unauthorized_workstation"),
        ("0xC0000072", "0xC0000072", "account_disabled"),
        ("0xC000015B", "0xC000015B", "logon_type_not_granted"),
        ("0xC0000192", "0xC0000192", "netlogon_not_started"),
        ("0xC0000193", "0xC0000193", "account_expired"),
        ("0xC0000234", "0xC0000234", "account_locked_out"),
        ("0xC0000413", "0xC0000413", "authentication_firewall_blocked"),
        ("0xDEADBEEF", "0xDEADBEEF", "unknown"),
    ],
)
def test_authentication_status_semantics_are_closed_and_canonical(
    raw_value: str | int,
    expected_code: str,
    expected_semantic: str,
):
    status, normalized = _normalize_authentication_field("status", raw_value)

    assert status == "value"
    assert normalized == expected_code
    assert _authentication_status_semantic("status", normalized) == expected_semantic


def test_authentication_sub_status_zero_has_closed_no_additional_semantic():
    status, normalized = _normalize_authentication_field("sub_status", "0")

    assert status == "value"
    assert normalized == "0x00000000"
    assert (
        _authentication_status_semantic("sub_status", normalized)
        == "no_additional_status"
    )
    assert _authentication_status_semantic("status", normalized) == "unknown"


def _workspace_with_event_evidence(
    tmp_path: Path, case_id: str = "CASE-20260628-events"
):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(
        runtime=runtime,
        case_id=case_id,
        name="Windows Event Parser",
        customer_name="Synthetic Lab",
    )
    evidence = import_evidence_path(
        runtime=runtime,
        case_id=case_id,
        source_path=FIXTURE,
        source_type="windows_event_log",
    )
    return runtime, evidence


def _workspace_with_binary_evtx(
    tmp_path: Path, case_id: str = "CASE-20260628-evtx"
):
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(
        runtime=runtime,
        case_id=case_id,
        name="Native EVTX Parser",
        customer_name="Synthetic Lab",
    )
    source = tmp_path / f"{case_id}.evtx"
    source.write_bytes(b"ElfFile\x00\x01TraceUSB native evtx fixture")
    evidence = import_evidence_path(
        runtime=runtime,
        case_id=case_id,
        source_path=source,
        source_type="windows_event_log",
    )
    return runtime, evidence


def _fake_evtx_runner(evtx_path: Path, max_events: int) -> EvtxConversionResult:
    assert evtx_path.suffix.lower() == ".evtx"
    return EvtxConversionResult(
        status="converted",
        rows=[
            {
                "TimeCreated": "2026-06-24T02:09:18.0000000Z",
                "Id": 4625,
                "ProviderName": "Microsoft-Windows-Security-Auditing",
                "LevelDisplayName": "Information",
                "LogName": "Security",
                "MachineName": "WIN-FIN-023",
                "RecordId": 991201,
                "Message": "Message bait user=must-not-project ip=192.0.2.250",
                "EventData": {
                    "TargetUserName": "svc-native",
                    "TargetDomainName": "LAB",
                    "LogonType": "10",
                    "IpAddress": "2001:0db8:0:0:0:0:0:44",
                    "IpPort": "443",
                    "WorkstationName": "LAB-WS-44",
                    "AuthenticationPackageName": "Negotiate",
                    "Status": "0xC000006D",
                    "SubStatus": "3221225578",
                },
                "EventDataExtractionStatus": "extracted",
            },
            {
                "TimeCreated": "2026-06-24T02:16:44.0000000Z",
                "Id": 7045,
                "ProviderName": "Service Control Manager",
                "LevelDisplayName": "Information",
                "LogName": "System",
                "MachineName": "WIN-FIN-023",
                "RecordId": 881337,
                "Message": "A service was installed in the system.",
                "EventData": {},
                "EventDataExtractionStatus": "not_applicable",
            },
        ],
        stdout="fake-json",
        stderr="",
        exit_code=0,
    )


def _failing_evtx_runner(evtx_path: Path, max_events: int) -> EvtxConversionResult:
    return EvtxConversionResult(
        status="conversion_failed",
        rows=[],
        stdout="",
        stderr="The file is not a valid event log file.",
        exit_code=1,
    )


def test_normalize_windows_event_rows_handles_quick_triage_json_shape():
    rows = [
        {
            "TimeCreated": "2026-06-24T02:09:18Z",
            "Id": 4625,
            "ProviderName": "Microsoft-Windows-Security-Auditing",
            "LevelDisplayName": "Information",
            "LogName": "Security",
            "MachineName": "WIN-FIN-023",
            "RecordId": 991201,
            "Message": "An account failed to log on.",
        }
    ]

    result = normalize_windows_event_rows(
        rows,
        case_id="CASE-20260628-events",
        evidence_id="EV-20260628-0001",
        max_events=500,
    )

    assert result["event_count"] == 1
    event = result["events"][0]
    assert event["event_uid"] == "WEV-EV-20260628-0001-000001"
    assert event["event_time"] == "2026-06-24T02:09:18+00:00"
    assert event["time_source"] == "event_level"
    assert event["time_uncertain"] is False
    assert event["event_id"] == 4625
    assert event["channel"] == "Security"
    assert event["provider"] == "Microsoft-Windows-Security-Auditing"
    assert event["summary"] == "Windows Event 4625 observed in Security."
    assert event["parser_name"] == WINDOWS_EVENT_PARSER_NAME


def test_scoped_windows_event_analysis_is_bounded_read_only_and_no_raw(
    tmp_path: Path,
    monkeypatch,
):
    runtime, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260726-event-scoped"
    )

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("Runtime scoped Windows event analysis must not persist")

    monkeypatch.setattr(
        "app.services.windows_events.append_audit_event",
        fail_if_called,
    )
    monkeypatch.setattr(
        "app.services.windows_events._write_derived_artifact",
        fail_if_called,
    )

    result = analyze_windows_events_scoped(
        runtime,
        "CASE-20260726-event-scoped",
        evidence_ids=(evidence.evidence_id,),
        event_id_hints=(4625, 4688),
    )

    assert result["consumed_evidence_ids"] == [evidence.evidence_id]
    assert {item["event_id"] for item in result["query_matches"]} == {4625, 4688}
    assert {
        item["category"] for item in result["security_observations"]
    } >= {
        "authentication_failure",
        "authentication_success",
        "process_creation",
    }
    assert result["summary"]["authentication_observation_count"] == 2
    assert result["coverage"][0]["authentication_event_count"] == 2
    assert result["coverage"][0]["structured_authentication_event_count"] == 2
    assert result["coverage"][0]["structured_authentication_missing_count"] == 0
    assert len(result["authentication_observations"]) == 2
    failure = next(
        item
        for item in result["authentication_observations"]
        if item["category"] == "authentication_failure"
    )
    assert failure["details"] == {
        "target_user": "svc-finance",
        "target_domain": "FINANCE",
        "logon_type": 3,
        "source_ip": "203.0.113.23",
        "source_port": 51844,
        "workstation_name": "FIN-WS-023",
        "authentication_package": "NTLM",
        "status": "0xC000006D",
        "sub_status": "0xC000006A",
        "logon_type_label": "network",
        "status_semantic": "bad_username_or_authentication_information",
        "sub_status_semantic": "bad_password",
    }
    assert result["coverage"][0]["scan_complete"] is False
    assert result["coverage"][0]["skipped_record_count"] == 1
    anchors = [
        item["record_anchor"]
        for item in [
            *result["query_matches"],
            *result["security_observations"],
            *result["authentication_observations"],
        ]
    ]
    assert anchors
    assert all(item["evidence_id"] == evidence.evidence_id for item in anchors)
    assert all(item["record_index"] >= 1 for item in anchors)
    assert any(item["computer"] == "WIN-FIN-023" for item in anchors)
    serialized = json.dumps(result)
    for forbidden in (
        '"message"',
        '"record_id"',
        "message-only-user",
        "message-only-success",
        "198.51.100.250",
        "WindowsPowerShell",
        "powershell.exe",
        "991201",
        str(runtime.traceusb_home),
    ):
        assert forbidden not in serialized
    case_dir = tmp_path / "cases" / "CASE-20260726-event-scoped"
    assert not (case_dir / "derived").exists()
    assert all(
        item["action_type"] != "windows_events.parsed"
        for item in list_audit_events(runtime, "CASE-20260726-event-scoped")
    )


def test_scoped_authentication_top_level_aliases_and_placeholders_are_closed(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case_id = "CASE-20260815-event-auth-alias"
    create_case_workspace(runtime, case_id, "Event Auth Alias", "Synthetic Lab")
    source = tmp_path / "auth-alias.csv"
    source.write_text(
        "TimeCreated,Id,ProviderName,LogName,TargetUserName,target_domain_name,"
        "LogonType,IpAddress,IpPort,WorkstationName,AuthenticationPackageName,"
        "Status,SubStatus,LOGONTYPE,Message\n"
        "2026-08-15T00:00:00Z,4625,Microsoft-Windows-Security-Auditing,Security,"
        "svc-csv,LAB,10,2001:0DB8:0:0:0:0:0:25,443,LAB-WS-01,Negotiate,"
        "3221225581,0xC000006A,2,Message-only bait 192.0.2.99\n"
        "2026-08-15T00:01:00Z,4624,Microsoft-Windows-Security-Auditing,Security,"
        "-,-,-,-,, -, -, -, -,9,Message-only placeholder bait\n",
        encoding="utf-8",
    )
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )

    result = analyze_windows_events_scoped(
        runtime,
        case_id,
        evidence_ids=(evidence.evidence_id,),
    )

    coverage = result["coverage"][0]
    assert coverage["authentication_event_count"] == 2
    assert coverage["structured_authentication_event_count"] == 1
    assert coverage["structured_authentication_missing_count"] == 1
    assert coverage["structured_authentication_invalid_field_count"] == 0
    assert coverage["structured_authentication_ambiguous_field_count"] == 0
    assert len(result["authentication_observations"]) == 2
    failure = result["authentication_observations"][0]
    assert failure["details"] == {
        "target_user": "svc-csv",
        "target_domain": "LAB",
        "logon_type": 10,
        "source_ip": "2001:db8::25",
        "source_port": 443,
        "workstation_name": "LAB-WS-01",
        "authentication_package": "Negotiate",
        "status": "0xC000006D",
        "sub_status": "0xC000006A",
        "logon_type_label": "remote_interactive",
        "status_semantic": "bad_username_or_authentication_information",
        "sub_status_semantic": "bad_password",
    }
    assert result["authentication_observations"][1]["details"] == {}
    serialized = json.dumps(result)
    assert "192.0.2.99" not in serialized
    assert "Message-only" not in serialized


def test_scoped_authentication_invalid_and_ambiguous_fields_fail_closed(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case_id = "CASE-20260815-event-auth-invalid"
    create_case_workspace(runtime, case_id, "Event Auth Invalid", "Synthetic Lab")
    source = tmp_path / "auth-invalid.json"
    source.write_text(
        json.dumps(
            [
                {
                    "TimeCreated": "2026-08-15T00:00:00Z",
                    "Id": 4625,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LogName": "Security",
                    "TargetUserName": "safe-top-level",
                    "TargetDomainName": "DOMAIN-A",
                    "EventData": {
                        "TargetUserName": ["raw-user-must-not-return"],
                        "TargetDomainName": "DOMAIN-B",
                        "LogonType": 256,
                        "IpAddress": "fe80::1%secret-zone",
                        "IpPort": "9" * 100,
                        "WorkstationName": "W" * 257,
                        "AuthenticationPackageName": "NTLM\u0000raw",
                        "Status": "9" * 100,
                        "SubStatus": 4294967296,
                    },
                    "Message": (
                        "Message bait user=message-user ip=198.51.100.251 "
                        "status=0xDEADBEEF"
                    ),
                }
            ]
        ),
        encoding="utf-8",
    )
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )

    result = analyze_windows_events_scoped(
        runtime,
        case_id,
        evidence_ids=(evidence.evidence_id,),
    )

    coverage = result["coverage"][0]
    assert coverage["authentication_event_count"] == 1
    assert coverage["structured_authentication_event_count"] == 0
    assert coverage["structured_authentication_missing_count"] == 1
    assert coverage["structured_authentication_invalid_field_count"] == 8
    assert coverage["structured_authentication_ambiguous_field_count"] == 1
    observation = result["authentication_observations"][0]
    assert observation["details"] == {}
    assert observation["present_fields"] == []
    assert observation["invalid_fields"] == [
        "target_user",
        "logon_type",
        "source_ip",
        "source_port",
        "workstation_name",
        "authentication_package",
        "status",
        "sub_status",
    ]
    assert observation["ambiguous_fields"] == ["target_domain"]
    serialized = json.dumps(result)
    for forbidden in (
        "raw-user-must-not-return",
        "safe-top-level",
        "DOMAIN-A",
        "DOMAIN-B",
        "secret-zone",
        "message-user",
        "198.51.100.251",
        "0xDEADBEEF",
        "NTLM\\u0000raw",
    ):
        assert forbidden not in serialized


def test_scoped_authentication_requires_exact_security_context(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case_id = "CASE-20260815-event-auth-context"
    create_case_workspace(runtime, case_id, "Event Auth Context", "Synthetic Lab")
    source = tmp_path / "auth-context.json"
    source.write_text(
        json.dumps(
            [
                {
                    "TimeCreated": "2026-08-15T00:00:00Z",
                    "Id": 4625,
                    "ProviderName": "Unrelated Provider",
                    "LogName": "Application",
                    "EventData": {
                        "TargetUserName": "must-not-return",
                        "IpAddress": "192.0.2.55",
                    },
                }
            ]
        ),
        encoding="utf-8",
    )
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )

    result = analyze_windows_events_scoped(
        runtime,
        case_id,
        evidence_ids=(evidence.evidence_id,),
    )

    assert result["coverage"][0]["authentication_event_count"] == 0
    assert result["authentication_observations"] == []
    assert "must-not-return" not in json.dumps(result)
    assert "192.0.2.55" not in json.dumps(result)


def test_scoped_windows_event_category_requires_provider_and_channel_context(
    tmp_path: Path,
):
    runtime = RuntimePaths.from_home(tmp_path)
    case_id = "CASE-20260726-event-context"
    create_case_workspace(runtime, case_id, "Event Context", "Synthetic Lab")
    source = tmp_path / "context-events.json"
    source.write_text(
        json.dumps(
            [
                {
                    "TimeCreated": "2026-07-26T00:00:00Z",
                    "Id": 4625,
                    "ProviderName": "Unrelated Provider",
                    "LogName": "Application",
                    "Message": "must not be returned",
                },
                {
                    "TimeCreated": "2026-07-26T00:01:00Z",
                    "Id": 7045,
                    "ProviderName": "Service Control Manager",
                    "LogName": "System",
                    "MachineName": "WIN-LAB-001",
                    "Message": "service details must not be returned",
                },
            ]
        ),
        encoding="utf-8",
    )
    evidence = import_evidence_path(
        runtime,
        case_id,
        source,
        "windows_event_log",
    )

    result = analyze_windows_events_scoped(
        runtime,
        case_id,
        evidence_ids=(evidence.evidence_id,),
        event_id_hints=(4625,),
    )

    assert [item["event_id"] for item in result["query_matches"]] == [4625]
    assert [
        item["category"] for item in result["security_observations"]
    ] == ["service_install"]
    assert (
        result["security_observations"][0]["classification_basis"]
        == ["event_id:7045", "context:service_control_manager"]
    )


def test_scoped_windows_event_analysis_reports_record_bound_and_rejects_evtx(
    tmp_path: Path,
    monkeypatch,
):
    runtime, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260726-event-bounds"
    )
    monkeypatch.setattr(
        "app.services.windows_events.MAX_RUNTIME_RECORDS_PER_EVIDENCE",
        1,
    )

    bounded = analyze_windows_events_scoped(
        runtime,
        "CASE-20260726-event-bounds",
        evidence_ids=(evidence.evidence_id,),
    )

    assert bounded["coverage"][0]["parsed_record_count"] == 1
    assert bounded["coverage"][0]["record_truncated"] is True
    assert bounded["coverage"][0]["scan_complete"] is False

    evtx_runtime, evtx_evidence = _workspace_with_binary_evtx(
        tmp_path / "evtx",
        "CASE-20260726-event-native-evtx",
    )
    with pytest.raises(WindowsEventParseError, match="native EVTX"):
        analyze_windows_events_scoped(
            evtx_runtime,
            "CASE-20260726-event-native-evtx",
            evidence_ids=(evtx_evidence.evidence_id,),
        )


def test_scoped_windows_event_analysis_reports_byte_line_and_utf8_bounds(
    tmp_path: Path,
    monkeypatch,
):
    runtime, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260726-event-byte-bound"
    )
    monkeypatch.setattr(
        "app.services.windows_events.MAX_RUNTIME_BYTES_PER_EVIDENCE",
        96,
    )

    byte_limited = analyze_windows_events_scoped(
        runtime,
        "CASE-20260726-event-byte-bound",
        evidence_ids=(evidence.evidence_id,),
    )

    assert byte_limited["coverage"][0]["byte_truncated"] is True
    assert byte_limited["coverage"][0]["parser_status"] == "blocked"
    assert byte_limited["coverage"][0]["scan_complete"] is False
    assert byte_limited["blockers"][0]["type"] == "windows_event_parse_failed"

    csv_runtime = RuntimePaths.from_home(tmp_path / "csv-home")
    csv_case = "CASE-20260726-event-line-bound"
    create_case_workspace(csv_runtime, csv_case, "CSV Bound", "Synthetic Lab")
    csv_source = tmp_path / "events.csv"
    csv_source.write_text(
        "TimeCreated,Id,ProviderName,LogName,MachineName,Message\n"
        "2026-07-26T00:00:00Z,4625,Microsoft-Windows-Security-Auditing,"
        "Security,WIN-LAB-001,first\n"
        "2026-07-26T00:01:00Z,4688,Microsoft-Windows-Security-Auditing,"
        "Security,WIN-LAB-001,second\n",
        encoding="utf-8",
    )
    csv_evidence = import_evidence_path(
        csv_runtime,
        csv_case,
        csv_source,
        "windows_event_log",
    )
    monkeypatch.setattr(
        "app.services.windows_events.MAX_RUNTIME_BYTES_PER_EVIDENCE",
        2 * 1024 * 1024,
    )
    monkeypatch.setattr(
        "app.services.windows_events.MAX_RUNTIME_LINES_PER_EVIDENCE",
        2,
    )

    line_limited = analyze_windows_events_scoped(
        csv_runtime,
        csv_case,
        evidence_ids=(csv_evidence.evidence_id,),
    )

    assert line_limited["coverage"][0]["line_truncated"] is True
    assert line_limited["coverage"][0]["parsed_record_count"] == 1
    assert line_limited["coverage"][0]["scan_complete"] is False

    stored_path = Path(csv_evidence.stored_abs_path)
    stored_path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(UnicodeDecodeError):
        analyze_windows_events_scoped(
            csv_runtime,
            csv_case,
            evidence_ids=(csv_evidence.evidence_id,),
        )


def test_parse_evtx_event_evidence_converts_then_writes_event_artifact(tmp_path: Path):
    runtime, evidence = _workspace_with_binary_evtx(
        tmp_path, "CASE-20260628-evtxservice"
    )

    result = parse_evtx_event_evidence(
        runtime,
        "CASE-20260628-evtxservice",
        evidence.evidence_id,
        max_events=5,
        preview=False,
        converter_runner=_fake_evtx_runner,
    )

    assert result["status"] == "parsed"
    assert result["conversion"]["status"] == "converted"
    assert result["conversion"]["event_count"] == 2
    assert result["conversion"]["rel_path"].endswith(
        f"{evidence.evidence_id}.evtx.converted.json"
    )
    assert Path(result["conversion"]["abs_path"]).is_file()
    assert result["parse"]["event_count"] == 2
    assert result["parse"]["skipped_count"] == 0
    assert result["parse"]["events"][0]["evidence_id"] == evidence.evidence_id
    assert result["parse"]["events"][0]["event_id"] == 4625
    authentication = result["parse"]["authentication_analysis"]
    assert authentication["candidate_event_count"] == 1
    assert authentication["structured_event_count"] == 1
    assert authentication["extraction_status_counts"] == {
        "extracted": 1,
        "missing": 0,
        "failed": 0,
        "unreported": 0,
    }
    assert authentication["authentication_observations"][0]["details"] == {
        "target_user": "svc-native",
        "target_domain": "LAB",
        "logon_type": 10,
        "source_ip": "2001:db8::44",
        "source_port": 443,
        "workstation_name": "LAB-WS-44",
        "authentication_package": "Negotiate",
        "status": "0xC000006D",
        "sub_status": "0xC000006A",
        "logon_type_label": "remote_interactive",
        "status_semantic": "bad_username_or_authentication_information",
        "sub_status_semantic": "bad_password",
    }
    assert "must-not-project" not in json.dumps(authentication)
    parsed_payload = json.loads(Path(result["parse"]["abs_path"]).read_text("utf-8"))
    assert parsed_payload["authentication_analysis"] == authentication
    assert Path(result["parse"]["abs_path"]).is_file()
    assert result["audit"]["action_type"] == "windows_events.evtx_converted"

    audits = list_audit_events(runtime, "CASE-20260628-evtxservice")
    action_types = [event["action_type"] for event in audits]
    assert "windows_events.evtx_converted" in action_types
    assert "windows_events.parsed" in action_types


def test_parse_evtx_event_evidence_preview_is_read_only(tmp_path: Path):
    runtime, evidence = _workspace_with_binary_evtx(
        tmp_path, "CASE-20260628-evtxpreview"
    )

    result = parse_evtx_event_evidence(
        runtime,
        "CASE-20260628-evtxpreview",
        evidence.evidence_id,
        preview=True,
        converter_runner=_fake_evtx_runner,
    )

    case_dir = tmp_path / "cases" / "CASE-20260628-evtxpreview"
    assert result["status"] == "parsed"
    assert result["conversion"]["event_count"] == 2
    assert result["conversion"]["abs_path"] == ""
    assert result["parse"]["event_count"] == 2
    assert result["parse"]["abs_path"] == ""
    assert not (case_dir / "derived").exists()
    audits = list_audit_events(runtime, "CASE-20260628-evtxpreview")
    assert all(event["action_type"] != "windows_events.evtx_converted" for event in audits)
    assert all(event["action_type"] != "windows_events.parsed" for event in audits)


def test_parse_evtx_event_evidence_conversion_failure_does_not_write_parse_artifact(
    tmp_path: Path,
):
    runtime, evidence = _workspace_with_binary_evtx(
        tmp_path, "CASE-20260628-evtxfail"
    )

    result = parse_evtx_event_evidence(
        runtime,
        "CASE-20260628-evtxfail",
        evidence.evidence_id,
        preview=False,
        converter_runner=_failing_evtx_runner,
    )

    case_dir = tmp_path / "cases" / "CASE-20260628-evtxfail"
    assert result["status"] == "conversion_failed"
    assert result["blockers"][0]["type"] == "evtx_conversion_failed"
    assert "valid event log" in result["blockers"][0]["message"]
    assert not (
        case_dir / "derived" / "events" / f"{evidence.evidence_id}.events.json"
    ).exists()
    with create_session(case_dir / "case.db") as session:
        assert session.exec(select(GraphNodeRecord)).all() == []
        assert session.exec(select(GraphEdgeRecord)).all() == []
        assert session.exec(select(TaskRecord)).all() == []


def test_default_evtx_converter_invokes_powershell_scriptblock_with_arguments(
    tmp_path: Path,
    monkeypatch,
):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout="[]", stderr="")

    evtx_path = tmp_path / "sample.evtx"
    evtx_path.write_bytes(b"ElfFile")
    monkeypatch.setattr("app.services.evtx_events.subprocess.run", fake_run)

    result = _run_get_winevent_converter(evtx_path, 3)

    assert result.status == "converted"
    assert result.rows == []
    args, kwargs = calls[0]
    assert args[:5] == [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
    ]
    assert args[5].lstrip().startswith("& {")
    assert "param([string]$EventPath, [int]$MaxEvents)" in args[5]
    assert EVTX_CONVERTER_NAME == "windows_evtx_get_winevent_v2"
    assert "XmlResolver = $null" in EVTX_CONVERSION_SCRIPT
    assert "$EventRecord.ToXml()" in EVTX_CONVERSION_SCRIPT
    assert "EventDataExtractionStatus" in EVTX_CONVERSION_SCRIPT
    assert "ConvertTo-Json -Depth 6" in EVTX_CONVERSION_SCRIPT
    for field_name in (
        "TargetUserName",
        "TargetDomainName",
        "LogonType",
        "IpAddress",
        "IpPort",
        "WorkstationName",
        "AuthenticationPackageName",
        "Status",
        "SubStatus",
    ):
        assert f"'{field_name}'" in EVTX_CONVERSION_SCRIPT
    assert args[-2:] == [str(evtx_path), "3"]
    assert kwargs["timeout"] == 60


def test_default_evtx_converter_rejects_script_drift_before_process_creation(
    tmp_path: Path,
    monkeypatch,
):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("subprocess.run must not be reached")

    evtx_path = tmp_path / "sample.evtx"
    evtx_path.write_bytes(b"ElfFile")
    monkeypatch.setattr("app.services.evtx_events.subprocess.run", fake_run)
    monkeypatch.setattr(
        "app.services.evtx_events.EVTX_CONVERSION_SCRIPT",
        "Get-WinEvent -Path $EventPath # unreviewed drift",
    )

    with pytest.raises(RuntimeError, match="does not match"):
        _run_get_winevent_converter(evtx_path, 3)

    assert calls == []


def test_native_evtx_authentication_projection_fails_closed_on_extraction_status():
    common = {
        "TimeCreated": "2026-08-15T00:00:00Z",
        "Id": 4625,
        "ProviderName": "Microsoft-Windows-Security-Auditing",
        "LogName": "Security",
        "MachineName": "TRACEUSB-NATIVE-SYNTHETIC",
    }
    rows = [
        {
            **common,
            "EventDataExtractionStatus": "extracted",
            "TargetDomainName": "TOP-DOMAIN",
            "EventData": {
                "TargetUserName": "native-user",
                "TargetDomainName": "NESTED-DOMAIN",
                "LogonType": "3",
                "IpAddress": "203.0.113.44",
                "IpPort": 70000,
                "Status": "3221225581",
            },
            "Message": "message bait must-not-return",
        },
        {
            **common,
            "EventDataExtractionStatus": "missing",
            "TargetUserName": "top-level-must-not-return",
        },
        {
            **common,
            "EventDataExtractionStatus": "failed",
            "EventData": {"TargetUserName": "failed-must-not-return"},
        },
        {
            **common,
            "EventData": {"TargetUserName": "unreported-must-not-return"},
        },
        {
            **common,
            "ProviderName": "Unrelated Provider",
            "EventDataExtractionStatus": "extracted",
            "EventData": {"TargetUserName": "wrong-context-must-not-return"},
        },
    ]

    result = analyze_windows_event_authentication_rows(
        rows,
        case_id="CASE-20260815-NATIVE-AUTH",
        evidence_id="EV-NATIVE-AUTH",
        max_events=10,
    )

    assert result["candidate_event_count"] == 4
    assert result["structured_event_count"] == 1
    assert result["structured_missing_count"] == 3
    assert result["invalid_field_count"] == 1
    assert result["ambiguous_field_count"] == 1
    assert result["extraction_status_counts"] == {
        "extracted": 1,
        "missing": 1,
        "failed": 1,
        "unreported": 1,
    }
    assert result["scan_complete"] is False
    assert result["limitations"] == [
        "event_data_extraction_failed",
        "event_data_extraction_status_unreported",
    ]
    observations = result["authentication_observations"]
    assert len(observations) == 4
    assert observations[0]["details"] == {
        "target_user": "native-user",
        "logon_type": 3,
        "source_ip": "203.0.113.44",
        "status": "0xC000006D",
        "logon_type_label": "network",
        "status_semantic": "bad_username_or_authentication_information",
    }
    assert observations[0]["invalid_fields"] == ["source_port"]
    assert observations[0]["ambiguous_fields"] == ["target_domain"]
    assert all(item["details"] == {} for item in observations[1:])
    serialized = json.dumps(result)
    for forbidden in (
        "must-not-return",
        "TOP-DOMAIN",
        "NESTED-DOMAIN",
        "Unrelated Provider",
    ):
        assert forbidden not in serialized


def test_parse_windows_event_evidence_preview_is_read_only(tmp_path: Path):
    runtime, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260628-eventprev"
    )

    result = parse_windows_event_evidence(
        runtime,
        "CASE-20260628-eventprev",
        evidence.evidence_id,
        preview=True,
    )

    artifact = (
        tmp_path
        / "cases"
        / "CASE-20260628-eventprev"
        / "derived"
        / "events"
        / f"{evidence.evidence_id}.events.json"
    )
    audits = list_audit_events(runtime, "CASE-20260628-eventprev")
    assert result["status"] == "parsed_with_warnings"
    assert result["event_count"] == 3
    assert result["skipped_count"] == 1
    assert result["truncated"] is False
    assert result["events"][0]["evidence_id"] == evidence.evidence_id
    assert artifact.exists() is False
    assert all(event["action_type"] != "windows_events.parsed" for event in audits)


def test_parse_windows_event_evidence_commit_writes_derived_artifact_and_audit(
    tmp_path: Path,
):
    runtime, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260628-eventcommit"
    )

    result = parse_windows_event_evidence(
        runtime,
        "CASE-20260628-eventcommit",
        evidence.evidence_id,
        preview=False,
    )

    artifact = Path(result["abs_path"])
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    audits = list_audit_events(runtime, "CASE-20260628-eventcommit")
    parse_audits = [
        event for event in audits if event["action_type"] == "windows_events.parsed"
    ]
    assert artifact.is_file()
    assert (
        result["rel_path"]
        == f"cases/CASE-20260628-eventcommit/derived/events/{evidence.evidence_id}.events.json"
    )
    assert result["sha256"]
    assert payload["source_sha256"] == evidence.sha256
    assert payload["event_count"] == 3
    assert len(parse_audits) == 1
    assert parse_audits[0]["details"]["evidence_id"] == evidence.evidence_id
    assert parse_audits[0]["details"]["event_count"] == 3


def test_windows_event_parser_does_not_create_graph_or_tasks(tmp_path: Path):
    runtime, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260628-eventnograph"
    )
    db_path = tmp_path / "cases" / "CASE-20260628-eventnograph" / "case.db"
    with create_session(db_path) as session:
        before_nodes = len(session.exec(select(GraphNodeRecord)).all())
        before_edges = len(session.exec(select(GraphEdgeRecord)).all())
        before_tasks = len(session.exec(select(TaskRecord)).all())

    parse_windows_event_evidence(
        runtime,
        "CASE-20260628-eventnograph",
        evidence.evidence_id,
        preview=False,
    )

    with create_session(db_path) as session:
        assert len(session.exec(select(GraphNodeRecord)).all()) == before_nodes
        assert len(session.exec(select(GraphEdgeRecord)).all()) == before_edges
        assert len(session.exec(select(TaskRecord)).all()) == before_tasks


def test_windows_event_parser_api_contract(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260628-eventapi"
    )

    response = client.post(
        "/api/cases/CASE-20260628-eventapi/events/parse",
        json={"evidence_id": evidence.evidence_id, "max_events": 500, "preview": False},
    )
    missing = client.post(
        "/api/cases/CASE-20260628-eventapi/events/parse",
        json={"evidence_id": "EV-20260628-9999", "preview": False},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["event_count"] == 3
    assert body["skipped_count"] == 1
    assert body["audit"]["action_type"] == "windows_events.parsed"
    assert Path(body["abs_path"]).is_file()
    assert missing.status_code == 404


def test_parse_evtx_event_parser_api_contract_and_timeline(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setattr(
        "app.services.evtx_events._run_get_winevent_converter",
        _fake_evtx_runner,
    )
    client = TestClient(app)
    _, evidence = _workspace_with_binary_evtx(
        tmp_path, "CASE-20260628-evtxapi"
    )

    response = client.post(
        "/api/cases/CASE-20260628-evtxapi/events/parse-evtx",
        json={"evidence_id": evidence.evidence_id, "max_events": 5, "preview": False},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "parsed"
    assert body["evidence_id"] == evidence.evidence_id
    assert body["conversion"]["status"] == "converted"
    assert body["parse"]["event_count"] == 2
    assert body["audit"]["action_type"] == "windows_events.evtx_converted"
    assert Path(body["conversion"]["abs_path"]).is_file()
    assert Path(body["parse"]["abs_path"]).is_file()

    timeline = client.get(
        "/api/cases/CASE-20260628-evtxapi/timeline",
        params={"source_types": "windows_event"},
    )
    assert timeline.status_code == 200
    events = timeline.json()["events"]
    assert any(
        event["kind"] == "windows_event"
        and event["time_source"] == "event_level"
        and evidence.evidence_id in event["evidence_ids"]
        for event in events
    )


def test_parse_evtx_event_parser_api_rejects_non_evtx_evidence(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260628-evtxbadtype"
    )

    response = client.post(
        "/api/cases/CASE-20260628-evtxbadtype/events/parse-evtx",
        json={"evidence_id": evidence.evidence_id, "preview": False},
    )

    assert response.status_code == 400
    assert ".evtx" in response.json()["detail"]


def test_parse_evtx_event_parser_api_does_not_expose_minimax_key(
    tmp_path: Path, monkeypatch
):
    secret_key = "evtx-secret-value-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    monkeypatch.setattr(
        "app.services.evtx_events._run_get_winevent_converter",
        _fake_evtx_runner,
    )
    client = TestClient(app)
    _, evidence = _workspace_with_binary_evtx(
        tmp_path, "CASE-20260628-evtxnokey"
    )

    response = client.post(
        "/api/cases/CASE-20260628-evtxnokey/events/parse-evtx",
        json={"evidence_id": evidence.evidence_id, "preview": False},
    )

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text


def test_windows_event_parser_api_does_not_expose_minimax_key(
    tmp_path: Path, monkeypatch
):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    _, evidence = _workspace_with_event_evidence(
        tmp_path, "CASE-20260628-eventnokey"
    )

    response = client.post(
        "/api/cases/CASE-20260628-eventnokey/events/parse",
        json={"evidence_id": evidence.evidence_id, "preview": False},
    )

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text
