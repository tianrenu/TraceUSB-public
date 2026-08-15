from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.case_graph import (
    complete_waiting_nat_tasks,
    find_graph_node_id_by_label,
    upsert_graph_records,
    upsert_task_records,
)
from app.services.cases import safe_case_dir
from app.services.field_mapping import load_normalized_mapping_rows
from app.services.importers import load_csv_rows


DEFAULT_TIME_WINDOW_MINUTES = 5


class NatTraceNotFound(FileNotFoundError):
    """Raised when the requested case workspace or database cannot be used."""


@dataclass(frozen=True)
class NatTraceOptions:
    foreign_ioc: str | None = None
    public_egress_ip: str | None = None
    router_interface: str | None = None
    time_window_minutes: int = DEFAULT_TIME_WINDOW_MINUTES
    commit: bool = False
    evidence_ids: tuple[str, ...] | None = None
    include_normalized_mappings: bool = True


@dataclass(frozen=True)
class EvidenceRows:
    evidence_id: str
    source_type: str
    rows: list[dict[str, str]]


@dataclass(frozen=True)
class SourceRow:
    evidence_id: str
    source_type: str
    row: dict[str, str]


def run_nat_trace(
    runtime: RuntimePaths,
    case_id: str,
    options: NatTraceOptions | None = None,
) -> dict[str, Any]:
    resolved_options = options or NatTraceOptions()
    case_dir, db_path = _require_case_db(runtime, case_id)
    load_result = _load_case_evidence_rows(
        runtime,
        case_dir,
        db_path,
        evidence_ids=resolved_options.evidence_ids,
        include_normalized_mappings=resolved_options.include_normalized_mappings,
    )
    result = correlate_nat_rows(
        load_result["firewall_log"],
        load_result["router_nat"],
        load_result["dhcp_inventory"],
        resolved_options,
    )
    result["blockers"] = [*load_result["blockers"], *result["blockers"]]
    result["source_evidence_refs"] = _ordered_unique(
        source.evidence_id
        for source_type in ("firewall_log", "router_nat", "dhcp_inventory")
        for source in load_result[source_type]
    )
    result["committed"] = False
    result["blocker_committed"] = False

    if resolved_options.commit:
        _commit_nat_trace_result(case_dir, case_id, result)

    return result


def correlate_nat_rows(
    firewall_logs: list[EvidenceRows],
    router_nat_logs: list[EvidenceRows],
    dhcp_inventories: list[EvidenceRows],
    options: NatTraceOptions | None = None,
) -> dict[str, Any]:
    resolved_options = options or NatTraceOptions()
    window_seconds = max(resolved_options.time_window_minutes, 0) * 60
    firewall_rows = _flatten_rows(firewall_logs)
    nat_rows = _flatten_rows(router_nat_logs)
    dhcp_rows = _flatten_rows(dhcp_inventories)
    blockers: list[dict[str, Any]] = []

    if not firewall_rows:
        blockers.append(_blocker("missing_firewall_log", "未发现 firewall_log Evidence。"))
    if not nat_rows:
        blockers.append(_blocker("missing_router_nat", "未发现 router_nat Evidence，需要补充路由器 NAT 日志。"))
    if not dhcp_rows:
        blockers.append(_blocker("missing_dhcp_inventory", "未发现 dhcp_inventory Evidence，主机名和责任人可能无法富化。", severity="enrichment"))

    firewall_candidates = [
        row for row in firewall_rows if _firewall_row_matches_hints(row.row, resolved_options)
    ]
    if firewall_rows and not firewall_candidates:
        blockers.append(
            _blocker(
                "firewall_no_ioc_hit",
                "边界防火墙日志未命中当前 NAT Trace hints，请确认 IOC、router interface 或时间范围。",
            )
        )

    observations: list[dict[str, Any]] = []
    time_parse_errors = 0
    for firewall in firewall_candidates:
        firewall_time = _parse_row_time(firewall.row, "event_time")
        for nat in nat_rows:
            if not _nat_row_matches_hints(nat.row, resolved_options):
                continue
            if not _same_flow(firewall.row, nat.row):
                continue

            nat_time = _parse_row_time(nat.row, "event_time")
            if firewall_time is None or nat_time is None:
                time_parse_errors += 1
                continue
            time_delta_seconds = abs((firewall_time - nat_time).total_seconds())
            if time_delta_seconds > window_seconds:
                continue

            dhcp = _find_dhcp_row(dhcp_rows, nat.row.get("inside_local_ip", ""))
            observations.append(
                {
                    "firewall_evidence_id": firewall.evidence_id,
                    "nat_evidence_id": nat.evidence_id,
                    "dhcp_evidence_id": dhcp.evidence_id if dhcp else "",
                    "firewall": firewall.row,
                    "nat": nat.row,
                    "dhcp": dhcp.row if dhcp else {},
                    "time_delta_seconds": int(time_delta_seconds),
                }
            )

    if time_parse_errors:
        blockers.append(
            _blocker(
                "uncertain_time",
                "部分 firewall 或 router_nat 行无法解析 event_time/timezone，已跳过这些候选。",
                severity="warning",
            )
        )

    if firewall_candidates and nat_rows and not observations:
        blockers.append(
            _blocker(
                "router_nat_no_match",
                "已发现 firewall 命中，但未找到四元组、protocol 和时间窗均匹配的 router_nat 行。",
            )
        )

    matches = _build_matches(observations)
    if len(matches) > 1:
        blockers.append(
            _blocker(
                "ambiguous_downstream_hosts",
                "NAT Trace 得到多个下游主机候选，需要人工确认后再写入 confirmed 图谱关系。",
                severity="ambiguous",
            )
        )
        matches = [{**match, "confidence": "ambiguous"} for match in matches]

    return {
        "matches": matches,
        "blockers": blockers,
        "time_window_minutes": resolved_options.time_window_minutes,
    }


