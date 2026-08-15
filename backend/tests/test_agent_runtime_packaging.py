from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import zipfile
from pathlib import Path

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER


ROOT = Path(__file__).resolve().parents[2]
VERIFY_SCRIPT = ROOT / "scripts" / "verify_agent_runtime_component.py"
SMOKE_SCRIPT = ROOT / "scripts" / "smoke_agent_runtime.ps1"
PINNED_COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"


def _load_verifier():
    spec = importlib.util.spec_from_file_location(
        "verify_agent_runtime_component", VERIFY_SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_component(home: Path) -> Path:
    agent_root = home / "runtime" / "agent"
    component_root = agent_root / PINNED_COMMIT
    license_root = component_root / "licenses"
    config_root = agent_root / "config"
    license_root.mkdir(parents=True)
    config_root.mkdir(parents=True)
    runtime_path = component_root / "traceusb-agent-runtime.exe"
    runtime_path.write_bytes(b"traceusb-agent-runtime-test-double")
    license_path = license_root / "LICENSE"
    notice_path = license_root / "NOTICE"
    config_path = config_root / "traceusb-runtime.toml"
    license_path.write_text("Apache License 2.0", encoding="utf-8")
    notice_path.write_text("TraceUSB test notice", encoding="utf-8")
    config_path.write_text("web_search = \"disabled\"\n", encoding="utf-8")
    source_patch_sha256 = "2" * 64
    driver_patch_sha256 = "3" * 64
    driver_binary_sha256 = "4" * 64
    (agent_root / "codex-source.lock.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.codex_source_lock.v1",
                "repository": "https://github.com/openai/codex",
                "commit": PINNED_COMMIT,
                "license": "Apache-2.0",
                "build_component": "traceusb-agent-runtime",
                "release_artifacts": {
                    "runtime_binary_sha256": hashlib.sha256(
                        runtime_path.read_bytes()
                    ).hexdigest(),
                    "runtime_config_sha256": hashlib.sha256(
                        config_path.read_bytes()
                    ).hexdigest(),
                    "source_patch_sha256": source_patch_sha256,
                    "driver_patch_sha256": driver_patch_sha256,
                    "driver_binary_sha256": driver_binary_sha256,
                    "license_sha256": hashlib.sha256(
                        license_path.read_bytes()
                    ).hexdigest(),
                    "notice_sha256": hashlib.sha256(
                        notice_path.read_bytes()
                    ).hexdigest(),
                },
            }
        ),
        encoding="utf-8",
    )
    (component_root / "component.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.agent_runtime_component.v1",
                "component_name": "traceusb-agent-runtime",
                "upstream": {
                    "repository": "https://github.com/openai/codex",
                    "commit": PINNED_COMMIT,
                    "license": "Apache-2.0",
                },
                "build": {
                    "profile": "release",
                    "target": "x86_64-pc-windows-msvc",
                    "driver": "cargo-xwin-0.23.0-traceusb",
                    "driver_source_repository": "https://github.com/rust-cross/cargo-xwin",
                    "driver_source_version": "0.23.0",
                    "driver_source_license": "MIT",
                    "driver_source_sha256": "93e998f8c728d3f67f67321ba446f197296d2e8e24b0971d9ff132482b6ae4a2",
                    "driver_lock_sha256": "d56d4314178e292c6804ab7a800bd0ffbc7cc9ee235928a25ea052b4019355a4",
                    "driver_patch_file": "runtime/agent/patches/cargo-xwin-0.23.0-clang-resource-intrinsics.patch",
                    "driver_patch_sha256": driver_patch_sha256,
                    "driver_binary_sha256": driver_binary_sha256,
                    "llvm_clang_version": "clang version 22.1.8",
                    "llvm_lld_link_version": "LLD 22.1.8",
                    "source_base_commit": PINNED_COMMIT,
                    "source_modified": True,
                    "source_patch_file": "runtime/agent/patches/codex-b24aa201-traceusb-runtime-call-id.patch",
                    "source_patch_sha256": source_patch_sha256,
                    "source_patch_applied": True,
                    "source_patch_apply_mode": "detached-worktree",
                    "source_patch_files": [
                        "codex-rs/core/src/mcp_tool_call.rs",
                        "codex-rs/core/src/mcp_tool_call_tests.rs",
                        "codex-rs/core/src/tools/parallel.rs",
                    ],
                },
                "binary": {
                    "file": runtime_path.name,
                    "sha256": hashlib.sha256(runtime_path.read_bytes()).hexdigest(),
                },
                "license_files": ["licenses/LICENSE", "licenses/NOTICE"],
            }
        ),
        encoding="utf-8",
    )
    return component_root


