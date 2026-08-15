from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from sqlmodel import select

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER, TurnStarted
from app.core.paths import RuntimePaths
from app.db.models import (
    AgentToolCallRecord,
    AuditEventRecord,
    GraphEdgeRecord,
    GraphNodeRecord,
)
from app.db.session import create_session
from app.domain.investigation_claims import ClaimProjection
from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus
from app.services.agent_mcp_sessions import AgentMcpSessionRegistry, AgentMcpSessionState
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.investigation_tools import InvestigationToolRegistry
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.runtime_graph import _edge_id
from app.services.runtime_graph_reconciliation import (
    RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT,
    RuntimeGraphReconciliationError,
    reconcile_case_advisory_hypothesis_graph,
    reconcile_case_runtime_graph,
)


CASE_ID = "CASE-20260723-RUNTIME-GRAPH"
RUNTIME_ID = "runtime-graph-test"
THREAD_ID = "thread-runtime-graph"
TURN_ID = "turn-runtime-graph"


def _setup(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    case = create_case_workspace(runtime, CASE_ID, "Runtime Graph", "TraceUSB Lab")
    store = SQLiteRuntimeProjectionStore(runtime)
    run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Commit Evidence-backed hypothesis")
    )
    lease = store.acquire_runtime_owner(
        CASE_ID,
        run.run_id,
        str(uuid4()),
        owner_observed_pid=4242,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Commit Evidence-backed hypothesis",
    )
    projector.project(
        TurnStarted(thread_id=THREAD_ID, turn_id=TURN_ID, status="inProgress")
    )
    sessions = AgentMcpSessionRegistry()
    grant = sessions.issue(
        case_id=CASE_ID,
        run_id=run.run_id,
        runtime_instance_id=RUNTIME_ID,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )
    return runtime, case, store, run, bridge, grant


def _call(bridge, grant, tool_name: str, arguments: dict, call_id: str):
    return bridge.call_tool(
        grant.capability,
        runtime_instance_id=RUNTIME_ID,
        tool_name=tool_name,
        arguments=arguments,
        runtime_metadata={
            "threadId": THREAD_ID,
            "x-codex-turn-metadata": {
                "thread_id": THREAD_ID,
                "turn_id": TURN_ID,
                "model": "runtime-graph-test",
            },
            "traceusb/runtimeCallId": call_id,
        },
    )


def _hypothesis_chain(tmp_path: Path, runtime, bridge, grant):
    source = tmp_path / "graph-hypothesis.log"
    source.write_text("TRACEUSB_GRAPH_HYPOTHESIS_MARKER\n", encoding="utf-8")
    evidence = import_file_as_evidence(
        runtime,
        CASE_ID,
        source,
        "generic_log",
        1,
    )
    searched = _call(
        bridge,
        grant,
        "evidence_search",
        {"query": "TRACEUSB_GRAPH_HYPOTHESIS_MARKER"},
        "call-graph-evidence-search",
    )
    assert searched.evidence_refs == [evidence.evidence_id]
    claimed = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "该 Evidence 可能表示待进一步核查的异常活动。",
            "requested_classification": "hypothesis",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-graph-evidence-search"],
        },
        "call-graph-hypothesis-claim",
    )
    projection = ClaimProjection.model_validate(
        claimed.details["claim_projection"]
    )
    assert projection.valid_evidence_ids == [evidence.evidence_id]
    return evidence, projection


