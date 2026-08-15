from __future__ import annotations

import json
import re
from threading import RLock
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.cases import safe_case_dir, validate_case_id
from app.services.dns_log_analysis import DNS_LOG_SOURCE_TYPE
from app.services.evidence import EvidenceArtifact, import_file_as_evidence
from app.services.file_sample_analysis import (
    FILE_SAMPLE_SOURCE_TYPE,
    preview_file_sample,
)
from app.services.importers import build_raw_preview, build_raw_preview_from_text, detect_format, load_text
from app.services.image_ocr_analysis import (
    IMAGE_FILE_SOURCE_TYPE,
    preview_image_file,
)
from app.services.ioc import extract_iocs
from app.services.ioc_promotion import promote_ioc_candidate_to_graph
from app.services.nat_schema import NAT_CONSUMED_SOURCE_TYPES, REQUIRED_COLUMNS_BY_SOURCE_TYPE
from app.services.pcap_analysis import PCAP_SOURCE_TYPE, preview_packet_capture
from app.services.registry_hive_analysis import preview_registry_hive
from app.services.registry_hive_profile import REGISTRY_HIVE_SOURCE_TYPE
from app.services.safe_archive_inventory import (
    ARCHIVE_FILE_SOURCE_TYPE,
    preview_archive_file,
)
from app.services.yara_ruleset_pack import preview_yara_ruleset
from app.services.yara_x_profile import YARA_RULESET_SOURCE_TYPE


ALLOWED_SOURCE_TYPES = (
    "bulletin",
    "firewall_log",
    "router_nat",
    "dhcp_inventory",
    "asset_inventory",
    "customer_supplement",
    "windows_netstat",
    "windows_process",
    "windows_services",
    "windows_startup_commands",
    "windows_run_keys",
    "windows_scheduled_tasks",
    "windows_wmi_persistence",
    "windows_persistence_collection_manifest",
    "windows_event_log",
    "web_log",
    "auth_log",
    "linux_processes",
    "linux_network",
    "linux_cron",
    "linux_systemd",
    DNS_LOG_SOURCE_TYPE,
    PCAP_SOURCE_TYPE,
    FILE_SAMPLE_SOURCE_TYPE,
    ARCHIVE_FILE_SOURCE_TYPE,
    IMAGE_FILE_SOURCE_TYPE,
    REGISTRY_HIVE_SOURCE_TYPE,
    YARA_RULESET_SOURCE_TYPE,
    "customer_note",
    "generic_log",
)

SAFE_FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9_.-]+")
_IMPORT_LOCKS_GUARD = RLock()
_CASE_IMPORT_LOCKS: dict[str, RLock] = {}


@dataclass(frozen=True)
class ImportResult:
    evidence_id: str
    case_id: str
    source_type: str
    original_filename: str
    source_abs_path: str
    source_rel_path: str | None
    stored_abs_path: str
    stored_rel_path: str
    sha256: str
    size: int
    imported_at: str
    parser_status: str
    detected_format: str
    ioc_summary: dict[str, list[str]]
    raw_preview: dict[str, Any]
    warnings: list[str]


def import_evidence_path(
    runtime: RuntimePaths,
    case_id: str,
    source_path: str | Path,
    source_type: str,
) -> ImportResult:
    source, case_dir, normalized_source_type = validate_import_source(
        runtime,
        case_id,
        source_path,
        source_type,
    )
    with _case_import_lock(case_dir):
        sequence = _next_evidence_sequence(case_dir, case_id)
        artifact = import_file_as_evidence(
            runtime=runtime,
            case_id=case_id,
            source_path=source,
            source_type=normalized_source_type,
            sequence=sequence,
        )
    return _parse_imported_artifact(runtime, case_dir, artifact)


def validate_import_source(
    runtime: RuntimePaths,
    case_id: str,
    source_path: str | Path,
    source_type: str,
) -> tuple[Path, Path, str]:
    """Validate one import source without creating Evidence or Audit side effects."""

    normalized_source_type = validate_source_type(source_type)
    source = Path(source_path)
    case_dir = _require_case_workspace(runtime, case_id)
    if not source.exists():
        raise FileNotFoundError(f"Source file does not exist: {source}")
    if not source.is_file():
        raise IsADirectoryError(f"Source path is not a file: {source}")
    _validate_nat_source_contract(source, normalized_source_type)
    return source, case_dir, normalized_source_type


