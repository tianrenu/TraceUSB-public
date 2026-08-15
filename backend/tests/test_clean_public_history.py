from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "build_clean_public_history.py"
SPEC = importlib.util.spec_from_file_location("build_clean_public_history", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
builder = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = builder
SPEC.loader.exec_module(builder)


def _git(repo: Path, *args: str, input_bytes: bytes | None = None) -> bytes:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return completed.stdout


def _write(repo: Path, relative: str, content: str) -> None:
    target = repo / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def _fake_auditor_source() -> str:
    return r'''
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    ).stdout.strip()


parser = argparse.ArgumentParser()
parser.add_argument("--repo", required=True)
parser.add_argument("--publish-ref", required=True)
parser.add_argument("--review-ledger-template-output", required=True)
parser.add_argument("--json-output", required=True)
parser.add_argument("--markdown-output", required=True)
args = parser.parse_args()
head = git("rev-parse", "HEAD")
refs = [
    {"name": line.split(" ", 1)[0], "object_id": line.split(" ", 1)[1]}
    for line in git(
        "for-each-ref",
        "--format=%(refname) %(objectname)",
    ).splitlines()
    if line
]
authors = sorted(set(git("log", "--all", "--format=%ae").splitlines()))
blockers = 1 if Path("force-blocker.txt").exists() else 0
report = {
    "schema_version": "traceusb.open_source_readiness.v1",
    "status": "fail" if blockers else "manual_review_required",
    "summary": {
        "blockers": blockers,
        "manual_reviews": 1,
        "manual_reviews_resolved": 0,
        "manual_reviews_total": 1,
        "manual_reviews_unresolved": 1,
        "manual_reviews_requires_remediation": 0,
        "warnings": 0,
    },
    "repository": {
        "head": head,
        "local_refs": refs,
        "author_emails": authors,
        "working_tree_clean": not bool(git("status", "--porcelain=v1")),
    },
    "findings": [],
}
json_path = Path(args.json_output)
json_path.parent.mkdir(parents=True, exist_ok=True)
json_path.write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf-8")
Path(args.markdown_output).write_text("# synthetic readiness\n", encoding="utf-8")
Path(args.review_ledger_template_output).write_text(
    json.dumps({"schema_version": "traceusb.open_source_manual_review.v1"}) + "\n",
    encoding="utf-8",
)
print(f"open_source_readiness_status={report['status']}")
raise SystemExit(1 if blockers else 0)
'''.lstrip()


def _init_source(tmp_path: Path, *, force_blocker: bool = False) -> dict[str, object]:
    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-b", "main")
    _git(source, "config", "user.name", "Private Development")
    _git(source, "config", "user.email", "private-development@example.invalid")
    _write(source, ".gitignore", "build/\n")
    _write(source, "private-history-only.txt", "old private history object\n")
    _git(source, "add", ".")
    _git(source, "commit", "-m", "private historical commit")
    historical_commit = _git(source, "rev-parse", "HEAD").decode().strip()
    historical_blob = _git(
        source,
        "rev-parse",
        "HEAD:private-history-only.txt",
    ).decode().strip()

    _git(source, "rm", "private-history-only.txt")
    _write(source, "README.md", "# Synthetic public tree\n")
    _write(source, "scripts/audit_open_source_readiness.py", _fake_auditor_source())
    if force_blocker:
        _write(source, "force-blocker.txt", "synthetic blocker toggle\n")
    _git(source, "add", ".")
    _git(source, "commit", "-m", "current sanitized tree")
    current_commit = _git(source, "rev-parse", "HEAD").decode().strip()
    current_tree = _git(source, "rev-parse", "HEAD^{tree}").decode().strip()
    return {
        "source": source,
        "historical_commit": historical_commit,
        "historical_blob": historical_blob,
        "current_commit": current_commit,
        "current_tree": current_tree,
    }


def _build_command(
    state: dict[str, object],
    tmp_path: Path,
    *,
    suffix: str = "candidate",
    allow_placeholder: bool = True,
) -> tuple[list[str], Path, Path, Path]:
    output = tmp_path / suffix
    evidence = tmp_path / f"{suffix}.json"
    readiness = tmp_path / f"{suffix}-readiness"
    command = [
        sys.executable,
        str(SCRIPT_PATH),
        "--source-repo",
        str(state["source"]),
        "--source-commit",
        str(state["current_commit"]),
        "--output-dir",
        str(output),
        "--evidence-output",
        str(evidence),
        "--readiness-output-dir",
        str(readiness),
        "--author-name",
        "TraceUSB History Probe",
        "--author-email",
        "history-probe@traceusb.invalid",
        "--commit-date",
        "2026-07-28T08:00:00+08:00",
        "--commit-message",
        "chore: initialize synthetic public history",
    ]
    if allow_placeholder:
        command.append("--allow-placeholder-identity")
    return command, output, evidence, readiness


def _run_builder(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _all_objects(repo: Path) -> dict[str, str]:
    output = _git(
        repo,
        "cat-file",
        "--batch-all-objects",
        "--batch-check=%(objectname) %(objecttype)",
    ).decode()
    return {
        object_id: object_type
        for object_id, object_type in (
            line.split(" ", 1) for line in output.splitlines()
        )
    }


def test_builder_creates_exact_single_root_without_private_history(
    tmp_path: Path,
) -> None:
    state = _init_source(tmp_path)
    command, output, evidence_path, readiness = _build_command(state, tmp_path)
    injected_env = os.environ.copy()
    injected_env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = str(
        tmp_path / "untrusted-object-store"
    )
    injected_env["GIT_DIR"] = str(tmp_path / "untrusted.git")

    completed = _run_builder(command, cwd=REPO_ROOT, env=injected_env)

    assert completed.returncode == 0, completed.stderr
    assert "clean_public_history_status=probe_built" in completed.stdout
    candidate_commit = _git(output, "rev-parse", "HEAD").decode().strip()
    assert _git(output, "rev-parse", "HEAD^{tree}").decode().strip() == state[
        "current_tree"
    ]
    assert _git(output, "rev-list", "--count", "--all").decode().strip() == "1"
    assert _git(output, "rev-list", "--parents", "--max-count=1", "HEAD").decode().strip() == candidate_commit
    assert _git(output, "remote").decode().strip() == ""
    assert _git(output, "status", "--porcelain=v1").decode().strip() == ""
    objects = _all_objects(output)
    assert state["historical_commit"] not in objects
    assert state["historical_blob"] not in objects
    assert state["current_commit"] not in objects
    assert objects[candidate_commit] == "commit"
    assert set(objects.values()) == {"blob", "tree", "commit"}
    assert not (output / ".git" / "objects" / "info" / "alternates").exists()
    assert not (output / ".git" / "logs").exists()
    assert not (output / ".git" / "packed-refs").exists()

    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    serialized = evidence_path.read_text(encoding="utf-8")
    assert evidence["schema_version"] == builder.SCHEMA_VERSION
    assert evidence["status"] == "probe_built"
    assert evidence["source"]["commit_oid"] == state["current_commit"]
    assert evidence["candidate"]["commit_oid"] == candidate_commit
    assert evidence["candidate"]["verification"]["object_set_exact"] is True
    assert evidence["candidate"]["verification"]["single_root_commit"] is True
    assert evidence["remote_actions_performed"] is False
    assert evidence["visibility_ready"] is False
    assert evidence["readiness"]["summary"]["blockers"] == 0
    assert "history-probe@traceusb.invalid" not in serialized
    assert str(state["source"]) not in serialized
    assert (readiness / "pre-review.json").is_file()
    assert (readiness / "manual-review-ledger.json").is_file()


@pytest.mark.parametrize("existing_kind", ["output", "evidence", "readiness"])
def test_builder_refuses_existing_paths(
    tmp_path: Path,
    existing_kind: str,
) -> None:
    state = _init_source(tmp_path)
    command, output, evidence, readiness = _build_command(
        state,
        tmp_path,
        suffix=f"existing-{existing_kind}",
    )
    paths = {"output": output, "evidence": evidence, "readiness": readiness}
    target = paths[existing_kind]
    if existing_kind == "evidence":
        target.write_text("existing\n", encoding="utf-8")
    else:
        target.mkdir()

    completed = _run_builder(command, cwd=REPO_ROOT)

    assert completed.returncode == 1
    assert "already exists" in completed.stderr


def test_builder_refuses_dirty_source_before_creating_output(
    tmp_path: Path,
) -> None:
    state = _init_source(tmp_path)
    command, output, _evidence, _readiness = _build_command(state, tmp_path)
    _write(state["source"], "dirty.txt", "untracked\n")

    completed = _run_builder(command, cwd=REPO_ROOT)

    assert completed.returncode == 1
    assert "worktree is not clean" in completed.stderr
    assert not output.exists()


def test_builder_requires_explicit_probe_identity_switch(tmp_path: Path) -> None:
    state = _init_source(tmp_path)
    command, output, _evidence, _readiness = _build_command(
        state,
        tmp_path,
        allow_placeholder=False,
    )

    completed = _run_builder(command, cwd=REPO_ROOT)

    assert completed.returncode == 1
    assert "placeholder identity requires" in completed.stderr
    assert not output.exists()


def test_builder_requires_explicit_public_identity_confirmation(
    tmp_path: Path,
) -> None:
    state = _init_source(tmp_path)
    command, output, evidence, _readiness = _build_command(
        state,
        tmp_path,
        allow_placeholder=False,
    )
    command[command.index("--author-name") + 1] = "TraceUSB Maintainer"
    command[command.index("--author-email") + 1] = (
        "maintainer@users.noreply.github.com"
    )

    unconfirmed = _run_builder(command, cwd=REPO_ROOT)

    assert unconfirmed.returncode == 1
    assert "requires --confirm-public-identity" in unconfirmed.stderr
    assert not output.exists()

    command.append("--confirm-public-identity")
    confirmed = _run_builder(command, cwd=REPO_ROOT)

    assert confirmed.returncode == 0, confirmed.stderr
    payload = json.loads(evidence.read_text(encoding="utf-8"))
    assert payload["status"] == "candidate_built"
    assert payload["candidate"]["publication_identity_confirmed"] is True


@pytest.mark.parametrize("unsafe_state", ["replace", "graft", "shallow", "promisor", "alternate"])
def test_builder_rejects_unsafe_source_git_state(
    tmp_path: Path,
    unsafe_state: str,
) -> None:
    state = _init_source(tmp_path)
    source = state["source"]
    if unsafe_state == "replace":
        _git(source, "replace", str(state["current_commit"]), str(state["historical_commit"]))
    elif unsafe_state == "graft":
        grafts = source / ".git" / "info" / "grafts"
        grafts.parent.mkdir(parents=True, exist_ok=True)
        grafts.write_text(f"{state['current_commit']}\n", encoding="ascii")
    elif unsafe_state == "shallow":
        (source / ".git" / "shallow").write_text(
            f"{state['current_commit']}\n",
            encoding="ascii",
        )
    elif unsafe_state == "promisor":
        _git(source, "config", "remote.origin.promisor", "true")
    else:
        alternate_store = tmp_path / "alternate-objects"
        alternate_store.mkdir()
        alternates = source / ".git" / "objects" / "info" / "alternates"
        alternates.parent.mkdir(parents=True, exist_ok=True)
        alternates.write_text(str(alternate_store) + "\n", encoding="utf-8")
    command, output, _evidence, _readiness = _build_command(
        state,
        tmp_path,
        suffix=f"unsafe-{unsafe_state}",
    )

    completed = _run_builder(command, cwd=REPO_ROOT)

    assert completed.returncode == 1
    assert not output.exists()


@pytest.mark.parametrize("unsupported", ["lfs", "symlink", "gitlink"])
def test_source_tree_closure_rejects_unsupported_entries(
    tmp_path: Path,
    unsupported: str,
) -> None:
    state = _init_source(tmp_path)
    source = state["source"]
    if unsupported == "lfs":
        _write(
            source,
            "capture.pcap",
            "\n".join(
                [
                    "version https://git-lfs.github.com/spec/v1",
                    f"oid sha256:{'b' * 64}",
                    "size 456",
                    "",
                ]
            ),
        )
        _git(source, "add", "capture.pcap")
    elif unsupported == "symlink":
        blob = _git(
            source,
            "hash-object",
            "-w",
            "--stdin",
            input_bytes=b"README.md",
        ).decode().strip()
        _write(source, "synthetic-link", "README.md")
        _git(source, "update-index", "--add", "--cacheinfo", f"120000,{blob},synthetic-link")
    else:
        _git(
            source,
            "update-index",
            "--add",
            "--cacheinfo",
            f"160000,{state['historical_commit']},synthetic-module",
        )
    _git(source, "commit", "-m", f"add {unsupported} fixture")
    commit = _git(source, "rev-parse", "HEAD").decode().strip()

    with pytest.raises(builder.BuildError):
        builder._source_tree_closure(source, commit)


def test_candidate_verification_rejects_an_extra_object(tmp_path: Path) -> None:
    state = _init_source(tmp_path)
    command, output, evidence_path, _readiness = _build_command(state, tmp_path)
    completed = _run_builder(command, cwd=REPO_ROOT)
    assert completed.returncode == 0, completed.stderr
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    _git(output, "hash-object", "-w", "--stdin", input_bytes=b"extra private object")
    source_closure = builder._source_tree_closure(
        state["source"],
        state["current_commit"],
    )

    with pytest.raises(builder.BuildError, match="missing or extra objects"):
        builder.verify_candidate(
            source_repo=state["source"],
            source_closure=source_closure,
            candidate_repo=output,
            candidate_commit=evidence["candidate"]["commit_oid"],
            branch="main",
            author_name="TraceUSB History Probe",
            author_email="history-probe@traceusb.invalid",
        )


def test_builder_refuses_a_candidate_readiness_blocker(tmp_path: Path) -> None:
    state = _init_source(tmp_path, force_blocker=True)
    command, output, evidence, _readiness = _build_command(state, tmp_path)

    completed = _run_builder(command, cwd=REPO_ROOT)

    assert completed.returncode == 1
    assert "Readiness auditor did not return" in completed.stderr
    assert output.exists()
    assert not evidence.exists()
