from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any


REQUIRED_DOCS = [
    "AGENTS.md",
    "README.md",
    "docs/design/00_MAIN.md",
    "docs/design/15_CODEX_DEVELOPMENT_RULES.md",
    "docs/design/16_CONFIRMED_DECISIONS.md",
    "docs/design/17_TECH_STACK_AND_RUNTIME.md",
    "docs/design/22_P0_STATUS_MATRIX.md",
    "docs/design/25_AGENT_ARCHITECTURE.md",
    "docs/design/32_OPEN_SOURCE_READINESS_V1.md",
    "docs/design/33_THIRD_PARTY_REVIEW_PACK_V1.md",
    "docs/design/47_CLEAN_PUBLIC_HISTORY_V1.md",
    "docs/design/116_INTERNAL_V1_COMPLETION_AND_PREFREEZE_V1.md",
    "docs/dev/CURRENT_STATE.md",
    "docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md",
    "docs/dev/ROADMAP.md",
    "docs/dev/TASK_PROGRESS.md",
    "docs/operator/OPERATOR_WORKFLOW_GUIDE.md",
    "docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md",
    "docs/operator/CLEAN_PUBLIC_HISTORY_RUNBOOK.md",
    "docs/operator/PUBLIC_SOURCE_VISIBILITY_CHECKLIST.md",
    "docs/operator/THIRD_PARTY_REVIEW_PACK_RUNBOOK.md",
]

RUNTIME_TOOL_ORDER_SOURCE = "backend/app/application/agent_runtime.py"
RUNTIME_TOOL_ORDER_DOC = "docs/design/25_AGENT_ARCHITECTURE.md"
RUNTIME_TOOL_BOUNDARY_DOCS = [
    "README.md",
    "docs/design/00_MAIN.md",
    RUNTIME_TOOL_ORDER_DOC,
    "docs/dev/CURRENT_STATE.md",
    "docs/dev/ROADMAP.md",
]
RUNTIME_TOOL_BOUNDARY_MARKER = re.compile(
    r"<!--\s*traceusb:runtime_tool_boundary\s+exact=(\d+)\s*-->"
)

INTERNAL_V1_COMPLETION_DOC = "docs/design/116_INTERNAL_V1_COMPLETION_AND_PREFREEZE_V1.md"
INTERNAL_V1_COMPLETION_MARKER = re.compile(
    r"<!--\s*traceusb:internal_v1_completion\s+"
    r"status=([a-z_]+)\s+phase=([a-z_]+)\s+exact_tools=(\d+)\s*-->"
)
LATEST_COMPLETED_SLICE_DOCS = [
    "docs/dev/CURRENT_STATE.md",
    "docs/dev/ROADMAP.md",
]
LATEST_COMPLETED_SLICE_MARKER = re.compile(
    r"<!--\s*traceusb:latest_completed_slice\s+id=([a-z0-9-]+)\s*-->"
)
INTERNAL_V1_REQUIRED_MARKERS = [
    "Internal First-Version Functional Complete / Pre-Freeze Stabilization",
    "runtime_tool_boundary=exact_42_frozen",
    "tool_43_plus=post_v1_evidence_triggered",
    "SerialReadBatchPolicy.REJECT=known_safe_default",
    "internal_v1_functional_completion_blocked=false",
    "physical_cross_host=external_pending",
    "real_customer_evidence=external_pending",
    "github_visibility=source_public_complete",
    "publication_identity=complete",
    "human_ledger=complete",
    "source_remote_ci=complete",
    "code_signing=post_v1",
    "release_freeze=false",
    "tag_created=false",
]

STAGE_DOCS = [
    "AGENTS.md",
    "docs/dev/CURRENT_STATE.md",
    "docs/dev/ROADMAP.md",
]

DEFERRED_TERMS = [
    "external `cases_root`",
    "release signing / code signing",
    "默认脱敏",
    "命令限制",
    "Linux live collector / SSH remote triage",
    "Checklist Stage 状态持久化",
]

FORBIDDEN_RELEASE_CLAIMS = [
    "已完成真实移动硬盘跨主机验证",
    "已在真实 SSD 上验证",
    "已在目标机跨主机验证",
    "release 已签名",
    "已实现 external cases_root",
    "已加命令限制",
    "已实现默认脱敏",
]

