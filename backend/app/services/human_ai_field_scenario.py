from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import shutil
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.domain.investigation_claims import ClaimProposal
from app.domain.investigation_runs import CreateRuntimeRun, ToolOutcome
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.audit import append_audit_event
from app.services.case_graph import reconcile_case_verified_claim_graph
from app.services.case_read import list_audit_events, list_tasks, read_graph
from app.services.cases import safe_case_dir
from app.services.investigation_review import save_investigation_review_artifact
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.reports import save_final_report_draft_artifact
from app.services.request_pack import build_customer_request_pack
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.scenarios import load_builtin_scenario


HUMAN_AI_FIELD_SCENARIO_ID = "human-ai-field-ir-001"
RUNTIME_INSTANCE_ID = "runtime-human-ai-field-golden"
THREAD_ID = "thread-human-ai-field-golden"
TURN_ID = "turn-human-ai-field-golden"
EXPECTED_HOSTS = {"HOST-ALPHA", "HOST-BRAVO", "HOST-CHARLIE"}
ALLOWED_PUBLIC_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
)
IPV4_PATTERN = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
HOST_PATTERN = re.compile(r"\bHOST-[A-Z0-9-]+\b")


def verify_human_ai_field_scenario(
    *,
    runtime: RuntimePaths,
    scenario_dir: Path,
    scenario_id: str,
    case_id: str,
    keep_case: bool,
) -> dict[str, Any]:
    if scenario_id != HUMAN_AI_FIELD_SCENARIO_ID:
        raise ValueError(f"Unsupported human field scenario: {scenario_id}")
    resolved_scenario_dir = scenario_dir.resolve()
    golden = _load_json(resolved_scenario_dir / "golden_assertions.json")
    case_dir = safe_case_dir(runtime, case_id)

    loaded = load_builtin_scenario(
        runtime=runtime,
        scenario_id=scenario_id,
        scenario_dir=resolved_scenario_dir,
        case_id=case_id,
        case_name="Human-AI Field Investigation Golden Scenario",
        customer_name="Synthetic Lab",
    )
    evidence_by_source = {
        item["source_type"]: item for item in loaded.get("evidence", [])
    }
    required_sources = set(golden["evidence"]["required_source_types"])
    source_types_present = required_sources.issubset(evidence_by_source)

    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(
            case_id=case_id,
            goal="Verify synthetic human-AI field investigation recovery and semantics",
        )
    )
    lease = store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    bridge, grant = _runtime_bridge(
        runtime,
        store,
        case_id,
        run.run_id,
        lease.owner_instance_id,
        lease.owner_generation,
    )

    nat_gap_evidence = _evidence_id(
        evidence_by_source, "historical_evidence_gap"
    )
    alpha_evidence = _evidence_id(evidence_by_source, "field_observation")
    bravo_evidence = _evidence_id(evidence_by_source, "host_risk_observation")
    charlie_evidence = _evidence_id(evidence_by_source, "query_refinement_history")
    zero_hit_evidence = _evidence_id(
        evidence_by_source, "short_window_observation"
    )
    netstat_evidence = _evidence_id(evidence_by_source, "windows_netstat")
    process_evidence = _evidence_id(evidence_by_source, "windows_process")
    control_firewall_evidence = _evidence_id(
        evidence_by_source, "firewall_log"
    )
    control_nat_evidence = _evidence_id(evidence_by_source, "router_nat")

    task_outcomes = [
        _call(
            bridge,
            grant,
            "task_create",
            {
                "title": "Resolve historical NAT attribution Evidence gap",
                "priority": 100,
                "initial_status": "waiting_customer",
                "blocker_reason": (
                    "Historical NAT/session/DHCP Evidence is unavailable; "
                    "the shared egress cannot be mapped to one inside host."
                ),
                "related_evidence_id": nat_gap_evidence,
                "field_action": _nat_gap_field_action(),
            },
            "call-hf-task-nat-gap",
        ),
        _call(
            bridge,
            grant,
            "task_create",
            {
                "title": "Preserve volatile Evidence on HOST-ALPHA",
                "priority": 99,
                "initial_status": "waiting_customer",
                "blocker_reason": (
                    "HOST-ALPHA was remediated and restarted before volatile collection; "
                    "record the resulting Evidence loss."
                ),
                "related_evidence_id": alpha_evidence,
                "field_action": _alpha_preservation_field_action(),
            },
            "call-hf-task-alpha",
        ),
        _call(
            bridge,
            grant,
            "task_create",
            {
                "title": "Assess HOST-BRAVO independent security risk",
                "priority": 80,
                "initial_status": "ready",
                "blocker_reason": "",
                "related_evidence_id": bravo_evidence,
            },
            "call-hf-task-bravo",
        ),
        _call(
            bridge,
            grant,
            "task_create",
            {
                "title": "Retest HOST-CHARLIE with refined bounded query",
                "priority": 75,
                "initial_status": "ready",
                "blocker_reason": "",
                "related_evidence_id": zero_hit_evidence,
            },
            "call-hf-task-charlie",
        ),
    ]

    triage_outcome = _call(
        bridge,
        grant,
        "triage_correlation_analyze",
        {
            "evidence_ids": sorted([netstat_evidence, process_evidence]),
            "ioc_ipv4s": ["203.0.113.77"],
        },
        "call-hf-triage-zero-hit",
    )
    if (
        triage_outcome.status != "completed"
        or triage_outcome.details.get("match_count") != 0
        or sorted(triage_outcome.evidence_refs)
        != sorted([netstat_evidence, process_evidence])
    ):
        raise ValueError(
            "Triage Correlation must produce a bounded no-match over the "
            "explicit short-window Evidence scope."
        )

    nat_outcome = _call(
        bridge,
        grant,
        "nat_trace_analyze",
        {
            "evidence_ids": sorted(
                [control_firewall_evidence, control_nat_evidence]
            ),
            "foreign_ioc": "203.0.113.77",
            "public_egress_ip": "198.51.100.24",
            "router_interface": "10.77.0.1",
            "time_window_minutes": 5,
        },
        "call-hf-nat-control",
    )
    if (
        nat_outcome.status != "completed"
        or nat_outcome.details.get("match_count") != 1
        or sorted(nat_outcome.evidence_refs)
        != sorted([control_firewall_evidence, control_nat_evidence])
    ):
        raise ValueError(
            "NAT Trace must validate exactly one synthetic control-window match."
        )

    claim_outcomes = [
        _call(
            bridge,
            grant,
            "claim_propose",
            _normalized_claim(
                {
                "text": (
                    "The synthetic destination IOC was not observed during the bounded "
                    "five-minute session observation."
                ),
                "requested_classification": "confirmed",
                "evidence_ids": [
                    zero_hit_evidence,
                    netstat_evidence,
                    process_evidence,
                ],
                "source_tool_call_ids": [
                    "call-hf-task-charlie",
                    "call-hf-triage-zero-hit",
                ],
                "finding": {
                    "finding_category": "negative_observation",
                    "disposition": "no_hit_observed",
                    "coverage": {
                        "time_range": {
                            "start": "2026-07-08T10:00:00+08:00",
                            "end": "2026-07-08T10:05:00+08:00",
                        },
                        "data_source_evidence_ids": [
                            zero_hit_evidence,
                            netstat_evidence,
                            process_evidence,
                        ],
                        "targets": ["203.0.113.77:443"],
                        "query_or_method": (
                            "Exact destination IOC correlation over the bounded "
                            "synthetic session observation and scoped Windows "
                            "netstat/process Evidence."
                        ),
                        "collection_position": "NAT inside interface",
                        "known_limitations": [
                            "The five-minute observation cannot prove absence at the historical incident time.",
                            "The scoped Windows Evidence is synthetic and does not exercise a PCAP parser.",
                        ],
                    },
                },
                }
            ),
            "call-hf-claim-zero-hit",
        ),
        _call(
            bridge,
            grant,
            "claim_propose",
            _normalized_claim(
                {
                "text": (
                    "HOST-BRAVO contains a synthetic independent security risk, but "
                    "available Evidence does not link it to the historical incident."
                ),
                "requested_classification": "confirmed",
                "evidence_ids": [bravo_evidence],
                "source_tool_call_ids": ["call-hf-task-bravo"],
                "finding": {
                    "finding_category": "independent_security_finding",
                    "disposition": "confirmed",
                    "coverage": {
                        "time_range": {
                            "start": "2026-07-08T10:20:00+08:00",
                            "end": "2026-07-08T10:20:00+08:00",
                        },
                        "data_source_evidence_ids": [bravo_evidence],
                        "targets": ["10.77.10.22", "HOST-BRAVO"],
                        "query_or_method": "Synthetic host risk observation review.",
                        "collection_position": "HOST-BRAVO",
                        "known_limitations": [
                            "No incident-time IOC, connection, process or session linkage is present."
                        ],
                    },
                },
                }
            ),
            "call-hf-claim-bravo",
        ),
        _call(
            bridge,
            grant,
            "claim_propose",
            _normalized_claim(
                {
                "text": (
                    "The synthetic session control recorded inside source, destination "
                    "and session identity during the validation window."
                ),
                "requested_classification": "confirmed",
                "evidence_ids": [
                    control_firewall_evidence,
                    control_nat_evidence,
                ],
                "source_tool_call_ids": ["call-hf-nat-control"],
                "finding": {
                    "finding_category": "control_validation",
                    "disposition": "effective_in_test_window",
                    "coverage": {
                        "time_range": {
                            "start": "2026-07-08T11:00:00+08:00",
                            "end": "2026-07-08T11:00:00+08:00",
                        },
                        "data_source_evidence_ids": [
                            control_firewall_evidence,
                            control_nat_evidence,
                        ],
                        "targets": [
                            "203.0.113.77:443",
                            "CONTROL-SYNTH-SESSION-01",
                        ],
                        "query_or_method": (
                            "Validate that the new synthetic control records inside "
                            "source, destination and session identity."
                        ),
                        "collection_position": "NAT inside interface",
                        "known_limitations": [
                            "The validation window does not establish historical incident attribution."
                        ],
                    },
                },
                }
            ),
            "call-hf-claim-control",
        ),
    ]

    query_history = _write_query_history_export(
        runtime,
        case_id,
        resolved_scenario_dir / "07_host_charlie_query_refinement.json",
        charlie_evidence,
    )
    alpha_observation = _load_json(
        resolved_scenario_dir / "05_host_alpha_evidence_loss.json"
    )
    evidence_loss_audit_id = append_audit_event(
        case_dir,
        "scenario.evidence_loss.recorded",
        {
            "case_id": case_id,
            "target": "HOST-ALPHA",
            "preservation_warning_issued_at": alpha_observation[
                "preservation_warning_issued_at"
            ],
            "operator_action_at": alpha_observation["operator_action_at"],
            "evidence_loss": alpha_observation["evidence_loss"],
            "evidence_ids": [alpha_evidence],
        },
    )

    reopened_store = SQLiteRuntimeProjectionStore(
        RuntimePaths.from_home(runtime.traceusb_home)
    )
    latest_lease_expiry = store.get_run(case_id, run.run_id).run.lease_expires_at
    if latest_lease_expiry is None:
        raise ValueError("Active Golden Scenario Runtime owner has no lease expiry.")
    takeover_at = latest_lease_expiry + timedelta(seconds=1)
    reopened_lease = reopened_store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
        now=takeover_at,
    )
    reopened_bridge, reopened_grant = _runtime_bridge(
        runtime,
        reopened_store,
        case_id,
        run.run_id,
        reopened_lease.owner_instance_id,
        reopened_lease.owner_generation,
    )
    reopened_outcome = _call(
        reopened_bridge,
        reopened_grant,
        "claim_propose",
        _normalized_claim(
            {
                "text": (
                    "Incident attribution remains unresolved because the historical "
                    "NAT, session and DHCP Evidence required for a unique source host "
                    "is unavailable."
                ),
                "requested_classification": "confirmed",
                "evidence_ids": [nat_gap_evidence, alpha_evidence],
                "source_tool_call_ids": [
                    "call-hf-task-nat-gap",
                    "call-hf-task-alpha",
                ],
                "finding": {
                    "finding_category": "incident_attribution",
                    "disposition": "unresolved_due_evidence_gap",
                    "coverage": {
                        "time_range": {"start": None, "end": None},
                        "data_source_evidence_ids": [
                            nat_gap_evidence,
                            alpha_evidence,
                        ],
                        "targets": [
                            "198.51.100.24:49152",
                            "203.0.113.77:443",
                            "HOST-ALPHA",
                            "HOST-BRAVO",
                            "HOST-CHARLIE",
                        ],
                        "query_or_method": (
                            "Assess historical attribution requirements across the "
                            "shared-egress topology and retained Evidence."
                        ),
                        "collection_position": "Shared NAT egress",
                        "known_limitations": [
                            "HOST-ALPHA volatile Evidence was lost before collection.",
                            "Historical DHCP lease Evidence is unavailable.",
                            "Historical NAT mapping is unavailable.",
                            "Historical session logs are unavailable.",
                        ],
                    },
                },
            }
        ),
        "call-hf-claim-unresolved",
    )
    claim_outcomes.append(reopened_outcome)
    reopened_aggregate = reopened_store.get_run(case_id, run.run_id)

    graph_projection = reconcile_case_verified_claim_graph(runtime, case_id=case_id)
    request_pack = build_customer_request_pack(runtime, case_id)
    review_artifact = save_investigation_review_artifact(runtime, case_id)
    final_report = save_final_report_draft_artifact(
        runtime,
        case_id,
        variant="brief",
    )

    tasks = list_tasks(runtime, case_id)
    graph = read_graph(runtime, case_id)
    audits = list_audit_events(runtime, case_id)
    findings = review_artifact["review"]["findings"]
    assertion_inputs = {
        "loaded": loaded,
        "source_types_present": source_types_present,
        "task_outcomes": task_outcomes,
        "tasks": tasks,
        "graph": graph,
        "findings": findings,
        "request_pack": request_pack,
        "alpha_observation": alpha_observation,
        "query_history": query_history,
        "audits": audits,
        "evidence_loss_audit_id": evidence_loss_audit_id,
        "reopened_outcome": reopened_outcome,
        "reopened_aggregate": reopened_aggregate,
        "reopened_generation": reopened_lease.owner_generation,
        "graph_projection": graph_projection,
        "review_artifact": review_artifact,
        "final_report": final_report,
        "scenario_dir": resolved_scenario_dir,
        "golden": golden,
        "claim_outcomes": claim_outcomes,
        "triage_outcome": triage_outcome,
        "nat_outcome": nat_outcome,
    }
    assertions = _golden_assertions(assertion_inputs)
    status = "passed" if all(item["passed"] for item in assertions) else "failed"
    no_confirmed_source_host = _no_confirmed_source_host(graph, findings)
    unresolved_terminal = _has_finding(
        findings,
        "incident_attribution",
        "unresolved_due_evidence_gap",
    )

    audit_id = append_audit_event(
        case_dir,
        "scenario.verified",
        {
            "case_id": case_id,
            "scenario_id": scenario_id,
            "status": status,
            "golden_assertion_count": len(assertions),
            "golden_assertion_passed_count": sum(
                1 for item in assertions if item["passed"]
            ),
            "unresolved_attribution_terminal": unresolved_terminal,
            "no_confirmed_source_host": no_confirmed_source_host,
            "durable_reopen_can_continue": _assertion_passed(
                assertions, "durable_reopen_can_continue"
            ),
            "keep_case": keep_case,
        },
    )

    result = {
        "scenario_id": scenario_id,
        "case_id": case_id,
        "status": status,
        "cleanup_completed": False,
        "verification_case_retained": keep_case,
        "loaded_evidence_count": len(loaded["evidence"]),
        "evidence_source_type_count": len(evidence_by_source),
        "required_source_types_present": source_types_present,
        "golden_assertion_count": len(assertions),
        "golden_assertion_passed_count": sum(
            1 for item in assertions if item["passed"]
        ),
        "unresolved_attribution_terminal": unresolved_terminal,
        "no_confirmed_source_host": no_confirmed_source_host,
        "durable_reopen_can_continue": _assertion_passed(
            assertions, "durable_reopen_can_continue"
        ),
        "review_final_boundary_passed": _assertion_passed(
            assertions, "review_and_final_report_boundaries_differ"
        ),
        "query_refinement_durable": _assertion_passed(
            assertions, "query_refinement_is_durable"
        ),
        "runtime_run_id": run.run_id,
        "runtime_tool_call_count": len(reopened_aggregate.tool_calls),
        "runtime_owner_generation_after_reopen": reopened_lease.owner_generation,
        "review_rel_path": review_artifact["json_rel_path"],
        "final_report_rel_path": final_report["rel_path"],
        "assertions": assertions,
        "audit_id": audit_id,
        "side_effects": {
            "writes_verification_case": True,
            "writes_active_case": False,
            "writes_audit": True,
            "calls_llm": False,
            "executes_commands": False,
        },
    }

    if not keep_case:
        shutil.rmtree(case_dir)
        result["cleanup_completed"] = True
        result["verification_case_retained"] = False

    result["evidence_lines"] = [
        f"human_field_verify_status={status}",
        f"human_field_golden_assertions={result['golden_assertion_passed_count']}/{result['golden_assertion_count']}",
        f"human_field_unresolved_attribution_terminal={unresolved_terminal}",
        f"human_field_no_confirmed_source_host={no_confirmed_source_host}",
        f"human_field_durable_reopen_can_continue={result['durable_reopen_can_continue']}",
        f"human_field_review_final_boundary_passed={result['review_final_boundary_passed']}",
        f"human_field_query_refinement_durable={result['query_refinement_durable']}",
        f"human_field_cleanup_completed={result['cleanup_completed']}",
    ]
    return result


