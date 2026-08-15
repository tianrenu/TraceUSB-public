from __future__ import annotations

import csv
import ipaddress
import json
import re
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.bounded_text import read_bounded_utf8_lines
from app.services.case_read import list_evidence
from app.services.cases import safe_case_dir


SCHEMA_VERSION = "traceusb.dns_log_analysis.v1"
DNS_LOG_SOURCE_TYPE = "dns_log"
MAX_EVIDENCE_IDS = 8
MAX_QUERY_HINTS = 16
MAX_BYTES_PER_EVIDENCE = 2 * 1024 * 1024
MAX_LINES_PER_EVIDENCE = 5000
MAX_ANSWERS_PER_RECORD = 8
MAX_OBSERVATIONS = 64
MAX_HINT_OBSERVATION_REFS = 32
MAX_TOP_QUERIES = 10
MAX_AGGREGATE_KEYS = 32
MAX_LIMITATIONS = 32

_FIELD_ALIASES = {
    "timestamp": ("timestamp", "time", "datetime", "event_time"),
    "client_ip": ("client_ip", "src_ip", "source_ip"),
    "server_ip": ("server_ip", "resolver_ip", "dst_ip", "destination_ip"),
    "query_name": ("query_name", "query", "qname", "domain", "hostname"),
    "query_type": ("query_type", "qtype", "record_type", "type"),
    "response_code": ("response_code", "rcode", "status"),
    "answers": ("answers", "answer", "response", "resolved_ip"),
}
_ANSWER_SPLIT = re.compile(r"[\s,;]+")
_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_QUERY_TYPE = re.compile(r"^[A-Z0-9-]{1,16}$")
_RESPONSE_CODE = re.compile(r"^[A-Z0-9_-]{1,32}$")


class DnsLogAnalysisError(ValueError):
    """Raised when DNS Evidence cannot be safely analyzed."""


class DnsLogAnalysisNotFound(FileNotFoundError):
    """Raised when a requested Case or DNS Evidence is unavailable."""


def canonical_dns_domain(value: str) -> str:
    candidate = value.strip().lower().rstrip(".")
    if (
        not candidate
        or len(candidate) > 253
        or candidate.encode("ascii", errors="ignore").decode("ascii") != candidate
    ):
        raise ValueError("domain must be bounded lowercase ASCII")
    labels = candidate.split(".")
    if len(labels) < 2 or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels):
        raise ValueError("domain must use canonical DNS labels")
    return candidate


def canonical_dns_ipv4(value: str) -> str:
    parsed = ipaddress.IPv4Address(value.strip())
    canonical = str(parsed)
    if canonical != value:
        raise ValueError("IPv4 value must use canonical dotted-decimal form")
    return canonical