REAL_SSD_HANDOFF_CHECKLIST_DOC = "docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md"

REAL_SSD_HANDOFF_REQUIRED_MARKERS = [
    "真实 SSD / 跨主机",
    "verify_release_on_media.ps1",
    "OutputPath",
    "media_verify_status=pass",
    "media_archive_sha256_matches_manifest=True",
    "media_sha256_sidecar_matches=True",
    "media_final_provenance_status=pass",
    "media_package_manifest_verified=True",
    "media_runtime_kind=embedded",
    "media_health_status=200",
    "media_settings_home_matches=True",
    "media_settings_cases_root_matches=True",
    "media_backend_stopped=True",
    "media_cleanup_completed=True",
    "simulated media verification",
    "不能替代",
    "不能声明",
    "SHA256 不是 code signing",
    "external `cases_root`",
    "默认脱敏",
    "命令限制",
    "审批 gate",
]

CLEAN_PUBLIC_HISTORY_DOCS = {
    "docs/design/47_CLEAN_PUBLIC_HISTORY_V1.md": [
        "strategy A",
        "permanent private archive",
        "object-set equality",
        "single root commit",
        "不执行",
        "remote",
        "push",
        "visibility",
        "probe_built",
        "candidate_built",
        "authorized human Manual Review Ledger",
    ],
    "docs/operator/CLEAN_PUBLIC_HISTORY_RUNBOOK.md": [
        "full 40-character commit SHA",
        "--allow-placeholder-identity",
        "--confirm-public-identity",
        "probe_built",
        "candidate_built",
        "object_set_exact=true",
        "remote_actions_performed=false",
        "visibility_ready=false",
        "PUBLIC_SOURCE_VISIBILITY_CHECKLIST.md",
    ],
}

NEGATION_MARKERS = [
    "不能",
    "不得",
    "绝不",
    "不把",
    "不写成",
    "不能声明",
    "暂不",
    "未",
    "没有",
    "缺",
    "仍缺",
    "仍需",
    "deferred",
]


