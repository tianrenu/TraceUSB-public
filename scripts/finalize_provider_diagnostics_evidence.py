"""Finalize bounded evidence for the provider-diagnostics Gate.

This helper deliberately reads command transcripts as bytes first.  Windows
PowerShell 5.1 commonly writes ``Tee-Object`` output as UTF-16LE, while the
application JSON artifacts are UTF-8.  Treating every transcript as UTF-8 can
therefore abort evidence finalization after the actual smoke has completed.

Only sanitized, bounded summaries are written to the evidence index.  Raw
transcripts and verifier output are not copied into the index because they may
contain absolute package paths or command diagnostics.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import socket
from pathlib import Path
from typing import Any


class EvidenceFinalizeError(RuntimeError):
    """Raised when a required bounded evidence input is missing or invalid."""


def _decode_bytes(data: bytes) -> str:
    """Decode UTF-8/UTF-16 PowerShell output without lossy replacement."""

    if data.startswith(b"\xff\xfe"):
        return data.decode("utf-16")
    if data.startswith(b"\xfe\xff"):
        return data.decode("utf-16")
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig")
    # A BOM-less UTF-16 transcript is still identifiable by NUL bytes in the
    # ASCII portion.  Check this before UTF-8: UTF-8 can legally decode those
    # bytes and would otherwise produce a misleading string with embedded NULs.
    if b"\x00" in data[:512]:
        for encoding in ("utf-16-le", "utf-16-be"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        for encoding in ("cp936", "cp1252"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
    raise EvidenceFinalizeError("transcript_encoding_invalid")


def _read_text(path: Path) -> str:
    if not path.is_file():
        raise EvidenceFinalizeError(f"missing_input:{path.name}")
    return _decode_bytes(path.read_bytes())


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(_read_text(path))
    except (json.JSONDecodeError, TypeError) as exc:
        raise EvidenceFinalizeError(f"json_invalid:{path.name}") from exc
    if not isinstance(value, dict):
        raise EvidenceFinalizeError(f"json_object_required:{path.name}")
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_kv_transcript(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in _read_text(path).splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _bool_value(value: str | None) -> bool | None:
    if value is None:
        return None
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    return None


def _int_value(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        result = int(value)
    except ValueError:
        return None
    return result if result >= 0 else None


def _component_summary(verifier: dict[str, Any]) -> dict[str, Any]:
    bool_fields = (
        "agent_runtime_sidecar_present",
        "agent_runtime_component_manifest_valid",
        "agent_runtime_source_commit_matches",
        "agent_runtime_license_bundle_present",
        "forbidden_runtime_state_absent",
        "package_secret_values_absent",
        "package_auth_json_absent",
        "binary_sha256_matches",
        "component_files_exact",
        "agent_files_exact",
        "version_directories_exact",
        "runtime_config_sha256_matches",
        "source_provenance_matches",
        "driver_provenance_matches",
        "release_artifacts_lock_valid",
    )
    values = {field: verifier.get(field) is True for field in bool_fields}
    values["component_status"] = verifier.get("status")
    values["source_commit_present"] = bool(
        isinstance(verifier.get("source_commit"), str)
        and re.fullmatch(r"[0-9a-fA-F]{40}", verifier["source_commit"])
    )
    passed = verifier.get("status") == "pass" and all(values[field] for field in bool_fields)
    return {
        "schema_version": "traceusb.agent_runtime_component_summary.v1",
        "status": "pass" if passed else "fail",
        **values,
    }


def _manifest_summary(path: Path) -> dict[str, Any]:
    values = _parse_kv_transcript(path)
    verified = _bool_value(values.get("manifest_verified"))
    file_count = _int_value(values.get("manifest_file_count"))
    missing_count = _int_value(values.get("manifest_missing_count"))
    mismatch_count = _int_value(values.get("manifest_mismatch_count"))
    unexpected_count = _int_value(values.get("manifest_unexpected_count"))
    passed = (
        verified is True
        and file_count is not None
        and missing_count == 0
        and mismatch_count == 0
        and unexpected_count == 0
    )
    return {
        "schema_version": "traceusb.package_manifest_summary.v1",
        "status": "pass" if passed else "fail",
        "verified": passed,
        "file_count": file_count,
        "missing_count": missing_count,
        "mismatch_count": mismatch_count,
        "unexpected_count": unexpected_count,
    }


def _health_summary(path: Path) -> dict[str, Any]:
    health = _read_json(path)
    required = {
        "active_run_count",
        "case_count",
        "owned_run_count",
        "runtime_run_count",
        "switch_safe",
        "side_effects",
    }
    if not required.issubset(health):
        raise EvidenceFinalizeError("health_schema_incomplete")
    side_effects = health.get("side_effects")
    if not isinstance(side_effects, dict):
        raise EvidenceFinalizeError("health_side_effects_invalid")
    if not all(type(value) is bool for value in side_effects.values()):
        raise EvidenceFinalizeError("health_side_effects_invalid")
    side_effects_clean = all(value is False for value in side_effects.values())
    safe = (
        health.get("switch_safe") is True
        and health.get("active_run_count") == 0
        and health.get("case_count") == 0
        and health.get("owned_run_count") == 0
        and health.get("runtime_run_count") == 0
        and side_effects_clean
    )
    # Retain only the existing bounded health contract; never copy paths or
    # free-form diagnostics from a transcript into the evidence index.
    result = {
        "schema_version": "traceusb.runtime_health.v1",
        "status": "pass" if safe else "fail",
        "switch_safe": health.get("switch_safe") is True,
        "active_run_count": health.get("active_run_count"),
        "case_count": health.get("case_count"),
        "owned_run_count": health.get("owned_run_count"),
        "runtime_run_count": health.get("runtime_run_count"),
        "side_effects": {str(key): value for key, value in side_effects.items()},
    }
    if not all(isinstance(value, int) and value >= 0 for key, value in result.items() if key.endswith("_count")):
        raise EvidenceFinalizeError("health_count_invalid")
    return result


def _port_closed(port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.15)
    try:
        return sock.connect_ex(("127.0.0.1", port)) != 0
    finally:
        sock.close()


def _hygiene_summary(package: Path, health: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    cases_root = package / "cases"
    case_entries = []
    if cases_root.is_dir():
        case_entries = sorted(
            item.name
            for item in cases_root.iterdir()
            if item.name not in {".gitkeep", ".keep"}
        )
    pycache_count = sum(1 for item in package.rglob("__pycache__") if item.is_dir())
    runtime_settings_present = any(
        item.is_file() for item in package.rglob("runtime_settings.json")
    )
    listener_ports = [port for port in (8765, 8766) if not _port_closed(port)]
    case_clean = not case_entries
    pycache_clean = pycache_count == 0
    listeners_clean = not listener_ports
    settings_clean = not runtime_settings_present
    passed = (
        manifest.get("verified") is True
        and health.get("status") == "pass"
        and case_clean
        and pycache_clean
        and listeners_clean
        and settings_clean
    )
    return {
        "schema_version": "traceusb.findings_first_provider_diagnostics_hygiene.v1",
        "execution_state": "clean_package" if passed else "not_clean",
        "case_entries": case_entries,
        "pycache_count": pycache_count,
        "listener_ports": listener_ports,
        "runtime_settings_present": runtime_settings_present,
        "case_clean": case_clean,
        "pycache_clean": pycache_clean,
        "listeners_clean": listeners_clean,
        "runtime_settings_clean": settings_clean,
        "manifest_postcondition": "pass" if manifest.get("verified") is True else "fail",
    }


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _validate_provider_free_inputs(directory: Path) -> dict[str, Any]:
    """Validate every provider-free prerequisite before allowing a pass index.

    The finalizer is itself a Gate boundary.  It must not turn a missing or
    tampered input into a hard-coded ``provider_called=false``/``status=pass``.
    """

    failures: list[str] = []
    diagnostics_paths = [directory / "source-diagnostics.json", directory / "packaged-diagnostics.json"]
    oracle_paths = [directory / "source-oracle.json", directory / "packaged-oracle.json"]
    preflight_path = directory / "one-shot-preflight.json"
    try:
        diagnostics = [_read_json(path) for path in diagnostics_paths]
        oracles = [_read_json(path) for path in oracle_paths]
        preflight = _read_json(preflight_path)
    except EvidenceFinalizeError as exc:
        return {
            "schema_version": "traceusb.provider_diagnostics_gate_input_summary.v1",
            "status": "fail",
            "provider_called": None,
            "failure_reasons": [str(exc)],
        }

    for label, payload in zip(("source", "packaged"), diagnostics):
        required = {
            "schema_version": "traceusb.minimax_gateway_diagnostics_probe.v1",
            "status": "pass",
            "synthetic_input_only": True,
            "external_provider_called": False,
            "secret_scan_passed": True,
            "raw_provider_content_persisted": False,
            "observer_parity": True,
            "observer_primitive_boundary": True,
            "overflow_boundary": True,
            "production_policy_is_reject": True,
            "registry_exact": True,
            "registry_tool_count": 42,
        }
        for key, expected in required.items():
            if payload.get(key) != expected:
                failures.append(f"{label}_diagnostics:{key}")
    diagnostics_equal = _canonical_json(diagnostics[0]) == _canonical_json(diagnostics[1])
    if not diagnostics_equal:
        failures.append("diagnostics_payload_mismatch")

    for label, payload in zip(("source", "packaged"), oracles):
        required = {
            "schema_version": "traceusb.findings_first_replay_oracle.v1",
            "status": "pass",
            "synthetic_input_only": True,
            "provider_called": False,
            "secret_scan_passed": True,
            "raw_provider_content_persisted": False,
            "production_policy": "REJECT",
            "registry_tool_count": 42,
        }
        for key, expected in required.items():
            if payload.get(key) != expected:
                failures.append(f"{label}_oracle:{key}")
    oracle_equal = _canonical_json(oracles[0]) == _canonical_json(oracles[1])
    if not oracle_equal:
        failures.append("oracle_payload_mismatch")

    preflight_required = {
        "schema_version": "traceusb.live_minimax_agent_quality.v1",
        "status": "not_run",
        "synthetic_input_only": True,
        "provider_called": False,
        "semantic_evaluator_entered": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "case_cleanup": True,
    }
    for key, expected in preflight_required.items():
        if preflight.get(key) != expected:
            failures.append(f"preflight:{key}")

    provider_flags = [
        diagnostics[0].get("external_provider_called"),
        diagnostics[1].get("external_provider_called"),
        oracles[0].get("provider_called"),
        oracles[1].get("provider_called"),
        preflight.get("provider_called"),
    ]
    provider_called: bool | None
    if all(type(value) is bool for value in provider_flags):
        provider_called = any(provider_flags)
    else:
        provider_called = None
    return {
        "schema_version": "traceusb.provider_diagnostics_gate_input_summary.v1",
        "status": "pass" if not failures else "fail",
        "provider_called": provider_called,
        "diagnostics_source_status": diagnostics[0].get("status"),
        "diagnostics_packaged_status": diagnostics[1].get("status"),
        "diagnostics_payload_equal": diagnostics_equal,
        "oracle_source_status": oracles[0].get("status"),
        "oracle_packaged_status": oracles[1].get("status"),
        "oracle_payload_equal": oracle_equal,
        "preflight_status": preflight.get("status"),
        "preflight_provider_called": preflight.get("provider_called"),
        "failure_reasons": failures,
    }


_FORBIDDEN_KEY_NAMES = {
    "prompt",
    "prompt_text",
    "arguments",
    "tool_arguments",
    "provider_payload",
    "sse",
    "sse_payload",
    "stderr",
    "stderr_text",
    "raw_exception",
    "raw_error",
}
_SECRET_MARKERS = {"minimax_api_key", "dashscope_api_key", "api_key"}
_PATH_PATTERNS = (
    re.compile(r"(?i)(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/]|[A-Za-z]:[^\\/\s])"),
    re.compile(r"(?:\\\\[^\\/\s]+[\\/]|//[^/\s]+/|\\\\\?\\|//\?/|\\\\\.\\)"),
    re.compile(r"(?<![A-Za-z0-9_.-])/(?:[A-Za-z0-9_.~-]|/)*"),
)


def _iter_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from _iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)


def _scan_artifacts(directory: Path, names: list[str]) -> dict[str, Any]:
    failures: list[str] = []
    checked: list[str] = []
    for name in names:
        path = directory / name
        if not path.is_file():
            failures.append(f"missing:{name}")
            continue
        try:
            payload = _read_json(path)
        except EvidenceFinalizeError as exc:
            failures.append(str(exc))
            continue
        checked.append(name)
        for value in _iter_strings(payload):
            lowered = value.lower()
            if lowered in _FORBIDDEN_KEY_NAMES or any(marker in lowered for marker in _SECRET_MARKERS):
                failures.append(f"forbidden_marker:{name}")
                break
            if any(pattern.search(value) for pattern in _PATH_PATTERNS):
                failures.append(f"absolute_path:{name}")
                break
    return {
        "schema_version": "traceusb.provider_diagnostics_artifact_scan.v1",
        "status": "pass" if not failures else "fail",
        "secret_scan_passed": not failures,
        "checked_artifacts": checked,
        "failure_reasons": failures,
    }


def _index_items(directory: Path, names: list[str]) -> list[dict[str, Any]]:
    items = []
    for name in sorted(names):
        path = directory / name
        if path.is_file():
            items.append({"name": name, "bytes": path.stat().st_size, "sha256": _sha256(path)})
    return items


def finalize(args: argparse.Namespace) -> dict[str, Any]:
    directory = args.evidence_dir
    directory.mkdir(parents=True, exist_ok=True)
    component = _component_summary(_read_json(args.component_verifier))
    manifest = _manifest_summary(args.manifest_transcript)
    health = _health_summary(args.health_transcript)
    hygiene = _hygiene_summary(args.package_dir, health, manifest)
    runner_hash = {
        "schema_version": "traceusb.provider_diagnostics_runner_hash.v1",
        "source_sha256": _sha256(args.source_runner),
        "packaged_sha256": _sha256(args.packaged_runner),
    }
    runner_hash["byte_identical"] = runner_hash["source_sha256"] == runner_hash["packaged_sha256"]

    _write_json(directory / "component-summary.json", component)
    _write_json(directory / "manifest-summary.json", manifest)
    _write_json(directory / "health-final.json", health)
    _write_json(directory / "post-smoke-hygiene.json", hygiene)
    _write_json(directory / "runner-hash.json", runner_hash)
    gate_inputs = _validate_provider_free_inputs(directory)
    _write_json(directory / "gate-input-summary.json", gate_inputs)

    safe_names = [
        "component-summary.json",
        "manifest-summary.json",
        "health-final.json",
        "post-smoke-hygiene.json",
        "runner-hash.json",
        "gate-input-summary.json",
        "source-diagnostics.json",
        "packaged-diagnostics.json",
        "source-oracle.json",
        "packaged-oracle.json",
        "one-shot-preflight.json",
    ]
    scan = _scan_artifacts(directory, safe_names)
    _write_json(directory / "artifact-scan.json", scan)
    index_names = safe_names + ["artifact-scan.json"]
    index = {
        "schema_version": "traceusb.findings_first_provider_diagnostics_evidence_index.v1",
        "execution_scope": "source/package synthetic provider diagnostics",
        "provider_called": False,
        "secret_scan_passed": scan["secret_scan_passed"],
        "status": "pass"
        if (
            gate_inputs["status"] == "pass"
            and
            component["status"] == "pass"
            and manifest["status"] == "pass"
            and health["status"] == "pass"
            and hygiene["execution_state"] == "clean_package"
            and runner_hash["byte_identical"]
            and scan["status"] == "pass"
        )
        else "fail",
        "gate_input_status": gate_inputs["status"],
        "items": _index_items(directory, index_names),
    }
    index["provider_called"] = gate_inputs.get("provider_called")
    _write_json(directory / "evidence-index.json", index)
    return index


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--package-dir", type=Path, required=True)
    parser.add_argument("--component-verifier", type=Path, required=True)
    parser.add_argument("--manifest-transcript", type=Path, required=True)
    parser.add_argument("--health-transcript", type=Path, required=True)
    parser.add_argument("--source-runner", type=Path, required=True)
    parser.add_argument("--packaged-runner", type=Path, required=True)
    args = parser.parse_args()
    try:
        index = finalize(args)
    except EvidenceFinalizeError as exc:
        print(f"provider_diagnostics_evidence_status=fail:{exc}")
        return 2
    print(f"provider_diagnostics_evidence_status={index['status']}")
    print(f"provider_diagnostics_evidence_items={len(index['items'])}")
    return 0 if index["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
