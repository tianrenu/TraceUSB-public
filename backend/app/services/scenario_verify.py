from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_read import list_commands, list_evidence, list_tasks, read_graph
from app.services.cases import safe_case_dir
from app.services.linux_triage_analysis import analyze_linux_triage
from app.services.nat_trace import NatTraceOptions, run_nat_trace
from app.services.scenarios import load_builtin_scenario
from app.services.timeline import build_case_timeline
from app.services.web_log_analysis import analyze_web_logs


@dataclass(frozen=True)
class ScenarioVerifyOptions:
    scenario_id: str
    case_id: str | None = None
    keep_case: bool = False


def verify_scenario(
    runtime: RuntimePaths,
    scenario_dir: Path,
    options: ScenarioVerifyOptions,
) -> dict[str, Any]:
    resolved_scenario_dir = scenario_dir.resolve()
    golden = _load_golden(resolved_scenario_dir, options.scenario_id)
    case_id = options.case_id or _default_verification_case_id(options.scenario_id)
    case_dir = safe_case_dir(runtime, case_id)

    if not options.keep_case and "VERIFY" not in case_id.upper():
        raise ValueError("temporary scenario verification case_id must include VERIFY.")
    if options.scenario_id == "human-ai-field-ir-001":
        from app.services.human_ai_field_scenario import (
            verify_human_ai_field_scenario,
        )

        return verify_human_ai_field_scenario(
            runtime=runtime,
            scenario_dir=resolved_scenario_dir,
            scenario_id=options.scenario_id,
            case_id=case_id,
            keep_case=options.keep_case,
        )

    loaded = load_builtin_scenario(
        runtime=runtime,
        scenario_id=options.scenario_id,
        scenario_dir=resolved_scenario_dir,
        case_id=case_id,
        case_name=f"{options.scenario_id} verification",
        customer_name="Synthetic Lab",
    )
    summary = loaded["summary"]
    preview = run_nat_trace(
        runtime=runtime,
        case_id=case_id,
        options=NatTraceOptions(
            foreign_ioc=summary["foreign_ioc"],
            public_egress_ip=summary["public_egress_ip"],
            router_interface=summary["router_interface"],
            time_window_minutes=5,
            commit=False,
        ),
    )
    commit = run_nat_trace(
        runtime=runtime,
        case_id=case_id,
        options=NatTraceOptions(
            foreign_ioc=summary["foreign_ioc"],
            public_egress_ip=summary["public_egress_ip"],
            router_interface=summary["router_interface"],
            time_window_minutes=5,
            commit=True,
        ),
    )
    tasks = list_tasks(runtime, case_id)
    graph = read_graph(runtime, case_id)
    cross_type = _run_cross_type_verification(
        runtime=runtime,
        case_id=case_id,
        golden=golden,
    )

    assertions = _build_assertions(golden, loaded, preview, commit, tasks, graph)
    assertions.extend(cross_type["assertions"])
    status = "passed" if all(item["passed"] for item in assertions) else "failed"
    blocker_types = sorted({blocker["type"] for blocker in preview.get("blockers", [])})
    no_confirmed_edge = not _has_confirmed_downstream_edge(graph)
    evidence_source_types = {item["source_type"] for item in loaded["evidence"]}
    required_source_types_present = set(golden["evidence"]["required_source_types"]).issubset(
        evidence_source_types
    )
    nat_ambiguity_blocker = "ambiguous_downstream_hosts" in blocker_types

    audit_id = append_audit_event(
        case_dir,
        "scenario.verified",
        {
            "case_id": case_id,
            "scenario_id": options.scenario_id,
            "status": status,
            "nat_preview_match_count": len(preview.get("matches", [])),
            "nat_preview_blockers": blocker_types,
            "nat_commit_committed": commit.get("committed") is True,
            "nat_commit_blocker_committed": commit.get("blocker_committed") is True,
            "no_confirmed_downstream_host_edge": no_confirmed_edge,
            "keep_case": options.keep_case,
        },
    )

    result = {
        "scenario_id": options.scenario_id,
        "case_id": case_id,
        "status": status,
        "cleanup_completed": False,
        "verification_case_retained": options.keep_case,
        "loaded_evidence_count": len(loaded["evidence"]),
        "evidence_source_type_count": len(evidence_source_types),
        "required_source_types_present": required_source_types_present,
        "nat_preview_match_count": len(preview.get("matches", [])),
        "nat_preview_blockers": blocker_types,
        "nat_ambiguity_blocker": nat_ambiguity_blocker,
        "nat_commit_committed": commit.get("committed") is True,
        "nat_commit_blocker_committed": commit.get("blocker_committed") is True,
        "required_task_status_present": _required_task_status_present(golden, tasks),
        "no_confirmed_downstream_host_edge": no_confirmed_edge,
        **cross_type["result"],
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

    if not options.keep_case:
        shutil.rmtree(case_dir)
        result["cleanup_completed"] = True
        result["verification_case_retained"] = False

    result["evidence_lines"] = _evidence_lines(result)
    return result


def _load_golden(scenario_dir: Path, scenario_id: str) -> dict[str, Any]:
    golden_path = scenario_dir / "golden_assertions.json"
    if not golden_path.is_file():
        raise FileNotFoundError(f"golden_assertions.json not found for scenario: {scenario_id}")
    data = json.loads(golden_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("golden_assertions.json root must be an object.")
    return data


def _build_assertions(
    golden: dict[str, Any],
    loaded: dict[str, Any],
    preview: dict[str, Any],
    commit: dict[str, Any],
    tasks: list[dict[str, Any]],
    graph: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    preview_assertions = golden["nat_trace"]["preview"]
    commit_assertions = golden["nat_trace"]["commit"]
    negative_assertions = golden.get("negative_assertions", {})
    source_types = {item["source_type"] for item in loaded["evidence"]}
    blocker_types = {blocker["type"] for blocker in preview.get("blockers", [])}

    assertions = [
        _assertion(
            "scenario_id",
            loaded["scenario_id"],
            golden.get("scenario_id"),
            loaded["scenario_id"] == golden.get("scenario_id"),
        ),
        _assertion(
            "required_source_types",
            sorted(source_types),
            sorted(golden["evidence"]["required_source_types"]),
            set(golden["evidence"]["required_source_types"]).issubset(source_types),
        ),
        _assertion(
            "nat_preview_match_count",
            len(preview.get("matches", [])),
            preview_assertions["expected_match_count"],
            len(preview.get("matches", [])) == preview_assertions["expected_match_count"],
        ),
        _assertion(
            "nat_preview_confidence",
            sorted({match["confidence"] for match in preview.get("matches", [])}),
            [preview_assertions["expected_confidence"]],
            {match["confidence"] for match in preview.get("matches", [])}
            == {preview_assertions["expected_confidence"]},
        ),
        _assertion(
            "nat_preview_required_blockers",
            sorted(blocker_types),
            sorted(preview_assertions["required_blocker_types"]),
            set(preview_assertions["required_blocker_types"]).issubset(blocker_types),
        ),
        _assertion(
            "nat_commit_committed",
            commit.get("committed") is True,
            commit_assertions["expected_committed"],
            (commit.get("committed") is True) == commit_assertions["expected_committed"],
        ),
        _assertion(
            "nat_commit_blocker_committed",
            commit.get("blocker_committed") is True,
            commit_assertions["expected_blocker_committed"],
            (commit.get("blocker_committed") is True)
            == commit_assertions["expected_blocker_committed"],
        ),
        _assertion(
            "required_task_status",
            sorted({task["status"] for task in tasks}),
            commit_assertions["required_task_status"],
            _required_task_status_present(golden, tasks),
        ),
    ]
    if negative_assertions.get("no_confirmed_downstream_host_when_ambiguous"):
        assertions.append(
            _assertion(
                "no_confirmed_downstream_host_when_ambiguous",
                _has_confirmed_downstream_edge(graph),
                False,
                not _has_confirmed_downstream_edge(graph),
            )
        )
    return assertions


def _run_cross_type_verification(
    *,
    runtime: RuntimePaths,
    case_id: str,
    golden: dict[str, Any],
) -> dict[str, Any]:
    if not (
        isinstance(golden.get("web_log_analysis"), dict)
        or isinstance(golden.get("linux_triage_analysis"), dict)
    ):
        return {"assertions": [], "result": _empty_cross_type_result()}

    before_graph = read_graph(runtime, case_id)
    before_task_ids = {item["task_id"] for item in list_tasks(runtime, case_id)}
    before_command_ids = {item["command_id"] for item in list_commands(runtime, case_id)}
    before_evidence_ids = {item["evidence_id"] for item in list_evidence(runtime, case_id)}

    web_result: dict[str, Any] | None = None
    linux_result: dict[str, Any] | None = None
    if isinstance(golden.get("web_log_analysis"), dict):
        web_result = analyze_web_logs(runtime, case_id, commit=True, assume_year=2026)
    if isinstance(golden.get("linux_triage_analysis"), dict):
        linux_result = analyze_linux_triage(runtime, case_id, commit=True, assume_year=2026)

    web_timeline = build_case_timeline(runtime, case_id, ["web_event"])
    linux_timeline = build_case_timeline(runtime, case_id, ["linux_event"])
    after_graph = read_graph(runtime, case_id)
    after_task_ids = {item["task_id"] for item in list_tasks(runtime, case_id)}
    after_command_ids = {item["command_id"] for item in list_commands(runtime, case_id)}
    after_evidence_ids = {item["evidence_id"] for item in list_evidence(runtime, case_id)}

    web_hypothesis_not_confirmed = _web_hypothesis_not_confirmed(
        web_result,
        golden.get("web_log_analysis", {}),
    )
    linux_hypothesis_not_confirmed = _linux_hypothesis_not_confirmed(
        linux_result,
        golden.get("linux_triage_analysis", {}),
    )
    web_event_in_timeline = _timeline_has_evidence_event(web_timeline, "web_event")
    linux_event_in_timeline = _timeline_has_evidence_event(linux_timeline, "linux_event")
    no_confirmed_compromise = (
        not _has_confirmed_compromise(after_graph)
        and _graph_edge_types(before_graph) == _graph_edge_types(after_graph)
    )
    no_side_effect = (
        before_task_ids == after_task_ids
        and before_command_ids == after_command_ids
        and before_evidence_ids == after_evidence_ids
    )

    result = {
        "web_analysis_status": "committed" if _has_artifact(web_result) else "not_run",
        "web_hypothesis_not_confirmed": web_hypothesis_not_confirmed,
        "linux_analysis_status": "committed" if _has_artifact(linux_result) else "not_run",
        "linux_hypothesis_not_confirmed": linux_hypothesis_not_confirmed,
        "web_event_in_timeline": web_event_in_timeline,
        "linux_event_in_timeline": linux_event_in_timeline,
        "no_confirmed_compromise": no_confirmed_compromise,
        "analysis_no_graph_task_command_evidence_side_effect": no_side_effect,
    }
    assertions = [
        _assertion(
            "web_analysis_committed",
            result["web_analysis_status"],
            "committed",
            result["web_analysis_status"] == "committed"
            if isinstance(golden.get("web_log_analysis"), dict)
            else True,
        ),
        _assertion(
            "web_hypothesis_not_confirmed",
            web_hypothesis_not_confirmed,
            True,
            web_hypothesis_not_confirmed,
        ),
        _assertion(
            "linux_analysis_committed",
            result["linux_analysis_status"],
            "committed",
            result["linux_analysis_status"] == "committed"
            if isinstance(golden.get("linux_triage_analysis"), dict)
            else True,
        ),
        _assertion(
            "linux_hypothesis_not_confirmed",
            linux_hypothesis_not_confirmed,
            True,
            linux_hypothesis_not_confirmed,
        ),
        _assertion(
            "web_event_in_timeline",
            web_event_in_timeline,
            True,
            web_event_in_timeline,
        ),
        _assertion(
            "linux_event_in_timeline",
            linux_event_in_timeline,
            True,
            linux_event_in_timeline,
        ),
        _assertion(
            "no_confirmed_compromise",
            no_confirmed_compromise,
            True,
            no_confirmed_compromise,
        ),
        _assertion(
            "analysis_no_graph_task_command_evidence_side_effect",
            no_side_effect,
            True,
            no_side_effect,
        ),
    ]
    return {"assertions": assertions, "result": result}


def _empty_cross_type_result() -> dict[str, Any]:
    return {
        "web_analysis_status": "not_applicable",
        "web_hypothesis_not_confirmed": True,
        "linux_analysis_status": "not_applicable",
        "linux_hypothesis_not_confirmed": True,
        "web_event_in_timeline": False,
        "linux_event_in_timeline": False,
        "no_confirmed_compromise": True,
        "analysis_no_graph_task_command_evidence_side_effect": True,
    }


def _has_artifact(result: dict[str, Any] | None) -> bool:
    return isinstance(result, dict) and isinstance(result.get("artifact"), dict)


def _web_hypothesis_not_confirmed(
    result: dict[str, Any] | None,
    golden_section: dict[str, Any],
) -> bool:
    if not isinstance(result, dict):
        return not golden_section
    expected = set(golden_section.get("expected_hypothesis_types", []))
    correlations = result.get("correlations", [])
    observed = {
        str(item.get("hypothesis_type") or "")
        for item in correlations
        if isinstance(item, dict)
    }
    all_not_confirmed = all(
        item.get("advisory") is True and item.get("confirmed_fact") is False
        for item in correlations
        if isinstance(item, dict)
    )
    return expected.issubset(observed) and all_not_confirmed


def _linux_hypothesis_not_confirmed(
    result: dict[str, Any] | None,
    golden_section: dict[str, Any],
) -> bool:
    if not isinstance(result, dict):
        return not golden_section
    expected = set(golden_section.get("expected_hypothesis_types", []))
    hypotheses = result.get("hypotheses", [])
    observed = {
        str(item.get("hypothesis_type") or "")
        for item in hypotheses
        if isinstance(item, dict)
    }
    all_not_confirmed = all(
        item.get("advisory") is True and item.get("confirmed_fact") is False
        for item in hypotheses
        if isinstance(item, dict)
    )
    return expected.issubset(observed) and all_not_confirmed


def _timeline_has_evidence_event(timeline: dict[str, Any], kind: str) -> bool:
    return any(
        item.get("kind") == kind and item.get("evidence_ids")
        for item in timeline.get("events", [])
        if isinstance(item, dict)
    )


def _has_confirmed_compromise(graph: dict[str, list[dict[str, Any]]]) -> bool:
    for edge in graph.get("edges", []):
        if str(edge.get("edge_type") or "").lower() == "confirmed_compromise":
            return True
    for node in graph.get("nodes", []):
        label = str(node.get("label") or "").lower()
        node_type = str(node.get("node_type") or "").lower()
        if "confirmed compromise" in label or node_type == "confirmedcompromisenode":
            return True
    return False


def _graph_edge_types(graph: dict[str, list[dict[str, Any]]]) -> list[str]:
    return sorted(str(edge.get("edge_type") or "") for edge in graph.get("edges", []))


def _assertion(name: str, actual: Any, expected: Any, passed: bool) -> dict[str, Any]:
    return {
        "name": name,
        "passed": bool(passed),
        "expected": expected,
        "actual": actual,
    }


def _required_task_status_present(golden: dict[str, Any], tasks: list[dict[str, Any]]) -> bool:
    required_status = golden["nat_trace"]["commit"]["required_task_status"]
    return any(task["status"] == required_status for task in tasks)


def _has_confirmed_downstream_edge(graph: dict[str, list[dict[str, Any]]]) -> bool:
    return any(
        edge.get("edge_type") == "router_nat_maps_to_downstream_host"
        for edge in graph.get("edges", [])
    )


def _default_verification_case_id(scenario_id: str) -> str:
    today = datetime.now().strftime("%Y%m%d")
    safe_scenario = "".join(
        character if character.isalnum() else "-" for character in scenario_id
    )
    safe_scenario = "-".join(part for part in safe_scenario.split("-") if part)
    return f"CASE-{today}-VERIFY-{safe_scenario}-{uuid4().hex[:8]}"


def _evidence_lines(result: dict[str, Any]) -> list[str]:
    lines = [
        f"scenario_id={result['scenario_id']}",
        f"case_id={result['case_id']}",
        f"evidence_source_type_count={result['evidence_source_type_count']}",
        f"nat_preview_match_count={result['nat_preview_match_count']}",
        f"nat_preview_blockers={','.join(result['nat_preview_blockers'])}",
        f"nat_commit_committed={result['nat_commit_committed']}",
        f"nat_commit_blocker_committed={result['nat_commit_blocker_committed']}",
        f"no_confirmed_downstream_host_edge={result['no_confirmed_downstream_host_edge']}",
        f"cleanup_completed={result['cleanup_completed']}",
        f"verify_status={result['status']}",
    ]
    if result["scenario_id"] == "multi-hop-trace-003":
        lines.extend(
            [
                f"trace003_verify_status={result['status']}",
                f"trace003_required_source_types_present={result['required_source_types_present']}",
                f"trace003_nat_ambiguity_blocker={result['nat_ambiguity_blocker']}",
                f"trace003_nat_no_confirmed_downstream_edge={result['no_confirmed_downstream_host_edge']}",
                f"trace003_web_analysis_status={result['web_analysis_status']}",
                f"trace003_web_hypothesis_not_confirmed={result['web_hypothesis_not_confirmed']}",
                f"trace003_linux_analysis_status={result['linux_analysis_status']}",
                f"trace003_linux_hypothesis_not_confirmed={result['linux_hypothesis_not_confirmed']}",
                f"trace003_web_event_in_timeline={result['web_event_in_timeline']}",
                f"trace003_linux_event_in_timeline={result['linux_event_in_timeline']}",
                f"trace003_no_confirmed_compromise={result['no_confirmed_compromise']}",
                f"trace003_cleanup_completed={result['cleanup_completed']}",
            ]
        )
    return lines
