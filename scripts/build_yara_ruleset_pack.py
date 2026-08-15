from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import zipfile


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.yara_ruleset_pack import (  # noqa: E402
    YaraRuleSource,
    build_yara_ruleset_manifest,
    load_yara_ruleset_pack,
)
from app.services.yara_x_profile import (  # noqa: E402
    YARA_RULESET_LICENSE_MAX_BYTES,
    YARA_RULE_SOURCE_MAX_BYTES,
    YARA_RULE_SOURCE_MAX_FILES,
    YARA_RULE_SOURCE_MIN_FILES,
    YARA_RULE_SOURCE_TOTAL_MAX_BYTES,
)


_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Build one deterministic TraceUSB yara_ruleset Evidence ZIP. "
            "Provenance and license fields remain operator declarations."
        )
    )
    parser.add_argument("--rules-dir", required=True)
    parser.add_argument("--license-file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument(
        "--source-kind",
        required=True,
        choices=(
            "git_repository",
            "release_archive",
            "vendor_provided",
            "local_curated",
        ),
    )
    parser.add_argument("--source-uri", default="")
    parser.add_argument("--revision", required=True)
    parser.add_argument("--license-expression", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    rules_root = _canonical_directory(Path(args.rules_dir), "rules directory")
    license_path = _canonical_file(
        Path(args.license_file),
        "license file",
    )
    output = Path(args.output).expanduser().resolve(strict=False)
    if output.exists() and not args.force:
        raise ValueError("output already exists; use --force to replace it")
    output.parent.mkdir(parents=True, exist_ok=True)
    _canonical_directory(output.parent, "output parent")

    license_bytes = _read_bounded(
        license_path,
        YARA_RULESET_LICENSE_MAX_BYTES,
        "license file",
    )
    rule_paths = sorted(
        (
            path
            for path in rules_root.rglob("*")
            if path.suffix.lower() in {".yar", ".yara"}
        ),
        key=lambda path: path.relative_to(rules_root).as_posix(),
    )
    if not (
        YARA_RULE_SOURCE_MIN_FILES
        <= len(rule_paths)
        <= YARA_RULE_SOURCE_MAX_FILES
    ):
        raise ValueError(
            "rules directory must contain 1 to 32 .yar/.yara files"
        )
    rules: list[YaraRuleSource] = []
    total_rule_bytes = 0
    for path in rule_paths:
        canonical = _canonical_file(path, "rule source")
        relative = canonical.relative_to(rules_root).as_posix()
        content = _read_bounded(
            canonical,
            YARA_RULE_SOURCE_MAX_BYTES,
            "rule source",
        )
        total_rule_bytes += len(content)
        if total_rule_bytes > YARA_RULE_SOURCE_TOTAL_MAX_BYTES:
            raise ValueError("total rule source bytes exceed the limit")
        rules.append(
            YaraRuleSource(
                path=f"rules/{relative}",
                size=len(content),
                sha256=sha256(content).hexdigest(),
                content=content,
            )
        )

    manifest = build_yara_ruleset_manifest(
        name=args.name,
        version=args.version,
        source_kind=args.source_kind,
        source_uri=args.source_uri,
        source_revision=args.revision,
        license_expression=args.license_expression,
        license_bytes=license_bytes,
        rules=rules,
    )
    archive_bytes = _build_archive(manifest, license_bytes, rules)
    protected_values = tuple(
        value
        for name in (
            "MiniMax_API_KEY",
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
        )
        if (value := os.environ.get(name, ""))
    )
    verified = load_yara_ruleset_pack(
        io.BytesIO(archive_bytes),
        protected_values=protected_values,
    )

    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{output.name}.",
        suffix=".tmp",
        dir=output.parent,
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "wb") as destination:
            destination.write(archive_bytes)
            destination.flush()
            os.fsync(destination.fileno())
        if output.exists() and not args.force:
            raise ValueError("output appeared during build; refusing overwrite")
        os.replace(temp_path, output)
    finally:
        temp_path.unlink(missing_ok=True)

    with output.open("rb") as stream:
        final = load_yara_ruleset_pack(
            stream,
            protected_values=protected_values,
        )
    if final.public_metadata() != verified.public_metadata():
        output.unlink(missing_ok=True)
        raise RuntimeError("written YARA Ruleset Pack failed final verification")

    print("yara_ruleset_pack_built=True")
    print(f"output={output}")
    print(f"archive_size={len(archive_bytes)}")
    print(f"archive_sha256={sha256(archive_bytes).hexdigest()}")
    print(f"rule_file_count={len(rules)}")
    print(f"total_rule_bytes={total_rule_bytes}")
    print(
        "payload_files_manifest_sha256="
        f"{verified.payload_files_manifest_sha256}"
    )
    print("provenance_status=operator_declared_not_cryptographically_verified")
    print("license_review_status=operator_declared_not_legally_verified")
    return 0


def _build_archive(
    manifest: dict,
    license_bytes: bytes,
    rules: list[YaraRuleSource],
) -> bytes:
    manifest_bytes = (
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    entries = [
        ("manifest.json", manifest_bytes),
        ("licenses/RULESET_LICENSE.txt", license_bytes),
        *[(item.path, item.content) for item in rules],
    ]
    buffer = io.BytesIO()
    with zipfile.ZipFile(
        buffer,
        mode="w",
        compression=zipfile.ZIP_STORED,
        allowZip64=True,
    ) as archive:
        archive.comment = b""
        for name, content in entries:
            info = zipfile.ZipInfo(
                filename=name,
                date_time=(1980, 1, 1, 0, 0, 0),
            )
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return buffer.getvalue()


def _canonical_directory(path: Path, label: str) -> Path:
    resolved = path.expanduser().resolve(strict=True)
    value = resolved.lstat()
    if (
        not stat.S_ISDIR(value.st_mode)
        or resolved.is_symlink()
        or int(getattr(value, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError(f"{label} must be a canonical directory")
    return resolved


def _canonical_file(path: Path, label: str) -> Path:
    requested = path.expanduser()
    resolved = requested.resolve(strict=True)
    value = resolved.lstat()
    if (
        not stat.S_ISREG(value.st_mode)
        or value.st_nlink != 1
        or requested.is_symlink()
        or resolved.is_symlink()
        or int(getattr(value, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError(f"{label} must be a private canonical regular file")
    return resolved


def _read_bounded(path: Path, limit: int, label: str) -> bytes:
    size = path.stat().st_size
    if not 1 <= size <= limit:
        raise ValueError(f"{label} size is invalid")
    with path.open("rb") as source:
        value = source.read(limit + 1)
    if len(value) != size or len(value) > limit:
        raise ValueError(f"{label} changed or exceeds its size limit")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
