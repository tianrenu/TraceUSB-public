from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import stat
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, BinaryIO
from uuid import uuid4

from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.services.ai_context import list_agent_loop_contexts
from app.services.audit import append_audit_event
from app.services.case_archive import (
    ARCHIVE_ZIP_NAME,
    MAX_ARCHIVE_COMPRESSION_RATIO,
    MAX_ARCHIVE_TOTAL_BYTES,
    SCHEMA_VERSION as CASE_ARCHIVE_SCHEMA_VERSION,
    export_case_archive,
    restore_case_archive,
)
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_case,
    read_graph,
)
from app.services.case_findings import build_case_findings
from app.services.case_graph import filter_graph_to_verified_claim_authority
from app.services.case_status import build_case_status
from app.services.cases import safe_case_dir, validate_case_id
from app.services.investigation_claims import (
    confirmed_claim_authority_summary,
    report_confirmed_inputs,
    verified_claim_projections_for_case,
)
from app.services.investigation_review import build_investigation_review
from app.services.investigation_store import SQLiteRuntimeProjectionStore


SCHEMA_VERSION = "traceusb.investigation_handoff.v1"
LIST_SCHEMA_VERSION = "traceusb.investigation_handoff.list.v2"
RESTORE_SCHEMA_VERSION = "traceusb.investigation_handoff.restore.v1"
TRACEUSB_VERSION = "0.1.0"
HANDOFF_ZIP_NAME = "investigation-handoff.zip"
MAX_OPEN_SNAPSHOT_BYTES = 32 * 1024 * 1024
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
MAX_README_BYTES = 1024 * 1024
MAX_HANDOFF_TOTAL_BYTES = MAX_ARCHIVE_TOTAL_BYTES + 64 * 1024 * 1024
MAX_HANDOFF_ENTRY_COUNT = 7
MAX_HISTORY_LIMIT = 100
DEFAULT_HISTORY_LIMIT = 20
MAX_RUN_HISTORY_ITEMS = 50

_HANDOFF_ID_RE = re.compile(
    r"^IHO-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$"
)
_PROVIDER_SECRET_ASSIGNMENT_RE = re.compile(
    r"""(?ix)\b(
        MiniMax_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|client[-_]?secret
    )\b\s*[:=]\s*(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s;,]+)"""
)
_PROVIDER_SECRET_NAME_RE = re.compile(
    r"(?i)\b(?:MiniMax_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY)\b"
)
_ABSOLUTE_METADATA_KEYS = {
    "abs_path",
    "archive_dir_abs_path",
    "case_dir_abs",
    "cwd_abs",
    "manifest_json_abs_path",
    "manifest_md_abs_path",
    "source_abs_path",
    "stored_abs_path",
    "stderr_abs_path",
    "stdout_abs_path",
    "traceusb_home_abs",
    "zip_abs_path",
}
_ZIP_MEMBER_PATHS = {
    "manifest.json",
    "README.zh-CN.md",
    "README.en-US.md",
    "open/case-snapshot.json",
    "traceusb/case-archive-manifest.json",
    "traceusb/case-archive-manifest.md",
    "traceusb/case-archive.zip",
}
_COMPONENT_SPECS = {
    "readme_zh": (
        "operator_guide_zh_cn",
        "README.zh-CN.md",
        "text/markdown; charset=utf-8",
    ),
    "readme_en": (
        "operator_guide_en_us",
        "README.en-US.md",
        "text/markdown; charset=utf-8",
    ),
    "snapshot_json": (
        "open_case_snapshot",
        "open/case-snapshot.json",
        "application/json",
    ),
    "case_archive_manifest_json": (
        "case_archive_manifest_json",
        "traceusb/case-archive-manifest.json",
        "application/json",
    ),
    "case_archive_manifest_md": (
        "case_archive_manifest_markdown",
        "traceusb/case-archive-manifest.md",
        "text/markdown; charset=utf-8",
    ),
    "case_archive_zip": (
        "restorable_case_archive",
        "traceusb/case-archive.zip",
        "application/zip",
    ),
}
_DOWNLOAD_ARTIFACTS = {
    "manifest_json": ("manifest.json", "application/json"),
    "snapshot_json": ("case-snapshot.json", "application/json"),
    "readme_zh": ("README.zh-CN.md", "text/markdown; charset=utf-8"),
    "readme_en": ("README.en-US.md", "text/markdown; charset=utf-8"),
    "zip": (HANDOFF_ZIP_NAME, "application/zip"),
}

SIDE_EFFECTS_EXPORT = {
    "writes_files": True,
    "writes_audit": True,
    "writes_case_db": False,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}
SIDE_EFFECTS_LIST = {
    "writes_files": False,
    "writes_audit": False,
    "writes_case_db": False,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}
SIDE_EFFECTS_RESTORE = {
    "writes_files": True,
    "writes_audit": True,
    "writes_case_db": True,
    "writes_graph": False,
    "writes_tasks": False,
    "writes_evidence_record": False,
    "writes_command": False,
    "calls_llm": False,
    "executes_commands": False,
    "creates_confirmed_fact": False,
}


class InvestigationHandoffError(ValueError):
    """Raised when a Handoff cannot be created or trusted."""


class InvestigationHandoffHygieneError(InvestigationHandoffError):
    """Raised before publication when Handoff control data leaks system secrets."""


class InvestigationHandoffIntegrityError(InvestigationHandoffError):
    """Raised when a stored or uploaded Handoff fails integrity verification."""


class InvestigationHandoffAuthorityError(InvestigationHandoffError):
    """Raised when a stored Handoff has no unique source-Case Audit authority."""


