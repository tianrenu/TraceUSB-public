#!/usr/bin/env python3
"""Capture a private pip resolver report for third-party source review.

This command intentionally contacts the caller-configured package index through
pip. It never persists or prints pip stdout/stderr because those streams may
contain credential-bearing index URLs. The raw report and capture manifest must
remain ignored or live outside the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


SCHEMA_VERSION = "traceusb.python_resolver_capture.v1"
INPUT_FILES = (
    "backend/pyproject.toml",
    "packaging/requirements-runtime.txt",
    "packaging/requirements-build.txt",
)
CAPTURE_PROFILE = {
    "resolver": "pip-install-dry-run",
    "ignore_installed": True,
    "no_input": True,
    "editable_project": "backend[dev]",
    "requirements_files": ["packaging/requirements-build.txt"],
}


class CaptureFailure(RuntimeError):
    """Raised when a safe resolver capture cannot be completed."""


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _run_git(repo: Path, args: Sequence[str]) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        raise CaptureFailure(f"git {' '.join(args)} failed")
    return completed.stdout.decode("utf-8", errors="replace").strip()


def _is_ignored(repo: Path, path: Path) -> bool:
    try:
        relative = path.resolve().relative_to(repo).as_posix()
    except ValueError:
        return True
    completed = subprocess.run(
        ["git", "check-ignore", "--no-index", "--", relative],
        cwd=repo,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return completed.returncode == 0


def _require_private_path(repo: Path, path: Path) -> Path:
    resolved = path.resolve()
    if not _is_ignored(repo, resolved):
        raise CaptureFailure(
            "resolver capture artifacts inside the repository must use an ignored path"
        )
    return resolved


def _input_inventory(repo: Path) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for relative in INPUT_FILES:
        path = repo / relative
        if not path.is_file():
            raise CaptureFailure(f"required capture input missing: {relative}")
        payload = path.read_bytes()
        result.append(
            {
                "path": relative,
                "bytes": len(payload),
                "sha256": _sha256(payload),
            }
        )
    return result


def _egg_info_dirs(repo: Path) -> set[Path]:
    backend = (repo / "backend").resolve()
    result = set()
    for path in backend.glob("*.egg-info"):
        resolved = path.resolve()
        if (
            resolved.parent != backend
            or not resolved.name.endswith(".egg-info")
            or not resolved.is_dir()
        ):
            raise CaptureFailure("unexpected egg-info path during capture")
        result.add(resolved)
    return result


def _cleanup_new_egg_info(repo: Path, before: set[Path]) -> None:
    for path in sorted(_egg_info_dirs(repo) - before):
        backend = (repo / "backend").resolve()
        if path.parent != backend or not path.name.endswith(".egg-info"):
            raise CaptureFailure("refusing unsafe egg-info cleanup")
        shutil.rmtree(path)


def capture(
    repo: Path,
    output_dir: Path,
    *,
    timeout_seconds: int,
    retries: int,
) -> dict[str, object]:
    repo = repo.resolve()
    if not (repo / ".git").is_dir():
        raise CaptureFailure(f"not a Git repository: {repo}")
    if timeout_seconds <= 0 or retries < 0:
        raise ValueError("timeout_seconds must be positive and retries non-negative")

    output_dir = _require_private_path(repo, output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = _require_private_path(repo, output_dir / "pip-report.json")
    manifest_path = _require_private_path(
        repo, output_dir / "capture-manifest.json"
    )
    if report_path.exists() or manifest_path.exists():
        raise CaptureFailure(
            "capture output already exists; use a new empty output directory"
        )

    inputs = _input_inventory(repo)
    egg_info_before = _egg_info_dirs(repo)
    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--dry-run",
        "--ignore-installed",
        "--no-input",
        "--disable-pip-version-check",
        "--timeout",
        str(timeout_seconds),
        "--retries",
        str(retries),
        "--report",
        str(report_path),
        "-e",
        str(repo / "backend") + "[dev]",
        "-r",
        str(repo / "packaging" / "requirements-build.txt"),
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=repo,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    finally:
        _cleanup_new_egg_info(repo, egg_info_before)
    if completed.returncode != 0:
        if report_path.exists():
            report_path.unlink()
        raise CaptureFailure(
            f"pip resolver capture failed with exit code {completed.returncode}; "
            "stdout/stderr were not retained because they may contain index URLs"
        )
    if not report_path.is_file():
        raise CaptureFailure("pip completed without writing the resolver report")

    raw_report = report_path.read_bytes()
    try:
        report = json.loads(raw_report.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        report_path.unlink(missing_ok=True)
        raise CaptureFailure("pip resolver report is not valid UTF-8 JSON") from exc
    if not isinstance(report, dict) or not isinstance(report.get("install"), list):
        report_path.unlink(missing_ok=True)
        raise CaptureFailure("pip resolver report schema is incomplete")
    if not report["install"]:
        report_path.unlink(missing_ok=True)
        raise CaptureFailure("pip resolver report has an empty install set")

    core = {
        "schema_version": SCHEMA_VERSION,
        "head": _run_git(repo, ["rev-parse", "HEAD"]),
        "capture_profile": CAPTURE_PROFILE,
        "inputs": inputs,
        "python": {
            "implementation": platform.python_implementation(),
            "version": platform.python_version(),
            "platform": sys.platform,
            "machine": platform.machine(),
        },
        "report_file": "pip-report.json",
        "report_sha256": _sha256(raw_report),
    }
    manifest = {
        **core,
        "capture_id": "TPPY-" + _sha256(_canonical_json_bytes(core))[:12],
        "captured_at": datetime.now(timezone.utc)
        .astimezone()
        .isoformat(timespec="seconds"),
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return {
        "capture_id": manifest["capture_id"],
        "report_path": str(report_path),
        "manifest_path": str(manifest_path),
        "report_packages": len(report["install"]),
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("build/open-source-readiness/python-resolver-capture"),
    )
    parser.add_argument("--timeout-seconds", type=int, default=120)
    parser.add_argument("--retries", type=int, default=5)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        result = capture(
            args.repo,
            args.output_dir,
            timeout_seconds=args.timeout_seconds,
            retries=args.retries,
        )
        print(
            "python_dependency_capture_status=pass "
            f"capture_id={result['capture_id']} "
            f"report_packages={result['report_packages']}"
        )
        return 0
    except (CaptureFailure, OSError, ValueError) as exc:
        print(
            f"python_dependency_capture_status=error error={exc}",
            file=sys.stderr,
        )
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
