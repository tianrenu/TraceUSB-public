import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from launcher import traceusb_launcher


def _invoke_checked_command_source() -> str:
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")
    match = re.search(
        r"function Invoke-CheckedCommand \{.*?\n\}",
        script,
        flags=re.DOTALL,
    )
    assert match is not None
    return match.group(0)


def _powershell_function_source(script: str, name: str) -> str:
    needle = f"function {name}"
    start = script.index(needle)
    brace_start = script.index("{", start)
    depth = 0
    for index in range(brace_start, len(script)):
        char = script[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return script[start : index + 1]
    raise AssertionError(f"Function not closed: {name}")


def _ps_single_quoted(value: Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _run_source_residue_harness(tmp_path: Path, case_dir: Path, source_home: Path) -> subprocess.CompletedProcess:
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")
    function_names = [
        "Resolve-FullPath",
        "Test-SourceResidueScanCandidate",
        "Find-SourcePathResidue",
    ]
    functions = "\n\n".join(
        _powershell_function_source(script, name)
        for name in function_names
        if f"function {name}" in script
    )
    harness = tmp_path / "source_residue_harness.ps1"
    harness.write_text(
        "\n".join(
            [
                '$ErrorActionPreference = "Stop"',
                functions,
                f"$result = Find-SourcePathResidue -CaseDir {_ps_single_quoted(case_dir)} -SourceHome {_ps_single_quoted(source_home)}",
                'Write-Output "residue=$result"',
            ]
        ),
        encoding="utf-8",
    )
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(harness),
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )


def _run_release_final_provenance_harness(
    tmp_path: Path,
    release_dir: Path,
    manifest_path: Path,
    archive_sha256: str,
) -> subprocess.CompletedProcess:
    script = (ROOT / "scripts" / "verify_release_on_media.ps1").read_text(encoding="utf-8")
    function_names = [
        "Read-JsonFile",
        "Get-FileSha256",
        "Test-ReleaseFinalProvenance",
    ]
    functions = "\n\n".join(_powershell_function_source(script, name) for name in function_names)
    harness = tmp_path / "release_final_provenance_harness.ps1"
    harness.write_text(
        "\n".join(
            [
                '$ErrorActionPreference = "Stop"',
                functions,
                f"$manifest = Read-JsonFile -PathValue {_ps_single_quoted(manifest_path)}",
                (
                    "$result = Test-ReleaseFinalProvenance "
                    f"-ReleaseDirectory {_ps_single_quoted(release_dir)} "
                    f"-ManifestPath {_ps_single_quoted(manifest_path)} "
                    "-ReleaseManifest $manifest "
                    f"-ArchiveSha256 '{archive_sha256}'"
                ),
                'Write-Output "present=$($result.Present)"',
                'Write-Output "status=$($result.Status)"',
                'Write-Output "schema_valid=$($result.SchemaValid)"',
                'Write-Output "release_name_matches=$($result.ReleaseNameMatches)"',
                'Write-Output "manifest_sha256_matches=$($result.ManifestSha256Matches)"',
                'Write-Output "archive_sha256_matches=$($result.ArchiveSha256Matches)"',
                'Write-Output "final_conclusion=$($result.FinalConclusion)"',
                'Write-Output "supersedes=$($result.SupersedesManifestCheckpoint)"',
                'Write-Output "markdown_present=$($result.MarkdownPresent)"',
            ]
        ),
        encoding="utf-8",
    )
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(harness),
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )


def _write_release_manifest_with_archive(tmp_path: Path) -> tuple[Path, Path, str]:
    release_dir = tmp_path / "release"
    release_dir.mkdir()
    archive = release_dir / "TraceUSB-P0-test.zip"
    archive.write_bytes(b"traceusb release zip bytes")
    archive_sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest = release_dir / "release_manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.release_manifest.v1",
                "release_name": "TraceUSB-P0-test",
                "archive_path": str(archive),
                "archive_sha256": archive_sha256,
            }
        ),
        encoding="utf-8",
    )
    return release_dir, manifest, archive_sha256


def _write_release_final_provenance(
    release_dir: Path,
    manifest_path: Path,
    archive_sha256: str,
    **overrides: object,
) -> None:
    payload = {
        "schema_version": "traceusb.release_provenance.v1",
        "generated_at_utc": "2026-07-03T05:55:10Z",
        "release_name": "TraceUSB-P0-test",
        "release_manifest_path": str(manifest_path),
        "release_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "release_manifest_checkpoint_path": "logs\\release_checkpoints\\pre\\checkpoint.json",
        "release_manifest_checkpoint_conclusion": "incomplete_evidence",
        "final_checkpoint_path": "logs\\release_checkpoints\\final\\checkpoint.json",
        "final_checkpoint_sha256": "a" * 64,
        "final_checkpoint_markdown_path": "logs\\release_checkpoints\\final\\checkpoint.md",
        "final_checkpoint_markdown_sha256": "b" * 64,
        "final_checkpoint_conclusion": "release_candidate",
        "archive_path": str(release_dir / "TraceUSB-P0-test.zip"),
        "archive_sha256": archive_sha256,
        "archive_actual_sha256": archive_sha256,
        "archive_sha256_matches_manifest": True,
        "final_checkpoint_supersedes_manifest_checkpoint": True,
    }
    payload.update(overrides)
    (release_dir / "release_final_provenance.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    (release_dir / "release_final_provenance.md").write_text(
        "# TraceUSB Release Final Checkpoint Provenance\n",
        encoding="utf-8",
    )