def export_investigation_handoff(
    runtime: RuntimePaths,
    case_id: str,
) -> dict[str, Any]:
    case_dir = _require_case(runtime, case_id)
    created_at = datetime.now(timezone.utc).isoformat()
    handoff_id = _new_handoff_id()
    secret_values = get_minimax_api_key_values(runtime.config_dir)

    # Preflight the largest generated control file before the existing Case
    # Archive exporter introduces its own valid, append-only side effect.
    preflight_snapshot = _build_open_snapshot(
        runtime,
        case_id,
        handoff_id=handoff_id,
        created_at=created_at,
        case_archive=None,
    )
    _encode_snapshot(preflight_snapshot, secret_values=secret_values)

    case_archive = export_case_archive(runtime, case_id)
    snapshot = _build_open_snapshot(
        runtime,
        case_id,
        handoff_id=handoff_id,
        created_at=created_at,
        case_archive=case_archive,
    )
    snapshot_bytes = _encode_snapshot(snapshot, secret_values=secret_values)
    readme_zh = _render_readme_zh(snapshot, case_archive)
    readme_en = _render_readme_en(snapshot, case_archive)
    _assert_control_payload_hygiene(
        [snapshot_bytes, readme_zh.encode("utf-8"), readme_en.encode("utf-8")],
        secret_values,
    )

    handoff_root = _handoff_root(runtime, case_id)
    handoff_root.mkdir(parents=True, exist_ok=True)
    staging = handoff_root / f".{handoff_id}.tmp-{uuid4().hex[:8]}"
    final_dir = handoff_root / handoff_id
    if final_dir.exists():
        raise InvestigationHandoffError("Handoff snapshot already exists.")
    staging.mkdir(parents=False)

    try:
        snapshot_path = staging / "case-snapshot.json"
        readme_zh_path = staging / "README.zh-CN.md"
        readme_en_path = staging / "README.en-US.md"
        manifest_path = staging / "manifest.json"
        zip_path = staging / HANDOFF_ZIP_NAME

        snapshot_path.write_bytes(snapshot_bytes)
        readme_zh_path.write_text(
            readme_zh,
            encoding="utf-8",
            newline="\n",
        )
        readme_en_path.write_text(
            readme_en,
            encoding="utf-8",
            newline="\n",
        )

        components = [
            _component(
                "readme_zh",
                readme_zh_path,
            ),
            _component(
                "readme_en",
                readme_en_path,
            ),
            _component(
                "snapshot_json",
                snapshot_path,
            ),
            _component(
                "case_archive_manifest_json",
                Path(str(case_archive["manifest_json_abs_path"])),
            ),
            _component(
                "case_archive_manifest_md",
                Path(str(case_archive["manifest_md_abs_path"])),
            ),
            _component(
                "case_archive_zip",
                Path(str(case_archive["zip_abs_path"])),
            ),
        ]
        archive_manifest = _read_json_file(
            Path(str(case_archive["manifest_json_abs_path"])),
            max_bytes=MAX_MANIFEST_BYTES,
        )
        manifest = _build_manifest(
            handoff_id=handoff_id,
            case_id=case_id,
            created_at=created_at,
            components=components,
            snapshot=snapshot,
            case_archive=case_archive,
            archive_manifest=archive_manifest,
        )
        manifest_bytes = _json_bytes(manifest)
        if len(manifest_bytes) > MAX_MANIFEST_BYTES:
            raise InvestigationHandoffError(
                "Handoff manifest exceeds maximum supported size."
            )
        _assert_control_payload_hygiene(
            [manifest_bytes],
            secret_values,
        )
        manifest_path.write_bytes(manifest_bytes)

        _write_handoff_zip(
            zip_path,
            manifest_path=manifest_path,
            readme_zh_path=readme_zh_path,
            readme_en_path=readme_en_path,
            snapshot_path=snapshot_path,
            case_archive=case_archive,
        )
        _validate_handoff_zip(
            zip_path,
            expected_case_id=case_id,
            expected_handoff_id=handoff_id,
        )
        manifest_sha256 = _sha256_file(manifest_path)
        snapshot_sha256 = _sha256_file(snapshot_path)
        readme_zh_sha256 = _sha256_file(readme_zh_path)
        readme_en_sha256 = _sha256_file(readme_en_path)
        zip_sha256 = _sha256_file(zip_path)
        zip_size = zip_path.stat().st_size
        staging.replace(final_dir)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    manifest_path = final_dir / "manifest.json"
    snapshot_path = final_dir / "case-snapshot.json"
    readme_zh_path = final_dir / "README.zh-CN.md"
    readme_en_path = final_dir / "README.en-US.md"
    zip_path = final_dir / HANDOFF_ZIP_NAME
    handoff_dir_rel = runtime.rel_to_home(final_dir).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "investigation.handoff.exported",
        {
            "case_id": case_id,
            "handoff_id": handoff_id,
            "handoff_dir_rel_path": handoff_dir_rel,
            "manifest_json_rel_path": runtime.rel_to_home(
                manifest_path
            ).as_posix(),
            "manifest_json_sha256": manifest_sha256,
            "snapshot_json_rel_path": runtime.rel_to_home(
                snapshot_path
            ).as_posix(),
            "snapshot_json_sha256": snapshot_sha256,
            "readme_zh_rel_path": runtime.rel_to_home(readme_zh_path).as_posix(),
            "readme_zh_sha256": readme_zh_sha256,
            "readme_en_rel_path": runtime.rel_to_home(readme_en_path).as_posix(),
            "readme_en_sha256": readme_en_sha256,
            "zip_rel_path": runtime.rel_to_home(zip_path).as_posix(),
            "zip_sha256": zip_sha256,
            "zip_size": zip_size,
            "case_archive_id": case_archive["archive_id"],
            "case_archive_zip_sha256": case_archive["zip_sha256"],
            "case_archive_file_count": case_archive["file_count"],
            "case_archive_total_bytes": case_archive["total_bytes"],
        },
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "handoff_id": handoff_id,
        "created_at": created_at,
        "handoff_dir_abs_path": str(final_dir.resolve()),
        "handoff_dir_rel_path": handoff_dir_rel,
        "manifest_json_abs_path": str(manifest_path.resolve()),
        "manifest_json_rel_path": runtime.rel_to_home(
            manifest_path
        ).as_posix(),
        "manifest_json_sha256": manifest_sha256,
        "snapshot_json_abs_path": str(snapshot_path.resolve()),
        "snapshot_json_rel_path": runtime.rel_to_home(
            snapshot_path
        ).as_posix(),
        "snapshot_json_sha256": snapshot_sha256,
        "readme_zh_abs_path": str(readme_zh_path.resolve()),
        "readme_zh_rel_path": runtime.rel_to_home(readme_zh_path).as_posix(),
        "readme_zh_sha256": readme_zh_sha256,
        "readme_en_abs_path": str(readme_en_path.resolve()),
        "readme_en_rel_path": runtime.rel_to_home(readme_en_path).as_posix(),
        "readme_en_sha256": readme_en_sha256,
        "zip_abs_path": str(zip_path.resolve()),
        "zip_rel_path": runtime.rel_to_home(zip_path).as_posix(),
        "zip_sha256": zip_sha256,
        "zip_size": zip_size,
        "component_count": len(components),
        "case_archive": {
            "archive_id": case_archive["archive_id"],
            "schema_version": case_archive["schema_version"],
            "zip_sha256": case_archive["zip_sha256"],
            "file_count": case_archive["file_count"],
            "total_bytes": case_archive["total_bytes"],
        },
        "open_snapshot_summary": snapshot["summary"],
        "warnings": snapshot["warnings"],
        "side_effects": dict(SIDE_EFFECTS_EXPORT),
        "audit": {
            "action_type": "investigation.handoff.exported",
            "audit_id": audit_id,
        },
    }


def list_investigation_handoffs(
    runtime: RuntimePaths,
    case_id: str,
    *,
    limit: int = DEFAULT_HISTORY_LIMIT,
) -> dict[str, Any]:
    _require_case(runtime, case_id)
    if type(limit) is not int or not 1 <= limit <= MAX_HISTORY_LIMIT:
        raise ValueError("Handoff history limit must be between 1 and 100.")
    root = _handoff_root(runtime, case_id)
    audit_index = _handoff_audit_index(runtime, case_id)
    items: list[dict[str, Any]] = []
    skipped_entry_count = 0
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                skipped_entry_count += 1
                continue
            if _HANDOFF_ID_RE.fullmatch(child.name) is None:
                skipped_entry_count += 1
                continue
            items.append(
                _list_handoff_item(
                    runtime,
                    case_id,
                    root,
                    child,
                    audit_index.get(child.name, []),
                )
            )
    items.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            str(item.get("handoff_id") or ""),
        ),
        reverse=True,
    )
    total = len(items)
    returned = items[:limit]
    return {
        "schema_version": LIST_SCHEMA_VERSION,
        "case_id": case_id,
        "handoff_root_abs_path": str(root.resolve()),
        "handoff_root_rel_path": runtime.rel_to_home(root).as_posix(),
        "limit": limit,
        "total": total,
        "returned": len(returned),
        "truncated": total > len(returned),
        "skipped_entry_count": skipped_entry_count,
        "handoffs": returned,
        "side_effects": dict(SIDE_EFFECTS_LIST),
    }


