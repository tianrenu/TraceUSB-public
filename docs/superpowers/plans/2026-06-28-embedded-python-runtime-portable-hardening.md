# Embedded Python Runtime Portable Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make TraceUSB portable smoke prove package-local embedded Python runtime and package manifest integrity instead of accidentally relying on developer-machine Python or a local venv runtime.

**Architecture:** Add a small manifest verifier script, runtime classification helpers in `smoke_portable.py`, embedded-runtime guardrails in `build_portable.ps1`, and a Windows-first runtime preparation script that consumes an already downloaded embeddable Python zip. Keep the existing local venv runtime path for development smoke, but add explicit `--require-embedded-runtime` and `-RequireEmbeddedRuntime` gates for release-hardening verification.

**Tech Stack:** Python stdlib scripts, PowerShell packaging scripts, existing FastAPI/React portable smoke, pytest text/behavior tests.

---

## Current Constraints

- Workspace is not a Git repository; replace commit steps with file checkpoints.
- Do not add command restrictions, approval gates, or default redaction.
- Do not write, read, or log real `MiniMax_API_KEY`, `.env`, token, password, or private key content.
- Do not commit embedded Python binary artifacts into this repository.
- Target runtime shape is Windows 10 / Windows 11 x64.
- No target-host internet or admin install should be required for the finished package.
- The implementation can add preparation scripts that require build-host access to an already downloaded embedded Python zip and optional wheelhouse.

## Files

- Create: `D:\Projects\TraceUSB\scripts\verify_package_manifest.py`
- Create: `D:\Projects\TraceUSB\scripts\prepare_embedded_runtime.ps1`
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`
- Modify: `D:\Projects\TraceUSB\scripts\build_portable.ps1`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`
- Create: `D:\Projects\TraceUSB\backend\tests\test_package_manifest.py`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_launcher.py`
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`
- Optional generated: `D:\Projects\TraceUSB\build\embedded-python-runtime\python\` when an embedded zip is available
- Generated package: `D:\Projects\TraceUSB\dist\TraceUSB-portable\`

## Task 1: Package Manifest Verifier Tests

**Files:**
- Create: `D:\Projects\TraceUSB\backend\tests\test_package_manifest.py`
- Later create: `D:\Projects\TraceUSB\scripts\verify_package_manifest.py`

- [ ] **Step 1: Write failing manifest verifier tests**

Create `backend/tests/test_package_manifest.py`:

```python
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "verify_package_manifest.py"
SPEC = importlib.util.spec_from_file_location("verify_package_manifest", SCRIPT_PATH)
verify_package_manifest = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(verify_package_manifest)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_manifest(home: Path, entries: list[tuple[str, Path]]) -> Path:
    manifest = home / "manifests" / "package_manifest.sha256"
    manifest.parent.mkdir(parents=True)
    lines = []
    for rel_path, path in entries:
        lines.append(f"{_sha256(path)}  {rel_path}")
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest


def test_verify_package_manifest_accepts_valid_manifest(tmp_path):
    home = tmp_path
    readme = home / "README_PORTABLE.md"
    app = home / "backend" / "app" / "main.py"
    app.parent.mkdir(parents=True)
    readme.write_text("TraceUSB\n", encoding="utf-8")
    app.write_text("print('ok')\n", encoding="utf-8")
    _write_manifest(
        home,
        [
            ("README_PORTABLE.md", readme),
            ("backend/app/main.py", app),
        ],
    )

    result = verify_package_manifest.verify_manifest(home)

    assert result.verified is True
    assert result.file_count == 2
    assert result.missing == []
    assert result.mismatched == []
    assert result.unexpected == []


def test_verify_package_manifest_reports_missing_file(tmp_path):
    home = tmp_path
    file_path = home / "README_PORTABLE.md"
    file_path.write_text("TraceUSB\n", encoding="utf-8")
    _write_manifest(home, [("README_PORTABLE.md", file_path)])
    file_path.unlink()

    result = verify_package_manifest.verify_manifest(home)

    assert result.verified is False
    assert result.missing == ["README_PORTABLE.md"]
    assert result.mismatched == []


def test_verify_package_manifest_reports_hash_mismatch(tmp_path):
    home = tmp_path
    file_path = home / "README_PORTABLE.md"
    file_path.write_text("TraceUSB\n", encoding="utf-8")
    _write_manifest(home, [("README_PORTABLE.md", file_path)])
    file_path.write_text("changed\n", encoding="utf-8")

    result = verify_package_manifest.verify_manifest(home)

    assert result.verified is False
    assert result.missing == []
    assert result.mismatched == ["README_PORTABLE.md"]


def test_verify_package_manifest_allows_runtime_generated_files_by_default(tmp_path):
    home = tmp_path
    readme = home / "README_PORTABLE.md"
    readme.write_text("TraceUSB\n", encoding="utf-8")
    _write_manifest(home, [("README_PORTABLE.md", readme)])
    runtime_settings = home / "config" / "runtime_settings.json"
    runtime_settings.parent.mkdir(parents=True)
    runtime_settings.write_text('{"active_case_id":"CASE-1"}\n', encoding="utf-8")
    case_file = home / "cases" / "CASE-1" / "case.db"
    case_file.parent.mkdir(parents=True)
    case_file.write_bytes(b"sqlite")

    result = verify_package_manifest.verify_manifest(home)

    assert result.verified is True
    assert result.unexpected == []


