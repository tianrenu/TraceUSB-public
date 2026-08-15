# P0 Release Evidence Checkpoint Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a deterministic project-level release checkpoint tool that turns current P0 verification evidence into JSON and Markdown artifacts without claiming unverified embedded runtime support.

**Architecture:** Add `scripts/release_checkpoint.py` as a stdlib-only aggregator. It parses existing command outputs, imports existing manifest/runtime helpers, performs lightweight package hygiene checks, and writes project-level artifacts under `logs/release_checkpoints/<timestamp>/`.

**Tech Stack:** Python stdlib, existing `scripts/verify_package_manifest.py`, existing `scripts/smoke_portable.py`, pytest.

---

## File Structure

- Create: `scripts/release_checkpoint.py`
  - Owns CLI parsing, evidence parsing, check result construction, known-gap classification, JSON/Markdown writing.
- Create: `backend/tests/test_release_checkpoint.py`
  - Unit tests for parsing, status classification, artifact writing, known gaps, and conclusion logic.
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
  - Document release checkpoint workflow and relationship to embedded runtime gate.
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
  - Reference the latest generated checkpoint and reproduction commands.

## Task 1: Add Failing Parser And Status Tests

**Files:**
- Create: `backend/tests/test_release_checkpoint.py`

- [ ] **Step 1: Write failing tests for key/value parsing and command status**

```python
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "release_checkpoint.py"
SPEC = importlib.util.spec_from_file_location("release_checkpoint", SCRIPT_PATH)
release_checkpoint = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(release_checkpoint)


def test_parse_key_value_output_reads_smoke_keys():
    parsed = release_checkpoint.parse_key_value_output(
        "health_status=200\nruntime_kind=venv\nmapping_template_list_has_saved=True\n"
    )

    assert parsed["health_status"] == "200"
    assert parsed["runtime_kind"] == "venv"
    assert parsed["mapping_template_list_has_saved"] == "True"


def test_command_output_without_file_is_unknown(tmp_path):
    result = release_checkpoint.check_command_output(
        check_id="backend_tests",
        title="Backend full tests",
        output_path=None,
        exit_code=None,
        required_markers=["passed"],
    )

    assert result["status"] == "unknown"
    assert "not provided" in result["summary"]


def test_nonzero_command_exit_code_is_fail(tmp_path):
    output = tmp_path / "pytest.txt"
    output.write_text("1 failed, 10 passed\n", encoding="utf-8")

    result = release_checkpoint.check_command_output(
        check_id="backend_tests",
        title="Backend full tests",
        output_path=output,
        exit_code=1,
        required_markers=["passed"],
    )

    assert result["status"] == "fail"
    assert result["evidence"]["exit_code"] == 1
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
Pop-Location
```

Expected: collection fails because `scripts/release_checkpoint.py` does not exist.

## Task 2: Implement Minimal Parser And Command Status

**Files:**
- Create: `scripts/release_checkpoint.py`

- [ ] **Step 1: Implement parser and command check**

```python
from __future__ import annotations

from pathlib import Path
from typing import Any


Status = str


def parse_key_value_output(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key:
            result[key] = value.strip()
    return result


def make_check(
    check_id: str,
    title: str,
    status: Status,
    summary: str,
    *,
    evidence: dict[str, Any] | None = None,
    blocker_reason: str = "",
    unblock_condition: str = "",
) -> dict[str, Any]:
    return {
        "id": check_id,
        "title": title,
        "status": status,
        "summary": summary,
        "evidence": evidence or {},
        "blocker_reason": blocker_reason,
        "unblock_condition": unblock_condition,
    }


def check_command_output(
    *,
    check_id: str,
    title: str,
    output_path: Path | None,
    exit_code: int | None,
    required_markers: list[str],
) -> dict[str, Any]:
    if output_path is None or exit_code is None:
        return make_check(check_id, title, "unknown", "Command output or exit code was not provided.")
    path = Path(output_path)
    if not path.is_file():
        return make_check(
            check_id,
            title,
            "unknown",
            f"Command output file does not exist: {path}",
            evidence={"output_path": str(path), "exit_code": exit_code},
        )
    text = path.read_text(encoding="utf-8", errors="replace")
    missing = [marker for marker in required_markers if marker not in text]
    if exit_code != 0:
        return make_check(
            check_id,
            title,
            "fail",
            f"Command exited with {exit_code}.",
            evidence={"output_path": str(path), "exit_code": exit_code, "missing_markers": missing},
        )
    if missing:
        return make_check(
            check_id,
            title,
            "unknown",
            "Command succeeded but expected summary markers were not found.",
            evidence={"output_path": str(path), "exit_code": exit_code, "missing_markers": missing},
        )
    return make_check(
        check_id,
        title,
        "pass",
        "Command output and exit code indicate success.",
        evidence={"output_path": str(path), "exit_code": exit_code},
    )
```

