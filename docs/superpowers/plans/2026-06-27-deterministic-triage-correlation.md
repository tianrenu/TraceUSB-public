# Deterministic Triage Correlation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic Windows triage correlation that links existing Windows network/process evidence to known IOC and NAT downstream host graph context with Evidence ID-backed Graph edges.

**Architecture:** Add a focused backend service `triage_correlation.py` that reads the current case database, normalizes Windows connection/process observations from CSV evidence and Quick Triage JSON stdout, computes deterministic matches, and writes idempotent Graph nodes/edges only when `commit=true`. Expose the service through an explicit FastAPI endpoint and add minimal Case Graph UI controls for preview and commit. Keep the slice deterministic: no LLM calls, no command restrictions, no default redaction, no new database tables.

**Tech Stack:** Python, FastAPI, SQLModel/SQLite, pytest, React, Vite, TypeScript, Ant Design, existing React Flow graph UI, portable smoke script.

---

## Repository State

`D:\Projects\TraceUSB` is not a Git repository. Replace commit steps with checkpoints:

```powershell
git rev-parse --is-inside-work-tree
```

Expected in current workspace:

```text
fatal: not a git repository (or any of the parent directories): .git
```

Do not initialize Git as part of this plan. Do not delete generated `dist`, `build`, `.pytest_cache`, `__pycache__`, or `frontend/node_modules` folders unless a later user request explicitly asks for cleanup.

## Files

Create:

- `backend/app/services/triage_correlation.py`: parser, correlation, graph commit, audit write service.
- `backend/app/api/triage_correlation.py`: `POST /api/cases/{case_id}/triage-correlation`.
- `backend/tests/test_triage_correlation.py`: parser/service/API tests.

Modify:

- `backend/app/main.py`: include the new router.
- `frontend/src/api/client.ts`: add request/response types and `runTriageCorrelation`.
- `frontend/src/pages/CaseGraph.tsx`: add preview/commit controls and summary display.
- `frontend/src/pages/__tests__/ui-state.test.mjs`: add source-level UI/API contract tests.
- `scripts/smoke_portable.py`: call correlation commit and verify idempotent graph edge.
- `docs/design/02_SYSTEM_ARCHITECTURE.md`: sync P0 workspace wording.
- `docs/design/10_UI_WORKFLOW.md`: add minimal Case Graph correlation action.
- `docs/design/14_ACCEPTANCE_CRITERIA.md`: sync launcher/settings acceptance wording.
- `docs/design/16_CONFIRMED_DECISIONS.md`: clarify external workspace selection is post-P0.
- `docs/design/20_P0_FASTAPI_ENDPOINTS.md`: document triage correlation endpoint.

Test commands:

```powershell
Push-Location backend
python -m pytest tests/test_triage_correlation.py -q
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260627-CORR-SMOKE
```

Portable smoke requires a fresh portable build if source changes are not already copied into `dist\TraceUSB-portable`:

```powershell
scripts\build_portable.ps1 -Clean -CreateVenvRuntime
```

---

### Task 1: Backend Parser And Preview Tests

**Files:**
- Create: `backend/tests/test_triage_correlation.py`
- Create: `backend/app/services/triage_correlation.py`

- [ ] **Step 1: Write failing parser and preview tests**

Create `backend/tests/test_triage_correlation.py` with this initial content:

```python
import json
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.scenarios import load_builtin_scenario
from app.services.triage_correlation import (
    correlate_triage,
    parse_process_json,
    parse_tcp_connection_json,
    parse_windows_netstat_csv_rows,
    parse_windows_process_csv_rows,
)


SCENARIO_DIR = Path(__file__).resolve().parents[2] / "samples" / "scenarios" / "multi-hop-trace-001"


def test_parse_windows_netstat_csv_rows_extracts_connection():
    rows = [
        {
            "collected_at": "2026-06-24 02:21:20",
            "timezone": "+08:00",
            "hostname": "WIN-FIN-023",
            "local_address": "192.168.50.23",
            "local_port": "53544",
            "foreign_address": "203.0.113.23",
            "foreign_port": "443",
            "state": "ESTABLISHED",
            "pid": "4104",
            "process_name": "svhost.exe",
        }
    ]

    parsed = parse_windows_netstat_csv_rows(rows, "EV-20260624-0007")

    assert len(parsed) == 1
    assert parsed[0].hostname == "WIN-FIN-023"
    assert parsed[0].local_address == "192.168.50.23"
    assert parsed[0].remote_address == "203.0.113.23"
    assert parsed[0].remote_port == "443"
    assert parsed[0].pid == "4104"
    assert parsed[0].process_name == "svhost.exe"
    assert parsed[0].evidence_id == "EV-20260624-0007"


def test_parse_windows_process_csv_rows_extracts_process():
    rows = [
        {
            "hostname": "WIN-FIN-023",
            "pid": "4104",
            "ppid": "1988",
            "process_name": "svhost.exe",
            "process_path": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe",
            "user": r"WIN-FIN-023\finance01",
            "command_line": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --silent",
            "signature_status": "unsigned",
            "sha256": "7f4d5f4d0b8a5bb4a7d11d6ad8e70f9a0a4bd3c924e8269f4dbd573aa0ef0101",
        }
    ]

    parsed = parse_windows_process_csv_rows(rows, "EV-20260624-0008")

    assert len(parsed) == 1
    assert parsed[0].hostname == "WIN-FIN-023"
    assert parsed[0].pid == "4104"
    assert parsed[0].ppid == "1988"
    assert parsed[0].process_name == "svhost.exe"
    assert parsed[0].signature_status == "unsigned"
    assert parsed[0].evidence_id == "EV-20260624-0008"


def test_parse_tcp_connection_json_accepts_object_and_array():
    payload = json.dumps(
        {
            "LocalAddress": "192.168.50.23",
            "LocalPort": 53544,
            "RemoteAddress": "203.0.113.23",
            "RemotePort": 443,
            "State": "Established",
            "OwningProcess": 4104,
        }
    )

    parsed = parse_tcp_connection_json(payload, "EV-QT-TCP")

    assert len(parsed) == 1
    assert parsed[0].local_port == "53544"
    assert parsed[0].remote_address == "203.0.113.23"
    assert parsed[0].pid == "4104"
    assert parsed[0].source == "quick_triage_tcp_connections"


def test_parse_process_json_accepts_quick_triage_process_output():
    payload = json.dumps(
        [
            {
                "ProcessId": 4104,
                "ParentProcessId": 1988,
                "Name": "svhost.exe",
                "ExecutablePath": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe",
                "CommandLine": r"C:\Users\finance01\AppData\Roaming\svhost\svhost.exe --silent",
            }
        ]
    )

    parsed = parse_process_json(payload, "EV-QT-PROC")

    assert len(parsed) == 1
    assert parsed[0].pid == "4104"
    assert parsed[0].ppid == "1988"
    assert parsed[0].process_name == "svhost.exe"
    assert parsed[0].process_path.endswith("svhost.exe")
    assert parsed[0].source == "quick_triage_processes"


def test_builtin_scenario_preview_uses_existing_csv_evidence(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    load_builtin_scenario(runtime, "multi-hop-trace-001", SCENARIO_DIR, case_id="CASE-20260627-invalid-json")

    result = correlate_triage(runtime, "CASE-20260627-invalid-json", commit=False)

    assert result["case_id"] == "CASE-20260627-invalid-json"
    assert result["committed"] is False
    assert result["matches"]
    assert all(match["remote_ip"] == "203.0.113.23" for match in result["matches"])


def test_builtin_scenario_preview_finds_high_confidence_match_without_writes(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    load_builtin_scenario(runtime, "multi-hop-trace-001", SCENARIO_DIR, case_id="CASE-20260627-preview")
    before = correlate_triage(runtime, "CASE-20260627-preview", commit=False)
    after = correlate_triage(runtime, "CASE-20260627-preview", commit=False)

    assert before["committed"] is False
    assert before["audit_id"] is None
    assert len(before["matches"]) >= 1
    match = before["matches"][0]
    assert match["confidence"] == "high"
    assert match["remote_ip"] == "203.0.113.23"
    assert match["host_ip"] == "192.168.50.23"
    assert match["hostname"] == "WIN-FIN-023"
    assert match["process_id"] == "4104"
    assert match["process_name"] == "svhost.exe"
    assert "EV-20260627-0007" in match["supporting_evidence_ids"]
    assert "EV-20260627-0008" in match["supporting_evidence_ids"]
    assert before == after
```

