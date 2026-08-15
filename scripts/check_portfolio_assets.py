from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path, PurePosixPath
from typing import Any


SCHEMA_VERSION = "traceusb.portfolio_assets.v1"
LICENSE_REVIEW_STATUS = (
    "wave_d4_engineering_review_complete_human_attestation_pending"
)
MANIFEST_REL_PATH = Path("docs/assets/portfolio/manifest.json")
PORTFOLIO_ROOT_REL_PATH = Path("docs/assets/portfolio")
REQUIRED_MANUAL_REVIEW_FLAGS = (
    "real_customer_data_absent",
    "api_key_or_secret_absent",
    "personal_or_developer_absolute_path_absent",
    "third_party_brand_or_logo_absent",
    "routable_non_documentation_public_ip_absent",
)


def _jpeg_dimensions(payload: bytes) -> tuple[int, int]:
    if len(payload) < 4 or payload[:2] != b"\xff\xd8":
        raise ValueError("asset is not a JPEG file")

    offset = 2
    start_of_frame_markers = {
        0xC0,
        0xC1,
        0xC2,
        0xC3,
        0xC5,
        0xC6,
        0xC7,
        0xC9,
        0xCA,
        0xCB,
        0xCD,
        0xCE,
        0xCF,
    }
    while offset < len(payload):
        if payload[offset] != 0xFF:
            offset += 1
            continue
        while offset < len(payload) and payload[offset] == 0xFF:
            offset += 1
        if offset >= len(payload):
            break
        marker = payload[offset]
        offset += 1
        if marker in {0x01, *range(0xD0, 0xD9)}:
            continue
        if offset + 2 > len(payload):
            break
        segment_length = struct.unpack(">H", payload[offset : offset + 2])[0]
        if segment_length < 2 or offset + segment_length > len(payload):
            raise ValueError("JPEG segment is truncated")
        if marker in start_of_frame_markers:
            if segment_length < 7:
                raise ValueError("JPEG SOF segment is invalid")
            height, width = struct.unpack(">HH", payload[offset + 3 : offset + 7])
            return width, height
        offset += segment_length
    raise ValueError("JPEG dimensions were not found")


def _safe_asset_path(repo_root: Path, raw_path: Any) -> tuple[Path | None, str | None]:
    if not isinstance(raw_path, str) or not raw_path:
        return None, "asset path must be a non-empty string"
    pure_path = PurePosixPath(raw_path)
    if pure_path.is_absolute() or ".." in pure_path.parts:
        return None, f"asset path is not repository-relative: {raw_path}"
    if pure_path.suffix.lower() not in {".jpg", ".jpeg"}:
        return None, f"asset extension must match JPEG payload: {raw_path}"
    expected_prefix = PurePosixPath(PORTFOLIO_ROOT_REL_PATH.as_posix())
    if pure_path.parent != expected_prefix:
        return None, f"asset must remain directly under {expected_prefix}: {raw_path}"
    candidate = repo_root / Path(*pure_path.parts)
    resolved_candidate = candidate.resolve()
    portfolio_root = (repo_root / PORTFOLIO_ROOT_REL_PATH).resolve()
    try:
        resolved_candidate.relative_to(portfolio_root)
    except ValueError:
        return None, f"asset escapes portfolio root: {raw_path}"
    return candidate, None