def test_verify_package_manifest_strict_mode_reports_unexpected_files(tmp_path):
    home = tmp_path
    readme = home / "README_PORTABLE.md"
    readme.write_text("TraceUSB\n", encoding="utf-8")
    _write_manifest(home, [("README_PORTABLE.md", readme)])
    extra = home / "backend" / "extra.tmp"
    extra.parent.mkdir(parents=True)
    extra.write_text("unexpected\n", encoding="utf-8")

    result = verify_package_manifest.verify_manifest(home, strict_extra_files=True)

    assert result.verified is False
    assert result.unexpected == ["backend/extra.tmp"]


def test_verify_package_manifest_cli_prints_machine_readable_summary(tmp_path, capsys):
    home = tmp_path
    readme = home / "README_PORTABLE.md"
    readme.write_text("TraceUSB\n", encoding="utf-8")
    _write_manifest(home, [("README_PORTABLE.md", readme)])

    exit_code = verify_package_manifest.main(["--home", str(home)])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "manifest_verified=True" in captured.out
    assert "manifest_file_count=1" in captured.out
    assert "manifest_missing_count=0" in captured.out
    assert "manifest_mismatch_count=0" in captured.out
    assert "manifest_unexpected_count=0" in captured.out


def test_verify_package_manifest_cli_fails_when_manifest_missing(tmp_path, capsys):
    exit_code = verify_package_manifest.main(["--home", str(tmp_path)])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "manifest_verified=False" in captured.out
    assert "manifest_error=missing_manifest" in captured.out
```

- [ ] **Step 2: Run tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_package_manifest.py -q
Pop-Location
```

Expected: failure because `scripts/verify_package_manifest.py` does not exist.

## Task 2: Package Manifest Verifier Implementation

**Files:**
- Create: `D:\Projects\TraceUSB\scripts\verify_package_manifest.py`

- [ ] **Step 1: Implement manifest verifier**

Create `scripts/verify_package_manifest.py`:

```python
from __future__ import annotations

import argparse
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


MANIFEST_REL_PATH = Path("manifests") / "package_manifest.sha256"
ALLOWED_GENERATED_PREFIXES = (
    "cases/",
    "logs/",
    "audit/",
    "exports/",
)
ALLOWED_GENERATED_FILES = {
    "config/runtime_settings.json",
}


@dataclass(frozen=True)
class ManifestResult:
    verified: bool
    file_count: int
    missing: list[str]
    mismatched: list[str]
    unexpected: list[str]
    error: str = ""


def normalize_rel_path(path: str | Path) -> str:
    return Path(path).as_posix().lstrip("./")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_manifest(manifest_path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for line_number, raw_line in enumerate(
        manifest_path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ValueError(f"Malformed manifest line {line_number}: {raw_line}")
        expected_hash, rel_path = parts
        normalized = normalize_rel_path(rel_path)
        if Path(normalized).is_absolute() or ".." in Path(normalized).parts:
            raise ValueError(f"Unsafe manifest path on line {line_number}: {rel_path}")
        entries[normalized] = expected_hash.lower()
    return entries


def is_allowed_generated_file(rel_path: str) -> bool:
    normalized = normalize_rel_path(rel_path)
    if normalized in ALLOWED_GENERATED_FILES:
        return True
    return any(normalized.startswith(prefix) for prefix in ALLOWED_GENERATED_PREFIXES)


def iter_package_files(home: Path) -> Iterable[str]:
    manifest_rel = MANIFEST_REL_PATH.as_posix()
    for item in home.rglob("*"):
        if not item.is_file():
            continue
        rel_path = normalize_rel_path(item.relative_to(home))
        if rel_path == manifest_rel:
            continue
        yield rel_path


def verify_manifest(home: str | Path, *, strict_extra_files: bool = False) -> ManifestResult:
    home_path = Path(home).resolve()
    manifest_path = home_path / MANIFEST_REL_PATH
    if not manifest_path.is_file():
        return ManifestResult(
            verified=False,
            file_count=0,
            missing=[],
            mismatched=[],
            unexpected=[],
            error="missing_manifest",
        )

    try:
        entries = parse_manifest(manifest_path)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return ManifestResult(
            verified=False,
            file_count=0,
            missing=[],
            mismatched=[],
            unexpected=[],
            error=f"manifest_parse_error:{exc}",
        )

    missing: list[str] = []
    mismatched: list[str] = []
    for rel_path, expected_hash in entries.items():
        path = home_path / rel_path
        if not path.is_file():
            missing.append(rel_path)
            continue
        actual_hash = sha256_file(path)
        if actual_hash.lower() != expected_hash:
            mismatched.append(rel_path)

    expected_paths = set(entries)
    unexpected: list[str] = []
    for rel_path in iter_package_files(home_path):
        if rel_path in expected_paths:
            continue
        if not strict_extra_files and is_allowed_generated_file(rel_path):
            continue
        unexpected.append(rel_path)

    unexpected.sort()
    verified = not missing and not mismatched and not unexpected
    return ManifestResult(
        verified=verified,
        file_count=len(entries),
        missing=missing,
        mismatched=mismatched,
        unexpected=unexpected,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify TraceUSB package_manifest.sha256.")
    parser.add_argument("--home", default="dist/TraceUSB-portable", help="TraceUSB portable root.")
    parser.add_argument(
        "--strict-extra-files",
        action="store_true",
        help="Fail on any file not listed in the manifest.",
    )
    return parser


def print_result(result: ManifestResult) -> None:
    print(f"manifest_verified={result.verified}")
    print(f"manifest_file_count={result.file_count}")
    print(f"manifest_missing_count={len(result.missing)}")
    print(f"manifest_mismatch_count={len(result.mismatched)}")
    print(f"manifest_unexpected_count={len(result.unexpected)}")
    if result.error:
        print(f"manifest_error={result.error}")
    if result.missing:
        print("manifest_missing=" + ";".join(result.missing))
    if result.mismatched:
        print("manifest_mismatched=" + ";".join(result.mismatched))
    if result.unexpected:
        print("manifest_unexpected=" + ";".join(result.unexpected))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = verify_manifest(args.home, strict_extra_files=args.strict_extra_files)
    print_result(result)
    return 0 if result.verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: Run tests to verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_package_manifest.py -q
Pop-Location
```