- [ ] **Step 2: Run parser tests to verify failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_triage_correlation.py -q
Pop-Location
```

Expected: fail with `ModuleNotFoundError: No module named 'app.services.triage_correlation'`.

- [ ] **Step 3: Add parser dataclasses and normalization functions**

Create `backend/app/services/triage_correlation.py` with this first implementation:

```python
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord, CommandRecord, EvidenceRecord, GraphEdgeRecord, GraphNodeRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.case_graph import upsert_graph_records
from app.services.cases import safe_case_dir, validate_case_id
from app.services.importers import load_csv_rows
from app.services.ioc import extract_ipv4s


class TriageCorrelationNotFound(FileNotFoundError):
    """Raised when a case workspace or database cannot be read for triage correlation."""


@dataclass(frozen=True)
class ConnectionObservation:
    host_ip: str
    hostname: str
    local_address: str
    local_port: str
    remote_address: str
    remote_port: str
    state: str
    pid: str
    process_name: str
    evidence_id: str
    source: str


@dataclass(frozen=True)
class ProcessObservation:
    hostname: str
    pid: str
    ppid: str
    process_name: str
    process_path: str
    user: str
    command_line: str
    signature_status: str
    sha256: str
    evidence_id: str
    source: str


def parse_windows_netstat_csv_rows(rows: list[dict[str, str]], evidence_id: str) -> list[ConnectionObservation]:
    observations: list[ConnectionObservation] = []
    for row in rows:
        remote_address = _first_text(row, "foreign_address", "remote_address", "RemoteAddress")
        pid = _first_text(row, "pid", "OwningProcess", "owning_process")
        if not remote_address or not pid:
            continue
        observations.append(
            ConnectionObservation(
                host_ip=_first_text(row, "host_ip", "local_address"),
                hostname=_first_text(row, "hostname", "host"),
                local_address=_first_text(row, "local_address", "LocalAddress"),
                local_port=_first_text(row, "local_port", "LocalPort"),
                remote_address=remote_address,
                remote_port=_first_text(row, "foreign_port", "remote_port", "RemotePort"),
                state=_first_text(row, "state", "State"),
                pid=pid,
                process_name=_first_text(row, "process_name", "process"),
                evidence_id=evidence_id,
                source="windows_netstat",
            )
        )
    return observations


def parse_windows_process_csv_rows(rows: list[dict[str, str]], evidence_id: str) -> list[ProcessObservation]:
    observations: list[ProcessObservation] = []
    for row in rows:
        pid = _first_text(row, "pid", "ProcessId", "process_id")
        process_name = _first_text(row, "process_name", "Name", "name")
        if not pid or not process_name:
            continue
        observations.append(
            ProcessObservation(
                hostname=_first_text(row, "hostname", "host"),
                pid=pid,
                ppid=_first_text(row, "ppid", "ParentProcessId", "parent_process_id"),
                process_name=process_name,
                process_path=_first_text(row, "process_path", "ExecutablePath", "executable_path"),
                user=_first_text(row, "user", "User"),
                command_line=_first_text(row, "command_line", "CommandLine", "command"),
                signature_status=_first_text(row, "signature_status", "signature"),
                sha256=_first_text(row, "sha256", "hash"),
                evidence_id=evidence_id,
                source="windows_processes",
            )
        )
    return observations


def parse_tcp_connection_json(text: str, evidence_id: str) -> list[ConnectionObservation]:
    observations: list[ConnectionObservation] = []
    for item in _json_items(text):
        remote_address = _first_text(item, "RemoteAddress", "remote_address")
        pid = _first_text(item, "OwningProcess", "owning_process", "pid")
        if not remote_address or not pid:
            continue
        observations.append(
            ConnectionObservation(
                host_ip=_first_text(item, "LocalAddress", "local_address"),
                hostname="",
                local_address=_first_text(item, "LocalAddress", "local_address"),
                local_port=_first_text(item, "LocalPort", "local_port"),
                remote_address=remote_address,
                remote_port=_first_text(item, "RemotePort", "remote_port"),
                state=_first_text(item, "State", "state"),
                pid=pid,
                process_name="",
                evidence_id=evidence_id,
                source="quick_triage_tcp_connections",
            )
        )
    return observations


