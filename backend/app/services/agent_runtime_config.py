from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER
from app.core.paths import RuntimePaths
from app.services.cases import safe_case_managed_path


SOURCE_LOCK_SCHEMA_VERSION = "traceusb.codex_source_lock.v1"
SOURCE_REPOSITORY = "https://github.com/openai/codex"
RUNTIME_COMPONENT_NAME = "traceusb-agent-runtime"
RUNTIME_EXECUTABLE_NAME = "traceusb-agent-runtime.exe"
RUNTIME_CONFIG_TEMPLATE = "traceusb-runtime.toml"
MCP_TOOL_TIMEOUT_SECONDS = 240
# The pinned Runtime appends a dated ``sessions/<date>/rollout-*.jsonl`` path
# below CODEX_HOME.  Keep a safety margin below ordinary Win32 MAX_PATH and use
# a compact, still Case-contained layout when a portable root is unusually deep.
_RUNTIME_STATE_PATH_BUDGET = 240
_RUNTIME_ROLLOUT_SUFFIX_RESERVE = 96

_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")
_RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,256}$")


class AgentRuntimeComponentError(RuntimeError):
    """Pinned runtime component is absent, malformed, or fails integrity."""


@dataclass(frozen=True, slots=True)
class AgentRuntimeComponent:
    commit: str
    executable: Path
    config_template: Path
    binary_sha256: str
    config_sha256: str


def resolve_agent_runtime_component(runtime: RuntimePaths) -> AgentRuntimeComponent:
    root = _canonical_managed_path(runtime, Path("runtime") / "agent")
    lock_path = _canonical_managed_path(
        runtime, Path("runtime") / "agent" / "codex-source.lock.json"
    )
    lock = _read_lock(lock_path)
    if (
        lock.get("schema_version") != SOURCE_LOCK_SCHEMA_VERSION
        or lock.get("repository") != SOURCE_REPOSITORY
        or lock.get("license") != "Apache-2.0"
        or lock.get("build_component") != RUNTIME_COMPONENT_NAME
    ):
        raise AgentRuntimeComponentError("Agent runtime source lock is invalid.")

    commit = lock.get("commit")
    if not isinstance(commit, str) or _COMMIT_PATTERN.fullmatch(commit) is None:
        raise AgentRuntimeComponentError("Agent runtime source lock commit is invalid.")
    artifacts = lock.get("release_artifacts")
    if type(artifacts) is not dict:
        raise AgentRuntimeComponentError("Agent runtime artifact lock is invalid.")
    binary_sha256 = _locked_sha256(artifacts, "runtime_binary_sha256")
    config_sha256 = _locked_sha256(artifacts, "runtime_config_sha256")

    executable = _canonical_existing_file(root / commit / RUNTIME_EXECUTABLE_NAME)
    config_template = _canonical_existing_file(root / "config" / RUNTIME_CONFIG_TEMPLATE)
    if not hmac.compare_digest(_sha256_file(executable), binary_sha256):
        raise AgentRuntimeComponentError("Agent runtime binary integrity check failed.")
    if not hmac.compare_digest(_sha256_file(config_template), config_sha256):
        raise AgentRuntimeComponentError("Agent runtime config integrity check failed.")
    return AgentRuntimeComponent(
        commit=commit,
        executable=executable,
        config_template=config_template,
        binary_sha256=binary_sha256,
        config_sha256=config_sha256,
    )


def agent_runtime_state_root(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
) -> Path:
    if _RUN_ID_PATTERN.fullmatch(run_id) is None:
        raise ValueError("run_id is invalid for an Agent runtime state path.")
    state_root = safe_case_managed_path(
        runtime,
        case_id,
        Path("ai") / "runtime" / run_id / "codex-home",
    )
    if len(str(state_root)) + _RUNTIME_ROLLOUT_SUFFIX_RESERVE <= _RUNTIME_STATE_PATH_BUDGET:
        return state_root
    # Keep the Runtime's internal session/config files under the same Case while
    # avoiding a path that the upstream process cannot open on Windows.  The
    # layout is deterministic from the Case and Run IDs, so recovery resolves the
    # same compact root without introducing a second authority or external temp
    # workspace.
    return safe_case_managed_path(runtime, case_id, Path("r") / run_id / "c")


