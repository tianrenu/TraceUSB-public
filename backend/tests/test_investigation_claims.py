from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from copy import deepcopy
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlmodel import select

from app.application.agent_runtime import AgentMessageCompleted, TurnCompleted
from app.core.paths import RuntimePaths
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    EvidenceRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
    InvestigationStepRecord,
)
from app.db.session import create_session
from app.domain.investigation_claims import (
    ClaimDecision,
    ClaimProposal,
    ClaimProjection,
    ClaimProjectionV2,
    GraphConfirmedClaimInput,
    ReportConfirmedClaimInput,
)
from app.domain.investigation_runs import (
    ClaimClassification,
    CreateRuntimeRun,
    EvidenceGateStatus,
    ToolCallStatus,
    ToolOutcome,
    canonical_json,
)
from app.services.agent_mcp_sessions import AgentMcpSessionError, AgentMcpSessionRegistry
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.cases import create_case_workspace
from app.services.case_graph import (
    VERIFIED_CLAIM_GRAPH_AUDIT,
    VERIFIED_CLAIM_GRAPH_INVALIDATED_AUDIT,
    VERIFIED_CLAIM_GRAPH_SCHEMA,
    project_verified_claims_to_graph,
    reconcile_case_verified_claim_graph,
    filter_graph_to_verified_claim_authority,
)
from app.services.evidence import import_file_as_evidence
from app.services.evidence_gate import EvidenceGate
from app.services.investigation_claims import (
    InvestigationClaimError,
    InvestigationClaimService,
    VerifiedClaimProjection,
    claim_gate_status,
    graph_confirmed_inputs,
    report_confirmed_inputs,
    verified_claim_projection_from_durable_store,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry, ToolInputInvalid
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.reports import build_final_report_draft_markdown
from app.services.investigation_review import build_investigation_review


def test_claim_graph_read_filter_rejects_stale_projection_but_keeps_generic_records():
    claim = GraphConfirmedClaimInput(
        claim_id="CLM-READ-FILTER-001",
        text="当前 Evidence 已证实该观察。",
        evidence_ids=("EV-READ-FILTER-001",),
        source_tool_call_ids=("TC-READ-FILTER-001",),
        audit_id="AUD-READ-FILTER-001",
    )
    digest = sha256(claim.claim_id.encode("utf-8")).hexdigest()[:24]
    evidence_digest = sha256(claim.evidence_ids[0].encode("utf-8")).hexdigest()[:24]
    claim_node_id = f"AGN-CLAIM-{digest}"
    graph = {
        "nodes": [
            {
                "node_id": claim_node_id,
                "case_id": "CASE-READ-FILTER",
                "node_type": "HypothesisNode",
                "label": claim.text,
                "status": "confirmed",
                "properties": {
                    "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                    "claim_id": claim.claim_id,
                    "run_id": "AGRUN-READ-FILTER-001",
                    "claim_tool_call_id": "AGTC-READ-FILTER-001",
                    "evidence_ids": list(claim.evidence_ids),
                    "source_tool_call_ids": list(claim.source_tool_call_ids),
                    "claim_audit_id": claim.audit_id,
                    "graph_audit_id": f"AUD-AGGRAPH-{digest}",
                    "confirmed_fact": True,
                    "advisory": False,
                },
            },
            {
                "node_id": f"AGN-EVIDENCE-{evidence_digest}",
                "case_id": "CASE-READ-FILTER",
                "node_type": "EvidenceNode",
                "label": claim.evidence_ids[0],
                "status": "active",
                "properties": {
                    "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                    "evidence_id": claim.evidence_ids[0],
                },
            },
            {
                "node_id": "AGN-CLAIM-STALE",
                "case_id": "CASE-READ-FILTER",
                "node_type": "HypothesisNode",
                "label": "stale claim",
                "status": "confirmed",
                "properties": {
                    "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                    "claim_id": "CLM-STALE",
                    "evidence_ids": ["EV-READ-FILTER-001"],
                    "source_tool_call_ids": [],
                    "claim_audit_id": "AUD-STALE",
                    "confirmed_fact": True,
                    "advisory": False,
                },
            },
            {
                "node_id": "NODE-GENERIC",
                "case_id": "CASE-READ-FILTER",
                "node_type": "host",
                "label": "operator-host",
                "status": "active",
                "properties": {},
            },
        ],
        "edges": [
            {
                "edge_id": "EDGE-GENERIC",
                "case_id": "CASE-READ-FILTER",
                "source_node_id": "NODE-GENERIC",
                "target_node_id": "NODE-GENERIC",
                "edge_type": "observed",
                "evidence_id": "EV-READ-FILTER-001",
            },
            {
                "edge_id": "AGE-CLAIM-STALE",
                "case_id": "CASE-READ-FILTER",
                "source_node_id": "AGN-EVIDENCE-STALE",
                "target_node_id": "AGN-CLAIM-STALE",
                "edge_type": "evidence_supports_hypothesis",
                "evidence_id": "EV-READ-FILTER-001",
            },
        ],
    }

    filtered = filter_graph_to_verified_claim_authority(
        graph,
        [claim],
        expected_case_id="CASE-READ-FILTER",
        claim_runtime_authority={
            claim.claim_id: ("AGRUN-READ-FILTER-001", "AGTC-READ-FILTER-001")
        },
    )
    assert [item["node_id"] for item in filtered["nodes"]] == [
        claim_node_id,
        f"AGN-EVIDENCE-{evidence_digest}",
        "NODE-GENERIC",
    ]
    assert [item["edge_id"] for item in filtered["edges"]] == ["EDGE-GENERIC"]


def _read_filter_canonical_graph():
    case_id = "CASE-READ-FILTER-CANONICAL"
    claim = GraphConfirmedClaimInput(
        claim_id="CLM-READ-FILTER-CANONICAL-001",
        text="Canonical Claim projection。",
        evidence_ids=("EV-READ-FILTER-CANONICAL-001",),
        source_tool_call_ids=("TC-READ-FILTER-CANONICAL-001",),
        audit_id="AUD-READ-FILTER-CANONICAL-001",
    )
    claim_digest = sha256(claim.claim_id.encode("utf-8")).hexdigest()[:24]
    evidence_digest = sha256(claim.evidence_ids[0].encode("utf-8")).hexdigest()[:24]
    edge_digest = sha256(
        f"{claim.claim_id}\0{claim.evidence_ids[0]}".encode("utf-8")
    ).hexdigest()[:24]
    return case_id, claim, {
        "nodes": [
            {
                "node_id": f"AGN-CLAIM-{claim_digest}",
                "case_id": case_id,
                "node_type": "HypothesisNode",
                "label": claim.text,
                "status": "confirmed",
                "properties": {
                    "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                    "claim_id": claim.claim_id,
                    "run_id": "AGRUN-READ-FILTER-CANONICAL-001",
                    "claim_tool_call_id": "AGTC-READ-FILTER-CANONICAL-001",
                    "evidence_ids": list(claim.evidence_ids),
                    "source_tool_call_ids": list(claim.source_tool_call_ids),
                    "claim_audit_id": claim.audit_id,
                    "graph_audit_id": f"AUD-AGGRAPH-{claim_digest}",
                    "confirmed_fact": True,
                    "advisory": False,
                },
            },
            {
                "node_id": f"AGN-EVIDENCE-{evidence_digest}",
                "case_id": case_id,
                "node_type": "EvidenceNode",
                "label": claim.evidence_ids[0],
                "status": "active",
                "properties": {
                    "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                    "evidence_id": claim.evidence_ids[0],
                },
            },
        ],
        "edges": [
            {
                "edge_id": f"AGE-CLAIM-{edge_digest}",
                "case_id": case_id,
                "source_node_id": f"AGN-EVIDENCE-{evidence_digest}",
                "target_node_id": f"AGN-CLAIM-{claim_digest}",
                "edge_type": "evidence_supports_hypothesis",
                "evidence_id": claim.evidence_ids[0],
            }
        ],
    }


@pytest.mark.parametrize(
    "mutation",
    [
        "graph_audit_id",
        "run_id",
        "claim_tool_call_id",
        "extra_property",
        "cross_case_claim",
    ],
)
def test_claim_graph_read_filter_rejects_tampered_claim_node_shape(mutation):
    case_id, claim, graph = _read_filter_canonical_graph()
    claim_node = graph["nodes"][0]
    if mutation == "graph_audit_id":
        claim_node["properties"]["graph_audit_id"] = "AUD-AGGRAPH-TAMPERED"
    elif mutation == "run_id":
        claim_node["properties"]["run_id"] = "AGRUN-FOREIGN"
    elif mutation == "claim_tool_call_id":
        claim_node["properties"]["claim_tool_call_id"] = "AGTC-FOREIGN"
    elif mutation == "extra_property":
        claim_node["properties"]["unexpected"] = "reject-me"
    elif mutation == "cross_case_claim":
        claim_node["case_id"] = "CASE-FOREIGN"

    filtered = filter_graph_to_verified_claim_authority(
        graph,
        [claim],
        expected_case_id=case_id,
        claim_runtime_authority={
            claim.claim_id: (
                "AGRUN-READ-FILTER-CANONICAL-001",
                "AGTC-READ-FILTER-CANONICAL-001",
            )
        },
    )
    claim_node_id = graph["nodes"][0]["node_id"]
    edge_id = graph["edges"][0]["edge_id"]
    assert claim_node_id not in {item["node_id"] for item in filtered["nodes"]}
    assert edge_id not in {item["edge_id"] for item in filtered["edges"]}


@pytest.mark.parametrize(
    "mutation",
    [
        "cross_case_edge",
        "missing_evidence",
        "foreign_evidence",
        "tampered_evidence",
        "duplicate_evidence",
    ],
)
def test_claim_graph_read_filter_rejects_invalid_evidence_edge_authority(mutation):
    case_id, claim, graph = _read_filter_canonical_graph()
    edge = graph["edges"][0]
    evidence_node = graph["nodes"][1]
    if mutation == "cross_case_edge":
        edge["case_id"] = "CASE-FOREIGN"
    elif mutation == "missing_evidence":
        graph["nodes"].pop()
    elif mutation == "foreign_evidence":
        evidence_node["case_id"] = "CASE-FOREIGN"
    elif mutation == "tampered_evidence":
        evidence_node["properties"]["unexpected"] = "reject-me"
    elif mutation == "duplicate_evidence":
        graph["nodes"].append(deepcopy(evidence_node))

    filtered = filter_graph_to_verified_claim_authority(
        graph,
        [claim],
        expected_case_id=case_id,
        claim_runtime_authority={
            claim.claim_id: (
                "AGRUN-READ-FILTER-CANONICAL-001",
                "AGTC-READ-FILTER-CANONICAL-001",
            )
        },
    )
    if mutation in {
        "missing_evidence",
        "foreign_evidence",
        "tampered_evidence",
        "duplicate_evidence",
    }:
        assert graph["nodes"][0]["node_id"] not in {
            item["node_id"] for item in filtered["nodes"]
        }
    else:
        assert graph["nodes"][0]["node_id"] in {
            item["node_id"] for item in filtered["nodes"]
        }
    assert graph["edges"][0]["edge_id"] not in {
        item["edge_id"] for item in filtered["edges"]
    }


CASE_ID = "CASE-20260717-CLAIM"
THREAD_ID = "thread-claim-gate"
TURN_ID = "turn-claim-gate"
RUNTIME_ID = "runtime-claim-gate"


def _runtime_metadata(
    call_id: str,
    *,
    thread_id: str = THREAD_ID,
    turn_id: str = TURN_ID,
) -> dict[str, object]:
    return {
        "threadId": thread_id,
        "x-codex-turn-metadata": {
            "thread_id": thread_id,
            "turn_id": turn_id,
            "model": "traceusb-claim-test",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _setup_runtime(tmp_path: Path, *, case_id: str = CASE_ID):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case = create_case_workspace(runtime, case_id, "Claim Gate", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=case_id, goal="Validate runtime claims")
    )
    lease = store.acquire_runtime_owner(
        case_id,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=case_id,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Investigate the current Case",
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=case_id,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_ID,
        allowed_tools={
            "case_status_read",
            "windows_command_execute",
            "claim_propose",
        },
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, case, store, run, bridge, grant


def _call(
    bridge: AgentMcpToolBridge,
    grant,
    tool_name: str,
    arguments: dict[str, object],
    call_id: str,
    *,
    thread_id: str = THREAD_ID,
    turn_id: str = TURN_ID,
) -> ToolOutcome:
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_ID,
        tool_name=tool_name,
        arguments=arguments,
        runtime_metadata=_runtime_metadata(
            call_id,
            thread_id=thread_id,
            turn_id=turn_id,
        ),
    )


def _import_evidence(runtime: RuntimePaths, case_id: str, tmp_path: Path, sequence: int = 1):
    source = tmp_path / f"claim-source-{sequence}.log"
    source.write_text(f"traceusb claim evidence {sequence}\n", encoding="utf-8")
    return import_file_as_evidence(runtime, case_id, source, "log", sequence)


def _projection(outcome: ToolOutcome) -> ClaimProjection:
    return ClaimProjection.model_validate(outcome.details["claim_projection"])


def _semantic_finding(
    evidence_id: str,
    *,
    category: str = "negative_observation",
    disposition: str = "no_hit_observed",
    start: str | None = "2026-07-25T10:00:00Z",
    end: str | None = "2026-07-25T10:05:00Z",
    limitations: list[str] | None = None,
) -> dict[str, object]:
    return {
        "finding_category": category,
        "disposition": disposition,
        "coverage": {
            "time_range": {"start": start, "end": end},
            "data_source_evidence_ids": [evidence_id],
            "targets": ["203.0.113.181:443"],
            "query_or_method": "Exact IOC search over the bounded collection.",
            "collection_position": "NAT inside interface",
            "known_limitations": (
                ["The observation cannot prove historical absence."]
                if limitations is None
                else limitations
            ),
        },
    }


@pytest.mark.parametrize(
    ("category", "disposition"),
    [
        ("incident_attribution", "confirmed"),
        ("negative_observation", "attributed"),
        ("control_validation", "no_hit_observed"),
    ],
)
def test_semantic_claim_rejects_cross_category_disposition(
    category: str, disposition: str
):
    with pytest.raises(ValidationError):
        ClaimProposal(
            text="Invalid semantic pairing",
            requested_classification="confirmed",
            evidence_ids=["EV-TEST"],
            source_tool_call_ids=["call-source"],
            finding=_semantic_finding(
                "EV-TEST",
                category=category,
                disposition=disposition,
            ),
        )


def test_semantic_claim_requires_bounded_time_and_unresolved_limitations():
    with pytest.raises(ValidationError):
        ClaimProposal(
            text="Unbounded zero-hit",
            requested_classification="confirmed",
            evidence_ids=["EV-TEST"],
            source_tool_call_ids=["call-source"],
            finding=_semantic_finding("EV-TEST", end=None),
        )
    with pytest.raises(ValidationError):
        ClaimProposal(
            text="Unexplained evidence gap",
            requested_classification="confirmed",
            evidence_ids=["EV-TEST"],
            source_tool_call_ids=["call-source"],
            finding=_semantic_finding(
                "EV-TEST",
                category="incident_attribution",
                disposition="unresolved_due_evidence_gap",
                start=None,
                end=None,
                limitations=[],
            ),
        )


def test_semantic_negative_observation_round_trips_and_is_not_attribution(
    tmp_path: Path,
):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    source = _call(bridge, grant, "case_status_read", {}, "call-source")
    assert evidence.evidence_id in source.evidence_refs

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "目标 IOC 在五分钟采集窗口内未命中。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source"],
            "finding": _semantic_finding(evidence.evidence_id),
        },
        "call-semantic-claim",
    )
    projection = ClaimProjectionV2.model_validate(
        outcome.details["claim_projection"]
    )
    assert projection.schema_version == "traceusb.claim_projection.v2"
    assert projection.finding.finding_category.value == "negative_observation"

    aggregate = store.get_run(CASE_ID, run.run_id)
    claim_call = next(
        item
        for item in aggregate.tool_calls
        if item.tool_name == "claim_propose"
    )
    verified = verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    )
    assert verified is not None
    semantic_input = report_confirmed_inputs(
        [verified], expected_case_id=CASE_ID, expected_runtime=runtime
    )[0]
    assert semantic_input.finding == projection.finding

    graph_result = reconcile_case_verified_claim_graph(runtime, case_id=CASE_ID)
    assert projection.claim_id in graph_result["active_claim_ids"]
    db_path = runtime.traceusb_home / "cases" / case.case_id / "case.db"
    with create_session(db_path) as session:
        node = session.exec(
            select(GraphNodeRecord).where(GraphNodeRecord.case_id == CASE_ID)
        ).all()
        semantic_node = next(
            item
            for item in node
            if json.loads(item.properties_json).get("claim_id") == projection.claim_id
        )
        properties = json.loads(semantic_node.properties_json)
        assert properties["schema_version"] == "traceusb.verified_claim_graph.v2"
        assert properties["finding"]["finding_category"] == "negative_observation"

    markdown = build_final_report_draft_markdown(runtime, CASE_ID)
    negative = markdown.split("## Negative Observations", 1)[1].split(
        "## Control Validation", 1
    )[0]
    attribution = markdown.split("## Confirmed Incident Attribution", 1)[1].split(
        "## Unresolved Attribution", 1
    )[0]
    assert projection.text in negative
    assert "coverage.time_range" in negative
    assert projection.text not in attribution

    review, warnings = build_investigation_review(
        runtime,
        CASE_ID,
        "REVIEW-SEMANTIC",
        "2026-07-25T10:10:00Z",
    )
    assert warnings == []
    finding = next(item for item in review["findings"] if item["claim_id"] == projection.claim_id)
    assert finding["confirmed_finding"] is True
    assert finding["confirmed_incident_attribution"] is False
    assert finding["coverage"]["data_source_evidence_ids"] == [evidence.evidence_id]

    # A stale Claim-derived projection must not re-enter downstream confirmed
    # surfaces just because the generic Graph rows remain in the Case DB.
    with create_session(db_path) as session:
        session.add(
            GraphNodeRecord(
                node_id="AGN-CLAIM-STALE-READ-SURFACE",
                case_id=CASE_ID,
                node_type="HypothesisNode",
                label="STALE GRAPH CLAIM MUST NOT APPEAR",
                status="confirmed",
                properties_json=canonical_json(
                    {
                        "schema_version": VERIFIED_CLAIM_GRAPH_SCHEMA,
                        "claim_id": "CLM-STALE-READ-SURFACE",
                        "evidence_ids": [evidence.evidence_id],
                        "source_tool_call_ids": [],
                        "claim_audit_id": "AUD-STALE-READ-SURFACE",
                        "confirmed_fact": True,
                        "advisory": False,
                        "finding": None,
                    }
                ),
            )
        )
        session.add(
            GraphEdgeRecord(
                edge_id="AGE-CLAIM-STALE-READ-SURFACE",
                case_id=CASE_ID,
                source_node_id="AGN-EVIDENCE-STALE-READ-SURFACE",
                target_node_id="AGN-CLAIM-STALE-READ-SURFACE",
                edge_type="evidence_supports_hypothesis",
                evidence_id=evidence.evidence_id,
            )
        )
        session.commit()

    downstream_report = build_final_report_draft_markdown(runtime, CASE_ID)
    downstream_review, downstream_warnings = build_investigation_review(
        runtime,
        CASE_ID,
        "REVIEW-SEMANTIC-STALE-READ",
        "2026-07-25T10:11:00Z",
    )
    assert downstream_warnings == []
    assert "STALE GRAPH CLAIM MUST NOT APPEAR" not in downstream_report
    assert "STALE GRAPH CLAIM MUST NOT APPEAR" not in json.dumps(
        downstream_review,
        ensure_ascii=False,
    )

    with create_session(db_path) as session:
        audit = session.get(AuditEventRecord, projection.audit_id)
        assert audit is not None
        details = json.loads(audit.details_json)
        details["claim_projection"]["finding"]["coverage"]["query_or_method"] = (
            "tampered method"
        )
        audit.details_json = canonical_json(details)
        session.add(audit)
        session.commit()
    assert verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    ) is None