def resolve_investigation_handoff_download(
    runtime: RuntimePaths,
    case_id: str,
    handoff_id: str,
    artifact: str,
    *,
    include_open_handle: bool = False,
) -> dict[str, Any]:
    _require_case(runtime, case_id)
    _assert_handoff_id(handoff_id)
    if artifact not in _DOWNLOAD_ARTIFACTS:
        raise ValueError("Unsupported Handoff download artifact.")
    root = _handoff_root(runtime, case_id)
    handoff_dir = (root / handoff_id).resolve()
    _assert_direct_child(root, handoff_dir)
    if not handoff_dir.is_dir():
        raise FileNotFoundError(f"Handoff snapshot not found: {handoff_id}")
    _reject_link_or_reparse(handoff_dir)

    manifest_path = handoff_dir / "manifest.json"
    manifest = _read_json_file(manifest_path, max_bytes=MAX_MANIFEST_BYTES)
    _validate_manifest_identity(
        manifest,
        expected_case_id=case_id,
        expected_handoff_id=handoff_id,
    )
    audits = _handoff_audit_index(runtime, case_id).get(handoff_id, [])
    if len(audits) != 1:
        raise InvestigationHandoffAuthorityError(
            "Handoff download requires exactly one source-Case Audit authority."
        )
    audit_details = audits[0].get("details")
    if not isinstance(audit_details, dict):
        raise InvestigationHandoffAuthorityError(
            "Handoff Audit authority is invalid."
        )

    filename, media_type = _DOWNLOAD_ARTIFACTS[artifact]
    path = handoff_dir / filename
    if not path.is_file():
        raise FileNotFoundError(f"Handoff artifact not found: {artifact}")
    _reject_link_or_reparse(path)
    expected_sha = _expected_download_sha256(
        artifact,
        manifest,
        audit_details,
    )
    open_handle: BinaryIO | None = None
    try:
        if include_open_handle:
            # The caller that needs to inspect the ZIP receives the exact
            # handle used for the authority hash.  It can then read bounded
            # members without reopening a path that may have been replaced.
            open_handle = path.open("rb")
            actual_sha = _sha256_stream(open_handle)
            open_handle.seek(0)
        else:
            actual_sha = _sha256_file(path)
        if actual_sha != expected_sha:
            raise InvestigationHandoffIntegrityError(
                "Handoff artifact SHA256 does not match its authority."
            )
        result = {
            "path": path,
            "filename": filename,
            "media_type": media_type,
            "sha256": actual_sha,
        }
        if open_handle is not None:
            result["handle"] = open_handle
            open_handle = None
        return result
    finally:
        if open_handle is not None:
            open_handle.close()


def restore_investigation_handoff(
    runtime: RuntimePaths,
    handoff_file: BinaryIO,
    filename: str,
) -> dict[str, Any]:
    restore_id = f"IHR-{uuid4().hex[:8]}"
    temp_root = runtime.traceusb_home / "_rt" / restore_id
    temp_root.mkdir(parents=True, exist_ok=False)
    staged_zip = temp_root / _safe_upload_filename(filename)
    try:
        _stream_to_file(
            handoff_file,
            staged_zip,
            max_bytes=MAX_HANDOFF_TOTAL_BYTES,
        )
        outer_sha256 = _sha256_file(staged_zip)
        manifest = _validate_handoff_zip(staged_zip)
        case_id = str(manifest["case_id"])
        handoff_id = str(manifest["handoff_id"])
        with zipfile.ZipFile(staged_zip) as archive:
            with archive.open("traceusb/case-archive.zip", "r") as nested:
                restored = restore_case_archive(
                    runtime,
                    nested,
                    ARCHIVE_ZIP_NAME,
                )

        case_dir = safe_case_dir(runtime, case_id)
        audit_id = append_audit_event(
            case_dir,
            "investigation.handoff.restored",
            {
                "case_id": case_id,
                "handoff_id": handoff_id,
                "handoff_zip_sha256": outer_sha256,
                "source_case_archive_id": manifest["case_archive"][
                    "archive_id"
                ],
                "restored_case_dir_rel": restored["restored_case_dir_rel"],
                "verified_file_count": restored["verified_file_count"],
            },
        )
        return {
            "schema_version": RESTORE_SCHEMA_VERSION,
            "case_id": case_id,
            "handoff_id": handoff_id,
            "handoff_zip_sha256": outer_sha256,
            "restored_case_dir_abs": restored["restored_case_dir_abs"],
            "restored_case_dir_rel": restored["restored_case_dir_rel"],
            "verified_file_count": restored["verified_file_count"],
            "path_rewrite_counts": restored["path_rewrite_counts"],
            "case_archive_restore_audit": restored["audit"],
            "audit": {
                "action_type": "investigation.handoff.restored",
                "audit_id": audit_id,
            },
            "warnings": [
                (
                    "The portable open projection may be bounded; the restored "
                    "Case Archive is the complete same-version authority."
                )
            ],
            "side_effects": dict(SIDE_EFFECTS_RESTORE),
        }
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


