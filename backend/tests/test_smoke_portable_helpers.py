import importlib.util
import hashlib
import json
import socket
import zipfile
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SMOKE_PATH = ROOT / "scripts" / "smoke_portable.py"
SPEC = importlib.util.spec_from_file_location("smoke_portable", SMOKE_PATH)
smoke_portable = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(smoke_portable)


def _json_bytes(payload):
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def test_select_available_loopback_port_skips_an_existing_listener():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        occupied_port = None
        for candidate in range(40_000, 41_000):
            try:
                listener.bind(("127.0.0.1", candidate))
            except OSError:
                continue
            occupied_port = candidate
            break
        if occupied_port is None:
            pytest.skip("No bounded loopback test port is available.")
        listener.listen(1)

        selected = smoke_portable.select_available_loopback_port(
            "127.0.0.1",
            occupied_port,
            candidate_count=100,
        )

    assert occupied_port < selected <= min(65_535, occupied_port + 99)


def test_select_available_loopback_port_rejects_invalid_bounds():
    with pytest.raises(ValueError, match="start_port"):
        smoke_portable.select_available_loopback_port("127.0.0.1", 0)
    with pytest.raises(ValueError, match="candidate_count"):
        smoke_portable.select_available_loopback_port(
            "127.0.0.1",
            8766,
            candidate_count=0,
        )


def test_resolve_agent_chat_response_preserves_legacy_200(tmp_path: Path):
    payload = {"turn_id": "AGTURN-legacy", "tool_calls": []}

    result, runtime = smoke_portable.resolve_agent_chat_response(
        200,
        _json_bytes(payload),
        home=tmp_path,
        case_id="CASE-20260722-LEGACY",
    )

    assert result == payload
    assert runtime == {
        "async": False,
        "run_id": "",
        "poll_count": 0,
        "terminal_status": "legacy_sync",
        "terminal_artifact_sha256_valid": True,
        "runtime_switch_safe": True,
    }


def test_resolve_agent_chat_response_polls_runtime_and_waits_for_safe_health(
    tmp_path: Path,
):
    case_id = "CASE-20260722-RUNTIME"
    run_id = "AGRUN-" + "a" * 32
    artifact = tmp_path / "cases" / case_id / "ai" / "agent" / f"AGTURN-{run_id}.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b'{"terminal":true}\n')
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    result_payload = {
        "turn_id": f"AGTURN-{run_id}",
        "terminal_artifact": {
            "rel_path": artifact.relative_to(tmp_path).as_posix(),
            "sha256": digest,
        },
        "tool_calls": [{"tool_name": "case_status_read", "status": "completed"}],
    }
    poll_payloads = iter(
        [
            {
                "case_id": case_id,
                "run_id": run_id,
                "status": "running",
                "terminal": False,
                "retry_after_ms": 50,
            },
            {
                "case_id": case_id,
                "run_id": run_id,
                "status": "completed",
                "terminal": True,
                "result": result_payload,
            },
        ]
    )
    health_payloads = iter(
        [
            {"switch_safe": False, "active_run_count": 1, "owned_run_count": 1},
            {"switch_safe": True, "active_run_count": 0, "owned_run_count": 0},
        ]
    )
    sleeps: list[float] = []

    def request_fn(method, url):
        assert method == "GET"
        assert url.endswith(f"/api/agent/runs/{run_id}")
        return 200, "application/json", _json_bytes(next(poll_payloads))

    result, runtime = smoke_portable.resolve_agent_chat_response(
        202,
        _json_bytes(
            {
                "case_id": case_id,
                "run_id": run_id,
                "terminal": False,
                "poll_url": f"/api/agent/runs/{run_id}",
            }
        ),
        home=tmp_path,
        case_id=case_id,
        request_fn=request_fn,
        health_reader=lambda home: next(health_payloads),
        sleep_fn=sleeps.append,
        monotonic_fn=lambda: 1.0,
    )

    assert result == result_payload
    assert runtime["async"] is True
    assert runtime["run_id"] == run_id
    assert runtime["poll_count"] == 2
    assert runtime["terminal_artifact_sha256_valid"] is True
    assert runtime["runtime_switch_safe"] is True
    assert sleeps == [0.05, 0.1]


def test_resolve_agent_chat_response_rejects_tampered_terminal_artifact(
    tmp_path: Path,
):
    case_id = "CASE-20260722-TAMPER"
    run_id = "AGRUN-" + "b" * 32
    artifact = tmp_path / "cases" / case_id / "ai" / "agent" / "turn.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text("tampered", encoding="utf-8")

    with pytest.raises(RuntimeError, match="SHA256 mismatch"):
        smoke_portable.resolve_agent_chat_response(
            202,
            _json_bytes(
                {
                    "run_id": run_id,
                    "terminal": False,
                    "poll_url": f"/api/agent/runs/{run_id}",
                }
            ),
            home=tmp_path,
            case_id=case_id,
            request_fn=lambda method, url: (
                200,
                "application/json",
                _json_bytes(
                    {
                        "case_id": case_id,
                        "run_id": run_id,
                        "status": "completed",
                        "terminal": True,
                        "result": {
                            "terminal_artifact": {
                                "rel_path": artifact.relative_to(tmp_path).as_posix(),
                                "sha256": "0" * 64,
                            }
                        },
                    }
                ),
            ),
            monotonic_fn=lambda: 1.0,
        )


def test_rel_path_under_case_rejects_traversal_and_prefix_collisions(tmp_path):
    case_id = "CASE-20260627-SMOKE"

    assert smoke_portable.rel_path_under_case(
        tmp_path,
        case_id,
        "cases/CASE-20260627-SMOKE/evidence/raw/example.csv",
    )
    assert not smoke_portable.rel_path_under_case(
        tmp_path,
        case_id,
        "cases/CASE-20260627-SMOKE/evidence/raw/../../../../outside.txt",
    )
    assert not smoke_portable.rel_path_under_case(
        tmp_path,
        case_id,
        "cases/CASE-20260627-SMOKE-OTHER/evidence/raw/example.csv",
    )
    assert not smoke_portable.rel_path_under_case(
        tmp_path,
        case_id,
        str(tmp_path / "cases" / case_id / "evidence" / "raw" / "example.csv"),
    )


def test_rel_path_under_case_subdir_requires_expected_subdirectory(tmp_path):
    case_id = "CASE-20260627-SMOKE"

    assert smoke_portable.rel_path_under_case_subdir(
        tmp_path,
        case_id,
        "cases/CASE-20260627-SMOKE/ai/recommendations/result.json",
        "ai/recommendations",
    )
    assert not smoke_portable.rel_path_under_case_subdir(
        tmp_path,
        case_id,
        "cases/CASE-20260627-SMOKE/evidence/raw/result.json",
        "ai/recommendations",
    )


