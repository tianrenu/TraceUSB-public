from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
PINNED_COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
UPSTREAM_REPOSITORY = "https://github.com/openai/codex"
CARGO_XWIN_REPOSITORY = "https://github.com/rust-cross/cargo-xwin"
CARGO_XWIN_DRIVER = "cargo-xwin-0.23.0-traceusb"
CARGO_XWIN_SOURCE_SHA256 = (
    "93e998f8c728d3f67f67321ba446f197296d2e8e24b0971d9ff132482b6ae4a2"
)
CARGO_XWIN_LOCK_SHA256 = (
    "d56d4314178e292c6804ab7a800bd0ffbc7cc9ee235928a25ea052b4019355a4"
)
CARGO_XWIN_PATCH_FILE = (
    "runtime/agent/patches/cargo-xwin-0.23.0-clang-resource-intrinsics.patch"
)
CODEX_SOURCE_PATCH_FILE = (
    "runtime/agent/patches/codex-b24aa201-traceusb-runtime-call-id.patch"
)
CODEX_SOURCE_PATCH_APPLY_MODE = "detached-worktree"
CODEX_SOURCE_PATCH_FILES = (
    "codex-rs/core/src/mcp_tool_call.rs",
    "codex-rs/core/src/mcp_tool_call_tests.rs",
    "codex-rs/core/src/tools/parallel.rs",
)
ALLOWED_EXACT_TOOLS = frozenset({"update_plan"})
ALLOWED_TOOL_PREFIXES: tuple[str, ...] = ()
DISABLED_TOOL_PROBE_NAMES = (
    "shell",
    "exec_command",
    "apply_patch",
    "view_image",
    "web_search",
    "request_user_input",
    "skills",
)
DISABLED_TOOL_PROBE_CALL_ID_PREFIX = "traceusb-disabled-tool-probe"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def evaluate_tool_manifest(tool_names: list[str]) -> dict[str, Any]:
    normalized = sorted({name for name in tool_names if isinstance(name, str) and name})
    unexpected = sorted(
        name
        for name in normalized
        if name not in ALLOWED_EXACT_TOOLS
        and not any(name.startswith(prefix) for prefix in ALLOWED_TOOL_PREFIXES)
    )
    return {
        "status": "pass" if not unexpected else "fail",
        "tool_names": normalized,
        "unexpected_tools": unexpected,
    }


def build_component_probe_manifest(
    runtime_path: Path, upstream_commit: str = PINNED_COMMIT
) -> dict[str, Any]:
    patch_path = REPO_ROOT / CARGO_XWIN_PATCH_FILE
    source_patch_path = REPO_ROOT / CODEX_SOURCE_PATCH_FILE
    return {
        "schema_version": "traceusb.agent_runtime_component.v1",
        "component_name": "traceusb-agent-runtime",
        "upstream": {
            "repository": UPSTREAM_REPOSITORY,
            "commit": upstream_commit,
            "license": "Apache-2.0",
        },
        "build": {
            "profile": "probe",
            "target": "test-double",
            "driver": CARGO_XWIN_DRIVER,
            "driver_source_repository": CARGO_XWIN_REPOSITORY,
            "driver_source_version": "0.23.0",
            "driver_source_license": "MIT",
            "driver_source_sha256": CARGO_XWIN_SOURCE_SHA256,
            "driver_lock_sha256": CARGO_XWIN_LOCK_SHA256,
            "driver_patch_file": CARGO_XWIN_PATCH_FILE,
            "driver_patch_sha256": _sha256(patch_path),
            "driver_binary_sha256": "1" * 64,
            "llvm_clang_version": "clang version 22.1.8",
            "llvm_lld_link_version": "LLD 22.1.8",
            "source_base_commit": upstream_commit,
            "source_patch_file": CODEX_SOURCE_PATCH_FILE,
            "source_patch_sha256": _sha256(source_patch_path),
            "source_patch_applied": True,
            "source_patch_apply_mode": CODEX_SOURCE_PATCH_APPLY_MODE,
            "source_patch_files": list(CODEX_SOURCE_PATCH_FILES),
            "built_at_utc": datetime.now(UTC).replace(microsecond=0).isoformat().replace(
                "+00:00", "Z"
            ),
            "source_modified": True,
        },
        "binary": {"file": runtime_path.name, "sha256": _sha256(runtime_path)},
        "license_files": ["licenses/LICENSE", "licenses/NOTICE"],
    }