Expected: `7 passed`.

## Task 3: Runtime Classifier Tests

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`
- Later modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`

- [ ] **Step 1: Add failing runtime classifier tests**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python

def test_classify_runtime_embedded_when_runtime_info_present(tmp_path):
    python_exe = tmp_path / "runtime" / "python" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")
    (python_exe.parent / "TRACEUSB_RUNTIME_INFO.json").write_text(
        json.dumps({"runtime_kind": "embedded"}),
        encoding="utf-8",
    )

    info = smoke_portable.classify_runtime(tmp_path, python_exe)

    assert info["runtime_kind"] == "embedded"
    assert info["runtime_python_under_home"] is True
    assert info["runtime_is_embedded"] is True


def test_classify_runtime_portable_python_without_runtime_info(tmp_path):
    python_exe = tmp_path / "runtime" / "python" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")

    info = smoke_portable.classify_runtime(tmp_path, python_exe)

    assert info["runtime_kind"] == "portable_python"
    assert info["runtime_python_under_home"] is True
    assert info["runtime_is_embedded"] is False


def test_classify_runtime_venv_for_scripts_python(tmp_path):
    python_exe = tmp_path / "runtime" / "python" / "Scripts" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")

    info = smoke_portable.classify_runtime(tmp_path, python_exe)

    assert info["runtime_kind"] == "venv"
    assert info["runtime_python_under_home"] is True
    assert info["runtime_is_embedded"] is False


def test_classify_runtime_external_when_python_outside_home(tmp_path):
    external = tmp_path.parent / "external-python.exe"
    external.write_text("", encoding="utf-8")

    info = smoke_portable.classify_runtime(tmp_path, external)

    assert info["runtime_kind"] == "external"
    assert info["runtime_python_under_home"] is False
    assert info["runtime_is_embedded"] is False


def test_classify_runtime_current_python_when_no_runtime_detected(tmp_path):
    info = smoke_portable.classify_runtime(tmp_path, None)

    assert info["runtime_python"] == "current_python"
    assert info["runtime_kind"] == "current_python"
    assert info["runtime_python_under_home"] is False
    assert info["runtime_is_embedded"] is False
```

- [ ] **Step 2: Run tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: failures because `smoke_portable.classify_runtime` does not exist.

## Task 4: Runtime Classifier Implementation

**Files:**
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`

- [ ] **Step 1: Implement runtime classification helper**

In `scripts/smoke_portable.py`, add after `detect_runtime_python`:

```python
def classify_runtime(home: Path, runtime_python: Path | None) -> dict[str, Any]:
    if runtime_python is None:
        return {
            "runtime_python": "current_python",
            "runtime_kind": "current_python",
            "runtime_python_under_home": False,
            "runtime_is_embedded": False,
        }

    resolved_home = home.resolve()
    resolved_python = runtime_python.resolve()
    runtime_under_home = is_relative_to(resolved_python, resolved_home)
    rel_path = ""
    if runtime_under_home:
        rel_path = resolved_python.relative_to(resolved_home).as_posix().lower()

    runtime_kind = "external"
    runtime_is_embedded = False
    runtime_info_path = resolved_python.parent / "TRACEUSB_RUNTIME_INFO.json"
    if runtime_under_home and rel_path == "runtime/python/python.exe":
        runtime_kind = "portable_python"
        if runtime_info_path.is_file():
            try:
                runtime_info = json.loads(runtime_info_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                runtime_info = {}
            if runtime_info.get("runtime_kind") == "embedded":
                runtime_kind = "embedded"
                runtime_is_embedded = True
    elif runtime_under_home and rel_path == "runtime/python/scripts/python.exe":
        runtime_kind = "venv"

    return {
        "runtime_python": str(resolved_python),
        "runtime_kind": runtime_kind,
        "runtime_python_under_home": runtime_under_home,
        "runtime_is_embedded": runtime_is_embedded,
    }
```

- [ ] **Step 2: Run tests to verify GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: all smoke helper tests pass.

## Task 5: Smoke Manifest and Embedded Runtime Gates

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\tests\test_smoke_portable_helpers.py`
- Modify: `D:\Projects\TraceUSB\scripts\smoke_portable.py`

- [ ] **Step 1: Add failing tests for smoke CLI contract**

Append to `backend/tests/test_smoke_portable_helpers.py`:

```python

def test_smoke_parse_args_exposes_embedded_runtime_and_manifest_flags():
    parser = smoke_portable.build_parser()
    args = parser.parse_args(
        [
            "--home",
            "dist/TraceUSB-portable",
            "--require-embedded-runtime",
            "--skip-manifest-verify",
        ]
    )

    assert args.require_embedded_runtime is True
    assert args.skip_manifest_verify is True


