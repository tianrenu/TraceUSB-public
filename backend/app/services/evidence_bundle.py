from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.io_paths import canonical_path, io_glob, io_path, io_rglob
from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.case_read import list_evidence
from app.services.case_status import build_case_status
from app.services.cases import safe_case_dir


SCHEMA_VERSION = "traceusb.case_evidence_bundle.v1"

COPIED_ARTIFACT_PATTERNS = (
    "reports/progress-notes/*.md",
    "reports/final-drafts/*.md",
    "reports/final-drafts/*.docx",
    "reports/final-drafts/*.pdf",
    "reports/request-packs/*.md",
    "reports/request-packs/*.json",
    "exports/audit/*.json",
    "exports/audit/*.md",
    "derived/**/*.json",
    "ai/context/*.json",
    "recovery/blocker-links/*.json",
)

SIDE_EFFECTS = {
    "writes_files": True,
    "writes_audit": True,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}

_CREDENTIAL_PATH_RE = re.compile(
    r"(?i)(^|[/\\._-])("
    r"\.env|local\.env|secret|token|password|passwd|private[-_]?key|"
    r"apikey|api[-_]?key"
    r")($|[/\\._-])"
)
_CONFIG_PATH_RE = re.compile(r"(?i)(^|[/\\.])config($|[/\\.])")
_CREDENTIAL_CONTENT_RE = re.compile(
    r"(?i)\b("
    r"MiniMax_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|"
    r"api[-_]?key|token|password|passwd|pwd|secret|client[-_]?secret"
    r")\b\s*[:=]\s*\S+"
)
_EVIDENCE_ID_RE = re.compile(r"\bEV-[A-Za-z0-9_-]+\b")


class EvidenceBundleHygieneError(ValueError):
    """Raised when a candidate bundle artifact violates credential hygiene."""


class EvidenceBundleLimitError(ValueError):
    """Raised before writes when an optional Runtime export bound is exceeded."""

    def __init__(self, code: str, *, actual: int, limit: int):
        super().__init__(f"Evidence Bundle resource limit exceeded: {code}.")
        self.code = code
        self.actual = actual
        self.limit = limit


