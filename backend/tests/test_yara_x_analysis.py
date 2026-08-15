from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
from threading import Event
from typing import Any
import zipfile

import pytest

from app.core.paths import RuntimePaths
from app.services.bounded_process import BoundedProcessResult
from app.services.cases import create_case_workspace
from app.services.log_import import import_evidence_path
from app.services.yara_ruleset_pack import (
    YaraRuleSource,
    build_yara_ruleset_manifest,
)
from app.services.yara_x_analysis import (
    YaraXAnalysisError,
    YaraXEvidenceInvalid,
    YaraXOutputInvalid,
    analyze_yara_x_scoped,
    build_yara_x_environment,
    build_yara_x_invocation,
    canonical_yara_x_evidence_ids,
    parse_yara_x_ndjson,
)
from app.services.yara_x_toolpack import YaraXToolPack


CASE_ID = "CASE-20260730-YARA-X"
LICENSE = b"Apache-2.0 synthetic fixture\n"
RULE = b'''rule TraceUSB_Synthetic_Marker : synthetic benign {
  meta:
    author = "TraceUSB"
    description = "Synthetic marker"
    license = "Apache-2.0"
  strings:
    $marker = "TRACEUSB_YARA_X_SYNTHETIC_MARKER"
  condition:
    $marker
}
'''
SAMPLE = b"MZ\x00\x00TRACEUSB_YARA_X_SYNTHETIC_MARKER tail"


def _ruleset_bytes(rule_content: bytes = RULE) -> bytes:
    rule = YaraRuleSource(
        path="rules/synthetic.yar",
        size=len(rule_content),
        sha256=sha256(rule_content).hexdigest(),
        content=rule_content,
    )
    manifest = build_yara_ruleset_manifest(
        name="TraceUSB Synthetic Rules",
        version="1.0",
        source_kind="local_curated",
        source_uri="https://example.invalid/traceusb-rules",
        source_revision="synthetic-v1",
        license_expression="Apache-2.0",
        license_bytes=LICENSE,
        rules=[rule],
    )
    entries = [
        (
            "manifest.json",
            json.dumps(
                manifest,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode(),
        ),
        ("licenses/RULESET_LICENSE.txt", LICENSE),
        (rule.path, rule.content),
    ]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, content in entries:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return stream.getvalue()


def _ndjson(
    sample_path: str,
    *,
    rules: list[dict[str, Any]] | None = None,
) -> bytes:
    value = {
        "path": sample_path,
        "rules": rules
        if rules is not None
        else [
            {
                "identifier": "TraceUSB_Synthetic_Marker",
                "namespace": "traceusb_rules",
                "meta": [
                    ["author", "TraceUSB"],
                    ["description", "Synthetic marker"],
                    ["reference", "https://example.invalid/rule"],
                    ["custom_ignored", "not projected"],
                ],
                "tags": ["synthetic", "benign"],
                "strings": [
                    {
                        "identifier": "$marker",
                        "offset": 4,
                        "match": " ... 32 more bytes",
                    }
                ],
            }
        ],
    }
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"
    ).encode()


def _process_result(
    stdout: bytes,
    *,
    stderr: bytes = b"",
    return_code: int = 0,
    cancelled: bool = False,
    timed_out: bool = False,
    memory_limit_exceeded: bool = False,
    stdout_limit_exceeded: bool = False,
) -> BoundedProcessResult:
    return BoundedProcessResult(
        pid=4242,
        return_code=return_code,
        stdout=stdout,
        stderr=stderr,
        stdout_bytes_observed=len(stdout),
        stderr_bytes_observed=len(stderr),
        peak_private_commit_bytes=64 * 1024 * 1024,
        elapsed_seconds=0.1,
        cancelled=cancelled,
        timed_out=timed_out,
        memory_limit_exceeded=memory_limit_exceeded,
        stdout_limit_exceeded=stdout_limit_exceeded,
        stderr_limit_exceeded=False,
        stdout_line_limit_exceeded=False,
        job_object_used=True,
    )