def _build_open_snapshot(
    runtime: RuntimePaths,
    case_id: str,
    *,
    handoff_id: str,
    created_at: str,
    case_archive: dict[str, Any] | None,
) -> dict[str, Any]:
    case = read_case(runtime, case_id)
    status = build_case_status(runtime, case_id)
    graph = read_graph(runtime, case_id)
    evidence = list_evidence(runtime, case_id)
    tasks = list_tasks(runtime, case_id)
    commands = list_commands(runtime, case_id)
    audits = list_audit_events(runtime, case_id)
    review, review_warnings = build_investigation_review(
        runtime,
        case_id,
        f"{handoff_id}-REVIEW",
        created_at,
    )
    store = SQLiteRuntimeProjectionStore(runtime)
    claims = report_confirmed_inputs(
        verified_claim_projections_for_case(
            runtime,
            store,
            case_id=case_id,
        ),
        expected_case_id=case_id,
        expected_runtime=runtime,
    )
    claim_authority = confirmed_claim_authority_summary(claims)
    graph = filter_graph_to_verified_claim_authority(
        graph,
        claims,
        expected_case_id=case_id,
        runtime=runtime,
    )
    case_findings = build_case_findings(runtime, case_id)
    advisory_findings = [
        {
            "finding_id": item.get("finding_id"),
            "claim_id": item.get("claim_id"),
            "text": item.get("text"),
            "finding": item.get("finding"),
            "evidence_refs": list(item.get("evidence_refs") or []),
            "source_tool_call_ids": list(item.get("source_tool_call_ids") or []),
            "audit_id": item.get("audit_id"),
            "report_surface": item.get("report_surface"),
            "advisory": True,
            "confirmed_fact": False,
        }
        for item in case_findings.get("findings", [])
        if item.get("advisory") is True and item.get("confirmed_fact") is not True
    ]
    advisory_claim_ids = sorted(
        {
            str(item.get("claim_id") or "")
            for item in advisory_findings
            if str(item.get("claim_id") or "")
        }
    )
    advisory_evidence_ids = sorted(
        {
            str(evidence_id)
            for item in advisory_findings
            for evidence_id in item.get("evidence_refs", [])
            if str(evidence_id)
        }
    )
    runs, run_total = store.list_runtime_runs_read_only(
        case_id,
        limit=MAX_RUN_HISTORY_ITEMS,
    )
    run_items = [item.model_dump(mode="json") for item in runs]
    ai_contexts = list_agent_loop_contexts(runtime, case_id)
    next_actions = [
        {
            "kind": "task",
            "task_id": item.get("task_id"),
            "title": item.get("title"),
            "status": item.get("status"),
            "evidence_id": item.get("related_evidence_id") or None,
            "advisory": True,
            "confirmed_fact": False,
        }
        for item in status.get("top_recommended_tasks", [])
    ]
    if not next_actions:
        next_actions.append(
            {
                "kind": "review",
                "title": (
                    "Review the latest Evidence, Commands, blockers and "
                    "Evidence-backed Claims before collecting more data."
                ),
                "advisory": True,
                "confirmed_fact": False,
            }
        )
    warnings = sorted(
        {
            *[str(item) for item in review_warnings],
            *[
                str(item)
                for item in ai_contexts.get("warnings", [])
                if str(item)
            ],
        }
    )
    if run_total > len(run_items):
        warnings.append(
            "Agent Run convenience index is truncated; complete authority remains in Case Archive."
        )
    snapshot = {
        "schema_version": SCHEMA_VERSION,
        "snapshot_schema_version": "traceusb.investigation_handoff.snapshot.v2",
        "handoff_id": handoff_id,
        "case_id": case_id,
        "created_at": created_at,
        "case": case,
        "status": status,
        "graph": graph,
        "evidence": evidence,
        "tasks": tasks,
        "commands": commands,
        "audit_events": audits,
        "verified_claims": [
            item.model_dump(mode="json") for item in claims
        ],
        "advisory_findings": advisory_findings,
        "investigation_review": review,
        "agent_run_history": {
            "total": run_total,
            "returned": len(run_items),
            "truncated": run_total > len(run_items),
            "runs": run_items,
        },
        "legacy_ai_contexts": ai_contexts,
        "next_actions": next_actions,
        "summary": {
            "evidence_count": len(evidence),
            "task_count": len(tasks),
            "command_count": len(commands),
            "audit_event_count": len(audits),
            "graph_node_count": len(graph.get("nodes", [])),
            "graph_edge_count": len(graph.get("edges", [])),
            "verified_claim_count": len(claims),
            "advisory_claim_count": len(advisory_claim_ids),
            "blocker_count": len(status.get("blockers", [])),
            "agent_run_total": run_total,
            "legacy_ai_context_count": len(ai_contexts.get("contexts", [])),
        },
        "case_archive": (
            {
                "schema_version": case_archive["schema_version"],
                "archive_id": case_archive["archive_id"],
                "zip_sha256": case_archive["zip_sha256"],
                "file_count": case_archive["file_count"],
                "total_bytes": case_archive["total_bytes"],
            }
            if case_archive is not None
            else {
                "schema_version": CASE_ARCHIVE_SCHEMA_VERSION,
                "pending_preflight": True,
            }
        ),
        "authority": {
            "complete_authority": "traceusb/case-archive.zip",
            "open_snapshot_is_convenience_projection": True,
            "confirmed_claims_are_evidence_gated": True,
            "relative_paths_are_portable": True,
            "host_absolute_paths_omitted": True,
            "verified_claim_authority": claim_authority,
            "advisory_claim_ids": advisory_claim_ids,
            "advisory_evidence_ids": advisory_evidence_ids,
            "case_findings_invalid_count": int(
                case_findings.get("summary", {}).get("invalid_count") or 0
            ),
        },
        "continuation": {
            "traceusb": (
                "Restore the nested Case Archive in Settings on a same-version "
                "TraceUSB installation."
            ),
            "other_ai": (
                "Read this JSON and the bilingual README first; extract "
                "traceusb/case-archive.zip when raw Evidence or command output is needed."
            ),
            "return_to_target": (
                "Treat external advice as advisory. Execute authorized steps on "
                "the target host and import newly collected material as Evidence."
            ),
        },
        "boundary": {
            "no_llm_call": True,
            "no_command_execution": True,
            "no_encryption": True,
            "same_version_restore_only": True,
            "reject_existing_case": True,
            "external_ai_text_is_not_confirmed_fact": True,
            "physical_cross_host_not_proven_by_export": True,
        },
        "warnings": sorted(
            {
                *warnings,
                *[
                    str(item)
                    for item in case_findings.get("warnings", [])
                    if str(item)
                ],
            }
        ),
    }
    return _portable_sanitize(
        snapshot,
        runtime=runtime,
        secret_values=get_minimax_api_key_values(runtime.config_dir),
    )


def _encode_snapshot(
    snapshot: dict[str, Any],
    *,
    secret_values: tuple[str, ...],
) -> bytes:
    payload = _json_bytes(snapshot)
    if len(payload) > MAX_OPEN_SNAPSHOT_BYTES:
        raise InvestigationHandoffError(
            "Open Handoff snapshot exceeds 32 MiB; no data was silently truncated."
        )
    _assert_control_payload_hygiene([payload], secret_values)
    return payload


def _build_manifest(
    *,
    handoff_id: str,
    case_id: str,
    created_at: str,
    components: list[dict[str, Any]],
    snapshot: dict[str, Any],
    case_archive: dict[str, Any],
    archive_manifest: dict[str, Any],
) -> dict[str, Any]:
    restore_policy = archive_manifest.get("restore_policy")
    if (
        archive_manifest.get("schema_version") != CASE_ARCHIVE_SCHEMA_VERSION
        or not isinstance(restore_policy, dict)
    ):
        raise InvestigationHandoffError(
            "Generated Case Archive manifest is not compatible with Handoff v1."
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "handoff_id": handoff_id,
        "case_id": case_id,
        "created_at": created_at,
        "traceusb_version": TRACEUSB_VERSION,
        "handoff_kind": "offline_investigation_continuation",
        "components": components,
        "case_archive": {
            "schema_version": case_archive["schema_version"],
            "archive_id": case_archive["archive_id"],
            "zip_sha256": case_archive["zip_sha256"],
            "file_count": case_archive["file_count"],
            "total_bytes": case_archive["total_bytes"],
            "restore_policy": restore_policy,
        },
        "open_snapshot": {
            "schema_version": snapshot["snapshot_schema_version"],
            "summary": snapshot["summary"],
            "agent_run_projection_truncated": snapshot["agent_run_history"][
                "truncated"
            ],
            "limitations": snapshot["warnings"],
        },
        "integrity": {
            "algorithm": "SHA256",
            "component_count": len(components),
            "manifest_self_hash_external": True,
            "verify_before_download_or_restore": True,
        },
        "continuation": snapshot["continuation"],
        "boundary": snapshot["boundary"],
        "side_effects": dict(SIDE_EFFECTS_EXPORT),
    }


def _component(component_id: str, path: Path) -> dict[str, Any]:
    if component_id not in _COMPONENT_SPECS:
        raise InvestigationHandoffError("Unknown Handoff component.")
    role, bundle_rel_path, media_type = _COMPONENT_SPECS[component_id]
    if not path.is_file():
        raise FileNotFoundError(f"Handoff component is unavailable: {component_id}")
    return {
        "component_id": component_id,
        "role": role,
        "bundle_rel_path": bundle_rel_path,
        "size": path.stat().st_size,
        "sha256": _sha256_file(path),
        "media_type": media_type,
    }


def _write_handoff_zip(
    zip_path: Path,
    *,
    manifest_path: Path,
    readme_zh_path: Path,
    readme_en_path: Path,
    snapshot_path: Path,
    case_archive: dict[str, Any],
) -> None:
    with zipfile.ZipFile(
        zip_path,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        allowZip64=True,
    ) as archive:
        archive.write(manifest_path, "manifest.json")
        archive.write(readme_zh_path, "README.zh-CN.md")
        archive.write(readme_en_path, "README.en-US.md")
        archive.write(snapshot_path, "open/case-snapshot.json")
        archive.write(
            Path(str(case_archive["manifest_json_abs_path"])),
            "traceusb/case-archive-manifest.json",
        )
        archive.write(
            Path(str(case_archive["manifest_md_abs_path"])),
            "traceusb/case-archive-manifest.md",
        )
        archive.write(
            Path(str(case_archive["zip_abs_path"])),
            "traceusb/case-archive.zip",
            compress_type=zipfile.ZIP_STORED,
        )