def _run_invoke_checked_command_harness(tmp_path: Path, body: str) -> subprocess.CompletedProcess:
    harness = _write_invoke_checked_command_harness(tmp_path, body)
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(harness),
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )


def _write_invoke_checked_command_harness(tmp_path: Path, body: str) -> Path:
    harness = tmp_path / "invoke_checked_command_harness.ps1"
    harness.write_text(
        "\n".join(
            [
                '$ErrorActionPreference = "Stop"',
                _invoke_checked_command_source(),
                body,
            ]
        ),
        encoding="utf-8",
    )
    return harness


def _run_harness_with_all_streams_redirected(tmp_path: Path, body: str) -> tuple[subprocess.CompletedProcess, Path]:
    harness = _write_invoke_checked_command_harness(tmp_path, body)
    capture = tmp_path / "all-streams.txt"
    command = f"& '{harness}' *> '{capture}'; exit $LASTEXITCODE"
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    return completed, capture


def test_resolve_traceusb_home_uses_launcher_location_without_drive_assumption():
    anchor = ROOT / "launcher" / "traceusb_launcher.py"

    assert traceusb_launcher.resolve_traceusb_home(anchor) == ROOT.resolve()


def test_build_backend_env_uses_explicit_allowlist_and_drops_runtime_secrets():
    host_environment = {
        "PATH": r"C:\Windows\System32",
        "SYSTEMROOT": r"C:\Windows",
        "MiniMax_API_KEY": "minimax-backend-only",
        "HTTPS_PROXY": "http://127.0.0.1:8080",
        "TRACEUSB_AGENT_BACKEND": "codex_runtime",
        "TRACEUSB_FAKE_MINIMAX_RESPONSES": "[]",
        "OPENAI_API_KEY": "must-not-cross-launcher",
        "ANTHROPIC_API_KEY": "must-not-cross-launcher",
        "CODEX_HOME": r"C:\Users\operator\.codex",
        "TRACEUSB_MCP_CAPABILITY": "must-not-cross-launcher",
        "TRACEUSB_TEST_EXISTING": "must-not-cross-launcher",
    }

    env = traceusb_launcher.build_backend_env(ROOT, host_environment=host_environment)

    assert env["TRACEUSB_HOME"] == str(ROOT.resolve())
    assert env["PATH"] == host_environment["PATH"]
    assert env["SYSTEMROOT"] == host_environment["SYSTEMROOT"]
    assert env["MiniMax_API_KEY"] == "minimax-backend-only"
    assert env["HTTPS_PROXY"] == host_environment["HTTPS_PROXY"]
    assert env["TRACEUSB_AGENT_BACKEND"] == "codex_runtime"
    assert env["CODEX_EXEC_SERVER_URL"] == "none"
    assert "OPENAI_API_KEY" not in env
    assert "ANTHROPIC_API_KEY" not in env
    assert "CODEX_HOME" not in env
    assert "TRACEUSB_MCP_CAPABILITY" not in env
    assert "TRACEUSB_FAKE_MINIMAX_RESPONSES" not in env
    assert "TRACEUSB_TEST_EXISTING" not in env
    assert host_environment["CODEX_HOME"] == r"C:\Users\operator\.codex"


def test_build_backend_env_only_accepts_explicit_test_fake_response_injection():
    env = traceusb_launcher.build_backend_env(
        ROOT,
        host_environment={"TRACEUSB_FAKE_MINIMAX_RESPONSES": "host-injected"},
        test_only_environment={"TRACEUSB_FAKE_MINIMAX_RESPONSES": "[]"},
    )

    assert env["TRACEUSB_FAKE_MINIMAX_RESPONSES"] == "[]"

    with pytest.raises(ValueError, match="Unsupported test-only backend environment"):
        traceusb_launcher.build_backend_env(
            ROOT,
            host_environment={},
            test_only_environment={"MiniMax_API_KEY": "must-not-override"},
        )


def test_build_backend_env_accepts_codex_provider_script_only_explicitly():
    script = json.dumps(
        {
            "schema_version": "traceusb.test_codex_provider_script.v1",
            "required_request_text": "synthetic",
            "steps": [{"kind": "text", "text": "done"}],
        }
    )
    env = traceusb_launcher.build_backend_env(
        ROOT,
        host_environment={
            "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT": "host-injected"
        },
        test_only_environment={
            "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT": script
        },
    )

    assert env["TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"] == script