def parse_process_json(text: str, evidence_id: str) -> list[ProcessObservation]:
    observations: list[ProcessObservation] = []
    for item in _json_items(text):
        pid = _first_text(item, "ProcessId", "process_id", "pid")
        process_name = _first_text(item, "Name", "name", "process_name")
        if not pid or not process_name:
            continue
        observations.append(
            ProcessObservation(
                hostname="",
                pid=pid,
                ppid=_first_text(item, "ParentProcessId", "parent_process_id", "ppid"),
                process_name=process_name,
                process_path=_first_text(item, "ExecutablePath", "executable_path", "process_path"),
                user="",
                command_line=_first_text(item, "CommandLine", "command_line", "command"),
                signature_status="",
                sha256="",
                evidence_id=evidence_id,
                source="quick_triage_processes",
            )
        )
    return observations


def correlate_triage(runtime: RuntimePaths, case_id: str, commit: bool = False) -> dict[str, Any]:
    case_dir, db_path = _require_case_db(runtime, case_id)
    context = _load_context(runtime, db_path)
    result = _build_preview(case_id, context)
    if commit:
        _commit_result(case_dir, case_id, result)
    return result


def _build_preview(case_id: str, context: dict[str, Any]) -> dict[str, Any]:
    matches: list[dict[str, Any]] = []
    blockers = list(context["blockers"])
    known_iocs = context["known_iocs"]
    process_by_pid = {process.pid: process for process in context["processes"] if process.pid}
    host_context = context["host_context"]

    for connection in context["connections"]:
        if connection.remote_address not in known_iocs:
            continue
        process = process_by_pid.get(connection.pid)
        supporting = _ordered_unique(
            [
                known_iocs[connection.remote_address].get("evidence_id", ""),
                connection.evidence_id,
                process.evidence_id if process else "",
            ]
        )
        host = _host_for_connection(connection, host_context)
        confidence = "high" if process is not None else "medium"
        matches.append(
            {
                "match_id": _match_id(connection.remote_address, connection.pid),
                "confidence": confidence,
                "host_ip": host.get("host_ip") or connection.local_address,
                "hostname": host.get("hostname") or connection.hostname or (process.hostname if process else ""),
                "remote_ip": connection.remote_address,
                "remote_port": connection.remote_port,
                "process_id": connection.pid,
                "process_name": process.process_name if process else connection.process_name,
                "process_path": process.process_path if process else "",
                "connection_evidence_id": connection.evidence_id,
                "process_evidence_id": process.evidence_id if process else "",
                "supporting_evidence_ids": supporting,
                "graph_node_ids": _preview_node_ids(connection, process, host, known_iocs[connection.remote_address]["node_id"]),
                "graph_edge_ids": _preview_edge_ids(connection, process, host),
            }
        )

    if not matches:
        blockers.append(
            {
                "type": "no_ioc_connection_match",
                "severity": "info",
                "message": "未发现 Windows connection remote address 与已知 IOC 精确匹配。",
                "evidence_refs": [],
            }
        )

    return {
        "case_id": case_id,
        "matches": matches,
        "blockers": blockers,
        "hypotheses": [
            f"{match['process_name']} may require deeper persistence review."
            for match in matches
            if match["confidence"] != "high" and match.get("process_name")
        ],
        "committed": False,
        "created_node_ids": [],
        "created_edge_ids": [],
        "audit_id": None,
    }


def _commit_result(case_dir: Path, case_id: str, result: dict[str, Any]) -> None:
    high_matches = [match for match in result["matches"] if match.get("confidence") == "high"]
    if not high_matches:
        return
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for match in high_matches:
        nodes.extend(_nodes_for_match(match))
        edges.extend(_edges_for_match(match))
    graph = upsert_graph_records(case_dir, case_id, nodes, edges)
    created_node_ids = [node["node_id"] for node in graph["nodes"]]
    created_edge_ids = [edge["edge_id"] for edge in graph["edges"]]
    audit_id = append_audit_event(
        case_dir,
        "triage_correlation.committed",
        {
            "case_id": case_id,
            "match_count": len(high_matches),
            "created_node_ids": created_node_ids,
            "created_edge_ids": created_edge_ids,
            "evidence_refs": _ordered_unique(ref for match in high_matches for ref in match["supporting_evidence_ids"]),
            "matches": [
                {
                    "remote_ip": match["remote_ip"],
                    "process_id": match["process_id"],
                    "process_name": match["process_name"],
                    "supporting_evidence_ids": match["supporting_evidence_ids"],
                }
                for match in high_matches
            ],
        },
    )
    result["committed"] = True
    result["created_node_ids"] = created_node_ids
    result["created_edge_ids"] = created_edge_ids
    result["audit_id"] = audit_id


def _load_context(runtime: RuntimePaths, db_path: Path) -> dict[str, Any]:
    blockers: list[dict[str, Any]] = []
    with create_session(db_path) as session:
        evidence_records = session.exec(select(EvidenceRecord).order_by(EvidenceRecord.evidence_id)).all()
        command_records = session.exec(select(CommandRecord).order_by(CommandRecord.command_id)).all()
        graph_nodes = session.exec(select(GraphNodeRecord).order_by(GraphNodeRecord.node_id)).all()
        graph_edges = session.exec(select(GraphEdgeRecord).order_by(GraphEdgeRecord.edge_id)).all()

    connections: list[ConnectionObservation] = []
    processes: list[ProcessObservation] = []
    known_iocs = _known_iocs(graph_nodes, evidence_records)
    host_context = _host_context(graph_nodes, graph_edges)

    for record in evidence_records:
        path = _resolve_evidence_path(runtime, record)
        if record.source_type == "windows_netstat":
            if path is None:
                blockers.append(_blocker("missing_evidence_file", f"Evidence 文件不存在: {record.evidence_id}", [record.evidence_id]))
                continue
            connections.extend(parse_windows_netstat_csv_rows(load_csv_rows(path), record.evidence_id))
        if record.source_type in {"windows_process", "windows_processes"}:
            if path is None:
                blockers.append(_blocker("missing_evidence_file", f"Evidence 文件不存在: {record.evidence_id}", [record.evidence_id]))
                continue
            processes.extend(parse_windows_process_csv_rows(load_csv_rows(path), record.evidence_id))

    for record in command_records:
        if record.generated_by != "windows_quick_triage":
            continue
        stdout_path = _resolve_command_stdout_path(runtime, record)
        if stdout_path is None:
            continue
        text = stdout_path.read_text(encoding="utf-8", errors="replace")
        if "tcp-connections" in record.command_id:
            try:
                connections.extend(parse_tcp_connection_json(text, record.evidence_id or record.command_id))
            except ValueError as exc:
                blockers.append(_blocker("json_parse_failed", str(exc), [record.evidence_id or record.command_id]))
        if "processes" in record.command_id:
            try:
                processes.extend(parse_process_json(text, record.evidence_id or record.command_id))
            except ValueError as exc:
                blockers.append(_blocker("json_parse_failed", str(exc), [record.evidence_id or record.command_id]))

    return {
        "connections": connections,
        "processes": processes,
        "known_iocs": known_iocs,
        "host_context": host_context,
        "blockers": blockers,
    }


