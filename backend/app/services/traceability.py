from __future__ import annotations

import os
from typing import Any, Iterable

from app.core.paths import RuntimePaths
from app.services.case_read import (
    CaseReadNotFound,
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)


class TraceabilityNotFound(FileNotFoundError):
    """Raised when a traceability anchor cannot be found."""


def build_edge_traceability(runtime: RuntimePaths, case_id: str, edge_id: str) -> dict[str, Any]:
    context = _load_context(runtime, case_id)
    edge = context["edges_by_id"].get(edge_id)
    if edge is None:
        raise TraceabilityNotFound(f"Graph edge not found: {edge_id}")

    source_node = context["nodes_by_id"].get(edge["source_node_id"])
    target_node = context["nodes_by_id"].get(edge["target_node_id"])
    audit_events = _audit_for_anchor(
        context["audit_events"],
        edge_id,
        _edge_node_ids(edge),
        [edge.get("evidence_id", "")],
    )
    evidence_ids = _edge_supporting_evidence_ids(edge, source_node, target_node, audit_events)
    supporting_evidence = _records_for_ids(context["evidence_by_id"], evidence_ids)
    related_commands = _related_commands(context["commands"], supporting_evidence, evidence_ids)
    related_tasks = _related_tasks(
        context["tasks"],
        supporting_evidence,
        related_commands,
        evidence_ids,
    )

    response = {
        "case_id": case_id,
        "anchor": {"type": "edge", "id": edge_id},
        "edge": edge,
        "source_node": source_node or {},
        "target_node": target_node or {},
        "supporting_evidence": supporting_evidence,
        "related_commands": related_commands,
        "related_tasks": related_tasks,
        "audit_events": audit_events,
        "confirmed_facts": _confirmed_facts_for_edge(
            edge,
            source_node,
            target_node,
            supporting_evidence,
            related_commands,
            audit_events,
        ),
        "hypotheses": _hypotheses_for_edge(edge, source_node, target_node),
        "deterministic_explanation": _edge_explanation(
            edge,
            source_node,
            target_node,
            supporting_evidence,
        ),
    }
    return _sanitize_response(response)


def build_evidence_traceability(
    runtime: RuntimePaths, case_id: str, evidence_id: str
) -> dict[str, Any]:
    context = _load_context(runtime, case_id)
    evidence = context["evidence_by_id"].get(evidence_id)
    if evidence is None:
        raise TraceabilityNotFound(f"Evidence not found: {evidence_id}")

    related_edges = [
        edge
        for edge in context["edges"]
        if _edge_mentions_evidence(edge, evidence_id, context["nodes_by_id"])
    ]
    related_node_ids = _ordered_unique(
        node_id
        for edge in related_edges
        for node_id in (edge["source_node_id"], edge["target_node_id"])
    )
    related_nodes = _records_for_ids(context["nodes_by_id"], related_node_ids)
    related_commands = [
        command
        for command in context["commands"]
        if command.get("evidence_id") == evidence_id
        or evidence.get("related_command_id") == command.get("command_id")
    ]
    related_tasks = [
        task
        for task in context["tasks"]
        if task.get("related_evidence_id") == evidence_id
        or evidence.get("related_task_id") == task.get("task_id")
        or any(command.get("task_id") == task.get("task_id") for command in related_commands)
    ]
    audit_events = _audit_for_anchor(context["audit_events"], evidence_id, [], [evidence_id])

    response = {
        "case_id": case_id,
        "anchor": {"type": "evidence", "id": evidence_id},
        "evidence": evidence,
        "related_edges": related_edges,
        "related_nodes": related_nodes,
        "related_commands": related_commands,
        "related_tasks": related_tasks,
        "audit_events": audit_events,
        "confirmed_facts": _confirmed_facts_for_evidence(
            evidence,
            related_edges,
            related_commands,
            audit_events,
        ),
        "hypotheses": _hypotheses_for_evidence(related_edges, related_nodes),
        "deterministic_explanation": _evidence_explanation(evidence, related_edges),
    }
    return _sanitize_response(response)