def _validate_handoff_zip(
    zip_path: Path,
    *,
    expected_case_id: str | None = None,
    expected_handoff_id: str | None = None,
) -> dict[str, Any]:
    if not zipfile.is_zipfile(zip_path):
        raise InvestigationHandoffError(
            "Uploaded Investigation Handoff must be a ZIP file."
        )
    try:
        with zipfile.ZipFile(zip_path) as archive:
            infos = archive.infolist()
            if len(infos) != MAX_HANDOFF_ENTRY_COUNT:
                raise InvestigationHandoffError(
                    "Investigation Handoff must contain exactly seven files."
                )
            info_by_name: dict[str, zipfile.ZipInfo] = {}
            total_size = 0
            for info in infos:
                _assert_safe_posix_rel(info.filename)
                if info.is_dir():
                    raise InvestigationHandoffError(
                        "Investigation Handoff contains an unexpected directory entry."
                    )
                if info.filename in info_by_name:
                    raise InvestigationHandoffError(
                        "Investigation Handoff contains a duplicate ZIP member."
                    )
                if _zip_info_is_link(info):
                    raise InvestigationHandoffError(
                        "Investigation Handoff contains a link entry."
                    )
                if info.file_size > _zip_member_max_bytes(info.filename):
                    raise InvestigationHandoffError(
                        "Investigation Handoff member exceeds the supported size."
                    )
                if _compression_ratio_exceeded(info):
                    raise InvestigationHandoffError(
                        "Investigation Handoff compression ratio exceeds the limit."
                    )
                total_size += info.file_size
                if total_size > MAX_HANDOFF_TOTAL_BYTES:
                    raise InvestigationHandoffError(
                        "Investigation Handoff uncompressed size exceeds the limit."
                    )
                info_by_name[info.filename] = info
            if set(info_by_name) != _ZIP_MEMBER_PATHS:
                raise InvestigationHandoffError(
                    "Investigation Handoff ZIP members do not match the fixed allowlist."
                )

            manifest_info = info_by_name["manifest.json"]
            if manifest_info.file_size > MAX_MANIFEST_BYTES:
                raise InvestigationHandoffError(
                    "Investigation Handoff manifest exceeds the supported size."
                )
            try:
                manifest = json.loads(
                    archive.read("manifest.json").decode("utf-8")
                )
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise InvestigationHandoffError(
                    "Investigation Handoff manifest is not valid UTF-8 JSON."
                ) from exc
            _validate_manifest_identity(
                manifest,
                expected_case_id=expected_case_id,
                expected_handoff_id=expected_handoff_id,
            )
            components = _manifest_components(manifest)
            for component_id, (_, bundle_rel, _) in _COMPONENT_SPECS.items():
                item = components.get(component_id)
                if item is None or item.get("bundle_rel_path") != bundle_rel:
                    raise InvestigationHandoffError(
                        "Investigation Handoff component metadata is incomplete."
                    )
                info = info_by_name[bundle_rel]
                if item.get("size") != info.file_size:
                    raise InvestigationHandoffIntegrityError(
                        "Investigation Handoff component size mismatch."
                    )
                expected_sha = str(item.get("sha256") or "").lower()
                if not _is_sha256(expected_sha):
                    raise InvestigationHandoffError(
                        "Investigation Handoff component SHA256 is invalid."
                    )
                with archive.open(info, "r") as source:
                    actual_sha = _sha256_stream(source)
                if actual_sha != expected_sha:
                    raise InvestigationHandoffIntegrityError(
                        "Investigation Handoff component SHA256 mismatch."
                    )

            nested_manifest = json.loads(
                archive.read(
                    "traceusb/case-archive-manifest.json"
                ).decode("utf-8")
            )
            case_archive = manifest.get("case_archive")
            nested_summary = nested_manifest.get("summary")
            if (
                not isinstance(case_archive, dict)
                or not isinstance(nested_summary, dict)
                or nested_manifest.get("schema_version")
                != CASE_ARCHIVE_SCHEMA_VERSION
                or nested_manifest.get("case_id") != manifest.get("case_id")
                or nested_manifest.get("archive_id")
                != case_archive.get("archive_id")
                or manifest.get("traceusb_version") != TRACEUSB_VERSION
                or nested_manifest.get("traceusb_version")
                != TRACEUSB_VERSION
                or manifest.get("traceusb_version")
                != nested_manifest.get("traceusb_version")
                or components["case_archive_zip"]["sha256"]
                != case_archive.get("zip_sha256")
                or nested_summary.get("file_count")
                != case_archive.get("file_count")
                or nested_summary.get("total_bytes")
                != case_archive.get("total_bytes")
            ):
                raise InvestigationHandoffIntegrityError(
                    "Nested Case Archive authority does not match the Handoff manifest."
                )
            return manifest
    except InvestigationHandoffError:
        raise
    except (OSError, UnicodeError, ValueError, zipfile.BadZipFile) as exc:
        raise InvestigationHandoffError(
            "Investigation Handoff could not be safely validated."
        ) from exc


def _validate_manifest_identity(
    manifest: Any,
    *,
    expected_case_id: str | None,
    expected_handoff_id: str | None,
) -> None:
    if not isinstance(manifest, dict):
        raise InvestigationHandoffError(
            "Investigation Handoff manifest must be a JSON object."
        )
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise InvestigationHandoffError(
            "Unsupported Investigation Handoff schema version."
        )
    case_id = str(manifest.get("case_id") or "")
    handoff_id = str(manifest.get("handoff_id") or "")
    try:
        validate_case_id(case_id)
    except ValueError as exc:
        raise InvestigationHandoffError(
            "Investigation Handoff Case ID is invalid."
        ) from exc
    _assert_handoff_id(handoff_id)
    if expected_case_id is not None and case_id != expected_case_id:
        raise InvestigationHandoffIntegrityError(
            "Investigation Handoff Case identity mismatch."
        )
    if expected_handoff_id is not None and handoff_id != expected_handoff_id:
        raise InvestigationHandoffIntegrityError(
            "Investigation Handoff ID mismatch."
        )
    if manifest.get("handoff_kind") != "offline_investigation_continuation":
        raise InvestigationHandoffError(
            "Investigation Handoff kind is invalid."
        )
    _manifest_components(manifest)