- [ ] **Step 2: Run tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
Pop-Location
```

Expected: parser/status tests pass.

## Task 3: Add Runtime, Hygiene, Gaps, And Conclusion Tests

**Files:**
- Modify: `backend/tests/test_release_checkpoint.py`

- [ ] **Step 1: Add failing tests**

```python
def test_venv_runtime_marks_embedded_runtime_blocked(tmp_path):
    python_exe = tmp_path / "runtime" / "python" / "Scripts" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")

    checks = release_checkpoint.build_runtime_checks(tmp_path)
    embedded = next(item for item in checks if item["id"] == "embedded_runtime")

    assert embedded["status"] == "blocked"
    assert "embed-amd64.zip" in embedded["unblock_condition"]


def test_hygiene_fails_when_real_local_env_is_packaged(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "local.env.example").write_text("MiniMax_API_KEY=\n", encoding="utf-8")
    (config / "local.env").write_text("MiniMax_API_KEY=secret\n", encoding="utf-8")

    result = release_checkpoint.check_portable_hygiene(tmp_path, smoke_case_id="CASE-SMOKE")

    assert result["status"] == "fail"
    assert "local.env" in result["summary"]


def test_conclusion_prefers_fail_over_unknown_and_blocked():
    checks = [
        release_checkpoint.make_check("a", "A", "blocked", "blocked"),
        release_checkpoint.make_check("b", "B", "fail", "failed"),
        release_checkpoint.make_check("c", "C", "unknown", "unknown"),
    ]

    assert release_checkpoint.determine_conclusion(checks) == "failed"
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
Pop-Location
```

Expected: fails because runtime/hygiene/conclusion helpers are missing.

## Task 4: Implement Runtime, Hygiene, Gaps, And Conclusion

**Files:**
- Modify: `scripts/release_checkpoint.py`

- [ ] **Step 1: Implement imports and helpers**

Implementation requirements:

- Import existing helper modules by file path using `importlib.util`.
- Use `smoke_portable.detect_runtime_python()` and `smoke_portable.classify_runtime()`.
- Use socket connect to check `127.0.0.1:8765`.
- Treat packaged `config/local.env` as fail.
- Treat non-embedded runtime as `embedded_runtime=blocked`.

- [ ] **Step 2: Run tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
Pop-Location
```

Expected: tests pass.

## Task 5: Add Artifact Writer And CLI Tests

**Files:**
- Modify: `backend/tests/test_release_checkpoint.py`

- [ ] **Step 1: Add failing artifact tests**

```python
def test_write_checkpoint_artifacts_stays_outside_cases(tmp_path):
    output_root = tmp_path / "logs" / "release_checkpoints"
    checks = [release_checkpoint.make_check("backend_tests", "Backend tests", "pass", "ok")]
    checkpoint = release_checkpoint.build_checkpoint_payload(
        project_root=tmp_path,
        portable_home=tmp_path / "dist" / "TraceUSB-portable",
        checks=checks,
        known_gaps=release_checkpoint.default_known_gaps(),
        evidence_files=[],
        generated_at_utc="2026-06-28T15:00:00Z",
    )

    result = release_checkpoint.write_checkpoint_artifacts(checkpoint, output_root)

    assert result["json_path"].is_file()
    assert result["markdown_path"].is_file()
    assert "cases" not in result["json_path"].parts
    assert "checkpoint_sha256" in result
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
Pop-Location
```

Expected: fails because artifact helpers are missing.

## Task 6: Implement Artifact Writer And CLI

**Files:**
- Modify: `scripts/release_checkpoint.py`

- [ ] **Step 1: Implement JSON/Markdown writer**

Implementation requirements:

