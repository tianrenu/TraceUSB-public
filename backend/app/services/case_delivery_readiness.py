from __future__ import annotations

"""Deterministic composition of existing delivery trust projections.

This module deliberately owns no domain state.  It reads the existing Review,
Final Report, Response Guidance, Handoff and Runtime authorities and returns a
bounded advisory projection for Dossier v2 and the existing ``notebook_summary``
Tool.  The composition is fail-closed: an authority that cannot be revalidated
never becomes a green delivery status.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import PurePosixPath
import zipfile
from typing import Any, Iterable, Mapping

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import canonical_json
from app.services.final_report_delivery import (
    FinalReportDeliveryNotFound,
    list_final_report_delivery,
)
from app.services.investigation_handoff import (
    InvestigationHandoffError,
    InvestigationHandoffIntegrityError,
    resolve_investigation_handoff_download,
)
from app.services.investigation_review import (
    InvestigationReviewConsumerConflict,
    InvestigationReviewConsumerNotFound,
    read_investigation_review_for_consumption,
)
from app.services.investigation_claims import (
    confirmed_claim_authority_summary,
    report_confirmed_inputs,
    verified_claim_projections_for_case,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.response_guidance import build_response_guidance


DELIVERY_READINESS_SCHEMA_VERSION = "traceusb.case_dossier.delivery_readiness.v2"
DELIVERY_STATUS = {"ready", "review_required", "unavailable"}
_READ_SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
}
_MAX_STAGES = 5
_MAX_REASONS = 20
_MAX_ACTIONS = 12
_MAX_REFS = 20
# The open snapshot contract is 32 MiB (see the Offline Handoff spec).  The
# nested Case Archive manifest is kept separately bounded so a large snapshot
# is not accidentally rejected by the smaller manifest limit.
_MAX_HANDOFF_SNAPSHOT_BYTES = 32 * 1024 * 1024
_MAX_ARCHIVE_MANIFEST_BYTES = 16 * 1024 * 1024
_MAX_ZIP_MEMBER_COUNT = 100_000
_MAX_HANDOFF_MEMBER_COUNT = 7
_HANDOFF_MEMBER_NAMES = frozenset(
    {
        "manifest.json",
        "README.zh-CN.md",
        "README.en-US.md",
        "open/case-snapshot.json",
        "traceusb/case-archive-manifest.json",
        "traceusb/case-archive-manifest.md",
        "traceusb/case-archive.zip",
    }
)

_ACTION_OWNER = {
    "investigation_review_generate": "agent_existing_tool",
    "final_report_draft_generate": "agent_existing_tool",
    "final_report_export": "agent_existing_tool",
    "export_investigation_handoff": "operator",
    "operator_review_delivery": "operator",
    "resolve_run_uncertainty": "operator",
}
_ACTION_CATALOG = frozenset(_ACTION_OWNER)
_RUN_STATES = frozenset(
    {"none", "active", "completed", "cancelled", "outcome_unknown", "completed_race", "authority_degraded"}
)


def build_case_delivery_readiness(
    runtime: RuntimePaths,
    case_id: str,
    *,
    base_dossier: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compose a bounded, read-only delivery readiness projection."""

    base = base_dossier if isinstance(base_dossier, Mapping) else {}
    warnings: list[str] = []
    stages: list[dict[str, Any]] = []
    current_claim_authority = _current_claim_authority(runtime, case_id)

    run_stage = _run_stage(
        base.get("latest_run"),
        base.get("summary"),
        base.get("warnings"),
    )
    stages.append(run_stage)

    review_stage, review_refs = _review_stage(
        runtime,
        case_id,
        expected_claim_authority=current_claim_authority,
    )
    stages.append(review_stage)

    report_stage, report_refs = _report_stage(
        runtime,
        case_id,
        expected_claim_authority=current_claim_authority,
    )
    stages.append(report_stage)

    guidance_stage = _guidance_stage(runtime, case_id)
    stages.append(guidance_stage)

    handoff_stage = _handoff_stage(
        runtime,
        case_id,
        base.get("latest_handoff"),
        review_refs=review_refs,
        report_refs=report_refs,
        expected_claim_authority=current_claim_authority,
    )
    stages.append(handoff_stage)

    # The composition reads several independent, durable projections.  A
    # Claim/Evidence update can land between the first authority read and the
    # final response, so re-read the single Claim authority before allowing a
    # green result to escape.  Any drift makes dependent stages non-green
    # rather than returning a stale ready projection.
    final_claim_authority = _current_claim_authority(runtime, case_id)
    if not _authority_equal(current_claim_authority, final_claim_authority):
        drift_reason = (
            "claim_authority_unavailable_during_composition"
            if final_claim_authority is None
            else "claim_authority_changed_during_composition"
        )
        _degrade_for_claim_authority_drift(
            stages,
            unavailable=final_claim_authority is None,
            reason=drift_reason,
        )
        warnings.append(drift_reason)

    summary = base.get("summary") if isinstance(base.get("summary"), Mapping) else {}
    if int(summary.get("blocker_count") or 0) > 0:
        warnings.append("open_blockers")
    if int(summary.get("hypothesis_count") or 0) > 0:
        warnings.append("open_hypotheses")
    if int(summary.get("advisory_count") or 0) > 0:
        warnings.append("advisory_findings_present")

    reasons = _ordered_unique(
        [
            *warnings,
            *(reason for stage in stages for reason in stage["reason_codes"]),
        ]
    )[:_MAX_REASONS]
    actions = _ordered_actions(
        [action for stage in stages for action in stage["next_actions"]]
    )
    if warnings and not any(item["action_code"] == "operator_review_delivery" for item in actions):
        actions.append(_action("operator_review_delivery"))
    actions = actions[:_MAX_ACTIONS]

    statuses = {stage["status"] for stage in stages}
    if "unavailable" in statuses:
        overall = "unavailable"
    elif "review_required" in statuses or warnings:
        overall = "review_required"
    else:
        overall = "ready"

    return {
        "schema_version": DELIVERY_READINESS_SCHEMA_VERSION,
        "case_id": case_id,
        "status": overall,
        "stages": stages[:_MAX_STAGES],
        "reason_codes": reasons,
        "next_actions": actions,
        "authority": "sequential_read_existing_trust_loaders",
        "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "advisory": True,
        "confirmed_fact": False,
        "side_effects": dict(_READ_SIDE_EFFECTS),
    }