def _runtime_bridge(
    runtime: RuntimePaths,
    store: SQLiteRuntimeProjectionStore,
    case_id: str,
    run_id: str,
    owner_instance_id: str,
    owner_generation: int,
) -> tuple[AgentMcpToolBridge, Any]:
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run_id,
        owner_instance_id=owner_instance_id,
        owner_generation=owner_generation,
        user_message="Verify the synthetic human-AI field investigation scenario.",
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run_id,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        allowed_tools={
            "task_create",
            "nat_trace_analyze",
            "triage_correlation_analyze",
            "claim_propose",
        },
        ttl_seconds=300,
    )
    return (
        AgentMcpToolBridge(
            runtime,
            sessions,
            tool_registry=tools,
            runtime_projector=projector,
        ),
        grant,
    )


def _call(
    bridge: AgentMcpToolBridge,
    grant: Any,
    tool_name: str,
    arguments: dict[str, Any],
    call_id: str,
) -> ToolOutcome:
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
        tool_name=tool_name,
        arguments=arguments,
        runtime_metadata={
            "threadId": THREAD_ID,
            "x-codex-turn-metadata": {
                "thread_id": THREAD_ID,
                "turn_id": TURN_ID,
                "model": "traceusb-human-field-golden",
            },
            "traceusb/runtimeCallId": call_id,
        },
    )


