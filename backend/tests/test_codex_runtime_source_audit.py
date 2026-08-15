from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
LOCK_PATH = ROOT / "runtime" / "agent" / "codex-source.lock.json"
SCRIPT_PATH = ROOT / "scripts" / "audit_codex_runtime_source.ps1"
AUDIT_DOC_PATH = ROOT / "docs" / "dev" / "CODEX_RUNTIME_SOURCE_AUDIT.md"


def _read_lock(path: Path = LOCK_PATH) -> dict[str, str]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _run_git(source_dir: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(source_dir), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _create_auditable_source(source_dir: Path) -> str:
    _write(source_dir / "LICENSE", "Apache License\nVersion 2.0, January 2004\n")
    _write(
        source_dir / "codex-rs" / "app-server" / "README.md",
        """
stdio (`--stdio`, default): newline-delimited JSON (JSONL)
websocket transport is currently experimental and unsupported.
Dynamic tool calls (experimental)
`dynamicTools` are experimental APIs.
""".strip(),
    )
    _write(
        source_dir
        / "codex-rs"
        / "app-server-transport"
        / "src"
        / "transport"
        / "stdio.rs",
        "pub async fn start_stdio_connection() {}\n",
    )
    _write(
        source_dir / "codex-rs" / "model-provider-info" / "src" / "lib.rs",
        """
const CHAT_WIRE_API_REMOVED_ERROR: &str = "wire_api = chat is no longer supported";
pub enum WireApi { Responses }
""".strip(),
    )
    _write(
        source_dir / "codex-rs" / "features" / "src" / "lib.rs",
        """
FeatureSpec { id: Feature::ShellTool, key: "shell_tool", stage: Stage::Stable, default_enabled: true }
FeatureSpec { id: Feature::UnifiedExec, key: "unified_exec", stage: Stage::Stable, default_enabled: false }
""".strip(),
    )
    _write(
        source_dir / "codex-rs" / "core" / "src" / "config" / "config_tests.rs",
        """
shell_tool = false
assert!(!config.features.enabled(Feature::ShellTool));
""".strip(),
    )
    _write(
        source_dir / "codex-rs" / "rmcp-client" / "src" / "lib.rs",
        "pub struct RmcpClient;\n",
    )
    _write(
        source_dir / "codex-rs" / "core" / "src" / "mcp.rs",
        "pub struct McpConnectionManager;\n",
    )
    _write(
        source_dir / "codex-rs" / "core" / "src" / "rollout.rs",
        "pub struct RolloutRecorder;\n",
    )
    _write(
        source_dir / "codex-rs" / "core" / "src" / "state_db_bridge.rs",
        "pub fn init_state_db() {}\n",
    )
    _write(
        source_dir / "codex-rs" / "state" / "src" / "runtime" / "threads.rs",
        "impl StateRuntime { fn rollout_path() {} } // Sqlite\n",
    )

    _run_git(source_dir, "init")
    _run_git(source_dir, "config", "user.email", "traceusb-tests@example.invalid")
    _run_git(source_dir, "config", "user.name", "TraceUSB Tests")
    _run_git(source_dir, "add", ".")
    _run_git(source_dir, "commit", "-m", "fixture")
    return _run_git(source_dir, "rev-parse", "HEAD")


def _run_audit(source_dir: Path, lock_path: Path) -> subprocess.CompletedProcess[str]:
    powershell = shutil.which("powershell")
    if powershell is None:
        pytest.skip("PowerShell is required for the source-audit contract test")
    return subprocess.run(
        [
            powershell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(SCRIPT_PATH),
            "-SourceDir",
            str(source_dir),
            "-SourceLockPath",
            str(lock_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "NO_COLOR": "1"},
    )


def test_source_lock_pins_official_codex_commit():
    lock = _read_lock()

    assert lock == {
        "schema_version": "traceusb.codex_source_lock.v1",
        "repository": "https://github.com/openai/codex",
        "commit": "b24aa20107f365a1d0f06de9e0b28df5c516c7dd",
        "license": "Apache-2.0",
        "build_component": "traceusb-agent-runtime",
        "release_artifacts": {
            "runtime_binary_sha256": "a0b3088a2b6572aab208d5556daf9668a7e11d6578fd87ad58f81d6587af16b2",
            "runtime_config_sha256": "4d2756d09404b5ae29fb7a1b0331acef34721de1d3d41f3290e27f7613541e69",
            "source_patch_sha256": "6b7e6e1de419af1a7542a8382d6f14a238c4caff9b129f95632a877bb536016b",
            "driver_patch_sha256": "9817713e5208295544d35ad2c74663f0d6d9dafdf50b03da045cba292cc06496",
            "driver_binary_sha256": "229299eae53e0201f5bb92fed584c17b9d9ff8c827a073d3be19d62721b97730",
            "license_sha256": "aa5e89edcbbd01fc3fb188a527d8bdc0da5812305cab220c84348c14ea427288",
            "notice_sha256": "3c505dc54be731583470ef3584e5cb96d60df7add3e7e36294cf4dea8316a5cb",
        },
    }
    assert len(lock["commit"]) == 40
    assert all(character in "0123456789abcdef" for character in lock["commit"])


def test_source_lock_contains_no_secret_or_machine_local_path():
    serialized = LOCK_PATH.read_text(encoding="utf-8").lower()

    forbidden = ["token", "credential", "api_key", "auth.json", "appdata", "\\temp\\"]
    assert all(marker not in serialized for marker in forbidden)


def test_source_audit_artifacts_exist_and_do_not_fetch_network():
    script = SCRIPT_PATH.read_text(encoding="utf-8")

    assert AUDIT_DOC_PATH.is_file()
    assert "[Parameter(Mandatory = $true)]" in script
    assert "$SourceDir" in script
    assert "$SourceLockPath" in script
    assert "Invoke-WebRequest" not in script
    assert "git clone" not in script.lower()
    assert "MiniMax_API_KEY" not in script


def test_source_audit_emits_bounded_pass_markers_for_local_fixture(tmp_path: Path):
    source_dir = tmp_path / "codex-source"
    source_dir.mkdir()
    commit = _create_auditable_source(source_dir)
    lock_path = tmp_path / "source-lock.json"
    lock_path.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.codex_source_lock.v1",
                "repository": "https://github.com/openai/codex",
                "commit": commit,
                "license": "Apache-2.0",
                "build_component": "traceusb-agent-runtime",
            }
        ),
        encoding="utf-8",
    )

    completed = _run_audit(source_dir, lock_path)

    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    assert completed.stdout.splitlines() == [
        "codex_source_commit_matches=True",
        "codex_license_apache_2=True",
        "codex_wire_api_responses_only=True",
        "codex_stdio_jsonl_documented=True",
        "codex_websocket_experimental=True",
        "codex_dynamic_tools_experimental=True",
        "codex_mcp_client_present=True",
        "codex_shell_tool_disable_present=True",
        "codex_unified_exec_feature_present=True",
        "codex_thread_rollout_present=True",
        "codex_state_db_present=True",
        "codex_source_audit_status=pass",
    ]


def test_source_audit_fails_closed_on_commit_mismatch(tmp_path: Path):
    source_dir = tmp_path / "codex-source"
    source_dir.mkdir()
    _create_auditable_source(source_dir)
    lock_path = tmp_path / "source-lock.json"
    lock_path.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.codex_source_lock.v1",
                "repository": "https://github.com/openai/codex",
                "commit": "0" * 40,
                "license": "Apache-2.0",
                "build_component": "traceusb-agent-runtime",
            }
        ),
        encoding="utf-8",
    )

    completed = _run_audit(source_dir, lock_path)

    assert completed.returncode == 1
    assert "codex_source_commit_matches=False" in completed.stdout
    assert "codex_source_audit_status=fail" in completed.stdout