def _load_context(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    try:
        graph = read_graph(runtime, case_id)
        evidence = list_evidence(runtime, case_id)
        commands = list_commands(runtime, case_id)
        tasks = list_tasks(runtime, case_id)
        audit_events = list_audit_events(runtime, case_id)
    except CaseReadNotFound as exc:
        raise TraceabilityNotFound(str(exc)) from exc

    nodes = graph["nodes"]
    edges = graph["edges"]
    return {
        "nodes": nodes,
        "edges": edges,
        "evidence": evidence,
        "commands": commands,
        "tasks": tasks,
        "audit_events": audit_events,
        "nodes_by_id": {node["node_id"]: node for node in nodes},
        "edges_by_id": {edge["edge_id"]: edge for edge in edges},
        "evidence_by_id": {item["evidence_id"]: item for item in evidence},
    }


def _edge_supporting_evidence_ids(
    edge: dict[str, Any],
    source_node: dict[str, Any] | None,
    target_node: dict[str, Any] | None,
    audit_events: list[dict[str, Any]],
) -> list[str]:
    values: list[str] = [
        edge.get("evidence_id", ""),
        *_node_evidence_ids(source_node),
        *_node_evidence_ids(target_node),
    ]
    for event in audit_events:
        values.extend(_audit_evidence_ids(event))
    return _ordered_unique(values)


def _records_for_ids(records_by_id: dict[str, dict[str, Any]], ids: Iterable[str]) -> list[dict[str, Any]]:
    return [records_by_id[item_id] for item_id in ids if item_id in records_by_id]


def _related_commands(
    commands: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    evidence_ids: Iterable[str],
) -> list[dict[str, Any]]:
    evidence_id_set = {item for item in evidence_ids if item}
    related_command_ids = {
        item.get("related_command_id")
        for item in evidence
        if item.get("related_command_id")
    }
    return [
        command
        for command in commands
        if command.get("evidence_id") in evidence_id_set
        or command.get("command_id") in related_command_ids
    ]


def _related_tasks(
    tasks: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    commands: list[dict[str, Any]],
    evidence_ids: Iterable[str],
) -> list[dict[str, Any]]:
    evidence_id_set = {item for item in evidence_ids if item}
    related_task_ids = {
        item.get("related_task_id")
        for item in evidence
        if item.get("related_task_id")
    } | {command.get("task_id") for command in commands if command.get("task_id")}
    return [
        task
        for task in tasks
        if task.get("related_evidence_id") in evidence_id_set
        or task.get("task_id") in related_task_ids
    ]


def _audit_for_anchor(
    audit_events: list[dict[str, Any]],
    anchor_id: str,
    node_ids: Iterable[str],
    evidence_ids: Iterable[str],
) -> list[dict[str, Any]]:
    node_id_set = {item for item in node_ids if item}
    evidence_id_set = {item for item in evidence_ids if item}
    related: list[dict[str, Any]] = []
    for event in audit_events:
        details = event.get("details", {})
        audit_evidence_ids = set(_audit_evidence_ids(event))
        audit_edge_ids = set(_list_strings(details.get("created_edge_ids")))
        audit_node_ids = set(_list_strings(details.get("created_node_ids")))
        if (
            event.get("target") == anchor_id
            or anchor_id in audit_edge_ids
            or anchor_id in audit_node_ids
            or anchor_id in audit_evidence_ids
            or bool(node_id_set & audit_node_ids)
            or bool(evidence_id_set & audit_evidence_ids)
        ):
            related.append(event)
    return related


def _confirmed_facts_for_edge(
    edge: dict[str, Any],
    source_node: dict[str, Any] | None,
    target_node: dict[str, Any] | None,
    evidence: list[dict[str, Any]],
    commands: list[dict[str, Any]],
    audit_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    evidence_ids = [item["evidence_id"] for item in evidence]
    if edge.get("evidence_id"):
        facts.append(
            _fact(
                "edge_confirmed_by_evidence",
                f"Graph edge {edge['edge_id']} has Evidence ID {edge['evidence_id']}.",
                [edge["evidence_id"]],
                {"edge_type": edge["edge_type"]},
            )
        )
    for node in (source_node, target_node):
        node_evidence_ids = _node_evidence_ids(node)
        if node and node_evidence_ids:
            facts.append(
                _fact(
                    "node_supported_by_evidence",
                    f"Graph node {node['node_id']} has supporting Evidence IDs.",
                    node_evidence_ids,
                    {"node_type": node["node_type"], "label": node["label"]},
                )
            )
    for command in commands:
        if command.get("evidence_id"):
            facts.append(
                _fact(
                    "command_created_evidence",
                    f"Command {command['command_id']} is linked to Evidence {command['evidence_id']}.",
                    [command["evidence_id"]],
                    {"command_id": command["command_id"], "exit_code": command.get("exit_code")},
                )
            )
    if audit_events:
        facts.append(
            _fact(
                "audit_events_linked",
                f"{len(audit_events)} Audit Events reference this traceability anchor.",
                evidence_ids,
                {"audit_ids": [event["audit_id"] for event in audit_events]},
            )
        )
    return facts


def _confirmed_facts_for_evidence(
    evidence: dict[str, Any],
    related_edges: list[dict[str, Any]],
    related_commands: list[dict[str, Any]],
    audit_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    evidence_id = evidence["evidence_id"]
    facts = [
        _fact(
            "evidence_exists",
            f"Evidence {evidence_id} exists with SHA256 {evidence['sha256']}.",
            [evidence_id],
            {
                "source_type": evidence["source_type"],
                "stored_rel_path": evidence["stored_rel_path"],
            },
        )
    ]
    confirmed_edges = [edge for edge in related_edges if edge.get("evidence_id")]
    if confirmed_edges:
        facts.append(
            _fact(
                "evidence_supports_edges",
                f"Evidence {evidence_id} supports {len(confirmed_edges)} Graph edges.",
                [evidence_id],
                {"edge_ids": [edge["edge_id"] for edge in confirmed_edges]},
            )
        )
    for command in related_commands:
        facts.append(
            _fact(
                "evidence_linked_command",
                f"Evidence {evidence_id} is linked to Command {command['command_id']}.",
                [evidence_id],
                {"command_id": command["command_id"]},
            )
        )
    if audit_events:
        facts.append(
            _fact(
                "evidence_linked_audit",
                f"Evidence {evidence_id} is referenced by {len(audit_events)} Audit Events.",
                [evidence_id],
                {"audit_ids": [event["audit_id"] for event in audit_events]},
            )
        )
    return facts


def _hypotheses_for_edge(
    edge: dict[str, Any],
    source_node: dict[str, Any] | None,
    target_node: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    hypotheses: list[dict[str, Any]] = []
    if not edge.get("evidence_id"):
        hypotheses.append(
            _hypothesis(
                "edge_without_evidence",
                f"Graph edge {edge['edge_id']} has no direct Evidence ID.",
                _ordered_unique([*_node_evidence_ids(source_node), *_node_evidence_ids(target_node)]),
                {"edge_type": edge["edge_type"]},
            )
        )
    for node in (source_node, target_node):
        if _is_hypothesis_node(node):
            hypotheses.append(
                _hypothesis(
                    "hypothesis_node",
                    f"Graph node {node['node_id']} remains {node['status']}.",
                    _node_evidence_ids(node),
                    {"node_type": node["node_type"], "label": node["label"]},
                )
            )
    return hypotheses


def _hypotheses_for_evidence(
    related_edges: list[dict[str, Any]],
    related_nodes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    hypotheses: list[dict[str, Any]] = []
    for edge in related_edges:
        if not edge.get("evidence_id"):
            hypotheses.append(
                _hypothesis(
                    "edge_without_evidence",
                    f"Related Graph edge {edge['edge_id']} has no direct Evidence ID.",
                    [],
                    {"edge_type": edge["edge_type"]},
                )
            )
    for node in related_nodes:
        if _is_hypothesis_node(node):
            hypotheses.append(
                _hypothesis(
                    "hypothesis_node",
                    f"Related Graph node {node['node_id']} remains {node['status']}.",
                    _node_evidence_ids(node),
                    {"node_type": node["node_type"], "label": node["label"]},
                )
            )
    return hypotheses


def _edge_explanation(
    edge: dict[str, Any],
    source_node: dict[str, Any] | None,
    target_node: dict[str, Any] | None,
    evidence: list[dict[str, Any]],
) -> str:
    source_label = source_node.get("label") if source_node else edge["source_node_id"]
    target_label = target_node.get("label") if target_node else edge["target_node_id"]
    evidence_ids = ", ".join(item["evidence_id"] for item in evidence) or "no Evidence ID"
    return (
        f"Graph edge {edge['edge_id']} ({edge['edge_type']}) links "
        f"{source_label} to {target_label}. Evidence chain: {evidence_ids}."
    )


def _evidence_explanation(evidence: dict[str, Any], related_edges: list[dict[str, Any]]) -> str:
    edge_ids = ", ".join(edge["edge_id"] for edge in related_edges) or "no related Graph edge"
    return (
        f"Evidence {evidence['evidence_id']} ({evidence['source_type']}) has SHA256 "
        f"{evidence['sha256']} and relates to Graph edges: {edge_ids}."
    )


def _edge_mentions_evidence(
    edge: dict[str, Any], evidence_id: str, nodes_by_id: dict[str, dict[str, Any]]
) -> bool:
    if edge.get("evidence_id") == evidence_id:
        return True
    source_node = nodes_by_id.get(edge["source_node_id"])
    target_node = nodes_by_id.get(edge["target_node_id"])
    return evidence_id in _node_evidence_ids(source_node) or evidence_id in _node_evidence_ids(
        target_node
    )


def _edge_node_ids(edge: dict[str, Any]) -> list[str]:
    return _ordered_unique([edge.get("source_node_id", ""), edge.get("target_node_id", "")])


def _node_evidence_ids(node: dict[str, Any] | None) -> list[str]:
    if not node:
        return []
    properties = node.get("properties", {})
    if not isinstance(properties, dict):
        return []
    return _list_strings(properties.get("evidence_ids"))


def _audit_evidence_ids(event: dict[str, Any]) -> list[str]:
    details = event.get("details", {})
    if not isinstance(details, dict):
        return []
    values: list[str] = [
        _string_or_empty(details.get("evidence_id")),
        *_list_strings(details.get("evidence_ids")),
        *_list_strings(details.get("evidence_refs")),
    ]
    for match in details.get("matches", []):
        if isinstance(match, dict):
            values.extend(_list_strings(match.get("supporting_evidence_ids")))
    return _ordered_unique(values)


def _is_hypothesis_node(node: dict[str, Any] | None) -> bool:
    if not node:
        return False
    node_type = str(node.get("node_type", ""))
    status = str(node.get("status", "")).lower()
    return node_type in {"HypothesisNode", "QuestionNode"} or any(
        marker in status for marker in ("hypothesis", "unverified", "weak_supported", "blocked")
    )


def _fact(
    fact_type: str,
    title: str,
    evidence_ids: Iterable[str],
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "type": fact_type,
        "title": title,
        "evidence_ids": _ordered_unique(evidence_ids),
        "details": details or {},
    }


def _hypothesis(
    hypothesis_type: str,
    title: str,
    evidence_ids: Iterable[str],
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "type": hypothesis_type,
        "title": title,
        "evidence_ids": _ordered_unique(evidence_ids),
        "details": details or {},
    }


def _list_strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _string_or_empty(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text


def _ordered_unique(values: Iterable[str]) -> list[str]:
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
