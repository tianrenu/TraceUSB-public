from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
import app.services.dns_log_analysis as dns_analysis
from app.services.dns_log_analysis import (
    DnsLogAnalysisError,
    DnsLogAnalysisNotFound,
    analyze_dns_logs_scoped,
    canonical_dns_domain,
    canonical_dns_ipv4,
)
from app.services.log_import import import_evidence_path


def _case_and_import(
    tmp_path: Path,
    *,
    case_id: str,
    content: str,
    source_type: str = "dns_log",
    suffix: str = ".csv",
):
    runtime = RuntimePaths.from_home(tmp_path / "home")
    case = create_case_workspace(runtime, case_id, "Synthetic DNS", "Lab")
    source = tmp_path / f"dns{suffix}"
    source.write_text(content, encoding="utf-8", newline="\n")
    imported = import_evidence_path(
        runtime,
        case.case_id,
        source,
        source_type,
    )
    return runtime, case, imported


def test_csv_analysis_returns_bounded_exact_matches_without_raw_lines(tmp_path: Path):
    raw_marker = "TRACEUSB_RAW_DNS_MARKER"
    content = "\n".join(
        [
            "timestamp,client_ip,server_ip,query_name,query_type,response_code,answers,unknown",
            (
                '2026-07-28T01:02:03Z,192.0.2.10,192.0.2.53,'
                'Update.Example.Test,A,NOERROR,203.0.113.23,'
                f"{raw_marker}"
            ),
            (
                '2026-07-28T01:02:04+00:00,192.0.2.10,192.0.2.53,'
                'missing.example.test,A,NXDOMAIN,,ignored'
            ),
            (
                '2026-07-28T01:02:05+00:00,192.0.2.11,192.0.2.53,'
                'alias.example.test,CNAME,NOERROR,edge.example.test,ignored'
            ),
        ]
    )
    runtime, case, imported = _case_and_import(
        tmp_path,
        case_id="CASE-20260728-DNS-CSV",
        content=content,
    )

    result = analyze_dns_logs_scoped(
        runtime,
        case.case_id,
        evidence_ids=(imported.evidence_id,),
        query_hints=(
            {
                "hint_id": "domain-hit",
                "kind": "domain",
                "value": "update.example.test",
            },
            {
                "hint_id": "answer-hit",
                "kind": "ipv4",
                "value": "203.0.113.23",
            },
            {
                "hint_id": "zero-hit",
                "kind": "domain",
                "value": "absent.example.test",
            },
        ),
    )

    assert result["summary"]["parsed_query_count"] == 3
    assert result["summary"]["unique_client_count"] == 2
    assert result["summary"]["nxdomain_count"] == 1
    assert result["summary"]["response_code_counts"] == {
        "NOERROR": 2,
        "NXDOMAIN": 1,
    }
    assert result["coverage"][0]["detected_format"] == "csv"
    assert result["coverage"][0]["scan_complete"] is True
    assert result["hint_results"][0]["match_count"] == 1
    assert result["hint_results"][1]["match_count"] == 1
    assert result["hint_results"][2]["match_count"] == 0
    assert result["hint_results"][2]["no_match_is_not_historical_absence"] is True
    assert result["observations"][0]["query_name"] == "update.example.test"
    assert result["observations"][0]["answers"] == ["203.0.113.23"]
    assert result["external_lookup_performed"] is False
    assert result["confirmed_fact"] is False
    assert result["malware_confirmed"] is False
    assert result["incident_attribution"] is False
    serialized = json.dumps(result, ensure_ascii=False)
    assert raw_marker not in serialized
    assert str(tmp_path) not in serialized


def test_jsonl_analysis_parses_json_answers_and_skips_malformed_records(tmp_path: Path):
    lines = [
        json.dumps(
            {
                "time": "2026-07-28T02:03:04+00:00",
                "src_ip": "192.0.2.20",
                "resolver_ip": "192.0.2.53",
                "qname": "json.example.test.",
                "qtype": "AAAA",
                "rcode": "NOERROR",
                "answer": ["198.51.100.8", "edge.example.test."],
            }
        ),
        "{malformed",
        json.dumps({"timestamp": "not-a-time", "query": "second.example.test"}),
        json.dumps(["not", "an", "object"]),
    ]
    runtime, case, imported = _case_and_import(
        tmp_path,
        case_id="CASE-20260728-DNS-JSONL",
        content="\n".join(lines),
        suffix=".jsonl",
    )

    result = analyze_dns_logs_scoped(
        runtime,
        case.case_id,
        evidence_ids=(imported.evidence_id,),
        query_hints=(
            {
                "hint_id": "answer-domain",
                "kind": "domain",
                "value": "edge.example.test",
            },
        ),
    )

    assert result["summary"]["parsed_query_count"] == 2
    assert result["summary"]["skipped_record_count"] == 2
    assert result["coverage"][0]["timestamp_parse_failure_count"] == 1
    assert result["coverage"][0]["scan_complete"] is False
    assert "malformed_records_skipped" in result["coverage"][0]["limitations"]
    first = next(
        item for item in result["observations"]
        if item["query_name"] == "json.example.test"
    )
    assert first["answers"] == ["198.51.100.8", "edge.example.test"]
    assert result["hint_results"][0]["match_count"] == 1