def test_runtime_graph_commits_current_run_evidence_backed_hypothesis(tmp_path: Path):
    runtime, case, store, run, bridge, grant = _setup(tmp_path)
    evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)

    committed = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-hypothesis-commit",
    )

    assert committed.status is ToolCallStatus.COMPLETED
    assert committed.evidence_refs == [evidence.evidence_id]
    assert committed.details["confirmed_fact"] is False
    assert committed.details["advisory"] is True
    assert committed.details["workflow_state_not_confirmed_fact"] is True
    assert len(committed.audit_refs) == 2
    with create_session(case.case_dir_abs / "case.db") as session:
        node = session.get(GraphNodeRecord, committed.details["node_id"])
        edges = session.exec(
            select(GraphEdgeRecord).where(
                GraphEdgeRecord.target_node_id == committed.details["node_id"]
            )
        ).all()
        audit = session.get(AuditEventRecord, committed.details["audit_id"])
    assert node is not None
    assert node.node_type == "HypothesisNode"
    assert node.status == "unverified"
    assert len(edges) == 1
    assert edges[0].evidence_id == evidence.evidence_id
    assert audit is not None
    assert audit.action_type == "agent.hypothesis.graph_committed"
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert [item.tool_name for item in aggregate.tool_calls] == [
        "evidence_search",
        "claim_propose",
        "graph_hypothesis_commit",
    ]


def test_runtime_graph_revalidates_evidence_at_commit_time(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered\n",
        encoding="utf-8",
    )

    rejected = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-tampered-rejected",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "graph_claim_authority_invalid"


def test_runtime_graph_rejects_duplicate_commit_from_new_tool_call(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    first = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-first-commit",
    )
    duplicate = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-duplicate-commit",
    )

    assert first.status is ToolCallStatus.COMPLETED
    assert duplicate.status is ToolCallStatus.FAILED
    assert duplicate.error_code == "graph_hypothesis_already_committed"


def test_runtime_graph_mirror_failure_is_outcome_unknown(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_graph

    runtime, _case, store, run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated Graph Audit mirror failure")

    monkeypatch.setattr(runtime_graph, "mirror_existing_audit_event", fail_mirror)
    outcome = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-mirror-failure",
    )

    assert outcome.status is ToolCallStatus.OUTCOME_UNKNOWN
    assert outcome.error_code == "tool_outcome_unknown"
    assert bridge.sessions.snapshot(grant.session_id).state is AgentMcpSessionState.REVOKED
    aggregate = store.get_run(CASE_ID, run.run_id)
    assert aggregate.tool_calls[-1].status is ToolCallStatus.OUTCOME_UNKNOWN


def test_runtime_graph_completed_tool_call_replays_exactly_once(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    arguments = {"claim_id": projection.claim_id}

    first = _call(
        bridge, grant, "graph_hypothesis_commit", arguments, "call-graph-exact-replay"
    )
    replay = _call(
        bridge, grant, "graph_hypothesis_commit", arguments, "call-graph-exact-replay"
    )

    assert first == replay


def test_runtime_graph_rejects_hypothesis_without_evidence(tmp_path: Path):
    _runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    _call(bridge, grant, "case_status_read", {}, "call-graph-empty-source")
    claimed = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "无 Evidence 的假设不得写入 Graph。",
            "requested_classification": "hypothesis",
            "evidence_ids": [],
            "source_tool_call_ids": ["call-graph-empty-source"],
        },
        "call-graph-empty-claim",
    )
    projection = ClaimProjection.model_validate(claimed.details["claim_projection"])

    rejected = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-empty-rejected",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "graph_claim_authority_invalid"