def import_pasted_text(
    runtime: RuntimePaths,
    case_id: str,
    text: str,
    source_type: str,
    filename: str | None = None,
) -> ImportResult:
    if not text:
        raise ValueError("pasted text must not be empty.")
    normalized_source_type = validate_source_type(source_type)
    if normalized_source_type in {
        FILE_SAMPLE_SOURCE_TYPE,
        ARCHIVE_FILE_SOURCE_TYPE,
        PCAP_SOURCE_TYPE,
        IMAGE_FILE_SOURCE_TYPE,
        REGISTRY_HIVE_SOURCE_TYPE,
        YARA_RULESET_SOURCE_TYPE,
    }:
        raise ValueError(
            f"{normalized_source_type} Evidence must be imported from an actual file."
        )
    case_dir = _require_case_workspace(runtime, case_id)
    safe_filename = _safe_paste_filename(filename)
    source_path = case_dir / "imports" / safe_filename
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_text(text, encoding="utf-8", newline="\n")

    try:
        _validate_nat_source_contract(source_path, normalized_source_type)
        with _case_import_lock(case_dir):
            sequence = _next_evidence_sequence(case_dir, case_id)
            artifact = import_file_as_evidence(
                runtime=runtime,
                case_id=case_id,
                source_path=source_path,
                source_type=normalized_source_type,
                sequence=sequence,
            )
    except Exception:
        source_path.unlink(missing_ok=True)
        raise

    return _parse_imported_artifact(runtime, case_dir, artifact)


def promote_ioc_to_graph(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    ioc_type: str,
    value: str,
) -> dict[str, Any]:
    result = promote_ioc_candidate_to_graph(
        runtime,
        case_id,
        evidence_id,
        ioc_type.strip().lower(),
        value.strip(),
    )
    return {
        "node_id": result["node_id"],
        "case_id": case_id,
        "node_type": result["node_type"],
        "label": result["ioc_value"],
        "status": result["node_status"],
        "properties": {
            "ioc_type": result["ioc_type"],
            "evidence_ids": result["evidence_ids"],
            "source": "manual_ioc_promotion",
        },
    }


def validate_source_type(source_type: str) -> str:
    normalized = source_type.strip().lower()
    if normalized not in ALLOWED_SOURCE_TYPES:
        raise ValueError(
            "source_type must be one of: " + ", ".join(ALLOWED_SOURCE_TYPES)
        )
    return normalized


def _parse_imported_artifact(
    runtime: RuntimePaths,
    case_dir: Path,
    artifact: EvidenceArtifact,
) -> ImportResult:
    stored_path = Path(artifact.stored_abs_path)
    warnings: list[str] = []
    parser_status = "parsed"
    parse_error = ""
    if artifact.source_type == PCAP_SOURCE_TYPE:
        raw_preview = preview_packet_capture(stored_path)
        detected_format = raw_preview["format"]
        ioc_summary = extract_iocs("")
    elif artifact.source_type == FILE_SAMPLE_SOURCE_TYPE:
        raw_preview = preview_file_sample(stored_path)
        detected_format = raw_preview["format"]
        ioc_summary = extract_iocs("")
    elif artifact.source_type == ARCHIVE_FILE_SOURCE_TYPE:
        raw_preview = preview_archive_file(stored_path)
        detected_format = raw_preview["format"]
        ioc_summary = extract_iocs("")
    elif artifact.source_type == IMAGE_FILE_SOURCE_TYPE:
        raw_preview = preview_image_file(stored_path)
        detected_format = raw_preview["format"]
        ioc_summary = extract_iocs("")
    elif artifact.source_type == REGISTRY_HIVE_SOURCE_TYPE:
        raw_preview = preview_registry_hive(stored_path)
        detected_format = raw_preview["format"]
        ioc_summary = extract_iocs("")
    elif artifact.source_type == YARA_RULESET_SOURCE_TYPE:
        raw_preview = preview_yara_ruleset(stored_path)
        detected_format = raw_preview["format"]
        ioc_summary = extract_iocs("")
    elif stored_path.suffix.lower() == ".evtx":
        detected_format = "evtx"
        ioc_summary = extract_iocs("")
        raw_preview = {
            "format": "evtx",
            "binary": True,
            "size": stored_path.stat().st_size,
            "message": (
                "Native Windows Event Log Evidence; use parse-evtx to derive "
                "event-level Timeline observations."
            ),
        }
    else:
        text = load_text(stored_path)
        detected_format = detect_format(stored_path, text)
        ioc_summary = extract_iocs(text)
        try:
            raw_preview = build_raw_preview(stored_path)
        except Exception as exc:
            parser_status = "parse_failed"
            parse_error = str(exc)
            warnings.append(f"preview parse failed: {parse_error}")
            raw_preview = build_raw_preview_from_text(text, "txt")

    _update_evidence_parse_notes(
        case_dir=case_dir,
        evidence_id=artifact.evidence_id,
        parser_status=parser_status,
        detected_format=detected_format,
        ioc_summary=ioc_summary,
        raw_preview=raw_preview,
        parse_error=parse_error,
    )
    append_audit_event(
        case_dir,
        "ioc.extracted",
        {
            "case_id": artifact.case_id,
            "evidence_id": artifact.evidence_id,
            "source_type": artifact.source_type,
            "detected_format": detected_format,
            "parser_status": parser_status,
            "ioc_summary": ioc_summary,
            "ioc_counts": {key: len(values) for key, values in ioc_summary.items()},
            "warnings": warnings,
        },
    )
    return ImportResult(
        **asdict(artifact),
        parser_status=parser_status,
        detected_format=detected_format,
        ioc_summary=ioc_summary,
        raw_preview=raw_preview,
        warnings=warnings,
    )