- Create timestamped directory below `--output-root`.
- Write `checkpoint.json` and `checkpoint.md`.
- Compute SHA256 for copied evidence files and generated artifacts.
- Markdown must include status table, known gaps, runtime section, evidence files, and reproduction commands.

- [ ] **Step 2: Implement CLI**

CLI arguments:

```text
--home
--output-root
--backend-pytest-output
--backend-pytest-exit-code
--frontend-ui-output
--frontend-ui-exit-code
--frontend-build-output
--frontend-build-exit-code
--smoke-output
--smoke-exit-code
--smoke-case-id
--generated-at-utc
```

- [ ] **Step 3: Run tests and verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py -q
Pop-Location
```

Expected: tests pass.

## Task 7: Generate Real Checkpoint And Update Docs

**Files:**
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
- Generate: `logs/release_checkpoints/<timestamp>/checkpoint.json`
- Generate: `logs/release_checkpoints/<timestamp>/checkpoint.md`

- [ ] **Step 1: Run verification commands and capture output**

Commands:

```powershell
New-Item -ItemType Directory -Force logs\release_checkpoints\latest-inputs

Push-Location backend
python -m pytest -q *> ..\logs\release_checkpoints\latest-inputs\backend-pytest.txt
$backendExit=$LASTEXITCODE
Pop-Location

Push-Location frontend
npm run test:ui-state *> ..\logs\release_checkpoints\latest-inputs\frontend-ui.txt
$frontendUiExit=$LASTEXITCODE
npm run build *> ..\logs\release_checkpoints\latest-inputs\frontend-build.txt
$frontendBuildExit=$LASTEXITCODE
Pop-Location

python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-RCHK-SMOKE *> logs\release_checkpoints\latest-inputs\portable-smoke.txt
$smokeExit=$LASTEXITCODE
```

- [ ] **Step 2: Generate checkpoint**

```powershell
python scripts\release_checkpoint.py `
  --home dist\TraceUSB-portable `
  --backend-pytest-output logs\release_checkpoints\latest-inputs\backend-pytest.txt `
  --backend-pytest-exit-code $backendExit `
  --frontend-ui-output logs\release_checkpoints\latest-inputs\frontend-ui.txt `
  --frontend-ui-exit-code $frontendUiExit `
  --frontend-build-output logs\release_checkpoints\latest-inputs\frontend-build.txt `
  --frontend-build-exit-code $frontendBuildExit `
  --smoke-output logs\release_checkpoints\latest-inputs\portable-smoke.txt `
  --smoke-exit-code $smokeExit `
  --smoke-case-id CASE-20260628-RCHK-SMOKE
```

- [ ] **Step 3: Update status matrix**

Add the generated checkpoint path, conclusion, and command set to `docs/design/22_P0_STATUS_MATRIX.md`.

- [ ] **Step 4: Document packaging workflow**

Add a short `Release Evidence Checkpoint` section to `docs/design/21_PORTABLE_PACKAGING.md`.

## Task 8: Final Verification

**Files:**
- All touched files.

- [ ] **Step 1: Run targeted tests**

```powershell
Push-Location backend
python -m pytest tests/test_release_checkpoint.py tests/test_smoke_portable_helpers.py tests/test_package_manifest.py -q
Pop-Location
```

- [ ] **Step 2: Run syntax checks**

```powershell
python -m py_compile scripts\release_checkpoint.py
```

- [ ] **Step 3: Inspect checkpoint outcome**

```powershell
Get-ChildItem logs\release_checkpoints -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Get-Content logs\release_checkpoints\<latest>\checkpoint.md -TotalCount 80
```

Expected:

- `conclusion` is `feature_complete_candidate` while runtime is venv.
- `embedded_runtime` is `blocked`, not `pass`.
- Artifacts are under `logs/release_checkpoints`, not `cases`.

- [ ] **Step 4: Check no real key leaked into generated checkpoint**

```powershell
rg -n "MiniMax_API_KEY=.+[A-Za-z0-9_-]{12,}" logs\release_checkpoints docs\design scripts backend\tests
```

Expected: no real API key value; only example values and variable names may appear.

## Non-Git Workspace Note

This workspace is not a Git repository. Replace commit steps with a final changed-file summary and fresh verification evidence.