def materialize_agent_runtime_config(
    component: AgentRuntimeComponent,
    *,
    state_root: Path,
    gateway_port: int,
    mcp_port: int,
) -> Path:
    _validate_port(gateway_port, "gateway_port")
    _validate_port(mcp_port, "mcp_port")
    if gateway_port == mcp_port:
        raise ValueError("Gateway and MCP listeners require distinct ports.")

    template = component.config_template.read_text(encoding="utf-8")
    placeholder = "{TRACEUSB_GATEWAY_PORT}"
    if template.count(placeholder) != 1:
        raise AgentRuntimeComponentError(
            "Agent runtime config template has an invalid Gateway placeholder."
        )
    forbidden_sections = (
        "[model_providers.traceusb_gateway.env_http_headers]",
        "[mcp_servers.traceusb]",
    )
    if any(section in template for section in forbidden_sections):
        raise AgentRuntimeComponentError(
            "Agent runtime config template already contains production bindings."
        )

    base = template.replace(placeholder, str(gateway_port)).rstrip()
    content = (
        base
        + "\n\n[model_providers.traceusb_gateway.env_http_headers]\n"
        + '"X-TraceUSB-Gateway-Capability" = "TRACEUSB_GATEWAY_CAPABILITY"\n'
        + '"X-TraceUSB-Runtime-Instance" = "TRACEUSB_MCP_RUNTIME_INSTANCE_ID"\n\n'
        + "[mcp_servers.traceusb]\n"
        + f'url = "http://127.0.0.1:{mcp_port}/internal/agent/mcp"\n'
        + 'bearer_token_env_var = "TRACEUSB_MCP_CAPABILITY"\n'
        + "enabled = true\n"
        + "required = true\n"
        + "supports_parallel_tool_calls = false\n"
        + "startup_timeout_sec = 10\n"
        + f"tool_timeout_sec = {MCP_TOOL_TIMEOUT_SECONDS}\n"
        + 'default_tools_approval_mode = "approve"\n'
        + "enabled_tools = ["
        + ", ".join(json.dumps(name) for name in TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
        + "]\n\n"
        + "[mcp_servers.traceusb.env_http_headers]\n"
        + '"X-TraceUSB-Runtime-Instance" = "TRACEUSB_MCP_RUNTIME_INSTANCE_ID"\n'
    )

    target_root = Path(state_root).resolve(strict=False)
    target_root.mkdir(parents=True, exist_ok=True)
    target = target_root / "config.toml"
    temporary = target_root / f".config-{uuid4().hex}.tmp"
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _read_lock(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AgentRuntimeComponentError("Agent runtime source lock is unreadable.") from exc
    if type(payload) is not dict:
        raise AgentRuntimeComponentError("Agent runtime source lock must be an object.")
    return payload


def _locked_sha256(artifacts: dict[str, Any], key: str) -> str:
    value = artifacts.get(key)
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise AgentRuntimeComponentError("Agent runtime artifact hash is invalid.")
    return value


def _canonical_managed_path(runtime: RuntimePaths, relative: Path) -> Path:
    try:
        path = runtime.abs_from_rel(relative)
    except (OSError, RuntimeError, ValueError) as exc:
        raise AgentRuntimeComponentError("Agent runtime component path is invalid.") from exc
    return path


def _canonical_existing_file(path: Path) -> Path:
    requested = Path(os.path.abspath(path))
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise AgentRuntimeComponentError("Agent runtime component file is missing.") from exc
    if resolved != requested or not resolved.is_file():
        raise AgentRuntimeComponentError(
            "Agent runtime component must be a canonical regular file."
        )
    return resolved


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_port(value: int, label: str) -> None:
    if type(value) is not int or not 1 <= value <= 65_535:
        raise ValueError(f"{label} must be a valid TCP port.")


__all__ = [
    "AgentRuntimeComponent",
    "AgentRuntimeComponentError",
    "MCP_TOOL_TIMEOUT_SECONDS",
    "agent_runtime_state_root",
    "materialize_agent_runtime_config",
    "resolve_agent_runtime_component",
]