def _validate_nat_source_contract(path: Path, source_type: str) -> None:
    required_columns = REQUIRED_COLUMNS_BY_SOURCE_TYPE.get(source_type)
    if not required_columns:
        return

    text = load_text(path)
    detected_format = detect_format(path, text)
    if detected_format != "csv":
        raise ValueError(f"{source_type} Evidence must be CSV for P0 NAT Trace consumption.")

    preview = build_raw_preview_from_text(text, detected_format="csv", limit=1)
    rows = preview.get("rows", [])
    if not rows:
        raise ValueError(f"{source_type} CSV must include a header row and at least one data row.")

    columns = set(rows[0].keys())
    missing = sorted(required_columns - columns)
    if missing:
        raise ValueError(
            f"{source_type} CSV is missing required columns: {', '.join(missing)}"
        )


def _next_evidence_sequence(case_dir: Path, case_id: str) -> int:
    case_date = validate_case_id(case_id)
    pattern = re.compile(rf"^EV-{re.escape(case_date)}-(\d{{4}})$")
    max_sequence = 0
    with create_session(case_dir / "case.db") as session:
        records = session.exec(
            select(EvidenceRecord)
            .where(EvidenceRecord.case_id == case_id)
            .order_by(EvidenceRecord.evidence_id)
        ).all()
    for record in records:
        match = pattern.fullmatch(record.evidence_id)
        if match:
            max_sequence = max(max_sequence, int(match.group(1)))
    return max_sequence + 1


def _case_import_lock(case_dir: Path) -> RLock:
    key = str(case_dir.resolve(strict=False)).casefold()
    with _IMPORT_LOCKS_GUARD:
        return _CASE_IMPORT_LOCKS.setdefault(key, RLock())


def _update_evidence_parse_notes(
    case_dir: Path,
    evidence_id: str,
    parser_status: str,
    detected_format: str,
    ioc_summary: dict[str, list[str]],
    raw_preview: dict[str, Any],
    parse_error: str = "",
) -> None:
    with create_session(case_dir / "case.db") as session:
        record = session.get(EvidenceRecord, evidence_id)
        if record is None:
            raise FileNotFoundError(f"Evidence not found after import: {evidence_id}")
        notes = _json_or_empty(record.notes)
        notes.update(
            {
                "detected_format": detected_format,
                "ioc_summary": ioc_summary,
                "ioc_counts": {key: len(values) for key, values in ioc_summary.items()},
                "raw_preview": raw_preview,
                "parsed_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        if parse_error:
            notes["parse_error"] = parse_error
        record.parser_status = parser_status
        record.notes = json.dumps(notes, ensure_ascii=False, sort_keys=True)
        session.add(record)
        session.commit()


def _require_case_workspace(runtime: RuntimePaths, case_id: str) -> Path:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory does not exist: {case_dir}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database does not exist: {db_path}")
    return case_dir


def _safe_paste_filename(filename: str | None) -> str:
    suffix = ".txt"
    stem = "pasted-evidence"
    if filename:
        candidate = Path(filename).name
        suffix = Path(candidate).suffix or ".txt"
        stem = Path(candidate).stem or stem
    safe_stem = SAFE_FILENAME_PATTERN.sub("-", stem).strip(".-") or "pasted-evidence"
    safe_suffix = SAFE_FILENAME_PATTERN.sub("", suffix) or ".txt"
    return f"{safe_stem}-{uuid4().hex[:12]}{safe_suffix}"


def _json_or_empty(value: str) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