def test_packaged_component_verifier_accepts_exact_versioned_sidecar(tmp_path: Path):
    module = _load_verifier()
    component_root = _write_component(tmp_path)

    result = module.verify_agent_runtime_component(tmp_path)

    assert result["status"] == "pass"
    assert result["agent_runtime_sidecar_present"] is True
    assert result["agent_runtime_component_manifest_valid"] is True
    assert result["agent_runtime_source_commit_matches"] is True
    assert result["agent_runtime_license_bundle_present"] is True
    assert result["component_root"] == str(component_root.resolve())


def test_packaged_component_verifier_rejects_tampered_binary(tmp_path: Path):
    module = _load_verifier()
    component_root = _write_component(tmp_path)
    (component_root / "traceusb-agent-runtime.exe").write_bytes(b"tampered")

    result = module.verify_agent_runtime_component(tmp_path)

    assert result["status"] == "fail"
    assert result["agent_runtime_component_manifest_valid"] is False


def test_packaged_component_verifier_rejects_tampered_binary_even_when_rehashed(
    tmp_path: Path,
):
    module = _load_verifier()
    component_root = _write_component(tmp_path)
    runtime_path = component_root / "traceusb-agent-runtime.exe"
    runtime_path.write_bytes(b"tampered-and-rehashed")
    component_path = component_root / "component.json"
    component = json.loads(component_path.read_text(encoding="utf-8"))
    component["binary"]["sha256"] = hashlib.sha256(runtime_path.read_bytes()).hexdigest()
    component_path.write_text(json.dumps(component), encoding="utf-8")

    result = module.verify_agent_runtime_component(tmp_path)

    assert result["status"] == "fail"
    assert result["binary_sha256_matches"] is False


def test_packaged_component_verifier_rejects_patch_provenance_tamper(
    tmp_path: Path,
):
    module = _load_verifier()
    component_root = _write_component(tmp_path)
    component_path = component_root / "component.json"
    component = json.loads(component_path.read_text(encoding="utf-8"))
    component["build"]["source_patch_sha256"] = "5" * 64
    component_path.write_text(json.dumps(component), encoding="utf-8")

    result = module.verify_agent_runtime_component(tmp_path)

    assert result["status"] == "fail"
    assert result["source_provenance_matches"] is False


def test_packaged_component_verifier_rejects_nonempty_forged_license(tmp_path: Path):
    module = _load_verifier()
    component_root = _write_component(tmp_path)
    (component_root / "licenses" / "LICENSE").write_text(
        "forged but nonempty", encoding="utf-8"
    )

    result = module.verify_agent_runtime_component(tmp_path)

    assert result["status"] == "fail"
    assert result["agent_runtime_license_bundle_present"] is False


def test_packaged_component_verifier_rejects_mutable_or_credential_state(tmp_path: Path):
    module = _load_verifier()
    component_root = _write_component(tmp_path)
    (component_root / "auth.json").write_text("{}", encoding="utf-8")

    result = module.verify_agent_runtime_component(tmp_path)

    assert result["status"] == "fail"
    assert result["forbidden_runtime_state_absent"] is False


def test_packaged_component_verifier_rejects_commit_mismatch_and_missing_license(
    tmp_path: Path,
):
    module = _load_verifier()
    component_root = _write_component(tmp_path)
    component_path = component_root / "component.json"
    component = json.loads(component_path.read_text(encoding="utf-8"))
    component["upstream"]["commit"] = "0" * 40
    component_path.write_text(json.dumps(component), encoding="utf-8")
    (component_root / "licenses" / "NOTICE").unlink()

    result = module.verify_agent_runtime_component(tmp_path)

    assert result["status"] == "fail"
    assert result["agent_runtime_source_commit_matches"] is False
    assert result["agent_runtime_license_bundle_present"] is False


def _write_package_manifest(home: Path) -> None:
    manifest = home / "manifests" / "package_manifest.sha256"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    for path in sorted(item for item in home.rglob("*") if item.is_file()):
        if path == manifest:
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        entries.append(f"{digest}  {path.relative_to(home).as_posix()}")
    manifest.write_text("\n".join(entries) + "\n", encoding="utf-8")