def test_require_embedded_runtime_gate_fails_for_venv(tmp_path, capsys):
    python_exe = tmp_path / "runtime" / "python" / "Scripts" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")
    runtime_info = smoke_portable.classify_runtime(tmp_path, python_exe)

    exit_code = smoke_portable.enforce_runtime_gate(runtime_info, require_embedded=True)

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "runtime_is_embedded=False" in captured.out
    assert "require_embedded_runtime_failed=True" in captured.out


def test_require_embedded_runtime_gate_allows_embedded(tmp_path, capsys):
    python_exe = tmp_path / "runtime" / "python" / "python.exe"
    python_exe.parent.mkdir(parents=True)
    python_exe.write_text("", encoding="utf-8")
    (python_exe.parent / "TRACEUSB_RUNTIME_INFO.json").write_text(
        json.dumps({"runtime_kind": "embedded"}),
        encoding="utf-8",
    )
    runtime_info = smoke_portable.classify_runtime(tmp_path, python_exe)

    exit_code = smoke_portable.enforce_runtime_gate(runtime_info, require_embedded=True)

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "require_embedded_runtime_failed" not in captured.out
```

- [ ] **Step 2: Refactor `parse_args` into `build_parser`**

In `scripts/smoke_portable.py`, replace the current `parse_args()` with:

```python
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Smoke test a TraceUSB portable layout.")
    parser.add_argument(
        "--home",
        default="dist/TraceUSB-portable",
        help="TraceUSB portable root directory.",
    )
    parser.add_argument(
        "--python",
        default=None,
        help="Optional runtime Python executable to expose as TRACEUSB_PYTHON.",
    )
    parser.add_argument(
        "--scenario-id",
        default="multi-hop-trace-001",
        help="Built-in scenario ID to load.",
    )
    parser.add_argument(
        "--case-id",
        default="CASE-20260625-PORTABLE-SMOKE",
        help="Case ID for the scenario load smoke.",
    )
    parser.add_argument(
        "--command-id",
        default=None,
        help="Optional command ID for the command execution smoke.",
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the smoke case directory after the test.",
    )
    parser.add_argument(
        "--require-embedded-runtime",
        action="store_true",
        help="Fail before backend launch unless runtime/python/python.exe is embedded.",
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help="Skip package_manifest.sha256 verification before smoke mutates package state.",
    )
    return parser


def parse_args() -> argparse.Namespace:
    return build_parser().parse_args()
```

- [ ] **Step 3: Add `enforce_runtime_gate` helper**

Add after `classify_runtime`:

```python
def enforce_runtime_gate(runtime_info: dict[str, Any], *, require_embedded: bool) -> int:
    if require_embedded and not runtime_info["runtime_is_embedded"]:
        print(f"runtime_python={runtime_info['runtime_python']}")
        print(f"runtime_kind={runtime_info['runtime_kind']}")
        print(f"runtime_python_under_home={runtime_info['runtime_python_under_home']}")
        print(f"runtime_is_embedded={runtime_info['runtime_is_embedded']}")
        print("require_embedded_runtime_failed=True")
        return 1
    return 0