def test_semantic_coverage_evidence_mismatch_is_rejected(tmp_path: Path):
    runtime, _, _, _, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source")

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Coverage references Evidence outside this Claim.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source"],
            "finding": _semantic_finding("EV-NOT-REQUESTED"),
        },
        "call-semantic-mismatch",
    )
    projection = ClaimProjectionV2.model_validate(outcome.details["claim_projection"])
    assert projection.decision is ClaimDecision.REJECTED
    assert "claim_gate.coverage_evidence_mismatch" in projection.warnings


def test_claim_wire_schema_is_required_strict_and_has_no_server_context(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    registry = InvestigationToolRegistry(runtime)
    manifest = next(item for item in registry.manifest() if item.name == "claim_propose")

    assert set(manifest.input_schema["required"]) == {
        "text",
        "requested_classification",
        "evidence_ids",
        "source_tool_call_ids",
    }
    serialized = json.dumps(manifest.input_schema, sort_keys=True).lower()
    for forbidden in ("case_id", "run_id", "capability", "traceusb_home", "cwd"):
        assert forbidden not in serialized
    accepted = registry.validate(
        "claim_propose",
        "1.0.0",
        {
            "text": "wire input",
            "requested_classification": "confirmed",
            "evidence_ids": [],
            "source_tool_call_ids": ["call-source"],
        },
    )
    assert accepted.requested_classification == "confirmed"
    for invalid in (
        {
            "text": "missing refs",
            "requested_classification": "confirmed",
        },
        {
            "text": "null refs",
            "requested_classification": "confirmed",
            "evidence_ids": None,
            "source_tool_call_ids": None,
        },
        {
            "text": "empty sources",
            "requested_classification": "confirmed",
            "evidence_ids": [],
            "source_tool_call_ids": [],
        },
    ):
        with pytest.raises(ToolInputInvalid):
            registry.validate("claim_propose", "1.0.0", invalid)


def _complete_manual_source(
    bridge: AgentMcpToolBridge,
    *,
    call_id: str,
    outcome: ToolOutcome,
):
    projector = bridge._runtime_projector
    assert projector is not None
    claim = projector.ensure_mcp_request(
        {
            "name": "case_status_read",
            "arguments": {},
            "_meta": _runtime_metadata(call_id),
        }
    )
    projector.mark_runtime_call_running(claim.tool_call_id)
    projector.complete_runtime_call(claim.tool_call_id, outcome)
    return claim


def _create_directory_alias(alias_path: Path, target_path: Path) -> None:
    if os.name == "nt":
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(alias_path), str(target_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            return
    try:
        alias_path.symlink_to(target_path, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Directory alias creation is unavailable: {exc}")


def test_confirmed_claim_with_valid_observed_evidence_is_accepted_and_durable(tmp_path: Path):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    source = _call(bridge, grant, "case_status_read", {}, "call-source")
    assert evidence.evidence_id in source.evidence_refs

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "该日志已由当前 Case Evidence 证实。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source"],
        },
        "call-claim",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.ACCEPTED
    assert projection.effective_classification is ClaimClassification.CONFIRMED
    assert projection.valid_evidence_ids == [evidence.evidence_id]
    assert projection.confirmed_fact is True
    assert projection.advisory is False
    assert outcome.evidence_refs == [evidence.evidence_id]
    assert outcome.audit_refs == [projection.audit_id]
    assert claim_gate_status(outcome) is EvidenceGateStatus.PASSED

    aggregate = store.get_run(CASE_ID, run.run_id)
    source_call = next(item for item in aggregate.tool_calls if item.tool_name == "case_status_read")
    claim_call = next(item for item in aggregate.tool_calls if item.tool_name == "claim_propose")
    assert projection.source_tool_call_ids == [source_call.tool_call_id]
    assert claim_call.status is ToolCallStatus.COMPLETED
    assert claim_call.evidence_gate_status is EvidenceGateStatus.PASSED
    assert claim_call.audit_refs == [projection.audit_id]

    durable_outcome = store.get_runtime_outcome(CASE_ID, claim_call.tool_call_id)
    verified = verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    )
    assert verified is not None
    assert verified.projection == projection
    detached = verified.projection
    detached.valid_evidence_ids[0] = "EV-20260717-INJECTED"
    with pytest.raises(AttributeError):
        verified._canonical_payload = "{}"
    assert report_confirmed_inputs(
        [projection], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []
    assert graph_confirmed_inputs(
        [projection], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []
    assert report_confirmed_inputs(
        [verified], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == [
        ReportConfirmedClaimInput(
            claim_id=projection.claim_id,
            text=projection.text,
            evidence_ids=[evidence.evidence_id],
            source_tool_call_ids=[source_call.tool_call_id],
            audit_id=projection.audit_id,
        )
    ]
    assert graph_confirmed_inputs(
        [verified], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == [
        GraphConfirmedClaimInput(
            claim_id=projection.claim_id,
            text=projection.text,
            evidence_ids=[evidence.evidence_id],
            source_tool_call_ids=[source_call.tool_call_id],
            audit_id=projection.audit_id,
        )
    ]
    report_input = report_confirmed_inputs(
        [verified],
        expected_case_id=CASE_ID,
        expected_runtime=runtime,
    )[0]
    assert isinstance(report_input.evidence_ids, tuple)
    assert isinstance(report_input.source_tool_call_ids, tuple)
    with pytest.raises(AttributeError):
        report_input.evidence_ids.append("EV-20260717-INJECTED")
    with pytest.raises(AttributeError):
        report_input.source_tool_call_ids.clear()
    assert report_confirmed_inputs(
        [verified],
        expected_case_id="CASE-20260717-OTHER",
        expected_runtime=runtime,
    ) == []
    malformed_wrapper = object.__new__(VerifiedClaimProjection)
    assert report_confirmed_inputs(
        [malformed_wrapper],
        expected_case_id=CASE_ID,
        expected_runtime=runtime,
    ) == []
    assert graph_confirmed_inputs(
        [malformed_wrapper],
        expected_case_id=CASE_ID,
        expected_runtime=runtime,
    ) == []
    report = build_final_report_draft_markdown(runtime, CASE_ID)
    assert projection.text in report
    assert f"Verified Claim `{projection.claim_id}`" in report
    assert projection.audit_id in report
    assert report.count(projection.text) == 1
    polluted = build_final_report_draft_markdown(
        runtime,
        CASE_ID,
        verified_claims=[projection, malformed_wrapper],
    )
    assert projection.text not in polluted

    with create_session(case.case_dir_abs / "case.db") as session:
        audits = list(
            session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.action_type == "agent.claim.proposed"
                )
            ).all()
        )
    assert [item.audit_id for item in audits] == [projection.audit_id]
    audit_lines = [
        json.loads(line)
        for line in (case.case_dir_abs / "audit.log")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    assert sum(item.get("audit_id") == projection.audit_id for item in audit_lines) == 1


def test_verified_claim_graph_projection_is_idempotent_repairs_and_invalidates(
    tmp_path: Path,
):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-graph")
    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "该 Evidence 已形成可撤销的 confirmed Graph projection。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-graph"],
        },
        "call-claim-graph",
    )
    projection = _projection(outcome)
    claim_call = next(
        item
        for item in store.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    verified = verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    )
    assert verified is not None

    first = project_verified_claims_to_graph(runtime, store, CASE_ID, [verified])
    assert first["projected_claim_ids"] == [projection.claim_id]
    assert first["active_claim_ids"] == [projection.claim_id]
    with create_session(case.case_dir_abs / "case.db") as session:
        claim_nodes = [
            item
            for item in session.exec(select(GraphNodeRecord)).all()
            if json.loads(item.properties_json).get("claim_id") == projection.claim_id
        ]
        assert len(claim_nodes) == 1
        claim_node = claim_nodes[0]
        properties = json.loads(claim_node.properties_json)
        assert claim_node.status == "confirmed"
        assert properties["schema_version"] == VERIFIED_CLAIM_GRAPH_SCHEMA
        assert properties["evidence_ids"] == [evidence.evidence_id]
        assert properties["claim_audit_id"] == projection.audit_id
        edges = session.exec(
            select(GraphEdgeRecord).where(
                GraphEdgeRecord.target_node_id == claim_node.node_id
            )
        ).all()
        assert len(edges) == 1
        assert edges[0].evidence_id == evidence.evidence_id
        graph_audit = session.get(AuditEventRecord, properties["graph_audit_id"])
        assert graph_audit is not None
        assert graph_audit.action_type == VERIFIED_CLAIM_GRAPH_AUDIT

    second = project_verified_claims_to_graph(runtime, store, CASE_ID, [verified, verified])
    assert second["projected_claim_ids"] == []
    assert second["repaired_claim_ids"] == []

    graph_audit_id = properties["graph_audit_id"]
    with create_session(case.case_dir_abs / "case.db") as session:
        session.delete(session.get(GraphEdgeRecord, edges[0].edge_id))
        session.delete(session.get(AuditEventRecord, graph_audit_id))
        session.commit()
    audit_lines = (case.case_dir_abs / "audit.log").read_text(encoding="utf-8").splitlines()
    (case.case_dir_abs / "audit.log").write_text(
        "\n".join(line for line in audit_lines if graph_audit_id not in line) + "\n",
        encoding="utf-8",
    )
    repaired = project_verified_claims_to_graph(runtime, store, CASE_ID, [])
    assert repaired["repaired_claim_ids"] == [projection.claim_id]
    assert (case.case_dir_abs / "audit.log").read_text(encoding="utf-8").count(
        graph_audit_id
    ) == 1

    Path(evidence.stored_abs_path).write_bytes(b"tampered after graph projection")
    invalidated = project_verified_claims_to_graph(runtime, store, CASE_ID, [verified])
    assert invalidated["invalidated_claim_ids"] == [projection.claim_id]
    assert invalidated["active_claim_ids"] == []
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, claim_node.node_id) is None
        assert session.get(GraphEdgeRecord, edges[0].edge_id) is None
        invalidation_audits = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type
                == VERIFIED_CLAIM_GRAPH_INVALIDATED_AUDIT
            )
        ).all()
        assert len(invalidation_audits) == 1