def _write_minimal_portable_source(home: Path) -> None:
    files = {
        "TraceUSB.exe": b"synthetic-launcher",
        "AGENTS.md": b"synthetic agents",
        "README_PORTABLE.md": b"synthetic readme",
        "backend/app/__init__.py": b"",
        "backend/pyproject.toml": b"[project]\nname='traceusb-synthetic'\n",
        "frontend/dist/index.html": b"<html></html>",
        "launcher/traceusb_launcher.py": b"",
        "scripts/synthetic.ps1": b"",
        "packaging/requirements-runtime.txt": b"",
        "samples/.keep": b"",
        "templates/.keep": b"",
        "docs/design/00_MAIN.md": b"synthetic",
        "runtime/python/python.exe": b"synthetic-python",
        "config/local.env.example": b"MiniMax_API_KEY=\n",
        "cases/CASE-SECRET/evidence.txt": b"must-not-enter-release",
        "logs/runtime-session.log": b"must-not-enter-release",
        "exports/customer.zip": b"must-not-enter-release",
        "audit/audit.log": b"must-not-enter-release",
    }
    for relative_path, content in files.items():
        path = home / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    _write_package_manifest(home)


def test_release_staging_rebuilds_from_allowlist_and_excludes_mutable_state(
    tmp_path: Path,
):
    source = tmp_path / "source"
    output = tmp_path / "releases"
    work = tmp_path / "work"
    checkpoint = tmp_path / "checkpoint.json"
    _write_minimal_portable_source(source)
    checkpoint.write_text(json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8")

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source),
            "-OutputRoot",
            str(output),
            "-WorkRoot",
            str(work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            "TraceUSB-Synthetic-Agent-Runtime",
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    archive = output / "TraceUSB-Synthetic-Agent-Runtime" / "TraceUSB-Synthetic-Agent-Runtime.zip"
    assert archive.is_file()
    with zipfile.ZipFile(archive) as package:
        names = set(package.namelist())
        payload = b"".join(package.read(name) for name in names if not name.endswith("/"))
    assert b"must-not-enter-release" not in payload
    assert not any("CASE-SECRET" in name for name in names)
    assert not any("runtime-session.log" in name for name in names)
    assert "TraceUSB-portable/cases/.keep" in names
    assert "TraceUSB-portable/logs/.keep" in names


def test_agent_runtime_smoke_script_contains_all_required_markers_and_real_launcher():
    source = SMOKE_SCRIPT.read_text(encoding="utf-8")

    assert "TraceUSB.exe" in source
    assert "Start-Process" in source
    assert "-WindowStyle Hidden" in source
    assert "check_agent_mcp_runtime_bridge.py" in source
    assert "check_agent_ioc_conclusion_runtime.py" in source
    assert "--traceusb-test-codex-provider-script" in source
    assert "traceusb.test_codex_provider_script.v1" in source
    assert "TRACEUSB_ASYNC_HTTP_COMMAND_OK" in source
    assert "verify_agent_runtime_component.py" in source
    assert "process_tree_cleaned" in source
    assert "process_observation_complete" in source
    assert "$script:ProcessObservationFailed = $true" in source
    assert "Could not remove stale Agent Runtime probe output" in source
    assert "result JSON is stale" in source
    assert "baseline_launcher_cold_start_ms" in source
    assert "launcher_cold_start_delta_ms" in source
    assert "baseline_launcher_peak_working_set_bytes" in source
    assert "launcher_peak_working_set_delta_bytes" in source
    assert "package_size_measurement=portable_directory_tree" in source
    wait_for_exit = source.index("$probeProcess.WaitForExit()")
    read_exit_code = source.index("$probeProcess.ExitCode")
    read_probe_json = source.index("Get-Content -LiteralPath $runtimeProbeJsonPath")
    assert wait_for_exit < read_exit_code < read_probe_json
    assert "$null -ne $probeExitCode -and $probeExitCode -ne 0" in source
    assert "no fresh result JSON was produced" in source
    assert '"r-{0}-{1}" -f $timestamp, $PID' in source
    assert '"i-{0}-{1}" -f $timestamp, $PID' in source
    assert '$shortStateRoot = Join-Path $repoRoot "build\\ar-smoke-state"' in source
    assert "Stop-ProcessIds -ProcessIds $launcherExecutableIds" in source
    assert "agent_runtime_text_secret_absent=$text_secret_absent" in source
    assert '$env:PYTHONDONTWRITEBYTECODE = "1"' in source
    assert 'Restore-EnvironmentValue -Name "PYTHONDONTWRITEBYTECODE"' in source
    secret_scan = source.index("$text_secret_absent = [bool](Test-TextFilesExcludeSecret")
    restore_launcher_environment = source.index(
        'Restore-EnvironmentValue -Name "TRACEUSB_PYTHON"'
    )
    assert restore_launcher_environment < secret_scan
    remove_stale_result = source.index(
        "Remove-Item -LiteralPath $runtimeProbeJsonPath, $runtimeProbeStdoutPath"
    )
    start_probe = source.index("$probeProcess = Start-Process")
    assert remove_stale_result < start_probe
    for marker in (
        "agent_runtime_sidecar_present",
        "agent_runtime_component_manifest_valid",
        "agent_runtime_source_commit_matches",
        "agent_runtime_license_bundle_present",
        "agent_runtime_stdio_health",
        "agent_runtime_tool_manifest_bounded",
        "agent_runtime_case_isolation",
        "agent_runtime_command_evidence_complete",
        "agent_runtime_completed_call_not_repeated",
        "agent_runtime_ioc_conclusion_golden",
        "agent_runtime_no_key_leak",
        "agent_runtime_no_auth_json",
        "agent_runtime_process_tree_cleaned",
    ):
        assert marker in source
    assert (
        "$iocConclusionProbe.exact_domain_tool_count "
        f"-eq {len(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)}"
    ) in source


def test_portable_smoke_covers_mission_projection_contract():
    source = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    assert 'f"{BASE_URL}/api/cases/{args.case_id}/mission"' in source
    assert '"traceusb.mission_control.v1"' in source
    assert "mission_contract_valid" in source
    assert "mission_notebook_projection_consistent" in source
    assert "mission_no_side_effect_on_read" in source


def test_portable_smoke_covers_case_dossier_delivery_contract():
    source = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")
    assert 'f"{BASE_URL}/api/cases/{quoted_case_id}/dossier"' in source
    assert '"traceusb.case_dossier.v2"' in source
    assert '"traceusb.case_dossier.v1"' in source
    assert "dossier_contract_valid" in source
    assert "dossier_claim_authority_consistent" in source
    assert "dossier_handoff_readiness_3state" in source
    assert "dossier_delivery_readiness_contract" in source
    assert "dossier_delivery_no_raw_path_secret" in source
    assert "dossier_no_llm_or_command" in source


def test_portable_smoke_covers_final_report_delivery_trust_contract():
    source = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")
    assert 'f"{BASE_URL}/api/cases/{args.case_id}/reports/final-delivery"' in source
    assert '"traceusb.final_report_delivery.v1"' in source
    assert "final_report_delivery_contract_valid" in source
    assert "final_report_delivery_current_authority_digest" in source
    assert "final_report_delivery_download_bytes_hash_parity" in source
    assert "final_report_delivery_verified_only_rejection_status" in source
    assert "final_report_delivery_no_raw_path_secret" in source
    assert "final_report_delivery_no_side_effect" in source


def test_portable_build_and_release_scripts_gate_versioned_agent_runtime():
    build = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")
    release = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert "$AgentRuntimeSource" in build
    assert "$RequireAgentRuntime" in build
    assert "check_agent_runtime_capabilities.py" in build
    assert '"--component-only"' in build
    assert "verify_agent_runtime_component.py" in build
    assert '"runtime\\agent"' in build
    assert "traceusb-agent-runtime.exe" in build
    assert "component.json" in build
    assert "licenses" in build

    assert "$RequireAgentRuntime" in release
    assert "Copy-ReleaseStaticLayout" in release
    assert "verify_agent_runtime_component.py" in release
    assert "smoke_agent_runtime.ps1" in release
    assert "auth.json" in release
    assert "local.env" in release
    assert "Get-ChildItem -LiteralPath $sourceFull -Force | Copy-Item" not in release
    assert '$workLeaf = "w-$((Get-TextSha256 -TextValue $ReleaseName).Substring(0, 12))"' in release
    assert '$actualExtractedHome = Join-Path $workDir "x"' in release
    assert "Windows session-path budget" in release
    assert '$agentRuntimeEvidenceRoot = Join-Path $workDir' in release
    assert '$agentRuntimeEvidenceRoot = Join-Path $releaseDir' not in release
    assert "RequireAgentRuntime requires both extracted-package relocation smoke" in release


def test_portable_smoke_disables_bytecode_before_loading_package_verifiers():
    source = (ROOT / "scripts" / "smoke_portable.py").read_text(
        encoding="utf-8"
    )

    disable = source.index("sys.dont_write_bytecode = True")
    verifier = source.index("def verify_agent_runtime_before_smoke")
    assert disable < verifier


def test_release_rejects_required_agent_runtime_when_real_smoke_is_skipped(
    tmp_path: Path,
):
    source = tmp_path / "source"
    output = tmp_path / "releases"
    work = tmp_path / "work"
    checkpoint = tmp_path / "checkpoint.json"
    _write_minimal_portable_source(source)
    checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source),
            "-OutputRoot",
            str(output),
            "-WorkRoot",
            str(work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            "TraceUSB-Synthetic-Agent-Runtime",
            "-RequireAgentRuntime",
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode != 0
    assert "requires both extracted-package relocation smoke" in (
        completed.stdout + completed.stderr
    )
    assert not output.exists()


def test_release_rejects_release_name_path_escape_before_writing(tmp_path: Path):
    source = tmp_path / "source"
    output = tmp_path / "releases"
    work = tmp_path / "work"
    checkpoint = tmp_path / "checkpoint.json"
    escaped = tmp_path / "escaped-release"
    _write_minimal_portable_source(source)
    checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source),
            "-OutputRoot",
            str(output),
            "-WorkRoot",
            str(work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            str(Path("..") / escaped.name),
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode != 0
    assert "single safe directory leaf" in (completed.stdout + completed.stderr)
    assert not escaped.exists()
    assert not output.exists()


def test_release_rejects_windows_aliased_or_reserved_release_names_before_deleting(
    tmp_path: Path,
):
    source = tmp_path / "source"
    output = tmp_path / "releases"
    work = tmp_path / "work"
    checkpoint = tmp_path / "checkpoint.json"
    _write_minimal_portable_source(source)
    checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )
    output_sentinel = output / "TraceUSB-Trailing" / "sentinel.txt"
    work_sentinel = work / "TraceUSB-Trailing" / "sentinel.txt"
    output_sentinel.parent.mkdir(parents=True)
    work_sentinel.parent.mkdir(parents=True)
    output_sentinel.write_text("must-survive", encoding="utf-8")
    work_sentinel.write_text("must-survive", encoding="utf-8")

    for release_name in ("TraceUSB-Trailing.", "CON", "PRN.txt", "COM1"):
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT / "scripts" / "package_release.ps1"),
                "-SourceHome",
                str(source),
                "-OutputRoot",
                str(output),
                "-WorkRoot",
                str(work),
                "-CheckpointPath",
                str(checkpoint),
                "-ReleaseName",
                release_name,
                "-SkipExtractSmoke",
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )

        assert completed.returncode != 0
        assert "single safe directory leaf" in (
            completed.stdout + completed.stderr
        )
        assert output_sentinel.read_text(encoding="utf-8") == "must-survive"
        assert work_sentinel.read_text(encoding="utf-8") == "must-survive"


