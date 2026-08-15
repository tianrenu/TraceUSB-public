from __future__ import annotations

import hashlib
import ipaddress
import ntpath
import os
import re
from pathlib import Path
from typing import Any, Callable

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.bounded_text import read_bounded_utf8_lines
from app.services.case_graph import upsert_graph_records
from app.services.case_read import (
    CaseReadNotFound,
    list_commands,
    list_evidence,
    read_graph,
)
from app.services.cases import safe_case_dir
from app.services.parsers.persistence import (
    parse_run_keys_text,
    parse_scheduled_tasks_csv,
    parse_services_json,
    parse_startup_commands_json,
    parse_wmi_persistence_json,
)


class PersistenceAnalysisNotFound(FileNotFoundError):
    """Raised when a case workspace or database cannot be read."""


Parser = Callable[[str, str], list[dict[str, Any]]]


EVIDENCE_PARSERS: dict[str, Parser] = {
    "windows_services": parse_services_json,
    "windows_startup_commands": parse_startup_commands_json,
    "windows_run_keys": parse_run_keys_text,
    "windows_scheduled_tasks": parse_scheduled_tasks_csv,
    "windows_wmi_persistence": parse_wmi_persistence_json,
}
PERSISTENCE_SOURCE_TYPES = frozenset(EVIDENCE_PARSERS)
PERSISTENCE_INDICATOR_KINDS = frozenset(
    {"ipv4", "domain", "process_name", "sha256"}
)
MAX_RUNTIME_EVIDENCE = 8
MAX_RUNTIME_INDICATORS = 16
MAX_RUNTIME_BYTES_PER_EVIDENCE = 2 * 1024 * 1024
MAX_RUNTIME_LINES_PER_EVIDENCE = 5000
MAX_RUNTIME_RECORDS_PER_EVIDENCE = 5000

_PROCESS_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,127}\.exe$")
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_SHA256_TOKEN_RE = re.compile(r"(?<![a-fA-F0-9])[a-fA-F0-9]{64}(?![a-fA-F0-9])")
_IPV4_CANDIDATE_RE = re.compile(r"(?<![0-9.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9.])")
_DOMAIN_TOKEN_RE = re.compile(
    r"(?i)(?<![a-z0-9_-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?![a-z0-9_-])"
)
_NON_DOMAIN_SUFFIXES = frozenset(
    {"bat", "cmd", "csv", "dll", "exe", "json", "log", "ps1", "sys", "txt"}
)

COMMAND_STEP_PARSERS: tuple[tuple[str, Parser], ...] = (
    ("services", parse_services_json),
    ("startup-commands", parse_startup_commands_json),
    ("run-keys", parse_run_keys_text),
    ("scheduled-tasks", parse_scheduled_tasks_csv),
)