def _run_stage(
    summary_run: Any,
    summary: Mapping[str, Any] | None,
    warnings: Any,
) -> dict[str, Any]:
    run = summary_run if isinstance(summary_run, Mapping) else {}
    state = str(run.get("state") or "none")
    if state not in _RUN_STATES:
        state = "authority_degraded"
    warning_codes = {
        str(value)
        for value in warnings
        if isinstance(warnings, list) and isinstance(value, str)
    }
    reasons: list[str] = []
    action_codes: list[str] = []
    status = "ready"
    if "dossier.run_history_unavailable" in warning_codes:
        status = "unavailable"
        reasons.append("run_authority_unavailable")
        action_codes.append("operator_review_delivery")
    elif "dossier.run_history_degraded" in warning_codes:
        status = "review_required"
        reasons.append("run_authority_degraded")
        action_codes.append("resolve_run_uncertainty")
    elif state in {"active", "outcome_unknown", "authority_degraded"}:
        status = "review_required"
        reasons.append(f"run_{state}")
        action_codes.append("resolve_run_uncertainty")
    elif state in {"cancelled", "completed_race"}:
        status = "review_required"
        reasons.append(f"run_{state}")
        action_codes.append("operator_review_delivery")
    refs = {
        "run_id": _bounded_text(run.get("run_id")),
        "state": state,
        "result_status": _bounded_text(run.get("result_status")),
    }
    return _stage(
        "run",
        status,
        reasons,
        action_codes,
        refs,
        "runtime_run_endpoint",
    )