def save_case_evidence_bundle(
    runtime: RuntimePaths,
    case_id: str,
    *,
    max_copied_bytes: int | None = None,
    max_item_count: int | None = None,
    max_manifest_bytes: int | None = None,
) -> dict[str, Any]:
    _validate_optional_limit("max_copied_bytes", max_copied_bytes)
    _validate_optional_limit("max_item_count", max_item_count)
    _validate_optional_limit("max_manifest_bytes", max_manifest_bytes)
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not io_path(case_dir).is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not io_path(db_path).is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    created_at = datetime.now(timezone.utc).isoformat()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bundle_id = f"BUNDLE-{timestamp}-{uuid4().hex[:8]}"
    bundle_dir = case_dir / "exports" / "bundles" / bundle_id
    case_status = build_case_status(runtime, case_id)
    copied_paths = _collect_copied_paths(case_dir)
    manifest_only_items = _collect_manifest_only_evidence_items(runtime, case_id)
    _enforce_limit(
        "bundle_copied_bytes_limit_exceeded",
        actual=sum(io_path(path).stat().st_size for path in copied_paths),
        limit=max_copied_bytes,
    )
    _enforce_limit(
        "bundle_item_count_limit_exceeded",
        actual=len(copied_paths) + len(manifest_only_items),
        limit=max_item_count,
    )
    copied_items = _collect_copied_items(
        runtime,
        case_dir,
        case_id,
        copied_paths=copied_paths,
    )
    items = _assign_item_ids([*copied_items, *manifest_only_items])
    _run_hygiene_gate(runtime, case_dir, items)
    manifest_payload = _build_manifest_payload(
        case_id=case_id,
        bundle_id=bundle_id,
        created_at=created_at,
        case_status=case_status,
        items=items,
    )
    manifest_json_text = (
        json.dumps(manifest_payload, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    )
    manifest_md_text = _render_manifest_markdown(manifest_payload)
    _enforce_limit(
        "bundle_manifest_bytes_limit_exceeded",
        actual=(
            len(manifest_json_text.encode("utf-8"))
            + len(manifest_md_text.encode("utf-8"))
        ),
        limit=max_manifest_bytes,
    )

    artifact_root = bundle_dir / "artifacts"
    for item in items:
        if item["inclusion"] != "copied":
            continue
        source_path = Path(item["source_abs_path"])
        target_path = bundle_dir / item["bundle_rel_path"]
        io_path(target_path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(io_path(source_path), io_path(target_path))

    manifest_json_path = bundle_dir / "manifest.json"
    manifest_md_path = bundle_dir / "manifest.md"
    zip_path = bundle_dir / "case-evidence-bundle.zip"
    io_path(manifest_json_path).parent.mkdir(parents=True, exist_ok=True)
    io_path(manifest_json_path).write_text(
        manifest_json_text,
        encoding="utf-8",
    )
    io_path(manifest_md_path).write_text(
        manifest_md_text,
        encoding="utf-8",
    )
    _write_zip(zip_path, bundle_dir, artifact_root, manifest_json_path, manifest_md_path)

    manifest_json_sha256 = _sha256_file(manifest_json_path)
    manifest_md_sha256 = _sha256_file(manifest_md_path)
    zip_sha256 = _sha256_file(zip_path)
    bundle_dir_abs = str(bundle_dir.resolve())
    bundle_dir_rel = runtime.rel_to_home(bundle_dir).as_posix()
    manifest_json_abs = str(manifest_json_path.resolve())
    manifest_json_rel = runtime.rel_to_home(manifest_json_path).as_posix()
    manifest_md_abs = str(manifest_md_path.resolve())
    manifest_md_rel = runtime.rel_to_home(manifest_md_path).as_posix()
    zip_abs = str(zip_path.resolve())
    zip_rel = runtime.rel_to_home(zip_path).as_posix()
    included_file_count = sum(1 for item in items if item["inclusion"] == "copied")
    manifest_only_count = sum(1 for item in items if item["inclusion"] == "manifest_only")

    audit_id = append_audit_event(
        case_dir,
        "export.bundle.saved",
        {
            "case_id": case_id,
            "bundle_id": bundle_id,
            "bundle_dir_abs_path": bundle_dir_abs,
            "bundle_dir_rel_path": bundle_dir_rel,
            "manifest_json_abs_path": manifest_json_abs,
            "manifest_json_rel_path": manifest_json_rel,
            "manifest_json_sha256": manifest_json_sha256,
            "manifest_md_abs_path": manifest_md_abs,
            "manifest_md_rel_path": manifest_md_rel,
            "manifest_md_sha256": manifest_md_sha256,
            "zip_abs_path": zip_abs,
            "zip_rel_path": zip_rel,
            "zip_sha256": zip_sha256,
            "included_file_count": included_file_count,
            "manifest_only_count": manifest_only_count,
        },
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "bundle_id": bundle_id,
        "created_at": created_at,
        "bundle_dir_abs_path": bundle_dir_abs,
        "bundle_dir_rel_path": bundle_dir_rel,
        "manifest_json_abs_path": manifest_json_abs,
        "manifest_json_rel_path": manifest_json_rel,
        "manifest_json_sha256": manifest_json_sha256,
        "manifest_md_abs_path": manifest_md_abs,
        "manifest_md_rel_path": manifest_md_rel,
        "manifest_md_sha256": manifest_md_sha256,
        "zip_abs_path": zip_abs,
        "zip_rel_path": zip_rel,
        "zip_sha256": zip_sha256,
        "included_file_count": included_file_count,
        "manifest_only_count": manifest_only_count,
        "items": items,
        "warnings": [],
        "side_effects": SIDE_EFFECTS,
        "audit": {
            "action_type": "export.bundle.saved",
            "audit_id": audit_id,
        },
    }


def _collect_copied_items(
    runtime: RuntimePaths,
    case_dir: Path,
    case_id: str,
    *,
    copied_paths: list[Path] | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for resolved in copied_paths or _collect_copied_paths(case_dir):
        rel_path = runtime.rel_to_home(resolved).as_posix()
        case_local_rel = resolved.relative_to(case_dir).as_posix()
        items.append(
            {
                "item_id": "",
                "category": _category_for_case_local_path(case_local_rel),
                "label": _label_for_case_local_path(case_local_rel),
                "source_rel_path": rel_path,
                "source_abs_path": str(resolved),
                "bundle_rel_path": f"artifacts/{case_local_rel}",
                "size": io_path(resolved).stat().st_size,
                "sha256": _sha256_file(resolved),
                "inclusion": "copied",
                "evidence_ids": _extract_evidence_ids_from_file(resolved),
                "advisory": False,
                "confirmed_fact": False,
            }
        )
    return items


def _collect_copied_paths(case_dir: Path) -> list[Path]:
    seen: set[Path] = set()
    paths: list[Path] = []
    for pattern in COPIED_ARTIFACT_PATTERNS:
        for path in sorted(io_glob(case_dir, pattern)):
            if not io_path(path).is_file():
                continue
            resolved = canonical_path(path)
            if resolved in seen:
                continue
            seen.add(resolved)
            paths.append(resolved)
    return paths


def _validate_optional_limit(name: str, value: int | None) -> None:
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError(f"{name} must be a non-negative integer or None.")


def _enforce_limit(code: str, *, actual: int, limit: int | None) -> None:
    if limit is not None and actual > limit:
        raise EvidenceBundleLimitError(code, actual=actual, limit=limit)


def _collect_manifest_only_evidence_items(
    runtime: RuntimePaths,
    case_id: str,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for evidence in list_evidence(runtime, case_id):
        stored_rel_path = str(evidence.get("stored_rel_path") or "")
        if not stored_rel_path:
            continue
        stored_abs_path = str(evidence.get("stored_abs_path") or "")
        path = Path(stored_abs_path)
        size = int(
            evidence.get("size")
            or (io_path(path).stat().st_size if io_path(path).is_file() else 0)
        )
        sha256 = str(
            evidence.get("sha256")
            or (_sha256_file(path) if io_path(path).is_file() else "")
        )
        items.append(
            {
                "item_id": "",
                "category": "raw_evidence",
                "label": f"Raw Evidence {evidence.get('evidence_id')}",
                "source_rel_path": stored_rel_path,
                "source_abs_path": stored_abs_path,
                "bundle_rel_path": "",
                "size": size,
                "sha256": sha256,
                "inclusion": "manifest_only",
                "evidence_ids": [str(evidence.get("evidence_id"))],
                "advisory": False,
                "confirmed_fact": False,
                "source_type": str(evidence.get("source_type") or ""),
                "original_filename": str(evidence.get("original_filename") or ""),
            }
        )
    return items


def _assign_item_ids(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {**item, "item_id": f"BITEM-{index:03d}"}
        for index, item in enumerate(items, start=1)
    ]


def _run_hygiene_gate(
    runtime: RuntimePaths,
    case_dir: Path,
    items: list[dict[str, Any]],
) -> None:
    for item in items:
        rel_path = str(item.get("source_rel_path") or "")
        if not rel_path:
            raise EvidenceBundleHygieneError("Credential hygiene failed: empty source path.")
        try:
            abs_path = canonical_path(runtime.abs_from_rel(rel_path))
            abs_path.relative_to(case_dir)
        except ValueError as exc:
            raise EvidenceBundleHygieneError(
                "Credential hygiene failed: non-case-local artifact."
            ) from exc
        normalized_rel = rel_path.replace("\\", "/")
        if _is_credential_like_path(normalized_rel):
            raise EvidenceBundleHygieneError(
                "Credential hygiene failed: credential-like artifact path."
            )
        if item.get("inclusion") == "copied":
            _scan_file_content_for_credentials(abs_path)


def _is_credential_like_path(normalized_rel_path: str) -> bool:
    return bool(
        _CONFIG_PATH_RE.search(normalized_rel_path)
        or _CREDENTIAL_PATH_RE.search(normalized_rel_path)
    )


def _scan_file_content_for_credentials(path: Path) -> None:
    if io_path(path).stat().st_size > 2 * 1024 * 1024:
        return
    try:
        text = io_path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        raise EvidenceBundleHygieneError(
            "Credential hygiene failed: artifact could not be read."
        ) from exc
    if _CREDENTIAL_CONTENT_RE.search(text):
        raise EvidenceBundleHygieneError(
            "Credential hygiene failed: credential-like assignment in artifact."
        )


def _build_manifest_payload(
    *,
    case_id: str,
    bundle_id: str,
    created_at: str,
    case_status: dict[str, Any],
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "bundle_id": bundle_id,
        "created_at": created_at,
        "case": case_status.get("case", {}),
        "summary_counts": case_status.get("summary_counts", {}),
        "items": items,
        "hygiene": {
            "passed": True,
            "checked_item_count": len(items),
            "blocked_reasons": [],
        },
        "side_effects": SIDE_EFFECTS,
    }


def _render_manifest_markdown(manifest: dict[str, Any]) -> str:
    lines = [
        "# TraceUSB Case Evidence Bundle",
        "",
        "## Summary",
        "",
        f"- Case ID: `{_inline(manifest['case_id'])}`",
        f"- Bundle ID: `{_inline(manifest['bundle_id'])}`",
        f"- Created At UTC: `{_inline(manifest['created_at'])}`",
        f"- Item Count: {len(manifest['items'])}",
        f"- Hygiene Passed: `{manifest['hygiene']['passed']}`",
        "",
        "## Items",
        "",
        "| Item ID | Category | Inclusion | Source Rel Path | Bundle Rel Path | SHA256 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in manifest["items"]:
        lines.append(
            "| "
            f"{_cell(item.get('item_id'))} | "
            f"{_cell(item.get('category'))} | "
            f"{_cell(item.get('inclusion'))} | "
            f"{_cell(item.get('source_rel_path'))} | "
            f"{_cell(item.get('bundle_rel_path'))} | "
            f"{_cell(item.get('sha256'))} |"
        )
    lines.extend(
        [
            "",
            "## Boundary",
            "",
            "- Deterministic case-local export.",
            "- No LLM call.",
            "- No command execution.",
            "- No Graph / Task / EvidenceRecord / Command write.",
            "- No confirmed fact creation.",
            "- Raw Evidence defaults to manifest_only.",
            "",
            "<!-- end-of-case-evidence-bundle -->",
            "",
        ]
    )
    return "\n".join(lines)


def _write_zip(
    zip_path: Path,
    bundle_dir: Path,
    artifact_root: Path,
    manifest_json_path: Path,
    manifest_md_path: Path,
) -> None:
    with zipfile.ZipFile(io_path(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(io_path(manifest_json_path), "manifest.json")
        archive.write(io_path(manifest_md_path), "manifest.md")
        if io_path(artifact_root).is_dir():
            for path in sorted(io_rglob(artifact_root, "*")):
                if io_path(path).is_file():
                    archive.write(io_path(path), path.relative_to(bundle_dir).as_posix())


def _category_for_case_local_path(case_local_rel: str) -> str:
    if case_local_rel.startswith("reports/final-drafts/") and case_local_rel.endswith(".pdf"):
        return "final_report_pdf"
    if case_local_rel.startswith("reports/final-drafts/") and case_local_rel.endswith(".docx"):
        return "final_report_docx"
    if case_local_rel.startswith("reports/final-drafts/"):
        return "final_report_markdown"
    if case_local_rel.startswith("reports/progress-notes/"):
        return "progress_note"
    if case_local_rel.startswith("reports/request-packs/"):
        return "customer_request_pack"
    if case_local_rel.startswith("exports/audit/"):
        return "audit_export"
    if case_local_rel.startswith("derived/"):
        return "derived_artifact"
    if case_local_rel.startswith("ai/context/"):
        return "ai_context"
    if case_local_rel.startswith("recovery/blocker-links/"):
        return "blocker_recovery_link"
    return "case_artifact"


def _label_for_case_local_path(case_local_rel: str) -> str:
    category = _category_for_case_local_path(case_local_rel)
    labels = {
        "final_report_pdf": "Final Report Draft PDF",
        "final_report_docx": "Final Report Draft DOCX",
        "final_report_markdown": "Final Report Draft Markdown",
        "progress_note": "Progress Note",
        "customer_request_pack": "Customer Request Pack",
        "audit_export": "Audit Log Export",
        "derived_artifact": "Derived Analysis Artifact",
        "ai_context": "AI Context Packet",
        "blocker_recovery_link": "Blocker Recovery Link",
    }
    return labels.get(category, "Case Artifact")


def _extract_evidence_ids_from_file(path: Path) -> list[str]:
    if io_path(path).stat().st_size > 2 * 1024 * 1024:
        return []
    try:
        text = io_path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    return _ordered_unique(_EVIDENCE_ID_RE.findall(text))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with io_path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inline(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def _cell(value: Any) -> str:
    return _inline(value).replace("|", "\\|")


def _ordered_unique(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result
