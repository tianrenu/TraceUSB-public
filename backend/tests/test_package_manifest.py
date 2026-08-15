from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path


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


def test_verify_package_manifest_accepts_powershell_utf8_bom_manifest(tmp_path):
    home = tmp_path
    readme = home / "README_PORTABLE.md"
    readme.write_text("TraceUSB\n", encoding="utf-8")
    manifest = _write_manifest(home, [("README_PORTABLE.md", readme)])
    manifest.write_text(manifest.read_text(encoding="utf-8"), encoding="utf-8-sig")

    result = verify_package_manifest.verify_manifest(home)

    assert result.verified is True
    assert result.mismatched == []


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
