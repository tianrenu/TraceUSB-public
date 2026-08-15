import csv
import json
from pathlib import Path
from typing import Any


SUPPORTED_IMPORT_FORMATS = ("csv", "json", "txt")


def load_text(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8-sig")


def load_csv_rows(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as csv_file:
        return list(csv.DictReader(csv_file))


def load_json(path: str | Path) -> Any:
    return json.loads(load_text(path))


def detect_format(path: str | Path, text: str | None = None) -> str:
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix == ".evtx":
        return "evtx"
    if suffix == ".csv":
        return "csv"
    if suffix in {".json", ".jsonl"}:
        return "json"
    if suffix in {".txt", ".log"}:
        return "txt"

    sample = (text if text is not None else load_text(source)).lstrip()
    if not sample:
        return "txt"
    if sample[0] in "[{":
        return "json"
    first_line = sample.splitlines()[0] if sample.splitlines() else ""
    if "," in first_line:
        return "csv"
    return "txt"


def load_csv_rows_from_text(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(text.splitlines()))


def load_json_from_text(text: str) -> Any:
    return json.loads(text)


def preview_rows(rows: list[Any], limit: int = 50) -> dict[str, Any]:
    safe_limit = max(limit, 0)
    return {
        "rows": rows[:safe_limit],
        "row_count": len(rows),
        "truncated": len(rows) > safe_limit,
    }


def build_raw_preview(path: str | Path, limit: int = 50) -> dict[str, Any]:
    text = load_text(path)
    detected_format = detect_format(path, text)
    return build_raw_preview_from_text(text, detected_format, limit=limit)


def build_raw_preview_from_text(
    text: str, detected_format: str | None = None, limit: int = 50
) -> dict[str, Any]:
    resolved_format = detected_format or detect_format("evidence.txt", text)
    if resolved_format == "csv":
        rows = load_csv_rows_from_text(text)
        return {"format": "csv", **preview_rows(rows, limit=limit)}
    if resolved_format == "json":
        parsed = load_json_from_text(text)
        if isinstance(parsed, list):
            return {
                "format": "json",
                "json_type": "list",
                **preview_rows(parsed, limit=limit),
            }
        return {"format": "json", "json_type": type(parsed).__name__, "data": parsed}

    lines = text.splitlines()
    safe_limit = max(limit, 0)
    return {
        "format": "txt",
        "lines": lines[:safe_limit],
        "line_count": len(lines),
        "truncated": len(lines) > safe_limit,
    }