def test_unknown_format_and_truncation_are_explicit_coverage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, imported = _case_and_import(
        tmp_path,
        case_id="CASE-20260728-DNS-UNKNOWN",
        content="vendor plain text\nsecond vendor line\n",
        suffix=".log",
    )

    unknown = analyze_dns_logs_scoped(
        runtime,
        case.case_id,
        evidence_ids=(imported.evidence_id,),
    )
    assert unknown["coverage"][0]["detected_format"] == "unknown"
    assert unknown["coverage"][0]["skipped_record_count"] == 2
    assert unknown["coverage"][0]["scan_complete"] is False
    assert "unsupported_dns_log_format" in unknown["coverage"][0]["limitations"]

    monkeypatch.setattr(dns_analysis, "MAX_LINES_PER_EVIDENCE", 1)
    truncated = analyze_dns_logs_scoped(
        runtime,
        case.case_id,
        evidence_ids=(imported.evidence_id,),
    )
    assert truncated["coverage"][0]["line_truncated"] is True
    assert truncated["scan_complete"] is False
    assert "line_limit_reached" in truncated["coverage"][0]["limitations"]


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("domain", "Upper.Example.Test"),
        ("domain", "trailing.example.test."),
        ("domain", "singlelabel"),
        ("ipv4", "192.0.2.001"),
        ("ipv4", " 192.0.2.1"),
    ],
)
def test_query_hints_require_canonical_values(
    tmp_path: Path,
    kind: str,
    value: str,
):
    runtime, case, imported = _case_and_import(
        tmp_path,
        case_id=f"CASE-20260728-DNS-HINT-{kind.upper()}",
        content="query_name\nvalid.example.test\n",
    )
    with pytest.raises(ValueError):
        analyze_dns_logs_scoped(
            runtime,
            case.case_id,
            evidence_ids=(imported.evidence_id,),
            query_hints=(
                {"hint_id": "invalid", "kind": kind, "value": value},
            ),
        )


def test_duplicate_hint_and_evidence_ids_are_rejected(tmp_path: Path):
    runtime, case, imported = _case_and_import(
        tmp_path,
        case_id="CASE-20260728-DNS-DUPLICATE",
        content="query_name\nvalid.example.test\n",
    )
    with pytest.raises(ValueError, match="evidence_ids must be unique"):
        analyze_dns_logs_scoped(
            runtime,
            case.case_id,
            evidence_ids=(imported.evidence_id, imported.evidence_id),
        )
    with pytest.raises(ValueError, match="hint_id must be unique"):
        analyze_dns_logs_scoped(
            runtime,
            case.case_id,
            evidence_ids=(imported.evidence_id,),
            query_hints=(
                {"hint_id": "same", "kind": "domain", "value": "a.example.test"},
                {"hint_id": "same", "kind": "domain", "value": "b.example.test"},
            ),
        )


def test_wrong_source_missing_and_tampered_evidence_fail_closed(tmp_path: Path):
    runtime, case, wrong = _case_and_import(
        tmp_path,
        case_id="CASE-20260728-DNS-REJECT",
        content="query_name\nvalid.example.test\n",
        source_type="generic_log",
    )
    with pytest.raises(DnsLogAnalysisError, match="not dns_log"):
        analyze_dns_logs_scoped(
            runtime,
            case.case_id,
            evidence_ids=(wrong.evidence_id,),
        )
    with pytest.raises(DnsLogAnalysisNotFound, match="unavailable"):
        analyze_dns_logs_scoped(
            runtime,
            case.case_id,
            evidence_ids=("EV-20260728-9999",),
        )

    source = tmp_path / "real-dns.csv"
    source.write_text("query_name\nvalid.example.test\n", encoding="utf-8")
    imported = import_evidence_path(runtime, case.case_id, source, "dns_log")
    runtime.abs_from_rel(imported.stored_rel_path).write_text(
        "query_name\ntampered.example.test\n",
        encoding="utf-8",
    )
    with pytest.raises(DnsLogAnalysisError, match="integrity verification failed"):
        analyze_dns_logs_scoped(
            runtime,
            case.case_id,
            evidence_ids=(imported.evidence_id,),
        )


def test_canonical_helpers_normalize_records_but_reject_noncanonical_ipv4():
    assert canonical_dns_domain("Example.Test.") == "example.test"
    assert canonical_dns_ipv4("192.0.2.1") == "192.0.2.1"
    with pytest.raises(ValueError):
        canonical_dns_ipv4("192.0.2.001")
