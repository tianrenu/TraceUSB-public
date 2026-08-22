import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "check_docs_governance.py"
SPEC = importlib.util.spec_from_file_location("check_docs_governance", SCRIPT_PATH)
check_docs_governance = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(check_docs_governance)


def test_current_repository_docs_governance_passes():
    report = check_docs_governance.run_checks(ROOT)

    assert report["status"] == "pass"
    assert report["issues"] == []
    assert report["checks"]["required_docs_present"] == "pass"
    assert "docs/dev/CODEX_RUNTIME_SPIKE_RESULT.md" in report["checked_files"]
    assert "docs/dev/TASK_PROGRESS.md" in report["checked_files"]
    assert report["checks"]["stage_alignment"] == "pass"
    assert report["checks"]["external_handoff_gap"] == "pass"
    assert report["checks"]["deferred_boundaries"] == "pass"
    assert report["checks"]["forbidden_release_claims"] == "pass"
    assert report["checks"]["operator_guide_checklist_order"] == "pass"
    assert report["checks"]["real_ssd_handoff_checklist"] == "pass"
    assert report["checks"]["clean_public_history_contract"] == "pass"
    assert report["checks"]["runtime_tool_boundary_alignment"] == "pass"
    assert report["checks"]["latest_completed_slice_alignment"] == "pass"
    assert report["checks"]["internal_v1_completion_contract"] == "pass"


def test_unqualified_real_ssd_claim_fails():
    text = "TraceUSB 已完成真实移动硬盘跨主机验证，可以对外发布。"

    issues = check_docs_governance.find_forbidden_release_claims(
        {"docs/dev/CURRENT_STATE.md": text}
    )

    assert len(issues) == 1
    assert issues[0]["check"] == "forbidden_release_claims"
    assert "已完成真实移动硬盘跨主机验证" in issues[0]["message"]


def test_negated_real_ssd_claim_is_allowed():
    text = "不能写成“已完成真实移动硬盘跨主机验证”。"

    issues = check_docs_governance.find_forbidden_release_claims(
        {"docs/dev/CURRENT_STATE.md": text}
    )

    assert issues == []


def test_extract_operator_guide_stage_order_reads_contract_table():
    text = """
<!-- traceusb:operator_checklist_order start -->
| 顺序 | stage_id | Operator Guide section |
|---|---|---|
| 1 | first_run_readiness | First-Run Readiness |
| 2 | case_started | 案件启动 |
<!-- traceusb:operator_checklist_order end -->
"""

    assert check_docs_governance.extract_operator_guide_stage_order(text) == [
        "first_run_readiness",
        "case_started",
    ]


def test_operator_guide_stage_order_mismatch_fails():
    backend_stage_ids = ["first_run_readiness", "case_started"]
    guide_stage_ids = ["case_started", "first_run_readiness"]

    issues = check_docs_governance.check_operator_guide_checklist_order(
        backend_stage_ids,
        guide_stage_ids,
    )

    assert len(issues) == 1
    assert issues[0]["check"] == "operator_guide_checklist_order"
    assert "does not match" in issues[0]["message"]


def test_extract_runtime_tool_order_reads_literal_tuple_without_importing():
    source = """
TRACEUSB_DOMAIN_MCP_TOOL_ORDER = (
    "case_status_read",
    "windows_evtx_parse",
)
"""

    assert check_docs_governance.extract_runtime_tool_order(source) == [
        "case_status_read",
        "windows_evtx_parse",
    ]


def test_extract_runtime_tool_order_fails_closed_for_dynamic_or_duplicate_source():
    dynamic_source = """
BASE_TOOLS = ("case_status_read",)
TRACEUSB_DOMAIN_MCP_TOOL_ORDER = BASE_TOOLS + ("windows_evtx_parse",)
"""
    duplicate_source = """
TRACEUSB_DOMAIN_MCP_TOOL_ORDER = ("case_status_read",)
TRACEUSB_DOMAIN_MCP_TOOL_ORDER = ("windows_evtx_parse",)
"""

    assert check_docs_governance.extract_runtime_tool_order(dynamic_source) == []
    assert check_docs_governance.extract_runtime_tool_order(duplicate_source) == []
    assert check_docs_governance.extract_runtime_tool_order("not valid python(") == []


def test_runtime_tool_boundary_contract_accepts_exact_count_and_order():
    expected = ["case_status_read", "windows_evtx_parse"]
    texts = {
        rel_path: "<!-- traceusb:runtime_tool_boundary exact=2 -->"
        for rel_path in check_docs_governance.RUNTIME_TOOL_BOUNDARY_DOCS
    }
    texts[check_docs_governance.RUNTIME_TOOL_ORDER_DOC] += """
<!-- traceusb:runtime_tool_order start -->
* `case_status_read`
* `windows_evtx_parse`
<!-- traceusb:runtime_tool_order end -->
"""

    issues = check_docs_governance.check_runtime_tool_boundary_contract(
        expected,
        texts,
    )

    assert issues == []


