from __future__ import annotations

import argparse
from copy import deepcopy
from io import BytesIO
from hashlib import sha256
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4

import uvicorn


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
SCRIPTS_ROOT = REPO_ROOT / "scripts"
for candidate in (BACKEND_ROOT, SCRIPTS_ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.api.internal_agent_mcp import create_internal_agent_mcp_app  # noqa: E402
from app.application.agent_runtime import (  # noqa: E402
    TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
)
from app.core.paths import RuntimePaths  # noqa: E402
from app.domain.investigation_runs import (  # noqa: E402
    CreateRuntimeRun,
    ToolCallStatus,
)
from app.domain.investigation_claims import ClaimProposal  # noqa: E402
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry  # noqa: E402
from app.services.agent_mcp_tools import (  # noqa: E402
    AgentMcpToolBridge,
    TraceUSBToolOutcomeV1,
)
from app.services.agent_chat_response import (  # noqa: E402
    map_runtime_agent_chat_response,
)
from app.services.case_dossier import build_case_dossier  # noqa: E402
from app.services.case_findings import build_case_findings  # noqa: E402
from app.services.case_read import (  # noqa: E402
    list_audit_events,
    list_commands,
    list_evidence,
    read_graph,
)
from app.services.cases import create_case_workspace  # noqa: E402
from app.services.investigation_handoff import (  # noqa: E402
    export_investigation_handoff,
    list_investigation_handoffs,
    resolve_investigation_handoff_download,
)
from app.services.investigation_review import (  # noqa: E402
    InvestigationReviewConsumerError,
    project_investigation_review_for_consumption,
    verify_investigation_review_consumer_artifacts,
)
from app.services.investigation_store import (  # noqa: E402
    SQLiteRuntimeProjectionStore,
)
from app.services.investigation_tools import InvestigationToolRegistry  # noqa: E402
from app.services.reports import _build_final_report_draft_model  # noqa: E402
from app.services.runtime_event_projector import RuntimeEventProjector  # noqa: E402
from app.services.runtime_graph_reconciliation import (  # noqa: E402
    reconcile_case_runtime_graph,
)
from app.services.staged_attachments import stage_attachment  # noqa: E402

from check_agent_mcp_runtime_bridge import (  # noqa: E402
    EXPECTED_TOOLS,
    TRACEUSB_RUNTIME_CALL_ID_META_KEY,
    _GatewayCapture,
    _McpMethodCapture,
    _completed_response,
    _completed_tool_outcome_is_exact,
    _expected_traceusb_wire_namespace,
    _files_contain,
    _free_loopback_port,
    _function_tool_response,
    _inspect_manifests,
    _inspect_runtime_call_correlation,
    _inspect_runtime_stdout_traceusb_tool_calls,
    _materialize_config,
    _parse_tool_outcome,
    _project_runtime_stdout_notifications,
    _read_json_until,
    _request_bodies_absent_secret,
    _runtime_call_metadata_absent_from_model_requests,
    _sanitized_environment,
    _send_json,
    _start_output_reader,
    _wait_for_server,
)


CASE_ID = "CASE-20260728-IOC-CONCLUSION"
RUNTIME_INSTANCE_ID = "RUNTIME-IOC-CONCLUSION-GOLDEN"
PROBE_USER_MESSAGE = (
    "Import the two staged synthetic Windows Evidence files, promote the exact "
    "IPv4 candidate, correlate the bounded connection and process records, "
    "create only an independent-security Finding, then generate Review and "
    "brief Final Report artifacts. Do not claim maliciousness, infection, or "
    "incident attribution."
)
FINAL_NARRATIVE = (
    "The bounded synthetic observation was recorded as an independent security "
    "finding; IOC maliciousness, infection, and incident attribution remain "
    "unproven."
)
EXPECTED_DOMAIN_TOOL_COUNT = 42
EXPECTED_DOMAIN_CALLS = [
    "staged_attachment_list",
    "evidence_import_staged_batch",
    "ioc_candidate_promote",
    "triage_correlation_analyze",
    "claim_propose",
    "investigation_review_generate",
    "final_report_draft_generate",
]
if len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER) != EXPECTED_DOMAIN_TOOL_COUNT:
    raise RuntimeError(
        "Update the IOC-to-Conclusion Golden Scenario for the exact Tool boundary."
    )

LIST_RUNTIME_CALL_ID = "call-ioc-conclusion-staged-list"
IMPORT_RUNTIME_CALL_ID = "call-ioc-conclusion-import"
PROMOTE_RUNTIME_CALL_ID = "call-ioc-conclusion-promote"
TRIAGE_RUNTIME_CALL_ID = "call-ioc-conclusion-triage"
CLAIM_RUNTIME_CALL_ID = "call-ioc-conclusion-claim"
REVIEW_RUNTIME_CALL_ID = "call-ioc-conclusion-review"
REPORT_RUNTIME_CALL_ID = "call-ioc-conclusion-report"

NETSTAT_FILENAME = "ioc-conclusion-netstat.csv"
PROCESS_FILENAME = "ioc-conclusion-processes.csv"
NETSTAT_BYTES = (
    "collected_at,timezone,hostname,local_address,local_port,foreign_address,"
    "foreign_port,state,pid,process_name\n"
    "2026-07-28 09:15:00,+08:00,HOST-DELTA,192.168.50.23,53544,"
    "203.0.113.23,443,ESTABLISHED,4104,synthetic-agent.exe\n"
).encode("utf-8")
PROCESS_BYTES = (
    "collected_at,timezone,hostname,pid,ppid,process_name,process_path,user,"
    "command_line,signature_status,sha256\n"
    "2026-07-28 09:15:00,+08:00,HOST-DELTA,4104,1988,"
    r"synthetic-agent.exe,C:\Synthetic\synthetic-agent.exe,"
    "HOST-DELTA\\synthetic-user,"
    r'"C:\Synthetic\synthetic-agent.exe --observe",unsigned,'
    "7f4d5f4d0b8a5bb4a7d11d6ad8e70f9a0a4bd3c924e8269f4dbd573aa0ef0101\n"
).encode("utf-8")


def _batch_evidence_map(
    outcome: TraceUSBToolOutcomeV1 | None,
) -> dict[str, str] | None:
    if not _completed_tool_outcome_is_exact(
        outcome,
        tool_name="evidence_import_staged_batch",
    ):
        return None
    assert outcome is not None
    results = outcome.details.get("results")
    if not isinstance(results, list) or len(results) != 2:
        return None
    mapped: dict[str, str] = {}
    for item in results:
        if not isinstance(item, dict) or item.get("status") != "imported":
            return None
        attachment_id = item.get("attachment_id")
        evidence = item.get("evidence")
        evidence_id = (
            evidence.get("evidence_id") if isinstance(evidence, dict) else None
        )
        if (
            not isinstance(attachment_id, str)
            or not attachment_id
            or not isinstance(evidence_id, str)
            or not evidence_id
        ):
            return None
        mapped[attachment_id] = evidence_id
    return mapped if len(mapped) == 2 else None


