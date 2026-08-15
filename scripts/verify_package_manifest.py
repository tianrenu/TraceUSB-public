from __future__ import annotations

import argparse
import hashlib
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


class ManifestResult:
    def __init__(
        self,
        *,
        verified: bool,
        file_count: int,
        missing: list[str],
        mismatched: list[str],
        unexpected: list[str],
        error: str = "",
    ) -> None:
        self.verified = verified
        self.file_count = file_count
        self.missing = missing
        self.mismatched = mismatched
        self.unexpected = unexpected
        self.error = error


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
        manifest_path.read_text(encoding="utf-8-sig").splitlines(),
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