def analyze_persistence(
    runtime: RuntimePaths, case_id: str, commit: bool = False
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    context = _load_context(runtime, case_id)
    result = _build_preview(case_id, context)
    if commit:
        _commit_result(case_dir, case_id, result)
    return _sanitize_response(_public_result(result))


def analyze_persistence_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_ids: tuple[str, ...],
    indicator_hints: tuple[dict[str, str], ...] = (),
) -> dict[str, Any]:
    if not evidence_ids or len(evidence_ids) > MAX_RUNTIME_EVIDENCE:
        raise ValueError("evidence_ids must contain between 1 and 8 items")
    if len(evidence_ids) != len(set(evidence_ids)):
        raise ValueError("evidence_ids must be unique")
    normalized_hints = _normalize_indicator_hints(indicator_hints)

    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise PersistenceAnalysisNotFound(f"Case not found: {case_id}")
    selected = _scoped_persistence_evidence(runtime, case_id, evidence_ids)

    records: list[dict[str, Any]] = []
    coverage: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    for evidence in selected:
        evidence_id = str(evidence.get("evidence_id") or "")
        source_type = str(evidence.get("source_type") or "")
        source_path = Path(str(evidence.get("stored_abs_path") or ""))
        if not source_path.is_file():
            raise PersistenceAnalysisNotFound(
                f"Evidence file is unavailable: {evidence_id}"
            )
        bounded = read_bounded_utf8_lines(
            source_path,
            max_bytes=MAX_RUNTIME_BYTES_PER_EVIDENCE,
            max_lines=MAX_RUNTIME_LINES_PER_EVIDENCE,
        )
        limitations = list(bounded.limitations)
        parser_status = "parsed"
        parsed_records: list[dict[str, Any]] = []
        parser = EVIDENCE_PARSERS[source_type]
        try:
            parsed_records = parser("\n".join(bounded.lines), evidence_id)
        except ValueError:
            parser_status = "blocked"
            if "parser_failed" not in limitations:
                limitations.append("parser_failed")
            blockers.append(
                _blocker(
                    "persistence_parse_failed",
                    "Requested persistence Evidence could not be parsed safely.",
                    [evidence_id],
                )
            )

        record_truncated = len(parsed_records) > MAX_RUNTIME_RECORDS_PER_EVIDENCE
        if record_truncated:
            limitations.append("record_limit_reached")
        retained = parsed_records[:MAX_RUNTIME_RECORDS_PER_EVIDENCE]
        if parser_status == "parsed" and not retained:
            parser_status = "empty"
            blockers.append(
                _blocker(
                    "empty_persistence_evidence",
                    "Requested persistence Evidence produced no canonical records.",
                    [evidence_id],
                    severity="info",
                )
            )
        for record_index, record in enumerate(retained, start=1):
            normalized_record = dict(record)
            normalized_record["record_index"] = record_index
            normalized_record["record_uid"] = _stable_id(
                "PREC",
                evidence_id,
                source_type,
                str(record_index),
                str(record.get("kind") or ""),
                str(record.get("name") or ""),
                str(record.get("command") or ""),
            )
            records.append(normalized_record)
        coverage.append(
            {
                "evidence_id": evidence_id,
                "source_type": source_type,
                "byte_size": bounded.byte_size,
                "bytes_read": bounded.bytes_read,
                "byte_truncated": bounded.byte_truncated,
                "lines_scanned": len(bounded.lines),
                "line_truncated": bounded.line_truncated,
                "parsed_record_count": len(retained),
                "record_truncated": record_truncated,
                "parser_status": parser_status,
                "scan_complete": (
                    bounded.scan_complete
                    and not record_truncated
                    and parser_status != "blocked"
                ),
                "limitations": limitations,
            }
        )

    matches = _scoped_indicator_matches(records, normalized_hints)
    hypotheses = [
        hypothesis
        for record in records
        if (hypothesis := _scoped_heuristic_hypothesis(record)) is not None
    ]
    if records and not matches and normalized_hints:
        blockers.append(
            _blocker(
                "no_indicator_match",
                "No requested indicator was observed in the parsed persistence scope.",
                [item["evidence_id"] for item in coverage],
                severity="info",
            )
        )
    return {
        "case_id": case_id,
        "requested_evidence_ids": list(evidence_ids),
        "consumed_evidence_ids": [item["evidence_id"] for item in coverage],
        "indicator_hints": normalized_hints,
        "coverage": coverage,
        "matches": matches,
        "hypotheses": hypotheses,
        "blockers": blockers,
        "summary": {
            "input_evidence_count": len(selected),
            "parsed_record_count": len(records),
            "match_count": len(matches),
            "hypothesis_count": len(hypotheses),
            "blocker_count": len(blockers),
        },
    }


def _scoped_persistence_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_ids: tuple[str, ...],
) -> list[dict[str, Any]]:
    try:
        evidence_items = list_evidence(runtime, case_id)
    except CaseReadNotFound as exc:
        raise PersistenceAnalysisNotFound(str(exc)) from exc
    by_id = {
        str(item.get("evidence_id") or ""): item
        for item in evidence_items
    }
    selected: list[dict[str, Any]] = []
    for evidence_id in evidence_ids:
        item = by_id.get(evidence_id)
        if item is None:
            raise PersistenceAnalysisNotFound(
                f"Requested persistence Evidence is unavailable: {evidence_id}"
            )
        if item.get("source_type") not in PERSISTENCE_SOURCE_TYPES:
            raise ValueError(
                "Requested Evidence is not a canonical persistence source type"
            )
        selected.append(item)
    return selected