def test_verified_claim_graph_projection_accepts_same_case_cross_run_and_rejects_cross_case(
    tmp_path: Path,
):
    runtime, _case, store, run_a, bridge_a, grant_a = _setup_runtime(tmp_path)
    evidence_a = _import_evidence(runtime, CASE_ID, tmp_path, 11)
    _call(bridge_a, grant_a, "case_status_read", {}, "call-source-graph-run-a")
    _call(
        bridge_a,
        grant_a,
        "claim_propose",
        {
            "text": "Run A confirmed Graph Claim。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence_a.evidence_id],
            "source_tool_call_ids": ["call-source-graph-run-a"],
        },
        "call-claim-graph-run-a",
    )
    call_a = next(
        item
        for item in store.get_run(CASE_ID, run_a.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    verified_a = verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run_a.run_id,
        tool_call_id=call_a.tool_call_id,
    )
    projector_a = bridge_a._runtime_projector
    assert projector_a is not None
    projector_a.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="completed",
            error="",
        )
    )

    _runtime_b, _case_b, store_b, run_b, bridge_b, grant_b = _setup_runtime(tmp_path)
    _call(
        bridge_b,
        grant_b,
        "case_status_read",
        {},
        "call-source-graph-run-b",
        thread_id="thread-claim-gate-b",
        turn_id="turn-claim-gate-b",
    )
    _call(
        bridge_b,
        grant_b,
        "claim_propose",
        {
            "text": "Run B confirmed Graph Claim。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence_a.evidence_id],
            "source_tool_call_ids": ["call-source-graph-run-b"],
        },
        "call-claim-graph-run-b",
        thread_id="thread-claim-gate-b",
        turn_id="turn-claim-gate-b",
    )
    call_b = next(
        item
        for item in store_b.get_run(CASE_ID, run_b.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    verified_b = verified_claim_projection_from_durable_store(
        runtime,
        store_b,
        case_id=CASE_ID,
        run_id=run_b.run_id,
        tool_call_id=call_b.tool_call_id,
    )

    other_case_id = "CASE-20260717-CLAIM-OTHER"
    _runtime_c, _case_c, store_c, run_c, bridge_c, grant_c = _setup_runtime(
        tmp_path,
        case_id=other_case_id,
    )
    evidence_c = _import_evidence(runtime, other_case_id, tmp_path, 12)
    _call(
        bridge_c,
        grant_c,
        "case_status_read",
        {},
        "call-source-graph-other-case",
        thread_id="thread-claim-gate-c",
        turn_id="turn-claim-gate-c",
    )
    _call(
        bridge_c,
        grant_c,
        "claim_propose",
        {
            "text": "Other Case must not enter this Graph。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence_c.evidence_id],
            "source_tool_call_ids": ["call-source-graph-other-case"],
        },
        "call-claim-graph-other-case",
        thread_id="thread-claim-gate-c",
        turn_id="turn-claim-gate-c",
    )
    call_c = next(
        item
        for item in store_c.get_run(other_case_id, run_c.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    verified_c = verified_claim_projection_from_durable_store(
        runtime,
        store_c,
        case_id=other_case_id,
        run_id=run_c.run_id,
        tool_call_id=call_c.tool_call_id,
    )

    assert verified_a is not None and verified_b is not None and verified_c is not None
    result = reconcile_case_verified_claim_graph(
        runtime,
        case_id=CASE_ID,
    )
    assert len(result["active_claim_ids"]) == 2
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        labels = {
            item.label
            for item in session.exec(select(GraphNodeRecord)).all()
            if json.loads(item.properties_json).get("schema_version")
            == VERIFIED_CLAIM_GRAPH_SCHEMA
            and item.node_type == "HypothesisNode"
        }
    assert labels == {
        "Run A confirmed Graph Claim。",
        "Run B confirmed Graph Claim。",
    }
    relocated_runtime = RuntimePaths.from_home(tmp_path / "TraceUSB-Relocated")
    shutil.copytree(runtime.traceusb_home, relocated_runtime.traceusb_home)
    relocated = project_verified_claims_to_graph(
        relocated_runtime,
        SQLiteRuntimeProjectionStore(relocated_runtime),
        CASE_ID,
        [],
    )
    assert relocated["active_claim_ids"] == result["active_claim_ids"]


def test_runtime_and_durable_source_aliases_canonicalize_and_dedupe(tmp_path: Path):
    runtime, _case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-alias")
    aggregate = store.get_run(CASE_ID, run.run_id)
    source_call = next(item for item in aggregate.tool_calls if item.tool_name == "case_status_read")

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "  别名必须规范化为唯一 durable ToolCall ID。  ",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": [
                "call-source-alias",
                source_call.tool_call_id,
                "call-source-alias",
            ],
        },
        "call-claim-alias",
    )

    assert _projection(outcome).source_tool_call_ids == [source_call.tool_call_id]


def test_confirmed_adapter_rejects_genuine_wrapper_from_another_runtime_home(
    tmp_path: Path,
):
    def verified_for(home: Path, text: str, suffix: str):
        runtime, _case, store, run, bridge, grant = _setup_runtime(home)
        evidence = _import_evidence(runtime, CASE_ID, home)
        _call(
            bridge,
            grant,
            "case_status_read",
            {},
            f"call-source-cross-home-{suffix}",
        )
        _call(
            bridge,
            grant,
            "claim_propose",
            {
                "text": text,
                "requested_classification": "confirmed",
                "evidence_ids": [evidence.evidence_id],
                "source_tool_call_ids": [f"call-source-cross-home-{suffix}"],
            },
            f"call-claim-cross-home-{suffix}",
        )
        claim_call = next(
            item
            for item in store.get_run(CASE_ID, run.run_id).tool_calls
            if item.tool_name == "claim_propose"
        )
        verified = verified_claim_projection_from_durable_store(
            runtime,
            store,
            case_id=CASE_ID,
            run_id=run.run_id,
            tool_call_id=claim_call.tool_call_id,
        )
        assert verified is not None
        return runtime, verified

    runtime_a, verified_a = verified_for(
        tmp_path / "home-a",
        "Home A confirmed Claim.",
        "a",
    )
    _runtime_b, verified_b = verified_for(
        tmp_path / "home-b",
        "Home B confirmed Claim.",
        "b",
    )

    report_inputs = report_confirmed_inputs(
        [verified_a, verified_b],
        expected_case_id=CASE_ID,
        expected_runtime=runtime_a,
    )
    graph_inputs = graph_confirmed_inputs(
        [verified_a, verified_b],
        expected_case_id=CASE_ID,
        expected_runtime=runtime_a,
    )
    assert [item.text for item in report_inputs] == ["Home A confirmed Claim."]
    assert [item.text for item in graph_inputs] == ["Home A confirmed Claim."]
    report = build_final_report_draft_markdown(
        runtime_a,
        CASE_ID,
        verified_claims=[verified_b, verified_a],
    )
    assert "Home A confirmed Claim." in report
    assert "Home B confirmed Claim." not in report


def test_claim_service_rejects_proposal_that_differs_from_durable_input(tmp_path: Path):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-input-binding")
    projector = bridge._runtime_projector
    assert projector is not None
    durable_claim = projector.ensure_mcp_request(
        {
            "name": "claim_propose",
            "arguments": {
                "text": "ORIGINAL DURABLE INPUT",
                "requested_classification": "confirmed",
                "evidence_ids": [evidence.evidence_id],
                "source_tool_call_ids": ["call-source-input-binding"],
            },
            "_meta": _runtime_metadata("call-claim-input-binding"),
        }
    )
    projector.mark_runtime_call_running(durable_claim.tool_call_id)
    service = InvestigationClaimService(runtime, store=store)

    with pytest.raises(InvestigationClaimError, match="durable ToolCall input"):
        service.propose(
            case_id=CASE_ID,
            run_id=run.run_id,
            proposal_tool_call_id=durable_claim.tool_call_id,
            proposal=ClaimProposal(
                text="DIFFERENT SERVICE PROPOSAL",
                requested_classification="confirmed",
                evidence_ids=[evidence.evidence_id],
                source_tool_call_ids=["call-source-input-binding"],
            ),
        )
    with create_session(case.case_dir_abs / "case.db") as session:
        audits = list(
            session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.action_type == "agent.claim.proposed"
                )
            ).all()
        )
    assert audits == []


