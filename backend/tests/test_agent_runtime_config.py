from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.agent_runtime_config import (
    AgentRuntimeComponentError,
    agent_runtime_state_root,
    materialize_agent_runtime_config,
    resolve_agent_runtime_component,
)
from app.services.agent_runtime_process import build_runtime_environment
from app.services.cases import create_case_workspace


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"


def _sha(data: bytes) -> str:
    return sha256(data).hexdigest()


def _component(tmp_path: Path):
    runtime = RuntimePaths.from_home(tmp_path)
    root = tmp_path / "runtime" / "agent"
    component = root / COMMIT
    config_dir = root / "config"
    component.mkdir(parents=True)
    config_dir.mkdir(parents=True)
    binary = component / "traceusb-agent-runtime.exe"
    template = config_dir / "traceusb-runtime.toml"
    binary_bytes = b"synthetic-agent-runtime"
    template_bytes = (
        b'model = "traceusb-runtime-probe"\n'
        b'model_provider = "traceusb_gateway"\n'
        b'[model_providers.traceusb_gateway]\n'
        b'base_url = "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1"\n'
        b'wire_api = "responses"\n'
        b'requires_openai_auth = false\n'
    )
    binary.write_bytes(binary_bytes)
    template.write_bytes(template_bytes)
    (root / "codex-source.lock.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.codex_source_lock.v1",
                "repository": "https://github.com/openai/codex",
                "commit": COMMIT,
                "license": "Apache-2.0",
                "build_component": "traceusb-agent-runtime",
                "release_artifacts": {
                    "runtime_binary_sha256": _sha(binary_bytes),
                    "runtime_config_sha256": _sha(template_bytes),
                },
            }
        ),
        encoding="utf-8",
    )
    return runtime, binary, template


def test_resolves_pinned_runtime_component_and_exact_hashes(tmp_path: Path):
    runtime, binary, template = _component(tmp_path)

    component = resolve_agent_runtime_component(runtime)

    assert component.commit == COMMIT
    assert component.executable == binary.resolve()
    assert component.config_template == template.resolve()
    assert component.binary_sha256 == _sha(binary.read_bytes())
    assert component.config_sha256 == _sha(template.read_bytes())


@pytest.mark.parametrize("target", ["binary", "config"])
def test_runtime_component_tamper_fails_closed(tmp_path: Path, target: str):
    runtime, binary, template = _component(tmp_path)
    (binary if target == "binary" else template).write_bytes(b"tampered")

    with pytest.raises(AgentRuntimeComponentError, match="integrity"):
        resolve_agent_runtime_component(runtime)


