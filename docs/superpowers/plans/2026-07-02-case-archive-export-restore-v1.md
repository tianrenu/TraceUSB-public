# Case Archive Export / Restore v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add same-version full case archive export and restore inside the current `TRACEUSB_HOME/cases` model.

**Architecture:** Implement `backend/app/services/case_archive.py` as a deterministic service that exports the selected case workspace to top-level `exports/case-archives/` and restores uploaded archives into current `TRACEUSB_HOME/cases`. Reuse `RuntimePaths`, `safe_case_dir`, `append_audit_event`, case read rel-path recalculation, Evidence Bundle manifest patterns, and ZIP Bundle safe extraction patterns.

**Tech Stack:** Python, FastAPI multipart upload, SQLModel, SQLite, React, Vite, TypeScript, Ant Design, existing portable smoke harness.

---

## File Structure

- Create: `backend/app/services/case_archive.py`
  - Owns archive manifest generation, hygiene checks, ZIP writing, restore validation, path rewrite, and result payloads.
- Create: `backend/app/api/case_archives.py`
  - Exposes `POST /api/cases/{case_id}/archive` and `POST /api/case-archives/restore`.
- Modify: `backend/app/main.py`
  - Includes the new `case_archives` router.
- Create: `backend/tests/test_case_archive.py`
  - Covers service and API export / restore behavior.
- Modify: `backend/tests/test_smoke_portable_helpers.py`
  - Adds source-key checks for new portable smoke evidence keys.
- Modify: `frontend/src/api/client.ts`
  - Adds TypeScript interfaces and `exportCaseArchive` / `restoreCaseArchive`.
- Modify: `frontend/src/pages/InvestigationNotebook.tsx`
  - Adds Case Archive export panel near Case Evidence Bundle.
- Modify: `frontend/src/pages/Settings.tsx`
  - Adds Case Archive restore upload panel.
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`
  - Adds UI-state contract checks for client, Notebook, and Settings.
- Modify: `scripts/smoke_portable.py`
  - Adds archive export, conflict restore, and successful restore to fresh home checks.
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
  - Adds P1 Case Archive Export / Restore v1 snapshot after verification.

## Task 1: Backend Export Tests

**Files:**
- Create: `backend/tests/test_case_archive.py`

- [ ] **Step 1: Add test fixtures and export success test**

Add this initial test module:

```python
import io
import json
import shutil
import zipfile
from hashlib import sha256
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.db.models import CommandRecord, EvidenceRecord, GraphEdgeRecord, GraphNodeRecord, TaskRecord
from app.db.session import create_session
from app.main import app
from app.services.audit import append_audit_event
from app.services.case_archive import export_case_archive
from app.services.case_read import list_audit_events, list_commands, list_evidence, list_tasks, read_graph
from app.services.cases import create_case_workspace
from app.services.command_executor import run_command
from app.services.log_import import import_evidence_path
from app.services.reports import save_final_report_draft_artifact