def _toolpack(tmp_path: Path) -> YaraXToolPack:
    root = (tmp_path / "pack").resolve()
    root.mkdir(parents=True, exist_ok=True)
    executable = root / "yr.exe"
    executable.write_bytes(b"MZ synthetic engine")
    return YaraXToolPack(
        root=root,
        executable=executable,
        engine_version="1.19.0",
        engine_tag="v1.19.0",
        source_commit="fe40349ea12c5ccb89aae9f304b979c4fb410f66",
        file_count=2,
        total_bytes=24_886_245,
        files_manifest_sha256="1" * 64,
        lock_sha256="2" * 64,
    )


def _runtime_with_evidence(
    tmp_path: Path,
) -> tuple[RuntimePaths, Any, Any]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "YARA-X", "Synthetic lab")
    sample = tmp_path / "sample.bin"
    sample.write_bytes(SAMPLE)
    ruleset = tmp_path / "ruleset.zip"
    ruleset.write_bytes(_ruleset_bytes())
    sample_import = import_evidence_path(
        runtime,
        CASE_ID,
        sample,
        "file_sample",
    )
    ruleset_import = import_evidence_path(
        runtime,
        CASE_ID,
        ruleset,
        "yara_ruleset",
    )
    return runtime, sample_import, ruleset_import


def test_yara_x_evidence_ids_are_two_exact_nonsecret_ids() -> None:
    assert canonical_yara_x_evidence_ids("EV-1", "EV-2") == (
        "EV-1",
        "EV-2",
    )
    for sample, ruleset in (
        ("", "EV-2"),
        (" EV-1", "EV-2"),
        ("EV/1", "EV-2"),
        ("EV-1", "EV-1"),
    ):
        with pytest.raises(ValueError):
            canonical_yara_x_evidence_ids(sample, ruleset)
    with pytest.raises(ValueError):
        canonical_yara_x_evidence_ids(
            "EV-SECRET",
            "EV-2",
            protected_values=("EV-SECRET",),
        )


def test_yara_x_output_parser_projects_anchors_without_matched_bytes() -> None:
    path = r"D:\Cases\CASE\evidence\sample.bin"
    parsed = parse_yara_x_ndjson(
        _ndjson(path),
        expected_sample_path=path,
        sample_size=len(SAMPLE),
    )

    assert parsed[0]["identifier"] == "TraceUSB_Synthetic_Marker"
    assert parsed[0]["namespace"] == "traceusb_rules"
    assert parsed[0]["meta"] == [
        {"key": "author", "value": "TraceUSB"},
        {"key": "description", "value": "Synthetic marker"},
        {"key": "reference", "value": "https://example.invalid/rule"},
    ]
    assert parsed[0]["strings"] == [
        {
            "identifier": "$marker",
            "offset": 4,
            "match_length": 32,
            "matched_bytes_returned": False,
        }
    ]
    assert "TRACEUSB_YARA_X_SYNTHETIC_MARKER" not in json.dumps(parsed)


def test_yara_x_output_parser_accepts_completed_zero_match() -> None:
    path = r"D:\sample.bin"
    assert parse_yara_x_ndjson(
        _ndjson(path, rules=[]),
        expected_sample_path=path,
        sample_size=1,
    ) == []


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"{}\n",
        b"[]\n",
        b"\xff\n",
        b'{"path":"x","rules":[]}\n{"path":"x","rules":[]}\n',
    ],
)
def test_yara_x_output_parser_rejects_schema_and_encoding_drift(
    payload: bytes,
) -> None:
    with pytest.raises(YaraXOutputInvalid):
        parse_yara_x_ndjson(
            payload,
            expected_sample_path="x",
            sample_size=100,
        )


def test_yara_x_output_parser_rejects_raw_bytes_path_and_offsets() -> None:
    path = r"D:\sample.bin"
    base = json.loads(_ndjson(path))
    mutations = []
    raw = json.loads(json.dumps(base))
    raw["rules"][0]["strings"][0]["match"] = "TRACEUSB"
    mutations.append(raw)
    wrong_path = json.loads(json.dumps(base))
    wrong_path["path"] = r"D:\other.bin"
    mutations.append(wrong_path)
    bad_offset = json.loads(json.dumps(base))
    bad_offset["rules"][0]["strings"][0]["offset"] = len(SAMPLE)
    mutations.append(bad_offset)
    extra = json.loads(json.dumps(base))
    extra["rules"][0]["strings"][0]["xor_key"] = 1
    mutations.append(extra)
    for mutation in mutations:
        with pytest.raises(YaraXOutputInvalid):
            parse_yara_x_ndjson(
                (json.dumps(mutation) + "\n").encode(),
                expected_sample_path=path,
                sample_size=len(SAMPLE),
            )


