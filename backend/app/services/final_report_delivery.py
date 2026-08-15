"""Audit-first integrity verification and bounded delivery for final reports."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import os
from pathlib import Path
import re
from typing import Any, BinaryIO

from app.core.paths import RuntimePaths
from app.domain.investigation_runs import canonical_json
from app.services.case_read import CaseReadNotFound, list_audit_events
from app.services.cases import safe_case_dir, safe_case_managed_path
from app.services.evidence_gate import _open_verified_case_file
from app.services.investigation_claims import (
    confirmed_claim_authority_summary,
    report_confirmed_inputs,
    verified_claim_projections_for_case,
)
from app.services.investigation_store import SQLiteRuntimeProjectionStore


FINAL_REPORT_DELIVERY_SCHEMA_VERSION = "traceusb.final_report_delivery.v1"
REPORT_DELIVERY_AUTHORITY_SCHEMA_VERSION = "traceusb.final_report_delivery_authority.v1"
REPORT_SCHEMA_VERSION = "traceusb.final_report.v2"
REPORT_ACTION_FORMATS = {
    "report.final_draft.saved": "markdown",
    "report.final_draft_docx.saved": "docx",
    "report.final_draft_pdf.saved": "pdf",
}
REPORT_FORMAT_EXTENSIONS = {"markdown": ".md", "docx": ".docx", "pdf": ".pdf"}
REPORT_FORMAT_MEDIA_TYPES = {
    "markdown": "text/markdown; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}
REPORT_VARIANTS = {"full", "brief"}
MAX_HISTORY_LIMIT = 100
MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_REPORT_ID_RE = re.compile(r"^RPT-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")
_AUDIT_ID_RE = re.compile(r"^AUD-[0-9a-f]{32}$")
_SAFE_CREATED_AT_RE = re.compile(r"^[0-9T:.+Z-]{1,64}$")


class FinalReportDeliveryNotFound(FileNotFoundError):
    code = "final_report_delivery_not_found"


class FinalReportDeliveryConflict(RuntimeError):
    code = "final_report_delivery_conflict"


class FinalReportDeliveryInvalid(ValueError):
    code = "invalid_final_report_delivery_request"


def list_final_report_delivery(
    runtime: RuntimePaths,
    case_id: str,
    *,
    limit: int = MAX_HISTORY_LIMIT,
) -> dict[str, Any]:
    """Return a bounded, read-only projection of report delivery integrity."""

    if type(limit) is not int or not 1 <= limit <= MAX_HISTORY_LIMIT:
        raise FinalReportDeliveryInvalid("limit must be between 1 and 100.")
    case_dir = safe_case_dir(runtime, case_id)
    audit_events = list_audit_events(runtime, case_id)
    report_events = [
        event
        for event in audit_events
        if event.get("action_type") in REPORT_ACTION_FORMATS
    ]
    if not report_events:
        raise FinalReportDeliveryNotFound("No final report Audit exists for this Case.")

    truncated = len(report_events) > limit
    selected_events = report_events[-limit:]
    # Duplicate detection is intentionally built from the complete Audit history,
    # not only the bounded response window.  An old duplicate must still make a
    # newer selected artifact conflict, otherwise ``?limit=1`` would create a
    # false verified view.
    duplicate_report_ids = Counter(
        _candidate_report_id(event)
        for event in report_events
        if _candidate_report_id(event) is not None
    )
    duplicate_identity = Counter(
        _candidate_identity(event, case_id)
        for event in report_events
        if _candidate_identity(event, case_id) is not None
    )
    duplicate_paths = Counter(
        _candidate_rel_path(event)
        for event in report_events
        if _candidate_rel_path(event) is not None
    )
    current_authority = _current_authority(runtime, case_id)

    artifacts = [
        _project_report_event(
            runtime,
            case_dir,
            case_id,
            event,
            current_authority,
            duplicate_report_ids=duplicate_report_ids,
            duplicate_identity=duplicate_identity,
            duplicate_paths=duplicate_paths,
        )
        for event in selected_events
    ]
    artifacts.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            str(item.get("report_id") or ""),
            str(item.get("format") or ""),
        ),
        reverse=True,
    )
    statuses = {str(item["status"]) for item in artifacts}
    overall_status = _overall_status(statuses)
    return {
        "schema_version": FINAL_REPORT_DELIVERY_SCHEMA_VERSION,
        "case_id": case_id,
        "status": overall_status,
        "current_claim_authority": _authority_projection(current_authority),
        "artifacts": artifacts,
        "summary": {
            "artifact_count": len(artifacts),
            "verified_count": sum(item["status"] == "verified" for item in artifacts),
            "stale_count": sum(item["status"] == "stale" for item in artifacts),
            "conflict_count": sum(item["status"] == "conflict" for item in artifacts),
            "legacy_unverifiable_count": sum(
                item["status"] == "legacy_unverifiable" for item in artifacts
            ),
            "history_truncated": truncated,
        },
        "side_effects": {
            "writes_files": False,
            "writes_audit": False,
            "writes_case_db": False,
            "calls_llm": False,
            "executes_commands": False,
        },
    }


def resolve_final_report_download(
    runtime: RuntimePaths,
    case_id: str,
    report_id: str,
) -> dict[str, Any]:
    """Verify and read one artifact from one bounded, protected file handle."""

    if type(report_id) is not str or not _REPORT_ID_RE.fullmatch(report_id):
        raise FinalReportDeliveryInvalid("report_id is invalid.")
    projection = list_final_report_delivery(runtime, case_id)
    matches = [item for item in projection["artifacts"] if item["report_id"] == report_id]
    if not matches:
        raise FinalReportDeliveryNotFound("Final report artifact was not found.")
    if len(matches) != 1 or matches[0]["status"] != "verified":
        raise FinalReportDeliveryConflict("Final report artifact is not verified for download.")
    item = matches[0]
    case_dir = safe_case_dir(runtime, case_id)
    path = _resolve_report_path(runtime, case_id, item["rel_path"], item["format"])
    try:
        content = _read_verified_bytes(
            path,
            case_dir,
            expected_size=item["size"],
            expected_sha256=item["sha256"],
        )
    except Exception as exc:
        raise FinalReportDeliveryConflict(
            "Final report changed before download could complete."
        ) from exc
    return {
        "content": content,
        "filename": path.name,
        "media_type": REPORT_FORMAT_MEDIA_TYPES[item["format"]],
        "sha256": item["sha256"],
        "size": len(content),
        "report_id": report_id,
    }


def _current_authority(runtime: RuntimePaths, case_id: str) -> dict[str, Any] | None:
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
            "schema_version": summary["schema_version"],
            "digest_sha256": _authority_digest(summary),
            "verified_claim_count": int(summary["verified_claim_count"]),
            "evidence_ref_count": len(summary["evidence_ids"]),
        }
    except Exception:
        # A delivery read must never manufacture an authority when the durable
        # Claim chain cannot be revalidated.
        return None


def _authority_digest(summary: dict[str, Any]) -> str:
    return sha256(canonical_json(summary).encode("utf-8")).hexdigest()


def _authority_projection(authority: dict[str, Any] | None) -> dict[str, Any]:
    if authority is None:
        return {
            "available": False,
            "schema_version": "",
            "digest_sha256": "",
            "verified_claim_count": 0,
            "evidence_ref_count": 0,
        }
    return {"available": True, **authority}


def _overall_status(statuses: set[str]) -> str:
    if "conflict" in statuses:
        return "conflict"
    if "stale" in statuses:
        return "stale"
    if "legacy_unverifiable" in statuses:
        return "legacy_unverifiable"
    return "verified"


def _candidate_details(event: dict[str, Any]) -> dict[str, Any] | None:
    details = event.get("details")
    return details if isinstance(details, dict) else None


def _candidate_identity(event: dict[str, Any], case_id: str) -> tuple[str, str, str] | None:
    details = _candidate_details(event)
    action_type = event.get("action_type")
    if details is None or action_type not in REPORT_ACTION_FORMATS:
        return None
    report_id = _candidate_report_id(event)
    variant = details.get("variant")
    if report_id is None or type(variant) is not str:
        return None
    return report_id, REPORT_ACTION_FORMATS[action_type], variant


def _candidate_report_id(event: dict[str, Any]) -> str | None:
    details = _candidate_details(event)
    value = details.get("report_id") if details else None
    return value if type(value) is str and _REPORT_ID_RE.fullmatch(value) else None


def _candidate_rel_path(event: dict[str, Any]) -> str | None:
    details = _candidate_details(event)
    value = details.get("rel_path") if details else None
    return value if type(value) is str and value else None


def _project_report_event(
    runtime: RuntimePaths,
    case_dir: Path,
    case_id: str,
    event: dict[str, Any],
    current_authority: dict[str, Any] | None,
    *,
    duplicate_report_ids: Counter,
    duplicate_identity: Counter,
    duplicate_paths: Counter,
) -> dict[str, Any]:
    details = _candidate_details(event) or {}
    action_type = event.get("action_type")
    expected_format = REPORT_ACTION_FORMATS.get(action_type)
    raw_report_id = details.get("report_id")
    raw_variant = details.get("variant")
    raw_rel_path = details.get("rel_path")
    raw_format = details.get("format")
    report_id = raw_report_id if type(raw_report_id) is str and _REPORT_ID_RE.fullmatch(raw_report_id) else ""
    variant = raw_variant if type(raw_variant) is str and raw_variant in REPORT_VARIANTS else ""
    format_value = raw_format if type(raw_format) is str and raw_format in REPORT_FORMAT_EXTENSIONS else ""
    if not format_value and expected_format == "markdown":
        format_value = "markdown"
    rel_path = _safe_projection_rel_path(raw_rel_path, case_id)
    sha256_value = (
        details.get("sha256")
        if type(details.get("sha256")) is str and _SHA256_RE.fullmatch(details["sha256"])
        else ""
    )
    size_value = (
        details.get("size")
        if type(details.get("size")) is int and 0 <= details.get("size") <= MAX_DOWNLOAD_BYTES
        else -1
    )
    audit_id = (
        event.get("audit_id")
        if type(event.get("audit_id")) is str and _AUDIT_ID_RE.fullmatch(event["audit_id"])
        else ""
    )
    created_at = (
        event.get("created_at")
        if type(event.get("created_at")) is str and _SAFE_CREATED_AT_RE.fullmatch(event["created_at"])
        else ""
    )
    delivery_schema = (
        details.get("delivery_authority_schema_version")
        if details.get("delivery_authority_schema_version") == REPORT_DELIVERY_AUTHORITY_SCHEMA_VERSION
        else ""
    )
    claim_digest = (
        details.get("claim_authority_digest")
        if type(details.get("claim_authority_digest")) is str
        and _SHA256_RE.fullmatch(details["claim_authority_digest"])
        else ""
    )
    verified_claim_count = (
        details.get("verified_claim_count")
        if _bounded_count(details.get("verified_claim_count"))
        else -1
    )
    evidence_ref_count = (
        details.get("evidence_ref_count")
        if _bounded_count(details.get("evidence_ref_count"))
        else -1
    )
    artifact: dict[str, Any] = {
        "report_id": report_id,
        "format": format_value,
        "variant": variant,
        "rel_path": rel_path,
        "sha256": sha256_value,
        "size": size_value,
        "audit_id": audit_id,
        "created_at": created_at,
        "status": "conflict",
        "reason_codes": [],
        "can_download": False,
        "authority": {
            "available": False,
            "schema_version": "",
            "digest_sha256": "",
            "verified_claim_count": 0,
            "evidence_ref_count": 0,
        },
    }
    reasons: list[str] = []
    core_valid = True
    if details.get("case_id") != case_id:
        reasons.append("case_mismatch")
        core_valid = False
    if expected_format is None or format_value != expected_format:
        reasons.append("format_mismatch")
        core_valid = False
    if details.get("schema_version") != REPORT_SCHEMA_VERSION:
        reasons.append("schema_mismatch")
        core_valid = False
    if not _REPORT_ID_RE.fullmatch(report_id):
        reasons.append("report_id_invalid")
        core_valid = False
    if variant not in REPORT_VARIANTS:
        reasons.append("variant_invalid")
        core_valid = False
    if not _SHA256_RE.fullmatch(artifact["sha256"]):
        reasons.append("sha256_invalid")
        core_valid = False
    if artifact["size"] < 0 or artifact["size"] > MAX_DOWNLOAD_BYTES:
        reasons.append("size_invalid_or_oversized")
        core_valid = False
    path = None
    try:
        path = _resolve_report_path(runtime, case_id, rel_path, format_value)
    except Exception:
        reasons.append("path_invalid")
        core_valid = False
    identity = (report_id, format_value, variant)
    if report_id and duplicate_report_ids.get(report_id, 0) > 1:
        reasons.append("duplicate_report_id")
        core_valid = False
    if duplicate_identity.get(identity, 0) > 1:
        reasons.append("duplicate_report_identity")
        core_valid = False
    if rel_path and duplicate_paths.get(rel_path, 0) > 1:
        reasons.append("duplicate_rel_path")
        core_valid = False

    delivery_keys = (
        "delivery_authority_schema_version",
        "claim_authority_digest",
        "verified_claim_count",
        "evidence_ref_count",
    )
    legacy = core_valid and any(key not in details for key in delivery_keys)
    if legacy:
        reasons.append("legacy_authority_missing")
    elif core_valid:
        if delivery_schema != REPORT_DELIVERY_AUTHORITY_SCHEMA_VERSION:
            reasons.append("delivery_authority_schema_mismatch")
        if not _SHA256_RE.fullmatch(claim_digest):
            reasons.append("claim_authority_digest_invalid")
        if not _bounded_count(verified_claim_count):
            reasons.append("verified_claim_count_invalid")
        if not _bounded_count(evidence_ref_count):
            reasons.append("evidence_ref_count_invalid")
        if current_authority is not None:
            if verified_claim_count != current_authority["verified_claim_count"]:
                reasons.append("verified_claim_count_mismatch")
            if evidence_ref_count != current_authority["evidence_ref_count"]:
                reasons.append("evidence_ref_count_mismatch")
        if reasons:
            core_valid = False

    if path is not None and artifact["size"] >= 0:
        integrity_reason = _file_integrity_reason(
            path,
            case_dir,
            expected_size=artifact["size"],
            expected_sha256=artifact["sha256"],
        )
        if integrity_reason:
            reasons.append(integrity_reason)
            core_valid = False

    if current_authority is None and not legacy:
        reasons.append("claim_authority_unavailable")
        core_valid = False

    if legacy and not any(reason in reasons for reason in ("file_missing", "file_tampered", "file_not_regular")):
        status = "legacy_unverifiable"
    elif not core_valid:
        status = "conflict"
    elif claim_digest != current_authority["digest_sha256"]:
        status = "stale"
        reasons.append("claim_authority_changed")
    else:
        status = "verified"
    artifact["status"] = status
    artifact["can_download"] = status == "verified"
    artifact["reason_codes"] = sorted(set(reasons))[:12]
    if current_authority is not None:
        artifact["authority"] = {
            "available": True,
            "schema_version": delivery_schema,
            "digest_sha256": claim_digest,
            "verified_claim_count": verified_claim_count if verified_claim_count >= 0 else 0,
            "evidence_ref_count": evidence_ref_count if evidence_ref_count >= 0 else 0,
        }
    return artifact


def _safe_projection_rel_path(value: Any, case_id: str) -> str:
    """Expose only a bounded, current-Case relative report path.

    Invalid Audit metadata is still useful for a conflict reason, but it is
    untrusted input and must never be reflected verbatim into the HTTP/UI
    projection (especially absolute paths, traversal strings, or secret-like
    markers).
    """

    if type(value) is not str or len(value) > 512:
        return ""
    if "\\" in value or any(ord(char) < 0x20 for char in value):
        return ""
    prefix = f"cases/{case_id}/reports/final-drafts/"
    if not value.startswith(prefix):
        return ""
    filename = value[len(prefix) :]
    if not filename or filename in {".", ".."} or "/" in filename:
        return ""
    if Path(filename).name != filename:
        return ""
    return value


def _bounded_count(value: Any) -> bool:
    return type(value) is int and 0 <= value <= 100_000


def _resolve_report_path(
    runtime: RuntimePaths,
    case_id: str,
    rel_path: str,
    format_value: str,
) -> Path:
    if type(rel_path) is not str or not rel_path or len(rel_path) > 512:
        raise FinalReportDeliveryConflict("Report path is invalid.")
    if "\\" in rel_path or any(ord(char) < 0x20 for char in rel_path):
        raise FinalReportDeliveryConflict("Report path is not canonical.")
    parts = rel_path.split("/")
    if len(parts) != 5 or parts[:4] != ["cases", case_id, "reports", "final-drafts"]:
        raise FinalReportDeliveryConflict("Report path is outside the managed final-drafts directory.")
    filename = parts[4]
    expected_suffix = REPORT_FORMAT_EXTENSIONS.get(format_value)
    if not filename or filename in {".", ".."} or expected_suffix is None:
        raise FinalReportDeliveryConflict("Report filename is invalid.")
    if Path(filename).name != filename or not filename.endswith(expected_suffix):
        raise FinalReportDeliveryConflict("Report filename does not match its format.")
    requested = safe_case_managed_path(
        runtime,
        case_id,
        Path("reports") / "final-drafts" / filename,
    )
    if runtime.rel_to_home(requested).as_posix() != rel_path:
        raise FinalReportDeliveryConflict("Report path is not canonical.")
    return requested


def _file_integrity_reason(
    path: Path,
    case_dir: Path,
    *,
    expected_size: int,
    expected_sha256: str,
) -> str | None:
    try:
        with _open_verified_case_file(path, case_dir, deny_delete=True) as stream:
            stat_before = os.fstat(stream.fileno())
            if stat_before.st_size > MAX_DOWNLOAD_BYTES:
                return "size_invalid_or_oversized"
            digest = _hash_stream(stream)
            stat_after = os.fstat(stream.fileno())
            if stat_before.st_size != stat_after.st_size:
                return "file_changed_during_read"
            if stat_after.st_size != expected_size:
                return "size_mismatch"
            if digest.lower() != expected_sha256.lower():
                return "file_tampered"
    except FileNotFoundError:
        return "file_missing"
    except (OSError, ValueError):
        return "file_not_regular"
    return None


def _hash_stream(stream: BinaryIO) -> str:
    digest = sha256()
    stream.seek(0)
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _read_verified_bytes(
    path: Path,
    case_dir: Path,
    *,
    expected_size: int,
    expected_sha256: str,
) -> bytes:
    with _open_verified_case_file(path, case_dir, deny_delete=True) as stream:
        stat_before = os.fstat(stream.fileno())
        if stat_before.st_size != expected_size or stat_before.st_size > MAX_DOWNLOAD_BYTES:
            raise FinalReportDeliveryConflict("Report size changed or exceeds the download bound.")
        stream.seek(0)
        content = stream.read(MAX_DOWNLOAD_BYTES + 1)
        stat_after = os.fstat(stream.fileno())
        if len(content) != expected_size or stat_after.st_size != stat_before.st_size:
            raise FinalReportDeliveryConflict("Report bytes changed during download.")
        if sha256(content).hexdigest().lower() != expected_sha256.lower():
            raise FinalReportDeliveryConflict("Report hash changed during download.")
        return content


__all__ = [
    "FINAL_REPORT_DELIVERY_SCHEMA_VERSION",
    "MAX_DOWNLOAD_BYTES",
    "MAX_HISTORY_LIMIT",
    "FinalReportDeliveryConflict",
    "FinalReportDeliveryInvalid",
    "FinalReportDeliveryNotFound",
    "list_final_report_delivery",
    "resolve_final_report_download",
]