def test_docx_has_required_ooxml_validates_minimal_package(tmp_path):
    docx_path = tmp_path / "report.docx"
    with zipfile.ZipFile(docx_path, "w") as archive:
        for name in (
            "[Content_Types].xml",
            "_rels/.rels",
            "docProps/core.xml",
            "docProps/app.xml",
            "word/document.xml",
            "word/styles.xml",
        ):
            archive.writestr(name, "<xml />")

    assert smoke_portable.docx_has_required_ooxml(docx_path)


def test_docx_helpers_return_safe_defaults_for_invalid_files(tmp_path):
    bad_docx = tmp_path / "bad.docx"
    bad_docx.write_text("not a zip", encoding="utf-8")

    assert not smoke_portable.docx_has_required_ooxml(bad_docx)
    assert smoke_portable.docx_document_text(bad_docx) == ""


def test_pdf_has_pdf_magic_accepts_pdf_header(tmp_path):
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF-1.7\n% TraceUSB test\n")

    assert smoke_portable.pdf_has_pdf_magic(pdf_path)


def test_pdf_has_pdf_magic_rejects_non_pdf_and_missing_file(tmp_path):
    bad_pdf = tmp_path / "bad.pdf"
    bad_pdf.write_text("not a pdf", encoding="utf-8")

    assert not smoke_portable.pdf_has_pdf_magic(bad_pdf)
    assert not smoke_portable.pdf_has_pdf_magic(tmp_path / "missing.pdf")


def test_pdf_bytes_contains_marker_reads_latin_text(tmp_path):
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF-1.7\n(EV-20260628-0001) Tj\n")

    assert smoke_portable.pdf_bytes_contains_marker(pdf_path, "EV-20260628-0001")
    assert not smoke_portable.pdf_bytes_contains_marker(pdf_path, "EV-20260628-9999")


def test_runtime_settings_file_matches_active_case(tmp_path):
    settings_file = tmp_path / "config" / "runtime_settings.json"
    settings_file.parent.mkdir(parents=True)
    settings_file.write_text(
        json.dumps(
            {
                "active_case_id": "CASE-20260627-SMOKE",
                "recent_case_ids": ["CASE-20260627-SMOKE"],
            }
        ),
        encoding="utf-8",
    )

    assert smoke_portable.runtime_settings_file_matches_active_case(
        settings_file,
        "CASE-20260627-SMOKE",
    )
    assert not smoke_portable.runtime_settings_file_matches_active_case(
        settings_file,
        "CASE-20260627-OTHER",
    )


def test_restore_runtime_settings_snapshot_removes_file_created_by_smoke(tmp_path):
    settings_file = tmp_path / "config" / "runtime_settings.json"
    snapshot = smoke_portable.read_runtime_settings_snapshot(settings_file)
    settings_file.parent.mkdir(parents=True)
    settings_file.write_text('{"active_case_id": "CASE-20260627-SMOKE"}', encoding="utf-8")

    smoke_portable.restore_runtime_settings_snapshot(settings_file, snapshot)

    assert not settings_file.exists()


def test_restore_runtime_settings_snapshot_restores_previous_content(tmp_path):
    settings_file = tmp_path / "config" / "runtime_settings.json"
    settings_file.parent.mkdir(parents=True)
    original = b'{"active_case_id": "CASE-EXISTING"}\n'
    settings_file.write_bytes(original)
    snapshot = smoke_portable.read_runtime_settings_snapshot(settings_file)
    settings_file.write_text('{"active_case_id": "CASE-20260627-SMOKE"}', encoding="utf-8")

    smoke_portable.restore_runtime_settings_snapshot(settings_file, snapshot)

    assert settings_file.read_bytes() == original


def test_remove_smoke_case_tolerates_child_disappearing_during_cleanup(tmp_path, monkeypatch):
    case_id = "CASE-20260702-SMOKE-RACE"
    case_dir = tmp_path / "cases" / case_id
    case_dir.mkdir(parents=True)
    (case_dir / "child.txt").write_text("child", encoding="utf-8")
    real_rmtree = smoke_portable.shutil.rmtree
    calls = 0

    def flaky_rmtree(path, *args, **kwargs):
        nonlocal calls
        if calls == 0:
            calls += 1
            real_rmtree(path)
            raise FileNotFoundError(3, "child disappeared")
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(smoke_portable.shutil, "rmtree", flaky_rmtree)

    smoke_portable.remove_smoke_case(tmp_path, case_id, owned_by_this_run=True)

    assert not case_dir.exists()


def test_remove_smoke_case_archive_export_removes_only_owned_archive_dir(tmp_path):
    case_id = "CASE-20260702-SMOKE"
    archive_dir = (
        tmp_path
        / "exports"
        / "case-archives"
        / case_id
        / "CARCH-20260702T010203Z-deadbeef"
    )
    archive_dir.mkdir(parents=True)
    (archive_dir / "case-archive.zip").write_text("zip", encoding="utf-8")

    smoke_portable.remove_smoke_case_archive_export(
        tmp_path,
        case_id,
        {"archive_dir_rel_path": archive_dir.relative_to(tmp_path).as_posix()},
        owned_by_this_run=True,
    )

    assert not archive_dir.exists()
    assert (tmp_path / "exports" / "case-archives").is_dir()


def test_remove_smoke_case_archive_export_rejects_outside_paths(tmp_path):
    case_id = "CASE-20260702-SMOKE"
    outside = tmp_path / "exports" / "outside"
    outside.mkdir(parents=True)

    with pytest.raises(RuntimeError, match="Refusing to remove archive outside"):
        smoke_portable.remove_smoke_case_archive_export(
            tmp_path,
            case_id,
            {"archive_dir_rel_path": outside.relative_to(tmp_path).as_posix()},
            owned_by_this_run=True,
        )

    assert outside.is_dir()


def test_remove_smoke_handoff_export_removes_only_owned_handoff_dir(tmp_path):
    case_id = "CASE-20260729-HANDOFF-SMOKE"
    handoff_dir = (
        tmp_path
        / "exports"
        / "investigation-handoffs"
        / case_id
        / "IHO-20260729T010203Z-deadbeef"
    )
    handoff_dir.mkdir(parents=True)
    (handoff_dir / "investigation-handoff.zip").write_text(
        "zip",
        encoding="utf-8",
    )

    smoke_portable.remove_smoke_investigation_handoff_export(
        tmp_path,
        case_id,
        {"handoff_dir_rel_path": handoff_dir.relative_to(tmp_path).as_posix()},
        owned_by_this_run=True,
    )

    assert not handoff_dir.exists()
    assert (tmp_path / "exports" / "investigation-handoffs").is_dir()


def test_remove_smoke_handoff_export_rejects_outside_paths(tmp_path):
    case_id = "CASE-20260729-HANDOFF-SMOKE"
    outside = tmp_path / "exports" / "outside-handoff"
    outside.mkdir(parents=True)

    with pytest.raises(
        RuntimeError,
        match="Refusing to remove Handoff outside",
    ):
        smoke_portable.remove_smoke_investigation_handoff_export(
            tmp_path,
            case_id,
            {"handoff_dir_rel_path": outside.relative_to(tmp_path).as_posix()},
            owned_by_this_run=True,
        )

    assert outside.is_dir()