def test_runtime_tool_boundary_contract_fails_stale_count_and_tool_order():
    expected = ["case_status_read", "windows_evtx_parse"]
    texts = {
        rel_path: "<!-- traceusb:runtime_tool_boundary exact=1 -->"
        for rel_path in check_docs_governance.RUNTIME_TOOL_BOUNDARY_DOCS
    }
    texts[check_docs_governance.RUNTIME_TOOL_ORDER_DOC] += """
<!-- traceusb:runtime_tool_order start -->
* `case_status_read`
<!-- traceusb:runtime_tool_order end -->
"""

    issues = check_docs_governance.check_runtime_tool_boundary_contract(
        expected,
        texts,
    )

    assert len(issues) == len(check_docs_governance.RUNTIME_TOOL_BOUNDARY_DOCS) + 1
    assert all(
        item["check"] == "runtime_tool_boundary_alignment"
        for item in issues
    )
    assert any("expected exact=2" in item["message"] for item in issues)
    assert any("Tool order does not match" in item["message"] for item in issues)


def test_runtime_tool_boundary_contract_fails_missing_and_duplicate_markers():
    expected = ["case_status_read", "windows_evtx_parse"]
    texts = {
        rel_path: "<!-- traceusb:runtime_tool_boundary exact=2 -->"
        for rel_path in check_docs_governance.RUNTIME_TOOL_BOUNDARY_DOCS
    }
    texts["README.md"] = ""
    texts["docs/design/00_MAIN.md"] *= 2
    texts[check_docs_governance.RUNTIME_TOOL_ORDER_DOC] += """
<!-- traceusb:runtime_tool_order start -->
* `case_status_read`
* `windows_evtx_parse`
<!-- traceusb:runtime_tool_order end -->
"""

    issues = check_docs_governance.check_runtime_tool_boundary_contract(
        expected,
        texts,
    )

    marker_issues = [
        item for item in issues if "boundary marker" in item["message"]
    ]
    assert {item["file"] for item in marker_issues} == {
        "README.md",
        "docs/design/00_MAIN.md",
    }
    assert any("actual=[]" in item["message"] for item in marker_issues)
    assert any("actual=[2, 2]" in item["message"] for item in marker_issues)


def test_runtime_tool_boundary_contract_fails_when_ast_order_is_unsafe():
    issues = check_docs_governance.check_runtime_tool_boundary_contract([], {})

    assert len(issues) == 1
    assert issues[0]["check"] == "runtime_tool_boundary_alignment"
    assert issues[0]["file"] == check_docs_governance.RUNTIME_TOOL_ORDER_SOURCE
    assert "could not be extracted safely" in issues[0]["message"]


def test_real_ssd_handoff_checklist_accepts_required_markers():
    text = """
# Real SSD Handoff Checklist

真实 SSD / 跨主机 verification checklist.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\\verify_release_on_media.ps1
```

必须保存 OutputPath。

```text
media_verify_status=pass
media_archive_sha256_matches_manifest=True
media_sha256_sidecar_matches=True
media_final_provenance_status=pass
media_package_manifest_verified=True
media_runtime_kind=embedded
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_backend_stopped=True
media_cleanup_completed=True
```

simulated media verification 不能替代真实 SSD / 跨主机 evidence，不能声明已完成真实验证。
SHA256 不是 code signing。
不引入 external `cases_root`、默认脱敏、命令限制、审批 gate。
"""

    issues = check_docs_governance.check_real_ssd_handoff_checklist(
        {"docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md": text}
    )

    assert issues == []


def test_real_ssd_handoff_checklist_missing_boundary_fails():
    text = """
# Real SSD Handoff Checklist

```text
media_verify_status=pass
media_archive_sha256_matches_manifest=True
media_sha256_sidecar_matches=True
media_final_provenance_status=pass
media_package_manifest_verified=True
media_runtime_kind=embedded
media_health_status=200
media_settings_home_matches=True
media_settings_cases_root_matches=True
media_backend_stopped=True
media_cleanup_completed=True
```
"""

    issues = check_docs_governance.check_real_ssd_handoff_checklist(
        {"docs/operator/REAL_SSD_HANDOFF_CHECKLIST.md": text}
    )

    assert any(item["check"] == "real_ssd_handoff_checklist" for item in issues)
    assert any("simulated media verification" in item["message"] for item in issues)


def test_clean_public_history_contract_fails_missing_safety_marker():
    texts = {
        rel_path: "\n".join(markers)
        for rel_path, markers in check_docs_governance.CLEAN_PUBLIC_HISTORY_DOCS.items()
    }
    target = "docs/operator/CLEAN_PUBLIC_HISTORY_RUNBOOK.md"
    texts[target] = texts[target].replace("visibility_ready=false", "")

    issues = check_docs_governance.check_clean_public_history_contract(texts)

    assert len(issues) == 1
    assert issues[0]["check"] == "clean_public_history_contract"
    assert issues[0]["file"] == target
    assert "visibility_ready=false" in issues[0]["message"]


