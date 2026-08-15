import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "release_checkpoint.py"
SPEC = importlib.util.spec_from_file_location("release_checkpoint", SCRIPT_PATH)
release_checkpoint = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(release_checkpoint)


def test_parse_key_value_output_reads_smoke_keys():
    parsed = release_checkpoint.parse_key_value_output(
        "health_status=200\nruntime_kind=venv\nmapping_template_list_has_saved=True\n"
    )

    assert parsed["health_status"] == "200"
    assert parsed["runtime_kind"] == "venv"
    assert parsed["mapping_template_list_has_saved"] == "True"


def test_command_output_without_file_is_unknown():
    result = release_checkpoint.check_command_output(
        check_id="backend_tests",
        title="Backend full tests",
        output_path=None,
        exit_code=None,
        required_markers=["passed"],
    )

    assert result["status"] == "unknown"
    assert "not provided" in result["summary"]


def test_nonzero_command_exit_code_is_fail(tmp_path):
    output = tmp_path / "pytest.txt"
    output.write_text("1 failed, 10 passed\n", encoding="utf-8")

    result = release_checkpoint.check_command_output(
        check_id="backend_tests",
        title="Backend full tests",
        output_path=output,
        exit_code=1,
        required_markers=["passed"],
    )

    assert result["status"] == "fail"
    assert result["evidence"]["exit_code"] == 1


def test_command_output_reads_utf16_powershell_logs(tmp_path):
    output = tmp_path / "pytest.txt"
    output.write_text("377 passed, 1 warning\n", encoding="utf-16")

    result = release_checkpoint.check_command_output(
        check_id="backend_tests",
        title="Backend full tests",
        output_path=output,
        exit_code=0,
        required_markers=["passed"],
    )

    assert result["status"] == "pass"


def test_command_output_missing_marker_is_unknown(tmp_path):
    output = tmp_path / "frontend-build.txt"
    output.write_text("vite build completed\n", encoding="utf-8")

    result = release_checkpoint.check_command_output(
        check_id="frontend_build",
        title="Frontend build",
        output_path=output,
        exit_code=0,
        required_markers=["built in"],
    )

    assert result["status"] == "unknown"
    assert result["evidence"]["missing_markers"] == ["built in"]


def test_smoke_output_requires_core_keys(tmp_path):
    output = tmp_path / "portable-smoke.txt"
    output.write_text(
        "\n".join(
            [
                "health_status=200",
                "root_status=200",
                "runtime_kind=venv",
                "runtime_is_embedded=False",
                "manifest_verified=True",
                "mapping_template_list_has_saved=True",
            ]
        ),
        encoding="utf-8",
    )

    result = release_checkpoint.check_smoke_output(output, 0)

    assert result["status"] == "pass"
    assert result["evidence"]["keys"]["runtime_kind"] == "venv"


def test_commercial_5a_probe_requires_all_true_synthetic_keys(tmp_path):
    output = tmp_path / "portable-5a-probe.txt"
    output.write_text(
        "\n".join(
            f"{key}=True"
            for key in release_checkpoint.COMMERCIAL_5A_REQUIRED_KEYS
        )
        + "\n",
        encoding="utf-8",
    )

    result = release_checkpoint.check_commercial_5a_probe_output(output, 0)

    assert result["status"] == "pass"
    assert result["evidence"]["scope"] == "probe-owned synthetic process only"
    assert result["evidence"]["mismatches"] == []


def test_commercial_5a_probe_fails_false_key(tmp_path):
    output = tmp_path / "portable-5a-probe.txt"
    lines = [
        f"{key}=True"
        for key in release_checkpoint.COMMERCIAL_5A_REQUIRED_KEYS
    ]
    lines[0] = f"{release_checkpoint.COMMERCIAL_5A_REQUIRED_KEYS[0]}=False"
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")

    result = release_checkpoint.check_commercial_5a_probe_output(output, 0)

    assert result["status"] == "fail"
    assert result["evidence"]["mismatches"] == [
        f"{release_checkpoint.COMMERCIAL_5A_REQUIRED_KEYS[0]}=False"
    ]


