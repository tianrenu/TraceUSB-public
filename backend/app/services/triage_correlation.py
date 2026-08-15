from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import CommandRecord, EvidenceRecord, GraphEdgeRecord, GraphNodeRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.case_graph import upsert_graph_records
from app.services.cases import safe_case_dir
from app.services.importers import load_csv_rows
from app.services.ioc import extract_ipv4s


class TriageCorrelationNotFound(FileNotFoundError):
    """Raised when a case workspace or database cannot be read."""


RUNTIME_TRIAGE_SOURCE_TYPES = frozenset(
    {"windows_netstat", "windows_process", "windows_processes"}
)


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


def parse_windows_netstat_csv_rows(
    rows: list[dict[str, str]], evidence_id: str
) -> list[ConnectionObservation]:
    observations: list[ConnectionObservation] = []
    for row in rows:
        remote_address = _first_text(row, "foreign_address", "remote_address", "RemoteAddress")
        pid = _first_text(row, "pid", "OwningProcess", "owning_process")
        if not remote_address or not pid:
            continue
        local_address = _first_text(row, "local_address", "LocalAddress")
        observations.append(
            ConnectionObservation(
                host_ip=_first_text(row, "host_ip", "local_address", "LocalAddress"),
                hostname=_first_text(row, "hostname", "host"),
                local_address=local_address,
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


def parse_windows_process_csv_rows(
    rows: list[dict[str, str]], evidence_id: str
) -> list[ProcessObservation]:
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
        local_address = _first_text(item, "LocalAddress", "local_address")
        observations.append(
            ConnectionObservation(
                host_ip=local_address,
                hostname="",
                local_address=local_address,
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
    context = _load_context(runtime, case_id, db_path)
    result = _build_preview(case_id, context)
    if commit:
        _commit_result(case_dir, case_id, result)
    return _public_result(result)


def correlate_triage_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_ids: tuple[str, ...],
    ioc_ipv4s: tuple[str, ...],
) -> dict[str, Any]:
    """Run a read-only correlation over explicit canonical Evidence and IOC hints."""

    if not evidence_ids or len(evidence_ids) != len(set(evidence_ids)):
        raise ValueError("evidence_ids must be nonempty and unique")
    if not ioc_ipv4s or len(ioc_ipv4s) != len(set(ioc_ipv4s)):
        raise ValueError("ioc_ipv4s must be nonempty and unique")
    _case_dir, db_path = _require_case_db(runtime, case_id)
    context = _load_scoped_evidence_context(
        runtime,
        case_id,
        db_path,
        requested_evidence_ids=evidence_ids,
        ioc_ipv4s=ioc_ipv4s,
    )
    result = _build_preview(case_id, context)
    result["source_evidence_refs"] = context["source_evidence_refs"]
    result["query_ioc_ipv4s"] = list(ioc_ipv4s)
    return _public_result(result)


def _build_preview(case_id: str, context: dict[str, Any]) -> dict[str, Any]:
    blockers = list(context["blockers"])
    known_iocs: dict[str, dict[str, str]] = context["known_iocs"]
    process_by_pid = _processes_by_pid(context["processes"])
    host_context = context["host_context"]
    matches_by_id: dict[str, dict[str, Any]] = {}

    for connection in context["connections"]:
        ioc = known_iocs.get(connection.remote_address)
        if ioc is None:
            continue
        process, process_blocker = _select_process_for_connection(
            connection,
            process_by_pid.get(connection.pid, []),
            strict_host_scope=context.get("strict_process_host_scope") is True,
        )
        if process_blocker is not None:
            blockers.append(process_blocker)
        host = _host_for_connection(connection, host_context)
        confidence = _confidence_for(process, process_blocker)
        match = _match_for(connection, process, host, ioc, confidence)
        existing = matches_by_id.get(match["match_id"])
        if existing is None or _match_rank(match) > _match_rank(existing):
            matches_by_id[match["match_id"]] = match

    matches = list(matches_by_id.values())
    matches.sort(key=lambda item: (item["remote_ip"], item["process_id"], item["host_ip"]))

    if not matches:
        blockers.append(
            _blocker(
                "no_ioc_connection_match",
                "未发现 Windows connection remote address 与已知 IOC 精确匹配。",
                severity="info",
            )
        )

    return {
        "case_id": case_id,
        "matches": matches,
        "blockers": blockers,
        "hypotheses": _hypotheses(matches),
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

    graph = upsert_graph_records(
        case_dir,
        case_id,
        _dedupe_by_key(nodes, "node_id"),
        _dedupe_by_key(edges, "edge_id"),
    )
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
            "evidence_refs": _ordered_unique(
                ref for match in high_matches for ref in match["supporting_evidence_ids"]
            ),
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


def _load_context(runtime: RuntimePaths, case_id: str, db_path: Path) -> dict[str, Any]:
    blockers: list[dict[str, Any]] = []
    with create_session(db_path) as session:
        evidence_records = session.exec(
            select(EvidenceRecord)
            .where(EvidenceRecord.case_id == case_id)
            .order_by(EvidenceRecord.evidence_id)
        ).all()
        command_records = session.exec(
            select(CommandRecord)
            .where(CommandRecord.case_id == case_id)
            .order_by(CommandRecord.command_id)
        ).all()
        graph_nodes = session.exec(
            select(GraphNodeRecord)
            .where(GraphNodeRecord.case_id == case_id)
            .order_by(GraphNodeRecord.node_id)
        ).all()
        graph_edges = session.exec(
            select(GraphEdgeRecord)
            .where(GraphEdgeRecord.case_id == case_id)
            .order_by(GraphEdgeRecord.edge_id)
        ).all()

    connections: list[ConnectionObservation] = []
    processes: list[ProcessObservation] = []
    known_iocs = _known_iocs(graph_nodes)
    host_context = _host_context(graph_nodes)

    for record in evidence_records:
        path = _resolve_evidence_path(runtime, record)
        if record.source_type == "windows_netstat":
            if path is None:
                blockers.append(
                    _blocker(
                        "missing_evidence_file",
                        f"Evidence 文件不存在: {record.evidence_id}",
                        [record.evidence_id],
                    )
                )
                continue
            try:
                connections.extend(parse_windows_netstat_csv_rows(load_csv_rows(path), record.evidence_id))
            except Exception as exc:
                blockers.append(
                    _blocker(
                        "csv_parse_failed",
                        f"Evidence CSV 解析失败: {record.evidence_id}: {exc}",
                        [record.evidence_id],
                    )
                )
        if record.source_type in {"windows_process", "windows_processes"}:
            if path is None:
                blockers.append(
                    _blocker(
                        "missing_evidence_file",
                        f"Evidence 文件不存在: {record.evidence_id}",
                        [record.evidence_id],
                    )
                )
                continue
            try:
                processes.extend(parse_windows_process_csv_rows(load_csv_rows(path), record.evidence_id))
            except Exception as exc:
                blockers.append(
                    _blocker(
                        "csv_parse_failed",
                        f"Evidence CSV 解析失败: {record.evidence_id}: {exc}",
                        [record.evidence_id],
                    )
                )

    for record in command_records:
        if record.generated_by != "windows_quick_triage":
            continue
        stdout_path = _resolve_command_stdout_path(runtime, record)
        evidence_ref = record.evidence_id or record.command_id
        if stdout_path is None:
            blockers.append(
                _blocker(
                    "missing_command_stdout",
                    f"Quick Triage stdout 文件不存在: {record.command_id}",
                    [evidence_ref],
                )
            )
            continue
        text = stdout_path.read_text(encoding="utf-8", errors="replace")
        if "tcp-connections" in record.command_id:
            try:
                connections.extend(parse_tcp_connection_json(text, evidence_ref))
            except ValueError as exc:
                blockers.append(_blocker("json_parse_failed", str(exc), [evidence_ref]))
        elif "processes" in record.command_id:
            try:
                processes.extend(parse_process_json(text, evidence_ref))
            except ValueError as exc:
                blockers.append(_blocker("json_parse_failed", str(exc), [evidence_ref]))

    return {
        "connections": _dedupe_connections(connections),
        "processes": processes,
        "known_iocs": known_iocs,
        "host_context": host_context,
        "blockers": blockers,
        "graph_edges": graph_edges,
    }


def _load_scoped_evidence_context(
    runtime: RuntimePaths,
    case_id: str,
    db_path: Path,
    *,
    requested_evidence_ids: tuple[str, ...],
    ioc_ipv4s: tuple[str, ...],
) -> dict[str, Any]:
    requested = set(requested_evidence_ids)
    with create_session(db_path) as session:
        evidence_records = session.exec(
            select(EvidenceRecord)
            .where(EvidenceRecord.case_id == case_id)
            .order_by(EvidenceRecord.evidence_id)
        ).all()
    selected = [record for record in evidence_records if record.evidence_id in requested]
    selected_ids = {record.evidence_id for record in selected}
    missing = sorted(requested - selected_ids)
    if missing:
        raise ValueError(f"Requested Evidence not found: {', '.join(missing)}")
    unsupported = sorted(
        record.evidence_id
        for record in selected
        if record.source_type not in RUNTIME_TRIAGE_SOURCE_TYPES
    )
    if unsupported:
        raise ValueError(
            "Unsupported Triage Correlation Evidence source: "
            + ", ".join(unsupported)
        )

    blockers: list[dict[str, Any]] = []
    connections: list[ConnectionObservation] = []
    processes: list[ProcessObservation] = []
    consumed: list[str] = []
    for record in selected:
        path = _resolve_evidence_path(runtime, record)
        if path is None:
            blockers.append(
                _blocker(
                    "missing_evidence_file",
                    f"Evidence 文件不存在: {record.evidence_id}",
                    [record.evidence_id],
                )
            )
            continue
        try:
            rows = load_csv_rows(path)
            if record.source_type == "windows_netstat":
                connections.extend(
                    parse_windows_netstat_csv_rows(rows, record.evidence_id)
                )
            else:
                processes.extend(
                    parse_windows_process_csv_rows(rows, record.evidence_id)
                )
            consumed.append(record.evidence_id)
        except Exception as exc:
            blockers.append(
                _blocker(
                    "csv_parse_failed",
                    f"Evidence CSV 解析失败: {record.evidence_id}: {exc}",
                    [record.evidence_id],
                )
            )

    known_iocs = {
        value: {
            "node_id": _ioc_node_id(value),
            "evidence_id": "",
            "properties": {},
        }
        for value in ioc_ipv4s
    }
    return {
        "connections": _dedupe_connections(connections),
        "processes": processes,
        "known_iocs": known_iocs,
        "host_context": {},
        "blockers": blockers,
        "graph_edges": [],
        "source_evidence_refs": sorted(set(consumed)),
        "strict_process_host_scope": True,
    }


def _require_case_db(runtime: RuntimePaths, case_id: str) -> tuple[Path, Path]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise TriageCorrelationNotFound(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise TriageCorrelationNotFound(f"Case database not found: {case_id}")
    return case_dir, db_path


def _match_for(
    connection: ConnectionObservation,
    process: ProcessObservation | None,
    host: dict[str, str],
    ioc: dict[str, str],
    confidence: str,
) -> dict[str, Any]:
    host_key = host.get("hostname") or host.get("host_ip") or connection.local_address or "unknown"
    process_name = process.process_name if process else connection.process_name
    process_id = connection.pid
    process_node_id = _process_node_id(host_key, process_id, process_name or "process")
    graph_node_ids = _ordered_unique([host["node_id"], ioc["node_id"], process_node_id])
    graph_edge_ids = _ordered_unique(
        [
            _edge_id("EDGE-CORR-HOST-IOC", host_key, connection.remote_address),
            _edge_id("EDGE-CORR-PROCESS-IOC", host_key, process_id, connection.remote_address)
            if process
            else "",
            _edge_id("EDGE-CORR-HOST-PROCESS", host_key, process_id) if process else "",
        ]
    )
    return {
        "match_id": _match_id(host_key, connection.remote_address, process_id),
        "confidence": confidence,
        "host_ip": host.get("host_ip") or connection.local_address,
        "hostname": host.get("hostname") or connection.hostname or (process.hostname if process else ""),
        "remote_ip": connection.remote_address,
        "remote_port": connection.remote_port,
        "process_id": process_id,
        "process_name": process_name,
        "process_path": process.process_path if process else "",
        "connection_evidence_id": connection.evidence_id,
        "process_evidence_id": process.evidence_id if process else "",
        "supporting_evidence_ids": _ordered_unique(
            [
                ioc.get("evidence_id", ""),
                host.get("evidence_id", ""),
                connection.evidence_id,
                process.evidence_id if process else "",
            ]
        ),
        "graph_node_ids": graph_node_ids,
        "graph_edge_ids": graph_edge_ids,
        "_host_node_id": host["node_id"],
        "_ioc_node_id": ioc["node_id"],
        "_process_node_id": process_node_id,
        "_host_properties": host.get("properties", {}),
        "_ioc_properties": ioc.get("properties", {}),
    }


def _nodes_for_match(match: dict[str, Any]) -> list[dict[str, Any]]:
    host_label = match["hostname"] or match["host_ip"]
    process_label = match["process_name"] or f"PID {match['process_id']}"
    return [
        {
            "node_id": match["_host_node_id"],
            "node_type": "AssetNode",
            "label": host_label or match["host_ip"],
            "status": "active",
            "properties": _merge_node_properties(
                match.get("_host_properties", {}),
                {
                    "evidence_ids": match["supporting_evidence_ids"],
                    "ip": match["host_ip"],
                    "role": "triage_correlated_host",
                    "triage_correlation": _triage_summary(match),
                },
            ),
        },
        {
            "node_id": match["_process_node_id"],
            "node_type": "ProcessNode",
            "label": process_label,
            "status": "active",
            "properties": {
                "evidence_ids": _ordered_unique(
                    [match["process_evidence_id"], match["connection_evidence_id"]]
                ),
                "pid": match["process_id"],
                "process_path": match["process_path"],
                "host": host_label,
                "triage_correlation": _triage_summary(match),
            },
        },
        {
            "node_id": match["_ioc_node_id"],
            "node_type": "ClueNode",
            "label": match["remote_ip"],
            "status": "active",
            "properties": _merge_node_properties(
                match.get("_ioc_properties", {}),
                {
                    "evidence_ids": match["supporting_evidence_ids"],
                    "ioc_type": "ipv4",
                    "source": "triage_correlation",
                },
            ),
        },
    ]


def _edges_for_match(match: dict[str, Any]) -> list[dict[str, Any]]:
    host_key = match["hostname"] or match["host_ip"] or "unknown"
    return [
        {
            "edge_id": _edge_id("EDGE-CORR-HOST-IOC", host_key, match["remote_ip"]),
            "source_node_id": match["_host_node_id"],
            "target_node_id": match["_ioc_node_id"],
            "edge_type": "host_observed_connecting_to_ioc",
            "evidence_id": match["connection_evidence_id"],
        },
        {
            "edge_id": _edge_id(
                "EDGE-CORR-PROCESS-IOC",
                host_key,
                match["process_id"],
                match["remote_ip"],
            ),
            "source_node_id": match["_process_node_id"],
            "target_node_id": match["_ioc_node_id"],
            "edge_type": "process_observed_connecting_to_ioc",
            "evidence_id": match["connection_evidence_id"],
        },
        {
            "edge_id": _edge_id("EDGE-CORR-HOST-PROCESS", host_key, match["process_id"]),
            "source_node_id": match["_host_node_id"],
            "target_node_id": match["_process_node_id"],
            "edge_type": "host_runs_process",
            "evidence_id": match["process_evidence_id"],
        },
    ]


def _known_iocs(graph_nodes: list[GraphNodeRecord]) -> dict[str, dict[str, str]]:
    known: dict[str, dict[str, str]] = {}
    for node in graph_nodes:
        if node.node_type != "ClueNode":
            continue
        for value in extract_ipv4s(node.label):
            properties = _json_or_empty(node.properties_json)
            known[value] = {
                "node_id": node.node_id,
                "evidence_id": _first_evidence_id(properties),
                "properties": properties,
            }
    return known


def _host_context(graph_nodes: list[GraphNodeRecord]) -> dict[str, dict[str, str]]:
    context: dict[str, dict[str, str]] = {}
    for node in graph_nodes:
        if node.node_type != "AssetNode":
            continue
        properties = _json_or_empty(node.properties_json)
        evidence_id = _first_evidence_id(properties)
        for value in extract_ipv4s(node.label):
            context[value] = {
                "host_ip": value,
                "hostname": "",
                "node_id": node.node_id,
                "evidence_id": evidence_id,
                "properties": properties,
            }
        ip = properties.get("ip")
        if isinstance(ip, str) and ip:
            context[ip] = {
                "host_ip": ip,
                "hostname": node.label,
                "node_id": node.node_id,
                "evidence_id": evidence_id,
                "properties": properties,
            }
    return context


def _host_for_connection(
    connection: ConnectionObservation, host_context: dict[str, dict[str, str]]
) -> dict[str, str]:
    if connection.local_address in host_context:
        host = dict(host_context[connection.local_address])
        if connection.hostname and not host.get("hostname"):
            host["hostname"] = connection.hostname
        return host
    node_value = connection.hostname or connection.local_address or "unknown"
    return {
        "host_ip": connection.local_address or connection.host_ip,
        "hostname": connection.hostname,
        "node_id": _host_node_id(node_value),
        "evidence_id": connection.evidence_id,
        "properties": {},
    }


def _processes_by_pid(processes: list[ProcessObservation]) -> dict[str, list[ProcessObservation]]:
    grouped: dict[str, list[ProcessObservation]] = {}
    for process in processes:
        if process.pid:
            grouped.setdefault(process.pid, []).append(process)
    return grouped


def _select_process_for_connection(
    connection: ConnectionObservation,
    processes: list[ProcessObservation],
    *,
    strict_host_scope: bool = False,
) -> tuple[ProcessObservation | None, dict[str, Any] | None]:
    if not processes:
        return None, None

    if strict_host_scope:
        if not connection.hostname:
            return None, None
        candidates = [
            process
            for process in processes
            if process.hostname
            and process.hostname.lower() == connection.hostname.lower()
        ]
        if not candidates:
            return None, None
    else:
        matching_host = [
            process
            for process in processes
            if not process.hostname
            or not connection.hostname
            or process.hostname.lower() == connection.hostname.lower()
        ]
        candidates = matching_host or processes
    unique = {
        (
            process.pid,
            process.hostname.lower(),
            process.process_name.lower(),
            process.process_path.lower(),
            process.evidence_id if strict_host_scope else "",
        ): process
        for process in candidates
    }
    if len(unique) == 1:
        return next(iter(unique.values())), None
    return (
        None,
        _blocker(
            "ambiguous_process_pid",
            f"PID {connection.pid} 存在多个不兼容进程记录，未写入 confirmed Graph。",
            [connection.evidence_id, *[process.evidence_id for process in candidates]],
            severity="ambiguous",
        ),
    )


def _confidence_for(process: ProcessObservation | None, process_blocker: dict[str, Any] | None) -> str:
    if process_blocker is not None:
        return "ambiguous"
    return "high" if process is not None else "medium"


def _dedupe_connections(connections: list[ConnectionObservation]) -> list[ConnectionObservation]:
    by_key: dict[tuple[str, str, str, str], ConnectionObservation] = {}
    for connection in connections:
        key = (
            connection.local_address,
            connection.remote_address,
            connection.remote_port,
            connection.pid,
        )
        existing = by_key.get(key)
        if existing is None or _connection_rank(connection) > _connection_rank(existing):
            by_key[key] = connection
    return list(by_key.values())


def _connection_rank(connection: ConnectionObservation) -> int:
    rank = 0
    if connection.state.lower() == "established":
        rank += 2
    if connection.hostname:
        rank += 1
    if connection.process_name:
        rank += 1
    return rank


def _match_rank(match: dict[str, Any]) -> int:
    return {"ambiguous": 0, "medium": 1, "high": 2}.get(match.get("confidence", ""), 0)


def _hypotheses(matches: list[dict[str, Any]]) -> list[str]:
    values: list[str] = []
    for match in matches:
        if match["confidence"] == "medium":
            values.append(
                f"{match['remote_ip']} matched IOC traffic, but PID {match['process_id']} lacks process details."
            )
        if match["confidence"] == "ambiguous":
            values.append(
                f"PID {match['process_id']} on {match['host_ip']} requires manual process disambiguation."
            )
    return values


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


def _blocker(
    blocker_type: str,
    message: str,
    evidence_refs: list[str] | None = None,
    severity: str = "warning",
) -> dict[str, Any]:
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


def _first_evidence_id(properties: dict[str, Any]) -> str:
    values = properties.get("evidence_ids", [])
    if isinstance(values, list):
        for value in values:
            if isinstance(value, str) and value:
                return value
    return ""


def _triage_summary(match: dict[str, Any]) -> dict[str, Any]:
    return {
        "confidence": match["confidence"],
        "remote_ip": match["remote_ip"],
        "remote_port": match["remote_port"],
        "pid": match["process_id"],
        "source": "deterministic",
    }


def _merge_node_properties(
    existing: dict[str, Any] | Any, updates: dict[str, Any]
) -> dict[str, Any]:
    merged = dict(existing) if isinstance(existing, dict) else {}
    evidence_ids = _ordered_unique(
        [
            *_list_strings(merged.get("evidence_ids")),
            *_list_strings(updates.get("evidence_ids")),
        ]
    )
    for key, value in updates.items():
        if key == "evidence_ids":
            continue
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = {**current, **value}
        else:
            merged[key] = value
    merged["evidence_ids"] = evidence_ids
    return merged


def _list_strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _public_result(result: dict[str, Any]) -> dict[str, Any]:
    public = dict(result)
    public["matches"] = [
        {key: value for key, value in match.items() if not key.startswith("_")}
        for match in result["matches"]
    ]
    return public


def _dedupe_by_key(items: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    deduped: dict[str, dict[str, Any]] = {}
    for item in items:
        deduped[item[key]] = item
    return list(deduped.values())


def _match_id(host: str, remote_ip: str, pid: str) -> str:
    return _edge_id("CORR", host, remote_ip, pid)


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