def test_launcher_test_provider_argument_is_confined_to_probe_log_root(
    tmp_path: Path,
):
    allowed = tmp_path / "logs" / "architecture_spikes"
    allowed.mkdir(parents=True)
    script = allowed / "provider.json"
    script.write_bytes(
        b"\xef\xbb\xbf"
        + json.dumps(
            {
                "schema_version": "traceusb.test_codex_provider_script.v1",
                "required_request_text": "synthetic",
                "steps": [{"kind": "text", "text": "done"}],
            }
        ).encode("utf-8")
    )

    environment = traceusb_launcher.load_test_only_environment(
        tmp_path,
        [
            "--traceusb-test-codex-provider-script",
            str(script),
        ],
    )

    assert json.loads(environment["TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"])[
        "schema_version"
    ] == "traceusb.test_codex_provider_script.v1"

    outside = tmp_path / "outside.json"
    outside.write_text(script.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ValueError, match="architecture_spikes"):
        traceusb_launcher.load_test_only_environment(
            tmp_path,
            [
                "--traceusb-test-codex-provider-script",
                str(outside),
            ],
        )


def test_build_backend_env_does_not_leak_bytecode_policy_to_command_children():
    env = traceusb_launcher.build_backend_env(ROOT)

    assert "PYTHONDONTWRITEBYTECODE" not in env


def test_backend_command_targets_fastapi_on_loopback_port():
    command = traceusb_launcher.backend_command()

    assert command[0] == sys.executable
    assert command[1] == "-B"
    assert "uvicorn" in command
    assert "app.main:app" in command
    assert "127.0.0.1" in command
    assert "8765" in command


def test_frozen_backend_command_uses_traceusb_python_instead_of_launcher(monkeypatch, tmp_path):
    launcher_exe = tmp_path / "TraceUSB.exe"
    portable_python = tmp_path / "runtime" / "python" / "python.exe"
    portable_python.parent.mkdir(parents=True)
    portable_python.write_text("", encoding="utf-8")

    monkeypatch.setattr(traceusb_launcher.sys, "frozen", True, raising=False)
    monkeypatch.setattr(traceusb_launcher.sys, "executable", str(launcher_exe))

    command = traceusb_launcher.backend_command(
        traceusb_home=tmp_path,
        python_executable=portable_python,
    )

    assert command[0] == str(portable_python.resolve())
    assert command[0] != str(launcher_exe)


def test_traceusb_python_environment_variable_has_priority(monkeypatch, tmp_path):
    configured_python = tmp_path / "custom" / "python.exe"
    configured_python.parent.mkdir()
    configured_python.write_text("", encoding="utf-8")

    resolved = traceusb_launcher.resolve_python_executable(
        tmp_path,
        environ={"TRACEUSB_PYTHON": str(configured_python)},
    )

    assert resolved == configured_python.resolve()


def test_missing_traceusb_python_environment_variable_path_raises_clear_error(tmp_path):
    missing_python = tmp_path / "missing" / "python.exe"

    with pytest.raises(FileNotFoundError, match="TRACEUSB_PYTHON"):
        traceusb_launcher.resolve_python_executable(
            tmp_path,
            environ={"TRACEUSB_PYTHON": str(missing_python)},
        )


def test_portable_python_candidate_is_selected_when_frozen(monkeypatch, tmp_path):
    candidate = tmp_path / "runtime" / "python" / "python.exe"
    candidate.parent.mkdir(parents=True)
    candidate.write_text("", encoding="utf-8")

    monkeypatch.setattr(traceusb_launcher.sys, "frozen", True, raising=False)

    resolved = traceusb_launcher.resolve_python_executable(tmp_path, environ={})

    assert resolved == candidate.resolve()


def test_portable_venv_python_candidate_is_selected_when_frozen(monkeypatch, tmp_path):
    candidate = tmp_path / "runtime" / "python" / "Scripts" / "python.exe"
    candidate.parent.mkdir(parents=True)
    candidate.write_text("", encoding="utf-8")

    monkeypatch.setattr(traceusb_launcher.sys, "frozen", True, raising=False)

    resolved = traceusb_launcher.resolve_python_executable(tmp_path, environ={})

    assert resolved == candidate.resolve()


def test_build_portable_readme_template_preserves_markdown_and_current_smoke_scope():
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")

    assert "$readme = @'" in script
    assert "'@" in script
    assert "`runtime/python/python.exe`" in script
    assert "`runtime/python/Scripts/python.exe`" in script
    assert "Final Report Draft" in script
    assert "Audit Log JSON / Markdown" in script
    assert "reports/final-drafts" in script
    assert "exports/audit" in script
    assert "A clean build without `-RuntimePythonSource` creates a local venv runtime" in script


def test_build_portable_invoke_checked_command_allows_native_stderr_with_zero_exit(tmp_path):
    completed = _run_invoke_checked_command_harness(
        tmp_path,
        """
$powershellExe = Join-Path $PSHOME "powershell.exe"
Invoke-CheckedCommand -FilePath $powershellExe -ArgumentList @(
    "-NoProfile",
    "-Command",
    "[Console]::Error.WriteLine('traceusb warning on stderr'); exit 0"
) -WorkingDirectory "."
Write-Host "stderr-zero-ok"
""",
    )

    assert completed.returncode == 0
    assert "traceusb warning on stderr" in (completed.stdout + completed.stderr)
    assert "stderr-zero-ok" in completed.stdout


