#!/usr/bin/env python3
"""Build an offline, single-root TraceUSB public-history candidate.

The builder copies only the selected commit's tree/blob object closure into a
new repository. It never configures a remote, pushes, rewrites the source
repository, or deletes an existing output directory.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Iterable, Sequence


SCHEMA_VERSION = "traceusb.clean_public_history.v1"
READINESS_SCHEMA_VERSION = "traceusb.open_source_readiness.v1"
FULL_SHA1_RE = re.compile(r"^[0-9a-fA-F]{40}$")
EMAIL_RE = re.compile(r"^[^<>\s@]+@[^<>\s@]+$")
BRANCH_NAME = "main"
ZERO_SHA1 = "0" * 40
PLACEHOLDER_MARKERS = (
    "example",
    "placeholder",
    "probe",
    "synthetic",
    "test",
)
PLACEHOLDER_EMAIL_SUFFIXES = (
    ".example",
    ".invalid",
)
SUPPORTED_FILE_MODES = {"100644", "100755"}
CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


class BuildError(RuntimeError):
    """A fail-closed clean-history build error."""


def _controlled_git_env(
    *,
    identity: dict[str, str] | None = None,
) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    env.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_LFS_SKIP_SMUDGE": "1",
        }
    )
    if identity:
        env.update(identity)
    return env


def _run(
    args: Sequence[str],
    *,
    cwd: Path,
    input_bytes: bytes | None = None,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    completed = subprocess.run(
        list(args),
        cwd=str(cwd),
        env=env or _controlled_git_env(),
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        command = " ".join(args[:3])
        raise BuildError(
            f"command failed ({completed.returncode}): {command}: {stderr}"
        )
    return completed


def _git(
    repo: Path,
    args: Sequence[str],
    *,
    input_bytes: bytes | None = None,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    return _run(
        ["git", *args],
        cwd=repo,
        input_bytes=input_bytes,
        check=check,
        env=env,
    )


def _stdout_text(completed: subprocess.CompletedProcess[bytes]) -> str:
    return completed.stdout.decode("utf-8", errors="strict").strip()


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_json_bytes(payload: object) -> bytes:
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def _resolve_existing_dir(value: str, *, label: str) -> Path:
    try:
        path = Path(value).expanduser().resolve(strict=True)
    except OSError as exc:
        raise BuildError(f"{label} does not exist: {value}") from exc
    if not path.is_dir():
        raise BuildError(f"{label} must be a directory")
    return path


def _resolve_new_path(value: str, *, label: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve(strict=False)
    if path.exists():
        raise BuildError(f"{label} already exists")
    return path


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _git_path(repo: Path, *args: str) -> Path:
    value = _stdout_text(
        _git(repo, ["rev-parse", "--path-format=absolute", *args])
    )
    return Path(value).resolve(strict=False)


def _ensure_ignored_if_inside_source(
    source_repo: Path,
    path: Path,
    *,
    label: str,
) -> None:
    if not _is_relative_to(path, source_repo):
        return
    relative = path.relative_to(source_repo).as_posix()
    result = _git(
        source_repo,
        ["check-ignore", "--quiet", "--no-index", "--", relative],
        check=False,
    )
    if result.returncode != 0:
        raise BuildError(
            f"{label} is inside source worktree but is not ignored"
        )


def _validate_text(value: str, *, label: str, single_line: bool = True) -> str:
    normalized = value.strip()
    if not normalized:
        raise BuildError(f"{label} must not be empty")
    if CONTROL_CHAR_RE.search(normalized):
        raise BuildError(f"{label} contains a control character")
    if single_line and ("\r" in value or "\n" in value):
        raise BuildError(f"{label} must be a single line")
    return normalized


def _validate_identity(
    name: str,
    email: str,
    *,
    allow_placeholder: bool,
) -> tuple[str, str, bool]:
    name = _validate_text(name, label="author name")
    email = _validate_text(email, label="author email")
    if not EMAIL_RE.fullmatch(email):
        raise BuildError("author email is not syntactically valid")
    lowered = f"{name}\n{email}".lower()
    domain = email.rsplit("@", 1)[1].lower()
    placeholder = (
        any(marker in lowered for marker in PLACEHOLDER_MARKERS)
        or domain.endswith(PLACEHOLDER_EMAIL_SUFFIXES)
    )
    if placeholder and not allow_placeholder:
        raise BuildError(
            "placeholder identity requires --allow-placeholder-identity"
        )
    return name, email, placeholder


def _validate_rfc3339(value: str) -> str:
    value = _validate_text(value, label="commit date")
    candidate = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        parsed = dt.datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise BuildError("commit date must be timezone-aware RFC3339") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise BuildError("commit date must include a timezone offset")
    return value


def _parse_ls_tree(payload: bytes) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for record in payload.split(b"\0"):
        if not record:
            continue
        metadata, separator, path = record.partition(b"\t")
        if separator != b"\t":
            raise BuildError("unexpected git ls-tree record")
        parts = metadata.split(b" ")
        if len(parts) != 3:
            raise BuildError("unexpected git ls-tree metadata")
        mode, object_type, object_id = (
            part.decode("ascii", errors="strict") for part in parts
        )
        entries.append(
            {
                "mode": mode,
                "type": object_type,
                "object_id": object_id,
                "path_bytes": path,
                "path": path.decode("utf-8", errors="surrogateescape"),
            }
        )
    return entries


def _batch_check_objects(
    repo: Path,
    object_ids: Iterable[str],
) -> dict[str, tuple[str, int]]:
    ordered = list(object_ids)
    payload = ("\n".join(ordered) + "\n").encode("ascii")
    completed = _git(
        repo,
        [
            "cat-file",
            "--batch-check=%(objectname) %(objecttype) %(objectsize)",
        ],
        input_bytes=payload,
    )
    lines = completed.stdout.decode("ascii", errors="strict").splitlines()
    if len(lines) != len(ordered):
        raise BuildError("git cat-file returned an unexpected object count")
    result: dict[str, tuple[str, int]] = {}
    for expected, line in zip(ordered, lines, strict=True):
        parts = line.split(" ")
        if len(parts) == 2 and parts[1] == "missing":
            raise BuildError("source tree closure contains a missing object")
        if len(parts) != 3 or parts[0] != expected:
            raise BuildError("git cat-file returned unexpected object metadata")
        result[expected] = (parts[1], int(parts[2]))
    return result


def _batch_read_objects(
    repo: Path,
    object_ids: Sequence[str],
) -> dict[str, bytes]:
    if not object_ids:
        return {}
    payload = ("\n".join(object_ids) + "\n").encode("ascii")
    completed = _git(repo, ["cat-file", "--batch"], input_bytes=payload)
    stream = memoryview(completed.stdout)
    offset = 0
    result: dict[str, bytes] = {}
    for expected in object_ids:
        newline = completed.stdout.find(b"\n", offset)
        if newline < 0:
            raise BuildError("truncated git cat-file batch header")
        header = completed.stdout[offset:newline].decode("ascii", errors="strict")
        offset = newline + 1
        parts = header.split(" ")
        if len(parts) != 3 or parts[0] != expected or parts[1] == "missing":
            raise BuildError("unexpected git cat-file batch response")
        size = int(parts[2])
        end = offset + size
        if end > len(stream):
            raise BuildError("truncated git cat-file batch object")
        result[expected] = bytes(stream[offset:end])
        offset = end
        if offset >= len(stream) or stream[offset] != 0x0A:
            raise BuildError("invalid git cat-file batch separator")
        offset += 1
    if offset != len(stream):
        raise BuildError("unexpected trailing git cat-file batch bytes")
    return result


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


def _source_git_state(source_repo: Path) -> dict[str, object]:
    inside = _stdout_text(
        _git(source_repo, ["rev-parse", "--is-inside-work-tree"])
    )
    bare = _stdout_text(_git(source_repo, ["rev-parse", "--is-bare-repository"]))
    if inside != "true" or bare != "false":
        raise BuildError("source repository must be a non-bare worktree")
    root = Path(
        _stdout_text(
            _git(
                source_repo,
                ["rev-parse", "--path-format=absolute", "--show-toplevel"],
            )
        )
    ).resolve(strict=True)
    if root != source_repo:
        raise BuildError("source-repo must point to the worktree root")
    status = _git(
        source_repo,
        ["status", "--porcelain=v1", "-z", "--untracked-files=all"],
    ).stdout
    if status:
        raise BuildError("source repository worktree is not clean")

    object_format = _stdout_text(
        _git(source_repo, ["rev-parse", "--show-object-format"])
    )
    if object_format != "sha1":
        raise BuildError("v1 supports only SHA-1 Git repositories")

    git_dir = _git_path(source_repo, "--absolute-git-dir")
    common_dir = _git_path(source_repo, "--git-common-dir")
    for name in ("alternates", "http-alternates"):
        alternate = common_dir / "objects" / "info" / name
        if alternate.exists() and alternate.read_bytes().strip():
            raise BuildError("source object store uses alternates")

    replace_refs = _stdout_text(
        _git(source_repo, ["for-each-ref", "--format=%(refname)", "refs/replace"])
    )
    if replace_refs:
        raise BuildError("source repository contains replace refs")

    grafts = common_dir / "info" / "grafts"
    if grafts.exists() and grafts.read_bytes().strip():
        raise BuildError("source repository contains grafts")

    shallow = _stdout_text(
        _git(source_repo, ["rev-parse", "--is-shallow-repository"])
    )
    shallow_file = common_dir / "shallow"
    if shallow == "true" or (
        shallow_file.exists() and shallow_file.read_bytes().strip()
    ):
        raise BuildError("source repository is shallow")

    partial_clone = _git(
        source_repo,
        ["config", "--local", "--get", "extensions.partialClone"],
        check=False,
    )
    if partial_clone.returncode == 0 and partial_clone.stdout.strip():
        raise BuildError("source repository is a partial clone")
    promisor_config = _git(
        source_repo,
        [
            "config",
            "--local",
            "--get-regexp",
            r"^remote\..*\.(promisor|partialclonefilter)$",
        ],
        check=False,
    )
    if promisor_config.returncode == 0 and promisor_config.stdout.strip():
        raise BuildError("source repository has promisor/partial-clone config")
    if any((common_dir / "objects" / "pack").glob("*.promisor")):
        raise BuildError("source repository contains promisor packs")

    return {
        "root": root,
        "git_dir": git_dir,
        "common_dir": common_dir,
        "object_format": object_format,
    }


def _source_tree_closure(
    source_repo: Path,
    source_commit: str,
) -> dict[str, object]:
    if not FULL_SHA1_RE.fullmatch(source_commit):
        raise BuildError("source-commit must be a full 40-character SHA-1")
    source_commit = source_commit.lower()
    object_type = _stdout_text(
        _git(source_repo, ["cat-file", "-t", source_commit])
    )
    if object_type != "commit":
        raise BuildError("source-commit must identify a commit object")
    resolved = _stdout_text(_git(source_repo, ["rev-parse", source_commit]))
    if resolved != source_commit:
        raise BuildError("source-commit did not resolve exactly")

    tree_id = _stdout_text(
        _git(source_repo, ["rev-parse", f"{source_commit}^{{tree}}"])
    )
    recursive_tree = _git(
        source_repo,
        ["ls-tree", "-r", "-t", "-z", tree_id],
    ).stdout
    recursive_entries = _parse_ls_tree(recursive_tree)
    file_tree = _git(
        source_repo,
        ["ls-tree", "-r", "-z", source_commit],
    ).stdout
    file_entries = _parse_ls_tree(file_tree)

    if any(entry["mode"] == "160000" for entry in recursive_entries):
        raise BuildError("source tree contains a submodule/gitlink")
    if any(entry["mode"] == "120000" for entry in recursive_entries):
        raise BuildError("source tree contains a symlink")
    if any(
        entry["type"] == "blob"
        and entry["mode"] not in SUPPORTED_FILE_MODES
        for entry in recursive_entries
    ):
        raise BuildError("source tree contains an unsupported file mode")
    if any(entry["path"] == ".gitmodules" for entry in file_entries):
        raise BuildError("source tree contains .gitmodules")

    closure: set[str] = {tree_id}
    for entry in recursive_entries:
        if entry["type"] not in {"tree", "blob"}:
            raise BuildError("source tree closure contains an unsupported object type")
        closure.add(str(entry["object_id"]))
    ordered_closure = sorted(closure)
    metadata = _batch_check_objects(source_repo, ordered_closure)
    if any(object_type not in {"tree", "blob"} for object_type, _ in metadata.values()):
        raise BuildError("source closure contains an unexpected object type")

    small_blob_ids = sorted(
        {
            str(entry["object_id"])
            for entry in file_entries
            if metadata[str(entry["object_id"])][1] <= 1024
        }
    )
    small_blobs = _batch_read_objects(source_repo, small_blob_ids)
    lfs_paths = [
        str(entry["path"])
        for entry in file_entries
        if str(entry["object_id"]) in small_blobs
        and _is_exact_lfs_pointer(small_blobs[str(entry["object_id"])])
    ]
    if lfs_paths:
        raise BuildError("source tree contains a Git LFS pointer")

    return {
        "commit_id": source_commit,
        "tree_id": tree_id,
        "closure_ids": ordered_closure,
        "closure_metadata": metadata,
        "file_tree_bytes": file_tree,
        "file_entries": file_entries,
        "tree_count": sum(1 for value in metadata.values() if value[0] == "tree"),
        "blob_count": sum(1 for value in metadata.values() if value[0] == "blob"),
    }


def _target_object_inventory(repo: Path) -> dict[str, str]:
    completed = _git(
        repo,
        [
            "cat-file",
            "--batch-all-objects",
            "--batch-check=%(objectname) %(objecttype)",
        ],
    )
    inventory: dict[str, str] = {}
    for line in completed.stdout.decode("ascii", errors="strict").splitlines():
        object_id, object_type = line.split(" ", 1)
        inventory[object_id] = object_type
    return inventory


def _import_tree_objects(
    source_repo: Path,
    target_repo: Path,
    closure_ids: Sequence[str],
) -> None:
    object_list = ("\n".join(closure_ids) + "\n").encode("ascii")
    packed = _git(
        source_repo,
        ["pack-objects", "--stdout"],
        input_bytes=object_list,
    )
    _git(
        target_repo,
        ["unpack-objects", "-r"],
        input_bytes=packed.stdout,
    )


def _create_root_commit(
    target_repo: Path,
    *,
    tree_id: str,
    branch: str,
    author_name: str,
    author_email: str,
    commit_date: str,
    commit_message: str,
) -> str:
    identity_env = _controlled_git_env(
        identity={
            "GIT_AUTHOR_NAME": author_name,
            "GIT_AUTHOR_EMAIL": author_email,
            "GIT_COMMITTER_NAME": author_name,
            "GIT_COMMITTER_EMAIL": author_email,
            "GIT_AUTHOR_DATE": commit_date,
            "GIT_COMMITTER_DATE": commit_date,
        }
    )
    commit = _stdout_text(
        _git(
            target_repo,
            ["commit-tree", tree_id],
            input_bytes=(commit_message + "\n").encode("utf-8"),
            env=identity_env,
        )
    )
    if not FULL_SHA1_RE.fullmatch(commit):
        raise BuildError("git commit-tree returned an invalid object ID")
    ref_name = f"refs/heads/{branch}"
    _git(target_repo, ["update-ref", ref_name, commit, ZERO_SHA1])
    _git(target_repo, ["symbolic-ref", "HEAD", ref_name])
    _git(target_repo, ["reset", "--hard", "HEAD"])
    return commit


def verify_candidate(
    *,
    source_repo: Path,
    source_closure: dict[str, object],
    candidate_repo: Path,
    candidate_commit: str,
    branch: str,
    author_name: str,
    author_email: str,
) -> dict[str, object]:
    expected_tree = str(source_closure["tree_id"])
    candidate_tree = _stdout_text(
        _git(candidate_repo, ["rev-parse", "HEAD^{tree}"])
    )
    if candidate_tree != expected_tree:
        raise BuildError("candidate tree does not match source tree")

    count = int(_stdout_text(_git(candidate_repo, ["rev-list", "--count", "--all"])))
    if count != 1:
        raise BuildError("candidate must contain exactly one reachable commit")
    parent_line = _stdout_text(
        _git(candidate_repo, ["rev-list", "--parents", "--max-count=1", "HEAD"])
    ).split()
    if parent_line != [candidate_commit]:
        raise BuildError("candidate root commit unexpectedly has a parent")

    refs_output = _stdout_text(
        _git(
            candidate_repo,
            ["for-each-ref", "--format=%(refname) %(objectname)"],
        )
    )
    refs = [line for line in refs_output.splitlines() if line]
    expected_ref = f"refs/heads/{branch} {candidate_commit}"
    if refs != [expected_ref]:
        raise BuildError("candidate contains unexpected refs")
    remotes = [
        line
        for line in _stdout_text(_git(candidate_repo, ["remote"])).splitlines()
        if line
    ]
    if remotes:
        raise BuildError("candidate contains a remote")

    git_dir = _git_path(candidate_repo, "--absolute-git-dir")
    common_dir = _git_path(candidate_repo, "--git-common-dir")
    for name in ("alternates", "http-alternates"):
        alternate = common_dir / "objects" / "info" / name
        if alternate.exists() and alternate.read_bytes().strip():
            raise BuildError("candidate contains object alternates")
    reflog_output = _git(
        candidate_repo,
        ["reflog", "show", "--all"],
        check=False,
    )
    if reflog_output.returncode not in {0, 1}:
        raise BuildError("candidate reflog inspection failed")
    if reflog_output.stdout.strip():
        raise BuildError("candidate contains a reflog")
    packed_refs = common_dir / "packed-refs"
    if packed_refs.exists() and packed_refs.read_bytes().strip():
        raise BuildError("candidate contains packed refs")

    source_ls_tree = bytes(source_closure["file_tree_bytes"])
    candidate_ls_tree = _git(
        candidate_repo,
        ["ls-tree", "-r", "-z", "HEAD"],
    ).stdout
    if candidate_ls_tree != source_ls_tree:
        raise BuildError("candidate path/mode/blob inventory differs from source")

    expected_object_ids = set(source_closure["closure_ids"])
    expected_object_ids.add(candidate_commit)
    candidate_inventory = _target_object_inventory(candidate_repo)
    if set(candidate_inventory) != expected_object_ids:
        raise BuildError("candidate object store contains missing or extra objects")
    if candidate_inventory.get(candidate_commit) != "commit":
        raise BuildError("candidate root object is not a commit")
    if any(
        candidate_inventory.get(object_id)
        != source_closure["closure_metadata"][object_id][0]
        for object_id in source_closure["closure_ids"]
    ):
        raise BuildError("candidate object types differ from source closure")

    identity = _git(
        candidate_repo,
        ["show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce", "HEAD"],
    ).stdout.rstrip(b"\n").decode("utf-8", errors="strict").split("\0")
    if identity != [author_name, author_email, author_name, author_email]:
        raise BuildError("candidate commit identity differs from explicit input")

    status = _git(
        candidate_repo,
        ["status", "--porcelain=v1", "-z", "--untracked-files=all"],
    ).stdout
    if status:
        raise BuildError("candidate worktree is not clean")
    fsck = _git(candidate_repo, ["fsck", "--full", "--strict", "--no-progress"])

    return {
        "tree_oid_exact_match": True,
        "ls_tree_exact_match": True,
        "single_root_commit": True,
        "commit_count": count,
        "ref_count": 1,
        "refs_exact": True,
        "remote_count": 0,
        "alternates_absent": True,
        "reflog_absent": True,
        "packed_refs_absent": True,
        "object_set_exact": True,
        "object_count": len(candidate_inventory),
        "worktree_clean": True,
        "identity_exact": True,
        "fsck_full_strict": fsck.returncode == 0,
    }


def _run_readiness_audit(
    *,
    candidate_repo: Path,
    readiness_output_dir: Path,
    candidate_commit: str,
    author_email: str,
    branch: str,
) -> dict[str, object]:
    script = candidate_repo / "scripts" / "audit_open_source_readiness.py"
    if not script.is_file():
        raise BuildError("candidate does not contain the readiness auditor")
    readiness_output_dir.mkdir(parents=True, exist_ok=False)
    json_output = readiness_output_dir / "pre-review.json"
    markdown_output = readiness_output_dir / "pre-review.md"
    ledger_output = readiness_output_dir / "manual-review-ledger.json"
    completed = _run(
        [
            sys.executable,
            str(script),
            "--repo",
            ".",
            "--publish-ref",
            f"refs/heads/{branch}",
            "--review-ledger-template-output",
            str(ledger_output),
            "--json-output",
            str(json_output),
            "--markdown-output",
            str(markdown_output),
        ],
        cwd=candidate_repo,
        check=False,
    )
    if completed.returncode != 0:
        raise BuildError(
            "candidate Open Source Readiness auditor did not return an "
            "accepted no-blocker status"
        )
    try:
        report = json.loads(json_output.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BuildError("candidate readiness report is unreadable") from exc
    if report.get("schema_version") != READINESS_SCHEMA_VERSION:
        raise BuildError("candidate readiness report schema is unexpected")
    summary = report.get("summary")
    repository = report.get("repository")
    if not isinstance(summary, dict) or not isinstance(repository, dict):
        raise BuildError("candidate readiness report is incomplete")
    if summary.get("blockers") != 0:
        raise BuildError("candidate readiness report still has blockers")
    if report.get("status") not in {"pass", "manual_review_required"}:
        raise BuildError("candidate readiness status is not accepted")
    expected_refs = [
        {"name": f"refs/heads/{branch}", "object_id": candidate_commit}
    ]
    if repository.get("local_refs") != expected_refs:
        raise BuildError("candidate readiness report saw unexpected refs")
    if repository.get("head") != candidate_commit:
        raise BuildError("candidate readiness report HEAD is stale")
    if repository.get("working_tree_clean") is not True:
        raise BuildError("candidate readiness report saw a dirty worktree")
    if repository.get("author_emails") != [author_email]:
        raise BuildError("candidate readiness report saw an unexpected author")
    return {
        "status": report["status"],
        "summary": summary,
        "files": {
            "json": {
                "name": json_output.name,
                "sha256": _sha256_file(json_output),
            },
            "markdown": {
                "name": markdown_output.name,
                "sha256": _sha256_file(markdown_output),
            },
            "manual_review_ledger_template": {
                "name": ledger_output.name,
                "sha256": _sha256_file(ledger_output),
            },
        },
    }


def build_clean_public_history(args: argparse.Namespace) -> dict[str, object]:
    source_repo = _resolve_existing_dir(args.source_repo, label="source-repo")
    output_dir = _resolve_new_path(args.output_dir, label="output-dir")
    evidence_output = _resolve_new_path(
        args.evidence_output,
        label="evidence-output",
    )
    readiness_output_dir = _resolve_new_path(
        args.readiness_output_dir,
        label="readiness-output-dir",
    )
    if args.branch != BRANCH_NAME:
        raise BuildError("v1 branch must be main")
    author_name, author_email, placeholder_identity = _validate_identity(
        args.author_name,
        args.author_email,
        allow_placeholder=args.allow_placeholder_identity,
    )
    if placeholder_identity and args.confirm_public_identity:
        raise BuildError("placeholder identity cannot be confirmed for publication")
    if not placeholder_identity and not args.confirm_public_identity:
        raise BuildError(
            "non-placeholder identity requires --confirm-public-identity"
        )
    commit_date = _validate_rfc3339(args.commit_date)
    commit_message = _validate_text(
        args.commit_message,
        label="commit message",
    )

    source_state = _source_git_state(source_repo)
    source_git_dir = Path(source_state["git_dir"])
    source_common_dir = Path(source_state["common_dir"])
    for candidate_path, label in (
        (output_dir, "output-dir"),
        (evidence_output, "evidence-output"),
        (readiness_output_dir, "readiness-output-dir"),
    ):
        if _is_relative_to(candidate_path, source_git_dir) or _is_relative_to(
            candidate_path,
            source_common_dir,
        ):
            raise BuildError(f"{label} must not be inside source .git")
        _ensure_ignored_if_inside_source(
            source_repo,
            candidate_path,
            label=label,
        )
    if _is_relative_to(evidence_output, output_dir):
        raise BuildError("evidence-output must be outside candidate repository")
    if _is_relative_to(readiness_output_dir, output_dir):
        raise BuildError(
            "readiness-output-dir must be outside candidate repository"
        )

    source_closure = _source_tree_closure(
        source_repo,
        args.source_commit.lower(),
    )

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            "git",
            "init",
            "--object-format=sha1",
            f"--initial-branch={args.branch}",
            str(output_dir),
        ],
        cwd=output_dir.parent,
    )
    for key, value in (
        ("core.autocrlf", "false"),
        ("core.logAllRefUpdates", "false"),
        ("commit.gpgSign", "false"),
        ("tag.gpgSign", "false"),
        ("fetch.fsckObjects", "true"),
        ("receive.fsckObjects", "true"),
        ("transfer.fsckObjects", "true"),
    ):
        _git(output_dir, ["config", "--local", key, value])

    _import_tree_objects(
        source_repo,
        output_dir,
        source_closure["closure_ids"],
    )
    imported_inventory = _target_object_inventory(output_dir)
    if set(imported_inventory) != set(source_closure["closure_ids"]):
        raise BuildError("target tree/blob object import is incomplete or contaminated")

    candidate_commit = _create_root_commit(
        output_dir,
        tree_id=str(source_closure["tree_id"]),
        branch=args.branch,
        author_name=author_name,
        author_email=author_email,
        commit_date=commit_date,
        commit_message=commit_message,
    )
    verification = verify_candidate(
        source_repo=source_repo,
        source_closure=source_closure,
        candidate_repo=output_dir,
        candidate_commit=candidate_commit,
        branch=args.branch,
        author_name=author_name,
        author_email=author_email,
    )
    readiness = _run_readiness_audit(
        candidate_repo=output_dir,
        readiness_output_dir=readiness_output_dir,
        candidate_commit=candidate_commit,
        author_email=author_email,
        branch=args.branch,
    )

    git_version = _stdout_text(_run(["git", "--version"], cwd=source_repo))
    identity_fingerprint = _sha256_bytes(
        f"{author_name}\0{author_email}".encode("utf-8")
    )
    build_id = "CPH-" + _sha256_bytes(
        (
            str(source_closure["commit_id"])
            + candidate_commit
            + readiness["files"]["json"]["sha256"]
        ).encode("ascii")
    )[:12]
    evidence = {
        "schema_version": SCHEMA_VERSION,
        "build_id": build_id,
        "status": "probe_built" if placeholder_identity else "candidate_built",
        "source": {
            "commit_oid": source_closure["commit_id"],
            "tree_oid": source_closure["tree_id"],
            "file_count": len(source_closure["file_entries"]),
            "tree_count": source_closure["tree_count"],
            "blob_count": source_closure["blob_count"],
            "closure_object_count": len(source_closure["closure_ids"]),
            "object_format": source_state["object_format"],
            "worktree_clean": True,
        },
        "candidate": {
            "commit_oid": candidate_commit,
            "tree_oid": source_closure["tree_id"],
            "branch": args.branch,
            "author_identity_sha256": identity_fingerprint,
            "publication_identity_confirmed": args.confirm_public_identity,
            "verification": verification,
        },
        "readiness": readiness,
        "environment": {
            "git_version": git_version,
            "git_environment_sanitized": True,
            "global_git_config_disabled": True,
            "system_git_config_disabled": True,
            "lazy_fetch_disabled": True,
            "replace_objects_disabled": True,
        },
        "remote_actions_performed": False,
        "visibility_ready": False,
        "limitations": [
            "candidate_built或probe_built都不等于repository visibility批准。",
            "authorized human Manual Review Ledger仍须在冻结candidate上完成。",
            "public remote、push、visibility change和binary发布均未执行。",
            "probe identity不得用于首次公开root commit。",
        ],
    }
    evidence_output.parent.mkdir(parents=True, exist_ok=True)
    evidence_output.write_bytes(_canonical_json_bytes(evidence))
    return evidence


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Build an offline single-root clean public-history candidate "
            "without importing private Git history."
        )
    )
    parser.add_argument("--source-repo", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--evidence-output", required=True)
    parser.add_argument("--readiness-output-dir", required=True)
    parser.add_argument("--branch", default=BRANCH_NAME, choices=[BRANCH_NAME])
    parser.add_argument("--author-name", required=True)
    parser.add_argument("--author-email", required=True)
    parser.add_argument("--commit-date", required=True)
    parser.add_argument(
        "--commit-message",
        default="chore: initialize TraceUSB public source history",
    )
    parser.add_argument(
        "--allow-placeholder-identity",
        action="store_true",
        help="Allow a probe/test identity; output remains probe_built.",
    )
    parser.add_argument(
        "--confirm-public-identity",
        action="store_true",
        help=(
            "Confirm that the non-placeholder Git name/email were explicitly "
            "chosen for the public root commit."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        evidence = build_clean_public_history(args)
    except BuildError as exc:
        print(f"clean_public_history_error={exc}", file=sys.stderr)
        return 1
    summary = evidence["readiness"]["summary"]
    print(f"clean_public_history_status={evidence['status']}")
    print(f"build_id={evidence['build_id']}")
    print(f"source_commit={evidence['source']['commit_oid']}")
    print(f"candidate_commit={evidence['candidate']['commit_oid']}")
    print(f"candidate_tree={evidence['candidate']['tree_oid']}")
    print(
        "readiness="
        f"{evidence['readiness']['status']} "
        f"blockers={summary['blockers']} "
        f"manual_reviews={summary['manual_reviews']} "
        f"warnings={summary['warnings']}"
    )
    print("remote_actions_performed=false")
    print("visibility_ready=false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