def test_claim_service_rejects_store_from_another_runtime_home(tmp_path: Path):
    runtime_a = RuntimePaths.from_home(tmp_path / "TraceUSB-A")
    runtime_b = RuntimePaths.from_home(tmp_path / "TraceUSB-B")

    with pytest.raises(InvestigationClaimError, match="canonical TRACEUSB_HOME"):
        InvestigationClaimService(
            runtime_a,
            store=SQLiteRuntimeProjectionStore(runtime_b),
        )


def test_claim_service_rejects_evidence_gate_from_another_runtime_home(
    tmp_path: Path,
):
    runtime_a = RuntimePaths.from_home(tmp_path / "TraceUSB-A")
    runtime_b = RuntimePaths.from_home(tmp_path / "TraceUSB-B")

    with pytest.raises(InvestigationClaimError, match="canonical TRACEUSB_HOME"):
        InvestigationClaimService(
            runtime_a,
            evidence_gate=EvidenceGate(runtime_b),
        )


def test_claim_service_rejects_runtime_authority_rebinding_after_construction(
    tmp_path: Path,
):
    runtime_a = RuntimePaths.from_home(tmp_path / "TraceUSB-A")
    runtime_b = RuntimePaths.from_home(tmp_path / "TraceUSB-B")
    store = SQLiteRuntimeProjectionStore(runtime_a)
    service = InvestigationClaimService(runtime_a, store=store)
    store.runtime = runtime_b

    with pytest.raises(InvestigationClaimError, match="TRACEUSB_HOME"):
        service.propose(
            case_id=CASE_ID,
            run_id="AGRUN-MIXED-HOME",
            proposal_tool_call_id="AGTC-MIXED-HOME",
            proposal=ClaimProposal(
                text="Authority changes must fail before durable reads.",
                requested_classification="confirmed",
                evidence_ids=[],
                source_tool_call_ids=["AGTC-SOURCE-MIXED-HOME"],
            ),
        )