def test_runtime_graph_rejects_non_hypothesis_or_rejected_claims(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, _hypothesis = _hypothesis_chain(tmp_path, runtime, bridge, grant)

    for index, classification in enumerate(("confirmed", "advisory"), start=1):
        claimed = _call(
            bridge,
            grant,
            "claim_propose",
            {
                "text": f"{classification} Claim 不属于 hypothesis Graph commit。",
                "requested_classification": classification,
                "evidence_ids": [evidence.evidence_id],
                "source_tool_call_ids": ["call-graph-evidence-search"],
            },
            f"call-graph-{classification}-claim-{index}",
        )
        projection = ClaimProjection.model_validate(
            claimed.details["claim_projection"]
        )
        rejected = _call(
            bridge,
            grant,
            "graph_hypothesis_commit",
            {"claim_id": projection.claim_id},
            f"call-graph-{classification}-rejected-{index}",
        )
        assert rejected.status is ToolCallStatus.FAILED
        assert rejected.error_code == "graph_claim_authority_invalid"

    rejected_claim = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "伪造 Evidence 的 Claim 必须被 Claim Gate 拒绝。",
            "requested_classification": "hypothesis",
            "evidence_ids": ["EV-DOES-NOT-EXIST"],
            "source_tool_call_ids": ["call-graph-evidence-search"],
        },
        "call-graph-rejected-claim",
    )
    rejected_projection = ClaimProjection.model_validate(
        rejected_claim.details["claim_projection"]
    )
    assert rejected_projection.decision.value == "rejected"
    graph_rejected = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": rejected_projection.claim_id},
        "call-graph-rejected-claim-commit",
    )
    assert graph_rejected.status is ToolCallStatus.FAILED
    assert graph_rejected.error_code == "graph_claim_authority_invalid"


def test_runtime_graph_rejects_claim_from_historical_run(tmp_path: Path):
    runtime, _case, store, _run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    first = store.get_run(CASE_ID, _run.run_id).run
    store.interrupt_runtime_run(
        CASE_ID,
        first.run_id,
        first.owner_instance_id,
        first.owner_generation,
        error_code="test_run_complete",
        error_detail="Release first Run owner for historical authority test.",
    )
    second_run = store.create_runtime_run(
        CreateRuntimeRun(case_id=CASE_ID, goal="Second Run must not adopt old Claim")
    )
    lease = store.acquire_runtime_owner(
        CASE_ID,
        second_run.run_id,
        str(uuid4()),
        owner_observed_pid=4343,
    )
    tools = InvestigationToolRegistry(runtime)
    projector = RuntimeEventProjector(
        runtime,
        store,
        tools,
        case_id=CASE_ID,
        run_id=second_run.run_id,
        owner_instance_id=lease.owner_instance_id,
        owner_generation=lease.owner_generation,
        user_message="Reject historical Claim",
    )
    second_thread = f"{THREAD_ID}-second"
    second_turn = f"{TURN_ID}-second"
    second_runtime = f"{RUNTIME_ID}-second"
    projector.project(
        TurnStarted(thread_id=second_thread, turn_id=second_turn, status="inProgress")
    )
    sessions = AgentMcpSessionRegistry()
    second_grant = sessions.issue(
        case_id=CASE_ID,
        run_id=second_run.run_id,
        runtime_instance_id=second_runtime,
        allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
        ttl_seconds=300,
    )
    second_bridge = AgentMcpToolBridge(
        runtime,
        sessions,
        tool_registry=tools,
        runtime_projector=projector,
    )

    rejected = second_bridge.call_tool(
        second_grant.capability,
        runtime_instance_id=second_runtime,
        tool_name="graph_hypothesis_commit",
        arguments={"claim_id": projection.claim_id},
        runtime_metadata={
            "threadId": second_thread,
            "x-codex-turn-metadata": {
                "thread_id": second_thread,
                "turn_id": second_turn,
                "model": "runtime-graph-test",
            },
            "traceusb/runtimeCallId": "call-graph-historical-rejected",
        },
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "graph_claim_not_from_current_run"


def test_runtime_graph_rejects_source_tool_call_authority_tamper(tmp_path: Path):
    runtime, case, store, run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    claim_call = next(
        item
        for item in store.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "claim_propose"
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(AgentToolCallRecord, claim_call.tool_call_id)
        assert record is not None
        record.evidence_refs_json = json.dumps(["EV-TAMPERED-AUTHORITY"])
        session.add(record)
        session.commit()

    rejected = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-authority-tamper",
    )

    assert rejected.status is ToolCallStatus.FAILED
    assert rejected.error_code == "graph_claim_authority_invalid"


def test_runtime_graph_fails_closed_on_node_edge_or_audit_collision(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_graph

    for collision in ("node", "edge", "audit"):
        scoped = tmp_path / collision
        runtime, case, _store, run, bridge, grant = _setup(scoped)
        evidence, projection = _hypothesis_chain(scoped, runtime, bridge, grant)
        tool_call_id = f"call-graph-{collision}-collision"
        ids = {
            "node_id": f"AGH-COLLISION-NODE-{collision}",
            "audit_id": f"AUD-AGH-COLLISION-{collision}",
        }
        monkeypatch.setattr(runtime_graph, "_graph_ids", lambda **_kwargs: ids)
        with create_session(case.case_dir_abs / "case.db") as session:
            if collision == "node":
                session.add(
                    GraphNodeRecord(
                        node_id=ids["node_id"],
                        case_id=CASE_ID,
                        node_type="ClueNode",
                        label="collision",
                        status="active",
                        properties_json="{}",
                    )
                )
            elif collision == "edge":
                session.add(
                    GraphEdgeRecord(
                        edge_id=_edge_id(
                            projection.claim_id,
                            evidence.evidence_id,
                        ),
                        case_id=CASE_ID,
                        source_node_id="COLLISION-SOURCE",
                        target_node_id="COLLISION-TARGET",
                        edge_type="collision",
                        evidence_id=evidence.evidence_id,
                    )
                )
            else:
                session.add(
                    AuditEventRecord(
                        audit_id=ids["audit_id"],
                        case_id=CASE_ID,
                        action_type="collision",
                        target="collision",
                        details_json="{}",
                    )
                )
            session.commit()

        rejected = _call(
            bridge,
            grant,
            "graph_hypothesis_commit",
            {"claim_id": projection.claim_id},
            tool_call_id,
        )

        assert rejected.status is ToolCallStatus.FAILED
        assert rejected.error_code == "graph_state_conflict"


def test_advisory_graph_reconciliation_retains_valid_and_invalidates_tampered_evidence(
    tmp_path: Path,
):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    committed = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-reconcile",
    )

    retained = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)
    assert retained["retained_claim_ids"] == [projection.claim_id]
    assert retained["invalidated_claim_ids"] == []

    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered after Graph commit\n",
        encoding="utf-8",
    )
    invalidated = reconcile_case_advisory_hypothesis_graph(
        runtime,
        case_id=CASE_ID,
    )

    assert invalidated["retained_claim_ids"] == []
    assert invalidated["invalidated_claim_ids"] == [projection.claim_id]
    assert len(invalidated["audit_ids"]) == 1
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, committed.details["node_id"]) is None
        assert session.get(
            GraphEdgeRecord,
            committed.details["edge_ids"][0],
        ) is None
        audit = session.get(
            AuditEventRecord,
            invalidated["audit_ids"][0],
        )
    assert audit is not None
    assert audit.action_type == RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT


def test_advisory_graph_reconciliation_detects_graph_tool_authority_tamper(
    tmp_path: Path,
):
    runtime, case, store, run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    committed = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-reconcile-tool-tamper",
    )
    graph_call = next(
        item
        for item in store.get_run(CASE_ID, run.run_id).tool_calls
        if item.tool_name == "graph_hypothesis_commit"
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(AgentToolCallRecord, graph_call.tool_call_id)
        assert record is not None
        record.tool_name = "tampered_graph_tool"
        session.add(record)
        session.commit()

    result = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)

    assert result["invalidated_claim_ids"] == [projection.claim_id]
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, committed.details["node_id"]) is None


def test_advisory_graph_reconciliation_keeps_shared_evidence_node(tmp_path: Path):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, first_projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    first = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": first_projection.claim_id},
        "call-graph-shared-first",
    )
    second_claim = _call(
        bridge,
        grant,
        "claim_propose",
        {
            "text": "同一 Evidence 形成第二个独立待验证假设。",
            "requested_classification": "hypothesis",
            "evidence_ids": [evidence.evidence_id],
            "source_tool_call_ids": ["call-graph-evidence-search"],
        },
        "call-graph-shared-second-claim",
    )
    second_projection = ClaimProjection.model_validate(
        second_claim.details["claim_projection"]
    )
    second = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": second_projection.claim_id},
        "call-graph-shared-second",
    )
    first_claim_call_id = first.details["claim_tool_call_id"]
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(AgentToolCallRecord, first_claim_call_id)
        assert record is not None
        record.evidence_refs_json = json.dumps(["EV-TAMPERED-FIRST-CLAIM"])
        session.add(record)
        session.commit()

    result = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)

    assert result["invalidated_claim_ids"] == [first_projection.claim_id]
    assert result["retained_claim_ids"] == [second_projection.claim_id]
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, first.details["node_id"]) is None
        assert session.get(GraphNodeRecord, second.details["node_id"]) is not None
        remaining_edge = session.get(
            GraphEdgeRecord,
            second.details["edge_ids"][0],
        )
        assert remaining_edge is not None
        assert session.get(GraphNodeRecord, remaining_edge.source_node_id) is not None


