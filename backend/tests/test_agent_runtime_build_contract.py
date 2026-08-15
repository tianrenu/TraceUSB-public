from __future__ import annotations

import importlib.util
import inspect
import json
import tomllib
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = ROOT / "scripts" / "build_agent_runtime.ps1"
CHECK_SCRIPT = ROOT / "scripts" / "check_agent_runtime_capabilities.py"
MCP_PROBE_SCRIPT = ROOT / "scripts" / "check_agent_mcp_runtime_bridge.py"
CONFIG_TEMPLATE = ROOT / "runtime" / "agent" / "config" / "traceusb-runtime.toml"
CARGO_XWIN_PATCH = (
    ROOT
    / "runtime"
    / "agent"
    / "patches"
    / "cargo-xwin-0.23.0-clang-resource-intrinsics.patch"
)
CARGO_XWIN_LICENSE = (
    ROOT / "runtime" / "agent" / "licenses" / "cargo-xwin-0.23.0-LICENSE"
)
CODEX_SOURCE_PATCH = (
    ROOT
    / "runtime"
    / "agent"
    / "patches"
    / "codex-b24aa201-traceusb-runtime-call-id.patch"
)

ORIGINAL_CARGO_XWIN_CLANG_RS_SHA256 = (
    "93e998f8c728d3f67f67321ba446f197296d2e8e24b0971d9ff132482b6ae4a2"
)
CARGO_XWIN_LICENSE_SHA256 = (
    "04ecc293d655e24a6db18abf151a4a6c7e75e9de5946dc433f22c2724811b198"
)


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_agent_runtime_capabilities", CHECK_SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _load_mcp_probe():
    spec = importlib.util.spec_from_file_location(
        "check_agent_mcp_runtime_bridge", MCP_PROBE_SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_runtime_config_uses_loopback_responses_provider_without_openai_auth():
    config = tomllib.loads(CONFIG_TEMPLATE.read_text(encoding="utf-8"))

    assert config["model"] == "traceusb-runtime-probe"
    assert config["model_provider"] == "traceusb_gateway"
    assert config["approval_policy"] == "never"
    assert config["sandbox_mode"] == "read-only"
    assert config["web_search"] == "disabled"
    provider = config["model_providers"]["traceusb_gateway"]
    assert provider == {
        "name": "TraceUSB loopback Responses gateway",
        "base_url": "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1",
        "wire_api": "responses",
        "requires_openai_auth": False,
    }


def test_runtime_config_explicitly_disables_host_and_optional_features():
    config = tomllib.loads(CONFIG_TEMPLATE.read_text(encoding="utf-8"))
    features = config["features"]
    required_disabled = {
        "shell_tool",
        "unified_exec",
        "shell_zsh_fork",
        "unified_exec_zsh_fork",
        "code_mode",
        "code_mode_host",
        "code_mode_only",
        "web_search_request",
        "web_search_cached",
        "standalone_web_search",
        "request_permissions_tool",
        "multi_agent",
        "multi_agent_v2",
        "enable_fanout",
        "apps",
        "enable_mcp_apps",
        "tool_suggest",
        "plugins",
        "memories",
        "image_generation",
        "in_app_browser",
        "browser_use",
        "browser_use_full_cdp_access",
        "browser_use_external",
        "computer_use",
        "remote_plugin",
        "plugin_sharing",
        "skill_mcp_dependency_install",
        "skill_search",
        "hooks",
        "goals",
        "token_budget",
        "current_time_reminder",
    }

    assert required_disabled <= features.keys()
    assert all(features[name] is False for name in required_disabled)
    assert config["tools"]["experimental_request_user_input"] == {
        "enabled": False,
    }
    assert config["orchestrator"] == {
        "skills": {"enabled": False},
        "mcp": {"enabled": False},
    }
    assert config["skills"] == {
        "include_instructions": False,
        "bundled": {"enabled": False},
    }
    serialized = CONFIG_TEMPLATE.read_text(encoding="utf-8").lower()
    assert "minimax_api_key" not in serialized
    assert "auth.json" not in serialized
    assert "token =" not in serialized


def test_capability_probe_disables_the_codex_host_environment(tmp_path: Path):
    checker = _load_checker()

    environment = checker._sanitized_environment(tmp_path / "codex-home")

    assert environment["CODEX_EXEC_SERVER_URL"] == "none"


def test_build_script_pins_source_and_stages_a_versioned_sidecar():
    script = BUILD_SCRIPT.read_text(encoding="utf-8")

    required = [
        "$SourceDir",
        "$CargoPath",
        "$PythonPath",
        "audit_codex_runtime_source.ps1",
        "codex-source.lock.json",
        "CARGO_TARGET_DIR",
        "--locked",
        "--release",
        "--package",
        "codex-app-server",
        "--bin",
        "--target",
        "traceusb-agent-runtime.exe",
        "component.json",
        "Get-FileSha256",
        "[System.IO.File]::OpenRead",
        "[System.Security.Cryptography.SHA256]::Create()",
        "LICENSE",
        "NOTICE",
    ]
    assert all(marker in script for marker in required)
    assert "build\\agent-runtime" in script
    assert "cargo-xwin-0.23.0" in script
    assert "x86_64-pc-windows-msvc" in script
    assert 'XwinVersion = "17"' in script
    assert 'XwinSdkVersion = "10.0.26100"' in script
    assert 'XwinCrtVersion = "14.44.17.14"' in script
    assert 'XwinCrossCompiler = "clang"' in script
    assert "windows-msvc-sysroot/releases/download/2026-01-16" in script
    assert "AWS_LC_SYS_PREBUILT_NASM" in script
    assert "$env:AWS_LC_SYS_CFLAGS =" not in script
    assert '"CFLAGS", "CXXFLAGS", "AWS_LC_SYS_CFLAGS"' in script
    assert "OPENSSL_NO_SSE2_FOR_TESTING" not in script
    assert "$env:CFLAGS =" not in script
    assert "$env:CXXFLAGS =" not in script
    assert 'XWIN_ARCH = "x86_64"' in script
    assert "ItemType Junction" in script
    assert "status --porcelain" in script
    assert "git clone" not in script.lower()
    assert "Invoke-WebRequest" not in script
    assert "MiniMax_API_KEY" not in script


def test_cargo_xwin_patch_removes_only_the_incompatible_intrinsic_include():
    patch = CARGO_XWIN_PATCH.read_text(encoding="utf-8")
    removed_lines = [line for line in patch.splitlines() if line.startswith("-")]
    added_lines = [line for line in patch.splitlines() if line.startswith("+")]

    assert sum(
        "-I{dir}/include/__msvc_vcruntime_intrinsics" in line
        for line in removed_lines
    ) == 4
    assert all(
        "-I{dir}/include/__msvc_vcruntime_intrinsics" not in line
        for line in added_lines
    )
    assert "--target={target_no_vendor}" in patch
    assert "-I{dir}/include/c++/stl" in patch
    assert "-L{dir}/lib/{target_unknown_vendor}" in patch
    assert "set(COMPILE_FLAGS" in patch


def test_cargo_xwin_patch_keeps_its_upstream_mit_license():
    checker = _load_checker()

    assert checker._sha256(CARGO_XWIN_LICENSE) == CARGO_XWIN_LICENSE_SHA256


def test_build_script_rebuilds_a_patched_driver_without_mutating_registry_source():
    script = BUILD_SCRIPT.read_text(encoding="utf-8")

    required = [
        "CargoXwinSourceDir",
        "LlvmBinDir",
        "lld-link.exe",
        ORIGINAL_CARGO_XWIN_CLANG_RS_SHA256,
        "cargo-xwin-0.23.0-clang-resource-intrinsics.patch",
        "cargo-xwin-0.23.0-traceusb",
        "Cargo.lock",
        "--no-index",
        "--unidiff-zero",
        "--check",
        "Copy-Item",
        "--manifest-path",
        "driver_source_sha256",
        "driver_lock_sha256",
        "driver_patch_sha256",
        "driver_binary_sha256",
        "llvm_clang_version",
        "llvm_lld_link_version",
        "https://github.com/rust-cross/cargo-xwin",
        'CargoXwinLicense = "MIT"',
    ]
    assert all(marker in script for marker in required)
    assert "Remove-Item -LiteralPath $ResolvedCargoXwinSourceDir" not in script
    assert "source_modified = $true" in script
    assert '$env:PATH = "$ResolvedLlvmBinDir;$env:PATH"' in script
    assert "$env:PATH = $PreviousPath" in script


def test_codex_source_patch_is_traceusb_only_and_adds_a_focused_rust_test():
    patch = CODEX_SOURCE_PATCH.read_text(encoding="utf-8")

    assert {
        line.split()[2]
        for line in patch.splitlines()
        if line.startswith("diff --git ")
    } == {
        "a/codex-rs/core/src/mcp_tool_call.rs",
        "a/codex-rs/core/src/mcp_tool_call_tests.rs",
        "a/codex-rs/core/src/tools/parallel.rs",
    }
    assert 'const TRACEUSB_MCP_SERVER_NAME: &str = "traceusb";' in patch
    assert (
        'const TRACEUSB_RUNTIME_CALL_ID_META_KEY: &str = "traceusb/runtimeCallId";'
        in patch
    )
    assert "if server == TRACEUSB_MCP_SERVER_NAME" in patch
    assert "serde_json::Value::String(call_id.to_string())" in patch
    assert "traceusb_mcp_tool_call_request_meta_includes_runtime_call_id" in patch
    assert '"ordinary_server"' in patch
    normalized_patch = "\n".join(
        line[1:] if line.startswith("+") else line for line in patch.splitlines()
    )
    assert (
        "ordinary_meta\n            .get(TRACEUSB_RUNTIME_CALL_ID_META_KEY)\n            .is_none()"
        in normalized_patch
    )
    assert "TraceUsbSerialDispatcher" in patch
    assert "should_use_traceusb_serial_dispatcher" in patch
    assert 'TRACEUSB_MCP_NAMESPACE: &str = "mcp__traceusb"' in patch
    assert "ToolCallSource::Direct" in patch
    assert "supports_parallel_tool_calls" in patch
    assert "traceusb_serial_dispatcher_first_permit_blocks_second" in patch
    assert "traceusb_serial_dispatcher_middle_drop_preserves_active_barrier" in patch
    assert '"custom_server"' not in "\n".join(
        line[1:] for line in patch.splitlines() if line.startswith("+")
    )


def test_build_script_applies_codex_patch_only_to_staged_source_with_provenance():
    script = BUILD_SCRIPT.read_text(encoding="utf-8")

    required = [
        "Initialize-PatchedCodexSource",
        "codex-b24aa201-traceusb-runtime-call-id.patch",
        '"-c", "core.longpaths=true", "worktree", "add", "--force", "--detach"',
        '"apply", "--check"',
        "source_base_commit",
        "source_patch_file",
        "source_patch_sha256",
        "PatchApplied = $true",
        'PatchApplyMode = "detached-worktree"',
        "source_patch_applied = $PatchedCodexSource.PatchApplied",
        "source_patch_apply_mode = $PatchedCodexSource.PatchApplyMode",
        "source_patch_files = $PatchedCodexSource.PatchedFiles",
        "source_modified = $true",
        '"codex-rs/core/src/tools/parallel.rs"',
        "$PatchedParallelSource",
        "$RequiredTraceUsbDispatcherMarkers",
        "should_use_traceusb_serial_dispatcher",
        'TRACEUSB_MCP_NAMESPACE: &str = \"mcp__traceusb\"',
        "ToolCallSource::Direct",
        "supports_parallel_tool_calls",
    ]
    assert all(marker in script for marker in required)
    assert '-LiteralPath (Join-Path $SourceDir "codex-rs")' not in script
    assert "-WorkingDirectory (Join-Path $PatchedCodexSource.SourceDir \"codex-rs\")" in script
    assert "-WorkingDirectory (Join-Path $ResolvedSourceDir \"codex-rs\")" not in script


def test_capability_manifest_is_fail_closed():
    checker = _load_checker()

    accepted = checker.evaluate_tool_manifest(["update_plan"])
    assert accepted["status"] == "pass"
    assert accepted["unexpected_tools"] == []

    rejected = checker.evaluate_tool_manifest(
        [
            "update_plan",
            "shell",
            "exec_command",
            "apply_patch",
            "view_image",
            "web_search",
            "browser.open",
            "list_mcp_resources",
            "list_mcp_resource_templates",
            "read_mcp_resource",
            "mcp__traceusb.case_status_read",
            "mcp__traceusb__case_status_read",
        ]
    )
    assert rejected["status"] == "fail"
    assert rejected["unexpected_tools"] == [
        "apply_patch",
        "browser.open",
        "exec_command",
        "list_mcp_resource_templates",
        "list_mcp_resources",
        "mcp__traceusb.case_status_read",
        "mcp__traceusb__case_status_read",
        "read_mcp_resource",
        "shell",
        "view_image",
        "web_search",
    ]


def test_live_mcp_runtime_probe_contract_is_pinned_and_secret_free():
    probe = (ROOT / "scripts" / "check_agent_mcp_runtime_bridge.py").read_text(
        encoding="utf-8"
    )

    required = [
        "traceusb.agent_mcp_runtime_probe.v1",
        "TRACEUSB_MCP_CAPABILITY",
        "TRACEUSB_MCP_RUNTIME_INSTANCE_ID",
        "bearer_token_env_var",
        "/internal/agent/mcp",
        "EXPECTED_DOMAIN_TOOL_COUNT = 42",
        "TRACEUSB_DOMAIN_MCP_TOOL_ORDER",
        "_expected_traceusb_wire_namespace",
        "list_mcp_resources",
        "read_mcp_resource",
        "manifest_exact_each_request",
        "traceusb_wire_schema_exact_each_request",
        "forbidden_schema_keys_absent_each_request",
        "mcp_output_schema_omitted_from_responses_wire",
        "mcp_resource_calls_fail_closed",
        "mcp_resource_errors_exact",
        "mcp_tool_results_strict_json_valid",
        "confirmation_cross_run_protocol",
        "request_session_revoked",
        "status_read_from_new_run",
        "mcp_claim_tool_result_completed",
        "call-traceusb-claim-propose",
        "claim_projection",
        "claim_evidence_gate_passed",
        "claim_audit_db_exact",
        "claim_audit_log_mirror_exact",
        "store_backed_confirmed_adapter_exact",
        "tuple(claim_projection.valid_evidence_ids)",
        "(command_call.tool_call_id,)",
        "terminal_narrative_advisory_not_confirmed",
        "model_validate_json(payload, strict=True)",
        "command_evidence_checks",
        "command_bytes_exact",
        "command_preview_marker_present",
        "evidence_file_exact",
        "audit_log_valid",
        '"policy_approval_id": ""',
        '"policy_audit_ids": []',
        "expected_audit_details",
        "capability_absent_from_model_requests",
        "capability_absent_from_runtime_and_case_state",
        "capability_absent_from_runtime_process_output",
        "command_evidence_complete",
        "auth_json_absent",
        "windows_command_max_timeout_seconds",
        "mcp_tool_timeout_seconds",
        "mcp_tool_deadline_margin_seconds",
        "mcp_tool_deadline_exceeds_command_timeout",
        "command_timeout_schema_matches_contract",
        "traceusb/runtimeCallId",
        "runtime_call_id_triplets_exact",
        "runtime_call_occurrences_exact",
        "runtime_call_tool_input_exact",
        "runtime_call_thread_turn_exact",
        "runtime_call_metadata_absent_from_model_requests",
        "SQLiteRuntimeProjectionStore",
        "RuntimeEventProjector",
        "parse_runtime_notification",
        "durable_projection_status",
        "durable_step_count",
        "durable_completed_tool_call_count",
        "durable_terminal_status",
        "terminal_artifact_has_no_runtime_call_id",
        "terminal_artifact_deterministic_bytes_exact",
        "terminal_audit_db_exact",
        "terminal_audit_log_mirror_exact",
        "command_handler_executed_once",
        "completed_call_exact_replay",
        "minimax_key_absent_from_model_requests",
        "minimax_key_absent_from_runtime_and_case_state",
        "minimax_key_absent_from_runtime_process_output",
        "probe_root = probe_root.resolve()",
        "runtime_output_readers_drained",
        "runtime_stdout_projection_error_method",
        "runtime_stdout_projection_error_code",
        "runtime_traceusb_tool_classification_status",
        "runtime_resource_bookkeeping_items_exact",
        "runtime_resource_bookkeeping_started_count",
        "runtime_resource_bookkeeping_completed_count",
        "runtime_domain_tool_items_exact",
        "runtime_traceusb_unknown_tool_count",
    ]
    assert all(marker in probe for marker in required)
    assert 'bearer_token = "' not in probe


def test_live_mcp_probe_deadline_exceeds_windows_command_schema_maximum():
    probe = _load_mcp_probe()
    schema_maximum = probe.WindowsCommandExecuteInput.model_json_schema()["properties"][
        "timeout_seconds"
    ]["maximum"]

    assert schema_maximum == probe.WINDOWS_COMMAND_MAX_TIMEOUT_SECONDS == 180
    assert probe.MCP_TOOL_TIMEOUT_SECONDS == 240
    assert probe.MCP_TOOL_DEADLINE_MARGIN_SECONDS == 60
    assert probe.MCP_TOOL_TIMEOUT_SECONDS > schema_maximum

    materialized = probe._materialize_config(
        CONFIG_TEMPLATE,
        gateway_port=12345,
        mcp_port=23456,
    )
    assert "tool_timeout_sec = 240" in materialized
    assert "tool_timeout_sec = 180" not in materialized


def test_live_mcp_probe_requires_exact_command_output_previews_with_marker():
    probe = _load_mcp_probe()

    assert probe.EXPECTED_COMMAND_STDOUT_PREVIEW == {
        "byte_count": len(probe.EXPECTED_COMMAND_STDOUT),
        "encoding": "utf-8-errors-replace",
        "truncated": False,
        "head": "traceusb-runtime-mcp-command\r\n",
        "tail": "",
    }
    assert probe.EXPECTED_COMMAND_STDERR_PREVIEW == {
        "byte_count": 0,
        "encoding": "utf-8-errors-replace",
        "truncated": False,
        "head": "",
        "tail": "",
    }
    assert probe.COMMAND_PREVIEW_MARKER in "".join(
        probe.EXPECTED_COMMAND_STDOUT_PREVIEW[key] for key in ("head", "tail")
    )
    verify_source = inspect.getsource(probe._verify_command_evidence)
    assert '"stdout_preview": EXPECTED_COMMAND_STDOUT_PREVIEW' in verify_source
    assert '"stderr_preview": EXPECTED_COMMAND_STDERR_PREVIEW' in verify_source


def test_live_mcp_probe_projects_stdout_notifications_in_exact_order():
    probe = _load_mcp_probe()

    class RecordingProjector:
        def __init__(self):
            self.event_types = []

        def project(self, event):
            self.event_types.append(event.event_type)

    projector = RecordingProjector()
    stdout_lines = [
        json.dumps({"id": 1, "result": {}}),
        json.dumps(
            {
                "method": "thread/started",
                "params": {"thread": {"id": "thread-exact"}},
            }
        ),
        json.dumps({"method": "turn/plan/updated", "params": {}}),
        json.dumps(
            {
                "method": "turn/started",
                "params": {
                    "threadId": "thread-exact",
                    "turn": {"id": "turn-exact", "status": "inProgress"},
                },
            }
        ),
        json.dumps(
            {
                "method": "item/started",
                "params": {
                    "threadId": "thread-exact",
                    "turnId": "turn-exact",
                    "startedAtMs": 1,
                    "item": {
                        "id": "call-exact",
                        "type": "mcpToolCall",
                        "server": "traceusb",
                        "tool": "case_status_read",
                        "arguments": {},
                    },
                },
            }
        ),
        json.dumps(
            {
                "method": "item/completed",
                "params": {
                    "threadId": "thread-exact",
                    "turnId": "turn-exact",
                    "completedAtMs": 2,
                    "item": {
                        "id": "call-exact",
                        "type": "mcpToolCall",
                        "server": "traceusb",
                        "tool": "case_status_read",
                        "arguments": {},
                        "status": "completed",
                        "result": {},
                    },
                },
            }
        ),
        json.dumps(
            {
                "method": "item/completed",
                "params": {
                    "threadId": "thread-exact",
                    "turnId": "turn-exact",
                    "completedAtMs": 3,
                    "item": {
                        "id": "message-exact",
                        "type": "agentMessage",
                        "text": "complete",
                    },
                },
            }
        ),
        json.dumps(
            {
                "method": "turn/completed",
                "params": {
                    "threadId": "thread-exact",
                    "turn": {"id": "turn-exact", "status": "completed"},
                },
            }
        ),
    ]

    result = probe._project_runtime_stdout_notifications(
        stdout_lines,
        projector,
    )

    assert result["runtime_stdout_projection_status"] == "pass"
    assert result["runtime_response_or_request_count"] == 1
    assert result["runtime_notification_count"] == 7
    assert result["runtime_ignored_notification_count"] == 1
    assert result["runtime_projected_event_types"] == [
        "thread_started",
        "turn_started",
        "mcp_tool_call_started",
        "mcp_tool_call_completed",
        "agent_message_completed",
        "turn_completed",
    ]
    assert projector.event_types == result["runtime_projected_event_types"]


def test_live_mcp_probe_reports_only_safe_notification_identity_on_projection_error():
    probe = _load_mcp_probe()

    class NoopProjector:
        def project(self, _event):
            raise AssertionError("unsupported notification must not project")

    result = probe._project_runtime_stdout_notifications(
        [json.dumps({"method": "unexpected/notification", "params": {}})],
        NoopProjector(),
        secret_values=("must-not-leak",),
    )

    assert result["runtime_stdout_projection_status"] == "fail"
    assert result["runtime_stdout_projection_error"] == (
        "stdout_line_1:RuntimeProtocolFailure"
    )
    assert result["runtime_stdout_projection_error_line"] == 1
    assert result["runtime_stdout_projection_error_method"] == (
        "unexpected/notification"
    )
    assert result["runtime_stdout_projection_error_code"] == "notification_method"
    assert "must-not-leak" not in json.dumps(result)


def _runtime_traceusb_item_line(
    *,
    method: str,
    call_id: str,
    tool_name: str,
    arguments=None,
):
    time_key = "startedAtMs" if method == "item/started" else "completedAtMs"
    item = {
        "id": call_id,
        "type": "mcpToolCall",
        "server": "traceusb",
        "tool": tool_name,
        "arguments": arguments or {},
        "status": "inProgress" if method == "item/started" else "completed",
    }
    if method == "item/completed":
        item["result"] = {"content": []}
    return json.dumps(
        {
            "method": method,
            "params": {
                "threadId": "thread-exact",
                "turnId": "turn-exact",
                time_key: 1,
                "item": item,
            },
        }
    )


def _expected_traceusb_runtime_item_lines(probe):
    calls = {
        **probe.EXPECTED_RESOURCE_RUNTIME_CALLS,
        **probe.EXPECTED_DOMAIN_RUNTIME_CALLS,
    }
    arguments_by_tool = {
        "evidence_search": {"query": probe.COMMAND_PREVIEW_MARKER},
        "final_report_draft_generate": {"variant": "brief"},
        "windows_command_execute": {
            "command_text": probe.PROBE_COMMAND_TEXT,
            "shell_type": "powershell",
        },
    }
    return [
        _runtime_traceusb_item_line(
            method=method,
            call_id=call_id,
            tool_name=tool_name,
            arguments=arguments_by_tool.get(tool_name, {}),
        )
        for call_id, tool_name in calls.items()
        for method in ("item/started", "item/completed")
    ]


def test_live_probe_classifies_three_resource_and_ten_domain_calls_exactly():
    probe = _load_mcp_probe()

    result = probe._inspect_runtime_stdout_traceusb_tool_calls(
        _expected_traceusb_runtime_item_lines(probe)
    )

    assert result["runtime_traceusb_tool_classification_status"] == "pass"
    assert result["runtime_resource_bookkeeping_items_exact"] is True
    assert result["runtime_resource_bookkeeping_started_count"] == 3
    assert result["runtime_resource_bookkeeping_completed_count"] == 3
    assert result["runtime_domain_tool_items_exact"] is True
    assert result["runtime_domain_tool_started_count"] == 10
    assert result["runtime_domain_tool_completed_count"] == 10
    assert result["runtime_traceusb_unknown_tool_count"] == 0
    assert [call["tool_name"] for call in result["domain_started_calls"]] == [
        "case_status_read",
        "staged_attachment_list",
        "evidence_import_staged_batch",
        "windows_command_execute",
        "claim_propose",
        "claim_propose",
        "graph_hypothesis_commit",
        "task_create",
        "task_block",
        "task_resume",
    ]


@pytest.mark.parametrize(
    "tool_name",
    ["list_mcp_resource", "case_status_reads", "traceusb_unknown_tool"],
)
def test_live_probe_traceusb_unknown_or_near_tool_fails_closed(tool_name):
    probe = _load_mcp_probe()
    lines = _expected_traceusb_runtime_item_lines(probe)
    lines.append(
        _runtime_traceusb_item_line(
            method="item/started",
            call_id="call-unknown",
            tool_name=tool_name,
        )
    )

    result = probe._inspect_runtime_stdout_traceusb_tool_calls(lines)

    assert result["runtime_traceusb_tool_classification_status"] == "fail"
    assert result["runtime_traceusb_unknown_tool_count"] == 1


def test_live_probe_extra_exact_domain_tool_call_fails_closed():
    probe = _load_mcp_probe()
    lines = _expected_traceusb_runtime_item_lines(probe)
    for method in ("item/started", "item/completed"):
        lines.append(
            _runtime_traceusb_item_line(
                method=method,
                call_id="call-extra-domain",
                tool_name="case_status_read",
            )
        )

    result = probe._inspect_runtime_stdout_traceusb_tool_calls(lines)

    assert result["runtime_traceusb_tool_classification_status"] == "fail"
    assert result["runtime_domain_tool_items_exact"] is False
    assert result["runtime_traceusb_unknown_tool_count"] == 0


def test_runtime_call_correlation_is_order_independent_for_identical_tool_inputs():
    probe = _load_mcp_probe()
    model_calls = [
        {
            "runtime_call_id": "call-identical-a",
            "tool_name": "case_status_read",
            "arguments": {},
        },
        {
            "runtime_call_id": "call-identical-b",
            "tool_name": "case_status_read",
            "arguments": {},
        },
    ]
    started_calls = [
        {
            "thread_id": "thread-exact",
            "turn_id": "turn-exact",
            **call,
        }
        for call in model_calls
    ]
    # Simulate the HTTP side of two concurrent identical calls arriving in the
    # reverse order. Correlation must use runtime_call_id, never FIFO.
    mcp_calls = [
        {
            "thread_id": "thread-exact",
            "turn_id": "turn-exact",
            **call,
        }
        for call in reversed(model_calls)
    ]

    result = probe._inspect_runtime_call_correlation(
        model_calls=model_calls,
        started_calls=started_calls,
        mcp_calls=mcp_calls,
        expected_thread_id="thread-exact",
        expected_turn_id="turn-exact",
    )

    assert result["status"] == "pass"
    assert result["runtime_call_id_triplets_exact"] is True
    assert result["runtime_call_tool_input_exact"] is True
    assert result["runtime_call_thread_turn_exact"] is True
    assert result["mcp_arrival_call_ids"] == [
        "call-identical-b",
        "call-identical-a",
    ]


def test_runtime_call_correlation_fails_closed_on_same_id_input_conflict():
    probe = _load_mcp_probe()
    model_calls = [
        {
            "runtime_call_id": "call-conflict",
            "tool_name": "case_status_read",
            "arguments": {},
        }
    ]

    result = probe._inspect_runtime_call_correlation(
        model_calls=model_calls,
        started_calls=[
            {
                "thread_id": "thread-exact",
                "turn_id": "turn-exact",
                **model_calls[0],
            }
        ],
        mcp_calls=[
            {
                "thread_id": "thread-exact",
                "turn_id": "turn-exact",
                "runtime_call_id": "call-conflict",
                "tool_name": "case_status_read",
                "arguments": {"unexpected": True},
            }
        ],
        expected_thread_id="thread-exact",
        expected_turn_id="turn-exact",
    )

    assert result["status"] == "fail"
    assert result["runtime_call_id_triplets_exact"] is True
    assert result["runtime_call_tool_input_exact"] is False


def test_runtime_call_correlation_rejects_duplicate_transport_occurrences():
    probe = _load_mcp_probe()
    call = {
        "thread_id": "thread-exact",
        "turn_id": "turn-exact",
        "runtime_call_id": "call-duplicate",
        "tool_name": "case_status_read",
        "arguments": {},
    }

    result = probe._inspect_runtime_call_correlation(
        model_calls=[
            {
                key: value
                for key, value in call.items()
                if key not in {"thread_id", "turn_id"}
            }
        ],
        started_calls=[call, dict(call)],
        mcp_calls=[call],
        expected_thread_id="thread-exact",
        expected_turn_id="turn-exact",
    )

    assert result["status"] == "fail"
    assert result["runtime_call_occurrences_exact"] is False
    assert result["runtime_call_id_triplets_exact"] is False


def _runtime_probe_wire_request(expected_namespace, namespace=None):
    traceusb_namespace = json.loads(
        json.dumps(namespace or expected_namespace, ensure_ascii=False)
    )
    return {
        "tools": [
            {"type": "function", "name": "update_plan"},
            {"type": "function", "name": "list_mcp_resources"},
            {"type": "function", "name": "list_mcp_resource_templates"},
            {"type": "function", "name": "read_mcp_resource"},
            traceusb_namespace,
        ]
    }


def test_live_mcp_probe_requires_exact_schema_on_every_model_request(tmp_path: Path):
    probe = _load_mcp_probe()
    tools = probe.InvestigationToolRegistry(probe.RuntimePaths.from_home(tmp_path))
    expected_namespace = probe._expected_traceusb_wire_namespace(tools)
    good = _runtime_probe_wire_request(expected_namespace)

    accepted = probe._inspect_manifests(
        [good, _runtime_probe_wire_request(expected_namespace)],
        expected_traceusb_namespace=expected_namespace,
    )

    assert len(expected_namespace["tools"]) == 42
    assert {
        item["name"] for item in expected_namespace["tools"]
    } == set(probe.TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
    assert accepted["manifest_exact_each_request"] is True
    assert accepted["traceusb_wire_schema_exact_each_request"] is True
    assert accepted["forbidden_schema_keys_absent_each_request"] is True

    broadened_namespace = json.loads(
        json.dumps(expected_namespace, ensure_ascii=False)
    )
    broadened_namespace["tools"][1]["parameters"]["properties"]["case_id"] = {
        "type": "string"
    }
    broadened = probe._inspect_manifests(
        [good, _runtime_probe_wire_request(expected_namespace, broadened_namespace)],
        expected_traceusb_namespace=expected_namespace,
    )

    assert broadened["manifest_exact_each_request"] is True
    assert broadened["traceusb_wire_schema_exact_each_request"] is False
    assert broadened["forbidden_schema_keys_absent_each_request"] is False

    duplicated = _runtime_probe_wire_request(expected_namespace)
    duplicated["tools"].append({"type": "function", "name": "update_plan"})
    assert probe._inspect_manifests(
        [good, duplicated],
        expected_traceusb_namespace=expected_namespace,
    )[
        "manifest_exact_each_request"
    ] is False


def test_live_mcp_probe_confirmation_cross_run_protocol_is_deterministic(
    tmp_path: Path,
):
    probe = _load_mcp_probe()

    result = probe._verify_confirmation_cross_run_protocol(
        probe.RuntimePaths.from_home(tmp_path)
    )

    assert result["status"] == "pass"
    assert result["request_completed"] is True
    assert result["request_session_revoked"] is True
    assert result["completed_replay_exact"] is True
    assert result["replay_session_revoked"] is True
    assert result["decision_resolved"] is True
    assert result["continuation_message_exact"] is True
    assert result["status_read_from_new_run"] is True
    assert result["status_session_active"] is True
    assert result["durable_authority_exact"] is True
    assert result["no_fact_side_effects"] is True
    assert result["source_run_id"] != result["continuation_run_id"]


def test_live_mcp_probe_strictly_parses_results_resources_and_request_secrets(
    tmp_path: Path,
):
    probe = _load_mcp_probe()
    payload = {
        "schema_version": "traceusb.tool_outcome.v1",
        "tool_name": "case_status_read",
        "status": "completed",
        "summary": "当前 Case 包含 0 Evidence、0 Task、0 blocker。",
        "details": {},
        "evidence_ids": [],
        "artifact_refs": [],
        "audit_ids": [],
        "side_effects": {
            "writes_case_db": False,
            "writes_files": False,
            "writes_audit": False,
            "calls_llm": False,
            "executes_command": False,
        },
        "error_code": "",
        "error_detail": "",
        "retryable": False,
    }

    def requests_for(output):
        return [
            {},
            {
                "input": [
                    {
                        "type": "function_call_output",
                        "call_id": "call-test",
                        "output": output,
                    }
                ]
            },
        ]

    valid_output = "Wall time: 0.01 seconds\nOutput:\n" + json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    outcome = probe._parse_tool_outcome(requests_for(valid_output), call_id="call-test")
    assert probe._case_status_outcome_is_exact(outcome) is True

    wrong_type = {**payload, "retryable": "false"}
    wrong_type_output = "Wall time: 0.01 seconds\nOutput:\n" + json.dumps(
        wrong_type,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    assert probe._parse_tool_outcome(
        requests_for(wrong_type_output), call_id="call-test"
    ) is None

    resource_call_id = "call-list-mcp-resources"
    exact_resource = requests_for(probe.EXPECTED_RESOURCE_ERRORS[resource_call_id])
    exact_resource[1]["input"][0]["call_id"] = resource_call_id
    assert probe._resource_result_is_exact_error(
        exact_resource,
        call_id=resource_call_id,
    ) is True
    exact_resource[1]["input"][0]["output"] += " but no error"
    assert probe._resource_result_is_exact_error(
        exact_resource,
        call_id=resource_call_id,
    ) is False

    capability = "synthetic-capability-never-model-visible"
    tools = probe.InvestigationToolRegistry(probe.RuntimePaths.from_home(tmp_path))
    request = _runtime_probe_wire_request(
        probe._expected_traceusb_wire_namespace(tools)
    )
    assert probe._request_bodies_absent_secret([request], capability) is True
    request["input"] = [{"type": "message", "content": capability}]
    assert probe._request_bodies_absent_secret([request], capability) is False


def test_capability_manifest_extracts_hosted_tool_types():
    checker = _load_checker()
    requests = [
        {
            "tools": [
                {"type": "function", "name": "update_plan"},
                {"type": "web_search", "external_web_access": False},
            ]
        }
    ]

    names = checker._extract_tool_names(requests)

    assert names == ["update_plan", "web_search"]
    assert checker.evaluate_tool_manifest(names)["status"] == "fail"


def test_capability_manifest_extracts_canonical_namespace_tool_identity():
    checker = _load_checker()
    requests = [
        {
            "tools": [
                {
                    "type": "namespace",
                    "name": "mcp__traceusb",
                    "tools": [
                        {"name": "case_status_read", "description": "read"},
                        {"name": "claim_propose", "description": "claim"},
                        {"name": "windows_command_execute", "description": "command"},
                    ],
                }
            ]
        }
    ]

    names = checker._extract_tool_names(requests)

    assert names == [
        "mcp__traceusb.case_status_read",
        "mcp__traceusb.claim_propose",
        "mcp__traceusb.windows_command_execute",
    ]
    assert checker.evaluate_tool_manifest(names)["status"] == "fail"


def test_disabled_tool_probe_covers_host_capability_families():
    checker = _load_checker()

    assert checker.DISABLED_TOOL_PROBE_NAMES == (
        "shell",
        "exec_command",
        "apply_patch",
        "view_image",
        "web_search",
        "request_user_input",
        "skills",
    )


def test_component_manifest_validator_checks_hash_and_provenance(tmp_path: Path):
    checker = _load_checker()
    runtime_path = tmp_path / "traceusb-agent-runtime.exe"
    runtime_path.write_bytes(b"runtime-test-double")
    driver_path = (
        tmp_path
        / "build-tools"
        / "cargo-xwin-0.23.0-traceusb"
        / "target"
        / "release"
        / "cargo-xwin.exe"
    )
    driver_path.parent.mkdir(parents=True)
    driver_path.write_bytes(b"cargo-xwin-test-double")
    component_path = tmp_path / "component.json"
    component = checker.build_component_probe_manifest(
        runtime_path=runtime_path,
        upstream_commit="b24aa20107f365a1d0f06de9e0b28df5c516c7dd",
    )
    component["build"]["driver_binary_sha256"] = checker._sha256(driver_path)
    component_path.write_text(json.dumps(component), encoding="utf-8")

    result = checker.validate_component_manifest(component_path, runtime_path)

    assert result["status"] == "pass"
    assert result["binary_sha256_matches"] is True
    assert result["upstream_commit_matches"] is True
    assert result["source_patch_provenance_valid"] is True
    assert result["source_patch_sha256_matches"] is True
    assert result["source_patch_apply_mode_matches"] is True
    assert result["source_patch_files_match"] is True
    assert result["toolchain_provenance_valid"] is True
    assert result["driver_patch_sha256_matches"] is True
    assert result["driver_binary_sha256_matches"] is True

    component["build"]["source_patch_sha256"] = "f" * 64
    component_path.write_text(json.dumps(component), encoding="utf-8")
    tampered_source_patch = checker.validate_component_manifest(
        component_path,
        runtime_path,
    )

    assert tampered_source_patch["status"] == "fail"
    assert tampered_source_patch["source_patch_provenance_valid"] is False
    assert tampered_source_patch["source_patch_sha256_matches"] is False

    component["build"]["source_patch_sha256"] = checker._sha256(CODEX_SOURCE_PATCH)
    component["build"]["source_patch_applied"] = False
    component_path.write_text(json.dumps(component), encoding="utf-8")
    unapplied_source_patch = checker.validate_component_manifest(
        component_path,
        runtime_path,
    )

    assert unapplied_source_patch["status"] == "fail"
    assert unapplied_source_patch["source_patch_provenance_valid"] is False

    component["build"]["source_patch_applied"] = True

    component["build"]["driver_source_sha256"] = "f" * 64
    component_path.write_text(json.dumps(component), encoding="utf-8")
    tampered = checker.validate_component_manifest(component_path, runtime_path)

    assert tampered["status"] == "fail"
    assert tampered["toolchain_provenance_valid"] is False

    component["build"]["driver_source_sha256"] = checker.CARGO_XWIN_SOURCE_SHA256
    component["build"]["driver_patch_sha256"] = "f" * 64
    component_path.write_text(json.dumps(component), encoding="utf-8")
    tampered_patch = checker.validate_component_manifest(component_path, runtime_path)

    assert tampered_patch["status"] == "fail"
    assert tampered_patch["driver_patch_sha256_matches"] is False

    component["build"]["driver_patch_sha256"] = checker._sha256(CARGO_XWIN_PATCH)
    component_path.write_text(json.dumps(component), encoding="utf-8")
    driver_path.write_bytes(b"tampered-driver")
    tampered_driver = checker.validate_component_manifest(component_path, runtime_path)

    assert tampered_driver["status"] == "fail"
    assert tampered_driver["driver_binary_sha256_matches"] is False


def test_component_manifest_validator_rejects_missing_patched_driver(tmp_path: Path):
    checker = _load_checker()
    runtime_path = tmp_path / "traceusb-agent-runtime.exe"
    runtime_path.write_bytes(b"runtime-test-double")
    component_path = tmp_path / "component.json"
    component = checker.build_component_probe_manifest(
        runtime_path=runtime_path,
        upstream_commit="b24aa20107f365a1d0f06de9e0b28df5c516c7dd",
    )
    component["build"]["driver_binary_sha256"] = "0" * 64
    component_path.write_text(json.dumps(component), encoding="utf-8")

    result = checker.validate_component_manifest(component_path, runtime_path)

    assert result["status"] == "fail"
    assert result["toolchain_provenance_valid"] is False
    assert result["driver_binary_sha256_matches"] is None


def test_capability_probe_defaults_to_stable_host_environment_mode():
    checker = _load_checker()
    source = inspect.getsource(checker.main)

    assert 'choices=("default", "none"), default="default"' in source
