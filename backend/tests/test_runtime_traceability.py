from __future__ import annotations

import json

from app.core.paths import RuntimePaths
from app.services import runtime_traceability


def _trace(evidence_id: str) -> dict[str, object]:
    return {
        "evidence": {
            "evidence_id": evidence_id,
            "source_type": "generic_log",
            "stored_abs_path": rf"C:\must-not-leak\{evidence_id}.txt",
            "stored_rel_path": f"cases/CASE-TRACE/evidence/raw/{evidence_id}.txt",
            "sha256": "a" * 64,
            "size": 128,
            "parser_status": "parsed",
            "created_at": "2026-07-27T00:00:00+00:00",
            "notes": {"raw": "must-not-leak"},
            "related_task_id": "TASK-1",
            "related_command_id": "CMD-1",
        },
        "related_edges": [
            {
                "edge_id": "EDGE-2",
                "source_node_id": "NODE-A",
                "target_node_id": "NODE-B",
                "edge_type": "observed",
                "evidence_id": evidence_id,
            },
            {
                "edge_id": "EDGE-1",
                "source_node_id": "NODE-B",
                "target_node_id": "NODE-C",
                "edge_type": "related",
                "evidence_id": "",
            },
        ],
        "related_nodes": [
            {
                "node_id": "NODE-B",
                "node_type": "HostNode",
                "label": r"C:\must-not-leak\host.txt",
                "status": "active",
                "properties": {"raw": "must-not-leak"},
            },
            {
                "node_id": "NODE-A",
                "node_type": "IOCNode",
                "label": "203.0.113.23",
                "status": "active",
                "properties": {"evidence_ids": [evidence_id]},
            },
        ],
        "related_commands": [
            {
                "command_id": "CMD-1",
                "task_id": "TASK-1",
                "shell_type": "powershell",
                "command_text": "Get-Content secret.txt",
                "cwd_abs": r"C:\must-not-leak",
                "stdout_abs_path": r"C:\must-not-leak\stdout.txt",
                "stdout_rel_path": "cases/CASE-TRACE/evidence/commands/CMD-1.stdout.txt",
                "output_sha256": "b" * 64,
                "exit_code": 0,
                "started_at": "2026-07-27T00:01:00+00:00",
                "finished_at": "2026-07-27T00:01:01+00:00",
                "evidence_id": evidence_id,
                "prompt_context_id": "must-not-leak",
            }
        ],
        "related_tasks": [
            {
                "task_id": "TASK-1",
                "title": "must-not-leak",
                "status": "completed",
                "priority": 10,
                "blocker_reason": "must-not-leak",
                "related_evidence_id": evidence_id,
                "source": "must-not-leak",
                "source_ref": "must-not-leak",
            }
        ],
        "audit_events": [
            {
                "audit_id": "AUD-2",
                "action_type": "analysis.completed",
                "target": "must-not-leak",
                "created_at": "2026-07-27T00:02:00+00:00",
                "details": {"raw": "must-not-leak"},
            },
            {
                "audit_id": "AUD-1",
                "action_type": "evidence.imported",
                "target": evidence_id,
                "created_at": "2026-07-27T00:00:00+00:00",
                "details": {"evidence_id": evidence_id, "raw": "must-not-leak"},
            },
        ],
        "confirmed_facts": [{"title": "must-not-leak"}],
        "hypotheses": [{"title": "must-not-leak"}],
        "deterministic_explanation": "must-not-leak",
    }


def test_read_evidence_traceability_projects_deterministic_bounded_safe_links(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        runtime_traceability,
        "build_evidence_traceability",
        lambda _runtime, _case_id, evidence_id: _trace(evidence_id),
    )

    result = runtime_traceability.read_evidence_traceability(
        RuntimePaths.from_home(tmp_path),
        "CASE-TRACE",
        evidence_ids=["EV-B", "EV-A"],
        limit_per_relation=1,
    )

    assert result["requested_evidence_ids"] == ["EV-A", "EV-B"]
    assert result["returned_evidence_ids"] == ["EV-A", "EV-B"]
    assert result["anchor_count"] == 2
    anchor = result["anchors"][0]
    assert anchor["evidence"]["evidence_id"] == "EV-A"
    assert [item["edge_id"] for item in anchor["graph_edges"]] == ["EDGE-1"]
    assert [item["node_id"] for item in anchor["graph_nodes"]] == ["NODE-A"]
    assert [item["command_id"] for item in anchor["commands"]] == ["CMD-1"]
    assert [item["task_id"] for item in anchor["tasks"]] == ["TASK-1"]
    assert [item["audit_id"] for item in anchor["audit_events"]] == ["AUD-1"]
    assert anchor["relation_counts"]["graph_edges"] == {
        "total": 2,
        "returned": 1,
        "truncated": True,
    }
    assert anchor["linkage_observed"] is True
    assert anchor["coverage"]["absence_not_proven"] is True
    serialized = json.dumps(result, ensure_ascii=False)
    assert "C:\\\\must-not-leak" not in serialized
    assert "stored_abs_path" not in serialized
    assert "command_text" not in serialized
    assert "prompt_context_id" not in serialized
    assert "stdout_abs_path" not in serialized
    assert '"details"' not in serialized
    assert '"properties"' not in serialized
    assert "confirmed_facts" not in serialized
    assert "hypotheses" not in serialized
    assert "must-not-leak" not in serialized


def test_read_evidence_traceability_zero_linkage_is_scope_bounded(
    tmp_path,
    monkeypatch,
):
    trace = _trace("EV-A")
    for key in (
        "related_edges",
        "related_nodes",
        "related_commands",
        "related_tasks",
        "audit_events",
    ):
        trace[key] = []
    monkeypatch.setattr(
        runtime_traceability,
        "build_evidence_traceability",
        lambda *_args, **_kwargs: trace,
    )

    result = runtime_traceability.read_evidence_traceability(
        RuntimePaths.from_home(tmp_path),
        "CASE-TRACE",
        evidence_ids=["EV-A"],
        limit_per_relation=10,
    )

    anchor = result["anchors"][0]
    assert anchor["linkage_observed"] is False
    assert anchor["coverage"]["negative_observation"] is True
    assert anchor["coverage"]["absence_not_proven"] is True
    assert anchor["coverage"]["current_store_scope_only"] is True
    assert result["coverage"]["all_requested_evidence_returned"] is True
    assert result["confirmed_fact"] is False