def validate_portfolio_assets(repo_root: Path) -> dict[str, Any]:
    repo_root = repo_root.resolve()
    manifest_path = repo_root / MANIFEST_REL_PATH
    errors: list[str] = []
    checked_assets: list[dict[str, Any]] = []

    if not manifest_path.is_file():
        return {
            "status": "fail",
            "manifest": MANIFEST_REL_PATH.as_posix(),
            "errors": ["portfolio manifest is missing"],
            "assets": [],
        }
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "status": "fail",
            "manifest": MANIFEST_REL_PATH.as_posix(),
            "errors": [f"portfolio manifest cannot be read: {exc}"],
            "assets": [],
        }

    if manifest.get("schema_version") != SCHEMA_VERSION:
        errors.append("portfolio manifest schema_version is invalid")

    capture = manifest.get("capture_protocol")
    if not isinstance(capture, dict):
        errors.append("capture_protocol must be an object")
    else:
        if capture.get("cloud_llm_called") is not False:
            errors.append("portfolio capture must declare cloud_llm_called=false")
        if capture.get("command_executed") is not False:
            errors.append("portfolio capture must declare command_executed=false")
        if capture.get("high_risk_action_executed") is not False:
            errors.append("portfolio capture must declare high_risk_action_executed=false")
        if capture.get("scenario_id") != "multi-hop-trace-001":
            errors.append("portfolio capture must use the reviewed synthetic scenario")

    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        errors.append("provenance must be an object")
    else:
        if provenance.get("license_review_status") != LICENSE_REVIEW_STATUS:
            errors.append(
                "portfolio license review status must preserve the Wave D4 "
                "engineering-review / human-attestation boundary"
            )
        engineering_review = provenance.get("engineering_review")
        if not isinstance(engineering_review, dict):
            errors.append("provenance engineering_review must be an object")
        else:
            if engineering_review.get("tracked_media_count") != 5:
                errors.append("engineering review tracked_media_count must be 5")
            if engineering_review.get("external_media_count") != 0:
                errors.append("engineering review external_media_count must be 0")
            if engineering_review.get("bundled_font_count") != 0:
                errors.append("engineering review bundled_font_count must be 0")
            if engineering_review.get("jpeg_exif_entries") != 0:
                errors.append("engineering review jpeg_exif_entries must be 0")
            if engineering_review.get("human_manual_review_ledger_complete") is not False:
                errors.append(
                    "portfolio manifest must not claim the human Manual Review "
                    "Ledger is complete"
                )

    manual_review = manifest.get("manual_visual_review")
    if not isinstance(manual_review, dict):
        errors.append("manual_visual_review must be an object")
    else:
        for key in REQUIRED_MANUAL_REVIEW_FLAGS:
            if manual_review.get(key) is not True:
                errors.append(f"manual visual review flag is not true: {key}")

    raw_assets = manifest.get("assets")
    if not isinstance(raw_assets, list) or not raw_assets:
        errors.append("assets must be a non-empty list")
        raw_assets = []

    declared_paths: set[str] = set()
    for index, asset in enumerate(raw_assets):
        if not isinstance(asset, dict):
            errors.append(f"asset {index} must be an object")
            continue
        raw_path = asset.get("path")
        candidate, path_error = _safe_asset_path(repo_root, raw_path)
        if path_error:
            errors.append(path_error)
            continue
        assert candidate is not None and isinstance(raw_path, str)
        if raw_path in declared_paths:
            errors.append(f"duplicate asset path: {raw_path}")
            continue
        declared_paths.add(raw_path)
        if not candidate.is_file():
            errors.append(f"asset is missing: {raw_path}")
            continue
        if candidate.is_symlink():
            errors.append(f"asset must not be a symlink: {raw_path}")
            continue

        payload = candidate.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        if asset.get("sha256") != digest:
            errors.append(f"asset SHA256 mismatch: {raw_path}")
        if asset.get("bytes") != len(payload):
            errors.append(f"asset byte length mismatch: {raw_path}")
        try:
            width, height = _jpeg_dimensions(payload)
        except ValueError as exc:
            errors.append(f"{raw_path}: {exc}")
            continue
        if asset.get("width") != width or asset.get("height") != height:
            errors.append(f"asset dimensions mismatch: {raw_path}")
        if asset.get("locale") not in {"zh-CN", "en-US"}:
            errors.append(f"asset locale is invalid: {raw_path}")
        checked_assets.append(
            {
                "path": raw_path,
                "bytes": len(payload),
                "width": width,
                "height": height,
                "sha256": digest,
            }
        )

    actual_paths = {
        path.relative_to(repo_root).as_posix()
        for path in (repo_root / PORTFOLIO_ROOT_REL_PATH).glob("*.jp*g")
        if path.is_file()
    }
    missing_from_manifest = sorted(actual_paths - declared_paths)
    missing_from_tree = sorted(declared_paths - actual_paths)
    if missing_from_manifest:
        errors.append(
            "undeclared portfolio JPEG assets: " + ", ".join(missing_from_manifest)
        )
    if missing_from_tree:
        errors.append("manifest assets missing from tree: " + ", ".join(missing_from_tree))

    return {
        "status": "pass" if not errors else "fail",
        "manifest": MANIFEST_REL_PATH.as_posix(),
        "errors": errors,
        "assets": checked_assets,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate TraceUSB portfolio assets.")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    report = validate_portfolio_assets(args.repo)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