def test_build_portable_invoke_checked_command_allows_native_stderr_with_all_streams_redirected(tmp_path):
    completed, capture = _run_harness_with_all_streams_redirected(
        tmp_path,
        """
$powershellExe = Join-Path $PSHOME "powershell.exe"
Invoke-CheckedCommand -FilePath $powershellExe -ArgumentList @(
    "-NoProfile",
    "-Command",
    "[Console]::Error.WriteLine('traceusb redirected warning'); exit 0"
) -WorkingDirectory "."
Write-Host "redirected-stderr-zero-ok"
""",
    )

    capture_text = capture.read_text(encoding="utf-16", errors="replace")
    assert completed.returncode == 0
    assert "traceusb redirected warning" in capture_text
    assert "redirected-stderr-zero-ok" in capture_text
    assert "NativeCommandError" not in capture_text


def test_build_portable_invoke_checked_command_keeps_nonzero_exit_fatal(tmp_path):
    completed = _run_invoke_checked_command_harness(
        tmp_path,
        """
$powershellExe = Join-Path $PSHOME "powershell.exe"
try {
    Invoke-CheckedCommand -FilePath $powershellExe -ArgumentList @(
        "-NoProfile",
        "-Command",
        "[Console]::Error.WriteLine('traceusb fatal on stderr'); exit 7"
    ) -WorkingDirectory "."
    throw "expected Invoke-CheckedCommand to fail"
}
catch {
    if ($_.Exception.Message -notlike "*exit code 7*") {
        throw
    }
    Write-Host "nonzero-still-fatal"
}
""",
    )

    assert completed.returncode == 0
    assert "traceusb fatal on stderr" in (completed.stdout + completed.stderr)
    assert "nonzero-still-fatal" in completed.stdout


def test_build_portable_safe_remove_rejects_junction_without_deleting_target(tmp_path):
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")
    functions = "\n\n".join(
        _powershell_function_source(script, name)
        for name in (
            "Resolve-FullPath",
            "Assert-PathUnder",
            "Assert-NoReparseAncestors",
            "Remove-DirectorySafely",
        )
    )
    allowed = tmp_path / "allowed"
    external = tmp_path / "external"
    junction = allowed / "TraceUSB-portable"
    sentinel = external / "sentinel.txt"
    allowed.mkdir()
    external.mkdir()
    sentinel.write_text("must survive", encoding="utf-8")
    harness = tmp_path / "safe_remove_harness.ps1"
    harness.write_text(
        "\n".join(
            [
                '$ErrorActionPreference = "Stop"',
                functions,
                f"$junction = {_ps_single_quoted(junction)}",
                f"$external = {_ps_single_quoted(external)}",
                "New-Item -ItemType Junction -Path $junction -Target $external | Out-Null",
                "try {",
                f"  Remove-DirectorySafely -Target $junction -AllowedParent {_ps_single_quoted(allowed)} -Label 'OutputDir'",
                "  throw 'expected junction rejection'",
                "}",
                "catch {",
                "  if ($_.Exception.Message -notlike '*reparse-point ancestor*') { throw }",
                "  Write-Output 'junction_rejected=True'",
                "}",
            ]
        ),
        encoding="utf-8",
    )

    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(harness),
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    if junction.exists():
        junction.rmdir()

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "junction_rejected=True" in completed.stdout
    assert sentinel.read_text(encoding="utf-8") == "must survive"


def test_missing_portable_python_in_frozen_mode_raises_clear_error(monkeypatch, tmp_path):
    monkeypatch.setattr(traceusb_launcher.sys, "frozen", True, raising=False)

    with pytest.raises(FileNotFoundError, match="bundled Python|TRACEUSB_PYTHON"):
        traceusb_launcher.resolve_python_executable(tmp_path, environ={})