def _load_case_evidence_rows(
    runtime: RuntimePaths,
    case_dir: Path,
    db_path: Path,
    *,
    evidence_ids: tuple[str, ...] | None = None,
    include_normalized_mappings: bool = True,
) -> dict[str, Any]:
    blockers: list[dict[str, Any]] = []
    loaded: dict[str, list[EvidenceRows]] = {
        "firewall_log": [],
        "router_nat": [],
        "dhcp_inventory": [],
    }
    allowed_evidence_ids = set(evidence_ids) if evidence_ids is not None else None
    with create_session(db_path) as session:
        statement = select(EvidenceRecord).where(
            EvidenceRecord.source_type.in_(loaded.keys())
        )
        if allowed_evidence_ids is not None:
            statement = statement.where(
                EvidenceRecord.evidence_id.in_(allowed_evidence_ids)
            )
        records = session.exec(
            statement.order_by(EvidenceRecord.created_at, EvidenceRecord.evidence_id)
        ).all()

    for record in records:
        path = _resolve_evidence_path(runtime, record)
        if path is None or not path.is_file():
            blockers.append(
                _blocker(
                    "missing_evidence_file",
                    f"Evidence 文件不存在，无法解析: {record.evidence_id}",
                    evidence_refs=[record.evidence_id],
                )
            )
            continue
        try:
            rows = load_csv_rows(path)
        except Exception as exc:
            blockers.append(
                _blocker(
                    "csv_parse_failed",
                    f"Evidence CSV 解析失败: {record.evidence_id}: {exc}",
                    evidence_refs=[record.evidence_id],
                )
            )
            continue
        loaded[record.source_type].append(
            EvidenceRows(
                evidence_id=record.evidence_id,
                source_type=record.source_type,
                rows=rows,
            )
        )

    mapped_rows, mapping_blockers = (
        load_normalized_mapping_rows(runtime, case_dir)
        if include_normalized_mappings
        else ([], [])
    )
    blockers.extend(
        blocker
        for blocker in mapping_blockers
        if allowed_evidence_ids is None
        or bool(
            allowed_evidence_ids.intersection(
                str(value)
                for value in blocker.get("evidence_refs", [])
                if value
            )
        )
    )
    for mapped in mapped_rows:
        if (
            allowed_evidence_ids is not None
            and mapped.source_evidence_id not in allowed_evidence_ids
        ):
            continue
        if mapped.target_source_type not in loaded:
            blockers.append(
                _blocker(
                    "mapping_target_unsupported",
                    "Normalized mapping target is not consumed by NAT Trace: "
                    f"{mapped.target_source_type}",
                    severity="warning",
                    evidence_refs=[mapped.source_evidence_id],
                )
            )
            continue
        loaded[mapped.target_source_type].append(
            EvidenceRows(
                evidence_id=mapped.source_evidence_id,
                source_type=mapped.target_source_type,
                rows=mapped.rows,
            )
        )

    return {**loaded, "blockers": blockers}