def test_build_checks_optionally_includes_commercial_5a_probe(tmp_path):
    output = tmp_path / "portable-5a-probe.txt"
    output.write_text(
        "\n".join(
            f"{key}=True"
            for key in release_checkpoint.COMMERCIAL_5A_REQUIRED_KEYS
        )
        + "\n",
        encoding="utf-8",
    )
    args = release_checkpoint.build_parser().parse_args(
        [
            "--home",
            str(tmp_path),
            "--commercial-5a-probe-output",
            str(output),
            "--commercial-5a-probe-exit-code",
            "0",
        ]
    )

    checks = release_checkpoint.build_checks(args, tmp_path)
    commercial = next(
        item for item in checks if item["id"] == "commercial_5a_portable_probe"
    )

    assert commercial["status"] == "pass"


def test_build_checks_include_portable_build_output(tmp_path):
    output = tmp_path / "build-portable.txt"
    output.write_text(
        "(!) Some chunks are larger than 500 kB after minification.\n"
        "TraceUSB portable package prepared at: D:\\Projects\\TraceUSB\\dist\\TraceUSB-portable\n",
        encoding="utf-8",
    )
    args = release_checkpoint.build_parser().parse_args(
        [
            "--home",
            str(tmp_path),
            "--build-portable-output",
            str(output),
            "--build-portable-exit-code",
            "0",
        ]
    )

    checks = release_checkpoint.build_checks(args, tmp_path)
    portable_build = next(item for item in checks if item["id"] == "portable_build")

    assert portable_build["status"] == "pass"
    assert portable_build["evidence"]["exit_code"] == 0


def test_manifest_check_prefers_smoke_pre_mutation_manifest_evidence(tmp_path):
    smoke_output = tmp_path / "portable-smoke.txt"
    smoke_output.write_text(
        "manifest_verified=True\nmanifest_file_count=10\nmanifest_unexpected_count=0\n",
        encoding="utf-8",
    )

    result = release_checkpoint.check_manifest(tmp_path, smoke_output_path=smoke_output)

    assert result["status"] == "pass"
    assert result["evidence"]["source"] == "portable_smoke_pre_backend_manifest"


def test_venv_runtime_marks_embedded_runtime_blocked(tmp_path):
    python_exe = tmp_path / "runtime" / "python" / "Scripts" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")

    checks = release_checkpoint.build_runtime_checks(tmp_path)
    embedded = next(item for item in checks if item["id"] == "embedded_runtime")

    assert embedded["status"] == "blocked"
    assert "embed-amd64.zip" in embedded["unblock_condition"]


def test_hygiene_fails_when_real_local_env_is_packaged(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "local.env.example").write_text("MiniMax_API_KEY=\n", encoding="utf-8")
    (config / "local.env").write_text("MiniMax_API_KEY=secret\n", encoding="utf-8")

    result = release_checkpoint.check_portable_hygiene(tmp_path, smoke_case_id="CASE-SMOKE")

    assert result["status"] == "fail"
    assert "local.env" in result["summary"]


def test_hygiene_passes_for_clean_config_and_removed_smoke_case(tmp_path, monkeypatch):
    monkeypatch.setattr(release_checkpoint, "port_is_listening", lambda: False)
    config = tmp_path / "config"
    config.mkdir()
    (config / "local.env.example").write_text("MiniMax_API_KEY=\n", encoding="utf-8")
    (tmp_path / "cases").mkdir()

    result = release_checkpoint.check_portable_hygiene(tmp_path, smoke_case_id="CASE-SMOKE")

    assert result["status"] == "pass"
    assert result["evidence"]["config_files"] == ["local.env.example"]


def test_conclusion_prefers_fail_over_unknown_and_blocked():
    checks = [
        release_checkpoint.make_check("a", "A", "blocked", "blocked"),
        release_checkpoint.make_check("b", "B", "fail", "failed"),
        release_checkpoint.make_check("c", "C", "unknown", "unknown"),
    ]

    assert release_checkpoint.determine_conclusion(checks) == "failed"


def test_conclusion_with_blocked_embedded_runtime_is_feature_complete_candidate():
    checks = [
        release_checkpoint.make_check("backend_tests", "Backend tests", "pass", "ok"),
        release_checkpoint.make_check("portable_smoke", "Portable smoke", "pass", "ok"),
        release_checkpoint.make_check("embedded_runtime", "Embedded runtime", "blocked", "blocked"),
    ]

    assert release_checkpoint.determine_conclusion(checks) == "feature_complete_candidate"