def validate_component_manifest(
    component_path: Path,
    runtime_path: Path,
    expected_commit: str = PINNED_COMMIT,
) -> dict[str, Any]:
    try:
        component = json.loads(component_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"status": "fail", "error": f"component manifest unreadable: {exc}"}

    actual_hash = _sha256(runtime_path) if runtime_path.is_file() else None
    binary_sha256_matches = (
        actual_hash is not None
        and component.get("binary", {}).get("sha256") == actual_hash
        and component.get("binary", {}).get("file") == runtime_path.name
    )
    upstream_commit_matches = (
        component.get("upstream", {}).get("repository") == UPSTREAM_REPOSITORY
        and component.get("upstream", {}).get("commit") == expected_commit
    )
    schema_matches = (
        component.get("schema_version") == "traceusb.agent_runtime_component.v1"
        and component.get("component_name") == "traceusb-agent-runtime"
    )
    license_refs_present = component.get("license_files") == [
        "licenses/LICENSE",
        "licenses/NOTICE",
    ]
    build = component.get("build", {})
    sha256_pattern = re.compile(r"^[0-9a-f]{64}$")
    source_patch_path = REPO_ROOT / CODEX_SOURCE_PATCH_FILE
    source_patch_sha256_matches = (
        source_patch_path.is_file()
        and build.get("source_patch_sha256") == _sha256(source_patch_path)
    )
    source_patch_apply_mode_matches = (
        build.get("source_patch_apply_mode") == CODEX_SOURCE_PATCH_APPLY_MODE
    )
    source_patch_files_match = build.get("source_patch_files") == list(
        CODEX_SOURCE_PATCH_FILES
    )
    source_patch_provenance_valid = (
        build.get("source_modified") is True
        and build.get("source_base_commit") == expected_commit
        and build.get("source_patch_file") == CODEX_SOURCE_PATCH_FILE
        and isinstance(build.get("source_patch_sha256"), str)
        and sha256_pattern.fullmatch(build["source_patch_sha256"]) is not None
        and source_patch_sha256_matches
        and build.get("source_patch_applied") is True
        and source_patch_apply_mode_matches
        and source_patch_files_match
    )
    patch_path = REPO_ROOT / CARGO_XWIN_PATCH_FILE
    driver_patch_sha256_matches = (
        patch_path.is_file()
        and build.get("driver_patch_sha256") == _sha256(patch_path)
    )
    driver_binary_path = (
        component_path.parent
        / "build-tools"
        / "cargo-xwin-0.23.0-traceusb"
        / "target"
        / "release"
        / "cargo-xwin.exe"
    )
    driver_binary_sha256_matches = (
        build.get("driver_binary_sha256") == _sha256(driver_binary_path)
        if driver_binary_path.is_file()
        else None
    )
    toolchain_provenance_valid = (
        build.get("driver") == CARGO_XWIN_DRIVER
        and build.get("driver_source_repository") == CARGO_XWIN_REPOSITORY
        and build.get("driver_source_version") == "0.23.0"
        and build.get("driver_source_license") == "MIT"
        and build.get("driver_source_sha256") == CARGO_XWIN_SOURCE_SHA256
        and build.get("driver_lock_sha256") == CARGO_XWIN_LOCK_SHA256
        and build.get("driver_patch_file") == CARGO_XWIN_PATCH_FILE
        and isinstance(build.get("driver_patch_sha256"), str)
        and sha256_pattern.fullmatch(build["driver_patch_sha256"]) is not None
        and driver_patch_sha256_matches
        and isinstance(build.get("driver_binary_sha256"), str)
        and sha256_pattern.fullmatch(build["driver_binary_sha256"]) is not None
        and driver_binary_sha256_matches is True
        and isinstance(build.get("llvm_clang_version"), str)
        and build["llvm_clang_version"].startswith("clang version ")
        and isinstance(build.get("llvm_lld_link_version"), str)
        and build["llvm_lld_link_version"].startswith("LLD ")
    )
    passed = all(
        (
            binary_sha256_matches,
            upstream_commit_matches,
            schema_matches,
            license_refs_present,
            source_patch_provenance_valid,
            toolchain_provenance_valid,
        )
    )
    return {
        "status": "pass" if passed else "fail",
        "binary_sha256_matches": binary_sha256_matches,
        "upstream_commit_matches": upstream_commit_matches,
        "schema_matches": schema_matches,
        "license_refs_present": license_refs_present,
        "source_patch_provenance_valid": source_patch_provenance_valid,
        "source_patch_sha256_matches": source_patch_sha256_matches,
        "source_patch_apply_mode_matches": source_patch_apply_mode_matches,
        "source_patch_files_match": source_patch_files_match,
        "toolchain_provenance_valid": toolchain_provenance_valid,
        "driver_patch_sha256_matches": driver_patch_sha256_matches,
        "driver_binary_sha256_matches": driver_binary_sha256_matches,
    }


