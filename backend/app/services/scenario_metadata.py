from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


SCENARIO_DETAIL_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}


def build_scenario_detail(scenario_dir: Path, repo_root: Path) -> dict[str, Any]:
    resolved_dir = scenario_dir.resolve()
    topology_path = resolved_dir / "topology.json"
    golden_path = resolved_dir / "golden_assertions.json"
    warnings: list[str] = []
    golden = _load_json_if_present(golden_path, warnings)

    return {
        "id": resolved_dir.name,
        "path": resolved_dir.as_posix(),
        "file_count": sum(1 for path in resolved_dir.rglob("*") if path.is_file()),
        "description": _read_readme_summary(resolved_dir / "README.md"),
        "has_topology": topology_path.is_file(),
        "has_golden_assertions": golden is not None,
        "topology_rel_path": _rel_to_repo_or_name(topology_path, repo_root)
        if topology_path.is_file()
        else "",
        "golden_rel_path": _rel_to_repo_or_name(golden_path, repo_root)
        if golden_path.is_file()
        else "",
        "files": _file_inventory(resolved_dir, repo_root),
        "golden_summary": _golden_summary(golden),
        "warnings": warnings,
        "side_effects": dict(SCENARIO_DETAIL_SIDE_EFFECTS),
    }


def _file_inventory(scenario_dir: Path, repo_root: Path) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for path in sorted(item for item in scenario_dir.rglob("*") if item.is_file()):
        files.append(
            {
                "name": path.name,
                "rel_path": _rel_to_repo_or_name(path, repo_root),
                "size": path.stat().st_size,
                "sha256": _sha256_file(path),
            }
        )
    return files


def _golden_summary(golden: dict[str, Any] | None) -> dict[str, Any]:
    if not golden:
        return {}
    if golden.get("scenario_id") == "human-ai-field-ir-001":
        acceptance = golden.get("golden_acceptance", [])
        findings = golden.get("expected_findings", [])
        return {
            "scenario_id": golden.get("scenario_id", ""),
            "expected_result": golden.get("expected_result", ""),
            "required_source_types": golden.get("evidence", {}).get(
                "required_source_types", []
            ),
            "expected_findings": findings if isinstance(findings, list) else [],
            "golden_acceptance": acceptance if isinstance(acceptance, list) else [],
            "golden_acceptance_count": (
                len(acceptance) if isinstance(acceptance, list) else 0
            ),
        }
    explicit_result = golden.get("expected_result")
    preview = golden.get("nat_trace", {}).get("preview", {})
    commit = golden.get("nat_trace", {}).get("commit", {})
    negative = golden.get("negative_assertions", {})
    summary = {
        "scenario_id": golden.get("scenario_id", ""),
        "expected_result": explicit_result or _expected_result(preview, commit, negative),
        "nat_preview_expected_match_count": preview.get("expected_match_count"),
        "nat_preview_required_blockers": preview.get("required_blocker_types", []),
        "nat_commit_expected_committed": commit.get("expected_committed"),
        "nat_commit_expected_blocker_committed": commit.get(
            "expected_blocker_committed"
        ),
        "required_task_status": commit.get("required_task_status"),
        "negative_assertions": negative,
    }
    if isinstance(golden.get("web_log_analysis"), dict):
        summary["web_log_analysis"] = golden["web_log_analysis"]
    if isinstance(golden.get("linux_triage_analysis"), dict):
        summary["linux_triage_analysis"] = golden["linux_triage_analysis"]
    return summary


def _expected_result(
    preview: dict[str, Any], commit: dict[str, Any], negative: dict[str, Any]
) -> str:
    if (
        preview.get("expected_confidence") == "ambiguous"
        and commit.get("expected_committed") is False
        and commit.get("expected_blocker_committed") is True
        and negative.get("no_confirmed_downstream_host_when_ambiguous") is True
    ):
        return "ambiguous_blocker"
    return "golden_assertions"


def _load_json_if_present(path: Path, warnings: list[str]) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        warnings.append(f"golden_assertions.json parse failed: {exc}")
        return None
    if not isinstance(data, dict):
        warnings.append("golden_assertions.json root must be an object.")
        return None
    return data


def _read_readme_summary(readme: Path) -> str:
    if not readme.is_file():
        return ""
    for line in readme.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return stripped
    return ""


def _rel_to_repo_or_name(path: Path, repo_root: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return path.name


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