def test_known_gaps_drop_embedded_runtime_gap_when_embedded_check_passes(tmp_path):
    checks = [
        release_checkpoint.make_check("backend_tests", "Backend tests", "pass", "ok"),
        release_checkpoint.make_check("embedded_runtime", "Embedded runtime", "pass", "ok"),
    ]

    checkpoint = release_checkpoint.build_checkpoint_payload(
        project_root=tmp_path,
        portable_home=tmp_path / "dist" / "TraceUSB-portable",
        checks=checks,
        known_gaps=release_checkpoint.known_gaps_for_checks(checks),
        evidence_files=[],
        generated_at_utc="2026-06-28T15:00:00Z",
    )

    gap_ids = {gap["id"] for gap in checkpoint["known_gaps"]}
    assert "embedded_python_runtime_smoke" not in gap_ids
    assert "release_manifest_final_checkpoint_provenance" not in gap_ids
    assert "code_signing" in gap_ids


def test_reproduction_commands_use_embedded_release_hardening_path():
    commands = "\n".join(release_checkpoint.reproduction_commands())

    assert "prepare_embedded_runtime.ps1" in commands
    assert "-RuntimePythonSource build\\embedded-python-runtime\\python" in commands
    assert "-RequireEmbeddedRuntime" in commands
    assert "--require-embedded-runtime" in commands


def test_reproduction_commands_use_release_manifest_placeholder():
    commands = "\n".join(release_checkpoint.reproduction_commands())

    assert "--distribution-output logs\\release-package-20260629.txt" in commands
    assert "--distribution-manifest dist\\releases\\<release_name>\\release_manifest.json" in commands
    assert "TraceUSB-P0-20260629T041500Z" not in commands


def test_write_checkpoint_artifacts_stays_outside_cases(tmp_path):
    output_root = tmp_path / "logs" / "release_checkpoints"
    checks = [release_checkpoint.make_check("backend_tests", "Backend tests", "pass", "ok")]
    checkpoint = release_checkpoint.build_checkpoint_payload(
        project_root=tmp_path,
        portable_home=tmp_path / "dist" / "TraceUSB-portable",
        checks=checks,
        known_gaps=release_checkpoint.default_known_gaps(),
        evidence_files=[],
        generated_at_utc="2026-06-28T15:00:00Z",
    )

    result = release_checkpoint.write_checkpoint_artifacts(checkpoint, output_root)

    assert result["json_path"].is_file()
    assert result["markdown_path"].is_file()
    assert "cases" not in result["json_path"].parts
    assert "checkpoint_sha256" in result

    payload = json.loads(result["json_path"].read_text(encoding="utf-8"))
    assert payload["schema_version"] == "traceusb.release_checkpoint.v1"
    assert payload["artifact_hashes"]["checkpoint_md_sha256"] == result["checkpoint_md_sha256"]