def test_yara_x_output_parser_discards_result_limit_overflow() -> None:
    path = r"D:\sample.bin"
    rules = [
        {
            "identifier": f"Rule_{index}",
            "namespace": "traceusb_rules",
            "meta": [],
            "tags": [],
            "strings": [],
        }
        for index in range(257)
    ]
    with pytest.raises(YaraXOutputInvalid) as captured:
        parse_yara_x_ndjson(
            _ndjson(path, rules=rules),
            expected_sample_path=path,
            sample_size=1,
        )
    assert captured.value.code == "yara_x_result_limit_exceeded"


def test_yara_x_invocation_and_environment_are_fixed_and_secret_free(
    tmp_path: Path,
) -> None:
    pack = _toolpack(tmp_path)
    config = (tmp_path / "empty.toml").resolve()
    rules = [(tmp_path / "rule-01.yar").resolve()]
    sample = (tmp_path / "sample.bin").resolve()

    invocation = build_yara_x_invocation(
        pack,
        config_path=config,
        rule_paths=rules,
        sample_path=sample,
    )
    assert invocation == [
        str(pack.executable),
        "-C",
        str(config),
        "scan",
        "--output-format",
        "ndjson",
        "--print-meta",
        "--print-namespace",
        "--print-tags",
        "--print-strings=0",
        "--max-matches-per-pattern",
        "8",
        "--threads",
        "1",
        "--timeout",
        "45",
        "--no-mmap",
        "--disable-console-logs",
        f"traceusb_rules:{rules[0]}",
        str(sample),
    ]
    environment = build_yara_x_environment(
        pack,
        tmp_path,
        {
            "SystemRoot": r"C:\Windows",
            "WINDIR": r"C:\Windows",
            "COMSPEC": r"C:\Windows\System32\cmd.exe",
            "PROCESSOR_ARCHITECTURE": "AMD64",
            "MiniMax_API_KEY": "never-copy",
            "OPENAI_API_KEY": "never-copy",
            "HTTP_PROXY": "http://proxy.invalid",
        },
    )
    assert environment["HOME"] == str(tmp_path)
    assert environment["USERPROFILE"] == str(tmp_path)
    assert environment["TEMP"] == str(tmp_path / "temp")
    assert "MiniMax_API_KEY" not in environment
    assert "OPENAI_API_KEY" not in environment
    assert "HTTP_PROXY" not in environment
    assert "never-copy" not in str(environment)