def test_completed_claim_exact_replay_does_not_duplicate_audit(tmp_path: Path):
    runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-replay")
    arguments = {
        "text": "completed Claim replay 必须返回相同 durable outcome。",
        "requested_classification": "confirmed",
        "evidence_ids": [evidence.evidence_id],
        "source_tool_call_ids": ["call-source-replay"],
    }

    first = _call(bridge, grant, "claim_propose", arguments, "call-claim-replay")
    replayed = _call(bridge, grant, "claim_propose", arguments, "call-claim-replay")

    assert replayed == first
    projection = _projection(first)
    with create_session(case.case_dir_abs / "case.db") as session:
        audits = list(
            session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.audit_id == projection.audit_id
                )
            ).all()
        )
    assert len(audits) == 1
    audit_lines = [
        json.loads(line)
        for line in (case.case_dir_abs / "audit.log").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert sum(item.get("audit_id") == projection.audit_id for item in audit_lines) == 1


def test_store_backed_verifier_rejects_missing_audit_or_later_evidence_tamper(tmp_path: Path):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-reverify")
    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Verifier 必须重新读取 Audit 与 Evidence。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-reverify"],
        },
        "call-claim-reverify",
    )
    projection = _projection(outcome)
    claim_call = next(
        item
        for item in store.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    assert verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    ) is not None

    Path(evidence.stored_abs_path).write_bytes(b"tampered after accepted projection")
    assert verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    ) is None
    Path(evidence.stored_abs_path).write_text(
        "traceusb claim evidence 1\n",
        encoding="utf-8",
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        audit = session.get(AuditEventRecord, projection.audit_id)
        assert audit is not None
        session.delete(audit)
        session.commit()
    assert verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    ) is None


