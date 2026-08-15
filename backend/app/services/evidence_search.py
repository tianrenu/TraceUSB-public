from __future__ import annotations

import json
from typing import Any

from app.core.paths import RuntimePaths
from app.services.case_read import list_evidence


DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_SNIPPETS_PER_EVIDENCE = 5
MAX_LINE_CHARS = 1000

TEXT_SCAN_SOURCE_TYPES = {
    "bulletin",
    "firewall_log",
    "router_nat",
    "dhcp_inventory",
    "asset_inventory",
    "customer_supplement",
    "customer_note",
    "generic_log",
    "web_log",
    "auth_log",
    "windows_netstat",
    "windows_process",
    "windows_services",
    "windows_startup_commands",
    "windows_run_keys",
    "windows_scheduled_tasks",
    "quick_triage_manifest",
    "command_output",
}

MATCHED_FIELD_ORDER = ("metadata", "ioc_summary", "notes", "raw_content")


def search_evidence(
    runtime: RuntimePaths,
    case_id: str,
    query: str,
    source_type: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    normalized_query = query.strip()
    if not normalized_query:
        raise ValueError("q must not be empty.")
    normalized_source_type = source_type.strip().lower() if source_type else None
    normalized_limit = _normalize_limit(limit)
    needle = normalized_query.casefold()

    evidence = list_evidence(runtime, case_id)
    results: list[dict[str, Any]] = []
    skipped_details: list[dict[str, str]] = []
    evidence_considered = 0
    evidence_scanned = 0
    matched_seen = 0

    for item in evidence:
        if normalized_source_type and item.get("source_type") != normalized_source_type:
            continue
        evidence_considered += 1

        matched_fields: list[str] = []
        snippets: list[dict[str, Any]] = []
        scanned = False
        skipped_reason: str | None = None

        if _metadata_matches(item, needle):
            matched_fields.append("metadata")

        notes = item.get("notes") if isinstance(item.get("notes"), dict) else {}
        if _ioc_summary_matches(notes, needle):
            matched_fields.append("ioc_summary")
        elif _notes_match(notes, needle):
            matched_fields.append("notes")

        scan_result = _scan_raw_content(runtime, item, needle)
        if scan_result["scanned"]:
            scanned = True
            evidence_scanned += 1
            snippets = scan_result["snippets"]
            if snippets:
                matched_fields.append("raw_content")
        if scan_result["skipped_reason"]:
            skipped_reason = scan_result["skipped_reason"]
            skipped_details.append(
                {"evidence_id": item["evidence_id"], "reason": skipped_reason}
            )

        ordered_fields = [
            field for field in MATCHED_FIELD_ORDER if field in set(matched_fields)
        ]
        if not ordered_fields:
            continue

        matched_seen += 1
        if len(results) < normalized_limit:
            results.append(
                {
                    "evidence_id": item["evidence_id"],
                    "case_id": item["case_id"],
                    "source_type": item["source_type"],
                    "original_filename": item["original_filename"],
                    "stored_abs_path": item["stored_abs_path"],
                    "stored_rel_path": item["stored_rel_path"],
                    "sha256": item["sha256"],
                    "size": item["size"],
                    "parser_status": item["parser_status"],
                    "related_task_id": item.get("related_task_id"),
                    "related_command_id": item.get("related_command_id"),
                    "matched_fields": ordered_fields,
                    "snippets": snippets,
                    "snippet_count": len(snippets),
                    "scanned": scanned,
                    "skipped_reason": skipped_reason,
                }
            )

    return {
        "case_id": case_id,
        "query": normalized_query,
        "source_type": normalized_source_type,
        "limit": normalized_limit,
        "total_matched_evidence": matched_seen,
        "truncated": matched_seen > len(results),
        "results": results,
        "scan_summary": {
            "evidence_considered": evidence_considered,
            "evidence_scanned": evidence_scanned,
            "evidence_skipped": len(skipped_details),
            "skipped_details": skipped_details,
            "max_file_bytes": MAX_FILE_BYTES,
            "max_snippets_per_evidence": MAX_SNIPPETS_PER_EVIDENCE,
        },
    }


def _normalize_limit(limit: int) -> int:
    if limit < 1:
        raise ValueError("limit must be >= 1.")
    return min(limit, MAX_LIMIT)


def _metadata_matches(item: dict[str, Any], needle: str) -> bool:
    values = [
        item.get("evidence_id"),
        item.get("source_type"),
        item.get("original_filename"),
        item.get("stored_rel_path"),
        item.get("sha256"),
        item.get("related_task_id"),
        item.get("related_command_id"),
    ]
    return any(needle in str(value).casefold() for value in values if value)


def _ioc_summary_matches(notes: dict[str, Any], needle: str) -> bool:
    summary = notes.get("ioc_summary")
    if not isinstance(summary, dict):
        return False
    return needle in json.dumps(summary, ensure_ascii=False, sort_keys=True).casefold()


def _notes_match(notes: dict[str, Any], needle: str) -> bool:
    if not notes:
        return False
    return needle in json.dumps(notes, ensure_ascii=False, sort_keys=True).casefold()


def _scan_raw_content(
    runtime: RuntimePaths, item: dict[str, Any], needle: str
) -> dict[str, Any]:
    if item.get("source_type") not in TEXT_SCAN_SOURCE_TYPES:
        return {
            "scanned": False,
            "snippets": [],
            "skipped_reason": "binary_or_unsupported",
        }

    rel_path = str(item.get("stored_rel_path") or "")
    try:
        path = runtime.abs_from_rel(rel_path)
    except ValueError:
        return {"scanned": False, "snippets": [], "skipped_reason": "path_outside_home"}

    if not path.is_file():
        return {"scanned": False, "snippets": [], "skipped_reason": "file_missing"}

    try:
        size = int(item.get("size") or path.stat().st_size)
    except OSError:
        return {"scanned": False, "snippets": [], "skipped_reason": "read_error"}
    if size > MAX_FILE_BYTES:
        return {"scanned": False, "snippets": [], "skipped_reason": "file_too_large"}

    try:
        data = path.read_bytes()
    except OSError:
        return {"scanned": False, "snippets": [], "skipped_reason": "read_error"}

    if b"\x00" in data[:4096]:
        return {
            "scanned": False,
            "snippets": [],
            "skipped_reason": "binary_or_unsupported",
        }

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")

    snippets: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if needle in line.casefold():
            snippets.append(
                {
                    "source": "raw_content",
                    "line": line_number,
                    "text": _trim_line(line),
                }
            )
            if len(snippets) >= MAX_SNIPPETS_PER_EVIDENCE:
                break
    return {"scanned": True, "snippets": snippets, "skipped_reason": None}


def _trim_line(line: str) -> str:
    if len(line) <= MAX_LINE_CHARS:
        return line
    return line[: MAX_LINE_CHARS - 3] + "..."