def analyze_dns_logs_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_ids: tuple[str, ...],
    query_hints: tuple[dict[str, str], ...] = (),
) -> dict[str, Any]:
    if not evidence_ids or len(evidence_ids) > MAX_EVIDENCE_IDS:
        raise ValueError("evidence_ids must contain between 1 and 8 items")
    if len(evidence_ids) != len(set(evidence_ids)):
        raise ValueError("evidence_ids must be unique")
    if len(query_hints) > MAX_QUERY_HINTS:
        raise ValueError("query_hints exceeds the supported limit")

    normalized_hints = _normalize_hints(query_hints)
    evidence_items = _scoped_dns_evidence(runtime, case_id, evidence_ids)

    coverage: list[dict[str, Any]] = []
    limitations: list[str] = []
    response_codes: Counter[str] = Counter()
    query_types: Counter[str] = Counter()
    query_names: Counter[str] = Counter()
    unique_clients: set[str] = set()
    parsed_query_count = 0
    skipped_record_count = 0
    nxdomain_count = 0
    matched_observations: list[dict[str, Any]] = []
    generic_observations: list[dict[str, Any]] = []
    hint_match_counts = {item["hint_id"]: 0 for item in normalized_hints}
    hint_evidence_ids = {item["hint_id"]: set() for item in normalized_hints}

    for evidence in evidence_items:
        evidence_id = evidence["evidence_id"]
        path = evidence["path"]
        try:
            bounded = read_bounded_utf8_lines(
                path,
                max_bytes=MAX_BYTES_PER_EVIDENCE,
                max_lines=MAX_LINES_PER_EVIDENCE,
            )
        except (OSError, UnicodeError) as exc:
            raise DnsLogAnalysisError(
                f"DNS Evidence could not be read as bounded UTF-8: {evidence_id}"
            ) from exc

        detected_format = _detect_format(bounded.lines)
        parsed_for_evidence = 0
        skipped_for_evidence = 0
        timestamp_failures = 0
        timestamps: list[str] = []
        evidence_limitations = list(bounded.limitations)
        if detected_format == "unknown":
            evidence_limitations.append("unsupported_dns_log_format")
            skipped_for_evidence = sum(1 for line in bounded.lines if line.strip())

        for line_number, raw in _iter_records(
            bounded.lines,
            detected_format=detected_format,
        ):
            event = _normalize_record(
                raw,
                evidence_id=evidence_id,
                line_number=line_number,
            )
            if event is None:
                skipped_for_evidence += 1
                continue
            parsed_for_evidence += 1
            parsed_query_count += 1
            timestamp = event["timestamp"]
            if timestamp is None:
                timestamp_failures += 1
            else:
                timestamps.append(timestamp)
            if event["client_ip"]:
                unique_clients.add(event["client_ip"])
            query_names[event["query_name"]] += 1
            query_types[event["query_type"]] += 1
            response_codes[event["response_code"]] += 1
            if event["response_code"] == "NXDOMAIN":
                nxdomain_count += 1

            matched_hint_ids = _matching_hint_ids(event, normalized_hints)
            observation = {
                **event,
                "observation_id": _observation_id(
                    evidence_id,
                    line_number,
                    event["query_name"],
                ),
                "matched_hint_ids": matched_hint_ids,
            }
            if matched_hint_ids:
                for hint_id in matched_hint_ids:
                    hint_match_counts[hint_id] += 1
                    hint_evidence_ids[hint_id].add(evidence_id)
                if len(matched_observations) < MAX_OBSERVATIONS:
                    matched_observations.append(observation)
            elif len(generic_observations) < MAX_OBSERVATIONS:
                generic_observations.append(observation)

        skipped_record_count += skipped_for_evidence
        evidence_scan_complete = (
            bounded.scan_complete
            and detected_format != "unknown"
            and skipped_for_evidence == 0
        )
        if skipped_for_evidence:
            evidence_limitations.append("malformed_records_skipped")
        if timestamp_failures:
            evidence_limitations.append("timestamp_parse_failures")
        evidence_limitations = sorted(set(evidence_limitations))
        coverage.append(
            {
                "evidence_id": evidence_id,
                "source_type": DNS_LOG_SOURCE_TYPE,
                "detected_format": detected_format,
                "byte_size": bounded.byte_size,
                "bytes_read": bounded.bytes_read,
                "byte_truncated": bounded.byte_truncated,
                "lines_read": len(bounded.lines),
                "line_truncated": bounded.line_truncated,
                "parsed_record_count": parsed_for_evidence,
                "skipped_record_count": skipped_for_evidence,
                "timestamp_parse_failure_count": timestamp_failures,
                "first_timestamp": min(timestamps) if timestamps else None,
                "last_timestamp": max(timestamps) if timestamps else None,
                "scan_complete": evidence_scan_complete,
                "limitations": evidence_limitations[:MAX_LIMITATIONS],
            }
        )
        limitations.extend(
            f"{evidence_id}:{item}" for item in evidence_limitations
        )

    observations = matched_observations[:MAX_OBSERVATIONS]
    returned_ids = {item["observation_id"] for item in observations}
    for observation in generic_observations:
        if len(observations) >= MAX_OBSERVATIONS:
            break
        if observation["observation_id"] not in returned_ids:
            observations.append(observation)
            returned_ids.add(observation["observation_id"])

    hint_results: list[dict[str, Any]] = []
    for hint in normalized_hints:
        hint_id = hint["hint_id"]
        observation_refs = [
            item["observation_id"]
            for item in observations
            if hint_id in item["matched_hint_ids"]
        ][:MAX_HINT_OBSERVATION_REFS]
        hint_results.append(
            {
                **hint,
                "match_count": hint_match_counts[hint_id],
                "matching_evidence_ids": sorted(hint_evidence_ids[hint_id]),
                "observation_refs": observation_refs,
                "observation_refs_truncated": (
                    hint_match_counts[hint_id] > len(observation_refs)
                ),
                "no_match_is_not_historical_absence": True,
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "consumed_evidence_ids": list(evidence_ids),
        "coverage": coverage,
        "summary": {
            "input_evidence_count": len(evidence_ids),
            "parsed_query_count": parsed_query_count,
            "unique_client_count": len(unique_clients),
            "unique_query_name_count": len(query_names),
            "nxdomain_count": nxdomain_count,
            "skipped_record_count": skipped_record_count,
            "query_type_counts": _bounded_counter(query_types),
            "response_code_counts": _bounded_counter(response_codes),
            "top_query_names": [
                {"query_name": name, "count": count}
                for name, count in sorted(
                    query_names.items(),
                    key=lambda item: (-item[1], item[0]),
                )[:MAX_TOP_QUERIES]
            ],
        },
        "hint_results": hint_results,
        "observations": observations,
        "observations_truncated": (
            parsed_query_count > len(observations)
        ),
        "limitations": sorted(set(limitations))[:MAX_LIMITATIONS],
        "scan_complete": bool(coverage)
        and all(item["scan_complete"] for item in coverage),
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "raw_lines_not_returned": True,
        "no_match_is_not_historical_absence": True,
    }


def _normalize_hints(
    query_hints: tuple[dict[str, str], ...],
) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for raw in query_hints:
        hint_id = str(raw.get("hint_id") or "")
        kind = str(raw.get("kind") or "")
        value = str(raw.get("value") or "")
        if (
            not hint_id
            or len(hint_id) > 64
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", hint_id)
            or hint_id in seen_ids
        ):
            raise ValueError("hint_id must be unique and bounded")
        if kind == "domain":
            canonical = canonical_dns_domain(value)
            if canonical != value:
                raise ValueError("domain hint value must be canonical")
        elif kind == "ipv4":
            canonical = canonical_dns_ipv4(value)
        else:
            raise ValueError("DNS hint kind must be domain or ipv4")
        normalized.append(
            {"hint_id": hint_id, "kind": kind, "value": canonical}
        )
        seen_ids.add(hint_id)
    return normalized


def _scoped_dns_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_ids: tuple[str, ...],
) -> list[dict[str, Any]]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise DnsLogAnalysisNotFound("Case workspace is unavailable")
    by_id = {
        str(item.get("evidence_id") or ""): item
        for item in list_evidence(runtime, case_id)
    }
    result: list[dict[str, Any]] = []
    for evidence_id in evidence_ids:
        item = by_id.get(evidence_id)
        if item is None:
            raise DnsLogAnalysisNotFound(
                f"Requested DNS Evidence is unavailable: {evidence_id}"
            )
        if item.get("source_type") != DNS_LOG_SOURCE_TYPE:
            raise DnsLogAnalysisError(
                f"Requested Evidence is not dns_log: {evidence_id}"
            )
        try:
            path = runtime.abs_from_rel(str(item.get("stored_rel_path") or ""))
            path.resolve(strict=False).relative_to(case_dir.resolve(strict=False))
        except ValueError as exc:
            raise DnsLogAnalysisNotFound("DNS Evidence path is invalid") from exc
        if not path.is_file():
            raise DnsLogAnalysisNotFound(
                f"DNS Evidence bytes are unavailable: {evidence_id}"
            )
        recorded_size = item.get("size")
        recorded_sha256 = str(item.get("sha256") or "").lower()
        if (
            type(recorded_size) is not int
            or recorded_size < 0
            or re.fullmatch(r"[0-9a-f]{64}", recorded_sha256) is None
        ):
            raise DnsLogAnalysisError(
                f"DNS Evidence metadata is incomplete: {evidence_id}"
            )
        try:
            current_size, current_sha256 = _size_and_sha256(path)
        except OSError as exc:
            raise DnsLogAnalysisNotFound(
                f"DNS Evidence bytes are unavailable: {evidence_id}"
            ) from exc
        if current_size != recorded_size or current_sha256 != recorded_sha256:
            raise DnsLogAnalysisError(
                f"DNS Evidence integrity verification failed: {evidence_id}"
            )
        result.append({"evidence_id": evidence_id, "path": path})
    return result