def _review_stage(
    runtime: RuntimePaths,
    case_id: str,
    *,
    expected_claim_authority: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    try:
        projection = read_investigation_review_for_consumption(runtime, case_id)
    except InvestigationReviewConsumerNotFound:
        return (
            _stage(
                "review",
                "unavailable",
                ["review_missing"],
                ["investigation_review_generate"],
                {},
                "traceusb.investigation_review_consumer.v1",
            ),
            [],
        )
    except (InvestigationReviewConsumerConflict, OSError, ValueError, TypeError):
        return (
            _stage(
                "review",
                "unavailable",
                ["review_conflict"],
                ["investigation_review_generate", "operator_review_delivery"],
                {},
                "traceusb.investigation_review_consumer.v1",
            ),
            [],
        )

    refs: list[dict[str, str]] = []
    raw_artifacts = projection.get("artifact_refs")
    if isinstance(raw_artifacts, list):
        for item in raw_artifacts[:_MAX_REFS]:
            if not isinstance(item, Mapping):
                continue
            rel_path = _safe_rel_path(item.get("rel_path"), case_id)
            digest = _safe_sha(item.get("sha256"))
            if rel_path and digest:
                refs.append(
                    {
                        "kind": _bounded_text(item.get("kind")) or "review_artifact",
                        "rel_path": rel_path,
                        "sha256": digest,
                    }
                )
    review_authority = projection.get("claim_authority")
    if not _authority_matches(review_authority, expected_claim_authority):
        return (
            _stage(
                "review",
                "review_required" if expected_claim_authority is not None else "unavailable",
                [
                    "review_claim_authority_changed"
                    if expected_claim_authority is not None
                    else "review_claim_authority_unavailable"
                ],
                ["investigation_review_generate", "operator_review_delivery"],
                {
                    "review_id": _bounded_text(projection.get("review_id")),
                    "claim_authority_digest": _authority_digest(review_authority),
                },
                "traceusb.investigation_review_consumer.v1 + claim_authority",
            ),
            refs,
        )
    return (
        _stage(
            "review",
            "ready",
            [],
            [],
            {
                "review_id": _bounded_text(projection.get("review_id")),
                "artifacts": refs,
                "evidence_ids": _bounded_refs(
                    (projection.get("claim_authority") or {}).get("evidence_ids")
                    if isinstance(projection.get("claim_authority"), Mapping)
                    else []
                ),
                "claim_authority_digest": _authority_digest(review_authority),
            },
            "traceusb.investigation_review_consumer.v1 + claim_authority",
        ),
        refs,
    )


def _report_stage(
    runtime: RuntimePaths,
    case_id: str,
    *,
    expected_claim_authority: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    try:
        payload = list_final_report_delivery(runtime, case_id, limit=100)
    except FinalReportDeliveryNotFound:
        return (
            _stage(
                "report",
                "unavailable",
                ["report_missing"],
                ["final_report_draft_generate"],
                {},
                "traceusb.final_report_delivery.v1",
            ),
            [],
        )
    except (OSError, ValueError, RuntimeError, TypeError):
        return (
            _stage(
                "report",
                "unavailable",
                ["report_delivery_unavailable"],
                ["operator_review_delivery"],
                {},
                "traceusb.final_report_delivery.v1",
            ),
            [],
        )

    artifacts = payload.get("artifacts") if isinstance(payload, Mapping) else []
    artifacts = artifacts if isinstance(artifacts, list) else []
    verified_full = [
        item
        for item in artifacts
        if isinstance(item, Mapping)
        and item.get("status") == "verified"
        and item.get("variant") == "full"
        and item.get("format") in {"docx", "pdf"}
    ]
    verified_full.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            str(item.get("format") or ""),
            str(item.get("report_id") or ""),
        ),
        reverse=True,
    )
    # A Handoff only needs to prove inclusion of the selected current report,
    # not every historical export.  Keep the newest verified full DOCX/PDF as
    # the delivery anchor; the full report history remains available through
    # the existing Final Report Delivery endpoint.
    refs = [_report_ref(verified_full[0], case_id)] if verified_full else []
    refs = [item for item in refs if item]
    if refs:
        selected = verified_full[0]
        report_authority = selected.get("authority")
        report_digest = (
            report_authority.get("digest_sha256")
            if isinstance(report_authority, Mapping)
            else None
        )
        expected_digest = _authority_digest(expected_claim_authority)
        if expected_claim_authority is None or report_digest != expected_digest:
            return (
                _stage(
                    "report",
                    "review_required" if expected_claim_authority is not None else "unavailable",
                    [
                        "report_claim_authority_changed"
                        if expected_claim_authority is not None
                        else "report_claim_authority_unavailable"
                    ],
                    ["final_report_export", "operator_review_delivery"],
                    {
                        "verified_count": len(verified_full),
                        "claim_authority_digest": report_digest,
                    },
                    "traceusb.final_report_delivery.v1 + claim_authority",
                ),
                [],
            )
        return (
            _stage(
                "report",
                "ready",
                [],
                [],
                {
                    "artifacts": refs,
                    "verified_count": len(verified_full),
                    "claim_authority_digest": report_digest,
                },
                "traceusb.final_report_delivery.v1 + claim_authority",
            ),
            refs,
        )

    reasons = ["report_full_docx_pdf_not_verified"]
    actions = ["final_report_export"]
    if any(isinstance(item, Mapping) and item.get("status") in {"stale", "conflict", "legacy_unverifiable"} for item in artifacts):
        reasons.append("report_authority_requires_review")
        actions.append("operator_review_delivery")
    return (
        _stage(
            "report",
            "review_required",
            reasons,
            actions,
            {
                "verified_count": sum(
                    1 for item in artifacts if isinstance(item, Mapping) and item.get("status") == "verified"
                ),
            },
            "traceusb.final_report_delivery.v1",
        ),
        [],
    )