def test_advisory_graph_reconciliation_preserves_ambiguous_external_edge(
    tmp_path: Path,
):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    committed = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-external-edge",
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        session.add(
            GraphEdgeRecord(
                edge_id="EXTERNAL-EDGE-TO-ADVISORY",
                case_id=CASE_ID,
                source_node_id="EXTERNAL-NODE",
                target_node_id=committed.details["node_id"],
                edge_type="external_relation",
            )
        )
        session.commit()
    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered with ambiguous external edge\n",
        encoding="utf-8",
    )

    with pytest.raises(
        RuntimeGraphReconciliationError,
        match="outside Runtime ownership",
    ):
        reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, committed.details["node_id"]) is not None
        assert session.get(
            GraphEdgeRecord,
            "EXTERNAL-EDGE-TO-ADVISORY",
        ) is not None


def test_advisory_graph_invalidation_mirror_failure_repairs_on_next_reconcile(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_graph_reconciliation

    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-reconcile-mirror",
    )
    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered before invalidation mirror failure\n",
        encoding="utf-8",
    )
    original = runtime_graph_reconciliation.mirror_existing_audit_event

    def fail_mirror(*_args, **_kwargs):
        raise OSError("simulated invalidation mirror failure")

    monkeypatch.setattr(
        runtime_graph_reconciliation,
        "mirror_existing_audit_event",
        fail_mirror,
    )
    with pytest.raises(OSError, match="simulated invalidation mirror failure"):
        reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)
    monkeypatch.setattr(
        runtime_graph_reconciliation,
        "mirror_existing_audit_event",
        original,
    )

    repaired = reconcile_case_advisory_hypothesis_graph(
        runtime,
        case_id=CASE_ID,
    )

    assert repaired["invalidated_claim_ids"] == []
    assert len(repaired["repaired_mirror_ids"]) == 1
    audit_id = repaired["repaired_mirror_ids"][0]
    assert (case.case_dir_abs / "audit.log").read_text(
        encoding="utf-8"
    ).count(audit_id) == 1


def test_advisory_graph_reconciliation_detects_claim_tool_authority_tamper(
    tmp_path: Path,
):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    committed = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-reconcile-claim-tamper",
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(
            AgentToolCallRecord,
            committed.details["claim_tool_call_id"],
        )
        assert record is not None
        record.evidence_refs_json = json.dumps(["EV-TAMPERED-CLAIM"])
        session.add(record)
        session.commit()

    result = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)

    assert result["invalidated_claim_ids"] == [projection.claim_id]
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, committed.details["node_id"]) is None