def test_remove_smoke_restore_tmp_cleans_new_short_root_and_legacy_root(tmp_path):
    short_restore = tmp_path / "_rt" / "R-deadbeef"
    legacy_restore = tmp_path / "exports" / "case-archives" / "_restore_tmp" / "R-feedface"
    short_restore.mkdir(parents=True)
    legacy_restore.mkdir(parents=True)
    (short_restore / "case-archive.zip").write_text("zip", encoding="utf-8")
    (legacy_restore / "case-archive.zip").write_text("zip", encoding="utf-8")

    smoke_portable.remove_smoke_restore_tmp(tmp_path, owned_by_this_run=True)

    assert not (tmp_path / "_rt").exists()
    assert not (tmp_path / "exports" / "case-archives" / "_restore_tmp").exists()
    assert (tmp_path / "exports" / "case-archives").is_dir()


def test_remove_smoke_restore_tmp_skips_when_not_owned_by_this_run(tmp_path):
    short_restore = tmp_path / "_rt" / "R-deadbeef"
    short_restore.mkdir(parents=True)
    marker = short_restore / "case-archive.zip"
    marker.write_text("zip", encoding="utf-8")

    smoke_portable.remove_smoke_restore_tmp(tmp_path, owned_by_this_run=False)

    assert marker.is_file()


def test_prepare_smoke_case_target_rejects_preexisting_case(tmp_path):
    case_dir = tmp_path / "cases" / "CASE-20260627-SMOKE"
    case_dir.mkdir(parents=True)

    with pytest.raises(RuntimeError, match="Smoke case already exists"):
        smoke_portable.prepare_smoke_case_target(tmp_path, "CASE-20260627-SMOKE")


def test_classify_runtime_embedded_when_runtime_info_present(tmp_path):
    python_exe = tmp_path / "runtime" / "python" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")
    (python_exe.parent / "TRACEUSB_RUNTIME_INFO.json").write_text(
        json.dumps({"runtime_kind": "embedded"}),
        encoding="utf-8",
    )

    info = smoke_portable.classify_runtime(tmp_path, python_exe)

    assert info["runtime_kind"] == "embedded"
    assert info["runtime_python_under_home"] is True
    assert info["runtime_is_embedded"] is True


def test_classify_runtime_portable_python_without_runtime_info(tmp_path):
    python_exe = tmp_path / "runtime" / "python" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")

    info = smoke_portable.classify_runtime(tmp_path, python_exe)

    assert info["runtime_kind"] == "portable_python"
    assert info["runtime_python_under_home"] is True
    assert info["runtime_is_embedded"] is False


def test_classify_runtime_venv_for_scripts_python(tmp_path):
    python_exe = tmp_path / "runtime" / "python" / "Scripts" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")

    info = smoke_portable.classify_runtime(tmp_path, python_exe)

    assert info["runtime_kind"] == "venv"
    assert info["runtime_python_under_home"] is True
    assert info["runtime_is_embedded"] is False


def test_classify_runtime_external_when_python_outside_home(tmp_path):
    external = tmp_path.parent / "external-python.exe"
    external.write_text("", encoding="utf-8")

    info = smoke_portable.classify_runtime(tmp_path, external)

    assert info["runtime_kind"] == "external"
    assert info["runtime_python_under_home"] is False
    assert info["runtime_is_embedded"] is False


def test_classify_runtime_current_python_when_no_runtime_detected(tmp_path):
    info = smoke_portable.classify_runtime(tmp_path, None)

    assert info["runtime_python"] == "current_python"
    assert info["runtime_kind"] == "current_python"
    assert info["runtime_python_under_home"] is False
    assert info["runtime_is_embedded"] is False


def test_smoke_parse_args_exposes_embedded_runtime_and_manifest_flags():
    parser = smoke_portable.build_parser()
    args = parser.parse_args(
        [
            "--home",
            "dist/TraceUSB-portable",
            "--require-embedded-runtime",
            "--skip-manifest-verify",
        ]
    )

    assert args.require_embedded_runtime is True
    assert args.skip_manifest_verify is True


def test_smoke_parse_args_exposes_required_agent_runtime_flag():
    parser = smoke_portable.build_parser()

    args = parser.parse_args(["--home", str(ROOT), "--require-agent-runtime"])

    assert args.require_agent_runtime is True


def test_smoke_portable_exposes_agent_runtime_component_markers():
    source = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    for marker in (
        "agent_runtime_sidecar_present",
        "agent_runtime_component_manifest_valid",
        "agent_runtime_source_commit_matches",
        "agent_runtime_license_bundle_present",
    ):
        assert marker in source


def test_commercial_5a_portable_probe_exposes_fail_closed_process_kill_markers():
    source = (
        ROOT / "scripts" / "probe_commercial_5a_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "TRACEUSB_ACTION_POLICY_PROFILE",
        "commercial_5a_profile_visible",
        "commercial_5a_first_attempt_http_428",
        "commercial_5a_first_attempt_no_process",
        "commercial_5a_approval_pending",
        "commercial_5a_resolve_no_execution",
        "commercial_5a_exact_retry_executed",
        "commercial_5a_process_kill_verified",
        "commercial_5a_approval_consumed",
        "commercial_5a_result_refs_verified",
        "commercial_5a_one_use_replay_rejected",
        "commercial_5a_audit_chain_complete",
        "commercial_5a_synthetic_only",
    ):
        assert marker in source

    assert "Stop-Process -Id {target_process.pid} -Force" in source
    assert '"policy_approval_id": approval_id' in source
    assert "all(value is True for value in results.values())" in source


