from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_read import list_audit_events
from app.services.cases import safe_case_dir


def save_audit_log_export(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    audit_events = list_audit_events(runtime, case_id)
    exported_at = datetime.now(timezone.utc).isoformat()
    output_dir = case_dir / "exports" / "audit"
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = uuid4().hex[:8]
    json_path = output_dir / f"audit-log-{timestamp}-{suffix}.json"
    md_path = output_dir / f"audit-log-{timestamp}-{suffix}.md"

    json_payload = {
        "case_id": case_id,
        "exported_at": exported_at,
        "count": len(audit_events),
        "audit_events": audit_events,
    }
    json_path.write_text(
        json.dumps(json_payload, ensure_ascii=False, indent=2, sort_keys=True, default=str),
        encoding="utf-8",
    )
    md_path.write_text(
        _render_audit_markdown(case_id, exported_at, audit_events),
        encoding="utf-8",
    )

    json_sha256 = _sha256_file(json_path)
    md_sha256 = _sha256_file(md_path)
    json_abs_path = str(json_path.resolve())
    md_abs_path = str(md_path.resolve())
    json_rel_path = runtime.rel_to_home(json_path).as_posix()
    md_rel_path = runtime.rel_to_home(md_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "audit.export.saved",
        {
            "case_id": case_id,
            "count": len(audit_events),
            "json_abs_path": json_abs_path,
            "json_rel_path": json_rel_path,
            "json_sha256": json_sha256,
            "md_abs_path": md_abs_path,
            "md_rel_path": md_rel_path,
            "md_sha256": md_sha256,
        },
    )

    return {
        "case_id": case_id,
        "count": len(audit_events),
        "json_abs_path": json_abs_path,
        "json_rel_path": json_rel_path,
        "json_sha256": json_sha256,
        "md_abs_path": md_abs_path,
        "md_rel_path": md_rel_path,
        "md_sha256": md_sha256,
        "audit": {
            "action_type": "audit.export.saved",
            "audit_id": audit_id,
        },
    }


def _render_audit_markdown(
    case_id: str,
    exported_at: str,
    audit_events: list[dict[str, Any]],
) -> str:
    lines = [
        "# TraceUSB Audit Log Export",
        "",
        f"- Case ID: `{_inline(case_id)}`",
        f"- Exported At UTC: `{_inline(exported_at)}`",
        f"- Event Count: {len(audit_events)}",
        "",
        "## Events",
        "",
    ]
    if not audit_events:
        lines.append("暂无 Audit Events。")
    for index, event in enumerate(audit_events, start=1):
        details = event.get("details") if isinstance(event.get("details"), dict) else {}
        lines.extend(
            [
                f"### {index}. {_inline(event.get('action_type'))}",
                "",
                f"- Audit ID: `{_inline(event.get('audit_id'))}`",
                f"- Created At: `{_inline(event.get('created_at'))}`",
                f"- Target: `{_inline(event.get('target'))}`",
                "",
                "```json",
                json.dumps(details, ensure_ascii=False, indent=2, sort_keys=True, default=str),
                "```",
                "",
            ]
        )
    return "\n".join(lines)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inline(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\r", " ").replace("\n", " ").strip()