def _seed_archive_case(home: Path, case_id: str = "CASE-20260702-ARCHIVE"):
    runtime = RuntimePaths.from_home(home)
    workspace = create_case_workspace(runtime, case_id, "Archive Case", "Trace Lab")
    source = home / "source-web.log"
    source.write_text(
        '203.0.113.45 - - [24/Jun/2026:02:14:31 +0000] "GET /admin HTTP/1.1" 200 512\n',
        encoding="utf-8",
    )
    evidence = import_evidence_path(runtime, case_id, source, "web_log")
    command = run_command(
        runtime,
        case_id=case_id,
        command_id="CMD-ARCHIVE-0001",
        command_text="echo archive-command",
        shell_type="cmd",
        timeout_seconds=30,
    )
    report = save_final_report_draft_artifact(runtime, case_id)
    derived = workspace.case_dir_abs / "derived" / "archive-test" / "finding.json"
    derived.parent.mkdir(parents=True, exist_ok=True)
    derived.write_text(
        json.dumps(
            {
                "schema_version": "traceusb.archive_test.v1",
                "case_id": case_id,
                "evidence_ids": [evidence.evidence_id],
                "confirmed_fact": False,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    append_audit_event(
        workspace.case_dir_abs,
        "archive.seeded",
        {"case_id": case_id, "derived_rel_path": runtime.rel_to_home(derived).as_posix()},
    )
    with create_session(workspace.case_dir_abs / "case.db") as session:
        session.add(GraphNodeRecord(node_id="NODE-ARCHIVE-1", case_id=case_id, node_type="host", label="host-a"))
        session.add(GraphNodeRecord(node_id="NODE-ARCHIVE-2", case_id=case_id, node_type="ip", label="203.0.113.45"))
        session.add(GraphEdgeRecord(edge_id="EDGE-ARCHIVE-1", case_id=case_id, source_node_id="NODE-ARCHIVE-1", target_node_id="NODE-ARCHIVE-2", edge_type="observed", evidence_id=evidence.evidence_id))
        session.add(TaskRecord(task_id="TASK-ARCHIVE-1", case_id=case_id, title="Review archive evidence", status="ready", priority=10, source="test"))
        session.commit()
    return runtime, workspace, evidence, command, report, derived


def _read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def test_export_case_archive_writes_full_workspace_manifest_zip_and_audit(tmp_path):
    runtime, workspace, evidence, command, report, derived = _seed_archive_case(tmp_path)
    graph_before = read_graph(runtime, workspace.case_id)
    tasks_before = list_tasks(runtime, workspace.case_id)
    evidence_before = list_evidence(runtime, workspace.case_id)
    commands_before = list_commands(runtime, workspace.case_id)

    result = export_case_archive(runtime, workspace.case_id)

    assert result["schema_version"] == "traceusb.case_archive.v1"
    assert result["case_id"] == workspace.case_id
    assert result["archive_id"].startswith("CARCH-")
    assert result["archive_dir_rel_path"].startswith(f"exports/case-archives/{workspace.case_id}/")
    assert result["zip_rel_path"].endswith("/case-archive.zip")
    assert Path(result["zip_abs_path"]).is_file()
    assert Path(result["manifest_json_abs_path"]).is_file()
    assert Path(result["manifest_md_abs_path"]).is_file()
    assert len(result["zip_sha256"]) == 64
    assert result["file_count"] >= 6
    assert result["total_bytes"] > 0
    assert result["audit"]["action_type"] == "case.archive.exported"
    assert result["side_effects"] == {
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

    manifest = _read_json(result["manifest_json_abs_path"])
    assert manifest["schema_version"] == "traceusb.case_archive.v1"
    assert manifest["case_id"] == workspace.case_id
    assert manifest["hygiene"]["passed"] is True
    file_home_paths = {item["home_rel_path"] for item in manifest["files"]}
    assert f"cases/{workspace.case_id}/case.db" in file_home_paths
    assert evidence.stored_rel_path in file_home_paths
    assert command.stdout_rel_path in file_home_paths
    assert report["rel_path"] in file_home_paths
    assert runtime.rel_to_home(derived).as_posix() in file_home_paths
    assert all(len(item["sha256"]) == 64 for item in manifest["files"])

    with zipfile.ZipFile(result["zip_abs_path"]) as archive:
        names = set(archive.namelist())
    assert "manifest.json" in names
    assert "manifest.md" in names
    assert f"case/{workspace.case_id}/case.db" in names
    assert f"case/{workspace.case_id}/evidence/raw/{Path(evidence.stored_rel_path).name}" in names
    assert f"case/{workspace.case_id}/evidence/commands/{Path(command.stdout_rel_path).name}" in names

    assert read_graph(runtime, workspace.case_id) == graph_before
    assert list_tasks(runtime, workspace.case_id) == tasks_before
    assert list_evidence(runtime, workspace.case_id) == evidence_before
    assert list_commands(runtime, workspace.case_id) == commands_before
    audits = list_audit_events(runtime, workspace.case_id)
    assert any(event["action_type"] == "case.archive.exported" for event in audits)
```

- [ ] **Step 2: Run test to verify failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py::test_export_case_archive_writes_full_workspace_manifest_zip_and_audit -q
Pop-Location
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.services.case_archive'`.

## Task 2: Implement Export Service

**Files:**
- Create: `backend/app/services/case_archive.py`

- [ ] **Step 1: Implement constants, errors, hashing, safe path helpers, and export flow**

Create `backend/app/services/case_archive.py` with:

```python
from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, BinaryIO
from uuid import uuid4

from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import CaseRecord, CommandRecord, EvidenceRecord
from app.db.session import create_session
from app.services.audit import append_audit_event
from app.services.case_read import list_commands, list_evidence, read_case
from app.services.cases import safe_case_dir


SCHEMA_VERSION = "traceusb.case_archive.v1"
ARCHIVE_ZIP_NAME = "case-archive.zip"
MAX_ARCHIVE_ENTRY_COUNT = 20000
MAX_ARCHIVE_ENTRY_BYTES = 2 * 1024 * 1024 * 1024
MAX_ARCHIVE_TOTAL_BYTES = 5 * 1024 * 1024 * 1024
MAX_ARCHIVE_COMPRESSION_RATIO = 200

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

_UNSAFE_PATH_NAME_RE = re.compile(
    r"(?i)(^|[/\\._-])("
    r"\.env|local\.env|secret|token|api[-_]?key|apikey|private[-_]?key"
    r")($|[/\\._-])"
)
_PROVIDER_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b("
    r"MiniMax_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|client[-_]?secret"
    r")\b\s*[:=]\s*\S+"
)
_SKIPPED_SUFFIXES = {".pyc", ".pyo"}


class CaseArchiveError(ValueError):
    pass


class CaseArchiveHygieneError(CaseArchiveError):
    pass


class CaseArchiveConflictError(CaseArchiveError):
    pass


def export_case_archive(runtime: RuntimePaths, case_id: str) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not db_path.is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")

    archive_id = _new_archive_id()
    created_at = datetime.now(timezone.utc).isoformat()
    archive_dir = runtime.traceusb_home / "exports" / "case-archives" / case_id / archive_id
    manifest_json_path = archive_dir / "manifest.json"
    manifest_md_path = archive_dir / "manifest.md"
    zip_path = archive_dir / ARCHIVE_ZIP_NAME

    files = _collect_case_files(runtime, case_dir, case_id)
    _run_export_hygiene(case_dir, files)
    archive_dir.mkdir(parents=True, exist_ok=True)

    manifest = _build_manifest(
        archive_id=archive_id,
        case_id=case_id,
        created_at=created_at,
        files=files,
    )
    manifest_json_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    manifest_md_path.write_text(_render_manifest_markdown(manifest), encoding="utf-8", newline="\n")
    _write_archive_zip(zip_path, case_id, case_dir, files, manifest_json_path, manifest_md_path)

    manifest_json_sha256 = _sha256_file(manifest_json_path)
    manifest_md_sha256 = _sha256_file(manifest_md_path)
    zip_sha256 = _sha256_file(zip_path)
    archive_dir_rel = runtime.rel_to_home(archive_dir).as_posix()
    zip_rel = runtime.rel_to_home(zip_path).as_posix()
    audit_id = append_audit_event(
        case_dir,
        "case.archive.exported",
        {
            "case_id": case_id,
            "archive_id": archive_id,
            "archive_dir_rel_path": archive_dir_rel,
            "zip_rel_path": zip_rel,
            "zip_sha256": zip_sha256,
            "file_count": len(files),
            "total_bytes": sum(item["size"] for item in files),
        },
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "archive_id": archive_id,
        "created_at": created_at,
        "archive_dir_abs_path": str(archive_dir.resolve()),
        "archive_dir_rel_path": archive_dir_rel,
        "manifest_json_abs_path": str(manifest_json_path.resolve()),
        "manifest_json_rel_path": runtime.rel_to_home(manifest_json_path).as_posix(),
        "manifest_json_sha256": manifest_json_sha256,
        "manifest_md_abs_path": str(manifest_md_path.resolve()),
        "manifest_md_rel_path": runtime.rel_to_home(manifest_md_path).as_posix(),
        "manifest_md_sha256": manifest_md_sha256,
        "zip_abs_path": str(zip_path.resolve()),
        "zip_rel_path": zip_rel,
        "zip_sha256": zip_sha256,
        "file_count": len(files),
        "total_bytes": sum(item["size"] for item in files),
        "warnings": [],
        "side_effects": SIDE_EFFECTS_EXPORT,
        "audit": {"action_type": "case.archive.exported", "audit_id": audit_id},
    }
```

Also implement helper functions in the same file:

```python
def _new_archive_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"CARCH-{timestamp}-{uuid4().hex[:8]}"


def _collect_case_files(runtime: RuntimePaths, case_dir: Path, case_id: str) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for path in sorted(case_dir.rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts:
            continue
        if path.suffix.lower() in _SKIPPED_SUFFIXES:
            continue
        resolved = path.resolve()
        case_rel = resolved.relative_to(case_dir).as_posix()
        home_rel = runtime.rel_to_home(resolved).as_posix()
        archive_rel = f"case/{case_id}/{case_rel}"
        files.append(
            {
                "archive_rel_path": archive_rel,
                "case_rel_path": case_rel,
                "home_rel_path": home_rel,
                "abs_path": str(resolved),
                "size": resolved.stat().st_size,
                "sha256": _sha256_file(resolved),
            }
        )
    if not any(item["case_rel_path"] == "case.db" for item in files):
        raise FileNotFoundError(f"Case database not found: {case_id}")
    return files


def _run_export_hygiene(case_dir: Path, files: list[dict[str, Any]]) -> None:
    for item in files:
        path = Path(str(item["abs_path"])).resolve()
        try:
            path.relative_to(case_dir.resolve())
        except ValueError as exc:
            raise CaseArchiveHygieneError("Case archive hygiene failed: non-case-local file.") from exc
        for key in ("archive_rel_path", "case_rel_path", "home_rel_path"):
            _assert_safe_posix_rel(str(item[key]))
        normalized = str(item["home_rel_path"]).replace("\\", "/")
        if _UNSAFE_PATH_NAME_RE.search(normalized):
            raise CaseArchiveHygieneError("Case archive hygiene failed: credential-like path.")
        if _should_scan_controlled_content(str(item["case_rel_path"])):
            _scan_controlled_content(path)


def _should_scan_controlled_content(case_rel_path: str) -> bool:
    normalized = case_rel_path.replace("\\", "/")
    if normalized.startswith(("evidence/raw/", "imports/", "evidence/commands/")):
        return False
    return Path(normalized).suffix.lower() in {".json", ".md", ".txt", ".csv", ".log"}


def _scan_controlled_content(path: Path) -> None:
    if path.stat().st_size > 2 * 1024 * 1024:
        return
    text = path.read_text(encoding="utf-8", errors="ignore")
    if _PROVIDER_SECRET_ASSIGNMENT_RE.search(text):
        raise CaseArchiveHygieneError("Case archive hygiene failed: provider secret assignment.")


def _assert_safe_posix_rel(rel_path: str) -> None:
    normalized = rel_path.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or PureWindowsPath(normalized).drive:
        raise CaseArchiveError("Archive path must be relative.")
    if normalized.startswith("//"):
        raise CaseArchiveError("Archive path must not be UNC.")
    if any(part in {"", ".", ".."} for part in pure.parts):
        raise CaseArchiveError("Archive path contains unsafe segment.")


def _build_manifest(*, archive_id: str, case_id: str, created_at: str, files: list[dict[str, Any]]) -> dict[str, Any]:
    manifest_files = [
        {key: item[key] for key in ("archive_rel_path", "case_rel_path", "home_rel_path", "size", "sha256")}
        for item in files
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "archive_id": archive_id,
        "case_id": case_id,
        "created_at": created_at,
        "traceusb_version": "0.1.0",
        "archive_kind": "full_case_workspace",
        "restore_policy": {
            "target": "TRACEUSB_HOME/cases",
            "conflict": "reject_existing",
            "schema_migration": "same_version_only",
        },
        "case": {
            "case_dir_rel": f"cases/{case_id}",
            "case_db_rel": f"cases/{case_id}/case.db",
        },
        "summary": {
            "file_count": len(files),
            "total_bytes": sum(item["size"] for item in files),
        },
        "files": manifest_files,
        "hygiene": {
            "passed": True,
            "checked_file_count": len(files),
            "blocked_reasons": [],
        },
        "side_effects": SIDE_EFFECTS_EXPORT,
    }


def _render_manifest_markdown(manifest: dict[str, Any]) -> str:
    lines = [
        "# TraceUSB Case Archive",
        "",
        "## Summary",
        "",
        f"- Case ID: `{manifest['case_id']}`",
        f"- Archive ID: `{manifest['archive_id']}`",
        f"- Created At UTC: `{manifest['created_at']}`",
        f"- File Count: {manifest['summary']['file_count']}",
        f"- Total Bytes: {manifest['summary']['total_bytes']}",
        "",
        "## Files",
        "",
        "| Archive Rel Path | Home Rel Path | Size | SHA256 |",
        "| --- | --- | ---: | --- |",
    ]
    for item in manifest["files"]:
        lines.append(
            f"| {_cell(item['archive_rel_path'])} | {_cell(item['home_rel_path'])} | {item['size']} | {_cell(item['sha256'])} |"
        )
    lines.extend(
        [
            "",
            "## Boundary",
            "",
            "- Full case workspace archive.",
            "- Restore target is current TRACEUSB_HOME/cases.",
            "- Conflict policy is reject_existing.",
            "- No LLM call.",
            "- No command execution.",
            "",
        ]
    )
    return "\n".join(lines)


def _write_archive_zip(zip_path: Path, case_id: str, case_dir: Path, files: list[dict[str, Any]], manifest_json_path: Path, manifest_md_path: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(manifest_json_path, "manifest.json")
        archive.write(manifest_md_path, "manifest.md")
        for item in files:
            archive.write(Path(str(item["abs_path"])), str(item["archive_rel_path"]))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _cell(value: Any) -> str:
    return str(value).replace("\r", " ").replace("\n", " ").replace("|", "\\|")
```

- [ ] **Step 2: Run export success test**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py::test_export_case_archive_writes_full_workspace_manifest_zip_and_audit -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 3: Add hygiene export tests**

Append:

```python
def test_export_case_archive_hygiene_blocks_config_like_path_before_writes(tmp_path):
    runtime, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260702-ARCHIVE-HYGIENE")
    bad = workspace.case_dir_abs / "reports" / "local.env"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("MiniMax_API_KEY=blocked\n", encoding="utf-8")

    from app.services.case_archive import CaseArchiveHygieneError

    try:
        export_case_archive(runtime, workspace.case_id)
    except CaseArchiveHygieneError as exc:
        assert "credential" in str(exc).lower()
    else:
        raise AssertionError("expected hygiene error")

    assert not (tmp_path / "exports" / "case-archives" / workspace.case_id).exists()
    assert all(
        event["action_type"] != "case.archive.exported"
        for event in list_audit_events(runtime, workspace.case_id)
    )


def test_export_case_archive_allows_raw_evidence_with_security_words(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    workspace = create_case_workspace(
        runtime,
        "CASE-20260702-ARCHIVE-RAW",
        "Raw Evidence Archive",
        "Trace Lab",
    )
    source = tmp_path / "security-words.log"
    source.write_text("observed password reset token in raw evidence text\n", encoding="utf-8")
    evidence = import_evidence_path(runtime, workspace.case_id, source, "generic_log")

    result = export_case_archive(runtime, workspace.case_id)

    manifest = _read_json(result["manifest_json_abs_path"])
    assert evidence.stored_rel_path in {item["home_rel_path"] for item in manifest["files"]}
```

- [ ] **Step 4: Run export hygiene tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py -q
Pop-Location
```

Expected: all current case archive tests pass.

- [ ] **Step 5: Commit export service**

```powershell
git add backend/app/services/case_archive.py backend/tests/test_case_archive.py
git commit -m "feat: add case archive export service"
```

## Task 3: Backend Restore Tests

**Files:**
- Modify: `backend/tests/test_case_archive.py`

- [ ] **Step 1: Add restore success, conflict, and unsafe archive tests**

Append:

```python
def test_restore_case_archive_to_new_home_rewrites_paths_and_preserves_case_state(tmp_path):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, evidence, command, report, derived = _seed_archive_case(source_home)
    archive_result = export_case_archive(runtime, workspace.case_id)
    archive_bytes = Path(archive_result["zip_abs_path"]).read_bytes()

    from app.services.case_archive import restore_case_archive

    restore_result = restore_case_archive(
        RuntimePaths.from_home(target_home),
        io.BytesIO(archive_bytes),
        "case-archive.zip",
    )

    assert restore_result["schema_version"] == "traceusb.case_archive.v1"
    assert restore_result["case_id"] == workspace.case_id
    assert restore_result["archive_id"] == archive_result["archive_id"]
    assert restore_result["restored_case_dir_rel"] == f"cases/{workspace.case_id}"
    assert Path(restore_result["restored_case_dir_abs"]).is_dir()
    assert restore_result["verified_file_count"] >= archive_result["file_count"]
    assert restore_result["path_rewrite_counts"]["cases"] == 1
    assert restore_result["path_rewrite_counts"]["evidence"] >= 1
    assert restore_result["path_rewrite_counts"]["commands"] >= 1
    assert restore_result["audit"]["action_type"] == "case.archive.restored"

    target_runtime = RuntimePaths.from_home(target_home)
    restored_evidence = list_evidence(target_runtime, workspace.case_id)
    restored_commands = list_commands(target_runtime, workspace.case_id)
    first_evidence = next(item for item in restored_evidence if item["evidence_id"] == evidence.evidence_id)
    restored_command = next(item for item in restored_commands if item["command_id"] == command.command_id)

    assert first_evidence["stored_abs_path"].startswith(str(target_home.resolve()))
    assert first_evidence["stored_rel_path"] == evidence.stored_rel_path
    assert Path(first_evidence["stored_abs_path"]).read_bytes()
    assert restored_command["stdout_abs_path"].startswith(str(target_home.resolve()))
    assert restored_command["stdout_rel_path"] == command.stdout_rel_path
    assert Path(restored_command["stdout_abs_path"]).read_text(encoding="utf-8").strip() == "archive-command"
    assert read_graph(target_runtime, workspace.case_id)["edges"][0]["evidence_id"] == evidence.evidence_id
    assert any(
        event["action_type"] == "case.archive.restored"
        for event in list_audit_events(target_runtime, workspace.case_id)
    )


def test_restore_case_archive_rejects_existing_case_without_overwrite(tmp_path):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, *_ = _seed_archive_case(source_home, "CASE-20260702-ARCHIVE-CONFLICT")
    archive_result = export_case_archive(runtime, workspace.case_id)
    target_runtime = RuntimePaths.from_home(target_home)
    create_case_workspace(target_runtime, workspace.case_id, "Existing", "Trace Lab")

    from app.services.case_archive import CaseArchiveConflictError, restore_case_archive

    try:
        restore_case_archive(target_runtime, io.BytesIO(Path(archive_result["zip_abs_path"]).read_bytes()), "case-archive.zip")
    except CaseArchiveConflictError as exc:
        assert "already exists" in str(exc)
    else:
        raise AssertionError("expected conflict")

    assert (target_home / "cases" / workspace.case_id / "case.db").is_file()
    assert not any(
        event["action_type"] == "case.archive.restored"
        for event in list_audit_events(target_runtime, workspace.case_id)
    )


def test_restore_case_archive_rejects_zip_slip_without_case_output(tmp_path):
    target_runtime = RuntimePaths.from_home(tmp_path)
    bad_zip = io.BytesIO()
    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr("../evil.txt", "bad")
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "schema_version": "traceusb.case_archive.v1",
                    "archive_id": "CARCH-20260702T010203Z-badbad00",
                    "case_id": "CASE-20260702-ZIPSLIP",
                    "files": [],
                }
            ),
        )
    bad_zip.seek(0)

    from app.services.case_archive import CaseArchiveError, restore_case_archive

    try:
        restore_case_archive(target_runtime, bad_zip, "bad.zip")
    except CaseArchiveError as exc:
        assert "unsafe" in str(exc).lower() or "relative" in str(exc).lower()
    else:
        raise AssertionError("expected unsafe archive error")

    assert not (tmp_path / "cases" / "CASE-20260702-ZIPSLIP").exists()
```

- [ ] **Step 2: Run restore tests to verify failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py -q
Pop-Location
```

Expected: restore tests fail because `restore_case_archive` is not implemented.

## Task 4: Implement Restore Service

**Files:**
- Modify: `backend/app/services/case_archive.py`

- [ ] **Step 1: Add restore implementation and path rewrite helpers**

Append to `backend/app/services/case_archive.py`:

```python
def restore_case_archive(runtime: RuntimePaths, archive_file: BinaryIO, filename: str) -> dict[str, Any]:
    restore_id = f"RESTORE-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
    temp_root = runtime.traceusb_home / "_rt" / restore_id
    temp_root.mkdir(parents=True, exist_ok=True)
    staged_zip = temp_root / _safe_archive_filename(filename)
    final_case_dir: Path | None = None
    audit_written = False
    try:
        _stream_to_file(archive_file, staged_zip)
        archive_sha256 = _sha256_file(staged_zip)
        manifest = _read_manifest_from_zip(staged_zip)
        case_id = str(manifest.get("case_id") or "")
        safe_case_dir(runtime, case_id)
        final_case_dir = runtime.case_dir(case_id).resolve()
        if final_case_dir.exists():
            raise CaseArchiveConflictError(f"Target case already exists: {case_id}")

        _validate_archive_entries_and_manifest(staged_zip, manifest)
        temp_extract = temp_root / "extract"
        _extract_archive(staged_zip, temp_extract)
        extracted_case_dir = temp_extract / "case" / case_id
        if not (extracted_case_dir / "case.db").is_file():
            raise CaseArchiveError("Archive is missing case database.")

        final_case_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(extracted_case_dir), str(final_case_dir))
        rewrite_counts = _rewrite_restored_paths(runtime, case_id)
        verified_file_count = _verify_restored_files(runtime, case_id, manifest)
        audit_id = append_audit_event(
            final_case_dir,
            "case.archive.restored",
            {
                "case_id": case_id,
                "archive_id": str(manifest["archive_id"]),
                "archive_sha256": archive_sha256,
                "restored_case_dir_abs": str(final_case_dir),
                "restored_case_dir_rel": runtime.rel_to_home(final_case_dir).as_posix(),
                "verified_file_count": verified_file_count,
                "path_rewrite_counts": rewrite_counts,
            },
        )
        audit_written = True
        return {
            "schema_version": SCHEMA_VERSION,
            "case_id": case_id,
            "archive_id": str(manifest["archive_id"]),
            "restored_case_dir_abs": str(final_case_dir),
            "restored_case_dir_rel": runtime.rel_to_home(final_case_dir).as_posix(),
            "archive_sha256": archive_sha256,
            "verified_file_count": verified_file_count,
            "path_rewrite_counts": rewrite_counts,
            "warnings": [],
            "side_effects": SIDE_EFFECTS_RESTORE,
            "audit": {"action_type": "case.archive.restored", "audit_id": audit_id},
        }
    except Exception:
        if final_case_dir is not None and final_case_dir.exists() and not audit_written:
            shutil.rmtree(final_case_dir, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


def _safe_archive_filename(filename: str) -> str:
    name = PurePosixPath(str(PureWindowsPath(filename or ARCHIVE_ZIP_NAME).name)).name
    if not name or name in {".", ".."}:
        return ARCHIVE_ZIP_NAME
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(name).stem).strip(".-") or "case-archive"
    return f"{stem}.zip"


def _stream_to_file(source: BinaryIO, destination: Path) -> int:
    total = 0
    with destination.open("wb") as output:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_ARCHIVE_TOTAL_BYTES:
                raise CaseArchiveError("Case archive exceeds maximum supported size.")
            output.write(chunk)
    return total


def _read_manifest_from_zip(zip_path: Path) -> dict[str, Any]:
    if not zipfile.is_zipfile(zip_path):
        raise CaseArchiveError("Uploaded case archive must be a ZIP file.")
    with zipfile.ZipFile(zip_path) as archive:
        if "manifest.json" not in archive.namelist():
            raise CaseArchiveError("Case archive is missing manifest.json.")
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise CaseArchiveError("Unsupported case archive schema version.")
    if not manifest.get("archive_id"):
        raise CaseArchiveError("Case archive manifest is missing archive_id.")
    return manifest


def _validate_archive_entries_and_manifest(zip_path: Path, manifest: dict[str, Any]) -> None:
    files = manifest.get("files")
    if not isinstance(files, list):
        raise CaseArchiveError("Case archive manifest files must be a list.")
    with zipfile.ZipFile(zip_path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRY_COUNT:
            raise CaseArchiveError("Case archive entry count exceeds limit.")
        info_by_name = {info.filename: info for info in infos if not info.is_dir()}
        for info in infos:
            _assert_safe_posix_rel(info.filename)
            if info.file_size > MAX_ARCHIVE_ENTRY_BYTES:
                raise CaseArchiveError("Case archive entry exceeds size limit.")
            if _compression_ratio_exceeded(info):
                raise CaseArchiveError("Case archive compression ratio exceeds limit.")
        for required in ("manifest.json", "manifest.md"):
            if required not in info_by_name:
                raise CaseArchiveError(f"Case archive missing required entry: {required}")
        for item in files:
            archive_rel = str(item.get("archive_rel_path") or "")
            _assert_safe_posix_rel(archive_rel)
            if archive_rel not in info_by_name:
                raise CaseArchiveError(f"Case archive missing file entry: {archive_rel}")
            expected_sha = str(item.get("sha256") or "")
            if len(expected_sha) != 64:
                raise CaseArchiveError("Case archive manifest contains invalid SHA256.")
            actual_sha = hashlib.sha256(archive.read(archive_rel)).hexdigest()
            if actual_sha != expected_sha:
                raise CaseArchiveError(f"Case archive SHA256 mismatch: {archive_rel}")


def _compression_ratio_exceeded(info: zipfile.ZipInfo) -> bool:
    if info.file_size <= 0:
        return False
    if info.compress_size <= 0:
        return True
    return (info.file_size / info.compress_size) > MAX_ARCHIVE_COMPRESSION_RATIO


def _extract_archive(zip_path: Path, output_dir: Path) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            _assert_safe_posix_rel(info.filename)
            output_path = (output_dir / Path(info.filename)).resolve()
            try:
                output_path.relative_to(output_dir.resolve())
            except ValueError as exc:
                raise CaseArchiveError("Case archive entry escapes restore directory.") from exc
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info, "r") as source, output_path.open("wb") as target:
                shutil.copyfileobj(source, target, length=1024 * 1024)


def _rewrite_restored_paths(runtime: RuntimePaths, case_id: str) -> dict[str, int]:
    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    counts = {"cases": 0, "evidence": 0, "commands": 0}
    with create_session(db_path) as session:
        case_record = session.get(CaseRecord, case_id)
        if case_record is None:
            raise CaseArchiveError(f"Restored case record not found: {case_id}")
        case_record.case_dir_abs = str(case_dir)
        case_record.case_dir_rel = runtime.rel_to_home(case_dir).as_posix()
        session.add(case_record)
        counts["cases"] = 1

        for evidence in session.exec(select(EvidenceRecord).where(EvidenceRecord.case_id == case_id)).all():
            if evidence.stored_rel_path:
                evidence.stored_abs_path = str(runtime.abs_from_rel(evidence.stored_rel_path))
                session.add(evidence)
                counts["evidence"] += 1

        for command in session.exec(select(CommandRecord).where(CommandRecord.case_id == case_id)).all():
            command.traceusb_home_abs = str(runtime.traceusb_home)
            command.case_dir_abs = str(case_dir)
            if command.cwd_rel:
                command.cwd_abs = str(runtime.abs_from_rel(command.cwd_rel))
            if command.stdout_rel_path:
                command.stdout_abs_path = str(runtime.abs_from_rel(command.stdout_rel_path))
            if command.stderr_rel_path:
                command.stderr_abs_path = str(runtime.abs_from_rel(command.stderr_rel_path))
            if command.evidence_rel_path:
                command.evidence_abs_path = str(runtime.abs_from_rel(command.evidence_rel_path))
            session.add(command)
            counts["commands"] += 1
        session.commit()
    return counts


def _verify_restored_files(runtime: RuntimePaths, case_id: str, manifest: dict[str, Any]) -> int:
    verified = 0
    for item in manifest["files"]:
        home_rel = str(item["home_rel_path"])
        _assert_safe_posix_rel(home_rel)
        path = runtime.abs_from_rel(home_rel)
        if not path.is_file():
            raise CaseArchiveError(f"Restored file missing: {home_rel}")
        if _sha256_file(path) != str(item["sha256"]):
            raise CaseArchiveError(f"Restored file SHA256 mismatch: {home_rel}")
        verified += 1
    read_case(runtime, case_id)
    list_evidence(runtime, case_id)
    list_commands(runtime, case_id)
    return verified
```

- [ ] **Step 2: Run restore tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py -q
Pop-Location
```

Expected: all tests in `test_case_archive.py` pass.

- [ ] **Step 3: Commit restore service**

```powershell
git add backend/app/services/case_archive.py backend/tests/test_case_archive.py
git commit -m "feat: add case archive restore service"
```

## Task 5: API Router And API Tests

**Files:**
- Create: `backend/app/api/case_archives.py`
- Modify: `backend/app/main.py`
- Modify: `backend/tests/test_case_archive.py`

- [ ] **Step 1: Add API tests**

Append to `backend/tests/test_case_archive.py`:

```python
def test_case_archive_export_api_returns_paths_and_does_not_expose_secret(tmp_path, monkeypatch):
    secret = "case-archive-secret-value"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    _, workspace, *_ = _seed_archive_case(tmp_path, "CASE-20260702-ARCHIVE-API")
    client = TestClient(app)

    response = client.post(f"/api/cases/{workspace.case_id}/archive")

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["zip_rel_path"].startswith(f"exports/case-archives/{workspace.case_id}/")
    assert payload["audit"]["action_type"] == "case.archive.exported"
    assert "MiniMax_API_KEY" not in response.text
    assert secret not in response.text


def test_case_archive_restore_api_restores_uploaded_zip_and_conflict_returns_409(tmp_path, monkeypatch):
    source_home = tmp_path / "source"
    target_home = tmp_path / "target"
    runtime, workspace, *_ = _seed_archive_case(source_home, "CASE-20260702-ARCHIVE-RESTAPI")
    archive_result = export_case_archive(runtime, workspace.case_id)
    archive_bytes = Path(archive_result["zip_abs_path"]).read_bytes()

    monkeypatch.setenv("TRACEUSB_HOME", str(target_home))
    client = TestClient(app)
    response = client.post(
        "/api/case-archives/restore",
        files={"file": ("case-archive.zip", archive_bytes, "application/zip")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == workspace.case_id
    assert payload["restored_case_dir_rel"] == f"cases/{workspace.case_id}"

    conflict = client.post(
        "/api/case-archives/restore",
        files={"file": ("case-archive.zip", archive_bytes, "application/zip")},
    )
    assert conflict.status_code == 409
```

- [ ] **Step 2: Run API tests to verify failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py::test_case_archive_export_api_returns_paths_and_does_not_expose_secret tests/test_case_archive.py::test_case_archive_restore_api_restores_uploaded_zip_and_conflict_returns_409 -q
Pop-Location
```

Expected: FAIL with 404 route not found.

- [ ] **Step 3: Implement router**

Create `backend/app/api/case_archives.py`:

```python
from fastapi import APIRouter, File, HTTPException, UploadFile

from app.api.settings import resolve_runtime_paths
from app.services.case_archive import (
    CaseArchiveConflictError,
    CaseArchiveError,
    CaseArchiveHygieneError,
    export_case_archive,
    restore_case_archive,
)


router = APIRouter(prefix="/api", tags=["case-archives"])


@router.post("/cases/{case_id}/archive")
def export_case_archive_endpoint(case_id: str):
    try:
        return export_case_archive(resolve_runtime_paths(), case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (CaseArchiveHygieneError, CaseArchiveError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/case-archives/restore")
async def restore_case_archive_endpoint(file: UploadFile = File()):
    try:
        return restore_case_archive(
            resolve_runtime_paths(),
            file.file,
            file.filename or "case-archive.zip",
        )
    except CaseArchiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (CaseArchiveHygieneError, CaseArchiveError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

Modify `backend/app/main.py`:

```python
from app.api.case_archives import router as case_archives_router
```

and include it after `case_read_router`:

```python
traceusb_app.include_router(case_archives_router)
```

- [ ] **Step 4: Run API tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py -q
Pop-Location
```

Expected: all case archive tests pass.

- [ ] **Step 5: Commit API**

```powershell
git add backend/app/api/case_archives.py backend/app/main.py backend/tests/test_case_archive.py
git commit -m "feat: expose case archive api"
```

## Task 6: Frontend Client And UI

**Files:**
- Modify: `frontend/src/api/client.ts`
- Modify: `frontend/src/pages/InvestigationNotebook.tsx`
- Modify: `frontend/src/pages/Settings.tsx`
- Modify: `frontend/src/pages/__tests__/ui-state.test.mjs`

- [ ] **Step 1: Add UI-state tests**

Append to `frontend/src/pages/__tests__/ui-state.test.mjs`:

```javascript
test("API client exposes Case Archive export and restore contracts", () => {
  const source = readSource("api/client.ts");
  const restoreFunctionSource =
    source.match(/export async function restoreCaseArchive[\s\S]*?\n}/)?.[0] ?? "";

  assert.match(source, /export interface CaseArchiveExportResponse/);
  assert.match(source, /export interface CaseArchiveRestoreResponse/);
  assert.match(source, /export async function exportCaseArchive/);
  assert.match(source, /export async function restoreCaseArchive/);
  assert.match(source, /\/api\/cases\/\$\{encodeURIComponent\(caseId\)\}\/archive/);
  assert.match(restoreFunctionSource, /new FormData\(\)/);
  assert.match(restoreFunctionSource, /\/api\/case-archives\/restore/);
  assert.doesNotMatch(restoreFunctionSource, /Content-Type/);
});

test("InvestigationNotebook renders Case Archive export panel", () => {
  const source = readPageSource("InvestigationNotebook.tsx");

  assert.match(source, /exportCaseArchive/);
  assert.match(source, /Case Archive \/ Restore/);
  assert.match(source, /导出 Case Archive/);
  assert.match(source, /完整案件工作区归档/);
  assert.match(source, /no command execution/);
  assert.match(source, /caseArchiveExportResult/);
});

test("Settings renders Case Archive restore upload panel", () => {
  const source = readPageSource("Settings.tsx");

  assert.match(source, /restoreCaseArchive/);
  assert.match(source, /选择 Case Archive ZIP/);
  assert.match(source, /恢复 Case Archive/);
  assert.match(source, /目标 case_id 已存在时会拒绝覆盖/);
  assert.match(source, /caseArchiveRestoreResult/);
});
```

- [ ] **Step 2: Run UI-state tests to verify failure**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected: FAIL on the three new case archive UI-state tests.

- [ ] **Step 3: Update API client**

In `frontend/src/api/client.ts`, add interfaces near `CaseEvidenceBundleResponse`:

```typescript
export interface CaseArchiveExportResponse {
  schema_version: string;
  case_id: string;
  archive_id: string;
  created_at?: string;
  archive_dir_abs_path: string;
  archive_dir_rel_path: string;
  manifest_json_abs_path: string;
  manifest_json_rel_path: string;
  manifest_json_sha256: string;
  manifest_md_abs_path: string;
  manifest_md_rel_path: string;
  manifest_md_sha256: string;
  zip_abs_path: string;
  zip_rel_path: string;
  zip_sha256: string;
  file_count: number;
  total_bytes: number;
  warnings: string[];
  side_effects: Record<string, boolean>;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}

export interface CaseArchiveRestoreResponse {
  schema_version: string;
  case_id: string;
  archive_id: string;
  restored_case_dir_abs: string;
  restored_case_dir_rel: string;
  archive_sha256: string;
  verified_file_count: number;
  path_rewrite_counts: {
    cases: number;
    evidence: number;
    commands: number;
  };
  warnings: string[];
  side_effects: Record<string, boolean>;
  audit: {
    action_type: string;
    audit_id?: string | null;
  };
}
```

Add functions near `saveCaseEvidenceBundle`:

```typescript
export async function exportCaseArchive(
  caseId: string
): Promise<CaseArchiveExportResponse> {
  const response = await fetch(
    `/api/cases/${encodeURIComponent(caseId)}/archive`,
    { method: "POST" }
  );
  return readJsonOrThrow<CaseArchiveExportResponse>(response, "case archive export");
}

export async function restoreCaseArchive(
  file: File
): Promise<CaseArchiveRestoreResponse> {
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch("/api/case-archives/restore", {
    method: "POST",
    body: formData
  });
  return readJsonOrThrow<CaseArchiveRestoreResponse>(response, "case archive restore");
}
```

- [ ] **Step 4: Update Investigation Notebook export panel**

In `frontend/src/pages/InvestigationNotebook.tsx`:

Import:

```typescript
  exportCaseArchive,
  type CaseArchiveExportResponse,
```

Add state in `NotebookBody`:

```typescript
  const [caseArchiveExporting, setCaseArchiveExporting] = useState(false);
  const [caseArchiveExportResult, setCaseArchiveExportResult] =
    useState<CaseArchiveExportResponse | null>(null);
```

Add handler:

```typescript
  const exportArchive = async () => {
    setCaseArchiveExporting(true);
    try {
      const payload = await exportCaseArchive(notebook.case_id);
      setCaseArchiveExportResult(payload);
      message.success("Case Archive 已导出");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Case Archive 导出失败");
    } finally {
      setCaseArchiveExporting(false);
    }
  };
```

Render after `CaseEvidenceBundlePanel`:

```tsx
      <CaseArchiveExportPanel
        loading={caseArchiveExporting}
        result={caseArchiveExportResult}
        onExport={() => void exportArchive()}
      />
```

Add component:

```tsx
function CaseArchiveExportPanel({
  loading,
  result,
  onExport
}: {
  loading: boolean;
  result: CaseArchiveExportResponse | null;
  onExport: () => void;
}) {
  return (
    <div className="panel">
      <div className="panel-heading">
        <Typography.Title level={5}>Case Archive / Restore</Typography.Title>
        <Tag color="purple">full workspace ZIP</Tag>
      </div>
      <Alert
        type="info"
        showIcon
        className="workbench-alert"
        message="完整案件工作区归档"
        description="用于换机、交接和恢复；no LLM、no command execution、不写 Graph / Task / confirmed fact。"
      />
      <Button type="primary" loading={loading} onClick={onExport}>
        导出 Case Archive
      </Button>
      {result ? (
        <Space direction="vertical" size={6} className="full-width result-block">
          <Space wrap>
            <Tag color="purple">{result.archive_id}</Tag>
            <Tag>{result.file_count} files</Tag>
            <Tag>{result.audit.action_type}</Tag>
          </Space>
          <Typography.Text copyable className="path-text">
            ZIP: {result.zip_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            Manifest: {result.manifest_json_rel_path}
          </Typography.Text>
          <Typography.Text copyable className="path-text">
            SHA256: {result.zip_sha256}
          </Typography.Text>
        </Space>
      ) : (
        <Empty description="尚未导出 Case Archive" />
      )}
    </div>
  );
}
```

- [ ] **Step 5: Update Settings restore panel**

In `frontend/src/pages/Settings.tsx`:

Import Ant Design `Upload` and type:

```typescript
  Upload,
```

Import icon:

```typescript
import { DownloadOutlined, ReloadOutlined, SaveOutlined, UploadOutlined } from "@ant-design/icons";
```

Import client:

```typescript
  restoreCaseArchive,
  type CaseArchiveRestoreResponse,
```

Import Upload type:

```typescript
import type { UploadFile as AntUploadFile } from "antd/es/upload/interface";
```

Add state:

```typescript
  const [selectedArchiveFile, setSelectedArchiveFile] = useState<File | null>(null);
  const [caseArchiveRestoring, setCaseArchiveRestoring] = useState(false);
  const [caseArchiveRestoreResult, setCaseArchiveRestoreResult] =
    useState<CaseArchiveRestoreResponse | null>(null);
```

Add handler:

```typescript
  const restoreArchive = async () => {
    if (!selectedArchiveFile) {
      message.warning("请选择 Case Archive ZIP");
      return;
    }
    setCaseArchiveRestoring(true);
    setCaseArchiveRestoreResult(null);
    try {
      const payload = await restoreCaseArchive(selectedArchiveFile);
      setCaseArchiveRestoreResult(payload);
      setSelectedArchiveFile(null);
      await loadSettings();
      await refreshRuntimeSettings();
      message.success("Case Archive 已恢复，请显式选择 Active Case");
    } catch (currentError) {
      message.error(
        currentError instanceof Error
          ? currentError.message
          : "恢复 Case Archive 失败"
      );
    } finally {
      setCaseArchiveRestoring(false);
    }
  };
```

Render a `Descriptions.Item` after `Audit Log Export`:

```tsx
            <Descriptions.Item label="Case Archive Restore">
              <Space direction="vertical" size={8} className="full-width">
                <Alert
                  type="warning"
                  showIcon
                  message="目标 case_id 已存在时会拒绝覆盖"
                  description="Restore 只恢复到当前 TRACEUSB_HOME/cases；恢复后请显式选择 Active Case。"
                />
                <Space wrap>
                  <Upload
                    beforeUpload={(file) => {
                      setSelectedArchiveFile(file);
                      setCaseArchiveRestoreResult(null);
                      return false;
                    }}
                    onRemove={() => {
                      setSelectedArchiveFile(null);
                      return true;
                    }}
                    fileList={
                      selectedArchiveFile
                        ? ([{ uid: selectedArchiveFile.name, name: selectedArchiveFile.name }] as AntUploadFile[])
                        : []
                    }
                    maxCount={1}
                  >
                    <Button icon={<UploadOutlined />}>选择 Case Archive ZIP</Button>
                  </Upload>
                  <Button
                    type="primary"
                    icon={<UploadOutlined />}
                    loading={caseArchiveRestoring}
                    disabled={!selectedArchiveFile}
                    onClick={() => void restoreArchive()}
                  >
                    恢复 Case Archive
                  </Button>
                </Space>
                {caseArchiveRestoreResult && (
                  <Alert
                    type="success"
                    showIcon
                    message="Case Archive 已恢复"
                    description={
                      <Space direction="vertical" size={4}>
                        <Typography.Text copyable>
                          Case: {caseArchiveRestoreResult.case_id}
                        </Typography.Text>
                        <Typography.Text copyable>
                          Path: {caseArchiveRestoreResult.restored_case_dir_rel}
                        </Typography.Text>
                        <Typography.Text>
                          Verified files: {caseArchiveRestoreResult.verified_file_count}
                        </Typography.Text>
                        <Typography.Text>
                          Rewritten paths: evidence {caseArchiveRestoreResult.path_rewrite_counts.evidence}, commands {caseArchiveRestoreResult.path_rewrite_counts.commands}
                        </Typography.Text>
                      </Space>
                    }
                  />
                )}
              </Space>
            </Descriptions.Item>
```

- [ ] **Step 6: Run UI-state and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes; build exits 0 with only existing Vite chunk warning if present.

- [ ] **Step 7: Commit frontend**

```powershell
git add frontend/src/api/client.ts frontend/src/pages/InvestigationNotebook.tsx frontend/src/pages/Settings.tsx frontend/src/pages/__tests__/ui-state.test.mjs
git commit -m "feat: add case archive ui"
```

## Task 7: Portable Smoke Coverage

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `backend/tests/test_smoke_portable_helpers.py`

- [ ] **Step 1: Add smoke helper source-key test**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python
def test_smoke_portable_exposes_case_archive_keys():
    source = SMOKE_PATH.read_text(encoding="utf-8")

    expected = [
        "case_archive_export_status",
        "case_archive_manifest_json_exists",
        "case_archive_manifest_md_exists",
        "case_archive_zip_exists",
        "case_archive_zip_sha256_len",
        "case_archive_contains_case_db",
        "case_archive_contains_raw_evidence",
        "case_archive_contains_command_output",
        "case_archive_no_config_or_env",
        "case_archive_audit_present",
        "case_archive_conflict_status",
        "case_restore_status",
        "case_restore_read_status",
        "case_restore_paths_recomputed",
        "case_restore_evidence_chain_intact",
        "case_restore_command_outputs_readable",
        "case_restore_audit_present",
        "case_archive_no_llm_call",
        "case_archive_no_command_execution",
        "case_archive_no_graph_task_command_side_effect",
    ]
    for key in expected:
        assert key in source
```

- [ ] **Step 2: Run helper test to verify failure**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_case_archive_keys -q
Pop-Location
```

Expected: FAIL because smoke keys are not present.

- [ ] **Step 3: Extend smoke_portable**

In `scripts/smoke_portable.py`, after Evidence Bundle Export checks, add:

```python
        case_archive = post_json(f"{BASE_URL}/api/cases/{args.case_id}/archive", {})
        case_archive_status = case_archive["status_code"]
        case_archive_payload = case_archive["json"] if case_archive_status == 200 else {}
        case_archive_zip = home / str(case_archive_payload.get("zip_rel_path", ""))
        case_archive_manifest_json = home / str(case_archive_payload.get("manifest_json_rel_path", ""))
        case_archive_manifest_md = home / str(case_archive_payload.get("manifest_md_rel_path", ""))
        case_archive_names = set()
        if case_archive_zip.is_file():
            with zipfile.ZipFile(case_archive_zip) as archive:
                case_archive_names = set(archive.namelist())
        case_archive_conflict = upload_file(
            f"{BASE_URL}/api/case-archives/restore",
            field_name="file",
            path=case_archive_zip,
            content_type="application/zip",
        )
```

If `smoke_portable.py` does not have `upload_file`, add a small multipart helper near existing HTTP helpers using `requests.post(url, files={field_name: (path.name, path.open("rb"), content_type)})` and return status / JSON.

For successful restore, create a fresh restore home:

```python
        restore_home = home.parent / "TraceUSB-restore-smoke"
        if restore_home.exists():
            shutil.rmtree(restore_home)
        shutil.copytree(home, restore_home, ignore=shutil.ignore_patterns("cases"))
        (restore_home / "cases").mkdir(parents=True, exist_ok=True)
        restore_python = restore_home / "runtime" / "python" / "python.exe"
        restore_backend = start_backend(
            home=restore_home,
            python_exe=restore_python if restore_python.is_file() else None,
            port=args.port + 1,
        )
        try:
            restore_base_url = f"http://127.0.0.1:{args.port + 1}"
            wait_for_health(restore_base_url)
            case_restore = upload_file(
                f"{restore_base_url}/api/case-archives/restore",
                field_name="file",
                path=case_archive_zip,
                content_type="application/zip",
            )
            restored_case = get_json(f"{restore_base_url}/api/cases/{args.case_id}")
            restored_evidence = get_json(f"{restore_base_url}/api/cases/{args.case_id}/evidence")
            restored_commands = get_json(f"{restore_base_url}/api/cases/{args.case_id}/commands")
            restored_audit = get_json(f"{restore_base_url}/api/cases/{args.case_id}/audit")
        finally:
            stop_backend(restore_backend)
            shutil.rmtree(restore_home, ignore_errors=True)
```

Use the actual helper names already present in `smoke_portable.py`; preserve existing cleanup behavior.

Add evidence lines:

```python
        print(f"case_archive_export_status={case_archive_status}")
        print(f"case_archive_manifest_json_exists={case_archive_manifest_json.is_file()}")
        print(f"case_archive_manifest_md_exists={case_archive_manifest_md.is_file()}")
        print(f"case_archive_zip_exists={case_archive_zip.is_file()}")
        print(f"case_archive_zip_sha256_len={len(str(case_archive_payload.get('zip_sha256', '')))}")
        print(f"case_archive_contains_case_db={'case/' + args.case_id + '/case.db' in case_archive_names}")
        print(f"case_archive_contains_raw_evidence={any(name.startswith('case/' + args.case_id + '/evidence/raw/') for name in case_archive_names)}")
        print(f"case_archive_contains_command_output={any(name.startswith('case/' + args.case_id + '/evidence/commands/') for name in case_archive_names)}")
        print(f"case_archive_no_config_or_env={not any('/config/' in name or name.endswith('.env') or name.endswith('local.env') for name in case_archive_names)}")
        print(f"case_archive_audit_present={any(event.get('action_type') == 'case.archive.exported' for event in audit_payload.get('audit_events', []))}")
        print(f"case_archive_conflict_status={case_archive_conflict['status_code']}")
        print(f"case_restore_status={case_restore['status_code']}")
        print(f"case_restore_read_status={restored_case['status_code']}")
        print(f"case_restore_paths_recomputed={str(restore_home.resolve()) in restored_case['text'] or str(restore_home.resolve()) in restored_evidence['text'] or str(restore_home.resolve()) in restored_commands['text']}")
        print(f"case_restore_evidence_chain_intact={restored_evidence['status_code'] == 200 and len(restored_evidence['json'].get('evidence', [])) > 0}")
        print(f"case_restore_command_outputs_readable={restored_commands['status_code'] == 200 and len(restored_commands['json'].get('commands', [])) > 0}")
        print(f"case_restore_audit_present={any(event.get('action_type') == 'case.archive.restored' for event in restored_audit['json'].get('audit_events', []))}")
        print(f"case_archive_no_llm_call={case_archive_payload.get('side_effects', {}).get('calls_llm') is False}")
        print(f"case_archive_no_command_execution={case_archive_payload.get('side_effects', {}).get('executes_commands') is False}")
        print(f"case_archive_no_graph_task_command_side_effect={case_archive_payload.get('side_effects', {}).get('writes_graph') is False and case_archive_payload.get('side_effects', {}).get('writes_tasks') is False and case_archive_payload.get('side_effects', {}).get('writes_command') is False}")
```

- [ ] **Step 4: Run helper test and focused backend tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py::test_smoke_portable_exposes_case_archive_keys tests/test_case_archive.py -q
Pop-Location
```

Expected: PASS.

- [ ] **Step 5: Commit smoke coverage**

```powershell
git add scripts/smoke_portable.py backend/tests/test_smoke_portable_helpers.py
git commit -m "test: add case archive smoke coverage"
```

## Task 8: Verification, Status Matrix, And Release Evidence

**Files:**
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Run focused verification**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_case_archive.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected:

- Backend focused tests pass.
- Frontend UI-state tests pass.
- Frontend build exits 0.

- [ ] **Step 2: Run full backend tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: all backend tests pass.

- [ ] **Step 3: Run embedded portable build and smoke**

Run:

```powershell
scripts\build_portable.ps1 -Clean `
  -RuntimePythonSource build\embedded-python-runtime\python `
  -RequireEmbeddedRuntime *> logs\release_checkpoints\latest-inputs\build-portable-case-archive.txt

python scripts\smoke_portable.py `
  --home dist\TraceUSB-portable `
  --require-embedded-runtime `
  --case-id CASE-20260702-CASEARCH-SMOKE *> logs\release_checkpoints\latest-inputs\portable-smoke-case-archive.txt
```

Expected:

- Build command exits 0.
- Smoke command exits 0.
- Smoke output includes all `case_archive_*` and `case_restore_*` keys with expected pass values.

- [ ] **Step 4: Update status matrix**

Add a new P1 section after Advanced Report Template / Polish:

Add this concrete section shape. While editing, replace each verification-result sentence with exact observed facts from the command logs before staging the docs; the committed matrix must not contain angle-bracket markers or generic "pass" claims without command evidence.

```markdown
## 2.20 P1 增量验证快照：Case Archive Export / Restore v1

本节记录 P1 Case Archive Export / Restore v1 增量切片验证。该切片不改变 P0 fixed `TRACEUSB_HOME/cases` 模型，也不实现 external `cases_root`。

* 快照时间：使用本轮验证完成时的北京时间时间戳。
* 增量切片：Case Archive Export / Restore v1
* 能力边界：same-version full case workspace archive；restore only into current `TRACEUSB_HOME/cases`；conflict rejects existing case；no external cases_root；no LLM；no command execution；no Graph / Task / Command / confirmed fact write.
* Backend focused tests：写入 `tests/test_case_archive.py tests/test_smoke_portable_helpers.py` 的精确通过数量和 warning 数。
* Backend full tests：写入 `python -m pytest -q` 的精确通过数量和 warning 数。
* Frontend UI-state tests：写入 `npm run test:ui-state` 的精确通过数量。
* Frontend build：写入 `npm run build` 的 exit 0 结果和已知 Vite warning 状态。
* Embedded portable build：写入 build log 路径和 exit 0 结果。
* Embedded portable smoke：写入 portable smoke log 路径、case id 和 exit 0 结果。

P1 Case Archive portable smoke 关键证据：

```text
case_archive_export_status=200
case_archive_manifest_json_exists=True
case_archive_manifest_md_exists=True
case_archive_zip_exists=True
case_archive_zip_sha256_len=64
case_archive_contains_case_db=True
case_archive_contains_raw_evidence=True
case_archive_contains_command_output=True
case_archive_no_config_or_env=True
case_archive_audit_present=True
case_archive_conflict_status=409
case_restore_status=200
case_restore_read_status=200
case_restore_paths_recomputed=True
case_restore_evidence_chain_intact=True
case_restore_command_outputs_readable=True
case_restore_audit_present=True
case_archive_no_llm_call=True
case_archive_no_command_execution=True
case_archive_no_graph_task_command_side_effect=True
```
```

Also add the row to `### 3.1 P1 增量能力矩阵`:

```markdown
| Case Archive Export / Restore v1 | `POST /api/cases/{case_id}/archive`, `POST /api/case-archives/restore`, `backend/app/services/case_archive.py`, `frontend/src/pages/InvestigationNotebook.tsx`, `frontend/src/pages/Settings.tsx`, `scripts/smoke_portable.py` | `backend/tests/test_case_archive.py`, `backend/tests/test_smoke_portable_helpers.py`, `frontend/src/pages/__tests__/ui-state.test.mjs`, frontend build, backend full tests, embedded portable smoke, relocation smoke, release distribution artifact, media verification, checkpoint `release_candidate` | `case_archive_export_status=200`, `case_archive_conflict_status=409`, `case_restore_status=200`, `case_restore_paths_recomputed=True`, `case_restore_evidence_chain_intact=True`, `case_archive_no_graph_task_command_side_effect=True` | portable smoke verified; checkpoint `release_candidate` |
```

- [ ] **Step 5: Run docs sanity**

Run:

```powershell
git diff --check
rg -n "case_archive_export_status|Case Archive Export / Restore v1|external cases_root" docs/design/22_P0_STATUS_MATRIX.md
```

Expected:

- `git diff --check` exits 0.
- `rg` shows the new section and matrix row.

- [ ] **Step 6: Commit status matrix**

```powershell
git add docs/design/22_P0_STATUS_MATRIX.md
git commit -m "docs: record case archive verification"
```

## Final Verification Gate

- [ ] **Step 1: Run final current-branch checks**

Run:

```powershell
git status --short
git diff --check
Push-Location backend
python -m pytest tests/test_case_archive.py tests/test_smoke_portable_helpers.py -q
Pop-Location
Push-Location frontend
npm run test:ui-state
Pop-Location
```

Expected:

- Working tree clean except intentionally generated ignored artifacts.
- `git diff --check` exits 0.
- Focused backend tests pass.
- Frontend UI-state tests pass.

- [ ] **Step 2: Report residual risks**

Report:

- Full release package and media verification are not required for this P1 slice unless the user asks for a release-level checkpoint.
- External `cases_root`, archive encryption/signing, cross-version migration and automatic overwrite remain future.
- Restore writes the restored case audit after conflict-free extraction and path rewrite; conflict rejection intentionally leaves no audit in the existing case.