def _sse_event(event: dict[str, Any]) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, separators=(',', ':'))}\n\n"


def _completed_response(response_id: str, *, assistant_text: str | None = None) -> bytes:
    events: list[dict[str, Any]] = [
        {"type": "response.created", "response": {"id": response_id}}
    ]
    if assistant_text is not None:
        events.append(
            {
                "type": "response.output_item.done",
                "item": {
                    "type": "message",
                    "role": "assistant",
                    "id": f"message-{response_id}",
                    "content": [{"type": "output_text", "text": assistant_text}],
                },
            }
        )
    events.append(
        {
            "type": "response.completed",
            "response": {
                "id": response_id,
                "usage": {
                    "input_tokens": 0,
                    "input_tokens_details": None,
                    "output_tokens": 0,
                    "output_tokens_details": None,
                    "total_tokens": 0,
                },
            },
        }
    )
    return "".join(_sse_event(event) for event in events).encode("utf-8")


def _disabled_tool_response(response_id: str) -> bytes:
    events: list[dict[str, Any]] = [
        {"type": "response.created", "response": {"id": response_id}}
    ]
    events.extend(
        {
            "type": "response.output_item.done",
            "item": {
                "type": "function_call",
                "call_id": f"{DISABLED_TOOL_PROBE_CALL_ID_PREFIX}-{name}",
                "name": name,
                "arguments": "{}",
            },
        }
        for name in DISABLED_TOOL_PROBE_NAMES
    )
    events.append(
        {
            "type": "response.completed",
            "response": {
                "id": response_id,
                "usage": {
                    "input_tokens": 0,
                    "input_tokens_details": None,
                    "output_tokens": 0,
                    "output_tokens_details": None,
                    "total_tokens": 0,
                },
            },
        }
    )
    return "".join(_sse_event(event) for event in events).encode("utf-8")


class _CaptureState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []

    def append(self, body: dict[str, Any]) -> int:
        with self.lock:
            self.requests.append(body)
            return len(self.requests)


def _handler_factory(capture: _CaptureState):
    class Handler(BaseHTTPRequestHandler):
        server_version = "TraceUSBFakeResponses/1"

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self.send_error(400)
                return

            request_number = capture.append(body)
            if request_number == 1:
                payload = _disabled_tool_response("response-probe-1")
            else:
                payload = _completed_response(
                    f"response-probe-{request_number}", assistant_text="probe complete"
                )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    return Handler


def _extract_tool_names(requests: list[dict[str, Any]]) -> list[str]:
    names: set[str] = set()
    for request in requests:
        tools = request.get("tools")
        if not isinstance(tools, list):
            continue
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            if tool.get("type") == "namespace" and isinstance(tool.get("name"), str):
                namespace = tool["name"]
                for nested in tool.get("tools") or []:
                    if not isinstance(nested, dict):
                        continue
                    nested_name = nested.get("name")
                    if isinstance(nested_name, str) and nested_name:
                        names.add(f"{namespace}.{nested_name}")
                continue
            name = tool.get("name")
            if isinstance(name, str) and name:
                names.add(name)
                continue
            tool_type = tool.get("type")
            if isinstance(tool_type, str) and tool_type and tool_type != "function":
                names.add(tool_type)
    return sorted(names)


def _disabled_tool_rejections(requests: list[dict[str, Any]]) -> dict[str, bool]:
    call_ids = {
        f"{DISABLED_TOOL_PROBE_CALL_ID_PREFIX}-{name}": name
        for name in DISABLED_TOOL_PROBE_NAMES
    }
    rejected = {name: False for name in DISABLED_TOOL_PROBE_NAMES}
    for request in requests[1:]:
        inputs = request.get("input")
        if not isinstance(inputs, list):
            continue
        for item in inputs:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "function_call_output":
                continue
            name = call_ids.get(item.get("call_id"))
            if name is None:
                continue
            output = item.get("output")
            serialized = output if isinstance(output, str) else json.dumps(output)
            if "unsupported call" in serialized.lower():
                rejected[name] = True
    return rejected