def test_verified_wrapper_revalidates_durable_authority_on_every_adapter_read(
    tmp_path: Path,
):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-stale-wrapper")
    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "A previously verified Claim must not outlive its authority.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-stale-wrapper"],
        },
        "call-claim-stale-wrapper",
    )
    projection = _projection(outcome)
    claim_call = next(
        item
        for item in store.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    verified = verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    )
    assert verified is not None
    assert report_confirmed_inputs(
        [verified], expected_case_id=CASE_ID, expected_runtime=runtime
    )
    assert graph_confirmed_inputs(
        [verified], expected_case_id=CASE_ID, expected_runtime=runtime
    )

    Path(evidence.stored_abs_path).write_bytes(b"tampered after wrapper creation")

    with pytest.raises(InvestigationClaimError, match="durable authority"):
        _ = verified.projection
    assert report_confirmed_inputs(
        [verified], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []
    assert graph_confirmed_inputs(
        [verified], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []
    report = build_final_report_draft_markdown(
        runtime,
        CASE_ID,
        verified_claims=[verified],
    )
    assert projection.text not in report

    forged = object.__new__(VerifiedClaimProjection)
    object.__setattr__(forged, "_runtime", runtime)
    object.__setattr__(forged, "_store", store)
    object.__setattr__(forged, "_case_id", CASE_ID)
    object.__setattr__(forged, "_run_id", run.run_id)
    object.__setattr__(forged, "_tool_call_id", "AGTC-RUNTIME-FORGED-01")
    object.__setattr__(
        forged,
        "_canonical_payload",
        canonical_json(projection.model_dump(mode="json")),
    )
    assert report_confirmed_inputs(
        [forged], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []
    assert graph_confirmed_inputs(
        [forged], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []


def test_store_backed_verifier_fails_closed_when_source_step_is_missing(
    tmp_path: Path,
):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-missing-step")
    _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "A missing source Step is durable corruption, not confirmation.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-missing-step"],
        },
        "call-claim-missing-step",
    )
    aggregate = store.get_run(CASE_ID, run.run_id)
    claim_call = next(
        item for item in aggregate.tool_calls if item.tool_name == "claim_propose"
    )
    source_call = next(
        item for item in aggregate.tool_calls if item.tool_name == "case_status_read"
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        source_step = session.get(InvestigationStepRecord, source_call.step_id)
        assert source_step is not None
        session.delete(source_step)
        session.commit()

    assert verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    ) is None


def test_store_backed_verifier_rejects_mixed_runtime_home_authority(tmp_path: Path):
    runtime_a, _case, store_a, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime_a, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-mixed-home")
    _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Confirmed authority cannot mix two TRACEUSB_HOME roots.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-mixed-home"],
        },
        "call-claim-mixed-home",
    )
    claim_call = next(
        item
        for item in store_a.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    assert verified_claim_projection_from_durable_store(
        runtime_a,
        store_a,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    ) is not None

    runtime_b = RuntimePaths.from_home(tmp_path / "TraceUSB-B")
    shutil.copytree(runtime_a.traceusb_home, runtime_b.traceusb_home)
    replacement = b"COMPLETELY DIFFERENT EVIDENCE\n"
    evidence_b_path = runtime_b.abs_from_rel(evidence.stored_rel_path)
    evidence_b_path.write_bytes(replacement)
    with create_session(runtime_b.case_dir(CASE_ID) / "case.db") as session:
        record = session.get(EvidenceRecord, evidence.evidence_id)
        assert record is not None
        record.stored_abs_path = str(evidence_b_path.resolve(strict=True))
        record.size = len(replacement)
        record.sha256 = sha256(replacement).hexdigest()
        session.add(record)
        session.commit()

    assert verified_claim_projection_from_durable_store(
        runtime_b,
        store_a,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    ) is None


@pytest.mark.parametrize(
    "failure",
    [
        OSError("durable path unavailable"),
        sqlite3.DatabaseError("durable database unavailable"),
    ],
    ids=["path-unavailable", "database-unavailable"],
)
def test_store_backed_verifier_fails_closed_when_authority_store_is_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    store = SQLiteRuntimeProjectionStore(runtime)

    def fail_get_run(*_args, **_kwargs):
        raise failure

    monkeypatch.setattr(store, "get_run", fail_get_run)
    assert verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id="AGRUN-UNAVAILABLE-AUTHORITY",
        tool_call_id="AGTC-UNAVAILABLE-AUTHORITY",
    ) is None


def test_confirmed_claim_without_evidence_is_downgraded_and_never_reaches_surfaces(tmp_path: Path):
    runtime, _case, store, run, bridge, grant = _setup_runtime(tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-empty")

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "尚无 Evidence 支撑的判断。",
            "requested_classification": "confirmed",
            "evidence_ids": [],
            "source_tool_call_ids": ["call-source-empty"],
        },
        "call-claim-empty",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.DOWNGRADED
    assert projection.effective_classification is ClaimClassification.HYPOTHESIS
    assert projection.valid_evidence_ids == []
    assert projection.confirmed_fact is False
    assert projection.advisory is True
    assert claim_gate_status(outcome) is EvidenceGateStatus.DOWNGRADED
    assert report_confirmed_inputs(
        [projection], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []
    assert graph_confirmed_inputs(
        [projection], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []
    claim_call = next(
        item
        for item in store.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    assert claim_call.evidence_gate_status is EvidenceGateStatus.DOWNGRADED


def test_unobserved_or_fake_evidence_is_rejected(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-observed")

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "不能借用未观察或虚构的 Evidence。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id, "EV-20260717-FAKE"],
            "source_tool_call_ids": ["call-source-observed"],
        },
        "call-claim-fake",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert projection.effective_classification is ClaimClassification.HYPOTHESIS
    assert projection.confirmed_fact is False
    assert "claim_gate.evidence_source_mismatch" in projection.warnings
    assert report_confirmed_inputs(
        [projection], expected_case_id=CASE_ID, expected_runtime=runtime
    ) == []


def test_cross_case_evidence_is_rejected_even_if_a_source_ref_lists_it(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    other_case_id = "CASE-20260717-CLAIM-OTHER"
    create_case_workspace(runtime, other_case_id, "Other Claim Case", "TraceUSB Lab")
    foreign = _import_evidence(runtime, other_case_id, tmp_path, sequence=2)
    _complete_manual_source(
        bridge,
        call_id="call-source-cross-case",
        outcome=ToolOutcome(
            status=ToolCallStatus.COMPLETED,
            summary="Server-side corruption fixture",
            evidence_refs=[foreign.evidence_id],
        ),
    )

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "其他 Case 的 Evidence 不能支撑当前 Claim。",
            "requested_classification": "confirmed",
            "evidence_ids": [foreign.evidence_id],
            "source_tool_call_ids": ["call-source-cross-case"],
        },
        "call-claim-cross-case",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert "evidence_gate.cross_case_evidence" in projection.warnings


@pytest.mark.parametrize("source_id", ["AGTC-RUNTIME-FAKE-01", "call-claim-self"])
def test_invalid_or_self_source_tool_call_is_rejected(tmp_path: Path, source_id: str):
    runtime, _case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-valid")

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "source provenance 必须属于 prior completed call。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": [source_id],
        },
        "call-claim-self",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert projection.confirmed_fact is False
    assert "claim_gate.source_tool_call_invalid" in projection.warnings


def test_non_completed_source_tool_call_is_rejected(tmp_path: Path):
    _runtime, _case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    failed_source = _complete_manual_source(
        bridge,
        call_id="call-source-failed",
        outcome=ToolOutcome(
            status=ToolCallStatus.FAILED,
            summary="Source failed",
            error_code="source_failed",
        ),
    )

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "失败的 source call 不能成为 provenance。",
            "requested_classification": "confirmed",
            "evidence_ids": [],
            "source_tool_call_ids": [failed_source.tool_call_id],
        },
        "call-claim-failed-source",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert "claim_gate.source_tool_call_invalid" in projection.warnings


def test_source_tool_call_from_another_case_and_run_is_rejected(tmp_path: Path):
    _runtime, _case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    foreign_case_id = "CASE-20260717-CLAIM-SOURCE-OTHER"
    (
        _foreign_runtime,
        _foreign_case,
        foreign_store,
        foreign_run,
        foreign_bridge,
        foreign_grant,
    ) = _setup_runtime(tmp_path, case_id=foreign_case_id)
    _call(
        foreign_bridge,
        foreign_grant,
        "case_status_read",
        {},
        "call-source-foreign-run",
    )
    foreign_source = next(
        item
        for item in foreign_store.get_run(foreign_case_id, foreign_run.run_id).tool_calls
        if item.tool_name == "case_status_read"
    )

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "其他 Case/Run 的 durable ToolCall 不能作为 source。",
            "requested_classification": "confirmed",
            "evidence_ids": [],
            "source_tool_call_ids": [foreign_source.tool_call_id],
        },
        "call-claim-foreign-source",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert "claim_gate.source_tool_call_invalid" in projection.warnings