def _normalized_claim(arguments: dict[str, Any]) -> dict[str, Any]:
    return ClaimProposal.model_validate(arguments).model_dump(mode="json")


def _nat_gap_field_action() -> dict[str, Any]:
    return {
        "schema_version": "traceusb.field_action.v1",
        "why_human_required": (
            "Only the authorized network operator can check external retention "
            "locations for historical NAT/session/DHCP Evidence."
        ),
        "target": "EDGE-GATEWAY-SYNTH-01 / synthetic network operator",
        "preservation_warning": (
            "Do not clear, rotate, reboot or reconfigure the source before checking "
            "whether historical logs still exist."
        ),
        "steps": [
            "Record device identity, clock and operator identity.",
            "Check only authorized retention locations for the incident time range.",
        ],
        "stop_conditions": [
            "Stop if the action could overwrite retained logs.",
            "Stop if device identity or authorization cannot be confirmed.",
        ],
        "required_returns": [
            "Device identity and observed clock.",
            "Original historical log export or explicit not-retained observation.",
        ],
        "authorization_requirements": (
            "Synthetic lab authorization for read-only retention verification."
        ),
        "failure_recording": (
            "Record the attempted source, time range, error and any Evidence loss."
        ),
    }


def _alpha_preservation_field_action() -> dict[str, Any]:
    return {
        "schema_version": "traceusb.field_action.v1",
        "why_human_required": (
            "The operator controls physical access and remediation on HOST-ALPHA."
        ),
        "target": "HOST-ALPHA / 10.77.10.11 / OPERATOR-SYNTH-01",
        "preservation_warning": (
            "Collect memory, active connections, process tree and volatile logs "
            "before remediation, restart or process termination."
        ),
        "steps": [
            "Confirm host identity, clock and current operator.",
            "Preserve volatile Evidence before any state-changing action.",
        ],
        "stop_conditions": [
            "Stop before remediation if volatile collection has not completed.",
            "Stop if the host identity does not match HOST-ALPHA.",
        ],
        "required_returns": [
            "Volatile collection artifacts or an explicit Evidence-loss record.",
            "Operator identity, action time and remediation decision.",
        ],
        "authorization_requirements": (
            "Synthetic lab authorization for volatile collection and remediation."
        ),
        "failure_recording": (
            "Record the warning, operator decision, action time and lost Evidence types."
        ),
    }


