#!/usr/bin/env python3
"""Deterministic public-source readiness audit for TraceUSB.

The auditor intentionally does not:
- access the network;
- read ignored files or environment variable values;
- rewrite Git history;
- claim that dependency inventory is legal advice or a completed license audit.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import subprocess
import sys
import tomllib
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Iterable, Sequence


SCHEMA_VERSION = "traceusb.open_source_readiness.v1"
REVIEW_SCHEMA_VERSION = "traceusb.open_source_manual_review.v1"
DEFAULT_MAX_BLOB_BYTES = 5 * 1024 * 1024

REVIEW_DISPOSITIONS = {
    "pending",
    "accepted_for_publication",
    "requires_remediation",
}
REVIEW_RATIONALE_CODES = {
    "false_positive",
    "license_and_attribution_reviewed",
    "metadata_approved",
    "non_publish_surface_reviewed",
    "other_verified",
    "synthetic_or_documentation_only",
}
REVIEW_EVIDENCE_REF_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")

REQUIRED_PUBLIC_FILES = (
    "README.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "LICENSE",
    "NOTICE",
    ".github/workflows/ci.yml",
)

REQUIRED_PROVENANCE_FILES = (
    "runtime/agent/codex-source.lock.json",
    "runtime/agent/patches/codex-b24aa201-traceusb-runtime-call-id.patch",
    "runtime/agent/patches/cargo-xwin-0.23.0-clang-resource-intrinsics.patch",
    "runtime/agent/licenses/cargo-xwin-0.23.0-LICENSE",
)

REQUIRED_GITIGNORE_ENTRIES = (
    ".env",
    ".codex/",
    ".traceusb-verify-tmp/",
    ".venv/",
    "*.egg-info/",
    "build/",
    "cases/",
    "config/local.env",
    "dist/",
    "logs/",
    "node_modules/",
)

FORBIDDEN_ROOTS = {
    ".codex",
    ".traceusb-verify-tmp",
    ".venv",
    "audit",
    "build",
    "cases",
    "dist",
    "exports",
    "logs",
    "node_modules",
}

FORBIDDEN_SUFFIXES = {
    ".7z",
    ".db",
    ".dll",
    ".dylib",
    ".exe",
    ".gz",
    ".msi",
    ".pcap",
    ".pcapng",
    ".pyd",
    ".rar",
    ".so",
    ".sqlite",
    ".sqlite3",
    ".tar",
    ".zip",
}

ASSET_SUFFIXES = {
    ".bmp",
    ".doc",
    ".docx",
    ".gif",
    ".ico",
    ".jpeg",
    ".jpg",
    ".odt",
    ".otf",
    ".pdf",
    ".png",
    ".ppt",
    ".pptx",
    ".svg",
    ".ttf",
    ".webp",
    ".woff",
    ".woff2",
    ".xls",
    ".xlsx",
}

SENSITIVE_BASENAMES = {
    ".env",
    "auth.json",
    "credentials.json",
    "id_dsa",
    "id_ed25519",
    "id_rsa",
    "local.env",
    "secrets.json",
}

SENSITIVE_NAME_PARTS = (
    ".claude_session_id",
    "credential",
    "private-key",
    "private_key",
    "session-token",
)

SAFE_VALUE_MARKERS = (
    "changeme",
    "dummy",
    "example",
    "fake",
    "placeholder",
    "redacted",
    "sample",
    "synthetic",
    "test",
    "your_",
    "<",
    "${",
)

DOCUMENTATION_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
)
NUMERIC_TOOLCHAIN_VERSION = ".".join(("14", "44", "17", "14"))

# Full SHA256 fingerprints of real-world identifiers that are known to be
# prohibited from the public history. Raw values are intentionally not retained.
PROHIBITED_IDENTIFIER_SHA256 = {
    "3c3f9f3db3e1f0dfc220e80401b1623f60993b60e84b04141b3880e8f9e0f027",
}

KNOWN_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private_key",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    ),
    ("github_classic_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("github_fine_grained_token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b")),
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("openai_api_key", re.compile(r"\bsk-[A-Za-z0-9]{32,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
)

GENERIC_SECRET_ASSIGNMENT = re.compile(
    r"""(?ix)
    \b(api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|
       password|passwd|secret|token)
    \b\s*[:=]\s*
    (?P<quote>["'])
    (?P<value>[^"'`\r\n]{8,})
    (?P=quote)
    """
)

GENERIC_BARE_SECRET_ASSIGNMENT = re.compile(
    r"""(?imx)
    ^\s*(api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|
          password|passwd|secret|token)
    \s*=\s*(?P<value>[A-Za-z0-9_./+=-]{8,})\s*$
    """
)

CREDENTIAL_URL = re.compile(
    r"\b(?:https?|postgres(?:ql)?|mysql|mongodb(?:\+srv)?):"
    r"//[^/\s:@]+:(?P<password>[^@\s/]{4,})@",
    re.IGNORECASE,
)

IPV4_PATTERN = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
WINDOWS_USER_PATTERN = re.compile(
    r"(?i)\b[A-Z]:\\Users\\(?P<name>[^\\/\s\"']+)"
)
WINDOWS_HOST_PATTERN = re.compile(r"\b(?:DESKTOP|LAPTOP|WIN)-[A-Z0-9]{5,15}\b")
ORGANIZATION_PATTERN = re.compile(
    r"(?P<name>[\u4e00-\u9fffA-Za-z0-9·（）()_-]{2,30}"
    r"(?:集团有限公司|有限责任公司|有限公司))"
)


@dataclass(frozen=True)
class Finding:
    id: str
    gate: str
    severity: str
    rule_id: str
    path: str
    location: str
    message: str
    evidence_fingerprint: str
    review_key: str


class AuditFailure(RuntimeError):
    """Raised when the audit cannot complete."""


def _sha12(value: bytes | str) -> str:
    if isinstance(value, str):
        value = value.encode("utf-8", errors="replace")
    return hashlib.sha256(value).hexdigest()[:12]


def _sha256(value: bytes | str) -> str:
    if isinstance(value, str):
        value = value.encode("utf-8", errors="replace")
    return hashlib.sha256(value).hexdigest()


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _run_git(
    repo: Path,
    args: Sequence[str],
    *,
    input_bytes: bytes | None = None,
) -> bytes:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        raise AuditFailure(f"git {' '.join(args)} failed: {stderr or 'no stderr'}")
    return completed.stdout


def _run_git_no_match_ok(repo: Path, args: Sequence[str]) -> bytes:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode not in (0, 1):
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        raise AuditFailure(f"git {' '.join(args)} failed: {stderr or 'no stderr'}")
    return completed.stdout


def _decode_lines(payload: bytes) -> list[str]:
    return payload.decode("utf-8", errors="replace").splitlines()


def _split_nul(payload: bytes) -> list[str]:
    return [
        item.decode("utf-8", errors="surrogateescape")
        for item in payload.split(b"\0")
        if item
    ]


def _is_exact_lfs_pointer(payload: bytes) -> bool:
    payload = payload.replace(b"\r\n", b"\n")
    if not payload.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
        return False
    if len(payload) > 1024:
        return False
    try:
        lines = payload.decode("ascii", errors="strict").splitlines()
    except UnicodeDecodeError:
        return False
    has_oid = any(
        re.fullmatch(r"oid sha256:[0-9a-f]{64}", line) for line in lines[1:]
    )
    has_size = any(re.fullmatch(r"size [0-9]+", line) for line in lines[1:])
    return has_oid and has_size


def _tracked_lfs_pointer_paths(repo: Path) -> list[str]:
    paths = _split_nul(_run_git(repo, ["ls-files", "-z"]))
    pointer_paths: list[str] = []
    for path in paths:
        candidate = repo / path
        try:
            with candidate.open("rb") as stream:
                payload = stream.read(1025)
        except (OSError, ValueError):
            continue
        if _is_exact_lfs_pointer(payload):
            pointer_paths.append(_normalize_path(path))
    return pointer_paths


def _normalize_path(value: str) -> str:
    normalized = value.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _path_rule(path: str) -> tuple[str, str] | None:
    normalized = _normalize_path(path)
    pure = PurePosixPath(normalized)
    if not pure.parts:
        return None
    root = pure.parts[0].lower()
    name = pure.name.lower()
    suffix = pure.suffix.lower()
    if root in FORBIDDEN_ROOTS:
        return ("forbidden_root", f"source-only tree禁止包含root目录：{root}/")
    if suffix in FORBIDDEN_SUFFIXES:
        return ("forbidden_artifact", f"source-only tree禁止包含artifact类型：{suffix}")
    if name in SENSITIVE_BASENAMES and not name.endswith(".example"):
        return ("sensitive_path", f"credential-bearing路径禁止进入Git：{pure.name}")
    if suffix in {".key", ".p12", ".pfx", ".pem"}:
        return ("private_key_path", f"private-key/certificate secret路径禁止进入Git：{suffix}")
    if any(part in name for part in SENSITIVE_NAME_PARTS):
        return ("sensitive_path", f"credential/session路径需要移出Git：{pure.name}")
    return None


def _is_safe_placeholder(value: str, context: str) -> bool:
    lowered = f"{value} {context}".lower()
    return any(marker in lowered for marker in SAFE_VALUE_MARKERS)


def _is_public_review_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    if not isinstance(ip, ipaddress.IPv4Address):
        return False
    if any(ip in network for network in DOCUMENTATION_NETWORKS):
        return False
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    return True


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


class AuditBuilder:
    def __init__(self) -> None:
        self._findings: list[Finding] = []
        self._dedupe: set[tuple[str, str, str, str]] = set()

    def add(
        self,
        *,
        gate: str,
        severity: str,
        rule_id: str,
        path: str,
        location: str,
        message: str,
        evidence: bytes | str,
    ) -> None:
        evidence_digest = _sha256(evidence)
        fingerprint = evidence_digest[:12]
        key = (rule_id, path, "-", fingerprint)
        if key in self._dedupe:
            return
        self._dedupe.add(key)
        normalized_path = path or "-"
        normalized_location = location or "-"
        review_key = _sha256(
            _canonical_json_bytes(
                {
                    "evidence_sha256": evidence_digest,
                    "gate": gate,
                    "location": normalized_location,
                    "path": normalized_path,
                    "rule_id": rule_id,
                }
            )
        )
        self._findings.append(
            Finding(
                id=f"OSR-{len(self._findings) + 1:04d}",
                gate=gate,
                severity=severity,
                rule_id=rule_id,
                path=normalized_path,
                location=normalized_location,
                message=message,
                evidence_fingerprint=fingerprint,
                review_key=review_key,
            )
        )

    @property
    def findings(self) -> list[Finding]:
        return sorted(
            self._findings,
            key=lambda item: (
                {"blocker": 0, "manual_review": 1, "warning": 2}[item.severity],
                item.gate,
                item.rule_id,
                item.path,
                item.location,
            ),
        )


def _scan_text(
    builder: AuditBuilder,
    *,
    text: str,
    path: str,
    location_prefix: str,
) -> None:
    for rule_id, pattern in KNOWN_SECRET_PATTERNS:
        for match in pattern.finditer(text):
            line = _line_number(text, match.start())
            value = match.group(0)
            context_start = max(0, match.start() - 80)
            context_end = min(len(text), match.end() + 80)
            context = text[context_start:context_end]
            if _is_safe_placeholder(value, context):
                builder.add(
                    gate="repository_history",
                    severity="warning",
                    rule_id=f"{rule_id}_placeholder",
                    path=path,
                    location=f"{location_prefix}:line:{line}",
                    message="检测到明确标注的synthetic/test Secret placeholder；未按真实Secret阻断。",
                    evidence=value,
                )
            else:
                builder.add(
                    gate="repository_history",
                    severity="blocker",
                    rule_id=rule_id,
                    path=path,
                    location=f"{location_prefix}:line:{line}",
                    message="检测到高置信Secret格式；报告仅保存fingerprint，不输出原值。",
                    evidence=value,
                )

    for match in CREDENTIAL_URL.finditer(text):
        password = match.group("password")
        line = _line_number(text, match.start())
        if _is_safe_placeholder(password, match.group(0)):
            severity = "warning"
            suffix = "_placeholder"
            message = "检测到placeholder credential URL；请保持为synthetic值。"
        else:
            severity = "blocker"
            suffix = ""
            message = "检测到包含credential的URL；报告仅保存fingerprint。"
        builder.add(
            gate="repository_history",
            severity=severity,
            rule_id=f"credential_url{suffix}",
            path=path,
            location=f"{location_prefix}:line:{line}",
            message=message,
            evidence=password,
        )

    assignment_matches = list(GENERIC_SECRET_ASSIGNMENT.finditer(text))
    assignment_matches.extend(GENERIC_BARE_SECRET_ASSIGNMENT.finditer(text))
    for match in assignment_matches:
        value = match.group("value")
        line = _line_number(text, match.start())
        context = text[max(0, match.start() - 80) : min(len(text), match.end() + 80)]
        test_context = (
            path.startswith("backend/tests/")
            or path.startswith("samples/")
            or path.startswith("docs/superpowers/")
            or path.endswith("_test.py")
            or path.startswith("scripts/audit_open_source_readiness.py")
        )
        if _is_safe_placeholder(value, context) or test_context:
            severity = "warning"
            rule_id = "credential_assignment_placeholder"
            message = "检测到明确placeholder credential assignment；未按真实Secret阻断。"
        else:
            severity = "manual_review"
            rule_id = "credential_assignment"
            message = "检测到低置信credential assignment；需要人工确认，报告不输出原值。"
        builder.add(
            gate="repository_history",
            severity=severity,
            rule_id=rule_id,
            path=path,
            location=f"{location_prefix}:line:{line}",
            message=message,
            evidence=value,
        )

    seen_ips: set[str] = set()
    for match in IPV4_PATTERN.finditer(text):
        value = match.group(0)
        if value in seen_ips or not _is_public_review_ip(value):
            continue
        seen_ips.add(value)
        full_fingerprint = hashlib.sha256(value.encode("utf-8")).hexdigest()
        if full_fingerprint in PROHIBITED_IDENTIFIER_SHA256:
            builder.add(
                gate="repository_history",
                severity="blocker",
                rule_id="known_customer_identifier",
                path=path,
                location=f"{location_prefix}:line:{_line_number(text, match.start())}",
                message=(
                    "检测到已知禁止公开的真实调查标识fingerprint；"
                    "报告不保留原值，必须在visibility前处置Git history。"
                ),
                evidence=value,
            )
            continue
        if value == NUMERIC_TOOLCHAIN_VERSION and path in {
            "backend/tests/test_agent_runtime_build_contract.py",
            "scripts/build_agent_runtime.ps1",
        }:
            builder.add(
                gate="repository_history",
                severity="warning",
                rule_id="numeric_toolchain_version",
                path=path,
                location=f"{location_prefix}:line:{_line_number(text, match.start())}",
                message="四段数字是clang resource/toolchain version，不是网络标识。",
                evidence=value,
            )
            continue
        builder.add(
            gate="repository_history",
            severity="manual_review",
            rule_id="public_ipv4",
            path=path,
            location=f"{location_prefix}:line:{_line_number(text, match.start())}",
            message="检测到非documentation-range public IPv4；需确认不是客户/真实调查标识。",
            evidence=value,
        )

    for pattern, rule_id, message in (
        (
            WINDOWS_USER_PATTERN,
            "windows_user_path",
            "检测到Windows user profile路径；需确认username不是个人/客户标识。",
        ),
        (
            WINDOWS_HOST_PATTERN,
            "windows_hostname",
            "检测到Windows hostname；需确认是synthetic identifier。",
        ),
        (
            ORGANIZATION_PATTERN,
            "organization_name",
            "检测到可能的机构/客户名称；需人工确认公开适用性。",
        ),
    ):
        seen: set[str] = set()
        for match in pattern.finditer(text):
            value = match.group(0)
            lowered = value.lower()
            if value in seen:
                continue
            if (
                rule_id == "organization_name"
                and path == "scripts/audit_open_source_readiness.py"
            ):
                continue
            if any(
                marker in lowered
                for marker in ("<", "example", "sample", "synthetic", "traceusb")
            ):
                continue
            seen.add(value)
            severity = "manual_review"
            effective_rule_id = rule_id
            effective_message = message
            if (
                rule_id == "windows_user_path"
                and match.groupdict().get("name", "").lower()
                in {"finance01", "operator"}
            ):
                severity = "warning"
                effective_rule_id = "synthetic_windows_user_path"
                effective_message = (
                    "Windows user profile使用已确认的synthetic identifier。"
                )
            builder.add(
                gate="repository_history",
                severity=severity,
                rule_id=effective_rule_id,
                path=path,
                location=f"{location_prefix}:line:{_line_number(text, match.start())}",
                message=effective_message,
                evidence=value,
            )


def _collect_ref_inventory(repo: Path) -> list[dict[str, str]]:
    lines = _decode_lines(
        _run_git(repo, ["for-each-ref", "--format=%(refname)%00%(objectname)"])
    )
    refs: list[dict[str, str]] = []
    for line in lines:
        if "\0" not in line:
            raise AuditFailure("unexpected git for-each-ref output")
        name, oid = line.split("\0", 1)
        refs.append({"name": name, "object_id": oid})
    return refs


def _resolve_publish_refs(repo: Path, values: Sequence[str]) -> list[dict[str, str]]:
    resolved: list[dict[str, str]] = []
    for value in values or ("HEAD",):
        oid = _run_git(repo, ["rev-parse", "--verify", f"{value}^{{commit}}"])
        resolved.append(
            {
                "name": value,
                "object_id": oid.decode("ascii", errors="strict").strip(),
            }
        )
    return resolved


def _collect_history_objects(
    repo: Path, refs: Sequence[dict[str, str]]
) -> tuple[dict[str, set[str]], dict[str, tuple[str, int]]]:
    revision_args = [item["object_id"] for item in refs]
    if not revision_args:
        raise AuditFailure("repository has no refs to audit")
    lines = _decode_lines(_run_git(repo, ["rev-list", "--objects", *revision_args]))
    paths_by_oid: dict[str, set[str]] = defaultdict(set)
    object_ids: list[str] = []
    for line in lines:
        oid, _, path = line.partition(" ")
        object_ids.append(oid)
        if path:
            paths_by_oid[oid].add(_normalize_path(path))
    unique_ids = sorted(set(object_ids))
    batch_input = ("\n".join(unique_ids) + "\n").encode("ascii")
    metadata_lines = _decode_lines(
        _run_git(
            repo,
            ["cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)"],
            input_bytes=batch_input,
        )
    )
    metadata: dict[str, tuple[str, int]] = {}
    for line in metadata_lines:
        parts = line.split()
        if len(parts) != 3:
            raise AuditFailure(f"unexpected git cat-file metadata: {line}")
        oid, object_type, raw_size = parts
        metadata[oid] = (object_type, int(raw_size))
    if set(metadata) != set(unique_ids):
        raise AuditFailure("git object metadata coverage mismatch")
    return paths_by_oid, metadata


def _read_blobs_batch(repo: Path, object_ids: Sequence[str]) -> dict[str, bytes]:
    if not object_ids:
        return {}
    completed = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=repo,
        input=("\n".join(object_ids) + "\n").encode("ascii"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        raise AuditFailure(f"git cat-file --batch failed: {stderr or 'no stderr'}")
    payload = completed.stdout
    offset = 0
    blobs: dict[str, bytes] = {}
    for expected_oid in object_ids:
        newline = payload.find(b"\n", offset)
        if newline < 0:
            raise AuditFailure("truncated git cat-file --batch header")
        header = payload[offset:newline].decode("ascii", errors="strict")
        parts = header.split()
        if len(parts) != 3:
            raise AuditFailure(f"unexpected git cat-file --batch header: {header}")
        oid, object_type, raw_size = parts
        size = int(raw_size)
        if oid != expected_oid or object_type != "blob":
            raise AuditFailure(
                f"git cat-file --batch object mismatch: expected {expected_oid}, got {header}"
            )
        start = newline + 1
        end = start + size
        if end >= len(payload) or payload[end : end + 1] != b"\n":
            raise AuditFailure(f"truncated git cat-file --batch payload for {oid}")
        blobs[oid] = payload[start:end]
        offset = end + 1
    if offset != len(payload):
        raise AuditFailure("unexpected trailing bytes from git cat-file --batch")
    return blobs


def _scan_candidate_tree(
    repo: Path,
    builder: AuditBuilder,
    *,
    max_blob_bytes: int,
) -> tuple[list[str], list[str]]:
    tracked = sorted(_split_nul(_run_git(repo, ["ls-files", "-z"])))
    candidates = sorted(
        set(
            _split_nul(
                _run_git(
                    repo,
                    ["ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                )
            )
        )
    )
    for path in candidates:
        normalized = _normalize_path(path)
        rule = _path_rule(normalized)
        if rule:
            rule_id, message = rule
            builder.add(
                gate="source_only_boundary",
                severity="blocker",
                rule_id=rule_id,
                path=normalized,
                location="working-tree",
                message=message,
                evidence=normalized,
            )
        absolute = repo / Path(*PurePosixPath(normalized).parts)
        if not absolute.is_file():
            builder.add(
                gate="source_only_boundary",
                severity="blocker",
                rule_id="candidate_file_unreadable",
                path=normalized,
                location="working-tree",
                message="candidate source file不存在或不可读，审计无法完成。",
                evidence=normalized,
            )
            continue
        size = absolute.stat().st_size
        if size > max_blob_bytes:
            builder.add(
                gate="repository_history",
                severity="blocker",
                rule_id="candidate_file_oversized",
                path=normalized,
                location="working-tree",
                message=f"candidate file为{size} bytes，超过自动扫描上限{max_blob_bytes}。",
                evidence=f"{normalized}:{size}",
            )
            continue
        payload = absolute.read_bytes()
        if b"\0" not in payload:
            _scan_text(
                builder,
                text=payload.decode("utf-8", errors="replace"),
                path=normalized,
                location_prefix="working-tree",
            )
    return tracked, candidates


def _scan_history(
    repo: Path,
    builder: AuditBuilder,
    *,
    refs: Sequence[dict[str, str]],
    max_blob_bytes: int,
) -> tuple[int, int, list[str]]:
    paths_by_oid, metadata = _collect_history_objects(repo, refs)
    blob_count = 0
    total_blob_bytes = 0
    history_paths: set[str] = set()
    scannable_oids: list[str] = []
    for oid, (object_type, size) in sorted(metadata.items()):
        if object_type != "blob":
            continue
        blob_count += 1
        total_blob_bytes += size
        paths = sorted(paths_by_oid.get(oid) or {f"<blob:{oid[:12]}>"})
        history_paths.update(path for path in paths if not path.startswith("<blob:"))
        for path in paths:
            rule = _path_rule(path)
            if rule:
                rule_id, message = rule
                builder.add(
                    gate="source_only_boundary",
                    severity="blocker",
                    rule_id=f"history_{rule_id}",
                    path=path,
                    location=f"blob:{oid[:12]}",
                    message=f"Git history中{message}",
                    evidence=f"{oid}:{path}",
                )
        if size > max_blob_bytes:
            for path in paths:
                builder.add(
                    gate="repository_history",
                    severity="blocker",
                    rule_id="history_blob_oversized",
                    path=path,
                    location=f"blob:{oid[:12]}",
                    message=f"history blob为{size} bytes，超过自动扫描上限{max_blob_bytes}。",
                    evidence=f"{oid}:{size}",
                )
            continue
        scannable_oids.append(oid)

    blob_payloads = _read_blobs_batch(repo, scannable_oids)
    for oid in scannable_oids:
        size = metadata[oid][1]
        paths = sorted(paths_by_oid.get(oid) or {f"<blob:{oid[:12]}>"})
        payload = blob_payloads[oid]
        if len(payload) != size:
            raise AuditFailure(f"blob size mismatch for {oid}")
        if b"\0" in payload:
            continue
        text = payload.decode("utf-8", errors="replace")
        for path in paths:
            _scan_text(
                builder,
                text=text,
                path=path,
                location_prefix=f"blob:{oid[:12]}",
            )
    return blob_count, total_blob_bytes, sorted(history_paths)


def _dependency_inventory(repo: Path, builder: AuditBuilder) -> dict[str, object]:
    inventory: dict[str, object] = {}
    pyproject_path = repo / "backend" / "pyproject.toml"
    python_dependencies: list[str] = []
    python_dev_dependencies: list[str] = []
    if pyproject_path.is_file():
        pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        project = pyproject.get("project", {})
        python_dependencies = list(project.get("dependencies", []))
        optional = project.get("optional-dependencies", {})
        python_dev_dependencies = list(optional.get("dev", []))
    inventory["python"] = {
        "direct": python_dependencies,
        "dev": python_dev_dependencies,
        "hash_locked_transitive": False,
    }
    if python_dependencies:
        builder.add(
            gate="third_party_and_provenance",
            severity="manual_review",
            rule_id="python_dependency_license_review",
            path="backend/pyproject.toml",
            location="project.dependencies",
            message=(
                "Python direct/transitive dependency许可证与实际resolved versions需要人工复核；"
                "当前没有hash-locked transitive set。"
            ),
            evidence="\n".join(python_dependencies),
        )

    package_lock_path = repo / "frontend" / "package-lock.json"
    npm_packages: list[dict[str, str]] = []
    npm_missing_license = 0
    if package_lock_path.is_file():
        package_lock = json.loads(package_lock_path.read_text(encoding="utf-8"))
        for path, metadata in sorted(package_lock.get("packages", {}).items()):
            if not path:
                continue
            name = path.removeprefix("node_modules/")
            license_name = str(metadata.get("license") or "UNKNOWN")
            if license_name == "UNKNOWN":
                npm_missing_license += 1
            npm_packages.append(
                {
                    "name": name,
                    "version": str(metadata.get("version") or "UNKNOWN"),
                    "license": license_name,
                }
            )
    license_counts = Counter(item["license"] for item in npm_packages)
    inventory["npm"] = {
        "package_count": len(npm_packages),
        "license_counts": dict(sorted(license_counts.items())),
        "missing_license_count": npm_missing_license,
        "packages": npm_packages,
    }
    if npm_packages:
        builder.add(
            gate="third_party_and_provenance",
            severity="manual_review",
            rule_id="npm_dependency_license_review",
            path="frontend/package-lock.json",
            location="packages",
            message=(
                f"npm lock包含{len(npm_packages)}个packages；license metadata仅作inventory，"
                "仍需人工兼容性复核。"
            ),
            evidence=json.dumps(inventory["npm"], sort_keys=True),
        )
    return inventory


def _provenance_and_surface(
    repo: Path,
    builder: AuditBuilder,
    candidates: Sequence[str],
) -> dict[str, object]:
    candidate_set = {_normalize_path(path) for path in candidates}
    for path in REQUIRED_PUBLIC_FILES:
        if path not in candidate_set:
            builder.add(
                gate="public_repository_surface",
                severity="blocker",
                rule_id="required_public_file_missing",
                path=path,
                location="working-tree",
                message="缺少public repository必需文件。",
                evidence=path,
            )
    for path in REQUIRED_PROVENANCE_FILES:
        if path not in candidate_set:
            builder.add(
                gate="third_party_and_provenance",
                severity="blocker",
                rule_id="required_provenance_file_missing",
                path=path,
                location="working-tree",
                message="缺少Codex-derived Runtime source-only provenance文件。",
                evidence=path,
            )

    gitignore_path = repo / ".gitignore"
    if gitignore_path.is_file():
        ignored_entries = {
            line.strip()
            for line in gitignore_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        for entry in REQUIRED_GITIGNORE_ENTRIES:
            if entry not in ignored_entries:
                builder.add(
                    gate="source_only_boundary",
                    severity="blocker",
                    rule_id="gitignore_boundary_missing",
                    path=".gitignore",
                    location="working-tree",
                    message=f"source-only boundary缺少.gitignore entry：{entry}",
                    evidence=entry,
                )

    codex_source_files = sorted(
        path
        for path in candidate_set
        if path.startswith("runtime/agent/") and path.endswith(".rs")
    )
    patch_only = not codex_source_files
    if not patch_only:
        builder.add(
            gate="third_party_and_provenance",
            severity="manual_review",
            rule_id="vendored_codex_source_modification_notice",
            path="runtime/agent",
            location="working-tree",
            message=(
                "检测到vendored Codex .rs source；必须人工复核Apache-2.0 "
                "Section 4(b) modification notice mapping。"
            ),
            evidence="\n".join(codex_source_files),
        )

    asset_files = sorted(
        path for path in candidate_set if PurePosixPath(path).suffix.lower() in ASSET_SUFFIXES
    )
    if asset_files:
        builder.add(
            gate="third_party_and_provenance",
            severity="manual_review",
            rule_id="asset_license_review",
            path="<multiple>",
            location="working-tree",
            message=f"检测到{len(asset_files)}个素材/文档binary，需要人工确认来源与许可证。",
            evidence="\n".join(asset_files),
        )
    return {
        "codex_runtime_boundary": "patch_only" if patch_only else "vendored_source",
        "codex_source_files": codex_source_files,
        "asset_files": asset_files,
    }


def _repository_metadata(
    repo: Path,
    builder: AuditBuilder,
    *,
    local_refs: Sequence[dict[str, str]],
    publish_refs: Sequence[dict[str, str]],
) -> dict[str, object]:
    head = _run_git(repo, ["rev-parse", "HEAD"]).decode("ascii").strip()
    branch = (
        _run_git(repo, ["branch", "--show-current"])
        .decode("utf-8", errors="replace")
        .strip()
    )
    status_lines = _decode_lines(_run_git(repo, ["status", "--porcelain=v1"]))
    if status_lines:
        builder.add(
            gate="repository_history",
            severity="manual_review",
            rule_id="working_tree_not_clean",
            path=".",
            location="working-tree",
            message=(
                "工作区存在未提交改动；本次candidate scan可用于开发，但最终visibility "
                "Gate必须在clean commit上重跑。"
            ),
            evidence="\n".join(status_lines),
        )

    author_lines = _decode_lines(
        _run_git(repo, ["log", "--all", "--format=%ae", "--no-merges"])
    )
    author_emails = sorted(set(value.strip() for value in author_lines if value.strip()))
    for email in author_emails:
        builder.add(
            gate="repository_history",
            severity="manual_review",
            rule_id="commit_author_email",
            path="<commit-metadata>",
            location="all-refs",
            message="commit author email需要用户确认是否适合公开及是否保留匿名署名。",
            evidence=email,
        )

    publish_oids = {item["object_id"] for item in publish_refs}
    non_publish_refs = [
        item for item in local_refs if item["object_id"] not in publish_oids
    ]
    if non_publish_refs:
        builder.add(
            gate="repository_history",
            severity="manual_review",
            rule_id="local_refs_outside_publish_set",
            path="<git-refs>",
            location="local",
            message=(
                f"本地有{len(non_publish_refs)}个ref不直接指向声明publish commit；"
                "最终必须与git ls-remote结果和发布策略对齐。"
            ),
            evidence=json.dumps(non_publish_refs, sort_keys=True),
        )

    origin_main_divergence: dict[str, int] | None = None
    ref_names = {item["name"] for item in local_refs}
    if "refs/remotes/origin/main" in ref_names:
        counts = (
            _run_git(repo, ["rev-list", "--left-right", "--count", "origin/main...HEAD"])
            .decode("ascii")
            .strip()
            .split()
        )
        if len(counts) == 2:
            origin_main_divergence = {
                "origin_only": int(counts[0]),
                "head_only": int(counts[1]),
            }
            if any(origin_main_divergence.values()):
                builder.add(
                    gate="repository_history",
                    severity="manual_review",
                    rule_id="origin_main_divergence",
                    path="<git-refs>",
                    location="origin/main...HEAD",
                    message=(
                        "HEAD与local remote-tracking origin/main存在分叉；"
                        "本地结果不能替代GitHub实际ref inventory。"
                    ),
                    evidence=json.dumps(origin_main_divergence, sort_keys=True),
                )

    submodules = _decode_lines(
        _run_git(repo, ["ls-files", "--stage"])
    )
    gitlink_count = sum(1 for line in submodules if line.startswith("160000 "))
    tags = [item for item in local_refs if item["name"].startswith("refs/tags/")]
    notes = [item for item in local_refs if item["name"].startswith("refs/notes/")]
    custom_refs = [
        item
        for item in local_refs
        if not item["name"].startswith(
            ("refs/heads/", "refs/remotes/", "refs/tags/", "refs/notes/")
        )
    ]
    lfs_paths = _tracked_lfs_pointer_paths(repo)

    return {
        "head": head,
        "branch": branch,
        "publish_refs": list(publish_refs),
        "local_refs": list(local_refs),
        "non_publish_ref_count": len(non_publish_refs),
        "origin_main_divergence": origin_main_divergence,
        "working_tree_clean": not status_lines,
        "author_emails": author_emails,
        "tag_count": len(tags),
        "note_ref_count": len(notes),
        "custom_refs": custom_refs,
        "submodule_count": gitlink_count,
        "lfs_pointer_paths": lfs_paths,
    }


def _manual_review_scope(
    findings: Sequence[Finding],
    *,
    repository: dict[str, object],
    max_blob_bytes: int,
) -> dict[str, object]:
    manual_keys = sorted(
        item.review_key for item in findings if item.severity == "manual_review"
    )
    return {
        "audit_schema_version": SCHEMA_VERSION,
        "head": repository["head"],
        "publish_refs": repository["publish_refs"],
        "scan_parameters": {"max_blob_bytes": max_blob_bytes},
        "manual_finding_count": len(manual_keys),
        "manual_finding_set_sha256": _sha256(
            _canonical_json_bytes(manual_keys)
        ),
    }


def build_review_ledger_template(report: dict[str, object]) -> dict[str, object]:
    entries = []
    for item in report["findings"]:
        if item["severity"] != "manual_review":
            continue
        entries.append(
            {
                "review_key": item["review_key"],
                "gate": item["gate"],
                "rule_id": item["rule_id"],
                "path": item["path"],
                "location": item["location"],
                "evidence_fingerprint": item["evidence_fingerprint"],
                "disposition": "pending",
                "reviewer": "",
                "reviewed_at": "",
                "rationale_code": "",
                "evidence_refs": [],
            }
        )
    entries.sort(key=lambda item: item["review_key"])
    return {
        "schema_version": REVIEW_SCHEMA_VERSION,
        "scope": report["manual_review"]["scope"],
        "entries": entries,
    }


def _require_ignored_review_artifact_path(repo: Path, path: Path) -> Path:
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(repo).as_posix()
    except ValueError:
        return resolved
    ignored = _run_git_no_match_ok(
        repo, ["check-ignore", "--no-index", "--", relative]
    )
    if not ignored.strip():
        raise AuditFailure(
            "review ledger artifacts inside the repository must use an ignored path"
        )
    return resolved


def _validate_reviewed_at(value: str) -> None:
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise AuditFailure("reviewed_at must be valid RFC3339") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AuditFailure("reviewed_at must include an explicit timezone")


def _validate_reviewer(value: str) -> None:
    if not value or len(value) > 128:
        raise AuditFailure("terminal review entries require a bounded reviewer")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise AuditFailure("reviewer must not contain control characters")


def _load_review_ledger(
    repo: Path,
    path: Path,
    *,
    scope: dict[str, object],
    manual_findings: Sequence[Finding],
) -> tuple[dict[str, dict[str, object]], str]:
    resolved = _require_ignored_review_artifact_path(repo, path)
    try:
        payload = json.loads(resolved.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise AuditFailure("review ledger does not exist") from exc
    if not isinstance(payload, dict):
        raise AuditFailure("review ledger root must be an object")
    if set(payload) != {"schema_version", "scope", "entries"}:
        raise AuditFailure("review ledger root fields do not match the schema")
    if payload["schema_version"] != REVIEW_SCHEMA_VERSION:
        raise AuditFailure("review ledger schema_version mismatch")
    if payload["scope"] != scope:
        raise AuditFailure(
            "review ledger scope mismatch: HEAD, publish refs, scan parameters, "
            "or manual finding set changed"
        )
    if not isinstance(payload["entries"], list):
        raise AuditFailure("review ledger entries must be an array")

    entry_fields = {
        "review_key",
        "gate",
        "rule_id",
        "path",
        "location",
        "evidence_fingerprint",
        "disposition",
        "reviewer",
        "reviewed_at",
        "rationale_code",
        "evidence_refs",
    }
    expected = {item.review_key: item for item in manual_findings}
    reviews: dict[str, dict[str, object]] = {}
    for entry in payload["entries"]:
        if not isinstance(entry, dict) or set(entry) != entry_fields:
            raise AuditFailure("review ledger entry fields do not match the schema")
        review_key = entry["review_key"]
        if not isinstance(review_key, str) or review_key not in expected:
            raise AuditFailure("review ledger contains an unknown review_key")
        if review_key in reviews:
            raise AuditFailure("review ledger contains a duplicate review_key")
        finding = expected[review_key]
        for field in (
            "gate",
            "rule_id",
            "path",
            "location",
            "evidence_fingerprint",
        ):
            if entry[field] != getattr(finding, field):
                raise AuditFailure(
                    "review ledger finding metadata does not match current audit"
                )

        disposition = entry["disposition"]
        if disposition not in REVIEW_DISPOSITIONS:
            raise AuditFailure("review ledger disposition is invalid")
        reviewer = entry["reviewer"]
        reviewed_at = entry["reviewed_at"]
        rationale_code = entry["rationale_code"]
        evidence_refs = entry["evidence_refs"]
        if not all(
            isinstance(value, str)
            for value in (reviewer, reviewed_at, rationale_code)
        ):
            raise AuditFailure("review attestation fields must be strings")
        if (
            not isinstance(evidence_refs, list)
            or len(evidence_refs) > 32
            or not all(
                isinstance(value, str)
                and REVIEW_EVIDENCE_REF_PATTERN.fullmatch(value)
                for value in evidence_refs
            )
        ):
            raise AuditFailure(
                "evidence_refs must be bounded opaque identifiers, not paths or URLs"
            )
        if len(evidence_refs) != len(set(evidence_refs)):
            raise AuditFailure("evidence_refs must be unique")

        if disposition == "pending":
            if reviewer or reviewed_at or rationale_code or evidence_refs:
                raise AuditFailure(
                    "pending review entries must not contain attestation data"
                )
        else:
            _validate_reviewer(reviewer)
            _validate_reviewed_at(reviewed_at)
            if rationale_code not in REVIEW_RATIONALE_CODES:
                raise AuditFailure("terminal review rationale_code is invalid")

        reviews[review_key] = {
            "disposition": disposition,
            "attestation_fingerprint": _sha256(
                _canonical_json_bytes(entry)
            )[:12],
        }

    expected_keys = set(expected)
    actual_keys = set(reviews)
    if actual_keys != expected_keys:
        raise AuditFailure(
            "review ledger must contain every current manual finding exactly once"
        )
    return reviews, _sha256(_canonical_json_bytes(payload))


def _apply_manual_reviews(
    findings: Sequence[Finding],
    reviews: dict[str, dict[str, object]] | None,
) -> tuple[list[dict[str, object]], dict[str, int]]:
    rendered: list[dict[str, object]] = []
    accepted = 0
    pending = 0
    remediation = 0
    for finding in findings:
        item = asdict(finding)
        if finding.severity != "manual_review":
            item["review_status"] = "not_applicable"
            rendered.append(item)
            continue
        review = reviews.get(finding.review_key) if reviews is not None else None
        disposition = (
            review["disposition"] if review is not None else "unreviewed"
        )
        item["review_status"] = disposition
        if review is not None and disposition != "pending":
            item["review_attestation_fingerprint"] = review[
                "attestation_fingerprint"
            ]
        rendered.append(item)
        if disposition == "accepted_for_publication":
            accepted += 1
        elif disposition == "requires_remediation":
            remediation += 1
            rendered.append(
                {
                    "id": f"OSR-REVIEW-{finding.review_key[:12]}",
                    "gate": finding.gate,
                    "severity": "blocker",
                    "rule_id": "manual_review_requires_remediation",
                    "path": finding.path,
                    "location": finding.location,
                    "message": (
                        "人工复核已判定该项在公开前必须修复；"
                        "复核理由和原始值不进入审计报告。"
                    ),
                    "evidence_fingerprint": review[
                        "attestation_fingerprint"
                    ],
                    "review_key": finding.review_key,
                    "review_status": "reviewer_originated_blocker",
                    "review_attestation_fingerprint": review[
                        "attestation_fingerprint"
                    ],
                }
            )
        else:
            pending += 1
    return rendered, {
        "manual_reviews_total": accepted + pending + remediation,
        "manual_reviews_resolved": accepted,
        "manual_reviews_unresolved": pending,
        "manual_reviews_requires_remediation": remediation,
    }


def _gate_summaries(
    findings: Sequence[dict[str, object]],
) -> list[dict[str, object]]:
    gate_names = (
        "repository_history",
        "third_party_and_provenance",
        "source_only_boundary",
        "public_repository_surface",
    )
    result: list[dict[str, object]] = []
    for gate in gate_names:
        selected = [item for item in findings if item["gate"] == gate]
        blockers = sum(item["severity"] == "blocker" for item in selected)
        manual = sum(
            item["severity"] == "manual_review"
            and item["review_status"]
            not in {"accepted_for_publication", "requires_remediation"}
            for item in selected
        )
        manual_total = sum(
            item["severity"] == "manual_review" for item in selected
        )
        manual_resolved = sum(
            item["severity"] == "manual_review"
            and item["review_status"] == "accepted_for_publication"
            for item in selected
        )
        if blockers:
            status = "fail"
        elif manual:
            status = "manual_review_required"
        else:
            status = "pass"
        result.append(
            {
                "name": gate,
                "status": status,
                "blockers": blockers,
                "manual_reviews": manual,
                "manual_reviews_total": manual_total,
                "manual_reviews_resolved": manual_resolved,
                "warnings": sum(
                    item["severity"] == "warning" for item in selected
                ),
            }
        )
    return result


def audit_repository(
    repo: Path,
    *,
    max_blob_bytes: int = DEFAULT_MAX_BLOB_BYTES,
    publish_refs: Sequence[str] = ("HEAD",),
    review_ledger: Path | None = None,
) -> dict[str, object]:
    repo = repo.resolve()
    if max_blob_bytes <= 0:
        raise ValueError("max_blob_bytes must be positive")
    if not (repo / ".git").exists():
        raise AuditFailure(f"not a Git repository: {repo}")

    builder = AuditBuilder()
    local_refs = _collect_ref_inventory(repo)
    resolved_publish_refs = _resolve_publish_refs(repo, publish_refs)
    metadata = _repository_metadata(
        repo,
        builder,
        local_refs=local_refs,
        publish_refs=resolved_publish_refs,
    )
    tracked_files, candidate_files = _scan_candidate_tree(
        repo, builder, max_blob_bytes=max_blob_bytes
    )
    history_blob_count, history_blob_bytes, history_paths = _scan_history(
        repo,
        builder,
        refs=local_refs,
        max_blob_bytes=max_blob_bytes,
    )
    dependency_inventory = _dependency_inventory(repo, builder)
    provenance_inventory = _provenance_and_surface(
        repo, builder, candidate_files
    )

    findings = builder.findings
    review_scope = _manual_review_scope(
        findings,
        repository=metadata,
        max_blob_bytes=max_blob_bytes,
    )
    reviews: dict[str, dict[str, object]] | None = None
    review_ledger_sha256: str | None = None
    if review_ledger is not None:
        reviews, review_ledger_sha256 = _load_review_ledger(
            repo,
            review_ledger,
            scope=review_scope,
            manual_findings=[
                item for item in findings if item.severity == "manual_review"
            ],
        )
    rendered_findings, review_counts = _apply_manual_reviews(findings, reviews)
    blockers = sum(
        item["severity"] == "blocker" for item in rendered_findings
    )
    manual_reviews = review_counts["manual_reviews_unresolved"]
    warnings = sum(
        item["severity"] == "warning" for item in rendered_findings
    )
    if blockers:
        status = "fail"
    elif manual_reviews:
        status = "manual_review_required"
    else:
        status = "pass"

    metadata.update(
        {
            "tracked_file_count": len(tracked_files),
            "candidate_file_count": len(candidate_files),
            "history_blob_count": history_blob_count,
            "history_blob_bytes": history_blob_bytes,
            "history_path_count": len(history_paths),
        }
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "repository": metadata,
        "summary": {
            "blockers": blockers,
            "manual_reviews": manual_reviews,
            "warnings": warnings,
            **review_counts,
        },
        "gates": _gate_summaries(rendered_findings),
        "findings": rendered_findings,
        "manual_review": {
            "schema_version": REVIEW_SCHEMA_VERSION,
            "ledger_provided": review_ledger is not None,
            "ledger_sha256": review_ledger_sha256,
            "scope": review_scope,
        },
        "inventories": {
            "dependencies": dependency_inventory,
            "provenance_and_assets": provenance_inventory,
        },
        "limitations": [
            "只扫描candidate working tree和本地全部reachable refs；不读取ignored文件内容。",
            "不访问GitHub；visibility前必须用git ls-remote核对服务器实际refs。",
            "不扫描unreachable/dangling objects；普通clone不直接传播这些对象。",
            "规则扫描不能证明不存在自定义格式Secret或未被启发式识别的客户数据。",
            "dependency license metadata是inventory，不是法律意见或兼容性结论。",
            "Python transitive dependencies尚未hash-lock；普通CI不是reproducible supply-chain build。",
        ],
    }


def render_markdown(report: dict[str, object]) -> str:
    repository = report["repository"]
    summary = report["summary"]
    status = report["status"]
    if status == "pass":
        headline = "PASS"
    elif status == "manual_review_required":
        headline = "MANUAL REVIEW REQUIRED — NOT VISIBILITY-READY"
    else:
        headline = "FAIL — NOT VISIBILITY-READY"
    lines = [
        "# TraceUSB Open Source Readiness Audit",
        "",
        f"**{headline}**",
        "",
        f"- Schema: `{report['schema_version']}`",
        f"- HEAD: `{repository['head']}`",
        f"- Branch: `{repository['branch'] or '(detached)'}`",
        f"- Working tree clean: `{repository['working_tree_clean']}`",
        f"- Tracked files: `{repository['tracked_file_count']}`",
        f"- Candidate files: `{repository['candidate_file_count']}`",
        f"- Reachable history blobs: `{repository['history_blob_count']}`",
        (
            f"- Findings: blockers=`{summary['blockers']}`, "
            f"manual_reviews_unresolved=`{summary['manual_reviews']}`, "
            f"manual_reviews_resolved=`{summary['manual_reviews_resolved']}`, "
            f"manual_reviews_total=`{summary['manual_reviews_total']}`, "
            f"warnings=`{summary['warnings']}`"
        ),
        (
            "- Manual review ledger: "
            f"provided=`{report['manual_review']['ledger_provided']}`, "
            f"sha256=`{report['manual_review']['ledger_sha256'] or '-'}`"
        ),
        "",
        "## Gates",
        "",
        "| Gate | Status | Blockers | Manual unresolved | Manual resolved / total | Warnings |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for gate in report["gates"]:
        lines.append(
            f"| `{gate['name']}` | `{gate['status']}` | {gate['blockers']} | "
            f"{gate['manual_reviews']} | "
            f"{gate['manual_reviews_resolved']} / {gate['manual_reviews_total']} | "
            f"{gate['warnings']} |"
        )
    lines.extend(
        [
            "",
            "## Publish refs",
            "",
        ]
    )
    for item in repository["publish_refs"]:
        lines.append(f"- `{item['name']}` → `{item['object_id']}`")
    lines.extend(
        [
            "",
            "本地审计不等于GitHub remote exposure证明。visibility前必须运行 "
            "`git ls-remote origin` 并人工核对实际refs。",
            "",
            "## Findings",
            "",
        ]
    )
    if not report["findings"]:
        lines.append("- None.")
    for item in report["findings"]:
        lines.extend(
            [
                f"### {item['id']} `{item['severity']}` / `{item['rule_id']}`",
                "",
                f"- Gate: `{item['gate']}`",
                f"- Path: `{item['path']}`",
                f"- Location: `{item['location']}`",
                f"- Evidence fingerprint: `{item['evidence_fingerprint']}`",
                f"- Review key: `{item['review_key']}`",
                f"- Review status: `{item['review_status']}`",
                f"- {item['message']}",
                "",
            ]
        )
        if item.get("review_attestation_fingerprint"):
            lines.insert(
                len(lines) - 2,
                (
                    "- Review attestation fingerprint: "
                    f"`{item['review_attestation_fingerprint']}`"
                ),
            )
    lines.extend(["## Limitations", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.extend(
        [
            "",
            "## Decision boundary",
            "",
            "本报告不修改repository visibility，不发布binary。即使状态为`pass`，"
            "仍需要人工许可证/客户数据/metadata复核、fresh-clone CI和用户最终批准。",
            "",
        ]
    )
    return "\n".join(lines)


def _write_output(path: Path | None, content: str | bytes) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="\n")


def _write_github_summary(markdown: str) -> None:
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if not target:
        return
    with Path(target).open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(markdown)
        if not markdown.endswith("\n"):
            handle.write("\n")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--json-output", type=Path)
    parser.add_argument("--markdown-output", type=Path)
    parser.add_argument(
        "--max-blob-bytes", type=int, default=DEFAULT_MAX_BLOB_BYTES
    )
    parser.add_argument(
        "--publish-ref",
        action="append",
        dest="publish_refs",
        help="Planned public ref; repeatable. Defaults to HEAD.",
    )
    parser.add_argument(
        "--review-ledger",
        type=Path,
        help="Completed ignored/external manual-review ledger.",
    )
    parser.add_argument(
        "--review-ledger-template-output",
        type=Path,
        help="Write a deterministic pending ledger template to an ignored/external path.",
    )
    parser.add_argument("--fail-on-manual-review", action="store_true")
    args = parser.parse_args(argv)
    if args.review_ledger and args.review_ledger_template_output:
        parser.error(
            "--review-ledger and --review-ledger-template-output are mutually exclusive"
        )
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = audit_repository(
            args.repo,
            max_blob_bytes=args.max_blob_bytes,
            publish_refs=tuple(args.publish_refs or ("HEAD",)),
            review_ledger=args.review_ledger,
        )
        markdown = render_markdown(report)
        json_payload = (
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        )
        _write_output(args.json_output, json_payload)
        _write_output(args.markdown_output, markdown)
        if args.review_ledger_template_output is not None:
            template_path = _require_ignored_review_artifact_path(
                args.repo.resolve(), args.review_ledger_template_output
            )
            template_payload = (
                json.dumps(
                    build_review_ledger_template(report),
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
                + "\n"
            )
            _write_output(template_path, template_payload)
        _write_github_summary(markdown)
        print(
            "open_source_readiness_status="
            f"{report['status']} blockers={report['summary']['blockers']} "
            f"manual_reviews={report['summary']['manual_reviews']} "
            "manual_reviews_resolved="
            f"{report['summary']['manual_reviews_resolved']} "
            f"warnings={report['summary']['warnings']}"
        )
        if report["status"] == "fail":
            return 1
        if (
            report["status"] == "manual_review_required"
            and args.fail_on_manual_review
        ):
            return 2
        return 0
    except (AuditFailure, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"open_source_readiness_status=error error={exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