def test_source_record_and_durable_outcome_mismatch_is_rejected(tmp_path: Path):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-corrupt")
    source_call = next(
        item
        for item in store.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "case_status_read"
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(AgentToolCallRecord, source_call.tool_call_id)
        assert record is not None
        record.evidence_refs_json = json.dumps(["EV-20260717-CORRUPTED"])
        session.add(record)
        session.commit()

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "ToolCall refs 与 durable outcome 不一致时必须 fail closed。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-corrupt"],
        },
        "call-claim-corrupt-source",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert "claim_gate.source_tool_call_invalid" in projection.warnings


def test_tampered_evidence_is_rejected_even_when_source_observed_it(tmp_path: Path):
    runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-tamper")
    Path(evidence.stored_abs_path).write_bytes(b"tampered-same-source")

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "被篡改 Evidence 不能形成 confirmed fact。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-tamper"],
        },
        "call-claim-tamper",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert projection.confirmed_fact is False
    assert {
        "evidence_gate.size_mismatch",
        "evidence_gate.sha256_mismatch",
    } & set(projection.warnings)
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(EvidenceRecord, evidence.evidence_id) is not None


def test_evidence_descendant_alias_inside_same_case_is_rejected(tmp_path: Path):
    runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    original = Path(evidence.stored_abs_path)
    target_dir = case.case_dir_abs / "evidence" / "alias-target"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / original.name
    shutil.move(str(original), target)
    alias_dir = case.case_dir_abs / "evidence" / "alias-view"
    _create_directory_alias(alias_dir, target_dir)
    alias_file = alias_dir / target.name
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(EvidenceRecord, evidence.evidence_id)
        assert record is not None
        record.stored_abs_path = str(alias_file)
        record.stored_rel_path = alias_file.relative_to(runtime.traceusb_home).as_posix()
        session.add(record)
        session.commit()
    _call(bridge, grant, "case_status_read", {}, "call-source-alias-path")

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Case 内 descendant alias 也不能成为 Evidence authority。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-alias-path"],
        },
        "call-claim-alias-path",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert "evidence_gate.path_unrecoverable" in projection.warnings


def test_evidence_gate_rejects_descendant_alias_swapped_after_path_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    evidence_path = Path(evidence.stored_abs_path)
    managed_dir = evidence_path.parent
    outside_dir = tmp_path / "outside-evidence-race"
    outside_dir.mkdir()
    outside_file = outside_dir / evidence_path.name
    outside_file.write_bytes(evidence_path.read_bytes())
    outside_before = outside_file.read_bytes()
    _call(bridge, grant, "case_status_read", {}, "call-source-alias-race")

    claim_service = bridge._tools._claim_service
    gate = claim_service._evidence_gate
    original_resolve = gate._resolve_case_managed_file
    backup_dir = managed_dir.with_name(f"{managed_dir.name}-before-race")
    swapped = False

    def resolve_then_swap(rel_path: str, case_dir: Path) -> Path:
        nonlocal swapped
        resolved = original_resolve(rel_path, case_dir)
        if not swapped and resolved == evidence_path:
            managed_dir.rename(backup_dir)
            try:
                _create_directory_alias(managed_dir, outside_dir)
            except BaseException:
                backup_dir.rename(managed_dir)
                raise
            swapped = True
        return resolved

    monkeypatch.setattr(gate, "_resolve_case_managed_file", resolve_then_swap)
    try:
        outcome = _call(
            bridge,
            grant,
            "claim_propose",
            {
                "text": "路径检查后发生的 descendant alias 切换必须 fail closed。",
                "requested_classification": "confirmed",
                "evidence_ids": [evidence.evidence_id],
                "source_tool_call_ids": ["call-source-alias-race"],
            },
            "call-claim-alias-race",
        )
    finally:
        if swapped:
            if managed_dir.is_symlink():
                managed_dir.unlink()
            else:
                os.rmdir(managed_dir)
            backup_dir.rename(managed_dir)

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert "evidence_gate.path_unrecoverable" in projection.warnings
    assert outside_file.read_bytes() == outside_before


def test_claim_audit_hardlink_is_rejected_before_external_file_write(
    tmp_path: Path,
):
    runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-audit-hardlink")
    audit_path = case.case_dir_abs / "audit.log"
    external_audit = tmp_path / "external-audit.log"
    external_audit.write_bytes(audit_path.read_bytes())
    audit_path.unlink()
    try:
        os.link(external_audit, audit_path)
    except OSError as exc:
        pytest.skip(f"Hardlink creation is unavailable: {exc}")
    external_before = external_audit.read_bytes()

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Claim Audit must not append through an external hardlink.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-audit-hardlink"],
        },
        "call-claim-audit-hardlink",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert "claim_projection" not in outcome.details
    assert external_audit.read_bytes() == external_before
    with create_session(case.case_dir_abs / "case.db") as session:
        claim_audits = list(
            session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.action_type == "agent.claim.proposed"
                )
            ).all()
        )
    assert claim_audits == []


def test_claim_audit_copy_on_write_preserves_hardlink_created_after_handle_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import evidence_gate as evidence_gate_module

    runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-audit-late-link")
    audit_path = case.case_dir_abs / "audit.log"
    external_audit = tmp_path / "external-audit-late-link.log"
    original_final_path = evidence_gate_module._final_path_from_open_file
    external_before: list[bytes] = []

    def create_link_after_handle_check(stream):
        final_path = original_final_path(stream)
        stream_name = getattr(stream, "name", "")
        if (
            isinstance(stream_name, (str, os.PathLike))
            and Path(stream_name) == audit_path
            and not external_audit.exists()
        ):
            try:
                os.link(audit_path, external_audit)
            except OSError as exc:
                pytest.skip(f"Late hardlink creation is unavailable: {exc}")
            external_before.append(external_audit.read_bytes())
        return final_path

    monkeypatch.setattr(
        evidence_gate_module,
        "_final_path_from_open_file",
        create_link_after_handle_check,
    )
    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Late Audit hardlink must retain the unchanged old inode.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-audit-late-link"],
        },
        "call-claim-audit-late-link",
    )

    assert outcome.status is ToolCallStatus.COMPLETED
    assert external_before
    assert external_audit.read_bytes() == external_before[0]
    assert os.stat(audit_path).st_nlink == 1
    assert _projection(outcome).audit_id.encode("utf-8") in audit_path.read_bytes()


@pytest.mark.skipif(os.name != "nt", reason="Windows delete-sharing authority guard")
def test_claim_case_db_guard_blocks_post_check_hardlink_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.services import investigation_claims as claim_module

    runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-db-swap")
    db_path = case.case_dir_abs / "case.db"
    external_db = tmp_path / "external-case.db"
    external_db.write_bytes(db_path.read_bytes())
    external_before = external_db.read_bytes()
    real_create_session = claim_module.create_session
    attempted = False

    def replace_before_sqlite_open(path):
        nonlocal attempted
        if Path(path) == db_path and not attempted:
            attempted = True
            db_path.unlink()
            os.link(external_db, db_path)
        return real_create_session(path)

    monkeypatch.setattr(claim_module, "create_session", replace_before_sqlite_open)
    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Claim DB path replacement must fail before external DB write.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-db-swap"],
        },
        "call-claim-db-swap",
    )

    assert attempted is True
    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert external_db.read_bytes() == external_before
    with create_session(external_db) as session:
        external_claim_audits = list(
            session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.action_type == "agent.claim.proposed"
                )
            ).all()
        )
    assert external_claim_audits == []


def test_verified_factory_pins_case_db_across_complete_authority_reload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-verify-db-swap")
    _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Verified Claim reload must pin one private Case database.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-verify-db-swap"],
        },
        "call-claim-verify-db-swap",
    )
    claim_call = next(
        item
        for item in store.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    db_path = case.case_dir_abs / "case.db"
    external_db = tmp_path / "external-verified-case.db"
    external_db.write_bytes(db_path.read_bytes())
    external_before = external_db.read_bytes()
    real_get_run = store.get_run
    attempted = False

    def replace_before_store_reload(case_id, run_id):
        nonlocal attempted
        if not attempted:
            attempted = True
            db_path.unlink()
            os.link(external_db, db_path)
        return real_get_run(case_id, run_id)

    monkeypatch.setattr(store, "get_run", replace_before_store_reload)

    verified = verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    )

    assert attempted is True
    assert verified is None
    assert external_db.read_bytes() == external_before