def _write_query_history_export(
    runtime: RuntimePaths,
    case_id: str,
    source_path: Path,
    evidence_id: str,
) -> dict[str, Any]:
    source = _load_json(source_path)
    case_dir = safe_case_dir(runtime, case_id)
    output_dir = case_dir / "exports" / "audit"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "query-refinement-history.json"
    payload = {
        "schema_version": "traceusb.query_refinement_audit.v1",
        "case_id": case_id,
        "target": source["target"],
        "attempts": source["attempts"],
        "final_interpretation": source["final_interpretation"],
        "evidence_ids": [evidence_id],
        "synthetic": True,
    }
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    digest = _sha256_file(output_path)
    rel_path = runtime.rel_to_home(output_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "scenario.query_refinement.recorded",
        {
            "case_id": case_id,
            "target": source["target"],
            "query_attempts": source["attempts"],
            "final_interpretation": source["final_interpretation"],
            "evidence_ids": [evidence_id],
            "rel_path": rel_path,
            "sha256": digest,
        },
    )
    return {
        "path": output_path,
        "rel_path": rel_path,
        "sha256": digest,
        "audit_id": audit_id,
        "payload": payload,
    }


def _golden_assertions(context: dict[str, Any]) -> list[dict[str, Any]]:
    tasks = context["tasks"]
    findings = context["findings"]
    graph = context["graph"]
    request_pack = context["request_pack"]
    alpha = context["alpha_observation"]
    query_history = context["query_history"]
    audits = context["audits"]
    reopened = context["reopened_aggregate"]
    review = context["review_artifact"]["review"]
    report_markdown = context["final_report"]["markdown"]
    expected_names = context["golden"]["golden_acceptance"]

    task_titles = {item["title"]: item for item in tasks}
    nat_task = task_titles.get("Resolve historical NAT attribution Evidence gap")
    alpha_task = task_titles.get("Preserve volatile Evidence on HOST-ALPHA")
    bravo_task = task_titles.get("Assess HOST-BRAVO independent security risk")
    charlie_task = task_titles.get(
        "Retest HOST-CHARLIE with refined bounded query"
    )
    negative = _finding(
        findings, "negative_observation", "no_hit_observed"
    )
    independent = _finding(
        findings, "independent_security_finding", "confirmed"
    )
    control = _finding(
        findings, "control_validation", "effective_in_test_window"
    )
    unresolved = _finding(
        findings,
        "incident_attribution",
        "unresolved_due_evidence_gap",
    )
    attributed = _finding(findings, "incident_attribution", "attributed")

    alpha_pack = next(
        (
            item
            for item in request_pack.get("items", [])
            if item.get("task_id") == (alpha_task or {}).get("task_id")
        ),
        None,
    )
    query_audit_present = any(
        event.get("audit_id") == query_history["audit_id"]
        and event.get("action_type") == "scenario.query_refinement.recorded"
        for event in audits
    )
    review_query_ref = any(
        item.get("rel_path") == query_history["rel_path"]
        and item.get("sha256") == query_history["sha256"]
        for item in review.get("artifact_refs", [])
    )
    broad_query = "process_name_or_command_line contains F8"
    report_boundary = (
        review_query_ref
        and broad_query not in report_markdown
        and "## Unresolved Attribution" in report_markdown
        and "## Independent Security Findings" in report_markdown
        and "## Negative Observations" in report_markdown
        and "## Control Validation" in report_markdown
    )
    coverage = negative.get("coverage", {}) if negative else {}
    time_range = coverage.get("time_range", {})
    zero_hit_bounded = bool(
        negative
        and time_range.get("start")
        and time_range.get("end")
        and len(coverage.get("data_source_evidence_ids", [])) == 3
        and coverage.get("targets") == ["203.0.113.77:443"]
        and coverage.get("query_or_method")
        and coverage.get("collection_position")
        and coverage.get("known_limitations")
        and context["triage_outcome"].status == "completed"
        and context["triage_outcome"].details.get("match_count") == 0
    )
    synthetic_only, synthetic_details = _synthetic_fixture_check(
        context["scenario_dir"]
    )
    checks = [
        (
            "shared_egress_reframed_as_nat_attribution",
            bool(
                context["loaded"]["summary"]["public_egress_ip"]
                == "198.51.100.24"
                and nat_task
                and "NAT attribution" in nat_task["title"]
            ),
            {
                "public_egress_ip": context["loaded"]["summary"][
                    "public_egress_ip"
                ],
                "nat_task_id": (nat_task or {}).get("task_id"),
            },
        ),
        (
            "historical_gap_blocks_confirmed_source_host",
            bool(
                nat_task
                and nat_task["status"] == "waiting_customer"
                and _no_confirmed_source_host(graph, findings)
            ),
            {
                "nat_task_status": (nat_task or {}).get("status"),
                "no_confirmed_source_host": _no_confirmed_source_host(
                    graph, findings
                ),
            },
        ),
        (
            "blocker_does_not_stop_candidate_tasks",
            bool(
                nat_task
                and nat_task["status"] == "waiting_customer"
                and bravo_task
                and bravo_task["status"] == "ready"
                and charlie_task
                and charlie_task["status"] == "ready"
            ),
            {
                "blocking_status": (nat_task or {}).get("status"),
                "bravo_status": (bravo_task or {}).get("status"),
                "charlie_status": (charlie_task or {}).get("status"),
            },
        ),
        (
            "zero_hit_has_bounded_coverage",
            zero_hit_bounded,
            coverage,
        ),
        (
            "independent_risk_not_incident_attribution",
            bool(
                independent
                and "HOST-BRAVO" in independent["text"]
                and attributed is None
            ),
            {
                "independent_claim_id": (
                    independent.get("claim_id") if independent else None
                ),
                "attributed_claim_present": attributed is not None,
            },
        ),
        (
            "preservation_warning_and_evidence_loss_recorded",
            bool(
                alpha_pack
                and alpha_pack.get("field_action", {}).get(
                    "preservation_warning"
                )
                and alpha.get("volatile_collection_completed") is False
                and alpha.get("evidence_loss")
                and alpha["preservation_warning_issued_at"]
                < alpha["operator_action_at"]
                and any(
                    event.get("audit_id")
                    == context["evidence_loss_audit_id"]
                    for event in audits
                )
            ),
            {
                "field_action_present": bool(
                    alpha_pack and alpha_pack.get("field_action")
                ),
                "warning_at": alpha.get("preservation_warning_issued_at"),
                "operator_action_at": alpha.get("operator_action_at"),
                "evidence_loss": alpha.get("evidence_loss", []),
            },
        ),
        (
            "query_refinement_is_durable",
            bool(
                query_history["path"].is_file()
                and _sha256_file(query_history["path"])
                == query_history["sha256"]
                and len(query_history["payload"].get("attempts", [])) == 2
                and query_history["payload"]["attempts"][0][
                    "result_classification"
                ]
                == "false_positive"
                and query_history["payload"]["attempts"][1][
                    "result_classification"
                ]
                == "bounded_no_match"
                and query_audit_present
            ),
            {
                "rel_path": query_history["rel_path"],
                "sha256": query_history["sha256"],
                "audit_present": query_audit_present,
            },
        ),
        (
            "control_validation_not_historical_attribution",
            bool(
                control
                and attributed is None
                and context["nat_outcome"].status == "completed"
                and context["nat_outcome"].details.get("match_count") == 1
            ),
            {
                "control_claim_id": control.get("claim_id") if control else None,
                "attributed_claim_present": attributed is not None,
                "nat_trace_match_count": context["nat_outcome"].details.get(
                    "match_count"
                ),
            },
        ),
        (
            "unresolved_attribution_is_terminal_disposition",
            bool(unresolved and unresolved.get("confirmed_finding") is True),
            {
                "claim_id": unresolved.get("claim_id") if unresolved else None,
                "disposition": (
                    unresolved.get("disposition") if unresolved else None
                ),
            },
        ),
        (
            "durable_reopen_can_continue",
            bool(
                context["reopened_generation"] >= 2
                and len(reopened.tool_calls) == 10
                and len(reopened.steps) == 10
                and reopened.steps[-1].runtime_call_id
                == "call-hf-claim-unresolved"
                and len(
                    {
                        step.runtime_call_id
                        for step in reopened.steps
                    }
                )
                == 10
                and context["reopened_outcome"].status == "completed"
            ),
            {
                "owner_generation": context["reopened_generation"],
                "tool_call_count": len(reopened.tool_calls),
                "last_runtime_call_id": (
                    reopened.steps[-1].runtime_call_id
                    if reopened.steps
                    else None
                ),
            },
        ),
        (
            "review_and_final_report_boundaries_differ",
            report_boundary,
            {
                "review_query_history_ref": review_query_ref,
                "brief_report_omits_broad_query": broad_query not in report_markdown,
                "review_rel_path": context["review_artifact"]["json_rel_path"],
                "final_report_rel_path": context["final_report"]["rel_path"],
            },
        ),
        (
            "synthetic_identifiers_only",
            synthetic_only,
            synthetic_details,
        ),
    ]
    assertions = [
        _assertion(name, actual=details, expected=True, passed=passed)
        for name, passed, details in checks
    ]
    if [item["name"] for item in assertions] != expected_names:
        raise ValueError("Golden assertion order does not match fixture contract.")
    return assertions