def test_launch_backend_waits_for_health_ready_and_opens_ui_root(monkeypatch):
    started = {}
    opened_urls = []
    health_checks = []

    class FakeProcess:
        def poll(self):
            return None

    class FakeHealthResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_popen(command, cwd, env):
        started["command"] = command
        started["cwd"] = Path(cwd)
        started["env"] = env
        return FakeProcess()

    def fake_urlopen(url, timeout):
        health_checks.append((url, timeout))
        return FakeHealthResponse()

    monkeypatch.setattr(traceusb_launcher.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(traceusb_launcher.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(traceusb_launcher.webbrowser, "open", lambda url: opened_urls.append(url))

    process = traceusb_launcher.launch_backend(ROOT, readiness_timeout_seconds=1.0)

    assert isinstance(process, FakeProcess)
    assert started["command"] == traceusb_launcher.backend_command()
    assert started["cwd"] == ROOT.resolve() / "backend"
    assert started["env"]["TRACEUSB_HOME"] == str(ROOT.resolve())
    assert health_checks == [("http://127.0.0.1:8765/api/health", 0.2)]
    assert opened_urls == ["http://127.0.0.1:8765/"]


def test_launch_backend_can_skip_browser_for_automation(monkeypatch):
    opened_urls = []

    class FakeProcess:
        def poll(self):
            return None

    class FakeHealthResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setenv("TRACEUSB_NO_BROWSER", "1")
    monkeypatch.setattr(traceusb_launcher.subprocess, "Popen", lambda command, cwd, env: FakeProcess())
    monkeypatch.setattr(
        traceusb_launcher.urllib.request,
        "urlopen",
        lambda url, timeout: FakeHealthResponse(),
    )
    monkeypatch.setattr(traceusb_launcher.webbrowser, "open", lambda url: opened_urls.append(url))

    process = traceusb_launcher.launch_backend(ROOT, readiness_timeout_seconds=1.0)

    assert isinstance(process, FakeProcess)
    assert opened_urls == []


def test_launch_backend_cleans_up_backend_process_when_readiness_fails(monkeypatch):
    events = []
    opened_urls = []
    readiness_error = TimeoutError("readiness failed")

    class FakeProcess:
        def terminate(self):
            events.append("terminate")

        def kill(self):
            events.append("kill")

        def wait(self, timeout=None):
            events.append(("wait", timeout))
            if len([event for event in events if isinstance(event, tuple) and event[0] == "wait"]) == 1:
                raise traceusb_launcher.subprocess.TimeoutExpired("uvicorn", timeout)
            return -9

    def fake_popen(command, cwd, env):
        events.append("popen")
        return FakeProcess()

    def fake_wait_for_backend_ready(process, **kwargs):
        raise readiness_error

    monkeypatch.setattr(traceusb_launcher.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(traceusb_launcher, "wait_for_backend_ready", fake_wait_for_backend_ready)
    monkeypatch.setattr(traceusb_launcher.webbrowser, "open", lambda url: opened_urls.append(url))

    with pytest.raises(TimeoutError) as exc_info:
        traceusb_launcher.launch_backend(ROOT, readiness_timeout_seconds=1.0)

    assert exc_info.value is readiness_error
    assert events == [
        "popen",
        "terminate",
        ("wait", 5.0),
        "kill",
        ("wait", 5.0),
    ]
    assert opened_urls == []


def test_launch_backend_cleans_up_backend_process_when_browser_open_fails(monkeypatch):
    events = []
    browser_error = RuntimeError("browser open failed")

    class FakeSupervisor:
        def close(self):
            events.append("supervisor.close")

    class FakeProcess:
        def wait(self, timeout=None):
            events.append(("wait", timeout))
            return 1

    monkeypatch.setattr(
        traceusb_launcher.subprocess,
        "Popen",
        lambda command, cwd, env: FakeProcess(),
    )
    monkeypatch.setattr(
        traceusb_launcher,
        "_create_backend_process_tree_supervisor",
        lambda process: FakeSupervisor(),
    )
    monkeypatch.setattr(
        traceusb_launcher,
        "wait_for_backend_ready",
        lambda process, **kwargs: None,
    )
    monkeypatch.setattr(
        traceusb_launcher.webbrowser,
        "open",
        lambda url: (_ for _ in ()).throw(browser_error),
    )

    with pytest.raises(RuntimeError) as exc_info:
        traceusb_launcher.launch_backend(ROOT, readiness_timeout_seconds=1.0)

    assert exc_info.value is browser_error
    assert events == ["supervisor.close", ("wait", 5.0)]


def test_terminate_backend_process_closes_attached_process_tree_supervisor(monkeypatch):
    events = []

    class FakeSupervisor:
        def close(self):
            events.append("supervisor.close")

    class FakeProcess:
        def poll(self):
            return None

        def wait(self, timeout=None):
            events.append(("wait", timeout))
            return 1

        def terminate(self):
            events.append("terminate")

        def kill(self):
            events.append("kill")

    process = FakeProcess()
    monkeypatch.setattr(process, "_traceusb_process_tree_supervisor", FakeSupervisor(), raising=False)

    traceusb_launcher.terminate_backend_process(process)

    assert events == ["supervisor.close", ("wait", 5.0)]


def test_launch_backend_missing_backend_dir_raises_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="TRACEUSB_HOME.*backend"):
        traceusb_launcher.launch_backend(tmp_path)


def test_main_prints_non_admin_hint_and_waits_without_blocking(monkeypatch, capsys):
    waits = []
    opened_urls = []

    class FakeProcess:
        def poll(self):
            return None

        def wait(self):
            waits.append("waited")
            return 0

    monkeypatch.setattr(traceusb_launcher, "is_admin", lambda: False)
    monkeypatch.setattr(traceusb_launcher.subprocess, "Popen", lambda command, cwd, env: FakeProcess())
    monkeypatch.setattr(
        traceusb_launcher,
        "wait_for_backend_ready",
        lambda process, **kwargs: None,
    )
    monkeypatch.setattr(traceusb_launcher.webbrowser, "open", lambda url: opened_urls.append(url))

    exit_code = traceusb_launcher.main(anchor=ROOT / "launcher" / "traceusb_launcher.py")

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "普通权限" in captured.out
    assert "不阻断" in captured.out
    assert waits == ["waited"]
    assert opened_urls == ["http://127.0.0.1:8765/"]


def test_build_portable_supports_required_embedded_runtime_guardrail():
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")

    assert "[switch]$RequireEmbeddedRuntime" in script
    assert "Assert-EmbeddedRuntime" in script
    assert "TRACEUSB_RUNTIME_INFO.json" in script
    assert "runtime_kind" in script
    assert "embedded" in script
    assert "RequireEmbeddedRuntime requires -RuntimePythonSource" in script


def test_build_portable_readme_distinguishes_embedded_from_venv_runtime():
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")

    assert "embedded runtime release-hardening package" in script
    assert "development venv smoke package" in script
    assert "-RequireEmbeddedRuntime" in script


def test_prepare_embedded_runtime_script_documents_zip_and_runtime_info_contract():
    script = (ROOT / "scripts" / "prepare_embedded_runtime.ps1").read_text(encoding="utf-8")

    assert "$EmbeddedZipPath" in script
    assert "$OutputDir" in script
    assert "$Wheelhouse" in script
    assert "python*._pth" in script
    assert "import site" in script
    assert "TRACEUSB_RUNTIME_INFO.json" in script
    assert "runtime_kind" in script
    assert "embedded" in script
    assert "fastapi" in script
    assert "pandas" in script
    assert "--only-binary=:all:" in script


def test_prepare_embedded_runtime_writes_pth_without_utf8_bom():
    script = (ROOT / "scripts" / "prepare_embedded_runtime.ps1").read_text(encoding="utf-8")

    assert "UTF8Encoding($false)" in script
    assert "WriteAllLines($pthPath" in script
    assert "WriteAllText($runtimeInfoPath" in script
    assert "Set-Content -LiteralPath $pthPath" not in script
    assert "Set-Content -LiteralPath $runtimeInfoPath" not in script


def test_prepare_embedded_runtime_installs_target_abi_wheels():
    script = (ROOT / "scripts" / "prepare_embedded_runtime.ps1").read_text(encoding="utf-8")

    assert "Get-EmbeddedPythonTarget" in script
    assert "--platform" in script
    assert "--implementation" in script
    assert "--python-version" in script
    assert "--abi" in script
    assert 'abi = "cp$major$minor"' in script


def test_smoke_relocation_script_documents_subst_and_fallback():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert "$SourceHome" in script
    assert "$WorkRoot" in script
    assert "$PreferredDriveLetter" in script
    assert "$KeepRelocatedCopy" in script
    assert "subst" in script
    assert "relocation_mode=subst" in script
    assert "relocation_mode=directory" in script
    assert "--require-embedded-runtime" in script
    assert "--keep-case" in script
    assert "smoke_portable.py" in script


def test_smoke_relocation_script_uses_short_default_workroot_for_case_archive_restore():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert '[string]$WorkRoot = "build\\rs"' in script
    assert '"build\\relocation-smoke"' not in script


def test_smoke_relocation_script_checks_source_path_residue():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert "relocation_source_path_residue_found" in script
    assert "Find-SourcePathResidue" in script
    assert "relocation_command_abs_paths_under_relocated_home" in script
    assert "relocation_command_rel_paths_under_cases" in script
    assert "relocation_cleanup_completed" in script


def test_smoke_relocation_script_removes_python_cache_before_manifest_smoke():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert "Remove-GeneratedPythonCache" in script
    assert "__pycache__" in script
    assert "*.pyc" in script
    assert "Remove-FileSafely" in script


def test_smoke_relocation_script_does_not_shadow_powershell_home_variable():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert "param([string]$Home)" not in script
    assert "$PackageHome" in script


def test_smoke_relocation_script_invokes_smoke_with_native_stderr_tolerance():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert "Invoke-SmokePortable" in script
    assert '$ErrorActionPreference = "Continue"' in script
    assert "NativeCommandError" not in script


def test_smoke_relocation_residue_scanner_handles_empty_text_files():
    script = (ROOT / "scripts" / "smoke_relocation.ps1").read_text(encoding="utf-8")

    assert "$null -eq $content" in script


def test_smoke_relocation_residue_scanner_ignores_quick_triage_process_listing_sourcehome(tmp_path):
    source_home = tmp_path / "source" / "TraceUSB-portable"
    case_dir = tmp_path / "cases" / "CASE-RELOCATION"
    command_dir = case_dir / "evidence" / "commands"
    source_home.mkdir(parents=True)
    command_dir.mkdir(parents=True)
    process_listing = command_dir / "QT-20260629-120000-05-processes.stdout.txt"
    process_listing.write_text(
        f"powershell -File scripts\\smoke_relocation.ps1 -SourceHome {source_home}\n",
        encoding="utf-8",
    )

    completed = _run_source_residue_harness(tmp_path, case_dir, source_home)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "residue=False" in completed.stdout


def test_smoke_relocation_residue_scanner_keeps_generic_command_output_detection(tmp_path):
    source_home = tmp_path / "source" / "TraceUSB-portable"
    case_dir = tmp_path / "cases" / "CASE-RELOCATION"
    command_dir = case_dir / "evidence" / "commands"
    source_home.mkdir(parents=True)
    command_dir.mkdir(parents=True)
    generic_output = command_dir / "CMD-20260629-120000.stdout.txt"
    generic_output.write_text(
        f"unexpected artifact path leak: {source_home}\n",
        encoding="utf-8",
    )

    completed = _run_source_residue_harness(tmp_path, case_dir, source_home)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "residue=True" in completed.stdout


def test_package_release_script_documents_archive_manifest_and_extract_smoke():
    script = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert "$SourceHome" in script
    assert "$OutputRoot" in script
    assert "$WorkRoot" in script
    assert "$ReleaseName" in script
    assert "$CheckpointPath" in script
    assert "Compress-Archive" in script
    assert "release_manifest.json" in script
    assert "release_manifest.md" in script
    assert ".zip.sha256" in script
    assert "smoke_relocation.ps1" in script
    assert "release_package_status=pass" in script
    assert "release_extract_smoke_status=pass" in script
    assert "release_archive_excludes_dist_releases" in script


def test_package_release_script_uses_short_default_workroot_for_extract_smoke():
    script = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert '[string]$WorkRoot = "build\\rs"' in script
    assert '$workLeaf = "w-$((Get-TextSha256 -TextValue $ReleaseName).Substring(0, 12))"' in script
    assert '$extractRoot = Join-Path $workDir "e"' in script
    assert '$actualExtractedHome = Join-Path $workDir "x"' in script
    assert "Move-Item -LiteralPath $expandedExtractedHome" in script
    assert "Windows session-path budget" in script
    assert '$relocationWork = Join-Path $workRootFull "r"' in script
    assert '$relocationWork = Join-Path $workDir "r"' not in script
    assert '"build\\release-smoke"' not in script


def test_package_release_script_cleans_python_cache_in_staging():
    script = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert "Remove-GeneratedPythonCache" in script
    assert "__pycache__" in script
    assert "*.pyc" in script
    assert "*.pyo" in script
    assert "staging" in script


def test_package_release_script_uses_staging_without_mutating_source():
    script = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert 'Join-Path $stagingRoot "TraceUSB-portable"' in script
    assert "Copy-Item" in script
    assert "Remove-GeneratedPythonCache -PackageHome $stagingHome" in script
    assert "Remove-GeneratedPythonCache -PackageHome $sourceFull" not in script


def test_package_release_script_parses_before_source_validation():
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "package_release.ps1"),
            "-SourceHome",
            "missing-package-release-source",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    combined = completed.stdout + completed.stderr
    assert completed.returncode != 0
    assert "Source portable home not found" in combined
    assert "ParserError" not in combined


def test_package_release_script_normalizes_zip_entry_separators():
    script = (ROOT / "scripts" / "package_release.ps1").read_text(encoding="utf-8")

    assert "Normalize-ZipEntryName" in script
    assert ".Replace(\"\\\", \"/\")" in script


def test_verify_release_on_media_script_contract():
    script = (ROOT / "scripts" / "verify_release_on_media.ps1").read_text(encoding="utf-8")

    assert "$ReleaseDir" in script
    assert "$ReleaseManifestPath" in script
    assert "$ArchivePath" in script
    assert "$ExtractRoot" in script
    assert "$PackageHome" in script
    assert "$OutputPath" in script
    assert "[switch]$Extract" in script
    assert "[switch]$SkipBackendLaunch" in script
    assert "release_manifest.json" in script
    assert ".zip.sha256" in script
    assert "TRACEUSB_RUNTIME_INFO.json" in script
    assert "verify_package_manifest.py" in script
    assert "/api/health" in script
    assert "/api/settings" in script
    assert "media_verify_status=pass" in script
    assert "media_archive_sha256_matches_manifest=True" in script
    assert "Test-ReleaseFinalProvenance" in script
    assert "release_final_provenance.json" in script
    assert "media_final_provenance_status" in script
    assert "media_final_provenance_archive_sha256_matches" in script
    assert "media_final_provenance_final_conclusion" in script
    assert "media_package_manifest_verified=True" in script
    assert "media_settings_home_matches=True" in script
    assert "media_cleanup_completed" in script


def test_verify_release_on_media_final_provenance_passes_with_valid_sidecar(tmp_path):
    release_dir, manifest_path, archive_sha256 = _write_release_manifest_with_archive(tmp_path)
    _write_release_final_provenance(release_dir, manifest_path, archive_sha256)

    completed = _run_release_final_provenance_harness(
        tmp_path,
        release_dir,
        manifest_path,
        archive_sha256,
    )

    assert completed.returncode == 0, completed.stderr
    assert "present=True" in completed.stdout
    assert "status=pass" in completed.stdout
    assert "schema_valid=True" in completed.stdout
    assert "release_name_matches=True" in completed.stdout
    assert "manifest_sha256_matches=True" in completed.stdout
    assert "archive_sha256_matches=True" in completed.stdout
    assert "final_conclusion=release_candidate" in completed.stdout
    assert "supersedes=True" in completed.stdout
    assert "markdown_present=True" in completed.stdout


def test_verify_release_on_media_final_provenance_missing_is_unknown_for_old_release(tmp_path):
    release_dir, manifest_path, archive_sha256 = _write_release_manifest_with_archive(tmp_path)

    completed = _run_release_final_provenance_harness(
        tmp_path,
        release_dir,
        manifest_path,
        archive_sha256,
    )

    assert completed.returncode == 0, completed.stderr
    assert "present=False" in completed.stdout
    assert "status=unknown" in completed.stdout
    assert "schema_valid=skipped" in completed.stdout
    assert "archive_sha256_matches=skipped" in completed.stdout


def test_verify_release_on_media_final_provenance_fails_on_archive_hash_mismatch(tmp_path):
    release_dir, manifest_path, archive_sha256 = _write_release_manifest_with_archive(tmp_path)
    _write_release_final_provenance(release_dir, manifest_path, "0" * 64)

    completed = _run_release_final_provenance_harness(
        tmp_path,
        release_dir,
        manifest_path,
        archive_sha256,
    )

    assert completed.returncode != 0
    assert "archive_sha256_matches" in (completed.stdout + completed.stderr)


def test_verify_release_on_media_final_provenance_fails_on_non_release_candidate(tmp_path):
    release_dir, manifest_path, archive_sha256 = _write_release_manifest_with_archive(tmp_path)
    _write_release_final_provenance(
        release_dir,
        manifest_path,
        archive_sha256,
        final_checkpoint_conclusion="incomplete_evidence",
    )

    completed = _run_release_final_provenance_harness(
        tmp_path,
        release_dir,
        manifest_path,
        archive_sha256,
    )

    assert completed.returncode != 0
    assert "final_checkpoint_conclusion" in (completed.stdout + completed.stderr)


def test_verify_release_on_media_script_avoids_fixed_drive_assumptions():
    script = (ROOT / "scripts" / "verify_release_on_media.ps1").read_text(encoding="utf-8")

    assert "Resolve-RepoPath" in script
    assert "Resolve-FullPath" in script
    assert "Assert-PathUnder" in script
    assert "D:\\\\" not in script
    assert "E:\\\\" not in script
    assert "TraceUSB-P0-20260629T104235Z" not in script


def test_verify_release_on_media_script_uses_native_capture_without_native_command_error():
    script = (ROOT / "scripts" / "verify_release_on_media.ps1").read_text(encoding="utf-8")

    assert "Invoke-NativeCapture" in script
    assert '$ErrorActionPreference = "Continue"' in script
    assert "NativeCommandError" not in script


def test_build_portable_copies_builtin_mapping_templates():
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")

    assert 'Join-Path $repoRoot "templates"' in script
    assert 'Join-Path $outputRoot "templates"' in script
    assert "Copy-CleanDirectory" in script


def test_smoke_portable_checks_builtin_mapping_templates():
    script = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    assert "/api/imports/mapping/builtin-templates" in script
    assert "builtin_mapping_template_status" in script
    assert "builtin_mapping_template_count" in script
    assert "builtin_mapping_template_has_firewall_generic" in script
    assert "builtin_mapping_template_labeled_generic" in script
    assert "builtin_mapping_template_verified_vendor_false" in script
    assert "builtin_mapping_template_prefill_preview_status" in script


def test_smoke_portable_checks_browser_upload_import():
    script = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    assert "/api/imports/upload" in script
    assert "upload_import_status" in script
    assert "upload_evidence_id_present" in script
    assert "upload_sha256_len" in script
    assert "upload_stored_rel_under_cases" in script
    assert "upload_source_rel_under_imports" in script
    assert "upload_ioc_summary_present" in script
    assert "upload_raw_preview_present" in script
    assert "upload_audit_present" in script


def test_smoke_portable_checks_zip_bundle_import():
    script = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    assert "/api/imports/upload-bundle" in script
    assert "bundle_import_status" in script
    assert "bundle_imported_count" in script
    assert "bundle_skipped_count" in script
    assert "bundle_manifest_exists" in script
    assert "bundle_evidence_ids_present" in script
    assert "bundle_audit_present" in script
    assert "bundle_no_graph_task_side_effect" in script


def test_smoke_portable_uses_stable_small_evtx_fixture():
    script = (ROOT / "scripts" / "smoke_portable.py").read_text(encoding="utf-8")

    assert "Windows Error Reporting" in script
    assert '"max_events": 10' in script


def test_operator_release_handoff_guide_documents_media_verification_boundaries():
    guide = (ROOT / "docs" / "operator" / "TRACEUSB_RELEASE_HANDOFF.md").read_text(encoding="utf-8")

    assert "verify_release_on_media.ps1" in guide
    assert "SHA256" in guide
    assert "release_manifest.json" in guide
    assert "TraceUSB.exe" in guide
    assert "Windows SmartScreen" in guide
    assert "127.0.0.1:8765" in guide
    assert "不假设盘符" in guide
    assert "不是 code signing" in guide
    assert "真实 SSD" in guide
    assert "MiniMax_API_KEY" in guide
    assert "local.env.example" in guide