def test_advisory_and_hypothesis_are_never_confirmed_surfaces(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-advisory")

    for index, classification in enumerate(("advisory", "hypothesis"), start=1):
        outcome = _call(
            bridge,
            grant,
            "claim_propose",
            {
                "text": f"{classification} 只作为调查建议。",
                "requested_classification": classification,
                "evidence_ids": [],
                "source_tool_call_ids": ["call-source-advisory"],
            },
            f"call-claim-{index}",
        )
        projection = _projection(outcome)
        assert projection.decision is ClaimDecision.ACCEPTED
        assert projection.confirmed_fact is False
        assert projection.advisory is True
        assert claim_gate_status(outcome) is EvidenceGateStatus.NOT_APPLICABLE
        assert report_confirmed_inputs(
            [projection], expected_case_id=CASE_ID, expected_runtime=runtime
        ) == []


def test_claim_text_redacts_system_secret_without_1000_character_truncation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "task6-secret-must-never-persist"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-secret")
    tail = "CLAIM-TAIL-MARKER"
    text = f"{'A' * 1500}{secret}{tail}"

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": text,
            "requested_classification": "hypothesis",
            "evidence_ids": [],
            "source_tool_call_ids": ["call-source-secret"],
        },
        "call-claim-secret",
    )

    projection = _projection(outcome)
    assert secret not in projection.text
    assert tail in projection.text
    assert len(projection.text) > 1000
    for path in case.case_dir_abs.rglob("*"):
        if path.is_file():
            assert secret.encode("utf-8") not in path.read_bytes()


def test_rotated_system_secret_is_removed_from_claim_and_all_case_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    prior_secret = "task6-prior-minimax-secret"
    current_secret = "task6-current-minimax-secret"
    monkeypatch.setenv("MiniMax_API_KEY", prior_secret)
    _runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-rotated-secret")

    monkeypatch.setenv("MiniMax_API_KEY", current_secret)
    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": f"Retained secret must be removed: {prior_secret}",
            "requested_classification": "hypothesis",
            "evidence_ids": [],
            "source_tool_call_ids": ["call-source-rotated-secret"],
        },
        "call-claim-rotated-secret",
    )

    serialized_outcome = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False)
    assert prior_secret not in serialized_outcome
    assert current_secret not in serialized_outcome
    assert "[secret]" in _projection(outcome).text
    for path in case.case_dir_abs.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert prior_secret.encode("utf-8") not in content
            assert current_secret.encode("utf-8") not in content


def test_rotated_system_secret_in_command_is_rejected_before_step_or_side_effect(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    prior_secret = "task6-prior-command-secret"
    current_secret = "task6-current-command-secret"
    monkeypatch.setenv("MiniMax_API_KEY", prior_secret)
    _runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    monkeypatch.setenv("MiniMax_API_KEY", current_secret)
    projector = bridge._runtime_projector
    assert projector is not None
    with projector._secret_values_lock:
        projector._secret_values = ()
    ensure_calls = 0
    real_ensure = projector.ensure_mcp_request

    def observed_ensure(params):
        nonlocal ensure_calls
        ensure_calls += 1
        return real_ensure(params)

    monkeypatch.setattr(projector, "ensure_mcp_request", observed_ensure)
    before_tree = {
        path.relative_to(case.case_dir_abs).as_posix(): path.read_bytes()
        for path in case.case_dir_abs.rglob("*")
        if path.is_file()
    }

    with pytest.raises(AgentMcpSessionError) as exc_info:
        _call(
            bridge,
            grant,
            "windows_command_execute",
            {"command_text": f"Write-Output '{prior_secret}'"},
            "call-command-rotated-secret",
        )
    assert exc_info.value.error_code == "runtime_correlation_invalid"
    assert ensure_calls == 0

    after_tree = {
        path.relative_to(case.case_dir_abs).as_posix(): path.read_bytes()
        for path in case.case_dir_abs.rglob("*")
        if path.is_file()
    }
    assert after_tree == before_tree
    assert store.get_run(CASE_ID, run.run_id).steps == []
    snapshot = bridge.sessions.snapshot(grant.session_id)
    assert snapshot.steps_reserved == 0
    assert snapshot.in_flight_steps == 0


def test_system_secret_used_as_reference_is_rejected_without_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    secret = "task6-secret-reference-must-never-persist"
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _runtime, case, _store, _run, bridge, grant = _setup_runtime(tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-secret-ref")

    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Reject a secret-shaped Evidence reference.",
            "requested_classification": "confirmed",
            "evidence_ids": [secret],
            "source_tool_call_ids": ["call-source-secret-ref"],
        },
        "call-claim-secret-ref",
    )

    projection = _projection(outcome)
    assert projection.decision is ClaimDecision.REJECTED
    assert projection.requested_evidence_ids == []
    assert "claim_gate.secret_ref_rejected" in projection.warnings
    assert secret not in json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False)
    for path in case.case_dir_abs.rglob("*"):
        if path.is_file():
            assert secret.encode("utf-8") not in path.read_bytes()


def test_strong_free_form_narrative_remains_advisory_after_accepted_claim(tmp_path: Path):
    runtime, _case, _store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-narrative")
    accepted = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Evidence 支撑的结构化 Claim。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-narrative"],
        },
        "call-claim-narrative",
    )
    assert _projection(accepted).confirmed_fact is True
    projector = bridge._runtime_projector
    assert projector is not None
    projector.project(
        AgentMessageCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            item_id="message-strong-claim",
            text="已经确认攻击者为 203.0.113.99，即使这段话没有 Evidence。",
            completed_at_ms=10,
        )
    )
    projector.project(
        TurnCompleted(
            thread_id=THREAD_ID,
            turn_id=TURN_ID,
            status="completed",
            error="",
        )
    )

    artifact = (
        runtime.case_dir(CASE_ID)
        / "ai"
        / "agent"
        / f"AGTURN-{run.run_id}.json"
    )
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    assert payload["assistant_message"].startswith("已经确认攻击者")
    assert payload["advisory"] is True
    assert payload["confirmed_fact"] is False


def test_malformed_confirmed_projection_fails_closed():
    with pytest.raises(ValidationError):
        ClaimProjection.model_validate(
            {
                "schema_version": "traceusb.claim_projection.v1",
                "claim_id": "AGCLAIM-forged",
                "decision": "accepted",
                "requested_classification": "confirmed",
                "effective_classification": "confirmed",
                "text": "forged",
                "requested_evidence_ids": [],
                "valid_evidence_ids": [],
                "source_tool_call_ids": [],
                "warnings": [],
                "audit_id": "AUD-AGCLAIM-forged",
                "advisory": False,
                "confirmed_fact": True,
            }
        )


def test_missing_durable_claim_cannot_enter_confirmed_adapter(tmp_path: Path):
    runtime, _case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-orphan")
    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Only a completed durable outcome may be consumed.",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-orphan"],
        },
        "call-claim-orphan",
    )
    aggregate = store.get_run(CASE_ID, run.run_id)
    call = next(item for item in aggregate.tool_calls if item.tool_name == "claim_propose")
    assert outcome.status is ToolCallStatus.COMPLETED
    assert verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id="AGTC-RUNTIME-MISSING-01",
    ) is None


def test_audit_orphan_after_completion_failure_becomes_outcome_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, case, store, run, bridge, grant = _setup_runtime(tmp_path)
    evidence = _import_evidence(runtime, CASE_ID, tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-source-orphan-cut")
    projector = bridge._runtime_projector
    assert projector is not None
    real_complete = projector.complete_runtime_call

    def fail_claim_completion(tool_call_id, outcome, **kwargs):
        if "claim_projection" in outcome.details:
            raise RuntimeError("simulated completion cut")
        return real_complete(tool_call_id, outcome, **kwargs)

    monkeypatch.setattr(projector, "complete_runtime_call", fail_claim_completion)
    outcome = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "Audit 已写但 ToolOutcome completion 失败。",
            "requested_classification": "confirmed",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-source-orphan-cut"],
        },
        "call-claim-orphan-cut",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcome.side_effects.writes_case_db is True
    assert outcome.side_effects.writes_files is True
    assert outcome.side_effects.writes_audit is True
    aggregate = store.get_run(CASE_ID, run.run_id)
    claim_call = next(item for item in aggregate.tool_calls if item.tool_name == "claim_propose")
    assert claim_call.status is ToolCallStatus.OUTCOME_UNKNOWN
    durable = store.get_runtime_outcome(CASE_ID, claim_call.tool_call_id)
    assert durable is not None
    assert "claim_projection" not in durable.details
    assert verified_claim_projection_from_durable_store(
        runtime,
        store,
        case_id=CASE_ID,
        run_id=run.run_id,
        tool_call_id=claim_call.tool_call_id,
    ) is None
    with create_session(case.case_dir_abs / "case.db") as session:
        claim_audits = list(
            session.exec(
                select(AuditEventRecord).where(
                    AuditEventRecord.action_type == "agent.claim.proposed"
                )
            ).all()
        )
    assert len(claim_audits) == 1