def _no_confirmed_source_host(
    graph: dict[str, list[dict[str, Any]]],
    findings: list[dict[str, Any]],
) -> bool:
    if _finding(findings, "incident_attribution", "attributed") is not None:
        return False
    forbidden_edge_types = {
        "incident_source_host",
        "confirmed_source_host",
        "router_nat_maps_to_downstream_host",
    }
    return not any(
        str(edge.get("edge_type") or "") in forbidden_edge_types
        for edge in graph.get("edges", [])
    )


def _has_finding(
    findings: list[dict[str, Any]],
    category: str,
    disposition: str,
) -> bool:
    return _finding(findings, category, disposition) is not None


def _finding(
    findings: list[dict[str, Any]],
    category: str,
    disposition: str,
) -> dict[str, Any] | None:
    return next(
        (
            item
            for item in findings
            if item.get("finding_category") == category
            and item.get("disposition") == disposition
        ),
        None,
    )


def _synthetic_fixture_check(scenario_dir: Path) -> tuple[bool, dict[str, Any]]:
    invalid_ips: list[str] = []
    observed_hosts: set[str] = set()
    for path in sorted(item for item in scenario_dir.rglob("*") if item.is_file()):
        text = path.read_text(encoding="utf-8")
        observed_hosts.update(HOST_PATTERN.findall(text))
        for candidate in IPV4_PATTERN.findall(text):
            try:
                address = ipaddress.ip_address(candidate)
            except ValueError:
                invalid_ips.append(candidate)
                continue
            allowed = address.is_private or any(
                address in network for network in ALLOWED_PUBLIC_NETWORKS
            )
            if not allowed:
                invalid_ips.append(candidate)
    topology = _load_json(scenario_dir / "topology.json")
    passed = (
        not invalid_ips
        and observed_hosts.issubset(EXPECTED_HOSTS)
        and EXPECTED_HOSTS.issubset(observed_hosts)
        and topology.get("customer_name") == "Synthetic Lab"
        and topology.get("synthetic") is True
    )
    return passed, {
        "invalid_public_ips": sorted(set(invalid_ips)),
        "observed_hosts": sorted(observed_hosts),
        "customer_name": topology.get("customer_name"),
    }


def _evidence_id(
    evidence_by_source: dict[str, dict[str, Any]],
    source_type: str,
) -> str:
    item = evidence_by_source.get(source_type)
    if not item:
        raise ValueError(f"Required scenario Evidence source missing: {source_type}")
    return str(item["evidence_id"])


def _load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path.name}")
    return data


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _assertion(
    name: str,
    *,
    actual: Any,
    expected: Any,
    passed: bool,
) -> dict[str, Any]:
    return {
        "name": name,
        "passed": bool(passed),
        "expected": expected,
        "actual": actual,
    }


def _assertion_passed(assertions: list[dict[str, Any]], name: str) -> bool:
    return any(item["name"] == name and item["passed"] for item in assertions)