def _guidance_stage(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    try:
        payload = build_response_guidance(runtime, case_id)
    except (OSError, ValueError, RuntimeError, TypeError):
        return _stage(
            "response_guidance",
            "unavailable",
            ["response_guidance_unavailable"],
            ["operator_review_delivery"],
            {},
            "traceusb.response_guidance.v1",
        )
    upstream_status = str(payload.get("status") or "degraded")
    if upstream_status == "ready":
        status = "ready"
        reasons: list[str] = []
        actions: list[str] = []
    elif upstream_status == "review_required":
        status = "review_required"
        reasons = ["response_guidance_review_required"]
        actions = ["operator_review_delivery"]
    else:
        status = "review_required"
        reasons = ["response_guidance_degraded"]
        actions = ["operator_review_delivery"]
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    return _stage(
        "response_guidance",
        status,
        reasons,
        actions,
        {
            "guidance_count": _bounded_int(summary.get("guidance_count")),
            "manual_review_count": _bounded_int(summary.get("manual_review_count")),
        },
        "traceusb.response_guidance.v1",
    )


def _handoff_stage(
    runtime: RuntimePaths,
    case_id: str,
    latest_handoff: Any,
    *,
    review_refs: list[dict[str, str]],
    report_refs: list[dict[str, str]],
    expected_claim_authority: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    handoff = latest_handoff if isinstance(latest_handoff, Mapping) else {}
    handoff_id = _bounded_text(handoff.get("handoff_id"))
    continuation = _bounded_text(handoff.get("continuation_status")) or "unavailable"
    artifact_status = _bounded_text(handoff.get("artifact_status")) or "unavailable"
    if not handoff_id or continuation == "unavailable" or artifact_status != "ready":
        return _stage(
            "handoff",
            "unavailable",
            ["handoff_missing" if not handoff_id else "handoff_unavailable"],
            ["export_investigation_handoff"],
            {},
            "traceusb.investigation_handoff.list.v2",
        )
    if continuation == "unavailable":
        return _stage(
            "handoff",
            "unavailable",
            ["handoff_readiness_unavailable"],
            ["export_investigation_handoff"],
            {"handoff_id": handoff_id},
            "traceusb.investigation_handoff.list.v2",
        )
    if continuation != "ready":
        return _stage(
            "handoff",
            "review_required",
            ["handoff_readiness_review_required"],
            ["export_investigation_handoff", "operator_review_delivery"],
            {"handoff_id": handoff_id},
            "traceusb.investigation_handoff.list.v2",
        )

    required_refs = [*review_refs, *report_refs]
    if not required_refs:
        return _stage(
            "handoff",
            "review_required",
            ["handoff_current_artifacts_unavailable"],
            ["export_investigation_handoff"],
            {"handoff_id": handoff_id},
            "traceusb.investigation_handoff.list.v2",
        )
    try:
        download = resolve_investigation_handoff_download(
            runtime,
            case_id,
            handoff_id,
            "zip",
            include_open_handle=True,
        )
        contained = _handoff_manifest_contains(
            download,
            required_refs,
            case_id=case_id,
            handoff_id=handoff_id,
            expected_claim_authority=expected_claim_authority,
        )
    except (
        InvestigationHandoffIntegrityError,
        InvestigationHandoffError,
        FileNotFoundError,
        OSError,
        ValueError,
        TypeError,
        zipfile.BadZipFile,
        json.JSONDecodeError,
    ):
        contained = False
    if not contained:
        return _stage(
            "handoff",
            "review_required",
            ["handoff_missing_current_artifact"],
            ["export_investigation_handoff"],
            {"handoff_id": handoff_id},
            "traceusb.investigation_handoff.list.v2 + case_archive_manifest",
        )
    return _stage(
        "handoff",
        "ready",
        [],
        [],
        {
            "handoff_id": handoff_id,
            "included_artifact_count": len(required_refs),
        },
        "traceusb.investigation_handoff.list.v2 + case_archive_manifest",
    )


def _handoff_manifest_contains(
    download: Mapping[str, Any],
    required_refs: list[dict[str, str]],
    *,
    case_id: str,
    handoff_id: str,
    expected_claim_authority: Mapping[str, Any] | None = None,
) -> bool:
    """Check current artifact inclusion from the resolver's validated handle.

    The outer Handoff already carries ``traceusb/case-archive-manifest.json``.
    Reading that bounded member avoids materializing the nested Case Archive,
    which may be several GiB, and using the exact handle hashed by the
    resolver prevents a path reopen race.
    """

    handle = download.get("handle") if isinstance(download, Mapping) else None
    if not handle or not required_refs:
        return False
    snapshot: Mapping[str, Any] | None = None
    with handle:
        with zipfile.ZipFile(handle) as outer:
            infos = outer.infolist()
            if len(infos) != _MAX_HANDOFF_MEMBER_COUNT:
                return False
            info_by_name: dict[str, zipfile.ZipInfo] = {}
            for info in infos:
                if info.filename in info_by_name or info.filename not in _HANDOFF_MEMBER_NAMES:
                    return False
                member_limit = _member_limit(info.filename)
                if info.file_size > member_limit and info.filename != "traceusb/case-archive.zip":
                    return False
                if info.file_size > 0 and info.compress_size <= 0:
                    return False
                if info.file_size > 0 and info.file_size / max(info.compress_size, 1) > 1_000:
                    return False
                info_by_name[info.filename] = info
            if set(info_by_name) != _HANDOFF_MEMBER_NAMES:
                return False
            manifest_info = info_by_name["traceusb/case-archive-manifest.json"]
            with outer.open(manifest_info, "r") as source:
                raw = _read_bounded_member(source, _MAX_ARCHIVE_MANIFEST_BYTES)
            if raw is None:
                return False
            try:
                manifest = json.loads(raw.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError):
                return False
            snapshot_info = info_by_name["open/case-snapshot.json"]
            with outer.open(snapshot_info, "r") as source:
                snapshot_raw = _read_bounded_member(source, _MAX_HANDOFF_SNAPSHOT_BYTES)
            if snapshot_raw is None:
                return False
            try:
                parsed_snapshot = json.loads(snapshot_raw.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError):
                return False
            if not isinstance(parsed_snapshot, Mapping):
                return False
            snapshot = parsed_snapshot
    if not isinstance(manifest, Mapping):
        return False
    if (
        manifest.get("schema_version") != "traceusb.case_archive.v1"
        or manifest.get("case_id") != case_id
        or not isinstance(manifest.get("files"), list)
    ):
        return False
    if snapshot.get("case_id") != case_id or snapshot.get("handoff_id") != handoff_id:
        return False
    if not _authority_matches(
        (snapshot.get("authority") or {}).get("verified_claim_authority")
        if isinstance(snapshot.get("authority"), Mapping)
        else None,
        expected_claim_authority,
    ):
        return False
    entries: set[tuple[str, str]] = set()
    for item in manifest["files"][:_MAX_ZIP_MEMBER_COUNT]:
        if not isinstance(item, Mapping):
            continue
        rel_path = _bounded_text(item.get("home_rel_path"))
        digest = _safe_sha(item.get("sha256"))
        if rel_path and digest:
            entries.add((rel_path, digest))
    if len(manifest["files"]) > _MAX_ZIP_MEMBER_COUNT:
        return False
    return all(
        (item["rel_path"], item["sha256"]) in entries
        for item in required_refs
    )


def _read_bounded_member(source: Any, max_bytes: int) -> bytes | None:
    if max_bytes < 0:
        return None
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = source.read(min(1024 * 1024, max_bytes - total + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _member_limit(filename: str) -> int:
    """Return the contract bound for a bounded outer-Handoff member."""

    if filename == "open/case-snapshot.json":
        return _MAX_HANDOFF_SNAPSHOT_BYTES
    return _MAX_ARCHIVE_MANIFEST_BYTES


def _report_ref(item: Mapping[str, Any], case_id: str) -> dict[str, str] | None:
    rel_path = _safe_rel_path(item.get("rel_path"), case_id)
    digest = _safe_sha(item.get("sha256"))
    report_id = _bounded_text(item.get("report_id"))
    if not rel_path or not digest or not report_id:
        return None
    return {
        "kind": f"report_{_bounded_text(item.get('format')) or 'artifact'}",
        "report_id": report_id,
        "format": _bounded_text(item.get("format")) or "",
        "variant": _bounded_text(item.get("variant")) or "",
        "rel_path": rel_path,
        "sha256": digest,
    }


def _stage(
    stage_id: str,
    status: str,
    reason_codes: Iterable[str],
    action_codes: Iterable[str],
    refs: Mapping[str, Any],
    authority: str,
) -> dict[str, Any]:
    normalized_status = status if status in DELIVERY_STATUS else "unavailable"
    actions = _ordered_actions([_action(value) for value in action_codes])
    return {
        "stage_id": stage_id,
        "status": normalized_status,
        "reason_codes": _ordered_unique(reason_codes)[:_MAX_REASONS],
        "next_actions": actions[:_MAX_ACTIONS],
        "refs": _bounded_refs_mapping(refs),
        "authority": authority,
        "advisory": True,
        "confirmed_fact": False,
    }


def _action(action_code: Any) -> dict[str, str]:
    code = str(action_code or "")
    if code not in _ACTION_CATALOG:
        code = "operator_review_delivery"
    return {"action_code": code, "owner": _ACTION_OWNER[code]}


def _ordered_actions(actions: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in actions:
        code = str(item.get("action_code") or "")
        if code in _ACTION_CATALOG and code not in seen:
            seen.add(code)
            result.append(_action(code))
    return result


def _bounded_refs_mapping(value: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, item in list(value.items())[:_MAX_REFS]:
        normalized_key = str(key)
        lowered_key = normalized_key.lower().replace("-", "_")
        if _forbidden_ref_key(lowered_key):
            continue
        if isinstance(item, list):
            result[normalized_key] = [
                _bounded_refs_mapping(child) if isinstance(child, Mapping) else _bounded_text(child)
                for child in item[:_MAX_REFS]
            ]
        elif isinstance(item, Mapping):
            result[normalized_key] = _bounded_refs_mapping(item)
        elif type(item) in {bool, int, float}:
            result[normalized_key] = item
        else:
            text = _bounded_text(item)
            if text is not None and not _looks_like_secret_or_raw(text):
                result[normalized_key] = text
    return result


def _forbidden_ref_key(key: str) -> bool:
    """Reject path/raw/credential-shaped keys from an untrusted projection."""

    if key == "rel_path":
        return False
    forbidden_tokens = (
        "abs_path",
        "absolute_path",
        "path_abs",
        "raw",
        "stdout",
        "stderr",
        "secret",
        "token",
        "password",
        "credential",
        "payload",
        "content",
        "body",
    )
    return key in {"path", "absolute", "raw", "secret"} or any(
        token in key for token in forbidden_tokens
    )


def _looks_like_secret_or_raw(value: str) -> bool:
    lowered = value.lower()
    return any(
        marker in lowered
        for marker in (
            "minimax_api_key",
            "dashscope_api_key",
            "openai_api_key",
            "anthropic_api_key",
            "begin private key",
            "password=",
            "token=",
            "secret=",
        )
    )


def _safe_rel_path(value: Any, case_id: str) -> str | None:
    text = _bounded_text(value)
    prefix = f"cases/{case_id}/"
    if not text or not text.startswith(prefix):
        return None
    try:
        pure = PurePosixPath(text)
    except (TypeError, ValueError):
        return None
    if any(part in {"", ".", ".."} for part in pure.parts) or pure.as_posix() != text:
        return None
    return text


def _safe_sha(value: Any) -> str | None:
    text = _bounded_text(value)
    if text is None or len(text) != 64 or any(char not in "0123456789abcdefABCDEF" for char in text):
        return None
    return text.lower()


def _bounded_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    if not text or len(text) > 256 or "\x00" in text:
        return None
    return text


def _bounded_int(value: Any) -> int:
    return value if type(value) is int and 0 <= value <= 1_000_000 else 0


def _current_claim_authority(
    runtime: RuntimePaths,
    case_id: str,
) -> dict[str, Any] | None:
    """Rebuild the single durable verified-Claim authority used by Report/Handoff."""

    try:
        projections = verified_claim_projections_for_case(
            runtime,
            SQLiteRuntimeProjectionStore(runtime),
            case_id=case_id,
        )
        claims = report_confirmed_inputs(
            projections,
            expected_case_id=case_id,
            expected_runtime=runtime,
        )
        summary = confirmed_claim_authority_summary(claims)
        return {
            "summary": summary,
            "digest_sha256": _authority_digest(summary),
            "verified_claim_count": int(summary["verified_claim_count"]),
            "evidence_ref_count": len(summary["evidence_ids"]),
        }
    except Exception:
        # A composition read must never manufacture an authority when the
        # durable Claim/Evidence chain cannot be revalidated.
        return None


def _authority_digest(value: Any) -> str | None:
    if not isinstance(value, Mapping):
        return None
    direct_digest = value.get("digest_sha256")
    if (
        isinstance(direct_digest, str)
        and len(direct_digest) == 64
        and all(char in "0123456789abcdefABCDEF" for char in direct_digest)
    ):
        return direct_digest.lower()
    summary = value.get("summary") if "summary" in value else value
    if not isinstance(summary, Mapping):
        return None
    try:
        return sha256(canonical_json(dict(summary)).encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        return None


def _authority_matches(
    observed: Any,
    expected: Mapping[str, Any] | None,
) -> bool:
    if expected is None:
        return False
    observed_digest = _authority_digest(observed)
    expected_digest = _authority_digest(expected)
    return observed_digest is not None and observed_digest == expected_digest


def _authority_equal(
    left: Mapping[str, Any] | None,
    right: Mapping[str, Any] | None,
) -> bool:
    """Compare Claim authorities by their canonical digest, including None."""

    if left is None or right is None:
        return left is None and right is None
    left_digest = _authority_digest(left)
    right_digest = _authority_digest(right)
    return left_digest is not None and left_digest == right_digest


def _degrade_for_claim_authority_drift(
    stages: list[dict[str, Any]],
    *,
    unavailable: bool,
    reason: str,
) -> None:
    """Make Review/Report/Guidance/Handoff fail closed after authority drift."""

    dependent = {"review", "report", "response_guidance", "handoff"}
    for stage in stages:
        if stage.get("stage_id") not in dependent:
            continue
        status = "unavailable" if unavailable else "review_required"
        if stage.get("status") != "unavailable" or unavailable:
            stage["status"] = status
        stage["reason_codes"] = _ordered_unique(
            [reason, *(_as_str_list(stage.get("reason_codes")))]
        )[:_MAX_REASONS]
        stage["next_actions"] = _ordered_actions(
            [
                *(
                    item
                    for item in stage.get("next_actions", [])
                    if isinstance(item, Mapping)
                ),
                _action("operator_review_delivery"),
            ]
        )[:_MAX_ACTIONS]


def _as_str_list(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _bounded_refs(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return _ordered_unique(value)[:_MAX_REFS]


def _ordered_unique(values: Iterable[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = _bounded_text(value)
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


__all__ = [
    "DELIVERY_READINESS_SCHEMA_VERSION",
    "build_case_delivery_readiness",
]