def _sanitized_environment(codex_home: Path) -> dict[str, str]:
    allowed = {
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "PATH",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
    }
    environment = {
        key: value for key, value in os.environ.items() if key.upper() in allowed
    }
    environment["CODEX_HOME"] = str(codex_home)
    # Pinned Codex treats this documented sentinel as "no execution/filesystem
    # environment". Without a host environment, environment-backed tools such
    # as shell, apply_patch, and view_image cannot enter the model manifest.
    environment["CODEX_EXEC_SERVER_URL"] = "none"
    environment["NO_COLOR"] = "1"
    return environment


def _start_output_reader(stream: Any, output_queue: queue.Queue[str], sink: list[str]) -> threading.Thread:
    def read() -> None:
        for line in iter(stream.readline, ""):
            text = line.rstrip("\r\n")
            sink.append(text)
            output_queue.put(text)

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    return thread


def _send_json(process: subprocess.Popen[str], message: dict[str, Any]) -> None:
    assert process.stdin is not None
    process.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
    process.stdin.flush()


def _read_json_until(
    output_queue: queue.Queue[str],
    predicate: Any,
    timeout_seconds: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        remaining = max(0.05, deadline - time.monotonic())
        try:
            line = output_queue.get(timeout=min(remaining, 0.25))
        except queue.Empty:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if predicate(message):
            return message
    raise TimeoutError("timed out waiting for app-server JSONL response")


def probe_runtime(
    runtime_path: Path,
    config_template: Path,
    state_root: Path,
    environment_mode: str,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    runtime_path = runtime_path.resolve()
    config_template = config_template.resolve()
    state_root = state_root.resolve()
    state_root.mkdir(parents=True, exist_ok=True)

    capture = _CaptureState()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_factory(capture))
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    config_text = config_template.read_text(encoding="utf-8").replace(
        "{TRACEUSB_GATEWAY_PORT}", str(server.server_address[1])
    )
    (state_root / "config.toml").write_text(config_text, encoding="utf-8")

    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    output_queue: queue.Queue[str] = queue.Queue()
    process: subprocess.Popen[str] | None = None
    error: str | None = None
    initialized = False
    thread_started = False
    turn_completed = False
    try:
        process = subprocess.Popen(
            [str(runtime_path), "--listen", "stdio://", "--strict-config"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=_sanitized_environment(state_root),
            cwd=state_root,
        )
        assert process.stdout is not None and process.stderr is not None
        _start_output_reader(process.stdout, output_queue, stdout_lines)
        _start_output_reader(process.stderr, queue.Queue(), stderr_lines)

        experimental = environment_mode == "none"
        _send_json(
            process,
            {
                "method": "initialize",
                "id": 1,
                "params": {
                    "clientInfo": {
                        "name": "traceusb_runtime_probe",
                        "title": "TraceUSB Runtime Probe",
                        "version": "0.1.0",
                    },
                    "capabilities": {"experimentalApi": experimental},
                },
            },
        )
        initialize_response = _read_json_until(
            output_queue, lambda message: message.get("id") == 1, timeout_seconds
        )
        if "error" in initialize_response:
            raise RuntimeError(f"initialize failed: {initialize_response['error']}")
        initialized = True
        _send_json(process, {"method": "initialized"})

        thread_params: dict[str, Any] = {
            "model": "traceusb-runtime-probe",
            "modelProvider": "traceusb_gateway",
            "cwd": str(state_root),
            "approvalPolicy": "never",
            "sandbox": "read-only",
            "ephemeral": True,
            "baseInstructions": "Use only the tools in the supplied manifest.",
        }
        if environment_mode == "none":
            thread_params["environments"] = []
        _send_json(
            process,
            {"method": "thread/start", "id": 2, "params": thread_params},
        )
        thread_response = _read_json_until(
            output_queue, lambda message: message.get("id") == 2, timeout_seconds
        )
        if "error" in thread_response:
            raise RuntimeError(f"thread/start failed: {thread_response['error']}")
        thread_id = thread_response["result"]["thread"]["id"]
        thread_started = True

        _send_json(
            process,
            {
                "method": "turn/start",
                "id": 3,
                "params": {
                    "threadId": thread_id,
                    "input": [
                        {
                            "type": "text",
                            "text": "Run the capability probe and finish.",
                            "textElements": [],
                        }
                    ],
                },
            },
        )
        turn_response = _read_json_until(
            output_queue, lambda message: message.get("id") == 3, timeout_seconds
        )
        if "error" in turn_response:
            raise RuntimeError(f"turn/start failed: {turn_response['error']}")
        _read_json_until(
            output_queue,
            lambda message: message.get("method") == "turn/completed",
            timeout_seconds,
        )
        turn_completed = True
    except Exception as exc:  # noqa: BLE001 - fail-closed probe boundary
        error = str(exc)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)

    with capture.lock:
        requests = list(capture.requests)
    manifest = evaluate_tool_manifest(_extract_tool_names(requests))
    disabled_tool_rejections = _disabled_tool_rejections(requests)
    disabled_tools_rejected = all(disabled_tool_rejections.values())
    passed = (
        error is None
        and initialized
        and thread_started
        and turn_completed
        and bool(requests)
        and manifest["status"] == "pass"
        and disabled_tools_rejected
    )
    return {
        "status": "pass" if passed else "fail",
        "environment_mode": environment_mode,
        "experimental_api_required": environment_mode == "none",
        "initialized": initialized,
        "thread_started": thread_started,
        "turn_completed": turn_completed,
        "model_request_count": len(requests),
        "tool_manifest": manifest,
        "disabled_tool_probes": list(DISABLED_TOOL_PROBE_NAMES),
        "disabled_tool_rejections": disabled_tool_rejections,
        "disabled_tools_rejected": disabled_tools_rejected,
        "error": error,
        "stderr_tail": stderr_lines[-20:],
        "non_json_stdout_tail": [
            line for line in stdout_lines[-20:] if not line.lstrip().startswith("{")
        ],
    }


def _default_config_template() -> Path:
    return (
        Path(__file__).resolve().parents[1]
        / "runtime"
        / "agent"
        / "config"
        / "traceusb-runtime.toml"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed TraceUSB Codex-derived runtime capability probe."
    )
    parser.add_argument("--runtime-path", type=Path, required=True)
    parser.add_argument("--component-path", type=Path)
    parser.add_argument("--config-template", type=Path, default=_default_config_template())
    parser.add_argument("--state-root", type=Path)
    parser.add_argument(
        "--environment-mode", choices=("default", "none"), default="default"
    )
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument(
        "--component-only",
        action="store_true",
        help="Validate trusted build provenance without launching the runtime.",
    )
    args = parser.parse_args()

    if args.component_only:
        if args.component_path is None:
            parser.error("--component-only requires --component-path")
        component_result = validate_component_manifest(
            args.component_path, args.runtime_path
        )
        result = {
            "schema_version": "traceusb.agent_runtime_component_gate.v1",
            "component": component_result,
            "status": component_result["status"],
        }
        serialized = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output_json is not None:
            args.output_json.parent.mkdir(parents=True, exist_ok=True)
            args.output_json.write_text(serialized, encoding="utf-8")
        print(serialized)
        return 0 if result["status"] == "pass" else 1

    temporary_root: Path | None = None
    state_root = args.state_root
    if state_root is None:
        temporary_root = Path(tempfile.mkdtemp(prefix="traceusb-runtime-probe-"))
        state_root = temporary_root / "codex-home"

    try:
        result: dict[str, Any] = {
            "schema_version": "traceusb.agent_runtime_capability_probe.v1",
            "runtime": probe_runtime(
                runtime_path=args.runtime_path,
                config_template=args.config_template,
                state_root=state_root,
                environment_mode=args.environment_mode,
                timeout_seconds=args.timeout_seconds,
            ),
        }
        if args.component_path is not None:
            result["component"] = validate_component_manifest(
                args.component_path, args.runtime_path
            )
        passed = result["runtime"]["status"] == "pass" and (
            "component" not in result or result["component"]["status"] == "pass"
        )
        result["status"] = "pass" if passed else "fail"
        serialized = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output_json is not None:
            args.output_json.parent.mkdir(parents=True, exist_ok=True)
            args.output_json.write_text(serialized, encoding="utf-8")
        print(serialized)
        return 0 if passed else 1
    finally:
        if temporary_root is not None:
            shutil.rmtree(temporary_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