def _require_case_db(runtime: RuntimePaths, case_id: str) -> tuple[Path, Path]:
    validate_case_id(case_id)
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise TriageCorrelationNotFound(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise TriageCorrelationNotFound(f"Case database not found: {case_id}")
    return case_dir, db_path


def _json_items(text: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON parse failed: {exc}") from exc
    if payload is None:
        return []
    if isinstance(payload, dict):
        return [payload]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def _first_text(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""
```

- [ ] **Step 4: Add the remaining helper functions to `triage_correlation.py`**

Append this code after `_first_text`:

```python
def _known_iocs(graph_nodes: list[GraphNodeRecord], evidence_records: list[EvidenceRecord]) -> dict[str, dict[str, str]]:
    known: dict[str, dict[str, str]] = {}
    for node in graph_nodes:
        if node.node_type != "ClueNode":
            continue
        for value in extract_ipv4s(node.label):
            evidence_id = _first_evidence_id_from_json(node.properties_json)
            known[value] = {"node_id": node.node_id, "evidence_id": evidence_id}
    for record in evidence_records:
        notes = _json_or_empty(record.notes)
        summary = notes.get("ioc_summary", {})
        if not isinstance(summary, dict):
            continue
        for value in summary.get("ipv4", []):
            if isinstance(value, str) and value not in known:
                known[value] = {"node_id": _ioc_node_id(value), "evidence_id": record.evidence_id}
    return known


def _host_context(graph_nodes: list[GraphNodeRecord], graph_edges: list[GraphEdgeRecord]) -> dict[str, dict[str, str]]:
    context: dict[str, dict[str, str]] = {}
    for node in graph_nodes:
        properties = _json_or_empty(node.properties_json)
        labels = extract_ipv4s(node.label)
        if labels:
            context[labels[0]] = {
                "host_ip": labels[0],
                "hostname": "",
                "node_id": node.node_id,
                "evidence_id": _first_evidence_id(properties),
            }
        ip = properties.get("ip")
        if isinstance(ip, str) and ip:
            context[ip] = {
                "host_ip": ip,
                "hostname": node.label,
                "node_id": node.node_id,
                "evidence_id": _first_evidence_id(properties),
            }
    return context


def _host_for_connection(connection: ConnectionObservation, host_context: dict[str, dict[str, str]]) -> dict[str, str]:
    if connection.local_address in host_context:
        host = dict(host_context[connection.local_address])
        if connection.hostname and not host.get("hostname"):
            host["hostname"] = connection.hostname
        return host
    return {
        "host_ip": connection.local_address,
        "hostname": connection.hostname,
        "node_id": _host_node_id(connection.local_address),
        "evidence_id": connection.evidence_id,
    }


def _preview_node_ids(connection: ConnectionObservation, process: ProcessObservation | None, host: dict[str, str], ioc_node_id: str) -> list[str]:
    values = [host.get("node_id", ""), ioc_node_id]
    if process is not None:
        values.append(_process_node_id(host.get("hostname") or host.get("host_ip") or "unknown", process.pid, process.process_name))
    return _ordered_unique(values)


def _preview_edge_ids(connection: ConnectionObservation, process: ProcessObservation | None, host: dict[str, str]) -> list[str]:
    host_key = host.get("hostname") or host.get("host_ip") or connection.local_address or "unknown"
    values = [_edge_id("EDGE-CORR-HOST-IOC", host_key, connection.remote_address)]
    if process is not None:
        values.append(_edge_id("EDGE-CORR-PROCESS-IOC", host_key, process.pid, connection.remote_address))
        values.append(_edge_id("EDGE-CORR-HOST-PROCESS", host_key, process.pid))
    return _ordered_unique(values)


def _nodes_for_match(match: dict[str, Any]) -> list[dict[str, Any]]:
    host_label = match["hostname"] or match["host_ip"]
    process_label = match["process_name"] or f"PID {match['process_id']}"
    process_node_id = _process_node_id(host_label or "unknown", match["process_id"], process_label)
    return [
        {
            "node_id": _host_node_id(host_label or match["host_ip"]),
            "node_type": "AssetNode",
            "label": host_label or match["host_ip"],
            "status": "active",
            "properties": {
                "evidence_ids": match["supporting_evidence_ids"],
                "ip": match["host_ip"],
                "role": "triage_correlated_host",
                "triage_correlation": {
                    "confidence": match["confidence"],
                    "remote_ip": match["remote_ip"],
                    "remote_port": match["remote_port"],
                    "pid": match["process_id"],
                    "source": "deterministic",
                },
            },
        },
        {
            "node_id": process_node_id,
            "node_type": "ProcessNode",
            "label": process_label,
            "status": "active",
            "properties": {
                "evidence_ids": _ordered_unique([match["process_evidence_id"], match["connection_evidence_id"]]),
                "pid": match["process_id"],
                "process_path": match["process_path"],
                "host": host_label,
                "triage_correlation": {
                    "confidence": match["confidence"],
                    "remote_ip": match["remote_ip"],
                    "remote_port": match["remote_port"],
                    "source": "deterministic",
                },
            },
        },
        {
            "node_id": _ioc_node_id(match["remote_ip"]),
            "node_type": "ClueNode",
            "label": match["remote_ip"],
            "status": "active",
            "properties": {
                "evidence_ids": match["supporting_evidence_ids"],
                "ioc_type": "ipv4",
                "source": "triage_correlation",
            },
        },
    ]


def _edges_for_match(match: dict[str, Any]) -> list[dict[str, Any]]:
    host_label = match["hostname"] or match["host_ip"]
    host_node_id = _host_node_id(host_label or match["host_ip"])
    process_node_id = _process_node_id(host_label or "unknown", match["process_id"], match["process_name"])
    ioc_node_id = _ioc_node_id(match["remote_ip"])
    return [
        {
            "edge_id": _edge_id("EDGE-CORR-HOST-IOC", host_label, match["remote_ip"]),
            "source_node_id": host_node_id,
            "target_node_id": ioc_node_id,
            "edge_type": "host_observed_connecting_to_ioc",
            "evidence_id": match["connection_evidence_id"],
        },
        {
            "edge_id": _edge_id("EDGE-CORR-PROCESS-IOC", host_label, match["process_id"], match["remote_ip"]),
            "source_node_id": process_node_id,
            "target_node_id": ioc_node_id,
            "edge_type": "process_observed_connecting_to_ioc",
            "evidence_id": match["connection_evidence_id"],
        },
        {
            "edge_id": _edge_id("EDGE-CORR-HOST-PROCESS", host_label, match["process_id"]),
            "source_node_id": host_node_id,
            "target_node_id": process_node_id,
            "edge_type": "host_runs_process",
            "evidence_id": match["process_evidence_id"],
        },
    ]


def _resolve_evidence_path(runtime: RuntimePaths, record: EvidenceRecord) -> Path | None:
    if record.stored_rel_path:
        try:
            path = runtime.abs_from_rel(record.stored_rel_path)
            if path.is_file():
                return path
        except ValueError:
            pass
    path = Path(record.stored_abs_path)
    return path if path.is_file() else None


def _resolve_command_stdout_path(runtime: RuntimePaths, record: CommandRecord) -> Path | None:
    if record.stdout_rel_path:
        try:
            path = runtime.abs_from_rel(record.stdout_rel_path)
            if path.is_file():
                return path
        except ValueError:
            pass
    path = Path(record.stdout_abs_path)
    return path if path.is_file() else None


def _blocker(blocker_type: str, message: str, evidence_refs: list[str] | None = None, severity: str = "warning") -> dict[str, Any]:
    return {
        "type": blocker_type,
        "severity": severity,
        "message": message,
        "evidence_refs": evidence_refs or [],
    }


def _json_or_empty(value: str) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _first_evidence_id_from_json(properties_json: str) -> str:
    return _first_evidence_id(_json_or_empty(properties_json))


def _first_evidence_id(properties: dict[str, Any]) -> str:
    values = properties.get("evidence_ids", [])
    if isinstance(values, list):
        for value in values:
            if isinstance(value, str) and value:
                return value
    return ""


def _match_id(remote_ip: str, pid: str) -> str:
    return _edge_id("CORR", remote_ip, pid)


def _host_node_id(value: str) -> str:
    return _edge_id("NODE-CORR-HOST", value)


def _process_node_id(host: str, pid: str, process_name: str) -> str:
    return _edge_id("NODE-CORR-PROCESS", host, pid, process_name)


def _ioc_node_id(value: str) -> str:
    return _edge_id("NODE-IOC", value)


def _edge_id(prefix: str, *parts: str) -> str:
    safe_parts = [_safe_id(part) for part in parts if part]
    return "-".join([prefix, *safe_parts])[:160]


def _safe_id(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9]+", "-", str(value).upper()).strip("-")
    return safe or "UNKNOWN"


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result
```

- [ ] **Step 5: Run parser and preview tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_triage_correlation.py -q
Pop-Location
```

Expected: parser tests and preview tests pass, or fail only on later API/commit cases not yet added.

- [ ] **Step 6: Checkpoint**

Run:

```powershell
git rev-parse --is-inside-work-tree
```

Expected: not a git repository. Record: `Skipped commit: workspace is not a git repository`.

### Task 2: Backend Commit And API

**Files:**
- Modify: `backend/tests/test_triage_correlation.py`
- Create: `backend/app/api/triage_correlation.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Add commit and API tests**

Append these tests to `backend/tests/test_triage_correlation.py`:

```python
from fastapi.testclient import TestClient
from sqlmodel import select

from app.db.models import AuditEventRecord, GraphEdgeRecord, GraphNodeRecord
from app.db.session import create_session
from app.main import app


def _edge_count(case_dir: Path) -> int:
    with create_session(case_dir / "case.db") as session:
        return len(session.exec(select(GraphEdgeRecord)).all())


def _audit_actions(case_dir: Path) -> list[str]:
    with create_session(case_dir / "case.db") as session:
        return [record.action_type for record in session.exec(select(AuditEventRecord)).all()]


def test_commit_creates_idempotent_graph_edges_and_audit(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(runtime, "multi-hop-trace-001", SCENARIO_DIR, case_id="CASE-20260627-commit")
    case_dir = Path(scenario["case"]["case_dir_abs"])
    before_count = _edge_count(case_dir)

    first = correlate_triage(runtime, "CASE-20260627-commit", commit=True)
    after_first_count = _edge_count(case_dir)
    second = correlate_triage(runtime, "CASE-20260627-commit", commit=True)
    after_second_count = _edge_count(case_dir)

    assert first["committed"] is True
    assert first["audit_id"]
    assert "EDGE-CORR-HOST-IOC-WIN-FIN-023-203-0-113-23" in first["created_edge_ids"]
    assert "EDGE-CORR-PROCESS-IOC-WIN-FIN-023-4104-203-0-113-23" in first["created_edge_ids"]
    assert after_first_count >= before_count + 2
    assert after_second_count == after_first_count
    assert second["committed"] is True
    assert "triage_correlation.committed" in _audit_actions(case_dir)


def test_no_ioc_match_does_not_write_confirmed_edges(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    scenario = load_builtin_scenario(runtime, "multi-hop-trace-001", SCENARIO_DIR, case_id="CASE-20260627-no-match")
    case_dir = Path(scenario["case"]["case_dir_abs"])
    before_count = _edge_count(case_dir)

    with create_session(case_dir / "case.db") as session:
        edges = session.exec(select(GraphEdgeRecord)).all()
        nodes = session.exec(select(GraphNodeRecord)).all()
        for edge in edges:
            session.delete(edge)
        for node in nodes:
            if node.node_type == "ClueNode":
                session.delete(node)
        session.commit()

    result = correlate_triage(runtime, "CASE-20260627-no-match", commit=True)

    assert result["committed"] is False
    assert result["matches"] == []
    assert any(blocker["type"] == "no_ioc_connection_match" for blocker in result["blockers"])
    assert _edge_count(case_dir) < before_count


def test_triage_correlation_api_preview_and_commit(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = RuntimePaths.from_home(tmp_path)
    load_builtin_scenario(runtime, "multi-hop-trace-001", SCENARIO_DIR, case_id="CASE-20260627-api")
    client = TestClient(app)

    preview = client.post("/api/cases/CASE-20260627-api/triage-correlation", json={"commit": False})
    commit = client.post("/api/cases/CASE-20260627-api/triage-correlation", json={"commit": True})

    assert preview.status_code == 200
    assert commit.status_code == 200
    assert preview.json()["committed"] is False
    assert commit.json()["committed"] is True
    assert commit.json()["audit_id"]
    assert "MiniMax_API_KEY" not in commit.text
    assert "test-minimax-key" not in commit.text


def test_triage_correlation_api_missing_case_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post("/api/cases/CASE-20260627-missing/triage-correlation", json={"commit": False})

    assert response.status_code == 404
```

- [ ] **Step 2: Run tests to verify API failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_triage_correlation.py -q
Pop-Location
```

Expected: fail because `POST /api/cases/{case_id}/triage-correlation` is not registered.

- [ ] **Step 3: Add FastAPI router**

Create `backend/app/api/triage_correlation.py`:

```python
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException

from app.api.settings import resolve_runtime_paths
from app.services.triage_correlation import TriageCorrelationNotFound, correlate_triage


router = APIRouter(prefix="/api/cases/{case_id}", tags=["triage-correlation"])


class TriageCorrelationRequest(BaseModel):
    commit: bool = False


@router.post("/triage-correlation")
def run_triage_correlation(case_id: str, request: TriageCorrelationRequest):
    try:
        return correlate_triage(resolve_runtime_paths(), case_id, commit=request.commit)
    except TriageCorrelationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 4: Register router in `backend/app/main.py`**

Modify imports:

```python
from app.api.triage_correlation import router as triage_correlation_router
```

Include the router after `nat_trace_router` and before command/AI routes:

```python
    traceusb_app.include_router(nat_trace_router)
    traceusb_app.include_router(triage_correlation_router)
    traceusb_app.include_router(commands_router)
```

- [ ] **Step 5: Run backend correlation tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_triage_correlation.py -q
Pop-Location
```

Expected: all tests in `test_triage_correlation.py` pass.

- [ ] **Step 6: Checkpoint**

Run:

```powershell
git rev-parse --is-inside-work-tree
```

Expected: not a git repository. Record: `Skipped commit: workspace is not a git repository`.

### Task 3: Frontend API And Case Graph Controls

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/CaseGraph.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add frontend source tests**

Append these tests to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes deterministic Triage Correlation contract", () => {
  const source = readSource("api/client.ts");

  assert.match(source, /export interface TriageCorrelationRequest/);
  assert.match(source, /commit:\s*boolean/);
  assert.match(source, /export interface TriageCorrelationResponse/);
  assert.match(source, /matches:\s*TriageCorrelationMatch\[\]/);
  assert.match(source, /created_edge_ids:\s*string\[\]/);
  assert.match(source, /export async function runTriageCorrelation/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/triage-correlation/);
});

test("CaseGraph exposes preview and commit controls for Triage Correlation", () => {
  const source = readPageSource("CaseGraph.tsx");

  assert.match(source, /runTriageCorrelation/);
  assert.match(source, /correlationPreview/);
  assert.match(source, /执行 Triage Correlation/);
  assert.match(source, /写入 Graph/);
  assert.match(source, /await loadCaseState\(state\.caseInfo\.case_id\)/);
});
```

- [ ] **Step 2: Run frontend UI-state tests to verify failure**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: fail because API and Case Graph controls do not exist yet.

- [ ] **Step 3: Add API types and function to `frontend/src/api/client.ts`**

Add these interfaces near existing case/graph interfaces:

```typescript
export interface TriageCorrelationRequest {
  commit: boolean;
}

export interface TriageCorrelationBlocker {
  type: string;
  severity: string;
  message: string;
  evidence_refs: string[];
}

export interface TriageCorrelationMatch {
  match_id: string;
  confidence: string;
  host_ip: string;
  hostname: string;
  remote_ip: string;
  remote_port: string;
  process_id: string;
  process_name: string;
  process_path: string;
  connection_evidence_id: string;
  process_evidence_id: string;
  supporting_evidence_ids: string[];
  graph_node_ids: string[];
  graph_edge_ids: string[];
}

export interface TriageCorrelationResponse {
  case_id: string;
  matches: TriageCorrelationMatch[];
  blockers: TriageCorrelationBlocker[];
  hypotheses: string[];
  committed: boolean;
  created_node_ids: string[];
  created_edge_ids: string[];
  audit_id?: string | null;
}
```

Add this function near `runNatTrace`:

```typescript
export async function runTriageCorrelation(
  caseId: string,
  request: TriageCorrelationRequest
): Promise<TriageCorrelationResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/triage-correlation`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request)
    }
  );
  return readJsonOrThrow<TriageCorrelationResponse>(response, "triage correlation");
}
```

- [ ] **Step 4: Add Case Graph preview/commit state**

In `frontend/src/pages/CaseGraph.tsx`, update imports:

```typescript
import { ReloadOutlined, LinkOutlined } from "@ant-design/icons";
```

Add imports from API:

```typescript
  runTriageCorrelation,
  type TriageCorrelationResponse,
```

Inside `CaseGraphResult`, add state and handlers:

```typescript
function CaseGraphResult({ state }: { state: CaseGraphState }) {
  const [correlationPreview, setCorrelationPreview] =
    useState<TriageCorrelationResponse | null>(null);
  const [correlationLoading, setCorrelationLoading] = useState(false);
  const [correlationCommitLoading, setCorrelationCommitLoading] = useState(false);

  const previewCorrelation = async () => {
    setCorrelationLoading(true);
    try {
      const result = await runTriageCorrelation(state.caseInfo.case_id, { commit: false });
      setCorrelationPreview(result);
    } finally {
      setCorrelationLoading(false);
    }
  };

  const commitCorrelation = async () => {
    setCorrelationCommitLoading(true);
    try {
      const result = await runTriageCorrelation(state.caseInfo.case_id, { commit: true });
      setCorrelationPreview(result);
      await loadCaseState(state.caseInfo.case_id);
    } finally {
      setCorrelationCommitLoading(false);
    }
  };
```

Because `loadCaseState` currently lives in the parent component, change the child signature:

```typescript
function CaseGraphResult({
  state,
  loadCaseState
}: {
  state: CaseGraphState;
  loadCaseState: (caseId: string) => Promise<void>;
}) {
```

Change the render call in the parent:

```tsx
<CaseGraphResult state={state} loadCaseState={loadCaseState} />
```

- [ ] **Step 5: Add Case Graph controls and preview summary**

Inside the `Graph View` panel heading `Space`, add:

```tsx
<Button
  size="small"
  icon={<LinkOutlined />}
  loading={correlationLoading}
  onClick={() => void previewCorrelation()}
>
  执行 Triage Correlation
</Button>
<Button
  size="small"
  type="primary"
  disabled={!correlationPreview || correlationPreview.matches.length === 0}
  loading={correlationCommitLoading}
  onClick={() => void commitCorrelation()}
>
  写入 Graph
</Button>
```

Below the Graph panel or before `Evidence Snapshot`, add:

```tsx
{correlationPreview && (
  <div className="panel">
    <div className="panel-heading">
      <Typography.Title level={5}>Triage Correlation Preview</Typography.Title>
      <Space wrap>
        <Tag color={correlationPreview.committed ? "green" : "blue"}>
          {correlationPreview.committed ? "committed" : "preview"}
        </Tag>
        <Tag>{correlationPreview.matches.length} matches</Tag>
        <Tag>{correlationPreview.blockers.length} blockers</Tag>
      </Space>
    </div>
    <List
      size="small"
      dataSource={correlationPreview.matches}
      locale={{ emptyText: "暂无 IOC connection match" }}
      renderItem={(match) => (
        <List.Item>
          <Space direction="vertical" size={4} className="full-width">
            <Space wrap>
              <Tag color={match.confidence === "high" ? "green" : "orange"}>
                {match.confidence}
              </Tag>
              <Typography.Text strong>
                {match.hostname || match.host_ip} → {match.remote_ip}:{match.remote_port}
              </Typography.Text>
              <Tag color="magenta">{match.process_name || match.process_id}</Tag>
            </Space>
            <Space wrap>
              {match.supporting_evidence_ids.map((evidenceId) => (
                <Tag color="blue" key={evidenceId}>{evidenceId}</Tag>
              ))}
            </Space>
          </Space>
        </List.Item>
      )}
    />
    {correlationPreview.blockers.length > 0 && (
      <Alert
        type="warning"
        showIcon
        message="Correlation Blockers"
        description={correlationPreview.blockers.map((item) => item.message).join("；")}
        className="workbench-alert"
      />
    )}
  </div>
)}
```

If TypeScript complains that `loadCaseState` is declared after use, move `CaseGraphResult` below `CaseGraph` as it already is and pass the function as shown.

- [ ] **Step 6: Run frontend UI-state tests**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: all UI-state tests pass.

- [ ] **Step 7: Checkpoint**

Run:

```powershell
git rev-parse --is-inside-work-tree
```

Expected: not a git repository. Record: `Skipped commit: workspace is not a git repository`.

### Task 4: Portable Smoke And Docs Sync

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/02_SYSTEM_ARCHITECTURE.md`
- Modify: `docs/design/10_UI_WORKFLOW.md`
- Modify: `docs/design/14_ACCEPTANCE_CRITERIA.md`
- Modify: `docs/design/16_CONFIRMED_DECISIONS.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`

- [ ] **Step 1: Extend smoke script after Quick Triage**

In `scripts/smoke_portable.py`, after the Quick Triage request and before the standalone `commands/run` request, add:

```python
        triage_correlation_status, _, triage_correlation_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/triage-correlation",
            {"commit": True},
        )
        triage_correlation_repeat_status, _, triage_correlation_repeat_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/triage-correlation",
            {"commit": True},
        )
```

After parsing `quick_triage`, parse the new responses:

```python
        triage_correlation = json.loads(triage_correlation_body.decode("utf-8"))
        triage_correlation_repeat = json.loads(triage_correlation_repeat_body.decode("utf-8"))
```

After `graph_read` is parsed, add:

```python
        correlation_edge_ids = {
            edge["edge_id"]
            for edge in graph_read["edges"]
            if edge["edge_type"] in {
                "host_observed_connecting_to_ioc",
                "process_observed_connecting_to_ioc",
                "host_runs_process",
            }
        }
        correlation_edges_have_evidence = all(
            edge.get("evidence_id")
            for edge in graph_read["edges"]
            if edge["edge_id"] in correlation_edge_ids
        )
```

Add check fields:

```python
            "triage_correlation_status": triage_correlation_status,
            "triage_correlation_repeat_status": triage_correlation_repeat_status,
            "triage_correlation_committed": triage_correlation["committed"],
            "triage_correlation_match_count": len(triage_correlation["matches"]),
            "triage_correlation_created_edge_count": len(triage_correlation["created_edge_ids"]),
            "triage_correlation_repeat_edge_count": len(triage_correlation_repeat["created_edge_ids"]),
            "triage_correlation_edges_read_count": len(correlation_edge_ids),
            "triage_correlation_edges_have_evidence": correlation_edges_have_evidence,
```

Add status failure checks:

```python
            or triage_correlation_status != 200
            or triage_correlation_repeat_status != 200
```

Add semantic failure checks:

```python
            or not triage_correlation["committed"]
            or len(triage_correlation["matches"]) < 1
            or len(correlation_edge_ids) < 1
            or not correlation_edges_have_evidence
```

Do not assert that the repeat response has zero returned edge IDs. The service is idempotent by deterministic upsert; the authoritative idempotency check is that the graph read contains a stable set of edge IDs and no duplicate rows.

- [ ] **Step 2: Update docs for endpoint and UI**

In `docs/design/20_P0_FASTAPI_ENDPOINTS.md`, add section after NAT Trace:

```markdown
## 3.2 Deterministic Triage Correlation

`POST /api/cases/{case_id}/triage-correlation`

基于当前案件中已导入的 Windows triage Evidence 和 Windows Quick Triage command stdout，执行确定性关联。

请求字段：

* `commit`：默认 `false`。`false` 只 preview，不写 Graph / Audit；`true` 只在 high-confidence deterministic match 时写入 Graph 和 `triage_correlation.committed` Audit。

返回：

* `matches`：命中的 host / process / IOC 关联，包含 confidence、process_id、process_name、remote_ip、Evidence ID 链和预计 Graph edge IDs。
* `blockers`：缺失 Evidence、解析失败、无 IOC match 或歧义结果。
* `hypotheses`：不能写成 confirmed Graph 的 response-level 假设。
* `committed`、`created_node_ids`、`created_edge_ids`、`audit_id`。

约束：

* 不调用 MiniMax 或其他 LLM。
* 不引入命令限制、审批、脱敏或危险操作阻断。
* `commit=false` 必须不改变 case.db。
* 只有 high-confidence deterministic match 写入 Graph；medium / ambiguous / no-match 只返回，不落 confirmed fact。
* 每条 confirmed Graph edge 必须带 Evidence ID。
* 不得返回 `MiniMax_API_KEY` 明文。
```

In `docs/design/10_UI_WORKFLOW.md`, add to Case Graph section:

```markdown
P0 Deterministic Triage Correlation 起，调查图谱页面提供 `执行 Triage Correlation` preview 与 `写入 Graph` 操作。该操作基于已落盘 Windows netstat/process Evidence 或 Quick Triage command stdout，把 host/process/IOC 的 high-confidence deterministic match 写入带 Evidence ID 的 Graph edges；不调用 LLM，不把 medium / ambiguous 结果写成 confirmed fact。
```

- [ ] **Step 3: Update docs for workspace drift**

In `docs/design/02_SYSTEM_ARCHITECTURE.md`, replace:

```markdown
P0 默认使用项目目录下的 `cases/` 作为案件工作区，同时在 UI 中预留“选择工作区目录”，便于用户切换到 U 盘或移动 SSD。
```

with:

```markdown
P0 默认并固定使用当前 `TRACEUSB_HOME/cases/` 作为案件工作区。Settings 只允许从当前 `TRACEUSB_HOME/cases/` 下的已有案件中选择并持久化 Active Case，不在 P0 运行时切换外部 cases_root。后续产品化阶段若重新引入外部工作区选择，需要单独设计路径迁移、证据链恢复和安全边界。
```

In `docs/design/14_ACCEPTANCE_CRITERIA.md`, replace final scenario 10 acceptance bullet:

```markdown
* 用户可以选择其他工作区目录
```

with:

```markdown
* 用户可以在 Settings 中选择并持久化当前 `TRACEUSB_HOME/cases/` 下的 Active Case
```

In `docs/design/16_CONFIRMED_DECISIONS.md`, replace section 13:

```markdown
P0 默认使用项目目录下的 `./cases/`。

同时预留工作区目录选择能力，用于切换到 U 盘或移动 SSD。
```

with:

```markdown
P0 默认并固定使用当前 `TRACEUSB_HOME/cases/`。

Settings 可选择并持久化当前 `TRACEUSB_HOME/cases/` 下的 Active Case。P0 不在运行时挂载外部 cases_root，也不切换 `TRACEUSB_HOME`。外部工作区选择能力保留为后续产品化议题，需要单独设计路径迁移、证据链恢复和安全边界。
```

- [ ] **Step 4: Run targeted text checks**

Run:

```powershell
rg -n "选择其他工作区目录|预留工作区目录选择|选择工作区目录" docs\design\02_SYSTEM_ARCHITECTURE.md docs\design\14_ACCEPTANCE_CRITERIA.md docs\design\16_CONFIRMED_DECISIONS.md
rg -n "triage-correlation|Triage Correlation|triage_correlation.committed" docs\design\10_UI_WORKFLOW.md docs\design\20_P0_FASTAPI_ENDPOINTS.md
```

Expected:

- First command returns no stale P0 workspace-selection wording.
- Second command returns the new endpoint/UI documentation lines.

- [ ] **Step 5: Checkpoint**

Run:

```powershell
git rev-parse --is-inside-work-tree
```

Expected: not a git repository. Record: `Skipped commit: workspace is not a git repository`.

### Task 5: Verification Pass

**Files:**
- No source edits unless verification exposes a specific defect.

- [ ] **Step 1: Run targeted backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_triage_correlation.py -q
Pop-Location
```

Expected: all triage correlation tests pass.

- [ ] **Step 2: Run full backend tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: all backend tests pass. Existing `StarletteDeprecationWarning` from FastAPI TestClient is acceptable if it is the only warning.

- [ ] **Step 3: Run frontend tests and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected:

- UI-state tests pass.
- Vite build succeeds. Existing chunk-size warning is acceptable.

- [ ] **Step 4: Rebuild portable package**

Run:

```powershell
scripts\build_portable.ps1 -Clean -CreateVenvRuntime
```

Expected:

- `dist\TraceUSB-portable\TraceUSB.exe` exists.
- `dist\TraceUSB-portable\runtime\python\Scripts\python.exe` or `runtime\python\python.exe` exists.
- `dist\TraceUSB-portable\frontend\dist\index.html` exists.
- `dist\TraceUSB-portable\config` contains `local.env.example` and no real API key file.

- [ ] **Step 5: Run portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260627-CORR-SMOKE
```

Expected output includes:

```text
triage_correlation_status=200
triage_correlation_repeat_status=200
triage_correlation_committed=True
triage_correlation_match_count=1
triage_correlation_edges_read_count=3
triage_correlation_edges_have_evidence=True
```

The exact edge count may be greater than 3 if future graph writes add more deterministic correlation edges, but it must be at least 1 and every correlation edge must have an Evidence ID.

- [ ] **Step 6: Post-smoke cleanup checks**

Run:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name
Test-Path dist\TraceUSB-portable\cases\CASE-20260627-CORR-SMOKE
Get-NetTCPConnection -LocalPort 8765 -ErrorAction SilentlyContinue
```

Expected:

- Config contains only `local.env.example` unless a pre-existing `runtime_settings.json` snapshot was restored by smoke.
- Smoke case path returns `False`.
- No listener remains on port 8765.

- [ ] **Step 7: Final code review**

Use `superpowers:requesting-code-review` before declaring implementation complete. Review focus:

- no LLM in correlation;
- no command restrictions or redaction added;
- preview has no writes;
- commit is idempotent;
- every confirmed edge has Evidence ID;
- no key leakage;
- docs and smoke match behavior.

---

## Plan Self-Review Notes

- Spec coverage: Tasks 1-2 cover parser, service, API, preview/commit, idempotency, blockers, and no key leakage. Task 3 covers UI/API client. Task 4 covers smoke and documentation drift. Task 5 covers verification.
- Red-flag scan: task steps avoid unfinished markers and vague implementation instructions.
- Type consistency: Frontend `TriageCorrelationResponse` fields match backend response keys in the spec and tests. Backend service returns snake_case dictionaries, consistent with existing API style.
- Scope check: The plan does not introduce final reports, full Evidence Workbench, LLM correlation, generic parsers, new tables, or automatic post-Quick-Triage mutation.