def _normalize_indicator_hints(
    indicator_hints: tuple[dict[str, str], ...],
) -> list[dict[str, str]]:
    if len(indicator_hints) > MAX_RUNTIME_INDICATORS:
        raise ValueError("indicator_hints must contain at most 16 items")
    normalized: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for raw in indicator_hints:
        indicator_id = str(raw.get("indicator_id") or "")
        kind = str(raw.get("kind") or "")
        value = str(raw.get("value") or "")
        if (
            not indicator_id
            or indicator_id != indicator_id.strip()
            or len(indicator_id) > 64
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", indicator_id)
        ):
            raise ValueError("indicator_id must be a bounded stable identifier")
        if indicator_id in seen_ids:
            raise ValueError("indicator_id values must be unique")
        seen_ids.add(indicator_id)
        if kind not in PERSISTENCE_INDICATOR_KINDS:
            raise ValueError("indicator kind is unsupported")
        canonical = canonical_persistence_indicator_value(kind, value)
        if canonical != value:
            raise ValueError("indicator value must be canonical")
        normalized.append(
            {
                "indicator_id": indicator_id,
                "kind": kind,
                "value": canonical,
            }
        )
    return normalized


def canonical_persistence_indicator_value(kind: str, value: str) -> str:
    if not value or value != value.strip():
        raise ValueError("indicator value must be canonical")
    if kind == "ipv4":
        try:
            parsed = ipaddress.ip_address(value)
        except ValueError as exc:
            raise ValueError("indicator value must be canonical") from exc
        if parsed.version != 4:
            raise ValueError("indicator value must be canonical")
        return str(parsed)
    if kind == "domain":
        if value != value.lower() or len(value) > 253 or "." not in value:
            raise ValueError("indicator value must be canonical")
        labels = value.split(".")
        if any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in labels
        ):
            raise ValueError("indicator value must be canonical")
        if labels[-1] in _NON_DOMAIN_SUFFIXES:
            raise ValueError("indicator value must be canonical")
        return value
    if kind == "process_name":
        if value != value.lower() or not _PROCESS_NAME_RE.fullmatch(value):
            raise ValueError("indicator value must be canonical")
        return value
    if kind == "sha256":
        if value != value.lower() or not _SHA256_RE.fullmatch(value):
            raise ValueError("indicator value must be canonical")
        return value
    raise ValueError("indicator value must be canonical")


def _scoped_indicator_matches(
    records: list[dict[str, Any]],
    indicator_hints: list[dict[str, str]],
) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        values = _record_indicator_values(record)
        for hint in indicator_hints:
            if hint["value"] not in values[hint["kind"]]:
                continue
            match_id = _stable_id(
                "PMATCH",
                str(record["record_uid"]),
                hint["indicator_id"],
                hint["kind"],
                hint["value"],
            )
            if match_id in seen:
                continue
            seen.add(match_id)
            matches.append(
                {
                    "match_id": match_id,
                    "indicator_id": hint["indicator_id"],
                    "indicator_kind": hint["kind"],
                    "indicator_value": hint["value"],
                    "observed_exact": True,
                    "indicator_is_query_hint": True,
                    "evidence_refs": [record["evidence_id"]],
                    "record_anchor": _scoped_record_anchor(record),
                    "advisory": True,
                    "confirmed_fact": False,
                }
            )
    return matches


def _record_indicator_values(record: dict[str, Any]) -> dict[str, set[str]]:
    text = f"{record.get('command', '')} {record.get('path', '')}"
    ipv4s: set[str] = set()
    for candidate in _IPV4_CANDIDATE_RE.findall(text):
        try:
            parsed = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if parsed.version == 4:
            ipv4s.add(str(parsed))
    domains = {
        token.lower()
        for token in _DOMAIN_TOKEN_RE.findall(text)
        if token.rsplit(".", 1)[-1].lower() not in _NON_DOMAIN_SUFFIXES
    }
    process_name = ntpath.basename(str(record.get("path") or "")).lower()
    process_names = {process_name} if _PROCESS_NAME_RE.fullmatch(process_name) else set()
    sha256s = {token.lower() for token in _SHA256_TOKEN_RE.findall(text)}
    return {
        "ipv4": ipv4s,
        "domain": domains,
        "process_name": process_names,
        "sha256": sha256s,
    }