def _commit_nat_trace_result(case_dir: Path, case_id: str, result: dict[str, Any]) -> None:
    high_matches = [
        match for match in result["matches"] if match.get("confidence") == "high"
    ]
    if len(high_matches) != 1:
        _commit_nat_trace_blocker(case_dir, case_id, result)
        return

    match = high_matches[0]
    router_label = match.get("router_interface") or "unknown-router-interface"
    host_ip = match["downstream_host_ip"]
    hostname = match.get("hostname") or ""
    router_node_id = _existing_or_default_node_id(
        case_dir, case_id, router_label, "NODE-ROUTER-INTERFACE"
    )
    downstream_node_id = _existing_or_default_node_id(
        case_dir, case_id, host_ip, "NODE-DOWNSTREAM-HOST"
    )
    hostname_node_id = _existing_or_default_node_id(
        case_dir, case_id, hostname, "NODE-HOSTNAME"
    ) if hostname else ""
    fallback_evidence_id = match["evidence_refs"][0] if match["evidence_refs"] else ""
    nat_evidence_id = (
        _first_observation_evidence(match, "nat_evidence_id") or fallback_evidence_id
    )
    dhcp_evidence_id = (
        _first_observation_evidence(match, "dhcp_evidence_id") or fallback_evidence_id
    )

    nodes = [
        _node(
            router_node_id,
            "AssetNode",
            router_label,
            match["evidence_refs"],
            {"role": "router_interface"},
        ),
        _node(
            downstream_node_id,
            "AssetNode",
            host_ip,
            match["evidence_refs"],
            {
                "role": "downstream_host_ip",
                "nat_trace": _match_summary(match),
            },
        ),
    ]
    edges = [
        {
            "edge_id": "EDGE-ROUTER-DOWNSTREAM",
            "source_node_id": router_node_id,
            "target_node_id": downstream_node_id,
            "edge_type": "router_nat_maps_to_downstream_host",
            "evidence_id": nat_evidence_id or match["evidence_refs"][0],
        }
    ]
    if hostname:
        nodes.append(
            _node(
                hostname_node_id,
                "AssetNode",
                hostname,
                match["evidence_refs"],
                {
                    "role": "hostname",
                    "ip": host_ip,
                    "user": match.get("user", ""),
                    "department": match.get("department", ""),
                    "asset_owner": match.get("asset_owner", ""),
                    "mac": match.get("mac", ""),
                },
            )
        )
        edges.append(
            {
                "edge_id": "EDGE-DOWNSTREAM-HOSTNAME",
                "source_node_id": downstream_node_id,
                "target_node_id": hostname_node_id,
                "edge_type": "dhcp_maps_ip_to_hostname",
                "evidence_id": dhcp_evidence_id or nat_evidence_id or match["evidence_refs"][0],
            }
        )

    upsert_graph_records(case_dir, case_id, nodes, edges)
    completed_task_ids = complete_waiting_nat_tasks(case_dir, case_id)
    task_defs = [
        {
            "task_id": f"TASK-NAT-TRACE-{_safe_id(host_ip)}-COMPLETE",
            "title": f"已完成 NAT Trace 定位下游主机 {host_ip}",
            "status": "completed",
            "priority": 88,
            "blocker_reason": "",
            "related_evidence_id": nat_evidence_id or match["evidence_refs"][0],
        },
        {
            "task_id": f"TASK-HOST-TRIAGE-{_safe_id(hostname or host_ip)}",
            "title": f"对 {hostname or host_ip} 执行 Windows Persistence Triage",
            "status": "ready",
            "priority": 95,
            "blocker_reason": "",
            "related_evidence_id": dhcp_evidence_id or nat_evidence_id or match["evidence_refs"][0],
        },
    ]
    upsert_task_records(case_dir, case_id, task_defs)
    append_audit_event(
        case_dir,
        "nat_trace.committed",
        {
            "case_id": case_id,
            "downstream_host_ip": host_ip,
            "hostname": hostname,
            "evidence_refs": match["evidence_refs"],
            "completed_task_ids": completed_task_ids,
            "created_task_ids": [task["task_id"] for task in task_defs],
        },
    )
    result["committed"] = True
    result["completed_task_ids"] = completed_task_ids
    result["created_task_ids"] = [task["task_id"] for task in task_defs]


