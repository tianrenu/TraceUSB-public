"""Finalize the bounded evidence index for one live MiniMax quality candidate.

The provider-free finalizer owns the preflight diagnostics index.  This helper
owns the *post-live* side of the same Gate: it validates the already sanitized
quality result, summarizes health/manifest/component inputs without copying
absolute paths, scans the bounded artifacts, and writes a relative-name-only
evidence index.  It never reads or persists provider stream, prompt, arguments,
stderr, API keys, or component verifier path fields.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import socket
import sys
from pathlib import Path
from typing import Any, Iterable


BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_minimax_api_key_values  # noqa: E402


class LiveEvidenceFinalizeError(RuntimeError):
    """Raised when a post-live evidence input is missing or invalid."""


_SCHEMA = "traceusb.live_minimax_agent_quality.v1"
_INDEX_SCHEMA = "traceusb.findings_first_provider_diagnostics_live_evidence_index.v1"
_SCAN_SCHEMA = "traceusb.findings_first_provider_diagnostics_live_artifact_scan.v1"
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
_RAW_MARKERS = {
    "synthetic-provider-raw",
    "synthetic-sse-raw",
    "synthetic-prompt-raw",
    "synthetic-arguments-raw",
}
_PATH_PATTERNS = (
    re.compile(r"(?i)(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/]|[A-Za-z]:[^\\/\s])"),
    re.compile(r"(?:\\\\[^\\/\s]+[\\/]|//[^/\s]+/|\\\\\?\\|//\?/|\\\\\.\\)"),
    re.compile(r"(?<![A-Za-z0-9_.-])/(?:[A-Za-z0-9_.~-]|/)*"),
)
_LIVE_STATUSES = frozenset(
    {
        "completed_quality_pass",
        "completed_quality_fail",
        "provider_unavailable",
        "transport_failed",
    }
)
_DIAGNOSTIC_RESULT_CODES = frozenset(
    {
        "completed",
        "invalid_provider_stream",
        "provider_timeout",
        "provider_transport_error",
        "cancelled",
        "gateway_error",
        "unknown",
    }
)
_COMPONENT_BOOL_FIELDS = (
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


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise LiveEvidenceFinalizeError(f"missing_input:{path.name}")
    try:
        payload = json.loads(_read_text(path))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise LiveEvidenceFinalizeError(f"json_invalid:{path.name}") from exc
    if not isinstance(payload, dict):
        raise LiveEvidenceFinalizeError(f"json_object_required:{path.name}")
    return payload


def _read_text(path: Path) -> str:
    if not path.is_file():
        raise LiveEvidenceFinalizeError(f"missing_input:{path.name}")
    try:
        data = path.read_bytes()
        if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
            return data.decode("utf-16")
        if data.startswith(b"\xef\xbb\xbf"):
            return data.decode("utf-8-sig")
        if b"\x00" in data[:512]:
            for encoding in ("utf-16-le", "utf-16-be"):
                try:
                    return data.decode(encoding)
                except UnicodeDecodeError:
                    pass
        return data.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise LiveEvidenceFinalizeError(f"text_invalid:{path.name}") from exc


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iter_strings(value: Any) -> Iterable[str]:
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


def _scan_value_strings(values: Iterable[str], *, secret_values: tuple[str, ...] = ()) -> list[str]:
    failures: list[str] = []
    for value in values:
        lowered = value.lower()
        if any(secret and secret in value for secret in secret_values):
            failures.append("configured_secret")
            continue
        if lowered in _FORBIDDEN_KEY_NAMES or any(marker in lowered for marker in _SECRET_MARKERS):
            failures.append("forbidden_marker")
            continue
        if any(marker in lowered for marker in _RAW_MARKERS):
            failures.append("raw_marker")
            continue
        if any(pattern.search(value) for pattern in _PATH_PATTERNS):
            failures.append("absolute_path")
    return failures


def _scan_json(path: Path, *, secret_values: tuple[str, ...] = ()) -> list[str]:
    return _scan_value_strings(_iter_strings(_read_json(path)), secret_values=secret_values)


def _parse_kv(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in _read_text(path).splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            result[key.strip()] = value.strip()
    return result


def _bool(value: str | None) -> bool | None:
    if value is None:
        return None
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    return None


def _nonnegative_int(value: str | None) -> int | None:
    try:
        number = int(value or "")
    except ValueError:
        return None
    return number if number >= 0 else None


def _component_summary(payload: dict[str, Any]) -> dict[str, Any]:
    values = {field: payload.get(field) is True for field in _COMPONENT_BOOL_FIELDS}
    status = payload.get("status")
    passed = status == "pass" and all(values.values())
    return {
        "schema_version": "traceusb.agent_runtime_component_summary.v1",
        "status": "pass" if passed else "fail",
        "component_status": status,
        **values,
    }


def _manifest_summary(path: Path) -> dict[str, Any]:
    values = _parse_kv(path)
    verified = _bool(values.get("manifest_verified"))
    counts = {
        key: _nonnegative_int(values.get(key))
        for key in (
            "manifest_file_count",
            "manifest_missing_count",
            "manifest_mismatch_count",
            "manifest_unexpected_count",
        )
    }
    passed = (
        verified is True
        and counts["manifest_file_count"] is not None
        and counts["manifest_missing_count"] == 0
        and counts["manifest_mismatch_count"] == 0
        and counts["manifest_unexpected_count"] == 0
    )
    return {
        "schema_version": "traceusb.package_manifest_summary.v1",
        "status": "pass" if passed else "fail",
        "verified": passed,
        "file_count": counts["manifest_file_count"],
        "missing_count": counts["manifest_missing_count"],
        "mismatch_count": counts["manifest_mismatch_count"],
        "unexpected_count": counts["manifest_unexpected_count"],
    }


def _health_summary(payload: dict[str, Any]) -> dict[str, Any]:
    required = {
        "active_run_count",
        "case_count",
        "owned_run_count",
        "runtime_run_count",
        "switch_safe",
        "side_effects",
    }
    if not required.issubset(payload):
        raise LiveEvidenceFinalizeError("health_schema_incomplete")
    side_effects = payload.get("side_effects")
    if not isinstance(side_effects, dict) or not all(type(value) is bool for value in side_effects.values()):
        raise LiveEvidenceFinalizeError("health_side_effects_invalid")
    counts = {key: payload.get(key) for key in required - {"switch_safe", "side_effects"}}
    if not all(type(value) is int and value >= 0 for value in counts.values()):
        raise LiveEvidenceFinalizeError("health_count_invalid")
    safe = (
        payload.get("switch_safe") is True
        and all(value == 0 for value in counts.values())
        and all(value is False for value in side_effects.values())
    )
    return {
        "schema_version": "traceusb.runtime_health.v1",
        "status": "pass" if safe else "fail",
        "switch_safe": payload.get("switch_safe") is True,
        **{key: payload[key] for key in sorted(counts)},
        "side_effects": {str(key): value for key, value in side_effects.items()},
    }


def _hygiene_summary(payload: dict[str, Any], package_dir: Path) -> dict[str, Any]:
    if payload.get("execution_state") != "clean_package":
        raise LiveEvidenceFinalizeError("hygiene_input_not_clean")
    cases = package_dir / "cases"
    case_count = sum(1 for item in cases.iterdir() if item.name not in {".gitkeep", ".keep"}) if cases.is_dir() else 0
    pycache_count = sum(1 for item in package_dir.rglob("__pycache__") if item.is_dir())
    settings_count = sum(1 for item in package_dir.rglob("runtime_settings.json") if item.is_file())
    listeners: list[int] = []
    for port in (8765, 8766):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.15)
        try:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                listeners.append(port)
        finally:
            sock.close()
    passed = case_count == 0 and pycache_count == 0 and settings_count == 0 and not listeners
    return {
        "schema_version": "traceusb.findings_first_provider_diagnostics_live_hygiene.v1",
        "execution_state": "clean_package" if passed else "not_clean",
        "case_count": case_count,
        "pycache_count": pycache_count,
        "runtime_settings_count": settings_count,
        "listener_ports": listeners,
        "case_clean": case_count == 0,
        "pycache_clean": pycache_count == 0,
        "runtime_settings_clean": settings_count == 0,
        "listeners_clean": not listeners,
    }


def _validate_live_quality(payload: dict[str, Any], *, exit_code: int) -> dict[str, Any]:
    required = {
        "schema_version": _SCHEMA,
        "model": "MiniMax-M3",
        "synthetic_input_only": True,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "registry_tool_count": 42,
        "transport_and_quality_separated": True,
    }
    failures = [key for key, expected in required.items() if payload.get(key) != expected]
    status = payload.get("status")
    if status not in _LIVE_STATUSES:
        failures.append("status")
    scenarios = payload.get("scenarios")
    if not isinstance(scenarios, list) or len(scenarios) != 1:
        failures.append("scenario_count")
        scenarios = []
    scenario = scenarios[0] if scenarios and isinstance(scenarios[0], dict) else {}
    for key, expected in {
        "scenario_id": "independent_security_finding",
        "case_cleanup": True,
        "automatic_retry": False,
        "raw_provider_content_persisted": False,
        "secret_scan_passed": True,
        "semantic_evaluator_entered": False,
        "provider_diagnostics_valid": True,
        "durable_tool_sequence_valid": True,
        "durable_outcome_unknown": False,
    }.items():
        if scenario.get(key) != expected:
            failures.append(f"scenario:{key}")
    diagnostics = scenario.get("provider_diagnostics")
    if not isinstance(diagnostics, dict):
        failures.append("diagnostics")
        diagnostics = {}
    for key, expected in {
        "candidate_ordinal": 1,
        "observer_enabled": True,
        "observer_failed": False,
        "overflow": False,
        "closure_complete": True,
    }.items():
        if diagnostics.get(key) != expected:
            failures.append(f"diagnostics:{key}")
    observations = diagnostics.get("request_observations")
    if not isinstance(observations, list) or len(observations) > 11:
        failures.append("diagnostics:observations")
        observations = []
    if not observations:
        failures.append("diagnostics:observations_missing")
    for ordinal, observation in enumerate(observations, start=1):
        if not isinstance(observation, dict):
            failures.append("diagnostics:observation_shape")
            continue
        if observation.get("ordinal") != ordinal:
            failures.append("diagnostics:ordinal")
        if observation.get("result_code") not in _DIAGNOSTIC_RESULT_CODES:
            failures.append("diagnostics:result_code")
        for key, maximum in (("provider_event_count", 4096), ("translated_tool_call_count", 10)):
            value = observation.get(key)
            if type(value) is not int or not 0 <= value <= maximum:
                failures.append(f"diagnostics:{key}")
        if type(observation.get("response_started")) is not bool:
            failures.append("diagnostics:response_started")
    sequence = scenario.get("durable_tool_sequence")
    if not isinstance(sequence, list) or len(sequence) > 10:
        failures.append("durable_sequence")
        sequence = []
    durable_count = len(sequence)
    outcome_unknown_count = sum(
        1 for item in sequence if isinstance(item, dict) and item.get("status") == "outcome_unknown"
    )
    if status != "transport_failed":
        failures.append("outcome:top_status")
    if scenario.get("status") != "transport_failed":
        failures.append("outcome:scenario_status")
    if scenario.get("runtime_status") != "interrupted":
        failures.append("outcome:runtime_status")
    if exit_code != 4:
        failures.append("outcome:exit_code")
    failure_codes = scenario.get("failure_codes")
    if not isinstance(failure_codes, list) or "runtime_event_stream_failed" not in failure_codes:
        failures.append("outcome:failure_code")
    provider_called = bool(observations) and not any(
        reason.startswith("diagnostics:") and reason != "diagnostics:observations_missing"
        for reason in failures
    )
    return {
        "schema_version": "traceusb.live_minimax_agent_quality_summary.v1",
        "status": "pass" if not failures else "fail",
        "candidate_status": status,
        "provider_called": provider_called,
        "scenario_id": scenario.get("scenario_id"),
        "runtime_status": scenario.get("runtime_status"),
        "semantic_evaluator_entered": scenario.get("semantic_evaluator_entered") is True,
        "case_cleanup": scenario.get("case_cleanup") is True,
        "automatic_retry": scenario.get("automatic_retry") is True,
        "durable_tool_count": durable_count,
        "durable_outcome_unknown_count": outcome_unknown_count,
        "provider_diagnostics_valid": scenario.get("provider_diagnostics_valid") is True,
        "provider_diagnostics_closure_complete": diagnostics.get("closure_complete") is True,
        "provider_diagnostics_overflow": diagnostics.get("overflow") is True,
        "failure_code_count": len(failure_codes) if isinstance(failure_codes, list) else 0,
        "secret_scan_passed": payload.get("secret_scan_passed") is True and scenario.get("secret_scan_passed") is True,
        "raw_provider_content_persisted": payload.get("raw_provider_content_persisted") is True or scenario.get("raw_provider_content_persisted") is True,
        "failure_reasons": sorted(set(failures)),
    }


def _write_exit_summary(path: Path) -> dict[str, Any]:
    value = _read_text(path).strip()
    if not re.fullmatch(r"[0-9]+", value):
        raise LiveEvidenceFinalizeError("live_exit_code_invalid")
    code = int(value)
    if code not in {0, 1, 3, 4}:
        raise LiveEvidenceFinalizeError("live_exit_code_unexpected")
    return {"schema_version": "traceusb.live_minimax_agent_quality_exit.v1", "exit_code": code}


def _index_items(directory: Path, names: Iterable[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for name in sorted(names):
        path = directory / name
        if path.is_file():
            items.append({"name": name, "bytes": path.stat().st_size, "sha256": _sha256(path)})
    return items


def finalize(*, evidence_dir: Path, package_dir: Path) -> dict[str, Any]:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    live_path = evidence_dir / "live-quality.json"
    health_path = evidence_dir / "health-post-live.json"
    hygiene_path = evidence_dir / "post-live-hygiene.json"
    manifest_path = evidence_dir / "manifest-post-live.txt"
    component_path = evidence_dir / "component-verifier-post-live.json"
    exit_path = evidence_dir / "live-exit-code.txt"

    live = _read_json(live_path)
    health = _health_summary(_read_json(health_path))
    hygiene = _hygiene_summary(_read_json(hygiene_path), package_dir)
    manifest = _manifest_summary(manifest_path)
    component = _component_summary(_read_json(component_path))
    exit_summary = _write_exit_summary(exit_path)
    secret_values = get_minimax_api_key_values(config_dir=package_dir / "config")
    if not secret_values:
        raise LiveEvidenceFinalizeError("configured_secret_missing")
    live_summary = _validate_live_quality(live, exit_code=exit_summary["exit_code"])

    _write_json(evidence_dir / "live-quality-summary.json", live_summary)
    _write_json(evidence_dir / "health-summary.json", health)
    _write_json(evidence_dir / "hygiene-summary.json", hygiene)
    _write_json(evidence_dir / "manifest-summary.json", manifest)
    _write_json(evidence_dir / "component-summary.json", component)
    _write_json(evidence_dir / "exit-summary.json", exit_summary)

    bounded_names = [
        "live-quality.json",
        "live-quality-summary.json",
        "health-summary.json",
        "hygiene-summary.json",
        "manifest-summary.json",
        "component-summary.json",
        "exit-summary.json",
    ]
    failures: list[str] = []
    for name in bounded_names:
        path = evidence_dir / name
        try:
            failures.extend(
                f"{name}:{reason}"
                for reason in _scan_json(path, secret_values=secret_values)
            )
        except LiveEvidenceFinalizeError as exc:
            failures.append(str(exc))
    scan = {
        "schema_version": _SCAN_SCHEMA,
        "status": "pass" if not failures else "fail",
        "secret_scan_passed": not failures,
        "checked_artifacts": bounded_names,
        "component_raw_not_indexed": True,
        "failure_reasons": sorted(set(failures)),
    }
    _write_json(evidence_dir / "artifact-scan.json", scan)

    all_pass = (
        live_summary["status"] == "pass"
        and health["status"] == "pass"
        and hygiene["execution_state"] == "clean_package"
        and manifest["status"] == "pass"
        and component["status"] == "pass"
        and exit_summary["exit_code"] == 4
        and scan["status"] == "pass"
    )
    index = {
        "schema_version": _INDEX_SCHEMA,
        "execution_scope": "single synthetic MiniMax provider quality candidate",
        "provider_called": live_summary["provider_called"],
        "semantic_evaluation": "not_entered",
        "transport_status": live_summary["candidate_status"],
        "secret_scan_passed": scan["secret_scan_passed"],
        "component_raw_not_indexed": True,
        "status": "pass" if all_pass and live_summary["provider_called"] else "fail",
        "items": _index_items(evidence_dir, bounded_names + ["artifact-scan.json"]),
    }
    _write_json(evidence_dir / "evidence-index.json", index)
    return index


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--package-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        index = finalize(evidence_dir=args.evidence_dir, package_dir=args.package_dir)
    except LiveEvidenceFinalizeError as exc:
        print(f"live_provider_quality_evidence_status=fail:{exc}")
        return 2
    print(f"live_provider_quality_evidence_status={index['status']}")
    print(f"live_provider_quality_evidence_items={len(index['items'])}")
    return 0 if index["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
