from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "audit_open_source_readiness.py"
SPEC = importlib.util.spec_from_file_location("audit_open_source_readiness", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
audit_module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = audit_module
SPEC.loader.exec_module(audit_module)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _write(repo: Path, relative: str, content: str) -> None:
    target = repo / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "TraceUSB Test")
    _git(repo, "config", "user.email", "synthetic@example.invalid")
    for path in audit_module.REQUIRED_PUBLIC_FILES:
        _write(repo, path, f"# synthetic {path}\n")
    for path in audit_module.REQUIRED_PROVENANCE_FILES:
        if path.endswith(".json"):
            _write(
                repo,
                path,
                json.dumps(
                    {
                        "repository": "https://github.com/openai/codex",
                        "commit": "b24aa20107f365a1d0f06de9e0b28df5c516c7dd",
                        "license": "Apache-2.0",
                    }
                ),
            )
        else:
            _write(repo, path, "synthetic provenance fixture\n")
    _write(
        repo,
        "backend/pyproject.toml",
        '[project]\nname = "synthetic"\nversion = "0.0.0"\ndependencies = []\n',
    )
    _write(
        repo,
        "frontend/package-lock.json",
        json.dumps(
            {
                "name": "synthetic",
                "lockfileVersion": 3,
                "requires": True,
                "packages": {},
            }
        ),
    )
    _write(
        repo,
        ".gitignore",
        "\n".join(
            [
                "config/local.env",
                ".env",
                ".codex/",
                ".traceusb-verify-tmp/",
                ".venv/",
                "*.egg-info/",
                "node_modules/",
                "dist/",
                "build/",
                "logs/",
                "cases/",
                "",
            ]
        ),
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "synthetic baseline")
    return repo


def _audit(
    repo: Path,
    *,
    max_blob_bytes: int = audit_module.DEFAULT_MAX_BLOB_BYTES,
    review_ledger: Path | None = None,
) -> dict[str, object]:
    return audit_module.audit_repository(
        repo,
        max_blob_bytes=max_blob_bytes,
        publish_refs=("HEAD",),
        review_ledger=review_ledger,
    )


def _review_template(report: dict[str, object]) -> dict[str, object]:
    return audit_module.build_review_ledger_template(report)


def _write_ledger(
    repo: Path,
    payload: dict[str, object],
    *,
    newline: str = "\n",
) -> Path:
    target = repo / "build" / "open-source-readiness" / "review-ledger.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    target.write_bytes((serialized.replace("\n", newline) + newline).encode("utf-8"))
    return target


def _set_terminal_review(
    entry: dict[str, object],
    disposition: str,
    *,
    reviewer: str = "Synthetic Reviewer",
    rationale_code: str = "metadata_approved",
) -> None:
    entry.update(
        {
            "disposition": disposition,
            "reviewer": reviewer,
            "reviewed_at": "2026-07-26T12:00:00+08:00",
            "rationale_code": rationale_code,
            "evidence_refs": ["REVIEW-001"],
        }
    )


def test_safe_fixture_is_manual_not_false_pass(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)

    report = _audit(repo)

    assert report["status"] == "manual_review_required"
    assert report["summary"]["blockers"] == 0
    assert any(
        item["rule_id"] == "commit_author_email" for item in report["findings"]
    )
    markdown = audit_module.render_markdown(report)
    assert "NOT VISIBILITY-READY" in markdown