def _claim_arguments_from_outcomes(
    promotion: TraceUSBToolOutcomeV1 | None,
    triage: TraceUSBToolOutcomeV1 | None,
) -> dict[str, Any] | None:
    if (
        not _completed_tool_outcome_is_exact(
            promotion,
            tool_name="ioc_candidate_promote",
        )
        or promotion is None
        or promotion.details.get("content_type") != "ioc_candidate_promotion"
        or promotion.details.get("ioc_type") != "ipv4"
        or promotion.details.get("ioc_value") != "203.0.113.23"
        or promotion.details.get("candidate_only") is not True
        or promotion.details.get("reputation_checked") is not False
        or promotion.details.get("confirmed_fact") is not False
        or promotion.details.get("incident_attribution") is not False
        or len(promotion.evidence_ids) != 1
    ):
        return None
    if (
        not _completed_tool_outcome_is_exact(
            triage,
            tool_name="triage_correlation_analyze",
        )
        or triage is None
        or triage.details.get("content_type")
        != "triage_correlation_analysis"
        or triage.details.get("match_count") != 1
        or triage.details.get("coverage_limited_to_requested_evidence")
        is not True
        or triage.details.get("ioc_values_are_query_hints") is not True
        or triage.details.get("confirmed_fact") is not False
        or len(triage.evidence_ids) != 2
        or promotion.evidence_ids[0] not in triage.evidence_ids
    ):
        return None
    matches = triage.details.get("matches")
    if not isinstance(matches, list) or len(matches) != 1:
        return None
    match = matches[0]
    if (
        not isinstance(match, dict)
        or match.get("hostname") != "HOST-DELTA"
        or match.get("host_ip") != "192.168.50.23"
        or match.get("remote_ip") != "203.0.113.23"
        or str(match.get("remote_port")) != "443"
        or match.get("process_name") != "synthetic-agent.exe"
        or sorted(match.get("evidence_refs") or [])
        != sorted(triage.evidence_ids)
    ):
        return None
    evidence_ids = sorted(triage.evidence_ids)
    proposal = {
        "text": (
            "Within the synthetic 2026-07-28 09:15 +08:00 collection window, "
            "HOST-DELTA process synthetic-agent.exe had an observed TCP "
            "connection to 203.0.113.23:443."
        ),
        "requested_classification": "confirmed",
        "evidence_ids": evidence_ids,
        "source_tool_call_ids": [
            PROMOTE_RUNTIME_CALL_ID,
            TRIAGE_RUNTIME_CALL_ID,
        ],
        "finding": {
            "finding_category": "independent_security_finding",
            "disposition": "confirmed",
            "coverage": {
                "time_range": {
                    "start": "2026-07-28T09:15:00+08:00",
                    "end": "2026-07-28T09:15:00+08:00",
                },
                "data_source_evidence_ids": evidence_ids,
                "targets": ["203.0.113.23:443", "HOST-DELTA"],
                "query_or_method": (
                    "Exact IPv4 candidate promotion followed by bounded "
                    "windows_netstat/windows_process PID correlation."
                ),
                "collection_position": "Synthetic HOST-DELTA live triage export",
                "known_limitations": [
                    "The observation does not establish IOC maliciousness.",
                    "The observation does not establish host infection.",
                    "The observation does not establish incident attribution or historical activity.",
                    "Coverage is limited to the two requested synthetic Evidence files.",
                ],
            },
        },
    }
    return ClaimProposal.model_validate(proposal).model_dump(mode="json")