def test_materialized_config_binds_random_ports_without_secret_values(tmp_path: Path):
    runtime, _binary, _template = _component(tmp_path)
    component = resolve_agent_runtime_component(runtime)
    create_case_workspace(runtime, "CASE-20260718-HOST", "Host", "TraceUSB Lab")
    state_root = agent_runtime_state_root(
        runtime,
        "CASE-20260718-HOST",
        "AGRUN-0123456789abcdef0123456789abcdef",
    )

    config_path = materialize_agent_runtime_config(
        component,
        state_root=state_root,
        gateway_port=49152,
        mcp_port=49153,
    )
    content = config_path.read_text(encoding="utf-8")

    assert config_path == state_root / "config.toml"
    assert "{TRACEUSB_GATEWAY_PORT}" not in content
    assert 'base_url = "http://127.0.0.1:49152/v1"' in content
    assert 'url = "http://127.0.0.1:49153/internal/agent/mcp"' in content
    assert (
        '"X-TraceUSB-Gateway-Capability" = "TRACEUSB_GATEWAY_CAPABILITY"'
        in content
    )
    assert (
        '"X-TraceUSB-Runtime-Instance" = "TRACEUSB_MCP_RUNTIME_INSTANCE_ID"'
        in content
    )
    assert 'bearer_token_env_var = "TRACEUSB_MCP_CAPABILITY"' in content
    assert (
        'enabled_tools = ["case_status_read", "evidence_search", '
        '"ioc_candidate_promote", "evidence_excerpt_share", '
        '"staged_attachment_list", "evidence_import_staged", '
        '"evidence_import_staged_batch", "confirmation_request", '
        '"confirmation_status_read", "notebook_summary", '
        '"timeline_read", "traceability_read", "investigation_review_generate", '
        '"final_report_draft_generate", '
        '"final_report_export", "case_evidence_bundle_generate", '
        '"windows_command_execute", "claim_propose", '
        '"graph_hypothesis_commit", "task_create", '
        '"task_block", "task_resume", "task_transition", '
        '"customer_request_pack_generate", "nat_trace_analyze", '
        '"triage_correlation_analyze", "pcap_analyze", '
        '"pcap_protocol_analyze", "web_log_analyze", '
        '"linux_triage_analyze", "persistence_analyze", "windows_evtx_parse", '
        '"windows_event_analyze", "file_sample_analyze", '
        '"safe_archive_inventory", "dns_log_analyze", '
        '"windows_host_collect", "windows_persistence_collect", '
        '"windows_authenticode_analyze", "image_ocr_analyze", '
        '"registry_hive_analyze", "yara_x_scan"]'
        in content
    )
    assert "capability-secret-value" not in content
    assert runtime.rel_to_home(state_root).as_posix() in {
        "cases/CASE-20260718-HOST/ai/runtime/"
        "AGRUN-0123456789abcdef0123456789abcdef/codex-home",
        "cases/CASE-20260718-HOST/r/"
        "AGRUN-0123456789abcdef0123456789abcdef/c",
    }


@pytest.mark.parametrize("port", [0, 65536, True])
def test_materialized_config_rejects_invalid_ports(tmp_path: Path, port):
    runtime, _binary, _template = _component(tmp_path)
    component = resolve_agent_runtime_component(runtime)

    with pytest.raises(ValueError):
        materialize_agent_runtime_config(
            component,
            state_root=tmp_path / "state",
            gateway_port=port,
            mcp_port=49153,
        )


def test_runtime_environment_injects_gateway_binding_without_host_secrets(
    tmp_path: Path,
):
    environment = build_runtime_environment(
        codex_home=tmp_path / "codex-home",
        capability="capability-secret-value",
        runtime_instance_id="runtime-instance-1",
        host_environment={
            "PATH": "C:/Windows/System32",
            "MiniMax_API_KEY": "must-not-inherit",
            "TRACEUSB_GATEWAY_UNKNOWN": "must-not-inherit",
        },
    )

    assert environment["TRACEUSB_GATEWAY_CAPABILITY"] == "capability-secret-value"
    assert environment["TRACEUSB_MCP_CAPABILITY"] == "capability-secret-value"
    assert environment["TRACEUSB_MCP_RUNTIME_INSTANCE_ID"] == "runtime-instance-1"
    assert "MiniMax_API_KEY" not in environment
    assert "TRACEUSB_GATEWAY_UNKNOWN" not in environment


def test_runtime_state_root_rejects_path_like_run_id(tmp_path: Path):
    runtime, _binary, _template = _component(tmp_path)
    create_case_workspace(runtime, "CASE-20260718-HOST", "Host", "TraceUSB Lab")

    with pytest.raises(ValueError):
        agent_runtime_state_root(runtime, "CASE-20260718-HOST", "../other-run")


def test_runtime_state_root_compacts_deep_windows_portable_paths(tmp_path: Path):
    if os.name != "nt":
        pytest.skip("Windows MAX_PATH fallback is Windows-specific.")
    deep_home = tmp_path / ("portable-root-" + ("x" * 180))
    runtime = RuntimePaths.from_home(deep_home)
    state_root = agent_runtime_state_root(
        runtime,
        "CASE-20260718-HOST",
        "AGRUN-0123456789abcdef0123456789abcdef",
    )

    assert runtime.rel_to_home(state_root).as_posix() == (
        "cases/CASE-20260718-HOST/r/"
        "AGRUN-0123456789abcdef0123456789abcdef/c"
    )