def test_scoped_yara_x_analysis_uses_two_verified_evidence_and_cleans_scratch(
    tmp_path: Path,
) -> None:
    runtime, sample, ruleset = _runtime_with_evidence(tmp_path)
    pack = _toolpack(tmp_path)
    captured: dict[str, Any] = {}
    cancellation = Event()

    def runner(invocation, **kwargs):
        captured["invocation"] = list(invocation)
        captured.update(kwargs)
        assert Path(invocation[2]).read_bytes() == b""
        rule_path = Path(invocation[-2].split(":", 1)[1])
        assert rule_path.read_bytes() == RULE
        return _process_result(
            _ndjson(invocation[-1]),
            stderr=b"bounded compiler warning hidden from model",
        )

    result = analyze_yara_x_scoped(
        runtime,
        CASE_ID,
        sample_evidence_id=sample.evidence_id,
        ruleset_evidence_id=ruleset.evidence_id,
        source_tool_call_id="TC-YARA-1",
        cancellation=cancellation,
        process_runner=runner,
        toolpack_resolver=lambda _runtime: pack,
    )

    assert result["schema_version"] == "traceusb.yara_x_scan.v1"
    assert result["requested_evidence_ids"] == [
        sample.evidence_id,
        ruleset.evidence_id,
    ]
    assert result["sample"]["sha256"] == sha256(SAMPLE).hexdigest()
    assert result["ruleset"]["name"] == "TraceUSB Synthetic Rules"
    assert result["engine"]["version"] == "1.19.0"
    assert result["matching_rule_count"] == 1
    assert result["matches"][0]["strings"][0]["match_length"] == 32
    assert result["coverage"]["sample_scan_complete"] is True
    assert result["coverage"]["result_truncated"] is False
    assert result["coverage"]["job_object_used"] is True
    assert result["coverage"]["captured_stderr_bytes"] > 0
    assert result["confirmed_fact"] is False
    assert result["malware_confirmed"] is False
    assert result["host_infection_confirmed"] is False
    assert result["incident_attribution"] is False
    assert result["raw_sample_not_returned"] is True
    assert result["raw_rules_not_returned"] is True
    assert result["matched_bytes_not_returned"] is True
    assert RULE.decode() not in json.dumps(result)
    assert SAMPLE.decode(errors="ignore") not in json.dumps(result)
    assert str(runtime.traceusb_home) not in json.dumps(result)
    assert captured["cancellation"] is cancellation
    assert captured["limits"].timeout_seconds == 60
    assert captured["limits"].memory_hard_limit_bytes == 2048 * 1024 * 1024
    assert not (runtime.traceusb_home / "_rt" / "yara-x").exists()


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"cancelled": True, "return_code": 1}, "yara_x_cancelled"),
        ({"timed_out": True, "return_code": 1}, "yara_x_timed_out"),
        (
            {"memory_limit_exceeded": True, "return_code": 1},
            "yara_x_memory_limit_exceeded",
        ),
        (
            {"stdout_limit_exceeded": True, "return_code": 1},
            "yara_x_output_limit_exceeded",
        ),
        ({"return_code": 1}, "yara_x_scan_failed"),
    ],
)
def test_scoped_yara_x_analysis_maps_process_failures_without_partial(
    tmp_path: Path,
    kwargs: dict[str, Any],
    code: str,
) -> None:
    runtime, sample, ruleset = _runtime_with_evidence(tmp_path)
    pack = _toolpack(tmp_path)

    with pytest.raises(YaraXAnalysisError) as captured:
        analyze_yara_x_scoped(
            runtime,
            CASE_ID,
            sample_evidence_id=sample.evidence_id,
            ruleset_evidence_id=ruleset.evidence_id,
            process_runner=lambda invocation, **_kwargs: _process_result(
                _ndjson(invocation[-1]),
                **kwargs,
            ),
            toolpack_resolver=lambda _runtime: pack,
        )

    assert captured.value.code == code
    assert captured.value.partial_results_discarded is True
    assert not (runtime.traceusb_home / "_rt" / "yara-x").exists()


def test_scoped_yara_x_analysis_detects_sample_and_scratch_tamper(
    tmp_path: Path,
) -> None:
    runtime, sample, ruleset = _runtime_with_evidence(tmp_path)
    pack = _toolpack(tmp_path)
    sample_path = runtime.abs_from_rel(sample.stored_rel_path)

    def mutate_sample(invocation, **_kwargs):
        with sample_path.open("r+b") as stream:
            stream.seek(-1, 2)
            stream.write(b"X")
        return _process_result(_ndjson(invocation[-1]))

    with pytest.raises(YaraXEvidenceInvalid) as changed:
        analyze_yara_x_scoped(
            runtime,
            CASE_ID,
            sample_evidence_id=sample.evidence_id,
            ruleset_evidence_id=ruleset.evidence_id,
            process_runner=mutate_sample,
            toolpack_resolver=lambda _runtime: pack,
        )
    assert changed.value.code == "yara_x_sample_evidence_changed"
    sample_path.write_bytes(SAMPLE)

    def mutate_rule(invocation, **_kwargs):
        Path(invocation[-2].split(":", 1)[1]).write_bytes(b"tampered")
        return _process_result(_ndjson(invocation[-1]))

    with pytest.raises(YaraXAnalysisError) as scratch:
        analyze_yara_x_scoped(
            runtime,
            CASE_ID,
            sample_evidence_id=sample.evidence_id,
            ruleset_evidence_id=ruleset.evidence_id,
            process_runner=mutate_rule,
            toolpack_resolver=lambda _runtime: pack,
        )
    assert scratch.value.code == "yara_x_scratch_integrity_failed"