def test_lfs_inventory_requires_an_exact_pointer_file(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _write(
        repo,
        "scripts/scanner.py",
        'SIGNATURE = "version https://git-lfs.github.com/spec/v1"\n',
    )
    _git(repo, "add", "scripts/scanner.py")
    _git(repo, "commit", "-m", "add scanner signature")

    reference_report = _audit(repo)

    assert "scripts/scanner.py" not in reference_report["repository"][
        "lfs_pointer_paths"
    ]

    _write(
        repo,
        "fixtures/capture.bin",
        "\n".join(
            [
                "version https://git-lfs.github.com/spec/v1",
                f"oid sha256:{'a' * 64}",
                "size 123",
                "",
            ]
        ),
    )
    _git(repo, "add", "fixtures/capture.bin")
    _git(repo, "commit", "-m", "add exact lfs pointer")

    pointer_report = _audit(repo)

    assert pointer_report["repository"]["lfs_pointer_paths"] == [
        "fixtures/capture.bin"
    ]


def test_numeric_toolchain_version_literal_does_not_self_match_auditor() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    expected = ".".join(("14", "44", "17", "14"))

    assert audit_module.NUMERIC_TOOLCHAIN_VERSION == expected
    assert f'"{expected}"' not in source


def test_deleted_history_secret_fails_without_echoing_value(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    secret = "github_pat_" + ("A" * 30)
    _write(repo, "notes.txt", f"credential={secret}\n")
    _git(repo, "add", "notes.txt")
    _git(repo, "commit", "-m", "add accidental credential")
    _git(repo, "rm", "notes.txt")
    _git(repo, "commit", "-m", "delete accidental credential")

    report = _audit(repo)
    serialized = json.dumps(report, ensure_ascii=False)

    assert report["status"] == "fail"
    assert any(
        item["rule_id"] == "github_fine_grained_token"
        and item["severity"] == "blocker"
        for item in report["findings"]
    )
    assert secret not in serialized
    assert secret not in audit_module.render_markdown(report)


def test_explicit_test_placeholder_is_warning_not_blocker(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    placeholder = "github_pat_" + ("B" * 30)
    _write(
        repo,
        "backend/tests/test_secret_fixture.py",
        f'# fake synthetic test token: "{placeholder}"\n',
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "add synthetic placeholder")

    report = _audit(repo)

    assert not any(
        item["rule_id"] == "github_fine_grained_token"
        and item["severity"] == "blocker"
        for item in report["findings"]
    )
    assert any(
        item["rule_id"] == "github_fine_grained_token_placeholder"
        and item["severity"] == "warning"
        for item in report["findings"]
    )


def test_forbidden_artifact_in_current_tree_fails(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _write(repo, "dist/TraceUSB.exe", "synthetic-not-a-real-binary")
    _git(repo, "add", "-f", "dist/TraceUSB.exe")
    _git(repo, "commit", "-m", "add forbidden artifact")

    report = _audit(repo)

    assert report["status"] == "fail"
    assert any(
        item["rule_id"] in {"forbidden_root", "forbidden_artifact"}
        and item["path"] == "dist/TraceUSB.exe"
        for item in report["findings"]
    )


def test_missing_gitignore_source_boundary_fails(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    gitignore = repo / ".gitignore"
    gitignore.write_text(
        gitignore.read_text(encoding="utf-8").replace("dist/\n", ""),
        encoding="utf-8",
    )

    report = _audit(repo)

    assert report["status"] == "fail"
    assert any(
        item["rule_id"] == "gitignore_boundary_missing"
        and item["path"] == ".gitignore"
        for item in report["findings"]
    )


def test_public_ipv4_requires_manual_review(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    public_ip = ".".join(["9"] * 4)
    _write(repo, "sample.txt", f"synthetic target candidate: {public_ip}\n")
    _git(repo, "add", "sample.txt")
    _git(repo, "commit", "-m", "add public identifier")

    report = _audit(repo)

    assert any(
        item["rule_id"] == "public_ipv4"
        and item["severity"] == "manual_review"
        and item["path"] == "sample.txt"
        for item in report["findings"]
    )


def test_known_customer_identifier_fingerprint_is_blocker(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    prohibited = ".".join(("38", "190", "252", "181"))
    _write(repo, "historical-note.txt", f"target={prohibited}\n")
    _git(repo, "add", "historical-note.txt")
    _git(repo, "commit", "-m", "add prohibited real-world identifier")

    report = _audit(repo)
    serialized = json.dumps(report, ensure_ascii=False)

    assert report["status"] == "fail"
    assert any(
        item["rule_id"] == "known_customer_identifier"
        and item["severity"] == "blocker"
        for item in report["findings"]
    )
    assert prohibited not in serialized


def test_oversized_history_blob_fails_closed(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _write(repo, "large.txt", "x" * 4096)
    _git(repo, "add", "large.txt")
    _git(repo, "commit", "-m", "add oversized blob")

    report = _audit(repo, max_blob_bytes=2048)

    assert report["status"] == "fail"
    assert any(
        item["rule_id"] in {"candidate_file_oversized", "history_blob_oversized"}
        and item["path"] == "large.txt"
        for item in report["findings"]
    )


def test_fail_on_manual_review_uses_exit_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    exit_code = audit_module.main(
        ["--repo", str(repo), "--fail-on-manual-review"]
    )

    assert exit_code == 2


def test_review_ledger_template_is_deterministic_and_acceptance_can_pass(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path)
    report = _audit(repo)

    first = _review_template(report)
    second = _review_template(report)

    assert first == second
    assert first["schema_version"] == audit_module.REVIEW_SCHEMA_VERSION
    assert len(first["entries"]) == 1
    entry = first["entries"][0]
    assert entry["rule_id"] == "commit_author_email"
    assert re.fullmatch(r"[0-9a-f]{64}", entry["review_key"])
    _set_terminal_review(entry, "accepted_for_publication")
    ledger = _write_ledger(repo, first)

    reviewed = _audit(repo, review_ledger=ledger)
    serialized = json.dumps(reviewed, ensure_ascii=False)
    markdown = audit_module.render_markdown(reviewed)

    assert reviewed["status"] == "pass"
    assert reviewed["summary"]["manual_reviews"] == 0
    assert reviewed["summary"]["manual_reviews_total"] == 1
    assert reviewed["summary"]["manual_reviews_resolved"] == 1
    assert "Synthetic Reviewer" not in serialized
    assert "metadata_approved" not in serialized
    assert "Synthetic Reviewer" not in markdown
    assert "Review key:" in markdown
    assert "accepted_for_publication" in markdown


def test_pending_review_ledger_preserves_manual_exit_two_and_accepts_crlf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path)
    template = _review_template(_audit(repo))
    ledger = _write_ledger(repo, template, newline="\r\n")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    exit_code = audit_module.main(
        [
            "--repo",
            str(repo),
            "--review-ledger",
            str(ledger),
            "--fail-on-manual-review",
        ]
    )

    assert exit_code == 2


def test_review_ledger_cannot_override_automatic_blocker(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    secret = "github_pat_" + ("C" * 30)
    _write(repo, "historical-secret.txt", secret)
    _git(repo, "add", "historical-secret.txt")
    _git(repo, "commit", "-m", "add prohibited secret")
    _git(repo, "rm", "historical-secret.txt")
    _git(repo, "commit", "-m", "remove prohibited secret")
    report = _audit(repo)
    template = _review_template(report)
    assert all(
        entry["rule_id"] != "github_fine_grained_token"
        for entry in template["entries"]
    )
    for entry in template["entries"]:
        _set_terminal_review(entry, "accepted_for_publication")
    ledger = _write_ledger(repo, template)

    reviewed = _audit(repo, review_ledger=ledger)

    assert reviewed["status"] == "fail"
    assert any(
        item["rule_id"] == "github_fine_grained_token"
        and item["severity"] == "blocker"
        for item in reviewed["findings"]
    )
    assert secret not in json.dumps(reviewed, ensure_ascii=False)


def test_review_ledger_scope_fails_closed_after_head_change(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    template = _review_template(_audit(repo))
    ledger = _write_ledger(repo, template)
    _write(repo, "safe-change.txt", "synthetic safe change\n")
    _git(repo, "add", "safe-change.txt")
    _git(repo, "commit", "-m", "change reviewed source")

    with pytest.raises(audit_module.AuditFailure, match="scope mismatch"):
        _audit(repo, review_ledger=ledger)


def test_review_ledger_scope_binds_scan_parameters(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    template = _review_template(_audit(repo, max_blob_bytes=1024 * 1024))
    ledger = _write_ledger(repo, template)

    with pytest.raises(audit_module.AuditFailure, match="scope mismatch"):
        _audit(repo, max_blob_bytes=2 * 1024 * 1024, review_ledger=ledger)


@pytest.mark.parametrize(
    "mutation,error",
    [
        ("duplicate", "duplicate review_key"),
        ("unknown", "unknown review_key"),
        ("missing", "every current manual finding"),
        ("malformed_terminal", "terminal review entries require"),
    ],
)
def test_review_ledger_invalid_entries_fail_closed(
    tmp_path: Path, mutation: str, error: str
) -> None:
    repo = _init_repo(tmp_path)
    template = _review_template(_audit(repo))
    if mutation == "duplicate":
        template["entries"].append(dict(template["entries"][0]))
    elif mutation == "unknown":
        template["entries"][0]["review_key"] = "0" * 64
    elif mutation == "missing":
        template["entries"].clear()
    else:
        template["entries"][0]["disposition"] = "accepted_for_publication"
    ledger = _write_ledger(repo, template)

    with pytest.raises(audit_module.AuditFailure, match=error):
        _audit(repo, review_ledger=ledger)


def test_requires_remediation_is_reviewer_originated_blocker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path)
    template = _review_template(_audit(repo))
    _set_terminal_review(
        template["entries"][0],
        "requires_remediation",
        reviewer="Private Reviewer Identity",
    )
    ledger = _write_ledger(repo, template)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    reviewed = _audit(repo, review_ledger=ledger)
    exit_code = audit_module.main(
        [
            "--repo",
            str(repo),
            "--review-ledger",
            str(ledger),
            "--fail-on-manual-review",
        ]
    )
    serialized = json.dumps(reviewed, ensure_ascii=False)

    assert exit_code == 1
    assert reviewed["status"] == "fail"
    assert reviewed["summary"]["blockers"] == 1
    assert reviewed["summary"]["manual_reviews_requires_remediation"] == 1
    assert reviewed["summary"]["manual_reviews"] == 0
    assert any(
        item["rule_id"] == "manual_review_requires_remediation"
        and item["review_status"] == "reviewer_originated_blocker"
        for item in reviewed["findings"]
    )
    assert "Private Reviewer Identity" not in serialized
    assert "metadata_approved" not in serialized


def test_review_ledger_artifacts_inside_repo_must_be_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    exit_code = audit_module.main(
        [
            "--repo",
            str(repo),
            "--review-ledger-template-output",
            str(repo / "review-ledger.json"),
        ]
    )

    assert exit_code == 3
    assert not (repo / "review-ledger.json").exists()


def test_repository_public_surface_and_ci_contract() -> None:
    for relative in audit_module.REQUIRED_PUBLIC_FILES:
        assert (REPO_ROOT / relative).is_file(), relative

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    for marker in (
        "AI 主控、Evidence-constrained、Human-as-Field-Interface",
        "confirmed_source_host = none",
        "不同物理 Windows 主机 cross-host",
        "首次 GitHub 发布策略是 **source-only**",
        "Repository public visibility",
    ):
        assert marker in readme

    workflow = (REPO_ROOT / ".github/workflows/ci.yml").read_text(
        encoding="utf-8"
    )
    assert "permissions:\n  contents: read" in workflow
    assert "pull_request_target" not in workflow
    assert "fetch-depth: 0" in workflow
    assert "audit_open_source_readiness.py" in workflow
    assert "--publish-ref HEAD" in workflow
    action_refs = re.findall(r"uses:\s*[^@\s]+@([0-9a-f]{40})", workflow)
    assert len(action_refs) == 7
    assert not re.search(r"uses:\s*[^@\s]+@v\d", workflow)