def test_write_release_provenance_sidecar_links_final_checkpoint_without_mutating_archive(tmp_path):
    release_dir = tmp_path / "dist" / "releases" / "TraceUSB-P0-test"
    release_dir.mkdir(parents=True)
    archive = release_dir / "TraceUSB-P0-test.zip"
    archive.write_bytes(b"traceusb release zip bytes")
    archive_sha256 = release_checkpoint.sha256_file(archive)
    manifest = release_dir / "release_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.release_manifest.v1",
                "release_name": "TraceUSB-P0-test",
                "archive_path": str(archive),
                "archive_sha256": archive_sha256,
                "checkpoint_path": "logs\\release_checkpoints\\pre\\checkpoint.json",
                "checkpoint_conclusion": "incomplete_evidence",
            }
        ),
        encoding="utf-8",
    )
    checkpoint = release_checkpoint.build_checkpoint_payload(
        project_root=tmp_path,
        portable_home=tmp_path / "dist" / "TraceUSB-portable",
        checks=[release_checkpoint.make_check("backend_tests", "Backend tests", "pass", "ok")],
        known_gaps=[],
        evidence_files=[],
        generated_at_utc="2026-07-03T05:55:10Z",
    )
    artifacts = release_checkpoint.write_checkpoint_artifacts(
        checkpoint,
        tmp_path / "logs" / "release_checkpoints" / "final",
    )

    result = release_checkpoint.write_release_provenance_sidecar(
        distribution_manifest_path=manifest,
        checkpoint=checkpoint,
        checkpoint_artifacts=artifacts,
        project_root_path=tmp_path,
    )

    assert result is not None
    provenance_path = release_dir / "release_final_provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    assert provenance["schema_version"] == "traceusb.release_provenance.v1"
    assert provenance["release_name"] == "TraceUSB-P0-test"
    assert provenance["final_checkpoint_conclusion"] == "release_candidate"
    assert provenance["release_manifest_checkpoint_conclusion"] == "incomplete_evidence"
    assert provenance["final_checkpoint_supersedes_manifest_checkpoint"] is True
    assert provenance["archive_sha256_matches_manifest"] is True
    assert release_checkpoint.sha256_file(archive) == archive_sha256
    assert (release_dir / "release_final_provenance.md").is_file()


def test_write_release_provenance_sidecar_noops_without_manifest(tmp_path):
    checkpoint = release_checkpoint.build_checkpoint_payload(
        project_root=tmp_path,
        portable_home=tmp_path / "dist" / "TraceUSB-portable",
        checks=[release_checkpoint.make_check("backend_tests", "Backend tests", "pass", "ok")],
        known_gaps=[],
        evidence_files=[],
        generated_at_utc="2026-07-03T05:55:10Z",
    )
    artifacts = release_checkpoint.write_checkpoint_artifacts(
        checkpoint,
        tmp_path / "logs" / "release_checkpoints" / "final",
    )

    result = release_checkpoint.write_release_provenance_sidecar(
        distribution_manifest_path=None,
        checkpoint=checkpoint,
        checkpoint_artifacts=artifacts,
        project_root_path=tmp_path,
    )

    assert result is None


def test_copy_evidence_file_records_sha256(tmp_path):
    source = tmp_path / "backend-pytest.txt"
    source.write_text("365 passed, 1 warning\n", encoding="utf-8")
    evidence_dir = tmp_path / "checkpoint" / "evidence"

    record = release_checkpoint.copy_evidence_file(
        label="backend_pytest",
        source_path=source,
        evidence_dir=evidence_dir,
    )

    assert record["label"] == "backend_pytest"
    assert Path(record["copied_path"]).is_file()
    assert len(record["sha256"]) == 64