def test_latest_completed_slice_alignment_accepts_exact_shared_marker():
    texts = {
        rel_path: "<!-- traceusb:latest_completed_slice id=internal-v1-prefreeze -->"
        for rel_path in check_docs_governance.LATEST_COMPLETED_SLICE_DOCS
    }

    issues = check_docs_governance.check_latest_completed_slice_alignment(texts)

    assert issues == []


def test_latest_completed_slice_alignment_fails_missing_duplicate_and_drift():
    current = "<!-- traceusb:latest_completed_slice id=current-slice -->"
    roadmap = "\n".join(
        [
            "<!-- traceusb:latest_completed_slice id=roadmap-slice -->",
            "<!-- traceusb:latest_completed_slice id=duplicate-slice -->",
        ]
    )

    issues = check_docs_governance.check_latest_completed_slice_alignment(
        {
            "docs/dev/CURRENT_STATE.md": current,
            "docs/dev/ROADMAP.md": roadmap,
        }
    )

    assert len(issues) == 1
    assert issues[0]["check"] == "latest_completed_slice_alignment"
    assert issues[0]["file"] == "docs/dev/ROADMAP.md"
    assert "must be unique" in issues[0]["message"]


def test_latest_completed_slice_alignment_fails_when_unique_markers_differ():
    issues = check_docs_governance.check_latest_completed_slice_alignment(
        {
            "docs/dev/CURRENT_STATE.md": "<!-- traceusb:latest_completed_slice id=current-slice -->",
            "docs/dev/ROADMAP.md": "<!-- traceusb:latest_completed_slice id=roadmap-slice -->",
        }
    )

    assert len(issues) == 1
    assert issues[0]["check"] == "latest_completed_slice_alignment"
    assert "markers differ" in issues[0]["message"]


def test_internal_v1_completion_contract_accepts_exact_marker_and_frozen_rows():
    completion = "\n".join(
        [
            "<!-- traceusb:internal_v1_completion status=functional_complete phase=pre_freeze exact_tools=42 -->",
            *check_docs_governance.INTERNAL_V1_REQUIRED_MARKERS,
        ]
    )
    roadmap = "\n".join(
        [
            "| P1 | Agent Tool Expansion / Phase 2 后续 | frozen for internal v1 / post-v1 evidence-triggered | details |",
            "| P1 | Analysis 增量 | frozen for internal v1 / post-v1 evidence-triggered | details |",
        ]
    )

    issues = check_docs_governance.check_internal_v1_completion_contract(
        42,
        {
            check_docs_governance.INTERNAL_V1_COMPLETION_DOC: completion,
            "docs/dev/ROADMAP.md": roadmap,
        },
    )

    assert issues == []


def test_internal_v1_completion_contract_rejects_stale_publication_gate():
    completion = "\n".join(
        [
            "<!-- traceusb:internal_v1_completion status=functional_complete phase=pre_freeze exact_tools=42 -->",
            *(
                marker
                for marker in check_docs_governance.INTERNAL_V1_REQUIRED_MARKERS
                if marker != "github_visibility=source_public_complete"
            ),
            "github_visibility=external_pending",
        ]
    )
    roadmap = "\n".join(
        [
            "| P1 | Agent Tool Expansion / Phase 2 后续 | frozen for internal v1 / post-v1 evidence-triggered | details |",
            "| P1 | Analysis 增量 | frozen for internal v1 / post-v1 evidence-triggered | details |",
        ]
    )

    issues = check_docs_governance.check_internal_v1_completion_contract(
        42,
        {
            check_docs_governance.INTERNAL_V1_COMPLETION_DOC: completion,
            "docs/dev/ROADMAP.md": roadmap,
        },
    )

    assert len(issues) == 1
    assert "github_visibility=source_public_complete" in issues[0]["message"]


def test_internal_v1_completion_contract_fails_stale_count_and_open_rows():
    completion = "\n".join(
        [
            "<!-- traceusb:internal_v1_completion status=functional_complete phase=pre_freeze exact_tools=41 -->",
            *check_docs_governance.INTERNAL_V1_REQUIRED_MARKERS,
        ]
    )

    issues = check_docs_governance.check_internal_v1_completion_contract(
        42,
        {
            check_docs_governance.INTERNAL_V1_COMPLETION_DOC: completion,
            "docs/dev/ROADMAP.md": "| P1 | Agent Tool Expansion / Phase 2 后续 | active | details |",
        },
    )

    assert len(issues) == 3
    assert all(item["check"] == "internal_v1_completion_contract" for item in issues)
    assert any("exact_tools" not in item["message"] and "marker must be exact" in item["message"] for item in issues)
    assert sum("ROADMAP is missing frozen" in item["message"] for item in issues) == 2