def _manifest_components(
    manifest: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    raw = manifest.get("components")
    if not isinstance(raw, list) or len(raw) != len(_COMPONENT_SPECS):
        raise InvestigationHandoffError(
            "Investigation Handoff components are invalid."
        )
    result: dict[str, dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise InvestigationHandoffError(
                "Investigation Handoff component must be an object."
            )
        component_id = str(item.get("component_id") or "")
        if component_id not in _COMPONENT_SPECS or component_id in result:
            raise InvestigationHandoffError(
                "Investigation Handoff component ID is invalid."
            )
        role, rel_path, media_type = _COMPONENT_SPECS[component_id]
        if (
            item.get("role") != role
            or item.get("bundle_rel_path") != rel_path
            or item.get("media_type") != media_type
            or type(item.get("size")) is not int
            or item["size"] < 0
            or not _is_sha256(str(item.get("sha256") or ""))
        ):
            raise InvestigationHandoffError(
                "Investigation Handoff component contract is invalid."
            )
        result[component_id] = item
    return result


def _list_handoff_item(
    runtime: RuntimePaths,
    case_id: str,
    root: Path,
    handoff_dir: Path,
    audits: list[dict[str, Any]],
) -> dict[str, Any]:
    handoff_id = handoff_dir.name
    warnings: list[str] = []
    status = "ready"
    try:
        _assert_direct_child(root, handoff_dir.resolve())
        _reject_link_or_reparse(handoff_dir)
    except (OSError, InvestigationHandoffError):
        status = "invalid_path"
        warnings.append("handoff_path_invalid")

    manifest_path = handoff_dir / "manifest.json"
    snapshot_path = handoff_dir / "case-snapshot.json"
    readme_zh_path = handoff_dir / "README.zh-CN.md"
    readme_en_path = handoff_dir / "README.en-US.md"
    zip_path = handoff_dir / HANDOFF_ZIP_NAME
    expected_files = {
        "manifest_json": manifest_path,
        "snapshot_json": snapshot_path,
        "readme_zh": readme_zh_path,
        "readme_en": readme_en_path,
        "zip": zip_path,
    }
    for label, path in expected_files.items():
        if not path.is_file():
            warnings.append(f"{label}_missing")
            if status == "ready":
                status = "incomplete"

    manifest: dict[str, Any] | None = None
    if manifest_path.is_file() and status != "invalid_path":
        try:
            manifest = _read_json_file(
                manifest_path,
                max_bytes=MAX_MANIFEST_BYTES,
            )
            _validate_manifest_identity(
                manifest,
                expected_case_id=case_id,
                expected_handoff_id=handoff_id,
            )
        except (OSError, InvestigationHandoffError):
            status = "invalid_manifest"
            warnings.append("manifest_json_invalid")

    integrity_verified = False
    snapshot: dict[str, Any] | None = None
    if status == "ready" and manifest is not None and zip_path.is_file():
        try:
            # Re-validate every fixed outer member and the nested Case Archive
            # before trusting advisory/readiness fields from the snapshot.
            _validate_handoff_zip(
                zip_path,
                expected_case_id=case_id,
                expected_handoff_id=handoff_id,
            )
            snapshot = _read_json_file(
                snapshot_path,
                max_bytes=MAX_OPEN_SNAPSHOT_BYTES,
            )
            if (
                not isinstance(snapshot, dict)
                or snapshot.get("case_id") != case_id
                or snapshot.get("handoff_id") != handoff_id
                or str(snapshot.get("snapshot_schema_version") or "")
                not in {
                    "traceusb.investigation_handoff.snapshot.v1",
                    "traceusb.investigation_handoff.snapshot.v2",
                }
            ):
                raise InvestigationHandoffError("Handoff snapshot identity is invalid.")
            snapshot_components = _manifest_components(manifest)
            expected_snapshot_sha = str(
                snapshot_components["snapshot_json"].get("sha256") or ""
            ).lower()
            if _sha256_file(snapshot_path) != expected_snapshot_sha:
                raise InvestigationHandoffIntegrityError(
                    "Stored Handoff snapshot does not match the ZIP authority."
                )
            integrity_verified = True
        except (OSError, InvestigationHandoffError):
            status = "integrity_metadata_mismatch"
            warnings.append("handoff_integrity_verification_failed")

    audit_details: dict[str, Any] | None = None
    if len(audits) != 1:
        if status == "ready":
            status = "unverified_audit"
        warnings.append(
            "audit_authority_missing"
            if not audits
            else "audit_authority_ambiguous"
        )
    else:
        raw_details = audits[0].get("details")
        if isinstance(raw_details, dict):
            audit_details = raw_details
        else:
            if status == "ready":
                status = "unverified_audit"
            warnings.append("audit_authority_invalid")

    if status == "ready" and integrity_verified and audit_details is not None:
        expected_zip_sha = str(audit_details.get("zip_sha256") or "").lower()
        expected_zip_size = audit_details.get("zip_size")
        if (
            not _is_sha256(expected_zip_sha)
            or _sha256_file(zip_path) != expected_zip_sha
            or type(expected_zip_size) is not int
            or zip_path.stat().st_size != expected_zip_size
        ):
            status = "integrity_metadata_mismatch"
            integrity_verified = False
            warnings.append("handoff_integrity_verification_failed")

    if (
        manifest is not None
        and audit_details is not None
        and manifest_path.is_file()
    ):
        expected_manifest_sha = str(
            audit_details.get("manifest_json_sha256") or ""
        ).lower()
        if (
            not _is_sha256(expected_manifest_sha)
            or _sha256_file(manifest_path) != expected_manifest_sha
        ):
            status = "integrity_metadata_mismatch"
            warnings.append("manifest_sha256_mismatch")
        expected_dir_rel = runtime.rel_to_home(handoff_dir).as_posix()
        if audit_details.get("handoff_dir_rel_path") != expected_dir_rel:
            status = "integrity_metadata_mismatch"
            warnings.append("audit_path_mismatch")

    summary = (
        manifest.get("open_snapshot", {}).get("summary", {})
        if isinstance(manifest, dict)
        and isinstance(manifest.get("open_snapshot"), dict)
        else {}
    )
    continuation_readiness = _project_continuation_readiness(
        artifact_status=status,
        integrity_verified=integrity_verified,
        snapshot=snapshot,
        warnings=warnings,
    )
    case_archive = (
        manifest.get("case_archive", {})
        if isinstance(manifest, dict)
        and isinstance(manifest.get("case_archive"), dict)
        else {}
    )
    return {
        "handoff_id": handoff_id,
        "case_id": case_id,
        "created_at": (
            manifest.get("created_at")
            if isinstance(manifest, dict)
            else None
        ),
        "status": status,
        "warnings": sorted(set(warnings)),
        "handoff_dir_rel_path": runtime.rel_to_home(handoff_dir).as_posix(),
        "manifest_json_rel_path": runtime.rel_to_home(
            manifest_path
        ).as_posix(),
        "snapshot_json_rel_path": runtime.rel_to_home(
            snapshot_path
        ).as_posix(),
        "readme_zh_rel_path": runtime.rel_to_home(readme_zh_path).as_posix(),
        "readme_en_rel_path": runtime.rel_to_home(readme_en_path).as_posix(),
        "zip_rel_path": runtime.rel_to_home(zip_path).as_posix(),
        "zip_sha256": (
            str(audit_details.get("zip_sha256") or "")
            if audit_details is not None
            else ""
        ),
        "zip_size": (
            int(audit_details.get("zip_size") or 0)
            if audit_details is not None
            else 0
        ),
        "case_archive_id": str(case_archive.get("archive_id") or ""),
        "case_archive_file_count": int(case_archive.get("file_count") or 0),
        "case_archive_total_bytes": int(case_archive.get("total_bytes") or 0),
        "open_snapshot_summary": summary,
        "integrity_verification": (
            "verified_at_list" if integrity_verified else "deferred_until_download"
        ),
        "continuation_readiness": continuation_readiness,
        "audit": (
            {
                "action_type": audits[0].get("action_type"),
                "audit_id": audits[0].get("audit_id"),
            }
            if len(audits) == 1
            else None
        ),
    }


def _project_continuation_readiness(
    *,
    artifact_status: str,
    integrity_verified: bool,
    snapshot: dict[str, Any] | None,
    warnings: list[str],
) -> dict[str, Any]:
    """Project bounded handoff continuation readiness without side effects."""

    reason_codes: set[str] = set()
    claim_refs: set[str] = set()
    evidence_refs: set[str] = set()
    task_refs: set[str] = set()
    audit_refs: set[str] = set()
    next_actions: set[str] = set()

    if artifact_status != "ready":
        reason_codes.add(f"artifact_status_{artifact_status}")
        next_actions.add("repair_or_reexport_handoff")
        return _readiness_payload(
            "unavailable",
            reason_codes,
            claim_refs,
            evidence_refs,
            task_refs,
            audit_refs,
            next_actions,
        )
    if not integrity_verified:
        reason_codes.add("integrity_verification_deferred")
        next_actions.add("verify_handoff_integrity_before_use")
    if not isinstance(snapshot, dict):
        reason_codes.add("snapshot_unavailable")
        next_actions.add("reexport_handoff")
        return _readiness_payload(
            "unavailable",
            reason_codes,
            claim_refs,
            evidence_refs,
            task_refs,
            audit_refs,
            next_actions,
        )

    authority = snapshot.get("authority")
    authority = authority if isinstance(authority, dict) else {}
    verified_authority = authority.get("verified_claim_authority")
    verified_authority = (
        verified_authority if isinstance(verified_authority, dict) else {}
    )
    claim_refs.update(_bounded_refs(verified_authority.get("verified_claim_ids")))
    claim_refs.update(_bounded_refs(authority.get("advisory_claim_ids")))
    evidence_refs.update(_bounded_refs(verified_authority.get("evidence_ids")))
    evidence_refs.update(_bounded_refs(authority.get("advisory_evidence_ids")))
    audit_refs.update(_bounded_refs(verified_authority.get("claim_audit_ids")))
    advisory_findings = snapshot.get("advisory_findings")
    if isinstance(advisory_findings, list) and advisory_findings:
        reason_codes.add("advisory_findings_present")
        next_actions.add("review_advisory_findings")
    if not _bounded_refs(verified_authority.get("verified_claim_ids")):
        reason_codes.add("no_verified_claims")
        next_actions.add("collect_or_verify_evidence_backed_claim")
    review = snapshot.get("investigation_review")
    if isinstance(review, dict):
        hypotheses = review.get("hypotheses")
        real_hypotheses = [
            item
            for item in hypotheses
            if isinstance(item, dict)
            and item.get("kind") != "no_open_hypothesis"
        ] if isinstance(hypotheses, list) else []
        if real_hypotheses:
            reason_codes.add("open_hypotheses")
            next_actions.add("review_open_hypotheses")
        review_warnings = review.get("warnings")
        if isinstance(review_warnings, list) and review_warnings:
            reason_codes.add("review_warnings_present")
            next_actions.add("review_handoff_warnings")
    blockers = snapshot.get("status", {}).get("blockers", []) if isinstance(snapshot.get("status"), dict) else []
    if isinstance(blockers, list) and blockers:
        reason_codes.add("open_blockers")
        next_actions.add("resolve_open_blockers")
    for task in snapshot.get("tasks", []) if isinstance(snapshot.get("tasks"), list) else []:
        if isinstance(task, dict) and str(task.get("status") or "") in {
            "ready",
            "in_progress",
            "waiting_customer",
            "waiting_authorization",
            "blocked",
        }:
            task_id = str(task.get("task_id") or "")
            if task_id:
                task_refs.add(task_id)
    if int(authority.get("case_findings_invalid_count") or 0) > 0:
        reason_codes.add("invalid_claim_authority")
        next_actions.add("review_invalid_claim_authority")
    if snapshot.get("warnings"):
        reason_codes.add("snapshot_warnings_present")
        next_actions.add("review_handoff_warnings")
    run_history = snapshot.get("agent_run_history")
    if isinstance(run_history, dict) and run_history.get("truncated") is True:
        reason_codes.add("run_history_truncated")
        next_actions.add("restore_case_archive_for_complete_history")
    if reason_codes:
        return _readiness_payload(
            "review_required",
            reason_codes,
            claim_refs,
            evidence_refs,
            task_refs,
            audit_refs,
            next_actions,
        )
    next_actions.add("continue_with_same_version_traceusb")
    return _readiness_payload(
        "ready",
        reason_codes,
        claim_refs,
        evidence_refs,
        task_refs,
        audit_refs,
        next_actions,
    )


def _readiness_payload(
    status: str,
    reason_codes: set[str],
    claim_refs: set[str],
    evidence_refs: set[str],
    task_refs: set[str],
    audit_refs: set[str],
    next_actions: set[str],
) -> dict[str, Any]:
    return {
        "schema_version": "traceusb.investigation_handoff.readiness.v1",
        "status": status,
        "reason_codes": sorted(reason_codes)[:20],
        "claim_refs": sorted(claim_refs)[:20],
        "evidence_refs": sorted(evidence_refs)[:20],
        "task_refs": sorted(task_refs)[:20],
        "audit_refs": sorted(audit_refs)[:20],
        "next_actions": sorted(next_actions)[:20],
        "advisory": True,
        "confirmed_fact": False,
    }


def _bounded_refs(value: Any, *, limit: int = 20) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {str(item) for item in value[:limit] if str(item)}


def _expected_download_sha256(
    artifact: str,
    manifest: dict[str, Any],
    audit_details: dict[str, Any],
) -> str:
    if artifact == "manifest_json":
        value = audit_details.get("manifest_json_sha256")
    elif artifact == "zip":
        value = audit_details.get("zip_sha256")
    else:
        component_id = {
            "snapshot_json": "snapshot_json",
            "readme_zh": "readme_zh",
            "readme_en": "readme_en",
        }[artifact]
        value = _manifest_components(manifest)[component_id]["sha256"]
    expected = str(value or "").lower()
    if not _is_sha256(expected):
        raise InvestigationHandoffAuthorityError(
            "Handoff artifact authority has no valid SHA256."
        )
    return expected


def _handoff_audit_index(
    runtime: RuntimePaths,
    case_id: str,
) -> dict[str, list[dict[str, Any]]]:
    index: dict[str, list[dict[str, Any]]] = {}
    for event in list_audit_events(runtime, case_id):
        if event.get("action_type") != "investigation.handoff.exported":
            continue
        details = event.get("details")
        if not isinstance(details, dict):
            continue
        handoff_id = str(details.get("handoff_id") or "")
        if _HANDOFF_ID_RE.fullmatch(handoff_id) is None:
            continue
        index.setdefault(handoff_id, []).append(event)
    return index


def _render_readme_zh(
    snapshot: dict[str, Any],
    case_archive: dict[str, Any],
) -> str:
    summary = snapshot["summary"]
    return "\n".join(
        [
            "# TraceUSB 离线调查接力包",
            "",
            f"- Case ID：`{snapshot['case_id']}`",
            f"- Handoff ID：`{snapshot['handoff_id']}`",
            f"- 生成时间 UTC：`{snapshot['created_at']}`",
            f"- Evidence：{summary['evidence_count']}",
            f"- Task：{summary['task_count']}",
            f"- Command：{summary['command_count']}",
            f"- Verified Claim：{summary['verified_claim_count']}",
            f"- Case Archive：`{case_archive['archive_id']}`",
            f"- Case Archive SHA256：`{case_archive['zip_sha256']}`",
            "",
            "## 如何继续",
            "",
            "1. 先阅读 `open/case-snapshot.json`，了解当前进度、Evidence索引、Blocker和下一步。",
            "2. 使用其他AI时，所有结论仍应引用Evidence ID；需要原始文件时解压 "
            "`traceusb/case-archive.zip`。",
            "3. 使用TraceUSB时，在Settings的离线调查接力恢复入口上传本ZIP；系统会校验 "
            "SHA256并恢复嵌套Case Archive。",
            "4. 需要目标主机新状态时，回到授权目标执行建议并把新增材料导入为Evidence。",
            "",
            "## 边界",
            "",
            "- 本包完全本地生成，不调用LLM，不执行命令。",
            "- 外部AI文字和建议不会自动成为confirmed fact。",
            "- 仅支持same-version恢复；已有同Case ID时拒绝覆盖。",
            "- 当前未加密、未签名；SHA256证明字节完整性，不证明发布者身份。",
            "- 导出成功不等于真实不同物理Windows主机cross-host验证已完成。",
            "",
        ]
    )


def _render_readme_en(
    snapshot: dict[str, Any],
    case_archive: dict[str, Any],
) -> str:
    summary = snapshot["summary"]
    return "\n".join(
        [
            "# TraceUSB Offline Investigation Handoff",
            "",
            f"- Case ID: `{snapshot['case_id']}`",
            f"- Handoff ID: `{snapshot['handoff_id']}`",
            f"- Created At UTC: `{snapshot['created_at']}`",
            f"- Evidence: {summary['evidence_count']}",
            f"- Tasks: {summary['task_count']}",
            f"- Commands: {summary['command_count']}",
            f"- Verified Claims: {summary['verified_claim_count']}",
            f"- Case Archive: `{case_archive['archive_id']}`",
            f"- Case Archive SHA256: `{case_archive['zip_sha256']}`",
            "",
            "## Continue the investigation",
            "",
            "1. Read `open/case-snapshot.json` for current progress, Evidence references, blockers and next actions.",
            "2. With another AI, keep every conclusion tied to Evidence IDs. Extract "
            "`traceusb/case-archive.zip` when raw files or command output are required.",
            "3. With TraceUSB, upload this ZIP through the Offline Handoff restore control in Settings.",
            "4. For fresh target-host state, return to the authorized target, execute the reviewed steps and import new material as Evidence.",
            "",
            "## Boundary",
            "",
            "- Generated locally without an LLM call or command execution.",
            "- External AI text is advisory and is not automatically a confirmed fact.",
            "- Same-version restore only; an existing Case ID is never overwritten.",
            "- The bundle is not encrypted or signed. SHA256 proves byte integrity, not publisher identity.",
            "- Export success is not proof of a physical cross-host Windows validation.",
            "",
        ]
    )


def _portable_sanitize(
    value: Any,
    *,
    runtime: RuntimePaths,
    secret_values: tuple[str, ...],
    key_hint: str = "",
    depth: int = 0,
) -> Any:
    if depth > 32:
        return "[depth-limit]"
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for raw_key, item in value.items():
            key = str(raw_key)
            lowered = key.lower()
            if (
                lowered in _ABSOLUTE_METADATA_KEYS
                or lowered.endswith("_abs_path")
                or lowered.endswith("_abs")
            ):
                continue
            sanitized = _portable_sanitize(
                item,
                runtime=runtime,
                secret_values=secret_values,
                key_hint=lowered,
                depth=depth + 1,
            )
            result[key] = sanitized
        return result
    if isinstance(value, (list, tuple)):
        return [
            _portable_sanitize(
                item,
                runtime=runtime,
                secret_values=secret_values,
                key_hint=key_hint,
                depth=depth + 1,
            )
            for item in value
        ]
    if isinstance(value, str):
        text = value
        for secret in sorted(
            {item for item in secret_values if item},
            key=len,
            reverse=True,
        ):
            text = text.replace(secret, "[secret]")
        text = _PROVIDER_SECRET_ASSIGNMENT_RE.sub("[secret-assignment]", text)
        text = _PROVIDER_SECRET_NAME_RE.sub("[secret-name]", text)
        if "path" in key_hint or key_hint.endswith("_dir"):
            portable = _portable_path_value(runtime, text)
            if portable is not None:
                return portable
        return text
    return value


def _portable_path_value(runtime: RuntimePaths, value: str) -> str | None:
    try:
        path = Path(value)
        if not (path.is_absolute() or PureWindowsPath(value).is_absolute()):
            return value
        return runtime.rel_to_home(path).as_posix()
    except (OSError, ValueError):
        return "[host-absolute-path-omitted]"


def _assert_control_payload_hygiene(
    payloads: list[bytes],
    secret_values: tuple[str, ...],
) -> None:
    for payload in payloads:
        text = payload.decode("utf-8", errors="strict")
        if any(secret and secret in text for secret in secret_values):
            raise InvestigationHandoffHygieneError(
                "Handoff control payload contains a configured system secret."
            )
        if _PROVIDER_SECRET_ASSIGNMENT_RE.search(text):
            raise InvestigationHandoffHygieneError(
                "Handoff control payload contains a provider secret assignment."
            )


def _read_json_file(path: Path, *, max_bytes: int) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"JSON artifact not found: {path.name}")
    if path.stat().st_size > max_bytes:
        raise InvestigationHandoffError(
            f"JSON artifact exceeds supported size: {path.name}"
        )
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise InvestigationHandoffError(
            f"JSON artifact is invalid: {path.name}"
        ) from exc
    if not isinstance(value, dict):
        raise InvestigationHandoffError(
            f"JSON artifact must be an object: {path.name}"
        )
    return value


def _handoff_root(runtime: RuntimePaths, case_id: str) -> Path:
    return (
        runtime.traceusb_home
        / "exports"
        / "investigation-handoffs"
        / case_id
    )


def _require_case(runtime: RuntimePaths, case_id: str) -> Path:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not (case_dir / "case.db").is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")
    return case_dir


def _new_handoff_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"IHO-{timestamp}-{uuid4().hex[:8]}"


def _assert_handoff_id(value: str) -> None:
    if _HANDOFF_ID_RE.fullmatch(value) is None:
        raise ValueError("handoff_id must be an Investigation Handoff ID.")


def _assert_direct_child(root: Path, child: Path) -> None:
    resolved_root = root.resolve()
    resolved_child = child.resolve()
    if resolved_child.parent != resolved_root:
        raise InvestigationHandoffError(
            "Handoff path is not a direct child of the current Case root."
        )


def _reject_link_or_reparse(path: Path) -> None:
    if path.is_symlink():
        raise InvestigationHandoffError(
            "Handoff paths must not use symbolic links."
        )
    if os.name == "nt":
        attributes = getattr(path.stat(), "st_file_attributes", 0)
        if attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise InvestigationHandoffError(
                "Handoff paths must not use reparse points."
            )


def _assert_safe_posix_rel(value: str) -> None:
    normalized = value.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if (
        not normalized
        or pure.is_absolute()
        or PureWindowsPath(normalized).drive
        or normalized.startswith("//")
        or "//" in normalized
        or any(part in {"", ".", ".."} for part in pure.parts)
    ):
        raise InvestigationHandoffError(
            "Investigation Handoff contains an unsafe ZIP path."
        )


def _zip_info_is_link(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


def _zip_member_max_bytes(filename: str) -> int:
    if filename == "traceusb/case-archive.zip":
        return MAX_ARCHIVE_TOTAL_BYTES
    if filename == "open/case-snapshot.json":
        return MAX_OPEN_SNAPSHOT_BYTES
    if filename in {
        "manifest.json",
        "traceusb/case-archive-manifest.json",
        "traceusb/case-archive-manifest.md",
    }:
        return MAX_MANIFEST_BYTES
    return MAX_README_BYTES


def _compression_ratio_exceeded(info: zipfile.ZipInfo) -> bool:
    if info.file_size <= 0:
        return False
    if info.compress_size <= 0:
        return True
    return (
        info.file_size / info.compress_size
    ) > MAX_ARCHIVE_COMPRESSION_RATIO


def _safe_upload_filename(filename: str) -> str:
    name = PurePosixPath(
        str(PureWindowsPath(filename or HANDOFF_ZIP_NAME).name)
    ).name
    if not name or name in {".", ".."}:
        return HANDOFF_ZIP_NAME
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(name).stem).strip(".-")
    return f"{stem or 'investigation-handoff'}.zip"


def _stream_to_file(
    source: BinaryIO,
    destination: Path,
    *,
    max_bytes: int,
) -> int:
    total = 0
    with destination.open("wb") as output:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise InvestigationHandoffError(
                    "Investigation Handoff exceeds maximum supported size."
                )
            output.write(chunk)
    return total


def _sha256_stream(source: BinaryIO) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _sha256_file(path: Path) -> str:
    with path.open("rb") as source:
        return _sha256_stream(source)


def _is_sha256(value: str) -> bool:
    return re.fullmatch(r"[0-9a-f]{64}", value.lower()) is not None


def _json_bytes(value: Any) -> bytes:
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


__all__ = [
    "DEFAULT_HISTORY_LIMIT",
    "HANDOFF_ZIP_NAME",
    "InvestigationHandoffAuthorityError",
    "InvestigationHandoffError",
    "InvestigationHandoffHygieneError",
    "InvestigationHandoffIntegrityError",
    "MAX_HISTORY_LIMIT",
    "SCHEMA_VERSION",
    "export_investigation_handoff",
    "list_investigation_handoffs",
    "resolve_investigation_handoff_download",
    "restore_investigation_handoff",
]