def test_relocation_smoke_output_passes_when_required_keys_are_present(tmp_path):
    output = tmp_path / "relocation-smoke.txt"
    output.write_text(
        "\n".join(
            [
                "relocation_smoke_status=pass",
                "relocation_mode=subst",
                "relocation_runtime_kind=embedded",
                "relocation_runtime_is_embedded=True",
                "relocation_manifest_verified=True",
                "relocation_settings_home_matches=True",
                "relocation_settings_cases_root_matches=True",
                "relocation_command_abs_paths_exist=True",
                "relocation_command_abs_paths_under_relocated_home=True",
                "relocation_command_rel_paths_under_cases=True",
                "relocation_source_path_residue_found=False",
                "relocation_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )

    result = release_checkpoint.check_relocation_output(output, 0)

    assert result["id"] == "relocation_smoke"
    assert result["status"] == "pass"
    assert result["evidence"]["keys"]["relocation_mode"] == "subst"


def test_relocation_smoke_output_unknown_when_missing():
    result = release_checkpoint.check_relocation_output(None, None)

    assert result["id"] == "relocation_smoke"
    assert result["status"] == "unknown"
    assert "not provided" in result["summary"]


def test_relocation_smoke_output_fails_on_nonzero_exit(tmp_path):
    output = tmp_path / "relocation-smoke.txt"
    output.write_text("relocation_smoke_status=fail\n", encoding="utf-8")

    result = release_checkpoint.check_relocation_output(output, 1)

    assert result["status"] == "fail"
    assert result["evidence"]["exit_code"] == 1


def test_relocation_smoke_output_unknown_when_required_key_missing(tmp_path):
    output = tmp_path / "relocation-smoke.txt"
    output.write_text(
        "relocation_smoke_status=pass\n"
        "relocation_runtime_kind=embedded\n"
        "relocation_runtime_is_embedded=True\n",
        encoding="utf-8",
    )

    result = release_checkpoint.check_relocation_output(output, 0)

    assert result["status"] == "unknown"
    assert "missing relocation markers" in result["summary"]
    assert "relocation_manifest_verified=True" in result["evidence"]["missing_markers"]


def test_build_checks_include_relocation_smoke_when_output_provided(tmp_path):
    relocation_output = tmp_path / "relocation-smoke.txt"
    relocation_output.write_text(
        "\n".join(
            [
                "relocation_smoke_status=pass",
                "relocation_mode=directory",
                "relocation_runtime_kind=embedded",
                "relocation_runtime_is_embedded=True",
                "relocation_manifest_verified=True",
                "relocation_settings_home_matches=True",
                "relocation_settings_cases_root_matches=True",
                "relocation_command_abs_paths_exist=True",
                "relocation_command_abs_paths_under_relocated_home=True",
                "relocation_command_rel_paths_under_cases=True",
                "relocation_source_path_residue_found=False",
                "relocation_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )
    args = release_checkpoint.build_parser().parse_args(
        [
            "--home",
            str(tmp_path),
            "--relocation-smoke-output",
            str(relocation_output),
            "--relocation-smoke-exit-code",
            "0",
        ]
    )

    checks = release_checkpoint.build_checks(args, tmp_path)
    relocation = next(item for item in checks if item["id"] == "relocation_smoke")

    assert relocation["status"] == "pass"


def test_distribution_artifact_output_passes_when_required_keys_are_present(tmp_path):
    archive = tmp_path / "TraceUSB-P0-test.zip"
    archive.write_bytes(b"traceusb release zip bytes")
    archive_sha256 = release_checkpoint.sha256_file(archive)
    manifest = tmp_path / "release_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.release_manifest.v1",
                "release_name": "TraceUSB-P0-test",
                "archive_path": str(archive),
                "archive_sha256": archive_sha256,
                "runtime_kind": "embedded",
                "runtime_is_embedded": True,
                "extract_smoke": {"enabled": True, "status": "pass"},
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "release-package.txt"
    output.write_text(
        "\n".join(
            [
                "release_package_status=pass",
                "release_archive_exists=True",
                f"release_archive_path={archive}",
                f"release_archive_sha256={archive_sha256}",
                "release_sha256_file_exists=True",
                "release_manifest_json_exists=True",
                "release_manifest_markdown_exists=True",
                "release_staging_manifest_verified=True",
                "release_archive_contains_traceusb_exe=True",
                "release_archive_contains_embedded_python=True",
                "release_archive_excludes_dist_releases=True",
                "release_extract_smoke_status=pass",
                "release_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )

    result = release_checkpoint.check_distribution_output(output, 0, manifest)

    assert result["id"] == "distribution_artifact"
    assert result["status"] == "pass"
    assert result["evidence"]["manifest"]["schema_version"] == "traceusb.release_manifest.v1"


def test_distribution_artifact_output_unknown_when_missing():
    result = release_checkpoint.check_distribution_output(None, None, None)

    assert result["id"] == "distribution_artifact"
    assert result["status"] == "unknown"
    assert "not provided" in result["summary"]


def test_distribution_artifact_output_fails_on_nonzero_exit(tmp_path):
    output = tmp_path / "release-package.txt"
    output.write_text("release_package_status=fail\n", encoding="utf-8")

    result = release_checkpoint.check_distribution_output(output, 1, None)

    assert result["status"] == "fail"
    assert result["evidence"]["exit_code"] == 1


def test_distribution_artifact_output_unknown_when_required_marker_missing(tmp_path):
    output = tmp_path / "release-package.txt"
    output.write_text(
        "release_package_status=pass\n"
        "release_archive_exists=True\n",
        encoding="utf-8",
    )

    result = release_checkpoint.check_distribution_output(output, 0, None)

    assert result["status"] == "unknown"
    assert "missing distribution markers" in result["summary"]
    assert "release_extract_smoke_status=pass" in result["evidence"]["missing_markers"]


def test_build_checks_include_distribution_artifact_when_output_provided(tmp_path):
    archive = tmp_path / "TraceUSB-P0-test.zip"
    archive.write_bytes(b"traceusb release zip bytes")
    archive_sha256 = release_checkpoint.sha256_file(archive)
    manifest = tmp_path / "release_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.release_manifest.v1",
                "release_name": "TraceUSB-P0-test",
                "archive_path": str(archive),
                "archive_sha256": archive_sha256,
                "runtime_kind": "embedded",
                "runtime_is_embedded": True,
                "extract_smoke": {"enabled": True, "status": "pass"},
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "release-package.txt"
    output.write_text(
        "\n".join(
            [
                "release_package_status=pass",
                "release_archive_exists=True",
                f"release_archive_path={archive}",
                f"release_archive_sha256={archive_sha256}",
                "release_sha256_file_exists=True",
                "release_manifest_json_exists=True",
                "release_manifest_markdown_exists=True",
                "release_staging_manifest_verified=True",
                "release_archive_contains_traceusb_exe=True",
                "release_archive_contains_embedded_python=True",
                "release_archive_excludes_dist_releases=True",
                "release_extract_smoke_status=pass",
                "release_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )
    args = release_checkpoint.build_parser().parse_args(
        [
            "--home",
            str(tmp_path),
            "--distribution-output",
            str(output),
            "--distribution-exit-code",
            "0",
            "--distribution-manifest",
            str(manifest),
        ]
    )

    checks = release_checkpoint.build_checks(args, tmp_path)
    distribution = next(item for item in checks if item["id"] == "distribution_artifact")

    assert distribution["status"] == "pass"


def test_media_verification_output_passes_when_required_keys_are_present(tmp_path):
    output = tmp_path / "media-verification.txt"
    output.write_text(
        "\n".join(
            [
                "media_verify_status=pass",
                "media_archive_sha256_matches_manifest=True",
                "media_sha256_sidecar_matches=True",
                "media_package_manifest_verified=True",
                "media_runtime_kind=embedded",
                "media_runtime_is_embedded=True",
                "media_health_status=200",
                "media_settings_home_matches=True",
                "media_settings_cases_root_matches=True",
                "media_backend_stopped=True",
                "media_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )

    result = release_checkpoint.check_media_verification_output(output, 0)

    assert result["id"] == "media_verification"
    assert result["status"] == "pass"
    assert result["evidence"]["keys"]["media_health_status"] == "200"


def test_media_verification_output_unknown_when_missing():
    result = release_checkpoint.check_media_verification_output(None, None)

    assert result["id"] == "media_verification"
    assert result["status"] == "unknown"
    assert "not provided" in result["summary"]


def test_media_verification_output_fails_on_nonzero_exit(tmp_path):
    output = tmp_path / "media-verification.txt"
    output.write_text("media_verify_status=fail\n", encoding="utf-8")

    result = release_checkpoint.check_media_verification_output(output, 1)

    assert result["status"] == "fail"
    assert result["evidence"]["exit_code"] == 1


def test_build_checks_include_media_verification_when_output_provided(tmp_path):
    output = tmp_path / "media-verification.txt"
    output.write_text(
        "\n".join(
            [
                "media_verify_status=pass",
                "media_archive_sha256_matches_manifest=True",
                "media_sha256_sidecar_matches=True",
                "media_package_manifest_verified=True",
                "media_runtime_kind=embedded",
                "media_runtime_is_embedded=True",
                "media_health_status=200",
                "media_settings_home_matches=True",
                "media_settings_cases_root_matches=True",
                "media_backend_stopped=True",
                "media_cleanup_completed=True",
            ]
        ),
        encoding="utf-8",
    )
    args = release_checkpoint.build_parser().parse_args(
        [
            "--home",
            str(tmp_path),
            "--media-verification-output",
            str(output),
            "--media-verification-exit-code",
            "0",
        ]
    )

    checks = release_checkpoint.build_checks(args, tmp_path)
    media = next(item for item in checks if item["id"] == "media_verification")

    assert media["status"] == "pass"