```

- [ ] **Step 4: Add manifest verification helper in smoke**

Add near other helpers:

```python
def verify_package_manifest_before_smoke(home: Path) -> dict[str, Any]:
    script_path = Path(__file__).resolve().with_name("verify_package_manifest.py")
    if not script_path.is_file():
        return {
            "manifest_verified": False,
            "manifest_file_count": 0,
            "manifest_missing_count": 0,
            "manifest_mismatch_count": 0,
            "manifest_unexpected_count": 0,
            "manifest_error": "manifest_verifier_missing",
        }
    spec = importlib.util.spec_from_file_location("verify_package_manifest", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    result = module.verify_manifest(home)
    return {
        "manifest_verified": result.verified,
        "manifest_file_count": result.file_count,
        "manifest_missing_count": len(result.missing),
        "manifest_mismatch_count": len(result.mismatched),
        "manifest_unexpected_count": len(result.unexpected),
        "manifest_error": result.error,
    }
```

Also add `import importlib.util` at the top.

- [ ] **Step 5: Integrate runtime and manifest keys in `main`**

In `main()`, after `runtime_python` detection:

```python
    runtime_info = classify_runtime(home, runtime_python)
    gate_exit = enforce_runtime_gate(
        runtime_info,
        require_embedded=args.require_embedded_runtime,
    )
    if gate_exit != 0:
        return gate_exit

    manifest_info = {
        "manifest_verified": True,
        "manifest_file_count": 0,
        "manifest_missing_count": 0,
        "manifest_mismatch_count": 0,
        "manifest_unexpected_count": 0,
        "manifest_error": "",
    }
    if not args.skip_manifest_verify:
        manifest_info = verify_package_manifest_before_smoke(home)
        if not manifest_info["manifest_verified"]:
            for key, value in manifest_info.items():
                print(f"{key}={value}")
            return 1
```

Then in the `checks` dictionary replace the current `runtime_python` item with:

```python
            "runtime_python": runtime_info["runtime_python"],
            "runtime_kind": runtime_info["runtime_kind"],
            "runtime_python_under_home": runtime_info["runtime_python_under_home"],
            "runtime_is_embedded": runtime_info["runtime_is_embedded"],
            "manifest_verified": manifest_info["manifest_verified"],
            "manifest_file_count": manifest_info["manifest_file_count"],
            "manifest_missing_count": manifest_info["manifest_missing_count"],
            "manifest_mismatch_count": manifest_info["manifest_mismatch_count"],
            "manifest_unexpected_count": manifest_info["manifest_unexpected_count"],
```

If `manifest_info["manifest_error"]` is non-empty, add:

```python
            "manifest_error": manifest_info["manifest_error"],
```

- [ ] **Step 6: Run smoke helper tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: all smoke helper tests pass.

## Task 6: Build Script Embedded Runtime Guardrails

**Files:**
- Modify: `D:\Projects\TraceUSB\backend\tests\test_launcher.py`
- Modify: `D:\Projects\TraceUSB\scripts\build_portable.ps1`

- [ ] **Step 1: Add failing build script text tests**

Append to `backend/tests/test_launcher.py`:

```python

def test_build_portable_supports_required_embedded_runtime_guardrail():
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")

    assert "[switch]$RequireEmbeddedRuntime" in script
    assert "Assert-EmbeddedRuntime" in script
    assert "TRACEUSB_RUNTIME_INFO.json" in script
    assert "runtime_kind" in script
    assert "embedded" in script
    assert "RequireEmbeddedRuntime requires -RuntimePythonSource" in script


def test_build_portable_readme_distinguishes_embedded_from_venv_runtime():
    script = (ROOT / "scripts" / "build_portable.ps1").read_text(encoding="utf-8")

    assert "embedded runtime release-hardening package" in script
    assert "development venv smoke package" in script
    assert "-RequireEmbeddedRuntime" in script
```

- [ ] **Step 2: Run tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py -q
Pop-Location
```

Expected: new tests fail because `-RequireEmbeddedRuntime` guardrail is absent.

- [ ] **Step 3: Add PowerShell parameter**

In `scripts/build_portable.ps1` parameter block, add:

```powershell
    [switch]$RequireEmbeddedRuntime,
```

- [ ] **Step 4: Add embedded runtime assertion helper**

Add after `Write-PackageManifest`:

```powershell
function Assert-EmbeddedRuntime {
    param([string]$RuntimeRoot)

    $pythonExe = Join-Path $RuntimeRoot "python.exe"
    $runtimeInfoPath = Join-Path $RuntimeRoot "TRACEUSB_RUNTIME_INFO.json"

    if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
        throw "RequireEmbeddedRuntime expected runtime/python/python.exe, but it was not found: $pythonExe"
    }
    if (-not (Test-Path -LiteralPath $runtimeInfoPath -PathType Leaf)) {
        throw "RequireEmbeddedRuntime expected TRACEUSB_RUNTIME_INFO.json, but it was not found: $runtimeInfoPath"
    }

    try {
        $runtimeInfo = Get-Content -LiteralPath $runtimeInfoPath -Raw -Encoding UTF8 | ConvertFrom-Json
    }
    catch {
        throw "RequireEmbeddedRuntime could not parse TRACEUSB_RUNTIME_INFO.json: $runtimeInfoPath"
    }

    if ($runtimeInfo.runtime_kind -ne "embedded") {
        throw "RequireEmbeddedRuntime expected runtime_kind=embedded in TRACEUSB_RUNTIME_INFO.json."
    }
}
```

- [ ] **Step 5: Enforce runtime source when required**

Before the runtime copy section, add:

```powershell
if ($RequireEmbeddedRuntime -and -not $RuntimePythonSource) {
    throw "RequireEmbeddedRuntime requires -RuntimePythonSource with a prepared embedded runtime directory."
}
```

After copying `$RuntimePythonSource`, add:

```powershell
    if ($RequireEmbeddedRuntime) {
        Assert-EmbeddedRuntime -RuntimeRoot $runtimeDestination
    }
```

Inside the no-`RuntimePythonSource` branch, keep existing venv behavior but ensure it cannot run with `-RequireEmbeddedRuntime` because the earlier guard already throws.

- [ ] **Step 6: Update generated README text**

In the `$readme` block, update Runtime Python section to include:

```markdown
There are two package modes:

- embedded runtime release-hardening package: built with `-RuntimePythonSource <prepared-embedded-runtime> -RequireEmbeddedRuntime`; smoke can enforce `--require-embedded-runtime`.
- development venv smoke package: built without `-RuntimePythonSource`; useful for local regression, but not proof of cross-machine plug-and-play.
```

- [ ] **Step 7: Run launcher tests**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py -q
Pop-Location
```

Expected: launcher tests pass.

## Task 7: Embedded Runtime Preparation Script

**Files:**
- Create: `D:\Projects\TraceUSB\scripts\prepare_embedded_runtime.ps1`
- Modify: `D:\Projects\TraceUSB\backend\tests\test_launcher.py`

- [ ] **Step 1: Add failing script presence test**

Append to `backend/tests/test_launcher.py`:

```python

def test_prepare_embedded_runtime_script_documents_zip_and_runtime_info_contract():
    script = (ROOT / "scripts" / "prepare_embedded_runtime.ps1").read_text(encoding="utf-8")

    assert "$EmbeddedZipPath" in script
    assert "$OutputDir" in script
    assert "$Wheelhouse" in script
    assert "python*._pth" in script
    assert "import site" in script
    assert "TRACEUSB_RUNTIME_INFO.json" in script
    assert "runtime_kind" in script
    assert "embedded" in script
    assert "fastapi" in script
    assert "pandas" in script
    assert "--only-binary=:all:" in script
```

- [ ] **Step 2: Run tests to verify RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_prepare_embedded_runtime_script_documents_zip_and_runtime_info_contract -q
Pop-Location
```

Expected: failure because the script does not exist.

- [ ] **Step 3: Create embedded runtime preparation script**

Create `scripts/prepare_embedded_runtime.ps1`:

```powershell
param(
    [Parameter(Mandatory = $true)]
    [string]$EmbeddedZipPath,

    [string]$OutputDir = "build\embedded-python-runtime\python",

    [string]$RequirementsPath = "packaging\requirements-runtime.txt",

    [string]$Wheelhouse = "",

    [string]$PythonExe = "python",

    [switch]$Clean
)

$ErrorActionPreference = "Stop"

function Resolve-FullPath {
    param([string]$PathValue)
    return [System.IO.Path]::GetFullPath($PathValue)
}

function Remove-DirectorySafely {
    param([string]$Target)
    if (Test-Path -LiteralPath $Target) {
        Remove-Item -LiteralPath $Target -Recurse -Force
    }
}

function Invoke-CheckedCommand {
    param(
        [string]$FilePath,
        [string[]]$ArgumentList,
        [string]$WorkingDirectory
    )
    Push-Location $WorkingDirectory
    try {
        & $FilePath @ArgumentList
        if ($LASTEXITCODE -ne 0) {
            throw "Command failed with exit code ${LASTEXITCODE}: $FilePath $($ArgumentList -join ' ')"
        }
    }
    finally {
        Pop-Location
    }
}

$repoRoot = Resolve-FullPath (Join-Path $PSScriptRoot "..")
$zipFull = Resolve-FullPath $EmbeddedZipPath
$outputFull = Resolve-FullPath (Join-Path $repoRoot $OutputDir)
$requirementsFull = Resolve-FullPath (Join-Path $repoRoot $RequirementsPath)

if (-not (Test-Path -LiteralPath $zipFull -PathType Leaf)) {
    throw "Embedded Python zip not found: $zipFull"
}
if (-not (Test-Path -LiteralPath $requirementsFull -PathType Leaf)) {
    throw "Runtime requirements file not found: $requirementsFull"
}

if ($Clean) {
    Remove-DirectorySafely -Target $outputFull
}
New-Item -ItemType Directory -Force -Path $outputFull | Out-Null
Expand-Archive -LiteralPath $zipFull -DestinationPath $outputFull -Force

$pthFiles = @(Get-ChildItem -LiteralPath $outputFull -Filter "python*._pth" -File)
if ($pthFiles.Count -ne 1) {
    throw "Expected exactly one python*._pth file in embedded runtime, found $($pthFiles.Count)."
}
$pthPath = $pthFiles[0].FullName
$pthLines = @(Get-Content -LiteralPath $pthPath -Encoding UTF8)
$normalizedLines = @()
$hasLibSitePackages = $false
$hasImportSite = $false
foreach ($line in $pthLines) {
    $trimmed = $line.Trim()
    if ($trimmed -eq "#import site") {
        $normalizedLines += "import site"
        $hasImportSite = $true
    }
    else {
        $normalizedLines += $line
        if ($trimmed -eq "Lib/site-packages") {
            $hasLibSitePackages = $true
        }
        if ($trimmed -eq "import site") {
            $hasImportSite = $true
        }
    }
}
if (-not $hasLibSitePackages) {
    $normalizedLines += "Lib/site-packages"
}
if (-not $hasImportSite) {
    $normalizedLines += "import site"
}
Set-Content -LiteralPath $pthPath -Value $normalizedLines -Encoding UTF8

$sitePackages = Join-Path $outputFull "Lib\site-packages"
New-Item -ItemType Directory -Force -Path $sitePackages | Out-Null

$pipArgs = @(
    "-m", "pip", "install",
    "--upgrade",
    "--only-binary=:all:",
    "--target", $sitePackages,
    "-r", $requirementsFull
)
if ($Wheelhouse) {
    $wheelhouseFull = Resolve-FullPath $Wheelhouse
    if (-not (Test-Path -LiteralPath $wheelhouseFull -PathType Container)) {
        throw "Wheelhouse directory not found: $wheelhouseFull"
    }
    $pipArgs += @("--no-index", "--find-links", $wheelhouseFull)
}

Invoke-CheckedCommand -FilePath $PythonExe -ArgumentList $pipArgs -WorkingDirectory $repoRoot

$embeddedPython = Join-Path $outputFull "python.exe"
if (-not (Test-Path -LiteralPath $embeddedPython -PathType Leaf)) {
    throw "Embedded runtime python.exe not found after extraction: $embeddedPython"
}

Invoke-CheckedCommand -FilePath $embeddedPython -ArgumentList @(
    "-c",
    "import fastapi, uvicorn, sqlmodel, pydantic, dotenv, httpx, pandas; print('traceusb embedded runtime imports ok')"
) -WorkingDirectory $repoRoot

$runtimeInfo = [ordered]@{
    runtime_kind = "embedded"
    python_executable = "python.exe"
    prepared_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    requirements_file = $RequirementsPath.Replace("\", "/")
    dependency_install_mode = $(if ($Wheelhouse) { "wheelhouse" } else { "pip" })
    target_platform = "win_amd64"
    notes = "No secrets. No API keys."
}
$runtimeInfoPath = Join-Path $outputFull "TRACEUSB_RUNTIME_INFO.json"
$runtimeInfo | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $runtimeInfoPath -Encoding UTF8

Write-Host "Embedded runtime prepared at: $outputFull"
Write-Host "runtime_info=$runtimeInfoPath"
```

- [ ] **Step 4: Run focused script presence test**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_launcher.py::test_prepare_embedded_runtime_script_documents_zip_and_runtime_info_contract -q
Pop-Location
```

Expected: pass.

## Task 8: Focused Verification and Development Portable Smoke

**Files:**
- No new source files unless fixing focused failures.

- [ ] **Step 1: Run focused pytest**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_package_manifest.py tests/test_smoke_portable_helpers.py tests/test_launcher.py -q
Pop-Location
```

Expected: all selected tests pass.

- [ ] **Step 2: Rebuild portable package in development mode**

Run:

```powershell
scripts\build_portable.ps1 -SkipFrontendBuild -SkipPyInstaller
```

Expected: package prepared, with development venv runtime if no embedded runtime source is supplied.

- [ ] **Step 3: Verify manifest before smoke**

Run:

```powershell
python scripts\verify_package_manifest.py --home dist\TraceUSB-portable
```

Expected:

```text
manifest_verified=True
manifest_missing_count=0
manifest_mismatch_count=0
manifest_unexpected_count=0
```

- [ ] **Step 4: Run development portable smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --scenario-id multi-hop-trace-001 --case-id CASE-20260628-runtime-dev-smoke
```

Expected new keys:

```text
runtime_kind=venv
runtime_python_under_home=True
runtime_is_embedded=False
manifest_verified=True
```

Expected existing keys still present and passing:

```text
health_status=200
evidence_search_status=200
agent_loop_status=200
command_status=200
audit_export_status=200
```

- [ ] **Step 5: Verify embedded gate fails cleanly against development venv**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --case-id CASE-20260628-runtime-gate
```

Expected: exit code `1`, no backend startup, output includes:

```text
runtime_kind=venv
runtime_is_embedded=False
require_embedded_runtime_failed=True
```

This is a positive guardrail test, not a product failure.

## Task 9: Embedded Runtime Release-Hardening Verification

**Files:**
- Generated only if embedded zip is available:
  - `D:\Projects\TraceUSB\build\embedded-python-runtime\python\`
  - `D:\Projects\TraceUSB\dist\TraceUSB-portable\`

- [ ] **Step 1: Check for embedded Python zip**

Use one of these sources:

```powershell
Get-ChildItem -Recurse -File -Path . -Filter '*embed-amd64.zip'
```

If no embedded zip is present, record that embedded-runtime smoke is pending external runtime input. Continue with docs, but do not mark embedded runtime `verified` in `22_P0_STATUS_MATRIX.md`.

- [ ] **Step 2: Prepare embedded runtime when zip exists**

Run:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath <python-embed-amd64.zip> -OutputDir build\embedded-python-runtime\python
```

Expected:

```text
Embedded runtime prepared at: ...
runtime_info=...\TRACEUSB_RUNTIME_INFO.json
```

- [ ] **Step 3: Build portable with required embedded runtime**

Run:

```powershell
scripts\build_portable.ps1 -Clean -SkipFrontendBuild -SkipPyInstaller -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime
```

Expected: package prepared and `runtime/python/TRACEUSB_RUNTIME_INFO.json` exists.

- [ ] **Step 4: Run embedded runtime smoke**

Run:

```powershell
python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime --scenario-id multi-hop-trace-001 --case-id CASE-20260628-embedded-runtime-smoke
```

Expected new keys:

```text
runtime_kind=embedded
runtime_python_under_home=True
runtime_is_embedded=True
manifest_verified=True
```

Expected existing keys:

```text
health_status=200
evidence_search_status=200
agent_loop_status=200
quick_triage_status=200
final_draft_status=200
audit_export_status=200
command_status=200
```

- [ ] **Step 5: Relocated-copy smoke**

Run:

```powershell
Remove-Item -Recurse -Force dist\TraceUSB-portable-relocated -ErrorAction SilentlyContinue
Copy-Item -Recurse -Force dist\TraceUSB-portable dist\TraceUSB-portable-relocated
python scripts\smoke_portable.py --home dist\TraceUSB-portable-relocated --require-embedded-runtime --scenario-id multi-hop-trace-001 --case-id CASE-20260628-embedded-relocated-smoke
```

Expected:

```text
settings_home_matches=True
settings_cases_root_matches=True
runtime_python_under_home=True
runtime_is_embedded=True
command_rel_paths_under_cases=True
```

## Task 10: Documentation Updates

**Files:**
- Modify: `D:\Projects\TraceUSB\docs\design\21_PORTABLE_PACKAGING.md`
- Modify: `D:\Projects\TraceUSB\docs\design\22_P0_STATUS_MATRIX.md`

- [ ] **Step 1: Update portable packaging docs**

In `docs/design/21_PORTABLE_PACKAGING.md`, update Python runtime strategy to include:

```markdown
P0 release-hardening packages should use prepared embedded Python:

```powershell
scripts\prepare_embedded_runtime.ps1 -Clean -EmbeddedZipPath <python-embed-amd64.zip> -OutputDir build\embedded-python-runtime\python
scripts\build_portable.ps1 -Clean -RuntimePythonSource build\embedded-python-runtime\python -RequireEmbeddedRuntime
python scripts\smoke_portable.py --home dist\TraceUSB-portable --require-embedded-runtime
```

`-RequireEmbeddedRuntime` requires `runtime/python/python.exe` and `runtime/python/TRACEUSB_RUNTIME_INFO.json` with `runtime_kind=embedded`.

Development venv smoke remains supported, but it is not proof of cross-machine plug-and-play.
```

Add manifest verification:

```markdown
`scripts/verify_package_manifest.py --home dist\TraceUSB-portable` validates `manifests/package_manifest.sha256`.
Smoke runs this check before mutating package state unless `--skip-manifest-verify` is used for debugging.
```

- [ ] **Step 2: Update status matrix based on actual verification**

If embedded runtime smoke and relocated smoke passed, update `docs/design/22_P0_STATUS_MATRIX.md`:

```markdown
* Backend full tests: `<new count> passed, 1 warning`
* Frontend UI-state tests: `28 passed`
* Embedded runtime smoke: `runtime_kind=embedded`, `runtime_is_embedded=True`, `manifest_verified=True`
```

Add or update matrix row:

```markdown
| Embedded Python runtime / portable hardening | `scripts/prepare_embedded_runtime.ps1`, `scripts/verify_package_manifest.py`, `scripts/smoke_portable.py --require-embedded-runtime` | `backend/tests/test_package_manifest.py`, `backend/tests/test_smoke_portable_helpers.py`, `backend/tests/test_launcher.py` | `runtime_kind=embedded`, `runtime_is_embedded=True`, `manifest_verified=True`, `settings_home_matches=True` | verified |
```

If no embedded zip was available, do not mark the row `verified`. Instead update known gap wording to:

```markdown
| 真正 embedded Python runtime smoke | pending external runtime input | Runtime preparation and smoke guardrails exist, but `runtime_kind=embedded` smoke has not run yet. |
```

## Task 11: Full Regression, Hygiene, and Secret Scan

**Files:**
- No source changes unless fixing verification failures.

- [ ] **Step 1: Run full backend tests**

Run:

```powershell
Push-Location backend
python -m pytest -q
Pop-Location
```

Expected: no failures. Existing Starlette/httpx warning is acceptable.

- [ ] **Step 2: Run frontend UI-state and build**

Run:

```powershell
Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location
```

Expected: UI-state passes and build passes. Existing Vite chunk-size warning is acceptable.

- [ ] **Step 3: Portable hygiene**

Run for any smoke case IDs used:

```powershell
Get-ChildItem dist\TraceUSB-portable\config | Select-Object Name,Length
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-runtime-dev-smoke
Test-Path dist\TraceUSB-portable\cases\CASE-20260628-embedded-runtime-smoke
netstat -ano | Select-String ':8765' | Select-String 'LISTENING'
```

Expected:

- `config` contains `local.env.example`; `runtime_settings.json` may be absent or restored depending on smoke snapshot.
- Smoke case directories are absent unless `--keep-case` was used.
- No `LISTENING` output for `8765`.

- [ ] **Step 4: Secret scan**

Run:

```powershell
rg -n --hidden --glob '!frontend/node_modules/**' --glob '!frontend/dist/**' --glob '!dist/TraceUSB-portable/runtime/**' --glob '!dist/TraceUSB-portable/frontend/dist/**' --glob '!dist/TraceUSB-portable/backend/.venv/**' --glob '!backend/.venv/**' --glob '!logs/claude_reviews/**' --glob '!*.map' '(?i)(api[_-]?key|secret|token|private[_-]?key)\s*[:=]\s*[A-Za-z0-9_\-]{20,}|-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----' .
```

Expected: no real secrets. Existing fake fixture `portable-secret-value` in `backend/tests/test_minimax_client.py` may appear.

## Task 12: Final Checkpoint

**Files:**
- Review all changed files.

- [ ] **Step 1: File checkpoint**

Run:

```powershell
Get-ChildItem scripts\verify_package_manifest.py,scripts\prepare_embedded_runtime.ps1,scripts\smoke_portable.py,scripts\build_portable.ps1,backend\tests\test_package_manifest.py,backend\tests\test_smoke_portable_helpers.py,backend\tests\test_launcher.py,docs\design\21_PORTABLE_PACKAGING.md,docs\design\22_P0_STATUS_MATRIX.md | Select-Object FullName,Length,LastWriteTime
```

- [ ] **Step 2: Report exact verification status**

Final response must distinguish:

- Repo hardening implemented and tested.
- Development venv smoke status.
- Embedded runtime smoke status.
- Whether an embedded zip was available.
- Whether status matrix was marked `verified` or left as pending external runtime input.

- [ ] **Step 3: Stop condition**

Do not mark the long-running TraceUSB project goal complete. This slice advances the project but does not complete the full TraceUSB objective.

## Self-Review Notes

- Spec coverage: Tasks cover runtime preparation, classification, manifest verification, build guardrails, smoke guardrails, docs, status matrix, and secret scan.
- Scope: This is one cohesive packaging hardening slice. EVTX, DOCX/PDF, field mapping, and command restrictions remain out of scope.
- TDD: Each production script change has a failing test step first where practical. `prepare_embedded_runtime.ps1` is covered by text-contract tests and runtime smoke when an embedded zip is available.
- External dependency: Embedded runtime smoke requires an actual Windows embeddable Python zip. If absent, do not claim embedded runtime verified.