def test_runtime_evtx_portable_probe_exposes_durable_real_converter_markers():
    source = (
        ROOT / "scripts" / "probe_windows_evtx_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "prepare_native_evtx_smoke_fixture",
        "_run_get_winevent_converter",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "windows_evtx_parse",
        "runtime_evtx_tool_boundary_exact_42",
        "runtime_evtx_real_fixed_converter_once",
        "runtime_evtx_durable_completed",
        "runtime_evtx_artifacts_valid",
        "runtime_evtx_audit_authority_valid",
        "runtime_evtx_timeline_projection_valid",
        "runtime_evtx_structured_authentication_v5",
        "runtime_evtx_authentication_status_semantics",
        "runtime_evtx_authentication_failure_bursts_v4",
        "runtime_evtx_authentication_failure_then_success_v5",
        "runtime_evtx_message_xml_auth_material_safe",
        "runtime_evtx_completed_replay_exact",
        "runtime_evtx_evidence_gate_fail_closed",
        "runtime_evtx_secret_path_raw_safe",
        "runtime_evtx_no_forbidden_domain_writes",
        "runtime_evtx_cleanup_owned_case",
        "runtime_evtx_synthetic_local_only",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source


def test_pcap_protocol_portable_probe_exposes_actual_locked_engine_markers():
    source = (
        ROOT / "scripts" / "probe_pcap_protocol_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "build_synthetic_deep_pcap",
        "inspect_tshark_toolpack",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "pcap_protocol_analyze",
        "pcap_protocol_tool_boundary_exact_42",
        "pcap_protocol_toolpack_ready_sanitized",
        "pcap_protocol_actual_engine_once",
        "pcap_protocol_durable_completed",
        "pcap_protocol_coverage_complete",
        "pcap_protocol_dns_tls_http_flow_valid",
        "pcap_protocol_hint_projection_valid",
        "pcap_protocol_process_bounds_valid",
        "pcap_protocol_completed_replay_exact",
        "pcap_protocol_evidence_gate_fail_closed",
        "pcap_protocol_projection_secret_path_raw_safe",
        "pcap_protocol_no_forbidden_domain_writes",
        "pcap_protocol_scratch_cleanup_complete",
        "pcap_protocol_cleanup_owned_case",
        "pcap_protocol_synthetic_local_only",
        "pcap_protocol_portable_probe_pass",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source
    assert "EXPECTED_FIXTURE_SHA256" in source


def test_windows_host_portable_probe_exposes_real_collection_and_failure_markers():
    source = (
        ROOT
        / "scripts"
        / "probe_windows_host_collection_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "WINDOWS_HOST_COLLECTOR_PROFILES",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "windows_host_collect",
        "windows_host_tool_boundary_exact_42",
        "windows_host_actual_fixed_collectors_once",
        "windows_host_durable_completed",
        "windows_host_three_command_chains_valid",
        "windows_host_derived_evidence_valid",
        "windows_host_analyzer_consumption_valid",
        "windows_host_partial_semantics_valid",
        "windows_host_completed_replay_exact",
        "windows_host_tamper_fail_closed",
        "windows_host_cancel_unknown_semantics",
        "windows_host_projection_secret_path_raw_safe",
        "windows_host_no_forbidden_fact_or_domain_writes",
        "windows_host_cleanup_owned_case",
        "windows_host_local_host_data_not_exported",
        "windows_host_portable_probe_pass",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source
    assert "execute_command(**kwargs)" in source
    assert "manifest_names[-6:]" in source
    assert '"image_ocr_analyze"' in source
    assert "all(" in source


def test_windows_persistence_portable_probe_exposes_real_collection_and_failure_markers():
    source = (
        ROOT
        / "scripts"
        / "probe_windows_persistence_collection_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "WINDOWS_PERSISTENCE_COLLECTOR_PROFILES",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "windows_persistence_collect",
        "persistence_analyze",
        "windows_persistence_tool_boundary_exact_42",
        "windows_persistence_actual_fixed_collectors_once",
        "windows_persistence_durable_completed",
        "windows_persistence_four_command_chains_valid",
        "windows_persistence_derived_evidence_valid",
        "windows_persistence_analyzer_consumption_valid",
        "windows_persistence_partial_semantics_valid",
        "windows_persistence_completed_replay_exact",
        "windows_persistence_tamper_fail_closed",
        "windows_persistence_cancel_unknown_semantics",
        "windows_persistence_projection_secret_path_raw_safe",
        "windows_persistence_no_forbidden_fact_or_domain_writes",
        "windows_persistence_cleanup_owned_case",
        "windows_persistence_local_host_data_not_exported",
        "windows_persistence_portable_probe_pass",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source
    assert "execute_command(**kwargs)" in source
    assert "manifest_names[-6:]" in source
    assert '"image_ocr_analyze"' in source
    assert "all(" in source


def test_windows_authenticode_portable_probe_exposes_native_replay_and_failure_markers():
    source = (
        ROOT
        / "scripts"
        / "probe_windows_authenticode_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "build_unsigned_synthetic_pe",
        "mutate_signed_pe",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "windows_authenticode_analyze",
        "WINDOWS_AUTHENTICODE_SCRIPT_SHA256",
        "windows_authenticode_tool_boundary_exact_42",
        "windows_authenticode_signed_valid",
        "windows_authenticode_unsigned_not_signed",
        "windows_authenticode_mutated_hash_mismatch",
        "windows_authenticode_job_object_and_engine_valid",
        "windows_authenticode_durable_replay_without_wintrust_rerun",
        "windows_authenticode_tamper_new_call_fail_closed",
        "windows_authenticode_source_type_fail_closed",
        "windows_authenticode_projection_secret_path_raw_safe",
        "windows_authenticode_no_fact_or_case_domain_writes",
        "windows_authenticode_scratch_cleanup",
        "windows_authenticode_cleanup_owned_case",
        "windows_authenticode_fixtures_local_only",
        "windows_authenticode_portable_probe_pass",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source
    assert "sample_executed" in source
    assert "manifest_names[-6:]" in source
    assert '"image_ocr_analyze"' in source
    assert "all(" in source


def test_image_ocr_portable_probe_exposes_native_png_jpeg_replay_and_safety_markers():
    source = (
        ROOT / "scripts" / "probe_image_ocr_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "_generate_fixtures",
        "System.Drawing.Bitmap",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "image_ocr_analyze",
        "IMAGE_OCR_SCRIPT_SHA256",
        "image_ocr_tool_boundary_exact_42",
        "image_ocr_png_completed",
        "image_ocr_jpeg_completed",
        "image_ocr_chinese_english_observed",
        "image_ocr_ipv4_domain_candidates_observed",
        "image_ocr_word_rectangles_bounded",
        "image_ocr_durable_replay_without_engine_rerun",
        "image_ocr_tamper_new_call_fail_closed",
        "image_ocr_source_type_fail_closed",
        "image_ocr_projection_secret_path_raw_safe",
        "image_ocr_no_fact_or_case_domain_writes",
        "image_ocr_scratch_cleanup",
        "image_ocr_cleanup_owned_case",
        "image_ocr_fixtures_local_only",
        "image_ocr_portable_probe_pass",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source
    assert "RAW_ONLY_SENTINEL" in source
    assert "Pillow" not in source
    assert "Tesseract" not in source
    assert "all(" in source


def test_registry_hive_portable_probe_exposes_locked_engine_replay_and_safety_markers():
    source = (
        ROOT / "scripts" / "probe_registry_hive_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "inspect_registry_toolpack",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "registry_hive_analyze",
        "REGISTRY_HIVE_HELPER_SHA256",
        "registry_hive_tool_boundary_exact_42",
        "registry_hive_toolpack_ready",
        "registry_hive_os_primary_hive_imported",
        "registry_hive_actual_engine_once",
        "registry_hive_root_run_missing_observations_valid",
        "registry_hive_job_memory_output_coverage_valid",
        "registry_hive_durable_replay_without_engine_rerun",
        "registry_hive_tamper_new_call_fail_closed",
        "registry_hive_source_type_fail_closed",
        "registry_hive_projection_secret_path_raw_safe",
        "registry_hive_no_fact_or_case_domain_writes",
        "registry_hive_scratch_cleanup",
        "registry_hive_cleanup_owned_case",
        "registry_hive_os_fixture_not_exported",
        "registry_hive_portable_probe_pass",
        "RegistryToolPackNotReady",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source
    assert "manifest_names[-6:]" in source
    assert '"registry_hive_analyze"' in source
    assert "all(" in source


def test_yara_x_portable_probe_exposes_actual_engine_negative_and_cleanup_markers():
    source = (
        ROOT / "scripts" / "probe_yara_x_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "prepare_yara_x_toolpack.ps1",
        "build_yara_ruleset_pack.py",
        "inspect_yara_x_toolpack",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "yara_x_scan",
        "yara_x_tool_boundary_exact_42",
        "yara_x_explicit_toolpack_prepare",
        "yara_x_toolpack_ready_sanitized",
        "yara_x_synthetic_ruleset_builder_valid",
        "yara_x_actual_engine_hit_valid",
        "yara_x_actual_engine_no_hit_valid",
        "yara_x_job_resource_output_coverage_valid",
        "yara_x_durable_replay_without_engine_rerun",
        "yara_x_sample_tamper_new_call_fail_closed",
        "yara_x_ruleset_tamper_new_call_fail_closed",
        "yara_x_sample_source_type_fail_closed",
        "yara_x_ruleset_source_type_fail_closed",
        "yara_x_invalid_ruleset_fail_closed",
        "yara_x_compile_failure_no_partial",
        "yara_x_missing_toolpack_blocked",
        "yara_x_projection_secret_path_raw_safe",
        "yara_x_no_fact_or_case_domain_writes",
        "yara_x_scratch_cleanup",
        "yara_x_cleanup_owned_case",
        "yara_x_prepared_toolpack_cleanup",
        "yara_x_portable_probe_pass",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source
    assert "manifest_names[-6:]" in source
    assert '"yara_x_scan"' in source
    assert "all(" in source


def test_safe_archive_portable_probe_exposes_metadata_replay_and_failure_markers():
    source = (
        ROOT / "scripts" / "probe_safe_archive_inventory_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "build_synthetic_safe_archive",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "safe_archive_inventory",
        "safe_archive_tool_boundary_exact_42",
        "safe_archive_import_binary_safe",
        "safe_archive_durable_completed",
        "safe_archive_metadata_observations_valid",
        "safe_archive_completed_replay_without_reread",
        "safe_archive_tamper_new_call_fail_closed",
        "safe_archive_controlled_failures_valid",
        "safe_archive_projection_secret_path_raw_safe",
        "safe_archive_no_extraction_or_domain_side_effects",
        "safe_archive_cleanup_owned_case",
        "safe_archive_synthetic_local_only",
        "safe_archive_portable_probe_pass",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "model_validate_json" in source
    assert "extractall" not in source
    assert "all(required)" in source


def test_customer_request_pack_portable_probe_exposes_durable_closure_markers():
    source = (
        ROOT / "scripts" / "probe_customer_request_pack_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "TRACEUSB_DOMAIN_MCP_TOOL_ORDER",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "task_create",
        "customer_request_pack_generate",
        "request_pack_tool_boundary_exact_42",
        "request_pack_structured_task_created",
        "request_pack_durable_completed",
        "request_pack_artifacts_hash_valid",
        "request_pack_audit_authority_valid",
        "request_pack_completed_replay_exact",
        "request_pack_no_fact_side_effects",
        "request_pack_secret_boundary_valid",
        "request_pack_cleanup_owned_case",
        "request_pack_portable_probe_pass",
    ):
        assert marker in source

    assert '"field_action": {' in source
    assert '"initial_status": "waiting_customer"' in source
    assert "all(required)" in source


def test_ioc_candidate_promotion_portable_probe_exposes_durable_graph_markers():
    source = (
        ROOT / "scripts" / "probe_ioc_candidate_promotion_runtime_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "TRACEUSB_DOMAIN_MCP_TOOL_ORDER",
        "RuntimeEventProjector",
        "AgentMcpToolBridge",
        "ioc_candidate_promote",
        "ioc_promotion_tool_boundary_exact_42",
        "ioc_promotion_evidence_gate_fail_closed",
        "ioc_promotion_completed",
        "ioc_promotion_graph_candidate_valid",
        "ioc_promotion_audit_authority_valid",
        "ioc_promotion_completed_replay_exact",
        "ioc_promotion_merge_evidence_valid",
        "ioc_promotion_no_confirmed_fact",
        "ioc_promotion_secret_boundary_valid",
        "ioc_promotion_cleanup_owned_case",
        "ioc_promotion_portable_probe_pass",
    ):
        assert marker in source

    assert '"traceusb/runtimeCallId"' in source
    assert "all(required)" in source


def test_investigation_handoff_portable_probe_exposes_integrity_restore_markers():
    source = (
        ROOT / "scripts" / "probe_investigation_handoff_portable.py"
    ).read_text(encoding="utf-8")

    for marker in (
        "handoff_schema_v1",
        "handoff_fixed_seven_members",
        "handoff_component_hashes_valid",
        "handoff_open_projection_portable",
        "handoff_control_payload_secret_safe",
        "handoff_contains_complete_case_archive",
        "handoff_history_ready",
        "handoff_continuation_readiness_valid",
        "handoff_downloads_hash_valid",
        "handoff_same_home_conflict_rejected",
        "handoff_secondary_home_restored",
        "handoff_restored_evidence_bytes_exact",
        "handoff_restored_command_output_exact",
        "handoff_restored_paths_rewritten",
        "handoff_restored_audit_authority_valid",
        "handoff_no_llm_or_command_execution",
        "handoff_tool_boundary_current_exact_42",
        "handoff_portable_probe_pass",
    ):
        assert marker in source

    assert "EXPECTED_OUTER_MEMBERS" in source
    assert "CaseArchiveConflictError" in source
    assert "remove_smoke_investigation_handoff_export" in source


def test_smoke_portable_exposes_investigation_handoff_markers():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    for marker in (
        "INVESTIGATION_HANDOFF_EXPECTED_MEMBERS",
        "investigation_handoff_export_status",
        "investigation_handoff_schema_v1",
        "investigation_handoff_export_audit_present",
        "investigation_handoff_history_status",
        "investigation_handoff_history_ready",
        "investigation_handoff_continuation_readiness_review_required",
        "investigation_handoff_history_path_bounded",
        "investigation_handoff_download_status",
        "investigation_handoff_download_sha256_matches_export",
        "investigation_handoff_fixed_seven_members",
        "investigation_handoff_component_hashes_valid",
        "investigation_handoff_contains_complete_case_archive",
        "investigation_handoff_same_home_conflict_status",
        "investigation_handoff_secondary_restore_status",
        "investigation_handoff_restored_evidence_bytes_exact",
        "investigation_handoff_restored_command_output_exact",
        "investigation_handoff_restored_paths_rewritten",
        "investigation_handoff_restored_audit_authority_valid",
        "investigation_handoff_restore_case_removed_before_archive",
        "investigation_handoff_no_llm_or_command_execution",
    ):
        assert marker in source

    assert smoke_portable.INVESTIGATION_HANDOFF_EXPECTED_MEMBERS == {
        "manifest.json",
        "README.zh-CN.md",
        "README.en-US.md",
        "open/case-snapshot.json",
        "traceusb/case-archive-manifest.json",
        "traceusb/case-archive-manifest.md",
        "traceusb/case-archive.zip",
    }


def test_smoke_portable_exposes_packaged_typed_analyzer_markers():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    for marker in (
        "runtime_nat_trace_analyze_status",
        "runtime_nat_trace_analyze_no_raw_rows",
        "runtime_triage_correlation_analyze_status",
        "runtime_triage_correlation_analyze_has_expected_process",
        "runtime_triage_correlation_analyze_no_raw_rows",
        "runtime_triage_correlation_analyze_read_only",
        "runtime_tool_boundary_exact_42",
        "runtime_pcap_analyze_status",
        "runtime_pcap_analyze_expected_hit",
        "runtime_pcap_analyze_coverage_no_hit",
        "runtime_pcap_analyze_no_raw_payload",
        "runtime_pcap_analyze_read_only",
        "runtime_pcap_protocol_analyze_status",
        "runtime_pcap_protocol_pack_missing_blocked",
        "runtime_pcap_protocol_missing_not_zero_hit",
        "runtime_pcap_protocol_missing_advisory_no_fact",
        "runtime_pcap_protocol_missing_no_raw",
        "runtime_pcap_protocol_missing_side_effect_contract",
        "runtime_dns_log_analyze_status",
        "runtime_dns_log_analyze_parsed_count",
        "runtime_dns_log_analyze_hint_matches",
        "runtime_dns_log_analyze_nxdomain",
        "runtime_dns_log_analyze_coverage_complete",
        "runtime_dns_log_analyze_no_raw",
        "runtime_dns_log_analyze_no_verdict",
        "runtime_dns_log_analyze_read_only",
        "runtime_file_sample_analyze_status",
        "runtime_file_sample_analyze_hash_valid",
        "runtime_file_sample_analyze_pe_valid",
        "runtime_file_sample_analyze_linkage_valid",
        "runtime_file_sample_analyze_ioc_candidate",
        "runtime_file_sample_analyze_no_raw_payload",
        "runtime_file_sample_analyze_no_verdict",
        "runtime_file_sample_analyze_read_only",
        "build_synthetic_safe_archive",
        "runtime_safe_archive_import_binary_safe",
        "runtime_safe_archive_inventory_status",
        "runtime_safe_archive_inventory_expected_metadata",
        "runtime_safe_archive_inventory_local_headers_valid",
        "runtime_safe_archive_inventory_blocked",
        "runtime_safe_archive_inventory_no_raw_member",
        "runtime_safe_archive_inventory_no_verdict",
        "runtime_safe_archive_inventory_read_only",
        "runtime_web_log_analyze_status",
        "runtime_web_log_analyze_suspicious_uri",
        "runtime_web_log_analyze_auth_burst",
        "runtime_web_log_analyze_correlation",
        "runtime_web_log_analyze_has_evidence_anchors",
        "runtime_web_log_analyze_no_raw_events",
        "runtime_web_log_analyze_read_only",
        "runtime_linux_triage_analyze_status",
        "runtime_linux_triage_analyze_process",
        "runtime_linux_triage_analyze_network",
        "runtime_linux_triage_analyze_persistence",
        "runtime_linux_triage_analyze_auth_burst",
        "runtime_linux_triage_analyze_hypothesis",
        "runtime_linux_triage_analyze_has_evidence_anchors",
        "runtime_linux_triage_analyze_no_raw_observations",
        "runtime_linux_triage_analyze_read_only",
        "runtime_persistence_analyze_status",
        "runtime_persistence_analyze_ioc_match",
        "runtime_persistence_analyze_process_match",
        "runtime_persistence_analyze_hypothesis",
        "runtime_persistence_analyze_has_evidence_anchors",
        "runtime_persistence_analyze_no_raw_records",
        "runtime_persistence_analyze_graph_not_authority",
        "runtime_persistence_analyze_command_outputs_not_consumed",
        "runtime_persistence_analyze_read_only",
        "runtime_windows_event_analyze_status",
        "runtime_windows_event_analyze_query_match",
        "runtime_windows_event_analyze_auth_failure",
        "runtime_windows_event_analyze_process_creation",
        "runtime_windows_event_analyze_structured_authentication",
        "runtime_windows_event_authentication_status_semantics",
        "runtime_windows_event_analyze_has_evidence_anchors",
        "runtime_windows_event_analyze_no_raw_events",
        "runtime_windows_event_analyze_message_not_parsed",
        "runtime_windows_event_analyze_no_authentication_material",
        "runtime_windows_event_analyze_native_evtx_not_consumed",
        "runtime_windows_event_analyze_derived_not_authority",
        "runtime_windows_event_analyze_read_only",
        "findings_status",
        "findings_contract_valid",
        "findings_current_case_only",
        "findings_read_only",
        "dossier_status",
        "dossier_contract_valid",
        "dossier_current_case_only",
        "dossier_read_only",
        "dossier_claim_authority_consistent",
        "dossier_cancel_boundary",
        "dossier_handoff_readiness_3state",
        "dossier_no_llm_or_command",
    ):
        assert marker in source


def test_smoke_portable_exposes_scenario_validation_workbench_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    assert "scenario_detail_status" in source
    assert "scenario_detail_expected_ambiguous_blocker" in source
    assert "scenario_verify_status" in source
    assert "scenario_verify_result" in source
    assert "scenario_verify_no_confirmed_edge" in source
    assert "scenario_verify_no_active_case_pollution" in source


def test_smoke_portable_exposes_trace003_complex_lab_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "trace003_scenario_detail_status",
        "trace003_expected_complex_blocker",
        "trace003_verify_status",
        "trace003_required_source_types_present",
        "trace003_nat_ambiguity_blocker",
        "trace003_nat_no_confirmed_downstream_edge",
        "trace003_web_hypothesis_not_confirmed",
        "trace003_linux_hypothesis_not_confirmed",
        "trace003_web_event_in_timeline",
        "trace003_linux_event_in_timeline",
        "trace003_no_confirmed_compromise",
        "trace003_cleanup_completed",
        "trace003_no_active_case_pollution",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_human_field_golden_scenario_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "human_field_detail_status",
        "human_field_expected_unresolved",
        "human_field_verify_status",
        "human_field_verify_result",
        "human_field_golden_12_of_12",
        "human_field_unresolved_attribution_terminal",
        "human_field_no_confirmed_source_host",
        "human_field_durable_reopen_can_continue",
        "human_field_review_final_boundary_passed",
        "human_field_query_refinement_durable",
        "human_field_cleanup_completed",
        "human_field_no_active_case_pollution",
        "human_field_no_llm_or_command",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_ai_context_workbench_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "ai_context_packet_exists",
        "ai_context_rel_under_cases",
        "ai_context_sha256_len",
        "ai_context_audit_present",
        "ai_context_step_breakdown_present",
        "ai_context_reason_advisory",
        "ai_context_list_status",
        "ai_context_read_status",
        "ai_context_no_graph_task_side_effect",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_investigation_notebook_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "notebook_status",
        "notebook_has_status_summary",
        "notebook_has_recent_ai_context",
        "notebook_has_next_tasks",
        "notebook_has_timeline_highlights",
        "notebook_workflow_guidance_present",
        "notebook_workflow_guidance_has_next_action",
        "notebook_workflow_guidance_advisory_not_confirmed",
        "notebook_workflow_guidance_requires_explicit_action",
        "notebook_operator_checklist_present",
        "notebook_operator_checklist_has_manual_readiness",
        "notebook_operator_checklist_has_evidence_intake",
        "notebook_operator_checklist_has_navigation_hints",
        "CHECKLIST_TARGET_SECTIONS",
        "notebook_operator_checklist_advisory_not_confirmed",
        "notebook_task_draft_requires_explicit_create",
        "notebook_advisory_not_confirmed",
        "notebook_no_side_effect_on_read",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_artifact_viewer_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "artifact_view_status",
        "artifact_view_command_stdout_readable",
        "artifact_view_command_stderr_readable",
        "artifact_view_command_evidence_readable",
        "artifact_view_evidence_readable",
        "artifact_view_bounded_offset_works",
        "artifact_view_path_traversal_rejected",
        "artifact_view_binary_returns_metadata",
        "artifact_view_no_side_effect",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_customer_request_pack_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "request_pack_status",
        "request_pack_md_exists",
        "request_pack_json_exists",
        "request_pack_has_blocker_item",
        "request_pack_items_have_source_ref",
        "request_pack_audit_present",
        "request_pack_no_llm_call",
        "request_pack_advisory_not_confirmed",
        "request_pack_no_graph_task_side_effect",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_blocker_recovery_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "reply_import_status",
        "reply_evidence_id_present",
        "blocker_link_status",
        "blocker_link_artifact_exists",
        "blocker_link_audit_present",
        "blocker_link_resume_hint_present",
        "blocker_recovery_resume_then_blocker_cleared",
        "reply_not_auto_resumed",
        "reply_advisory_not_confirmed",
        "blocker_link_no_graph_command_side_effect",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_web_log_analysis_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "web_log_import_status",
        "auth_log_import_status",
        "web_log_analysis_preview_status",
        "web_log_analysis_commit_status",
        "web_log_suspicious_uri_flagged",
        "auth_failure_burst_flagged",
        "web_auth_correlation_present",
        "web_log_analysis_artifact_exists",
        "web_log_analysis_audit_present",
        "web_event_in_timeline",
        "web_event_has_evidence_id",
        "web_log_no_confirmed_fact",
        "web_log_analysis_no_graph_task_command_side_effect",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_linux_triage_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "linux_process_import_status",
        "linux_network_import_status",
        "linux_cron_import_status",
        "linux_systemd_import_status",
        "linux_triage_preview_status",
        "linux_triage_commit_status",
        "linux_suspicious_process_flagged",
        "linux_suspicious_network_flagged",
        "linux_persistence_flagged",
        "linux_auth_failure_burst_flagged",
        "linux_triage_artifact_exists",
        "linux_triage_audit_present",
        "linux_event_in_timeline",
        "linux_event_has_evidence_id",
        "linux_triage_no_confirmed_fact",
        "linux_suspicious_is_hypothesis",
        "linux_triage_no_graph_task_command_side_effect",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_mapping_wizard_transform_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "mapping_wizard_transform_preview_status",
        "mapping_wizard_regex_extract_works",
        "mapping_wizard_split_part_works",
        "mapping_wizard_merge_works",
        "mapping_wizard_value_map_works",
        "mapping_wizard_transform_preview_present",
        "mapping_wizard_transform_warnings_present",
        "mapping_wizard_apply_status",
        "mapping_wizard_transforms_in_profile",
        "mapping_wizard_transforms_in_audit",
        "mapping_wizard_normalized_source_lineage",
        "mapping_wizard_not_vendor_certified",
        "mapping_wizard_no_graph_task_command_side_effect",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_case_evidence_bundle_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "evidence_bundle_status",
        "evidence_bundle_manifest_json_exists",
        "evidence_bundle_manifest_md_exists",
        "evidence_bundle_zip_exists",
        "evidence_bundle_zip_sha256_len",
        "evidence_bundle_contains_final_report",
        "evidence_bundle_contains_audit_export",
        "evidence_bundle_contains_derived_artifact",
        "evidence_bundle_items_have_sha256",
        "evidence_bundle_manifest_only_raw_evidence",
        "evidence_bundle_rel_under_exports",
        "evidence_bundle_audit_present",
        "evidence_bundle_no_credential_leak",
        "evidence_bundle_no_graph_task_command_side_effect",
        "evidence_bundle_history_status",
        "evidence_bundle_history_has_export",
        "evidence_bundle_history_ready",
        "evidence_bundle_history_manifest_json_download_status",
        "evidence_bundle_history_manifest_md_download_status",
        "evidence_bundle_history_zip_download_status",
        "evidence_bundle_history_zip_sha256_matches_export",
        "evidence_bundle_history_manifest_readable",
        "evidence_bundle_history_path_bounded",
        "evidence_bundle_history_no_side_effect",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_runtime_agent_chat_bundle_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "case_evidence_bundle_generate",
        "agent_chat_evidence_refs_contract_valid",
        "agent_chat_case_evidence_bundle_called",
        "agent_chat_case_evidence_bundle_artifacts_exact",
        "agent_chat_case_evidence_bundle_no_fact_side_effects",
        "agent_chat_case_evidence_bundle_contract_valid",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_case_archive_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "case_archive_export_status",
        "case_archive_manifest_json_exists",
        "case_archive_manifest_md_exists",
        "case_archive_zip_exists",
        "case_archive_zip_sha256_len",
        "case_archive_contains_case_db",
        "case_archive_contains_raw_evidence",
        "case_archive_contains_command_output",
        "case_archive_no_config_or_env",
        "case_archive_audit_present",
        "case_archive_conflict_status",
        "case_restore_status",
        "case_restore_read_status",
        "case_restore_paths_recomputed",
        "case_restore_evidence_chain_intact",
        "case_restore_command_outputs_readable",
        "case_restore_audit_present",
        "case_archive_no_llm_call",
        "case_archive_no_command_execution",
        "case_archive_no_graph_task_command_side_effect",
        "case_archive_list_status",
        "case_archive_list_has_entry",
        "case_archive_list_sha256_present",
        "case_archive_list_file_count_present",
        "case_archive_list_manifest_json_download_status",
        "case_archive_list_manifest_md_download_status",
        "case_archive_list_zip_download_status",
        "case_archive_list_zip_sha256_matches_export",
        "case_archive_list_manifest_readable",
        "case_archive_list_no_side_effect",
        "case_archive_list_path_bounded",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_readiness_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "readiness_status",
        "readiness_overall_status_present",
        "readiness_runtime_kind_present",
        "readiness_runtime_is_embedded",
        "readiness_manifest_status_present",
        "readiness_manifest_verified",
        "readiness_traceusb_home_present",
        "readiness_cases_root_present",
        "readiness_minimax_configured_bool_only",
        "readiness_port_health_present",
        "readiness_operator_guidance_present",
        "readiness_operator_guidance_has_handoff",
        "readiness_operator_guidance_no_key_leak",
        "readiness_no_key_leak",
        "readiness_no_side_effect",
        "readiness_tshark_protocol_contract_valid",
        "readiness_tshark_protocol_source_only_missing",
        "readiness_tshark_protocol_sanitized",
        "tshark_source_only_support_files_present",
        "tshark_source_only_pack_binary_absent",
        "registry_source_only_support_files_present",
        "registry_source_only_pack_absent",
        "readiness_registry_hive_contract_valid",
        "readiness_registry_hive_source_only_missing",
        "readiness_registry_hive_sanitized",
        "yara_x_source_only_support_files_present",
        "yara_x_source_only_pack_absent",
        "readiness_yara_x_contract_valid",
        "readiness_yara_x_source_only_missing",
        "readiness_yara_x_sanitized",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_agent_chat_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "agent_chat_status",
        "agent_chat_async",
        "agent_chat_run_id_present",
        "agent_chat_poll_count",
        "agent_chat_terminal_status",
        "agent_chat_terminal_artifact_sha256_valid",
        "agent_chat_runtime_switch_safe",
        "agent_chat_runtime_contract_valid",
        "agent_chat_turn_id_present",
        "agent_chat_plan_present",
        "agent_chat_tool_call_count",
        "agent_chat_scenario_load_called",
        "agent_chat_notebook_summary_called",
        "agent_chat_evidence_refs_present",
        "agent_chat_artifact_refs_bounded",
        "agent_chat_advisory_not_confirmed",
        "agent_chat_no_key_leak",
        "agent_chat_no_command_execution",
        "agent_chat_audit_present",
        "agent_run_history_status",
        "agent_run_history_schema_valid",
        "agent_run_history_current_visible",
        "agent_run_history_terminal_result_available",
        "agent_run_history_no_key_leak",
        "agent_run_history_no_side_effect",
        "staged_attachment_status",
        "staged_attachment_list_status",
        "staged_attachment_id_present",
        "staged_attachment_api_contract_valid",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_disables_bytecode_before_importing_launcher():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    disable_index = source.index("sys.dont_write_bytecode = True")
    import_index = source.index("from launcher import traceusb_launcher as launcher")

    assert disable_index < import_index


def test_smoke_portable_exposes_evidence_pack_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "evidence_pack_retrieve_status",
        "evidence_pack_has_evidence_ref",
        "evidence_pack_bounded",
        "evidence_pack_no_credential_leak",
        "evidence_pack_advisory_not_confirmed",
        "evidence_pack_deterministic",
        "evidence_pack_no_side_effect",
        "evidence_pack_ai_recommendations_injected",
        "evidence_pack_direct_command_injected",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_investigation_review_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "investigation_review_status",
        "investigation_review_json_exists",
        "investigation_review_md_exists",
        "investigation_review_has_graph_path",
        "investigation_review_has_timeline",
        "investigation_review_confirmed_hypothesis_separated",
        "investigation_review_items_have_evidence_id",
        "investigation_review_no_image_render",
        "investigation_review_no_credential_leak",
        "investigation_review_advisory_not_confirmed",
        "investigation_review_consumer_status",
        "investigation_review_consumer_projection_valid",
        "investigation_review_consumer_artifacts_revalidated",
        "investigation_review_consumer_no_raw_or_secret",
        "investigation_review_consumer_read_only",
    ]
    for key in expected:
        assert key in source


def test_smoke_portable_exposes_report_polish_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "report_polish_full_status",
        "report_polish_brief_status",
        "report_polish_schema_version",
        "report_polish_report_id_present",
        "report_polish_variant_full",
        "report_polish_variant_brief",
        "report_polish_brief_shorter",
        "report_polish_front_matter_present",
        "report_polish_evidence_appendix_structured",
        "report_polish_confirmed_evidence_gated",
        "report_polish_hypotheses_not_confirmed",
        "report_polish_docx_variant_status",
        "report_polish_pdf_variant_status",
        "report_polish_audit_variant_present",
        "report_polish_no_image_render",
        "report_polish_no_llm_call",
        "report_polish_no_credential_leak",
    ]
    for key in expected:
        assert key in source


def test_require_embedded_runtime_gate_fails_for_venv(tmp_path, capsys):
    python_exe = tmp_path / "runtime" / "python" / "Scripts" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")
    runtime_info = smoke_portable.classify_runtime(tmp_path, python_exe)

    exit_code = smoke_portable.enforce_runtime_gate(runtime_info, require_embedded=True)

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "runtime_is_embedded=False" in captured.out
    assert "require_embedded_runtime_failed=True" in captured.out


def test_require_embedded_runtime_gate_allows_embedded(tmp_path, capsys):
    python_exe = tmp_path / "runtime" / "python" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")
    (python_exe.parent / "TRACEUSB_RUNTIME_INFO.json").write_text(
        json.dumps({"runtime_kind": "embedded"}),
        encoding="utf-8",
    )
    runtime_info = smoke_portable.classify_runtime(tmp_path, python_exe)

    exit_code = smoke_portable.enforce_runtime_gate(runtime_info, require_embedded=True)

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "require_embedded_runtime_failed" not in captured.out


def test_json_file_has_source_lineage_reads_profile(tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(
        json.dumps({"source_evidence_id": "EV-20260628-0009"}),
        encoding="utf-8",
    )

    assert smoke_portable.json_file_has_source_lineage(profile, "EV-20260628-0009")
    assert not smoke_portable.json_file_has_source_lineage(profile, "EV-20260628-0010")


def test_json_file_has_source_lineage_returns_false_for_bad_json(tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text("{bad json", encoding="utf-8")

    assert not smoke_portable.json_file_has_source_lineage(profile, "EV-20260628-0009")


def test_timeline_has_event_level_entry_for_evidence():
    timeline = {
        "events": [
            {
                "kind": "windows_event",
                "time_source": "event_level",
                "evidence_ids": ["EV-20260628-0009"],
            },
            {
                "kind": "evidence",
                "time_source": "record_level",
                "evidence_ids": ["EV-20260628-0010"],
            },
        ]
    }

    assert smoke_portable.timeline_has_event_level_entry_for_evidence(
        timeline,
        "EV-20260628-0009",
    )
    assert not smoke_portable.timeline_has_event_level_entry_for_evidence(
        timeline,
        "EV-20260628-0010",
    )