def _commit_nat_trace_blocker(case_dir: Path, case_id: str, result: dict[str, Any]) -> None:
    blockers = result.get("blockers", [])
    node = _node(
        "QUESTION-NAT-TRACE-BLOCKER",
        "QuestionNode",
        "NAT Trace 需要补充证据或人工确认",
        _evidence_refs_from_matches(result.get("matches", [])),
        {"blockers": blockers},
        status="waiting_customer",
    )
    task = {
        "task_id": "TASK-NAT-TRACE-BLOCKED",
        "title": "补充或确认 NAT Trace 所需证据",
        "status": "waiting_customer",
        "priority": 90,
        "blocker_reason": blockers[0]["message"] if blockers else "NAT Trace 未得到高可信唯一匹配。",
        "related_evidence_id": "",
    }
    upsert_graph_records(case_dir, case_id, [node], [])
    upsert_task_records(case_dir, case_id, [task])
    append_audit_event(
        case_dir,
        "nat_trace.blocked",
        {
            "case_id": case_id,
            "blockers": blockers,
            "task_id": task["task_id"],
        },
    )
    result["blocker_committed"] = True
    result["created_task_ids"] = [task["task_id"]]


def _build_matches(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for observation in observations:
        host_ip = observation["nat"].get("inside_local_ip", "")
        if not host_ip:
            continue
        grouped.setdefault(host_ip, []).append(observation)

    matches: list[dict[str, Any]] = []
    for host_ip, group in grouped.items():
        first = group[0]
        dhcp = first.get("dhcp", {})
        evidence_refs = _ordered_unique(
            ref
            for observation in group
            for ref in (
                observation.get("firewall_evidence_id"),
                observation.get("nat_evidence_id"),
                observation.get("dhcp_evidence_id"),
            )
            if ref
        )
        matches.append(
            {
                "downstream_host_ip": host_ip,
                "hostname": dhcp.get("hostname", ""),
                "mac": dhcp.get("mac", ""),
                "user": dhcp.get("user", ""),
                "department": dhcp.get("department", ""),
                "asset_owner": dhcp.get("asset_owner", ""),
                "router_interface": first["nat"].get("inside_global_ip", ""),
                "foreign_ioc": first["nat"].get("outside_global_ip", ""),
                "public_egress_ip": first["firewall"].get("nat_src_ip", ""),
                "protocol": first["nat"].get("protocol", ""),
                "confidence": "high",
                "evidence_refs": evidence_refs,
                "matched_observations": len(group),
                "time_delta_seconds": max(
                    observation["time_delta_seconds"] for observation in group
                ),
                "raw_rows": {"observations": group},
            }
        )
    return matches


def _flatten_rows(sources: list[EvidenceRows]) -> list[SourceRow]:
    return [
        SourceRow(evidence_id=source.evidence_id, source_type=source.source_type, row=row)
        for source in sources
        for row in source.rows
    ]


def _firewall_row_matches_hints(row: dict[str, str], options: NatTraceOptions) -> bool:
    if options.foreign_ioc and options.foreign_ioc not in {row.get("src_ip"), row.get("dst_ip")}:
        return False
    if options.router_interface and row.get("src_ip") != options.router_interface:
        return False
    if options.public_egress_ip and row.get("nat_src_ip") != options.public_egress_ip:
        return False
    return True


def _nat_row_matches_hints(row: dict[str, str], options: NatTraceOptions) -> bool:
    if options.foreign_ioc and row.get("outside_global_ip") != options.foreign_ioc:
        return False
    if options.router_interface and row.get("inside_global_ip") != options.router_interface:
        return False
    return True


def _same_flow(firewall_row: dict[str, str], nat_row: dict[str, str]) -> bool:
    return (
        firewall_row.get("src_ip") == nat_row.get("inside_global_ip")
        and _same_port(firewall_row.get("src_port"), nat_row.get("inside_global_port"))
        and firewall_row.get("dst_ip") == nat_row.get("outside_global_ip")
        and _same_port(firewall_row.get("dst_port"), nat_row.get("outside_global_port"))
        and firewall_row.get("protocol", "").lower() == nat_row.get("protocol", "").lower()
    )


def _same_port(left: str | None, right: str | None) -> bool:
    try:
        return int(str(left).strip()) == int(str(right).strip())
    except (TypeError, ValueError):
        return False


def _find_dhcp_row(dhcp_rows: list[SourceRow], ip: str) -> SourceRow | None:
    for row in dhcp_rows:
        if row.row.get("ip") == ip:
            return row
    return None


def _parse_row_time(row: dict[str, str], key: str) -> datetime | None:
    raw_value = row.get(key, "").strip()
    if not raw_value:
        return None
    timezone_value = row.get("timezone", "").strip()
    value = raw_value
    if timezone_value and "+" not in raw_value[10:] and "-" not in raw_value[10:]:
        value = f"{raw_value}{timezone_value}"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _resolve_evidence_path(runtime: RuntimePaths, record: EvidenceRecord) -> Path | None:
    if record.stored_rel_path:
        try:
            rel_path = runtime.abs_from_rel(record.stored_rel_path)
            if rel_path.is_file():
                return rel_path
        except ValueError:
            pass
    abs_path = Path(record.stored_abs_path)
    return abs_path if abs_path.is_file() else None


def _require_case_db(runtime: RuntimePaths, case_id: str) -> tuple[Path, Path]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise NatTraceNotFound(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise NatTraceNotFound(f"Case database not found: {case_id}")
    return case_dir, db_path


def _blocker(
    blocker_type: str,
    message: str,
    severity: str = "blocking",
    evidence_refs: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "type": blocker_type,
        "severity": severity,
        "message": message,
        "evidence_refs": evidence_refs or [],
    }


def _node(
    node_id: str,
    node_type: str,
    label: str,
    evidence_ids: list[str],
    properties: dict[str, Any] | None = None,
    status: str = "active",
) -> dict[str, Any]:
    merged_properties = {"evidence_ids": _ordered_unique(evidence_ids)}
    if properties:
        merged_properties.update(properties)
    return {
        "node_id": node_id,
        "node_type": node_type,
        "label": label,
        "status": status,
        "properties": merged_properties,
    }


def _match_summary(match: dict[str, Any]) -> dict[str, Any]:
    return {
        "confidence": match.get("confidence"),
        "matched_observations": match.get("matched_observations"),
        "router_interface": match.get("router_interface"),
        "foreign_ioc": match.get("foreign_ioc"),
        "public_egress_ip": match.get("public_egress_ip"),
        "time_delta_seconds": match.get("time_delta_seconds"),
    }


def _evidence_refs_from_matches(matches: list[dict[str, Any]]) -> list[str]:
    return _ordered_unique(
        ref for match in matches for ref in match.get("evidence_refs", []) if ref
    )


def _existing_or_default_node_id(
    case_dir: Path, case_id: str, label: str, default_node_id: str
) -> str:
    if label:
        existing = find_graph_node_id_by_label(case_dir, case_id, label)
        if existing:
            return existing
    return default_node_id


def _first_observation_evidence(match: dict[str, Any], key: str) -> str:
    observations = match.get("raw_rows", {}).get("observations", [])
    if not isinstance(observations, list):
        return ""
    for observation in observations:
        if not isinstance(observation, dict):
            continue
        evidence_id = observation.get(key)
        if evidence_id:
            return str(evidence_id)
    return ""


def _safe_id(value: str) -> str:
    safe = "".join(character if character.isalnum() else "-" for character in value.upper())
    return "-".join(part for part in safe.split("-") if part)


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        if value and value not in seen:
            unique.append(value)
            seen.add(value)
    return unique