@pytest.mark.parametrize("mutation", ["missing", "tampered"])
def test_advisory_graph_reconciliation_invalidates_graph_audit_state(
    tmp_path: Path,
    mutation: str,
):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    committed = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        f"call-graph-reconcile-audit-{mutation}",
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        record = session.get(AuditEventRecord, committed.details["audit_id"])
        assert record is not None
        if mutation == "missing":
            session.delete(record)
        else:
            record.action_type = "tampered.graph.audit"
            session.add(record)
        session.commit()

    result = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)

    assert result["invalidated_claim_ids"] == [projection.claim_id]
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, committed.details["node_id"]) is None
        invalidation = session.get(AuditEventRecord, result["audit_ids"][0])
    assert invalidation is not None
    assert "graph_projection_state_invalid" in json.loads(
        invalidation.details_json
    )["reasons"]


@pytest.mark.parametrize("mutation", ["node", "edge"])
def test_advisory_graph_reconciliation_invalidates_projection_state_tamper_and_orphan(
    tmp_path: Path,
    mutation: str,
):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    committed = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        f"call-graph-reconcile-state-{mutation}",
    )
    with create_session(case.case_dir_abs / "case.db") as session:
        edge = session.get(GraphEdgeRecord, committed.details["edge_ids"][0])
        assert edge is not None
        evidence_node_id = edge.source_node_id
        if mutation == "node":
            node = session.get(GraphNodeRecord, committed.details["node_id"])
            assert node is not None
            node.label = "tampered advisory label"
            session.add(node)
        else:
            edge.evidence_id = "EV-TAMPERED-EDGE"
            session.add(edge)
        session.commit()

    result = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)

    assert result["invalidated_claim_ids"] == [projection.claim_id]
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, committed.details["node_id"]) is None
        assert session.get(GraphEdgeRecord, committed.details["edge_ids"][0]) is None
        assert session.get(GraphNodeRecord, evidence_node_id) is None


def test_advisory_graph_reconciliation_is_case_scoped(tmp_path: Path):
    runtime, _case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-reconcile-case-scope",
    )
    other_case_id = "CASE-20260723-RUNTIME-GRAPH-OTHER"
    other = create_case_workspace(
        runtime,
        other_case_id,
        "Other Runtime Graph",
        "TraceUSB Lab",
    )
    other_node_id = "AGH-CLAIM-CROSS-CASE-SENTINEL"
    with create_session(other.case_dir_abs / "case.db") as session:
        session.add(
            GraphNodeRecord(
                node_id=other_node_id,
                case_id=other_case_id,
                node_type="HypothesisNode",
                label="Cross-Case sentinel",
                status="unverified",
                properties_json=json.dumps(
                    {
                        "schema_version": "traceusb.runtime_graph_hypothesis.v1",
                        "claim_id": "CLM-CROSS-CASE-SENTINEL",
                    }
                ),
            )
        )
        session.commit()
    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered current Case only\n",
        encoding="utf-8",
    )

    result = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)

    assert result["invalidated_claim_ids"] == [projection.claim_id]
    with create_session(other.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, other_node_id) is not None
        invalidations = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type
                == RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT
            )
        ).all()
    assert invalidations == []


def test_advisory_graph_reconciliation_preserves_state_when_store_is_unavailable(
    tmp_path: Path,
    monkeypatch,
):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    _evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    committed = _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-reconcile-store-unavailable",
    )

    def fail_store_read(*_args, **_kwargs):
        raise OSError("synthetic Runtime Store outage")

    monkeypatch.setattr(
        SQLiteRuntimeProjectionStore,
        "get_run",
        fail_store_read,
    )

    with pytest.raises(OSError, match="Runtime Store outage"):
        reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)
    with create_session(case.case_dir_abs / "case.db") as session:
        assert session.get(GraphNodeRecord, committed.details["node_id"]) is not None


def test_advisory_graph_invalidation_exact_replay_is_idempotent(tmp_path: Path):
    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-reconcile-exact-replay",
    )
    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered before exact replay\n",
        encoding="utf-8",
    )

    first = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)
    replay = reconcile_case_advisory_hypothesis_graph(runtime, case_id=CASE_ID)

    assert first["invalidated_claim_ids"] == [projection.claim_id]
    assert replay["invalidated_claim_ids"] == []
    assert replay["audit_ids"] == []
    audit_id = first["audit_ids"][0]
    with create_session(case.case_dir_abs / "case.db") as session:
        records = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.audit_id == audit_id
            )
        ).all()
    assert len(records) == 1
    assert (case.case_dir_abs / "audit.log").read_text(
        encoding="utf-8"
    ).count(audit_id) == 1