def _scoped_heuristic_hypothesis(
    record: dict[str, Any],
) -> dict[str, Any] | None:
    reasons = _heuristic_reasons(record)
    if not reasons:
        return None
    return {
        "hypothesis_id": _stable_id(
            "HYP-PERSIST",
            str(record["record_uid"]),
            *reasons,
        ),
        "type": "heuristic_suspicious_persistence",
        "severity": "medium",
        "reason_codes": reasons,
        "evidence_refs": [record["evidence_id"]],
        "record_anchor": _scoped_record_anchor(record),
        "advisory": True,
        "confirmed_fact": False,
    }


def _scoped_record_anchor(record: dict[str, Any]) -> dict[str, Any]:
    kind = str(record.get("kind") or "")
    location = str(record.get("location") or "")
    executable_name = ntpath.basename(str(record.get("path") or "")).lower()
    entry_name = str(record.get("name") or "")
    if kind == "scheduled_task":
        entry_name = ntpath.basename(entry_name.rstrip("\\/"))
    run_once = kind == "run_key" and "runonce" in location.lower()
    return {
        "evidence_id": str(record.get("evidence_id") or ""),
        "source_type": str(record.get("source") or ""),
        "record_index": int(record.get("record_index") or 0),
        "record_uid": str(record.get("record_uid") or ""),
        "persistence_kind": kind,
        "entry_name": entry_name,
        "executable_name": executable_name,
        "location_class": (
            "runonce_registry"
            if run_once
            else "run_registry"
            if kind == "run_key"
            else kind
        ),
        "run_once": run_once,
    }