def _detect_format(lines: tuple[str, ...]) -> str:
    first = next((line.strip() for line in lines if line.strip()), "")
    if not first:
        return "unknown"
    if first.startswith("{"):
        return "jsonl"
    try:
        header = next(csv.reader([first]))
    except csv.Error:
        return "unknown"
    normalized = {_normalize_key(value) for value in header}
    aliases = {
        alias
        for values in _FIELD_ALIASES.values()
        for alias in values
    }
    return "csv" if normalized & aliases else "unknown"


def _iter_records(
    lines: tuple[str, ...],
    *,
    detected_format: str,
):
    if detected_format == "jsonl":
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                yield line_number, None
                continue
            yield line_number, parsed if isinstance(parsed, dict) else None
        return
    if detected_format == "csv":
        try:
            reader = csv.DictReader(lines)
            for line_number, row in enumerate(reader, start=2):
                yield line_number, row
        except csv.Error:
            return


def _normalize_record(
    raw: Any,
    *,
    evidence_id: str,
    line_number: int,
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    normalized = {
        _normalize_key(str(key)): value
        for key, value in raw.items()
        if key is not None
    }
    query_value = _alias_value(normalized, "query_name")
    try:
        query_name = canonical_dns_domain(str(query_value or ""))
    except ValueError:
        return None
    query_type = str(_alias_value(normalized, "query_type") or "UNKNOWN").strip().upper()
    response_code = str(
        _alias_value(normalized, "response_code") or "UNKNOWN"
    ).strip().upper()
    if not _QUERY_TYPE.fullmatch(query_type):
        query_type = "UNKNOWN"
    if not _RESPONSE_CODE.fullmatch(response_code):
        response_code = "UNKNOWN"

    timestamp = _canonical_timestamp(_alias_value(normalized, "timestamp"))
    client_ip = _optional_ipv4(_alias_value(normalized, "client_ip"))
    server_ip = _optional_ipv4(_alias_value(normalized, "server_ip"))
    answers = _canonical_answers(_alias_value(normalized, "answers"))
    return {
        "evidence_id": evidence_id,
        "line_number": line_number,
        "timestamp": timestamp,
        "client_ip": client_ip,
        "server_ip": server_ip,
        "query_name": query_name,
        "query_type": query_type,
        "response_code": response_code,
        "answers": answers,
    }


def _normalize_key(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def _alias_value(record: dict[str, Any], field: str) -> Any:
    for alias in _FIELD_ALIASES[field]:
        value = record.get(alias)
        if value is not None and value != "":
            return value
    return None


def _canonical_timestamp(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def _optional_ipv4(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return str(ipaddress.IPv4Address(text))
    except ipaddress.AddressValueError:
        return None


def _canonical_answers(value: Any) -> list[str]:
    if isinstance(value, list):
        candidates = value
    else:
        text_value = str(value or "").strip()
        if text_value.startswith("["):
            try:
                parsed = json.loads(text_value)
            except json.JSONDecodeError:
                parsed = None
            candidates = parsed if isinstance(parsed, list) else [text_value]
        else:
            candidates = _ANSWER_SPLIT.split(text_value)
    answers: list[str] = []
    seen: set[str] = set()
    for raw in candidates:
        text = str(raw or "").strip().lower().rstrip(".")
        if not text:
            continue
        try:
            canonical = str(ipaddress.IPv4Address(text))
        except ipaddress.AddressValueError:
            try:
                canonical = canonical_dns_domain(text)
            except ValueError:
                continue
        if canonical not in seen:
            answers.append(canonical)
            seen.add(canonical)
        if len(answers) >= MAX_ANSWERS_PER_RECORD:
            break
    return answers


def _matching_hint_ids(
    event: dict[str, Any],
    hints: list[dict[str, str]],
) -> list[str]:
    matched: list[str] = []
    for hint in hints:
        value = hint["value"]
        if hint["kind"] == "domain":
            is_match = value == event["query_name"] or value in event["answers"]
        else:
            is_match = value in {
                event["client_ip"],
                event["server_ip"],
                *event["answers"],
            }
        if is_match:
            matched.append(hint["hint_id"])
    return matched


def _observation_id(evidence_id: str, line_number: int, query_name: str) -> str:
    digest = sha256(
        f"{evidence_id}\0{line_number}\0{query_name}".encode("utf-8")
    ).hexdigest()[:20].upper()
    return f"DNSOBS-{digest}"


def _bounded_counter(counter: Counter[str]) -> dict[str, int]:
    return {
        key: count
        for key, count in sorted(
            counter.items(),
            key=lambda item: (-item[1], item[0]),
        )[:MAX_AGGREGATE_KEYS]
    }


def _size_and_sha256(path: Path) -> tuple[int, str]:
    digest = sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


__all__ = [
    "DNS_LOG_SOURCE_TYPE",
    "MAX_BYTES_PER_EVIDENCE",
    "MAX_EVIDENCE_IDS",
    "MAX_LINES_PER_EVIDENCE",
    "MAX_OBSERVATIONS",
    "MAX_QUERY_HINTS",
    "DnsLogAnalysisError",
    "DnsLogAnalysisNotFound",
    "analyze_dns_logs_scoped",
    "canonical_dns_domain",
    "canonical_dns_ipv4",
]