def test_advisory_graph_invalidation_converges_under_concurrent_reconciliation(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_graph_reconciliation

    runtime, case, _store, _run, bridge, grant = _setup(tmp_path)
    evidence, projection = _hypothesis_chain(tmp_path, runtime, bridge, grant)
    _call(
        bridge,
        grant,
        "graph_hypothesis_commit",
        {"claim_id": projection.claim_id},
        "call-graph-reconcile-concurrent",
    )
    (runtime.traceusb_home / evidence.stored_rel_path).write_text(
        "tampered before concurrent reconciliation\n",
        encoding="utf-8",
    )
    original = runtime_graph_reconciliation._advisory_nodes
    rendezvous = Barrier(2)

    def synchronized_candidates(*args, **kwargs):
        result = original(*args, **kwargs)
        rendezvous.wait(timeout=10)
        return result

    monkeypatch.setattr(
        runtime_graph_reconciliation,
        "_advisory_nodes",
        synchronized_candidates,
    )
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda _index: reconcile_case_advisory_hypothesis_graph(
                    runtime,
                    case_id=CASE_ID,
                ),
                range(2),
            )
        )

    assert sum(len(item["invalidated_claim_ids"]) for item in results) == 1
    with create_session(case.case_dir_abs / "case.db") as session:
        audits = session.exec(
            select(AuditEventRecord).where(
                AuditEventRecord.action_type
                == RUNTIME_GRAPH_HYPOTHESIS_INVALIDATED_AUDIT
            )
        ).all()
    assert len(audits) == 1
    assert (case.case_dir_abs / "audit.log").read_text(
        encoding="utf-8"
    ).count(audits[0].audit_id) == 1


def test_runtime_graph_reconciliation_orders_confirmed_before_advisory(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_graph_reconciliation

    runtime = RuntimePaths.from_home(tmp_path)
    calls: list[str] = []

    def confirmed(*_args, **_kwargs):
        calls.append("confirmed")
        return {"active_claim_ids": []}

    def advisory(*_args, **_kwargs):
        calls.append("advisory")
        return {"retained_claim_ids": []}

    monkeypatch.setattr(
        runtime_graph_reconciliation,
        "reconcile_case_verified_claim_graph",
        confirmed,
    )
    monkeypatch.setattr(
        runtime_graph_reconciliation,
        "reconcile_case_advisory_hypothesis_graph",
        advisory,
    )

    result = reconcile_case_runtime_graph(runtime, case_id=CASE_ID)

    assert calls == ["confirmed", "advisory"]
    assert result["confirmed"] == {"active_claim_ids": []}
    assert result["advisory"] == {"retained_claim_ids": []}


def test_runtime_graph_reconciliation_fails_fast_before_advisory(
    tmp_path: Path,
    monkeypatch,
):
    from app.services import runtime_graph_reconciliation

    runtime = RuntimePaths.from_home(tmp_path)
    advisory_called = False

    def fail_confirmed(*_args, **_kwargs):
        raise RuntimeError("synthetic confirmed reconciliation failure")

    def advisory(*_args, **_kwargs):
        nonlocal advisory_called
        advisory_called = True
        return {}

    monkeypatch.setattr(
        runtime_graph_reconciliation,
        "reconcile_case_verified_claim_graph",
        fail_confirmed,
    )
    monkeypatch.setattr(
        runtime_graph_reconciliation,
        "reconcile_case_advisory_hypothesis_graph",
        advisory,
    )

    with pytest.raises(RuntimeError, match="confirmed reconciliation failure"):
        reconcile_case_runtime_graph(runtime, case_id=CASE_ID)
    assert advisory_called is False