def _load_context(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    try:
        graph = read_graph(runtime, case_id)
        evidence = list_evidence(runtime, case_id)
        commands = list_commands(runtime, case_id)
    except CaseReadNotFound as exc:
        raise PersistenceAnalysisNotFound(str(exc)) from exc

    records: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    parsed_input_count = 0

    for item in evidence:
        parser = EVIDENCE_PARSERS.get(item.get("source_type", ""))
        if parser is None:
            continue
        parsed_input_count += 1
        path = Path(item.get("stored_abs_path", ""))
        if not path.is_file():
            blockers.append(
                _blocker(
                    "missing_persistence_evidence_file",
                    f"Persistence Evidence 文件不存在: {item['evidence_id']}",
                    [item["evidence_id"]],
                )
            )
            continue
        _extend_records(records, blockers, parser, path, item["evidence_id"])

    for command in commands:
        if command.get("generated_by") != "windows_quick_triage":
            continue
        parser = _parser_for_command(command)
        if parser is None:
            continue
        parsed_input_count += 1
        path = Path(command.get("stdout_abs_path", ""))
        evidence_id = command.get("evidence_id") or command.get("command_id", "")
        if not path.is_file():
            blockers.append(
                _blocker(
                    "missing_persistence_command_stdout",
                    f"Quick Triage persistence stdout 文件不存在: {command['command_id']}",
                    [evidence_id],
                )
            )
            continue
        _extend_records(records, blockers, parser, path, evidence_id)

    if parsed_input_count == 0:
        blockers.append(
            _blocker(
                "missing_persistence_evidence",
                "当前案件缺少 Windows persistence Evidence；请先运行 Windows Quick Triage 或导入 persistence fixture。",
                [],
                severity="warning",
            )
        )

    return {
        "records": records,
        "blockers": blockers,
        "known_clues": _known_clues(graph["nodes"]),
    }


def _build_preview(case_id: str, context: dict[str, Any]) -> dict[str, Any]:
    matches_by_id: dict[str, dict[str, Any]] = {}
    hypotheses_by_id: dict[str, dict[str, Any]] = {}
    blockers = list(context["blockers"])

    for record in context["records"]:
        record_matches = _confirmed_matches_for_record(record, context["known_clues"])
        if record_matches:
            for match in record_matches:
                matches_by_id[match["match_id"]] = match
            continue
        hypothesis = _heuristic_hypothesis(record)
        if hypothesis is not None:
            hypotheses_by_id[hypothesis["hypothesis_id"]] = hypothesis

    matches = sorted(matches_by_id.values(), key=lambda item: item["match_id"])
    hypotheses = sorted(hypotheses_by_id.values(), key=lambda item: item["hypothesis_id"])

    if context["records"] and not matches:
        blockers.append(
            _blocker(
                "no_confirmed_persistence_match",
                "Persistence Evidence 已解析，但未发现与现有 Graph ClueNode / ProcessNode 精确匹配的 confirmed persistence 项。",
                _ordered_unique(record["evidence_id"] for record in context["records"]),
                severity="info",
            )
        )

    return {
        "case_id": case_id,
        "matches": matches,
        "hypotheses": hypotheses,
        "blockers": blockers,
        "committed": False,
        "created_node_ids": [],
        "created_edge_ids": [],
        "audit_id": None,
    }


def _commit_result(case_dir: Path, case_id: str, result: dict[str, Any]) -> None:
    matches = [match for match in result["matches"] if match.get("confidence") == "high"]
    if not matches:
        return

    nodes = [_node_for_match(match) for match in matches]
    edges = [_edge_for_match(match) for match in matches]
    graph = upsert_graph_records(case_dir, case_id, nodes, edges)
    audit_id = append_audit_event(
        case_dir,
        "persistence_analysis.committed",
        {
            "case_id": case_id,
            "match_count": len(matches),
            "created_node_ids": [node["node_id"] for node in graph["nodes"]],
            "created_edge_ids": [edge["edge_id"] for edge in graph["edges"]],
            "evidence_refs": _ordered_unique(match["evidence_id"] for match in matches),
            "matches": [
                {
                    "kind": match["kind"],
                    "name": match["name"],
                    "matched_value": match["matched_value"],
                    "matched_node_id": match["matched_node_id"],
                    "evidence_id": match["evidence_id"],
                }
                for match in matches
            ],
        },
    )
    result["committed"] = True
    result["created_node_ids"] = [node["node_id"] for node in graph["nodes"]]
    result["created_edge_ids"] = [edge["edge_id"] for edge in graph["edges"]]
    result["audit_id"] = audit_id


def _extend_records(
    records: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    parser: Parser,
    path: Path,
    evidence_id: str,
) -> None:
    try:
        parsed = parser(path.read_text(encoding="utf-8", errors="replace"), evidence_id)
    except ValueError as exc:
        blockers.append(
            _blocker(
                "persistence_parse_failed",
                f"Persistence Evidence 解析失败: {evidence_id}: {exc}",
                [evidence_id],
            )
        )
        return
    if not parsed:
        blockers.append(
            _blocker(
                "empty_persistence_evidence",
                f"Persistence Evidence 未解析出记录: {evidence_id}",
                [evidence_id],
                severity="info",
            )
        )
        return
    records.extend(parsed)


def _parser_for_command(command: dict[str, Any]) -> Parser | None:
    command_id = str(command.get("command_id", "")).lower()
    for marker, parser in COMMAND_STEP_PARSERS:
        if marker in command_id:
            return parser
    return None


def _known_clues(nodes: list[dict[str, Any]]) -> list[dict[str, str]]:
    clues: list[dict[str, str]] = []
    for node in nodes:
        label = str(node.get("label", "")).strip()
        if not label:
            continue
        if node.get("node_type") == "ClueNode":
            clues.append(
                {
                    "node_id": node["node_id"],
                    "node_type": node["node_type"],
                    "label": label,
                    "value": label.lower(),
                    "match_type": "ioc",
                }
            )
        elif node.get("node_type") == "ProcessNode" and _node_evidence_ids(node):
            clues.append(
                {
                    "node_id": node["node_id"],
                    "node_type": node["node_type"],
                    "label": label,
                    "value": label.lower(),
                    "match_type": "process",
                }
            )
    return clues


def _confirmed_matches_for_record(
    record: dict[str, Any], known_clues: list[dict[str, str]]
) -> list[dict[str, Any]]:
    searchable = f"{record.get('command', '')} {record.get('path', '')}".lower()
    matches: list[dict[str, Any]] = []
    for clue in known_clues:
        value = clue["value"]
        if not value or value not in searchable:
            continue
        match_id = _stable_id(
            "PERSIST",
            record["kind"],
            record["location"],
            record["name"],
            clue["node_id"],
        )
        matches.append(
            {
                "match_id": match_id,
                "confidence": "high",
                "kind": record["kind"],
                "name": record["name"],
                "command": record["command"],
                "path": record["path"],
                "user": record["user"],
                "location": record["location"],
                "evidence_id": record["evidence_id"],
                "matched_value": clue["label"],
                "matched_node_id": clue["node_id"],
                "matched_node_type": clue["node_type"],
                "match_type": clue["match_type"],
                "graph_node_id": _stable_id(
                    "NODE-PERSIST",
                    record["kind"],
                    record["location"],
                    record["name"],
                    record["command"],
                ),
                "graph_edge_id": _stable_id(
                    "EDGE-PERSIST",
                    record["kind"],
                    record["location"],
                    record["name"],
                    clue["node_id"],
                ),
            }
        )
    return matches


def _heuristic_hypothesis(record: dict[str, Any]) -> dict[str, Any] | None:
    reasons = _heuristic_reasons(record)
    if not reasons:
        return None
    return {
        "hypothesis_id": _stable_id(
            "HYP-PERSIST",
            record["kind"],
            record["location"],
            record["name"],
            record["command"],
        ),
        "type": "heuristic_suspicious_persistence",
        "severity": "medium",
        "message": f"{record['kind']} {record['name']} has suspicious persistence signals: {', '.join(reasons)}",
        "evidence_refs": [record["evidence_id"]],
        "record": record,
        "reasons": reasons,
    }


def _heuristic_reasons(record: dict[str, Any]) -> list[str]:
    text = f"{record.get('command', '')} {record.get('path', '')} {record.get('location', '')}".lower()
    reasons: list[str] = []
    if any(marker in text for marker in ("\\appdata\\", "\\temp\\", "\\programdata\\")):
        reasons.append("user_writable_path")
    if record.get("kind") == "scheduled_task" and record.get("user", "").lower() == "system" and "\\users\\" in text:
        reasons.append("system_task_user_path")
    if record.get("kind") == "run_key" and "runonce" in text:
        reasons.append("runonce_entry")
    if "svhost.exe" in text:
        reasons.append("system_name_typo")
    return _ordered_unique(reasons)


def _node_for_match(match: dict[str, Any]) -> dict[str, Any]:
    return {
        "node_id": match["graph_node_id"],
        "node_type": "PersistenceNode",
        "label": match["name"] or match["kind"],
        "status": "active",
        "properties": {
            "evidence_ids": [match["evidence_id"]],
            "persistence_analysis": {
                "confidence": match["confidence"],
                "kind": match["kind"],
                "command": match["command"],
                "path": match["path"],
                "location": match["location"],
                "matched_value": match["matched_value"],
                "match_type": match["match_type"],
            },
        },
    }


def _edge_for_match(match: dict[str, Any]) -> dict[str, Any]:
    edge_type = (
        "persistence_references_ioc"
        if match["match_type"] == "ioc"
        else "persistence_references_suspicious_process"
    )
    return {
        "edge_id": match["graph_edge_id"],
        "source_node_id": match["graph_node_id"],
        "target_node_id": match["matched_node_id"],
        "edge_type": edge_type,
        "evidence_id": match["evidence_id"],
    }


def _node_evidence_ids(node: dict[str, Any]) -> list[str]:
    properties = node.get("properties", {})
    if not isinstance(properties, dict):
        return []
    values = properties.get("evidence_ids", [])
    if not isinstance(values, list):
        return []
    return [value for value in values if isinstance(value, str) and value]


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


def _public_result(result: dict[str, Any]) -> dict[str, Any]:
    return dict(result)


def _stable_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha1("|".join(str(part) for part in parts).encode("utf-8")).hexdigest()
    return f"{prefix}-{digest[:16].upper()}"


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _sanitize_response(value: Any) -> Any:
    secret_value = os.environ.get("MiniMax_API_KEY", "")
    blocked = ["MiniMax_API_KEY"]
    if secret_value:
        blocked.append(secret_value)
    return _replace_blocked_strings(value, blocked)


def _replace_blocked_strings(value: Any, blocked: list[str]) -> Any:
    if isinstance(value, dict):
        return {
            _replace_blocked_strings(key, blocked): _replace_blocked_strings(item, blocked)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_replace_blocked_strings(item, blocked) for item in value]
    if isinstance(value, str):
        text = value
        for blocked_value in blocked:
            text = text.replace(blocked_value, "[secret]")
        return text
    return value