def test_release_rejects_credential_session_state_inside_static_source_tree(
    tmp_path: Path,
):
    source = tmp_path / "source"
    output = tmp_path / "releases"
    work = tmp_path / "work"
    checkpoint = tmp_path / "checkpoint.json"
    _write_minimal_portable_source(source)
    credential_path = source / "runtime" / "python" / "sessions" / "token.json"
    credential_path.parent.mkdir(parents=True)
    credential_path.write_text("synthetic-credential-state", encoding="utf-8")
    _write_package_manifest(source)
    checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source),
            "-OutputRoot",
            str(output),
            "-WorkRoot",
            str(work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            "TraceUSB-Synthetic-Credential-State",
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode != 0
    assert "forbidden runtime or credential state" in (
        completed.stdout + completed.stderr
    )


def test_release_rejects_empty_forbidden_directory_inside_static_source_tree(
    tmp_path: Path,
):
    source = tmp_path / "source"
    output = tmp_path / "releases"
    work = tmp_path / "work"
    checkpoint = tmp_path / "checkpoint.json"
    _write_minimal_portable_source(source)
    (source / "runtime" / "python" / "sessions").mkdir(parents=True)
    checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source),
            "-OutputRoot",
            str(output),
            "-WorkRoot",
            str(work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            "TraceUSB-Empty-Session-State",
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode != 0
    assert "forbidden runtime or credential state" in (
        completed.stdout + completed.stderr
    )
    assert not (
        output
        / "TraceUSB-Empty-Session-State"
        / "TraceUSB-Empty-Session-State.zip"
    ).exists()


def test_release_rejects_source_output_overlap_without_deleting_source(tmp_path: Path):
    source = tmp_path / "source"
    work = tmp_path / "work"
    checkpoint = tmp_path / "checkpoint.json"
    _write_minimal_portable_source(source)
    checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source),
            "-OutputRoot",
            str(source),
            "-WorkRoot",
            str(work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            "TraceUSB-Overlap-Must-Fail",
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode != 0
    assert "SourceHome/OutputRoot paths must be disjoint" in (
        completed.stdout + completed.stderr
    )
    assert (source / "TraceUSB.exe").is_file()


def test_release_rejects_source_home_junction_before_writing(tmp_path: Path):
    real_source = tmp_path / "real-source"
    source_link = tmp_path / "source-link"
    output = real_source / "releases"
    work = tmp_path / "work"
    checkpoint = tmp_path / "checkpoint.json"
    _write_minimal_portable_source(real_source)
    checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )

    junction = subprocess.run(
        [
            "cmd.exe",
            "/d",
            "/c",
            "mklink",
            "/J",
            str(source_link),
            str(real_source),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert junction.returncode == 0, junction.stdout + junction.stderr

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source_link),
            "-OutputRoot",
            str(output),
            "-WorkRoot",
            str(work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            "TraceUSB-Source-Junction-Must-Fail",
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode != 0
    assert "release source home contains a reparse-point ancestor" in (
        completed.stdout + completed.stderr
    )
    assert (real_source / "TraceUSB.exe").is_file()
    assert not output.exists()

    nested_source = tmp_path / "nested-source"
    external_backend = tmp_path / "external-backend"
    nested_output = tmp_path / "nested-releases"
    nested_work = tmp_path / "nested-work"
    _write_minimal_portable_source(nested_source)
    (nested_source / "backend").rename(external_backend)
    nested_junction = subprocess.run(
        [
            "cmd.exe",
            "/d",
            "/c",
            "mklink",
            "/J",
            str(nested_source / "backend"),
            str(external_backend),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert nested_junction.returncode == 0, (
        nested_junction.stdout + nested_junction.stderr
    )

    nested_completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(nested_source),
            "-OutputRoot",
            str(nested_output),
            "-WorkRoot",
            str(nested_work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            "TraceUSB-Nested-Junction-Must-Fail",
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert nested_completed.returncode != 0
    assert "Static release source contains a reparse-point ancestor" in (
        nested_completed.stdout + nested_completed.stderr
    )
    assert (external_backend / "app" / "__init__.py").is_file()
    assert not (
        nested_output
        / "TraceUSB-Nested-Junction-Must-Fail"
        / "TraceUSB-Nested-Junction-Must-Fail.zip"
    ).exists()


def test_release_rejects_checkpoint_inside_work_dir_before_deleting_it(
    tmp_path: Path,
):
    source = tmp_path / "source"
    output = tmp_path / "releases"
    work = tmp_path / "work"
    release_name = "TraceUSB-Checkpoint-Must-Survive"
    work_leaf = f"w-{hashlib.sha256(release_name.encode('utf-8')).hexdigest()[:12]}"
    checkpoint = work / work_leaf / "checkpoint.json"
    _write_minimal_portable_source(source)
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source),
            "-OutputRoot",
            str(output),
            "-WorkRoot",
            str(work),
            "-CheckpointPath",
            str(checkpoint),
            "-ReleaseName",
            release_name,
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode != 0
    assert "checkpoint must be outside" in (completed.stdout + completed.stderr)
    assert checkpoint.is_file()
    assert not output.exists()

    source_checkpoint = source / "logs" / "checkpoint.json"
    source_checkpoint.parent.mkdir(parents=True, exist_ok=True)
    source_checkpoint.write_text(
        json.dumps({"conclusion": "incomplete_evidence"}), encoding="utf-8"
    )
    source_overlap_output = tmp_path / "source-overlap-releases"
    source_overlap_work = tmp_path / "source-overlap-work"

    source_overlap = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            str(source),
            "-OutputRoot",
            str(source_overlap_output),
            "-WorkRoot",
            str(source_overlap_work),
            "-CheckpointPath",
            str(source_checkpoint),
            "-ReleaseName",
            "TraceUSB-Source-Checkpoint-Must-Survive",
            "-SkipExtractSmoke",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert source_overlap.returncode != 0
    assert "SourceHome/CheckpointPath paths must be disjoint" in (
        source_overlap.stdout + source_overlap.stderr
    )
    assert source_checkpoint.is_file()
    assert not source_overlap_output.exists()