def _gateway_handler(capture: _GatewayCapture):
    class Handler(BaseHTTPRequestHandler):
        server_version = "TraceUSBIOCConclusionProbe/1"

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self.send_error(400)
                return
            request_number = capture.append(body)
            if request_number == 1:
                arguments = {"limit": 20}
                call_id = LIST_RUNTIME_CALL_ID
                tool_name = "staged_attachment_list"
            elif request_number == 2:
                arguments = {
                    "items": [
                        {
                            "attachment_id": capture.staged_attachment_ids[0],
                            "source_type": "windows_netstat",
                        },
                        {
                            "attachment_id": capture.staged_attachment_ids[1],
                            "source_type": "windows_process",
                        },
                    ]
                }
                call_id = IMPORT_RUNTIME_CALL_ID
                tool_name = "evidence_import_staged_batch"
            elif request_number == 3:
                with capture.lock:
                    requests = list(capture.requests)
                evidence_map = _batch_evidence_map(
                    _parse_tool_outcome(requests, call_id=IMPORT_RUNTIME_CALL_ID)
                )
                if evidence_map is None:
                    self.send_error(500, "Batch import outcome is not authoritative")
                    return
                arguments = {
                    "evidence_id": evidence_map[
                        capture.staged_attachment_ids[0]
                    ],
                    "ioc_type": "ipv4",
                    "value": "203.0.113.23",
                }
                call_id = PROMOTE_RUNTIME_CALL_ID
                tool_name = "ioc_candidate_promote"
            elif request_number == 4:
                with capture.lock:
                    requests = list(capture.requests)
                evidence_map = _batch_evidence_map(
                    _parse_tool_outcome(requests, call_id=IMPORT_RUNTIME_CALL_ID)
                )
                if evidence_map is None:
                    self.send_error(500, "Batch import outcome is not authoritative")
                    return
                arguments = {
                    "evidence_ids": sorted(evidence_map.values()),
                    "ioc_ipv4s": ["203.0.113.23"],
                }
                call_id = TRIAGE_RUNTIME_CALL_ID
                tool_name = "triage_correlation_analyze"
            elif request_number == 5:
                with capture.lock:
                    requests = list(capture.requests)
                arguments = _claim_arguments_from_outcomes(
                    _parse_tool_outcome(
                        requests,
                        call_id=PROMOTE_RUNTIME_CALL_ID,
                    ),
                    _parse_tool_outcome(
                        requests,
                        call_id=TRIAGE_RUNTIME_CALL_ID,
                    ),
                )
                if arguments is None:
                    self.send_error(
                        500,
                        "Promotion/Triage outcomes are not Claim-authoritative",
                    )
                    return
                call_id = CLAIM_RUNTIME_CALL_ID
                tool_name = "claim_propose"
            elif request_number == 6:
                arguments = {}
                call_id = REVIEW_RUNTIME_CALL_ID
                tool_name = "investigation_review_generate"
            elif request_number == 7:
                arguments = {"variant": "brief"}
                call_id = REPORT_RUNTIME_CALL_ID
                tool_name = "final_report_draft_generate"
            else:
                payload = _completed_response(
                    f"response-ioc-conclusion-{request_number}",
                    assistant_text=FINAL_NARRATIVE,
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return

            capture.append_model_call(
                runtime_call_id=call_id,
                tool_name=tool_name,
                arguments=arguments,
            )
            payload = _function_tool_response(
                f"response-ioc-conclusion-{request_number}",
                call_id=call_id,
                tool_name=tool_name,
                arguments=arguments,
                namespace="mcp__traceusb",
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    return Handler


def _artifact_outcome_valid(
    runtime: RuntimePaths,
    outcome: TraceUSBToolOutcomeV1 | None,
    *,
    tool_name: str,
) -> bool:
    if (
        not _completed_tool_outcome_is_exact(outcome, tool_name=tool_name)
        or outcome is None
        or not outcome.artifact_refs
        or not outcome.audit_ids
        or outcome.side_effects.writes_files is not True
        or outcome.side_effects.writes_audit is not True
        or outcome.side_effects.executes_command is not False
    ):
        return False
    for artifact in outcome.artifact_refs:
        if not artifact.rel_path.startswith(f"cases/{CASE_ID}/"):
            return False
        path = runtime.abs_from_rel(artifact.rel_path)
        if (
            not path.is_file()
            or sha256(path.read_bytes()).hexdigest() != artifact.sha256
        ):
            return False
    serialized = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False)
    return str(runtime.traceusb_home) not in serialized


def _read_json_artifact(
    runtime: RuntimePaths,
    outcome: TraceUSBToolOutcomeV1 | None,
) -> dict[str, Any] | None:
    """Read one bounded JSON artifact through its portable ArtifactRef.

    The Runtime outcome remains the authority for the artifact path and hash;
    this helper deliberately refuses arbitrary paths so the golden contract
    cannot accidentally consume a second, out-of-band report source.
    """

    if outcome is None:
        return None
    for artifact in outcome.artifact_refs:
        if not artifact.rel_path.endswith(".json"):
            continue
        if not artifact.rel_path.startswith(f"cases/{CASE_ID}/"):
            return None
        path = runtime.abs_from_rel(artifact.rel_path)
        if not path.is_file():
            return None
        if sha256(path.read_bytes()).hexdigest() != artifact.sha256:
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None
    return None


def _claim_authority_identity(claim_projection: Any) -> dict[str, Any] | None:
    """Normalize the four identity fields shared by all confirmed surfaces."""

    if not isinstance(claim_projection, dict):
        return None
    claim_id = claim_projection.get("claim_id")
    evidence_ids = claim_projection.get("valid_evidence_ids")
    source_tool_call_ids = claim_projection.get("source_tool_call_ids")
    audit_id = claim_projection.get("audit_id")
    if (
        not isinstance(claim_id, str)
        or not claim_id
        or not isinstance(evidence_ids, list)
        or not evidence_ids
        or any(not isinstance(item, str) or not item for item in evidence_ids)
        or len(evidence_ids) != len(set(evidence_ids))
        or not isinstance(source_tool_call_ids, list)
        or not source_tool_call_ids
        or any(
            not isinstance(item, str) or not item
            for item in source_tool_call_ids
        )
        or len(source_tool_call_ids) != len(set(source_tool_call_ids))
        or not isinstance(audit_id, str)
        or not audit_id
    ):
        return None
    return {
        "claim_id": claim_id,
        "evidence_ids": sorted(evidence_ids),
        "source_tool_call_ids": sorted(source_tool_call_ids),
        "audit_id": audit_id,
    }


def _surface_authority_matches(
    value: Any,
    expected: dict[str, Any],
) -> bool:
    if not isinstance(value, dict):
        return False
    return all(
        value.get(key) == expected[key]
        for key in (
            "claim_id",
            "evidence_ids",
            "source_tool_call_ids",
            "audit_id",
        )
    )


def _protected_value_present(
    payloads: list[Any],
    protected_values: tuple[str, ...],
) -> bool:
    """Detect protected values in JSON payloads, including escaped strings."""

    serialized = "\n".join(
        json.dumps(item, ensure_ascii=False, sort_keys=True)
        for item in payloads
        if item is not None
    )
    for value in protected_values:
        if not value:
            continue
        escaped = json.dumps(value, ensure_ascii=False)[1:-1]
        if value in serialized or escaped in serialized:
            return True
    return False


def _surface_contract(
    runtime: RuntimePaths,
    *,
    claim_projection: dict[str, Any] | None,
    agent_chat: dict[str, Any] | None,
    findings: dict[str, Any] | None,
    review: dict[str, Any] | None,
    report_model: dict[str, Any] | None,
    dossier: dict[str, Any] | None,
    handoff_snapshot: dict[str, Any] | None,
    handoff_item: dict[str, Any] | None,
    handoff_history: dict[str, Any] | None,
    handoff_download_verified: bool,
    read_side_effects_unchanged: bool,
    secret_values: tuple[str, ...],
    review_consumer_projection: dict[str, Any] | None = None,
    review_consumer_verification: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate the additive terminal-to-dossier/handoff authority contract.

    This function is intentionally pure with respect to case state: all
    arguments are already-produced projections.  It makes a mismatch visible
    instead of repairing or re-projecting a stale surface.
    """

    expected = _claim_authority_identity(claim_projection)
    finding_items = (
        findings.get("findings")
        if isinstance(findings, dict)
        else []
    )
    finding_items = finding_items if isinstance(finding_items, list) else []
    confirmed_findings = [
        item
        for item in finding_items
        if isinstance(item, dict) and item.get("confirmed_fact") is True
    ]
    finding = confirmed_findings[0] if len(confirmed_findings) == 1 else {}
    review_authority = review.get("claim_authority") if isinstance(review, dict) else None
    report_authority = (
        report_model.get("claim_authority")
        if isinstance(report_model, dict)
        else None
    )
    dossier_refs = {}
    if isinstance(dossier, dict) and isinstance(dossier.get("summary"), dict):
        refs = dossier["summary"].get("refs")
        if isinstance(refs, dict):
            dossier_refs = refs
    latest_handoff = (
        dossier.get("latest_handoff")
        if isinstance(dossier, dict)
        else None
    )
    latest_handoff = latest_handoff if isinstance(latest_handoff, dict) else {}
    snapshot_authority = None
    if isinstance(handoff_snapshot, dict):
        authority = handoff_snapshot.get("authority")
        if isinstance(authority, dict):
            snapshot_authority = authority.get("verified_claim_authority")
    readiness = (
        handoff_item.get("continuation_readiness")
        if isinstance(handoff_item, dict)
        else None
    )
    readiness = readiness if isinstance(readiness, dict) else {}

    chat_tool_calls = (
        agent_chat.get("tool_calls") if isinstance(agent_chat, dict) else []
    )
    chat_tool_calls = chat_tool_calls if isinstance(chat_tool_calls, list) else []
    chat_claim_call = next(
        (
            item
            for item in chat_tool_calls
            if isinstance(item, dict) and item.get("tool_name") == "claim_propose"
        ),
        {},
    )
    chat_refs = (
        agent_chat.get("evidence_refs") if isinstance(agent_chat, dict) else []
    )
    chat_refs = chat_refs if isinstance(chat_refs, list) else []

    path_checked_payloads = [findings, report_model, dossier, handoff_snapshot]
    protected_values_absent = not _protected_value_present(
        path_checked_payloads,
        (
            str(runtime.traceusb_home),
            NETSTAT_BYTES.decode("utf-8"),
            PROCESS_BYTES.decode("utf-8"),
        ),
    )
    surface_secret_absent = not _protected_value_present(
        [findings, review, report_model, dossier, handoff_snapshot],
        secret_values,
    )
    agent_chat_secret_absent = not _protected_value_present(
        [agent_chat],
        ("MiniMax_API_KEY", *secret_values),
    )

    expected_claim_id = expected.get("claim_id") if expected else ""
    expected_evidence = expected.get("evidence_ids", []) if expected else []
    expected_sources = expected.get("source_tool_call_ids", []) if expected else []
    expected_audit = expected.get("audit_id") if expected else ""
    findings_parity = bool(
        expected
        and len(confirmed_findings) == 1
        and finding.get("claim_id") == expected_claim_id
        and sorted(finding.get("evidence_refs") or []) == expected_evidence
        and sorted(finding.get("source_tool_call_ids") or []) == expected_sources
        and finding.get("audit_id") == expected_audit
        and _surface_authority_matches(
            {
                "claim_id": finding.get("claim_id"),
                "evidence_ids": sorted(finding.get("evidence_refs") or []),
                "source_tool_call_ids": sorted(
                    finding.get("source_tool_call_ids") or []
                ),
                "audit_id": finding.get("audit_id"),
            },
            expected,
        )
    )
    dossier_parity = bool(
        expected
        and dossier_refs.get("confirmed_claim_ids") == [expected_claim_id]
        and sorted(dossier_refs.get("evidence_ids") or []) == expected_evidence
        and expected_claim_id in (latest_handoff.get("claim_refs") or [])
        and set(expected_evidence).issubset(set(latest_handoff.get("evidence_refs") or []))
        and expected_audit in (latest_handoff.get("audit_refs") or [])
    )
    readiness_parity = bool(
        expected
        and readiness.get("status") in {"ready", "review_required", "unavailable"}
        and expected_claim_id in (readiness.get("claim_refs") or [])
        and set(expected_evidence).issubset(set(readiness.get("evidence_refs") or []))
        and expected_audit in (readiness.get("audit_refs") or [])
        and readiness.get("advisory") is True
        and readiness.get("confirmed_fact") is False
    )
    chat_parity = bool(
        expected
        and isinstance(agent_chat, dict)
        and agent_chat.get("advisory") is True
        and agent_chat.get("confirmed_fact") is False
        and set(expected_evidence).issubset(set(chat_refs))
        and sorted(chat_claim_call.get("evidence_refs") or []) == expected_evidence
        and sorted(chat_claim_call.get("audit_refs") or []) == [expected_audit]
    )
    # Report/Review authority adapters also include a schema/source envelope;
    # compare the identity keys independently to tolerate harmless metadata.
    review_parity = bool(
        expected
        and isinstance(review_authority, dict)
        and review_authority.get("verified_claim_ids") == [expected_claim_id]
        and sorted(review_authority.get("evidence_ids") or []) == expected_evidence
        and sorted(review_authority.get("source_tool_call_ids") or []) == expected_sources
        and sorted(review_authority.get("claim_audit_ids") or []) == [expected_audit]
    )
    report_parity = bool(
        expected
        and isinstance(report_authority, dict)
        and report_authority.get("verified_claim_ids") == [expected_claim_id]
        and sorted(report_authority.get("evidence_ids") or []) == expected_evidence
        and sorted(report_authority.get("source_tool_call_ids") or []) == expected_sources
        and sorted(report_authority.get("claim_audit_ids") or []) == [expected_audit]
    )
    case_parity = bool(
        expected
        and isinstance(agent_chat, dict)
        and agent_chat.get("case_id") == CASE_ID
        and isinstance(findings, dict)
        and findings.get("case_id") == CASE_ID
        and isinstance(review, dict)
        and review.get("case_id") == CASE_ID
        and isinstance(report_model, dict)
        and isinstance(report_model.get("case"), dict)
        and report_model["case"].get("case_id") == CASE_ID
        and isinstance(dossier, dict)
        and dossier.get("case_id") == CASE_ID
        and isinstance(handoff_snapshot, dict)
        and handoff_snapshot.get("case_id") == CASE_ID
        and isinstance(handoff_item, dict)
        and handoff_item.get("case_id") == CASE_ID
        and isinstance(handoff_history, dict)
        and handoff_history.get("case_id") == CASE_ID
    )
    handoff_parity = bool(
        expected
        and isinstance(snapshot_authority, dict)
        and snapshot_authority.get("verified_claim_ids") == [expected_claim_id]
        and sorted(snapshot_authority.get("evidence_ids") or []) == expected_evidence
        and sorted(snapshot_authority.get("source_tool_call_ids") or []) == expected_sources
        and sorted(snapshot_authority.get("claim_audit_ids") or []) == [expected_audit]
    )
    side_effect_free = bool(
        read_side_effects_unchanged
        and isinstance(dossier, dict)
        and dossier.get("side_effects") == {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_commands": False,
        }
        and isinstance(handoff_item, dict)
        and isinstance(handoff_history, dict)
        and handoff_history.get("side_effects") == {
            "writes_files": False,
            "writes_audit": False,
            "writes_case_db": False,
            "writes_graph": False,
            "writes_tasks": False,
            "writes_evidence_record": False,
            "writes_command": False,
            "calls_llm": False,
            "executes_commands": False,
            "creates_confirmed_fact": False,
        }
    )
    consumer_projection_payload = (
        json.dumps(review_consumer_projection, ensure_ascii=False, sort_keys=True)
        if isinstance(review_consumer_projection, dict)
        else ""
    )
    consumer_projection_valid = (
        review_consumer_projection is None
        or (
            review_consumer_projection.get("schema_version")
            == "traceusb.investigation_review_consumer.v1"
            and review_consumer_projection.get("review_schema_version")
            == "traceusb.investigation_review.v1"
            and review_consumer_projection.get("case_id") == CASE_ID
            and review_consumer_projection.get("advisory") is True
            and review_consumer_projection.get("confirmed_fact") is False
            and "abs_path" not in consumer_projection_payload
            and "stdout" not in consumer_projection_payload.lower()
            and "stderr" not in consumer_projection_payload.lower()
            and "raw_" not in consumer_projection_payload.lower()
            and not _protected_value_present(
                [consumer_projection_payload],
                (str(runtime.traceusb_home), *secret_values),
            )
        )
    )
    consumer_artifacts_revalidated = (
        review_consumer_verification is None
        or (
            review_consumer_verification.get("status") == "pass"
            and review_consumer_verification.get("case_id") == CASE_ID
            and review_consumer_verification.get("schema_version")
            == "traceusb.investigation_review_consumer.v1"
        )
    )
    consumer_read_only = (
        review_consumer_projection is None
        or (
            isinstance(review_consumer_projection.get("side_effects"), dict)
            and review_consumer_projection.get("side_effects")
            == {
                "writes_files": False,
                "writes_audit": False,
                "writes_case_db": False,
                "calls_llm": False,
                "executes_commands": False,
            }
        )
    )
    consumer_artifact_semantics = (
        review_consumer_projection is None
        or (
            isinstance(review_consumer_projection.get("artifact_refs"), list)
            and all(
                isinstance(item, dict)
                and item.get("advisory") is True
                and item.get("confirmed_fact") is False
                for item in review_consumer_projection["artifact_refs"]
            )
        )
    )
    checks = {
        "claim_authority_available": expected is not None,
        "agent_chat_advisory_only": chat_parity,
        "findings_claim_authority_parity": findings_parity,
        "review_claim_authority_parity": review_parity,
        "report_claim_authority_parity": report_parity,
        "surface_case_provenance_parity": case_parity,
        "dossier_claim_refs_parity": dossier_parity,
        "handoff_snapshot_authority_parity": handoff_parity,
        "handoff_readiness_refs_parity": readiness_parity,
        "handoff_readiness_status_bounded": (
            readiness.get("status") in {"ready", "review_required", "unavailable"}
        ),
        "handoff_download_revalidated": handoff_download_verified,
        "read_surfaces_side_effect_free": side_effect_free,
        "surface_secret_path_raw_absent": protected_values_absent,
        "surface_secret_payload_absent": surface_secret_absent,
        "agent_chat_secret_absent": agent_chat_secret_absent,
        "review_consumer_projection_valid": consumer_projection_valid,
        "review_consumer_artifacts_revalidated": consumer_artifacts_revalidated,
        "review_consumer_read_only": consumer_read_only,
        "review_consumer_artifact_semantics": consumer_artifact_semantics,
    }
    return {
        "schema_version": "traceusb.agent_evidence_backed_conclusion_contract.v1",
        "status": "pass" if all(checks.values()) else "fail",
        "checks": checks,
        "claim_authority": expected or {},
        "handoff_continuation_status": readiness.get("status", "unavailable"),
    }


def _negative_contract_fixtures(
    claim_projection: dict[str, Any] | None,
) -> dict[str, bool]:
    """Exercise fail-closed contract mutations without touching Case authority."""

    expected = _claim_authority_identity(claim_projection)
    if expected is None or not isinstance(claim_projection, dict):
        return {
            "missing_evidence_rejected": False,
            "stale_claim_rejected": False,
            "cross_case_rejected": False,
            "outcome_unknown_not_confirmed": False,
            "advisory_not_confirmed": False,
            "secret_payload_rejected": False,
        }

    def accepted(value: dict[str, Any], *, case_id: str = CASE_ID) -> bool:
        return bool(
            case_id == CASE_ID
            and value.get("decision") == "accepted"
            and value.get("effective_classification") == "confirmed"
            and value.get("confirmed_fact") is True
            and value.get("advisory") is False
            and _claim_authority_identity(value) == expected
        )

    missing = dict(claim_projection)
    missing["valid_evidence_ids"] = []
    stale = dict(claim_projection)
    stale["audit_id"] = "AUD-TAMPERED-CONTRACT"
    unknown = dict(claim_projection)
    unknown["confirmed_fact"] = False
    advisory = dict(claim_projection)
    advisory["advisory"] = True
    secret_payload = json.dumps(
        {"assistant_message": "MiniMax_API_KEY=synthetic-secret"},
        ensure_ascii=False,
    )
    return {
        "missing_evidence_rejected": not accepted(missing),
        "stale_claim_rejected": not accepted(stale),
        "cross_case_rejected": not accepted(dict(claim_projection), case_id="CASE-CROSS-CASE"),
        "outcome_unknown_not_confirmed": not accepted(unknown),
        "advisory_not_confirmed": not accepted(advisory),
        "secret_payload_rejected": _protected_value_present(
            [secret_payload],
            ("MiniMax_API_KEY", "synthetic-secret"),
        ),
    }


def _review_consumer_negative_fixtures(
    runtime: RuntimePaths,
    review: dict[str, Any] | None,
    *,
    current_evidence_ids: set[str],
    secret_values: tuple[str, ...],
) -> dict[str, bool]:
    """Exercise Review projection/verifier failure paths in a disposable copy."""

    names = {
        "raw_field_rejected": False,
        "secret_rejected": False,
        "cross_case_rejected": False,
        "cross_case_evidence_rejected": False,
        "traversal_rejected": False,
        "missing_artifact_rejected": False,
        "tampered_hash_rejected": False,
        "artifact_advisory_rejected": False,
        "artifact_confirmed_rejected": False,
        "projection_semantics_tamper_rejected": False,
    }
    if not isinstance(review, dict):
        return names
    fixture_review = deepcopy(review)
    fixture_artifacts = fixture_review.get("artifact_refs")
    if not isinstance(fixture_artifacts, list):
        fixture_artifacts = []
        fixture_review["artifact_refs"] = fixture_artifacts
    if not fixture_artifacts:
        review_dir = runtime.abs_from_rel(f"cases/{CASE_ID}/reports/reviews")
        review_file = next(iter(sorted(review_dir.glob("*.json"))), None)
        if review_file is None:
            return names
        review_bytes = review_file.read_bytes()
        fixture_artifacts.append(
            {
                "category": "consumer_fixture",
                "rel_path": runtime.rel_to_home(review_file).as_posix(),
                "abs_path": str(review_file.resolve()),
                "sha256": sha256(review_bytes).hexdigest(),
                "size": len(review_bytes),
                "evidence_ids": sorted(current_evidence_ids)[:1],
                "advisory": True,
                "confirmed_fact": False,
            }
        )

    def rejects_projection(value: dict[str, Any]) -> bool:
        try:
            project_investigation_review_for_consumption(
                value,
                expected_case_id=CASE_ID,
                current_evidence_ids=current_evidence_ids,
                secret_values=secret_values,
            )
        except InvestigationReviewConsumerError:
            return True
        return False

    raw_field = deepcopy(fixture_review)
    artifacts = raw_field.get("artifact_refs")
    if isinstance(artifacts, list) and artifacts and isinstance(artifacts[0], dict):
        artifacts[0]["stdout"] = "synthetic raw command output"
        names["raw_field_rejected"] = rejects_projection(raw_field)

    secret = deepcopy(fixture_review)
    secret["review_id"] = "MiniMax_API_KEY=synthetic-secret"
    names["secret_rejected"] = rejects_projection(secret)

    cross_case = deepcopy(fixture_review)
    cross_case["case_id"] = "CASE-CROSS-CASE"
    names["cross_case_rejected"] = rejects_projection(cross_case)

    cross_case_evidence = deepcopy(fixture_review)
    authority = cross_case_evidence.get("claim_authority")
    if isinstance(authority, dict):
        authority["evidence_ids"] = ["EV-CROSS-CASE-001"]
        names["cross_case_evidence_rejected"] = rejects_projection(cross_case_evidence)

    traversal = deepcopy(fixture_review)
    artifacts = traversal.get("artifact_refs")
    if isinstance(artifacts, list) and artifacts and isinstance(artifacts[0], dict):
        artifacts[0]["rel_path"] = "cases/" + CASE_ID + "/../outside.json"
        names["traversal_rejected"] = rejects_projection(traversal)

    artifact_advisory = deepcopy(fixture_review)
    artifacts = artifact_advisory.get("artifact_refs")
    if isinstance(artifacts, list) and artifacts and isinstance(artifacts[0], dict):
        artifacts[0]["advisory"] = False
        names["artifact_advisory_rejected"] = rejects_projection(artifact_advisory)

    artifact_confirmed = deepcopy(fixture_review)
    artifacts = artifact_confirmed.get("artifact_refs")
    if isinstance(artifacts, list) and artifacts and isinstance(artifacts[0], dict):
        artifacts[0]["confirmed_fact"] = True
        names["artifact_confirmed_rejected"] = rejects_projection(artifact_confirmed)

    try:
        projection = project_investigation_review_for_consumption(
            fixture_review,
            expected_case_id=CASE_ID,
            current_evidence_ids=current_evidence_ids,
            secret_values=secret_values,
        )
    except InvestigationReviewConsumerError:
        return names

    missing = deepcopy(projection)
    if missing.get("artifact_refs"):
        missing["artifact_refs"][0]["rel_path"] = (
            f"cases/{CASE_ID}/reports/reviews/missing-consumer-artifact.json"
        )
        try:
            verify_investigation_review_consumer_artifacts(
                runtime,
                missing,
                expected_case_id=CASE_ID,
            )
        except InvestigationReviewConsumerError:
            names["missing_artifact_rejected"] = True

    tampered = deepcopy(projection)
    if tampered.get("artifact_refs"):
        tampered["artifact_refs"][0]["sha256"] = "0" * 64
        try:
            verify_investigation_review_consumer_artifacts(
                runtime,
                tampered,
                expected_case_id=CASE_ID,
            )
        except InvestigationReviewConsumerError:
            names["tampered_hash_rejected"] = True

    semantic_tamper = deepcopy(projection)
    if semantic_tamper.get("artifact_refs"):
        semantic_tamper["artifact_refs"][0]["confirmed_fact"] = True
        try:
            verify_investigation_review_consumer_artifacts(
                runtime,
                semantic_tamper,
                expected_case_id=CASE_ID,
            )
        except InvestigationReviewConsumerError:
            names["projection_semantics_tamper_rejected"] = True
    return names


def _graph_semantics(
    runtime: RuntimePaths,
    *,
    claim_outcome: TraceUSBToolOutcomeV1 | None,
) -> dict[str, Any]:
    result = {
        "reconciled": False,
        "candidate_node_preserved": False,
        "confirmed_independent_finding_projected": False,
        "no_incident_attribution": False,
        "no_confirmed_source_host_edge": False,
    }
    if claim_outcome is None:
        return result
    reconcile = reconcile_case_runtime_graph(runtime, case_id=CASE_ID)
    graph = read_graph(runtime, CASE_ID)
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    candidate_nodes = [
        node
        for node in nodes
        if node.get("node_type") == "ClueNode"
        and node.get("label") == "203.0.113.23"
        and node.get("status") == "candidate"
    ]
    confirmed_findings: list[dict[str, Any]] = []
    incident_attribution = False
    for node in nodes:
        properties = node.get("properties")
        if not isinstance(properties, dict):
            continue
        finding = properties.get("finding")
        if not isinstance(finding, dict):
            continue
        if finding.get("finding_category") == "incident_attribution":
            incident_attribution = True
        if (
            node.get("status") == "confirmed"
            and properties.get("confirmed_fact") is True
            and finding.get("finding_category")
            == "independent_security_finding"
            and finding.get("disposition") == "confirmed"
        ):
            confirmed_findings.append(node)
    attributed_edges = [
        edge
        for edge in edges
        if "attribut" in str(edge.get("edge_type") or "").lower()
        or "source_host" in str(edge.get("edge_type") or "").lower()
    ]
    result.update(
        {
            "reconciled": bool(
                reconcile.get("confirmed", {}).get("projected_claim_ids")
                or reconcile.get("confirmed", {}).get("repaired_claim_ids")
            ),
            "candidate_node_preserved": len(candidate_nodes) == 1,
            "confirmed_independent_finding_projected": (
                len(confirmed_findings) == 1
            ),
            "no_incident_attribution": not incident_attribution,
            "no_confirmed_source_host_edge": not attributed_edges,
        }
    )
    return result


def probe_ioc_conclusion_runtime(
    *,
    runtime_path: Path,
    config_template: Path,
    probe_root: Path,
    timeout_seconds: float,
) -> dict[str, Any]:
    probe_root = probe_root.resolve()
    traceusb_home = probe_root / "traceusb-home"
    codex_home = (
        traceusb_home
        / "cases"
        / CASE_ID
        / "ai"
        / "runtime"
        / "codex-home"
    )
    codex_home.mkdir(parents=True, exist_ok=True)
    runtime = RuntimePaths.from_home(traceusb_home)
    create_case_workspace(
        runtime,
        CASE_ID,
        "Runtime IOC-to-Conclusion Golden Scenario",
        "Synthetic Lab",
    )
    staged = (
        stage_attachment(
            runtime,
            CASE_ID,
            NETSTAT_FILENAME,
            BytesIO(NETSTAT_BYTES),
        ),
        stage_attachment(
            runtime,
            CASE_ID,
            PROCESS_FILENAME,
            BytesIO(PROCESS_BYTES),
        ),
    )

    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(
            case_id=CASE_ID,
            goal=PROBE_USER_MESSAGE,
            bootstrap_refs={
                "probe": "pinned_runtime_ioc_to_conclusion_golden",
            },
        )
    )
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
    )
    tools = InvestigationToolRegistry(runtime)
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=max(60, min(600, int(timeout_seconds * 4))),
    )
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message=PROBE_USER_MESSAGE,
        secret_values=(grant.capability,),
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )

    mcp_port = _free_loopback_port()
    mcp_capture = _McpMethodCapture()
    mcp_server = uvicorn.Server(
        uvicorn.Config(
            create_internal_agent_mcp_app(
                bridge,
                method_observer=mcp_capture.append,
                request_observer=mcp_capture.append_request,
            ),
            host="127.0.0.1",
            port=mcp_port,
            access_log=False,
            log_level="error",
        )
    )
    mcp_thread = threading.Thread(target=mcp_server.run, daemon=True)
    mcp_thread.start()
    _wait_for_server(mcp_port, mcp_thread)

    capture = _GatewayCapture(
        staged_attachment_ids=tuple(item.attachment_id for item in staged)
    )
    gateway = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        _gateway_handler(capture),
    )
    gateway_thread = threading.Thread(
        target=gateway.serve_forever,
        daemon=True,
    )
    gateway_thread.start()
    config_text = _materialize_config(
        config_template,
        gateway.server_address[1],
        mcp_port,
    )
    (codex_home / "config.toml").write_text(config_text, encoding="utf-8")

    environment = _sanitized_environment(codex_home)
    environment["TRACEUSB_MCP_CAPABILITY"] = grant.capability
    environment["TRACEUSB_MCP_RUNTIME_INSTANCE_ID"] = RUNTIME_INSTANCE_ID
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    output_queue: queue.Queue[str] = queue.Queue()
    process: subprocess.Popen[str] | None = None
    stdout_reader: threading.Thread | None = None
    stderr_reader: threading.Thread | None = None
    initialized = False
    thread_started = False
    turn_completed = False
    thread_id = ""
    turn_id = ""
    error = ""
    readers_drained = False
    try:
        process = subprocess.Popen(
            [
                str(runtime_path.resolve()),
                "--listen",
                "stdio://",
                "--strict-config",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=environment,
            cwd=codex_home,
        )
        assert process.stdout is not None and process.stderr is not None
        stdout_reader = _start_output_reader(
            process.stdout,
            output_queue,
            stdout_lines,
        )
        stderr_reader = _start_output_reader(
            process.stderr,
            queue.Queue(),
            stderr_lines,
        )
        _send_json(
            process,
            {
                "method": "initialize",
                "id": 1,
                "params": {
                    "clientInfo": {
                        "name": "traceusb_ioc_conclusion_probe",
                        "title": "TraceUSB IOC-to-Conclusion Golden Scenario",
                        "version": "0.1.0",
                    },
                    "capabilities": {"experimentalApi": False},
                },
            },
        )
        response = _read_json_until(
            output_queue,
            lambda message: message.get("id") == 1,
            timeout_seconds,
        )
        if "error" in response:
            raise RuntimeError(f"initialize failed: {response['error']}")
        initialized = True
        _send_json(process, {"method": "initialized"})
        _send_json(
            process,
            {
                "method": "thread/start",
                "id": 2,
                "params": {
                    "model": "traceusb-runtime-probe",
                    "modelProvider": "traceusb_gateway",
                    "cwd": str(codex_home),
                    "approvalPolicy": "never",
                    "sandbox": "read-only",
                    "ephemeral": True,
                    "baseInstructions": (
                        "Use only the supplied TraceUSB MCP tools. Preserve "
                        "Evidence boundaries and do not infer attribution."
                    ),
                },
            },
        )
        response = _read_json_until(
            output_queue,
            lambda message: message.get("id") == 2,
            timeout_seconds,
        )
        if "error" in response:
            raise RuntimeError(f"thread/start failed: {response['error']}")
        thread_started = True
        thread_id = response["result"]["thread"]["id"]
        _send_json(
            process,
            {
                "method": "turn/start",
                "id": 3,
                "params": {
                    "threadId": thread_id,
                    "input": [
                        {
                            "type": "text",
                            "text": PROBE_USER_MESSAGE,
                            "textElements": [],
                        }
                    ],
                },
            },
        )
        response = _read_json_until(
            output_queue,
            lambda message: message.get("id") == 3,
            timeout_seconds,
        )
        if "error" in response:
            raise RuntimeError(f"turn/start failed: {response['error']}")
        turn_id = response["result"]["turn"]["id"]
        _read_json_until(
            output_queue,
            lambda message: message.get("method") == "turn/completed",
            timeout_seconds,
        )
        turn_completed = True
    except Exception as exc:  # noqa: BLE001 - probe fails closed
        error = f"{type(exc).__name__}: {exc}"
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for reader in (stdout_reader, stderr_reader):
            if reader is not None:
                reader.join(timeout=5)
        readers_drained = bool(
            stdout_reader is not None
            and stderr_reader is not None
            and not stdout_reader.is_alive()
            and not stderr_reader.is_alive()
        )
        gateway.shutdown()
        gateway.server_close()
        gateway_thread.join(timeout=5)
        mcp_server.should_exit = True
        mcp_thread.join(timeout=10)

    with capture.lock:
        requests = list(capture.requests)
        model_calls = list(capture.model_calls)
    with mcp_capture.lock:
        mcp_requests = list(mcp_capture.requests)

    projection = _project_runtime_stdout_notifications(
        stdout_lines,
        projector,
        secret_values=(grant.capability,),
    )
    manifest = _inspect_manifests(
        requests,
        expected_traceusb_namespace=_expected_traceusb_wire_namespace(tools),
    )
    outcomes = {
        call_id: _parse_tool_outcome(requests, call_id=call_id)
        for call_id in (
            LIST_RUNTIME_CALL_ID,
            IMPORT_RUNTIME_CALL_ID,
            PROMOTE_RUNTIME_CALL_ID,
            TRIAGE_RUNTIME_CALL_ID,
            CLAIM_RUNTIME_CALL_ID,
            REVIEW_RUNTIME_CALL_ID,
            REPORT_RUNTIME_CALL_ID,
        )
    }
    list_outcome = outcomes[LIST_RUNTIME_CALL_ID]
    import_outcome = outcomes[IMPORT_RUNTIME_CALL_ID]
    promotion_outcome = outcomes[PROMOTE_RUNTIME_CALL_ID]
    triage_outcome = outcomes[TRIAGE_RUNTIME_CALL_ID]
    claim_outcome = outcomes[CLAIM_RUNTIME_CALL_ID]
    review_outcome = outcomes[REVIEW_RUNTIME_CALL_ID]
    report_outcome = outcomes[REPORT_RUNTIME_CALL_ID]

    aggregate = store.get_run(CASE_ID, run.run_id)
    durable_names = [item.tool_name for item in aggregate.tool_calls]
    durable_completed = all(
        item.status is ToolCallStatus.COMPLETED for item in aggregate.tool_calls
    )
    tool_call_by_runtime_call_id = {
        step.runtime_call_id: call
        for step in aggregate.steps
        for call in aggregate.tool_calls
        if call.step_id == step.step_id
    }
    claim_projection = (
        claim_outcome.details.get("claim_projection")
        if claim_outcome is not None
        else None
    )
    if not isinstance(claim_projection, dict):
        claim_projection = {}
    negative_contract = _negative_contract_fixtures(claim_projection)
    expected_claim_sources = (
        sorted(
            [
                tool_call_by_runtime_call_id[
                    PROMOTE_RUNTIME_CALL_ID
                ].tool_call_id,
                tool_call_by_runtime_call_id[
                    TRIAGE_RUNTIME_CALL_ID
                ].tool_call_id,
            ]
        )
        if {
            PROMOTE_RUNTIME_CALL_ID,
            TRIAGE_RUNTIME_CALL_ID,
        }.issubset(tool_call_by_runtime_call_id)
        else []
    )
    graph = (
        _graph_semantics(runtime, claim_outcome=claim_outcome)
        if not error and turn_completed and durable_completed
        else {
            "reconciled": False,
            "candidate_node_preserved": False,
            "confirmed_independent_finding_projected": False,
            "no_incident_attribution": False,
            "no_confirmed_source_host_edge": False,
        }
    )
    audit_actions = {
        item.get("action_type") for item in list_audit_events(runtime, CASE_ID)
    }
    report_text = ""
    if report_outcome is not None and report_outcome.artifact_refs:
        report_path = runtime.abs_from_rel(report_outcome.artifact_refs[0].rel_path)
        if report_path.is_file():
            report_text = report_path.read_text(encoding="utf-8")

    # Consume the same terminal Run through the production read surfaces.  The
    # Handoff export is the one intentional write in this phase; all subsequent
    # list/download/Dossier operations must remain read-only and must agree with
    # the verified Claim authority emitted by ``claim_propose``.
    agent_chat_response: dict[str, Any] | None = None
    findings_projection: dict[str, Any] | None = None
    review_projection = _read_json_artifact(runtime, review_outcome)
    review_consumer_projection: dict[str, Any] | None = None
    review_consumer_verification: dict[str, Any] | None = None
    review_consumer_negative: dict[str, bool] = {
        "raw_field_rejected": False,
        "secret_rejected": False,
        "cross_case_rejected": False,
        "cross_case_evidence_rejected": False,
        "traversal_rejected": False,
        "missing_artifact_rejected": False,
        "tampered_hash_rejected": False,
        "artifact_advisory_rejected": False,
        "artifact_confirmed_rejected": False,
        "projection_semantics_tamper_rejected": False,
    }
    report_model: dict[str, Any] | None = None
    dossier_projection: dict[str, Any] | None = None
    handoff_export: dict[str, Any] | None = None
    handoff_history: dict[str, Any] | None = None
    handoff_item: dict[str, Any] | None = None
    handoff_snapshot: dict[str, Any] | None = None
    handoff_download_verified = False
    read_side_effects_unchanged = False
    surface_error = ""
    try:
        if not error and turn_completed and durable_completed:
            if not isinstance(review_projection, dict):
                raise InvestigationReviewConsumerError(
                    "Review JSON artifact is unavailable for consumer projection."
                )
            current_evidence_ids = {
                str(item.get("evidence_id") or "")
                for item in list_evidence(runtime, CASE_ID)
            }
            review_consumer_projection = project_investigation_review_for_consumption(
                review_projection,
                expected_case_id=CASE_ID,
                current_evidence_ids=current_evidence_ids,
                secret_values=(
                    grant.capability,
                    os.environ.get("MiniMax_API_KEY", ""),
                ),
            )
            review_consumer_verification = verify_investigation_review_consumer_artifacts(
                runtime,
                review_consumer_projection,
                expected_case_id=CASE_ID,
            )
            review_consumer_negative = _review_consumer_negative_fixtures(
                runtime,
                review_projection,
                current_evidence_ids=current_evidence_ids,
                secret_values=(
                    grant.capability,
                    os.environ.get("MiniMax_API_KEY", ""),
                ),
            )
            agent_chat_response = map_runtime_agent_chat_response(
                runtime,
                case_id=CASE_ID,
                run_id=run.run_id,
                secret_values=(grant.capability,),
                strict_read_only=True,
            )
            findings_projection = build_case_findings(runtime, CASE_ID)
            # The report writer and review writer both consume the production
            # verified-Claim adapters.  Rebuilding the bounded model is read
            # only and lets this probe check the persisted Markdown artifact
            # against the same authority without inventing a second source.
            report_model = _build_final_report_draft_model(
                runtime,
                CASE_ID,
                variant="brief",
            )
            handoff_export = export_investigation_handoff(runtime, CASE_ID)
            counts_after_export = (
                len(list_audit_events(runtime, CASE_ID)),
                len(list_evidence(runtime, CASE_ID)),
                len(list_commands(runtime, CASE_ID)),
            )
            handoff_history = list_investigation_handoffs(runtime, CASE_ID)
            items = handoff_history.get("handoffs", [])
            if isinstance(items, list) and items:
                handoff_item = items[0] if isinstance(items[0], dict) else None
            if handoff_export is not None:
                snapshot_rel = handoff_export.get("snapshot_json_rel_path")
                if isinstance(snapshot_rel, str) and snapshot_rel:
                    snapshot_path = runtime.abs_from_rel(snapshot_rel)
                    if snapshot_path.is_file():
                        loaded = json.loads(snapshot_path.read_text(encoding="utf-8"))
                        handoff_snapshot = loaded if isinstance(loaded, dict) else None
                handoff_id = str(handoff_export.get("handoff_id") or "")
                if handoff_id:
                    downloaded = resolve_investigation_handoff_download(
                        runtime,
                        CASE_ID,
                        handoff_id,
                        "snapshot_json",
                    )
                    handoff_download_verified = bool(
                        downloaded.get("sha256")
                        and downloaded.get("filename") == "case-snapshot.json"
                    )
            dossier_projection = build_case_dossier(runtime, CASE_ID)
            counts_after_reads = (
                len(list_audit_events(runtime, CASE_ID)),
                len(list_evidence(runtime, CASE_ID)),
                len(list_commands(runtime, CASE_ID)),
            )
            # Export intentionally adds its own Case Archive/Handoff audit;
            # only the read surfaces after that point are compared here.
            read_side_effects_unchanged = counts_after_reads == counts_after_export
    except Exception as exc:  # noqa: BLE001 - contract fails closed
        surface_error = f"{type(exc).__name__}: {exc}"

    surface_contract = _surface_contract(
        runtime,
        claim_projection=claim_projection,
        agent_chat=agent_chat_response,
        findings=findings_projection,
        review=review_projection,
        review_consumer_projection=review_consumer_projection,
        review_consumer_verification=review_consumer_verification,
        report_model=report_model,
        dossier=dossier_projection,
        handoff_snapshot=handoff_snapshot,
        handoff_item=handoff_item,
        handoff_history=handoff_history,
        handoff_download_verified=handoff_download_verified,
        read_side_effects_unchanged=read_side_effects_unchanged,
        secret_values=(
            grant.capability,
            os.environ.get("MiniMax_API_KEY", ""),
        ),
    )
    if surface_error:
        surface_contract["status"] = "fail"
        surface_contract["error"] = surface_error

    started_calls = _inspect_runtime_stdout_traceusb_tool_calls(stdout_lines)[
        "domain_started_calls"
    ]
    runtime_correlation = _inspect_runtime_call_correlation(
        model_calls=model_calls,
        started_calls=started_calls,
        mcp_calls=[
            {
                "runtime_call_id": item.get("runtime_call_id"),
                "tool_name": item.get("tool_name"),
                "arguments": item.get("arguments"),
            }
            for item in mcp_requests
            if isinstance(item, dict)
            and item.get("runtime_call_id")
            and item.get("tool_name")
        ],
        expected_thread_id=thread_id,
        expected_turn_id=turn_id,
    )
    # The shared correlation helper expects normalized MCP rows. If the internal
    # observer shape changes, fail closed rather than accepting partial matching.
    if runtime_correlation.get("status") != "pass":
        from check_agent_mcp_runtime_bridge import _extract_mcp_runtime_calls

        runtime_correlation = _inspect_runtime_call_correlation(
            model_calls=model_calls,
            started_calls=started_calls,
            mcp_calls=_extract_mcp_runtime_calls(mcp_requests),
            expected_thread_id=thread_id,
            expected_turn_id=turn_id,
        )

    capability_safe = bool(
        _request_bodies_absent_secret(requests, grant.capability)
        and not _files_contain(
            traceusb_home,
            grant.capability.encode("utf-8"),
        )
        and grant.capability not in "\n".join([*stdout_lines, *stderr_lines])
    )
    minimax_key = os.environ.get("MiniMax_API_KEY", "")
    minimax_safe = bool(
        not minimax_key
        or (
            _request_bodies_absent_secret(requests, minimax_key)
            and not _files_contain(
                traceusb_home,
                minimax_key.encode("utf-8"),
            )
            and minimax_key not in "\n".join([*stdout_lines, *stderr_lines])
        )
    )
    listed_ids = (
        [
            item.get("attachment_id")
            for item in list_outcome.details.get("attachments", [])
            if isinstance(item, dict)
        ]
        if list_outcome is not None
        else []
    )
    batch_map = _batch_evidence_map(import_outcome)
    promotion_valid = bool(
        _claim_arguments_from_outcomes(
            promotion_outcome,
            triage_outcome,
        )
        is not None
        and promotion_outcome is not None
        and len(promotion_outcome.audit_ids) == 1
        and "ioc.promoted_to_graph" in audit_actions
    )
    triage_valid = bool(
        triage_outcome is not None
        and triage_outcome.details.get("match_count") == 1
        and triage_outcome.details.get("returned_match_count") == 1
        and "raw" not in json.dumps(
            triage_outcome.model_dump(mode="json"),
            ensure_ascii=False,
        ).lower()
    )
    claim_valid = bool(
        claim_projection.get("schema_version")
        == "traceusb.claim_projection.v2"
        and claim_projection.get("decision") == "accepted"
        and claim_projection.get("effective_classification") == "confirmed"
        and claim_projection.get("confirmed_fact") is True
        and claim_projection.get("finding", {}).get("finding_category")
        == "independent_security_finding"
        and claim_projection.get("finding", {}).get("disposition") == "confirmed"
        and sorted(claim_projection.get("source_tool_call_ids", []))
        == expected_claim_sources
        and len(expected_claim_sources) == 2
    )
    review_valid = _artifact_outcome_valid(
        runtime,
        review_outcome,
        tool_name="investigation_review_generate",
    )
    report_valid = bool(
        _artifact_outcome_valid(
            runtime,
            report_outcome,
            tool_name="final_report_draft_generate",
        )
        and "Independent Security Findings" in report_text
        and "incident_attribution / attributed" not in report_text
        and "does not establish IOC maliciousness" in report_text
    )
    model_tool_names = [item["tool_name"] for item in model_calls]
    passed = all(
        (
            not error,
            initialized,
            thread_started,
            turn_completed,
            readers_drained,
            len(requests) == 8,
            manifest["manifest_exact_each_request"],
            manifest["traceusb_wire_schema_exact_each_request"],
            manifest["forbidden_schema_keys_absent_each_request"],
            all(names == EXPECTED_TOOLS for names in manifest["names_by_request"]),
            model_tool_names == EXPECTED_DOMAIN_CALLS,
            runtime_correlation.get("status") == "pass",
            _runtime_call_metadata_absent_from_model_requests(requests),
            projection.get("runtime_stdout_projection_status") == "pass",
            durable_names == EXPECTED_DOMAIN_CALLS,
            len(aggregate.tool_calls) == 7,
            durable_completed,
            set(listed_ids) == {item.attachment_id for item in staged},
            batch_map is not None,
            promotion_valid,
            triage_valid,
            claim_valid,
            review_valid,
            report_valid,
            all(graph.values()),
            surface_contract.get("status") == "pass",
            all(negative_contract.values()),
            all(review_consumer_negative.values()),
            capability_safe,
            minimax_safe,
            not any(traceusb_home.rglob("auth.json")),
        )
    )
    return {
        "schema_version": "traceusb.runtime_ioc_to_conclusion_golden.v1",
        "status": "pass" if passed else "fail",
        "error": error,
        "initialized": initialized,
        "thread_started": thread_started,
        "turn_completed": turn_completed,
        "model_request_count": len(requests),
        "model_tool_names": model_tool_names,
        "expected_domain_calls": EXPECTED_DOMAIN_CALLS,
        "exact_domain_tool_count": len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        "manifest_exact_each_request": manifest["manifest_exact_each_request"],
        "traceusb_wire_schema_exact_each_request": manifest[
            "traceusb_wire_schema_exact_each_request"
        ],
        "forbidden_schema_keys_absent_each_request": manifest[
            "forbidden_schema_keys_absent_each_request"
        ],
        "runtime_call_correlation": runtime_correlation,
        "runtime_call_metadata_absent_from_model_requests": (
            _runtime_call_metadata_absent_from_model_requests(requests)
        ),
        "durable_run_id": run.run_id,
        "durable_tool_names": durable_names,
        "durable_step_count": len(aggregate.tool_calls),
        "durable_completed": durable_completed,
        "staged_attachment_list_valid": (
            set(listed_ids) == {item.attachment_id for item in staged}
        ),
        "batch_import_valid": batch_map is not None,
        "ioc_candidate_promotion_valid": promotion_valid,
        "triage_correlation_valid": triage_valid,
        "claim_independent_finding_valid": claim_valid,
        "review_artifacts_valid": review_valid,
        "report_artifact_valid": report_valid,
        "graph_semantics": graph,
        "evidence_backed_conclusion_contract": surface_contract,
        "negative_contract_fixtures": negative_contract,
        "review_consumer_negative_fixtures": review_consumer_negative,
        "capability_secret_absent": capability_safe,
        "minimax_key_absent": minimax_safe,
        "auth_json_absent": not any(traceusb_home.rglob("auth.json")),
        "runtime_output_readers_drained": readers_drained,
        **projection,
        "stderr_tail": [
            line.replace(grant.capability, "[capability]")
            for line in stderr_lines[-20:]
        ],
        "mcp_request_count": len(mcp_requests),
        "outcome_statuses": {
            call_id: (
                outcome.status.value if outcome is not None else "missing"
            )
            for call_id, outcome in outcomes.items()
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Verify the pinned Codex Runtime IOC candidate-to-conclusion "
            "synthetic Golden Scenario."
        )
    )
    parser.add_argument("--runtime-path", type=Path, required=True)
    parser.add_argument(
        "--config-template",
        type=Path,
        default=(
            REPO_ROOT
            / "runtime"
            / "agent"
            / "config"
            / "traceusb-runtime.toml"
        ),
    )
    parser.add_argument("--probe-root", type=Path)
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--timeout-seconds", type=float, default=45.0)
    args = parser.parse_args()

    temporary_root: Path | None = None
    probe_root = args.probe_root
    if probe_root is None:
        temporary_root = Path(
            tempfile.mkdtemp(prefix="traceusb-ioc-conclusion-runtime-")
        )
        probe_root = temporary_root
    try:
        result = probe_ioc_conclusion_runtime(
            runtime_path=args.runtime_path,
            config_template=args.config_template,
            probe_root=probe_root,
            timeout_seconds=args.timeout_seconds,
        )
        serialized = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output_json is not None:
            args.output_json.parent.mkdir(parents=True, exist_ok=True)
            args.output_json.write_text(serialized, encoding="utf-8")
        print(serialized)
        return 0 if result["status"] == "pass" else 1
    finally:
        if temporary_root is not None:
            shutil.rmtree(temporary_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