def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def read_text_file(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def issue(check: str, message: str, *, file: str = "") -> dict[str, str]:
    result = {"check": check, "message": message}
    if file:
        result["file"] = file
    return result


def load_required_docs(root: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    texts: dict[str, str] = {}
    issues: list[dict[str, str]] = []
    for rel_path in REQUIRED_DOCS:
        path = root / rel_path
        if not path.is_file():
            issues.append(issue("required_docs_present", f"Required governance document is missing: {rel_path}", file=rel_path))
            continue
        texts[rel_path] = read_text_file(path)
    return texts, issues


def check_stage_alignment(texts: dict[str, str]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for rel_path in STAGE_DOCS:
        text = texts.get(rel_path, "")
        if "P1 feature-rich release-candidate" not in text:
            issues.append(
                issue(
                    "stage_alignment",
                    "Document does not state the current P1 feature-rich release-candidate stage.",
                    file=rel_path,
                )
            )
    return issues


def check_external_handoff_gap(texts: dict[str, str]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for rel_path in STAGE_DOCS:
        text = texts.get(rel_path, "")
        has_subject = "真实 SSD / 跨主机" in text or "真实移动硬盘" in text or "cross-host handoff" in text
        has_gap = any(marker in text for marker in ("仍缺", "仍需", "planned external", "不能声明", "不能写成"))
        if not has_subject or not has_gap:
            issues.append(
                issue(
                    "external_handoff_gap",
                    "Document does not clearly preserve the real SSD / cross-host handoff evidence gap.",
                    file=rel_path,
                )
            )
    return issues


def check_deferred_boundaries(texts: dict[str, str]) -> list[dict[str, str]]:
    roadmap = texts.get("docs/dev/ROADMAP.md", "")
    issues: list[dict[str, str]] = []
    for term in DEFERRED_TERMS:
        if term not in roadmap:
            issues.append(
                issue(
                    "deferred_boundaries",
                    f"ROADMAP does not explicitly preserve deferred boundary: {term}",
                    file="docs/dev/ROADMAP.md",
                )
            )
    return issues


def extract_operator_checklist_stage_ids(source_text: str) -> list[str]:
    return re.findall(r'_checklist_stage\(\s*stage_id="([^"]+)"', source_text)


def extract_operator_guide_stage_order(text: str) -> list[str]:
    start = "<!-- traceusb:operator_checklist_order start -->"
    end = "<!-- traceusb:operator_checklist_order end -->"
    if start not in text or end not in text:
        return []
    section = text.split(start, 1)[1].split(end, 1)[0]
    stage_ids: list[str] = []
    for raw_line in section.splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) < 2 or cells[1] in {"stage_id", "---"}:
            continue
        if re.fullmatch(r"[a-z0-9_]+", cells[1]):
            stage_ids.append(cells[1])
    return stage_ids


def check_operator_guide_checklist_order(
    backend_stage_ids: list[str],
    guide_stage_ids: list[str],
) -> list[dict[str, str]]:
    if not backend_stage_ids:
        return [
            issue(
                "operator_guide_checklist_order",
                "Backend operator checklist stage order could not be extracted.",
                file="backend/app/services/notebook.py",
            )
        ]
    if not guide_stage_ids:
        return [
            issue(
                "operator_guide_checklist_order",
                "Operator guide does not contain the machine-readable checklist order contract.",
                file="docs/operator/OPERATOR_WORKFLOW_GUIDE.md",
            )
        ]
    if guide_stage_ids != backend_stage_ids:
        return [
            issue(
                "operator_guide_checklist_order",
                f"Operator guide stage order does not match backend checklist order. expected={backend_stage_ids} actual={guide_stage_ids}",
                file="docs/operator/OPERATOR_WORKFLOW_GUIDE.md",
            )
        ]
    return []


def check_operator_guide_order(root: Path, texts: dict[str, str]) -> list[dict[str, str]]:
    backend_path = root / "backend" / "app" / "services" / "notebook.py"
    if not backend_path.is_file():
        return [
            issue(
                "operator_guide_checklist_order",
                "Backend notebook service is missing.",
                file="backend/app/services/notebook.py",
            )
        ]
    backend_stage_ids = extract_operator_checklist_stage_ids(read_text_file(backend_path))
    guide_stage_ids = extract_operator_guide_stage_order(
        texts.get("docs/operator/OPERATOR_WORKFLOW_GUIDE.md", "")
    )
    return check_operator_guide_checklist_order(backend_stage_ids, guide_stage_ids)


def extract_runtime_tool_order(source_text: str) -> list[str]:
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return []
    candidates: list[ast.expr] = []
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        if isinstance(node, ast.Assign):
            names = [
                target.id
                for target in node.targets
                if isinstance(target, ast.Name)
            ]
            value = node.value
        else:
            names = [node.target.id] if isinstance(node.target, ast.Name) else []
            value = node.value
        if "TRACEUSB_DOMAIN_MCP_TOOL_ORDER" not in names or value is None:
            continue
        candidates.append(value)
    if len(candidates) != 1:
        return []
    try:
        literal = ast.literal_eval(candidates[0])
    except (ValueError, TypeError):
        return []
    if (
        not isinstance(literal, (tuple, list))
        or not literal
        or any(
            not isinstance(item, str) or not item
            for item in literal
        )
        or len(set(literal)) != len(literal)
    ):
        return []
    return list(literal)


def extract_runtime_tool_boundary_markers(text: str) -> list[int]:
    return [int(value) for value in RUNTIME_TOOL_BOUNDARY_MARKER.findall(text)]


def extract_runtime_tool_doc_order(text: str) -> list[str]:
    start = "<!-- traceusb:runtime_tool_order start -->"
    end = "<!-- traceusb:runtime_tool_order end -->"
    if text.count(start) != 1 or text.count(end) != 1:
        return []
    section = text.split(start, 1)[1].split(end, 1)[0]
    return re.findall(r"^\s*\*\s+`([^`]+)`\s*$", section, flags=re.MULTILINE)


def check_runtime_tool_boundary_contract(
    expected_tool_names: list[str],
    texts: dict[str, str],
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    expected_count = len(expected_tool_names)
    if (
        expected_count == 0
        or len(set(expected_tool_names)) != expected_count
    ):
        return [
            issue(
                "runtime_tool_boundary_alignment",
                "Canonical Runtime Tool order could not be extracted safely.",
                file=RUNTIME_TOOL_ORDER_SOURCE,
            )
        ]

    for rel_path in RUNTIME_TOOL_BOUNDARY_DOCS:
        markers = extract_runtime_tool_boundary_markers(texts.get(rel_path, ""))
        if markers != [expected_count]:
            issues.append(
                issue(
                    "runtime_tool_boundary_alignment",
                    (
                        f"Runtime Tool boundary marker must be unique and expected "
                        f"exact={expected_count}; actual={markers}."
                    ),
                    file=rel_path,
                )
            )

    documented_order = extract_runtime_tool_doc_order(
        texts.get(RUNTIME_TOOL_ORDER_DOC, "")
    )
    if documented_order != expected_tool_names:
        issues.append(
            issue(
                "runtime_tool_boundary_alignment",
                (
                    "Documented Runtime Tool order does not match canonical source. "
                    f"expected={expected_tool_names} actual={documented_order}"
                ),
                file=RUNTIME_TOOL_ORDER_DOC,
            )
        )
    return issues


def check_runtime_tool_boundary_alignment(
    root: Path,
    texts: dict[str, str],
) -> list[dict[str, str]]:
    source_path = root / RUNTIME_TOOL_ORDER_SOURCE
    if not source_path.is_file():
        return [
            issue(
                "runtime_tool_boundary_alignment",
                "Canonical Runtime Tool order source is missing.",
                file=RUNTIME_TOOL_ORDER_SOURCE,
            )
        ]
    return check_runtime_tool_boundary_contract(
        extract_runtime_tool_order(read_text_file(source_path)),
        texts,
    )


def check_latest_completed_slice_alignment(
    texts: dict[str, str],
) -> list[dict[str, str]]:
    observed: dict[str, str] = {}
    issues: list[dict[str, str]] = []
    for rel_path in LATEST_COMPLETED_SLICE_DOCS:
        markers = LATEST_COMPLETED_SLICE_MARKER.findall(texts.get(rel_path, ""))
        if len(markers) != 1:
            issues.append(
                issue(
                    "latest_completed_slice_alignment",
                    f"Latest completed slice marker must be unique; actual={markers}.",
                    file=rel_path,
                )
            )
            continue
        observed[rel_path] = markers[0]
    if len(observed) == len(LATEST_COMPLETED_SLICE_DOCS) and len(set(observed.values())) != 1:
        issues.append(
            issue(
                "latest_completed_slice_alignment",
                f"CURRENT_STATE and ROADMAP latest completed slice markers differ: {observed}.",
            )
        )
    return issues


def check_internal_v1_completion_contract(
    expected_tool_count: int,
    texts: dict[str, str],
) -> list[dict[str, str]]:
    text = texts.get(INTERNAL_V1_COMPLETION_DOC, "")
    issues: list[dict[str, str]] = []
    markers = INTERNAL_V1_COMPLETION_MARKER.findall(text)
    expected_marker = [("functional_complete", "pre_freeze", str(expected_tool_count))]
    if markers != expected_marker:
        issues.append(
            issue(
                "internal_v1_completion_contract",
                f"Internal v1 completion marker must be exact; expected={expected_marker} actual={markers}.",
                file=INTERNAL_V1_COMPLETION_DOC,
            )
        )
    for marker in INTERNAL_V1_REQUIRED_MARKERS:
        if marker not in text:
            issues.append(
                issue(
                    "internal_v1_completion_contract",
                    f"Internal v1 completion document is missing marker: {marker}",
                    file=INTERNAL_V1_COMPLETION_DOC,
                )
            )

    roadmap = texts.get("docs/dev/ROADMAP.md", "")
    required_roadmap_rows = [
        "| P1 | Agent Tool Expansion / Phase 2 后续 | frozen for internal v1 / post-v1 evidence-triggered |",
        "| P1 | Analysis 增量 | frozen for internal v1 / post-v1 evidence-triggered |",
    ]
    for row in required_roadmap_rows:
        if row not in roadmap:
            issues.append(
                issue(
                    "internal_v1_completion_contract",
                    f"ROADMAP is missing frozen internal v1 row: {row}",
                    file="docs/dev/ROADMAP.md",
                )
            )
    return issues


def check_real_ssd_handoff_checklist(texts: dict[str, str]) -> list[dict[str, str]]:
    text = texts.get(REAL_SSD_HANDOFF_CHECKLIST_DOC, "")
    if not text:
        return [
            issue(
                "real_ssd_handoff_checklist",
                "Real SSD handoff checklist document is missing or empty.",
                file=REAL_SSD_HANDOFF_CHECKLIST_DOC,
            )
        ]

    issues: list[dict[str, str]] = []
    for marker in REAL_SSD_HANDOFF_REQUIRED_MARKERS:
        if marker not in text:
            issues.append(
                issue(
                    "real_ssd_handoff_checklist",
                    f"Real SSD handoff checklist is missing required marker: {marker}",
                    file=REAL_SSD_HANDOFF_CHECKLIST_DOC,
                )
            )
    return issues


def check_clean_public_history_contract(
    texts: dict[str, str],
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for rel_path, markers in CLEAN_PUBLIC_HISTORY_DOCS.items():
        text = texts.get(rel_path, "")
        if not text:
            issues.append(
                issue(
                    "clean_public_history_contract",
                    "Clean public history governance document is missing or empty.",
                    file=rel_path,
                )
            )
            continue
        for marker in markers:
            if marker not in text:
                issues.append(
                    issue(
                        "clean_public_history_contract",
                        f"Clean public history document is missing marker: {marker}",
                        file=rel_path,
                    )
                )
    return issues


def line_allows_forbidden_claim(line: str) -> bool:
    return any(marker in line for marker in NEGATION_MARKERS)


def find_forbidden_release_claims(texts: dict[str, str]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for rel_path, text in texts.items():
        for line_number, line in enumerate(text.splitlines(), start=1):
            for phrase in FORBIDDEN_RELEASE_CLAIMS:
                if phrase in line and not line_allows_forbidden_claim(line):
                    issues.append(
                        issue(
                            "forbidden_release_claims",
                            f"Unqualified forbidden release claim found: {phrase} at line {line_number}",
                            file=rel_path,
                        )
                    )
    return issues


def summarize_checks(issues: list[dict[str, str]]) -> dict[str, str]:
    check_names = [
        "required_docs_present",
        "stage_alignment",
        "external_handoff_gap",
        "deferred_boundaries",
        "forbidden_release_claims",
        "operator_guide_checklist_order",
        "real_ssd_handoff_checklist",
        "clean_public_history_contract",
        "runtime_tool_boundary_alignment",
        "latest_completed_slice_alignment",
        "internal_v1_completion_contract",
    ]
    failed = {item["check"] for item in issues}
    return {name: ("fail" if name in failed else "pass") for name in check_names}


def run_checks(root: Path | str | None = None) -> dict[str, Any]:
    root_path = Path(root) if root is not None else project_root()
    texts, issues = load_required_docs(root_path)
    issues.extend(check_stage_alignment(texts))
    issues.extend(check_external_handoff_gap(texts))
    issues.extend(check_deferred_boundaries(texts))
    issues.extend(find_forbidden_release_claims(texts))
    issues.extend(check_operator_guide_order(root_path, texts))
    issues.extend(check_real_ssd_handoff_checklist(texts))
    issues.extend(check_clean_public_history_contract(texts))
    issues.extend(check_runtime_tool_boundary_alignment(root_path, texts))
    issues.extend(check_latest_completed_slice_alignment(texts))
    runtime_source = root_path / RUNTIME_TOOL_ORDER_SOURCE
    tool_count = (
        len(extract_runtime_tool_order(read_text_file(runtime_source)))
        if runtime_source.is_file()
        else 0
    )
    issues.extend(check_internal_v1_completion_contract(tool_count, texts))
    checks = summarize_checks(issues)
    return {
        "schema_version": "traceusb.docs_governance.v1",
        "status": "fail" if issues else "pass",
        "checks": checks,
        "issues": issues,
        "checked_files": sorted(texts.keys()),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check TraceUSB governance documentation consistency.")
    parser.add_argument("--root", type=Path, default=project_root(), help="Repository root. Defaults to this script's repo.")
    parser.add_argument("--json", action="store_true", help="Print full JSON report.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = run_checks(args.root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"docs_governance_status={report['status']}")
        for check_name, status in report["checks"].items():
            print(f"{check_name}={status}")
        for item in report["issues"]:
            location = f"{item.get('file', '')}: " if item.get("file") else ""
            print(f"issue={item['check']}: {location}{item['message']}", file=sys.stderr)
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
