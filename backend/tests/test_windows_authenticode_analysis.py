from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.command_process import CommandProcessResult
from app.services.log_import import import_evidence_path
from app.services.windows_authenticode_analysis import (
    WindowsAuthenticodeAnalysisError,
    WindowsAuthenticodeEvidenceInvalid,
    WindowsAuthenticodeOutputInvalid,
    analyze_windows_authenticode_scoped,
    build_authenticode_environment,
    build_authenticode_invocation,
    parse_windows_authenticode_engine_output,
    status_from_hresult,
)
from app.services.windows_authenticode_profile import (
    WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES,
    WINDOWS_AUTHENTICODE_SCRIPT_SHA256,
    WINDOWS_AUTHENTICODE_TIMEOUT_SECONDS,
)


CASE_ID = "CASE-20260729-AUTHENTICODE"
OTHER_CASE_ID = "CASE-20260729-AUTHENTICODE-OTHER"
EVIDENCE_BYTES = b"MZTRACEUSB-AUTHENTICODE-SYNTHETIC"


def _certificate() -> dict[str, Any]:
    return {
        "subject": "CN=TraceUSB \u6d4b\u8bd5 Publisher, O=Example Lab",
        "issuer": "CN=TraceUSB Synthetic Root",
        "thumbprint_sha1": "1" * 40,
        "certificate_sha256": "2" * 64,
        "serial_number": "00ab12",
        "not_before_utc": "2025-01-01T00:00:00.0000000Z",
        "not_after_utc": "2030-01-01T00:00:00Z",
        "signature_algorithm_oid": "1.2.840.113549.1.1.11",
        "public_key_algorithm_oid": "1.2.840.113549.1.1.1",
        "enhanced_key_usages": [
            {"oid": "1.3.6.1.5.5.7.3.3", "name": "Code Signing"},
            {"oid": "1.2.3.4", "name": ""},
        ],
    }


def _engine_payload(
    *,
    hresult: str = "0x00000000",
    certificate: dict[str, Any] | None = None,
    **overrides: Any,
) -> bytes:
    if certificate is None and hresult == "0x00000000":
        certificate = _certificate()
    payload: dict[str, Any] = {
        "schema_version": "traceusb.windows_authenticode_engine.v1",
        "engine_name": "winverifytrust_embedded_offline",
        "powershell_version": "5.1.22621.4391",
        "observed_at": "2026-07-29T01:02:03.4567890Z",
        "hresult": hresult,
        "certificate_present": certificate is not None,
        "certificate": certificate,
    }
    payload.update(overrides)
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def _process_result(
    *,
    stdout: bytes | None = None,
    stderr: bytes = b"",
    return_code: int = 0,
    cancelled: bool = False,
    timed_out: bool = False,
    job_object_used: bool = True,
) -> CommandProcessResult:
    return CommandProcessResult(
        pid=4321,
        return_code=return_code,
        stdout=_engine_payload() if stdout is None else stdout,
        stderr=stderr,
        cancelled=cancelled,
        timed_out=timed_out,
        job_object_used=job_object_used,
    )


def _runtime_with_evidence(
    tmp_path: Path,
    *,
    case_id: str = CASE_ID,
    source_type: str = "file_sample",
    payload: bytes = EVIDENCE_BYTES,
) -> tuple[RuntimePaths, Any, Path]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, case_id, "Authenticode", "Synthetic lab")
    source = tmp_path / f"{case_id}.bin"
    source.write_bytes(payload)
    imported = import_evidence_path(
        runtime,
        case_id,
        source,
        source_type,
    )
    return runtime, imported, source


def _fake_powershell(tmp_path: Path) -> Path:
    return (
        tmp_path
        / "Windows"
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    ).resolve()


def test_parser_accepts_strict_unicode_certificate_and_normalizes_utc() -> None:
    parsed = parse_windows_authenticode_engine_output(_engine_payload())

    assert parsed["hresult"] == "0x00000000"
    assert parsed["observed_at"] == "2026-07-29T01:02:03.456789+00:00"
    assert parsed["certificate"]["subject"].startswith("CN=TraceUSB \u6d4b\u8bd5")
    assert parsed["certificate"]["enhanced_key_usages"] == [
        {"oid": "1.2.3.4", "name": ""},
        {"oid": "1.3.6.1.5.5.7.3.3", "name": "Code Signing"},
    ]


@pytest.mark.parametrize(
    ("hresult", "expected"),
    [
        ("0x00000000", "valid"),
        ("0x800b0100", "not_signed"),
        ("0x80096010", "hash_mismatch"),
        ("0x800b0109", "untrusted_root"),
        ("0x800b0101", "expired"),
        ("0x800b010c", "revoked"),
        ("0x800b0110", "wrong_usage"),
        ("0x800b0111", "explicit_distrust"),
        ("0x800b0004", "subject_not_trusted"),
        ("0x800b010a", "chain_error"),
        ("0x800b0001", "unsupported"),
        ("0x800b0002", "unsupported"),
        ("0x800b0003", "unsupported"),
        ("0x81234567", "trust_error"),
    ],
)
def test_hresult_mapping_is_explicit_and_unknown_is_trust_error(
    hresult: str,
    expected: str,
) -> None:
    assert status_from_hresult(hresult) == expected


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"[]",
        b'{"schema_version":"traceusb.windows_authenticode_engine.v1"}',
        _engine_payload(extra="forbidden"),
        _engine_payload(schema_version="traceusb.unknown"),
        _engine_payload(engine_name="other"),
        _engine_payload(powershell_version=True),
        _engine_payload(powershell_version="5"),
        _engine_payload(observed_at="2026-07-29T01:02:03+08:00"),
        _engine_payload(hresult="0X00000000"),
        _engine_payload(certificate_present=1),
        _engine_payload(
            hresult="0x800b0100",
            certificate={"unexpected": True},
            certificate_present=False,
        ),
        b"\xff",
    ],
)
def test_parser_rejects_root_schema_type_and_encoding_drift(payload: bytes) -> None:
    with pytest.raises(WindowsAuthenticodeOutputInvalid):
        parse_windows_authenticode_engine_output(payload)


def test_parser_rejects_duplicate_json_keys_at_any_depth() -> None:
    root_duplicate = (
        b'{"schema_version":"traceusb.windows_authenticode_engine.v1",'
        b'"schema_version":"traceusb.windows_authenticode_engine.v1"}'
    )
    nested_duplicate = _engine_payload().replace(
        b'"subject":"',
        b'"subject":"duplicate","subject":"',
        1,
    )

    with pytest.raises(WindowsAuthenticodeOutputInvalid):
        parse_windows_authenticode_engine_output(root_duplicate)
    with pytest.raises(WindowsAuthenticodeOutputInvalid):
        parse_windows_authenticode_engine_output(nested_duplicate)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda cert: cert.pop("issuer"),
        lambda cert: cert.__setitem__("unknown", "value"),
        lambda cert: cert.__setitem__("subject", "x" * 2049),
        lambda cert: cert.__setitem__("thumbprint_sha1", "A" * 40),
        lambda cert: cert.__setitem__("certificate_sha256", "2" * 63),
        lambda cert: cert.__setitem__("serial_number", ""),
        lambda cert: cert.__setitem__("signature_algorithm_oid", "not-an-oid"),
        lambda cert: cert.__setitem__(
            "not_before_utc",
            "2025-01-01T00:00:00+08:00",
        ),
        lambda cert: cert.__setitem__("enhanced_key_usages", "not-a-list"),
        lambda cert: cert.__setitem__(
            "enhanced_key_usages",
            [{"oid": "1.2.3", "name": "x"}] * 33,
        ),
        lambda cert: cert.__setitem__(
            "enhanced_key_usages",
            [
                {"oid": "1.2.3", "name": "x"},
                {"oid": "1.2.3", "name": "x"},
            ],
        ),
        lambda cert: cert.__setitem__(
            "enhanced_key_usages",
            [{"oid": "1.2.3", "name": "x", "extra": "no"}],
        ),
    ],
)
def test_parser_rejects_malformed_certificate_and_eku(
    mutate,
) -> None:
    certificate = _certificate()
    mutate(certificate)

    with pytest.raises(WindowsAuthenticodeOutputInvalid):
        parse_windows_authenticode_engine_output(
            _engine_payload(certificate=certificate)
        )


def test_invocation_and_environment_are_server_owned_and_secret_minimal(
    tmp_path: Path,
) -> None:
    powershell = _fake_powershell(tmp_path)
    script = (tmp_path / "scratch" / "analyze.ps1").resolve()
    evidence = (tmp_path / "case" / "sample.exe").resolve()
    environment = build_authenticode_environment(
        powershell,
        tmp_path / "scratch",
        {
            "SystemRoot": str(tmp_path / "Windows"),
            "WINDIR": str(tmp_path / "Windows"),
            "COMSPEC": "cmd.exe",
            "PATHEXT": ".EXE",
            "PROCESSOR_ARCHITECTURE": "AMD64",
            "NUMBER_OF_PROCESSORS": "8",
            "MiniMax_API_KEY": "never-copy-me",
            "OPENAI_API_KEY": "never-copy-me-either",
            "USERPROFILE": "C:\\Sensitive\\Profile",
            "PSModulePath": "C:\\Sensitive\\Modules",
        },
    )

    assert build_authenticode_invocation(
        powershell,
        script_path=script,
        evidence_path=evidence,
    ) == [
        str(powershell),
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-TargetPath",
        str(evidence),
    ]
    assert environment["TEMP"] == str(tmp_path / "scratch" / "temp")
    assert environment["TMP"] == environment["TEMP"]
    assert "MiniMax_API_KEY" not in environment
    assert "OPENAI_API_KEY" not in environment
    assert "USERPROFILE" not in environment
    assert "PSModulePath" not in environment
    assert "never-copy-me" not in str(environment)


def test_scoped_analysis_verifies_evidence_runs_fixed_profile_and_cleans_scratch(
    tmp_path: Path,
) -> None:
    runtime, imported, source = _runtime_with_evidence(tmp_path)
    captured: dict[str, Any] = {}
    cancellation = Event()

    def runner(invocation, **kwargs):
        captured["invocation"] = list(invocation)
        captured.update(kwargs)
        script_path = Path(invocation[-3])
        assert sha256(script_path.read_bytes()).hexdigest() == (
            WINDOWS_AUTHENTICODE_SCRIPT_SHA256
        )
        assert Path(invocation[-1]) == runtime.abs_from_rel(
            imported.stored_rel_path
        )
        return _process_result()

    result = analyze_windows_authenticode_scoped(
        runtime,
        CASE_ID,
        evidence_id=imported.evidence_id,
        source_tool_call_id="TC-SOURCE-1",
        cancellation=cancellation,
        process_runner=runner,
        powershell_resolver=lambda: _fake_powershell(tmp_path),
    )

    assert result["schema_version"] == (
        "traceusb.windows_authenticode_analysis.v1"
    )
    assert result["requested_evidence_ids"] == [imported.evidence_id]
    assert result["consumed_evidence_ids"] == [imported.evidence_id]
    assert result["source"] == {
        "evidence_id": imported.evidence_id,
        "byte_size": len(EVIDENCE_BYTES),
        "sha256": sha256(EVIDENCE_BYTES).hexdigest(),
    }
    assert result["trust"] == {
        "status": "valid",
        "hresult": "0x00000000",
        "signature_present": True,
        "signature_integrity_valid": True,
        "current_host_trust_accepted": True,
    }
    assert result["coverage"]["source_tool_call_id"] == "TC-SOURCE-1"
    assert result["coverage"]["network_retrieval_disabled"] is True
    assert result["coverage"]["revocation_checked"] is False
    assert result["coverage"]["catalog_signature_checked"] is False
    assert result["advisory_only"] is True
    assert result["confirmed_fact"] is False
    assert result["malware_confirmed"] is False
    assert result["sample_executed"] is False
    assert result["raw_payload_not_returned"] is True
    assert result["host_path_not_returned"] is True
    assert captured["timeout_seconds"] == WINDOWS_AUTHENTICODE_TIMEOUT_SECONDS
    assert captured["cancellation"] is cancellation
    assert captured["cwd"].parent == runtime.traceusb_home / "_rt"
    assert captured["environment"]["TEMP"].startswith(str(captured["cwd"]))
    assert str(source) not in str(result)
    assert str(runtime.traceusb_home) not in str(result)
    assert EVIDENCE_BYTES.decode("ascii") not in str(result)
    assert not (runtime.traceusb_home / "_rt").exists()


@pytest.mark.parametrize(
    ("source_type", "case_id", "tamper", "expected_code"),
    [
        ("web_log", CASE_ID, False, "authenticode_source_type_invalid"),
        ("file_sample", OTHER_CASE_ID, False, "authenticode_evidence_invalid"),
        ("file_sample", CASE_ID, True, "authenticode_evidence_invalid"),
    ],
)
def test_scoped_analysis_rejects_source_case_and_preexisting_tamper(
    tmp_path: Path,
    source_type: str,
    case_id: str,
    tamper: bool,
    expected_code: str,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(
        tmp_path,
        source_type=source_type,
    )
    if case_id == OTHER_CASE_ID:
        create_case_workspace(runtime, case_id, "Other", "Synthetic lab")
    if tamper:
        runtime.abs_from_rel(imported.stored_rel_path).write_bytes(
            b"MZTRACEUSB-AUTHENTICODE-TAMPERED"
        )

    with pytest.raises(
        WindowsAuthenticodeEvidenceInvalid,
    ) as captured:
        analyze_windows_authenticode_scoped(
            runtime,
            case_id,
            evidence_id=imported.evidence_id,
            process_runner=lambda *args, **kwargs: _process_result(),
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )

    assert captured.value.code == expected_code
    assert not (runtime.traceusb_home / "_rt").exists()


def test_scoped_analysis_detects_same_size_evidence_change_during_process(
    tmp_path: Path,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)

    def runner(invocation, **kwargs):
        evidence_path = Path(invocation[-1])
        changed = bytearray(evidence_path.read_bytes())
        changed[-1] ^= 0x01
        evidence_path.write_bytes(changed)
        return _process_result()

    with pytest.raises(WindowsAuthenticodeEvidenceInvalid) as captured:
        analyze_windows_authenticode_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=runner,
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )

    assert captured.value.code == "authenticode_evidence_changed"
    assert captured.value.stdout_bytes > 0
    assert not (runtime.traceusb_home / "_rt").exists()


@pytest.mark.skipif(
    os.name != "nt",
    reason="Delete-sharing semantics are Windows-only.",
)
def test_scoped_analysis_denies_evidence_rename_while_wintrust_uses_path(
    tmp_path: Path,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)

    def runner(invocation, **kwargs):
        evidence_path = Path(invocation[-1])
        with pytest.raises(OSError):
            evidence_path.rename(evidence_path.with_suffix(".renamed"))
        return _process_result()

    result = analyze_windows_authenticode_scoped(
        runtime,
        CASE_ID,
        evidence_id=imported.evidence_id,
        process_runner=runner,
        powershell_resolver=lambda: _fake_powershell(tmp_path),
    )

    assert result["trust"]["status"] == "valid"
    assert runtime.abs_from_rel(imported.stored_rel_path).is_file()
    assert not (runtime.traceusb_home / "_rt").exists()


def test_scoped_analysis_cleans_partial_scratch_creation_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)
    original_mkdir = Path.mkdir

    def fail_temp_mkdir(path: Path, *args, **kwargs):
        if (
            path.name == "temp"
            and path.parent.name.startswith("authenticode-")
        ):
            raise OSError("synthetic scratch failure")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fail_temp_mkdir)

    with pytest.raises(WindowsAuthenticodeAnalysisError) as captured:
        analyze_windows_authenticode_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=lambda *args, **kwargs: _process_result(),
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )

    assert captured.value.code == "authenticode_scratch_failed"
    assert not (runtime.traceusb_home / "_rt").exists()


@pytest.mark.parametrize(
    ("result", "expected_type", "expected_code"),
    [
        (
            _process_result(cancelled=True),
            WindowsAuthenticodeAnalysisError,
            "authenticode_cancelled",
        ),
        (
            _process_result(timed_out=True),
            WindowsAuthenticodeAnalysisError,
            "authenticode_timed_out",
        ),
        (
            _process_result(return_code=7),
            WindowsAuthenticodeAnalysisError,
            "authenticode_process_failed",
        ),
        (
            _process_result(stderr=b"unexpected warning"),
            WindowsAuthenticodeAnalysisError,
            "authenticode_process_failed",
        ),
        (
            _process_result(
                stdout=b"x" * (WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES + 1)
            ),
            WindowsAuthenticodeOutputInvalid,
            "authenticode_output_oversized",
        ),
        (
            _process_result(
                stderr=b"x" * (WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES + 1)
            ),
            WindowsAuthenticodeOutputInvalid,
            "authenticode_output_oversized",
        ),
        (
            _process_result(stdout=b"\xff"),
            WindowsAuthenticodeOutputInvalid,
            "authenticode_output_invalid",
        ),
    ],
)
def test_scoped_analysis_rejects_process_and_output_failures_without_partial_result(
    tmp_path: Path,
    result: CommandProcessResult,
    expected_type,
    expected_code: str,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)

    with pytest.raises(expected_type) as captured:
        analyze_windows_authenticode_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=lambda *args, **kwargs: result,
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )

    assert captured.value.code == expected_code
    assert not hasattr(captured.value, "certificate")
    assert not (runtime.traceusb_home / "_rt").exists()


def test_scoped_analysis_rejects_engine_start_and_script_tamper(
    tmp_path: Path,
) -> None:
    runtime, imported, _ = _runtime_with_evidence(tmp_path)

    def start_failure(*args, **kwargs):
        raise OSError("synthetic start failure")

    with pytest.raises(WindowsAuthenticodeAnalysisError) as captured:
        analyze_windows_authenticode_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=start_failure,
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == "authenticode_process_start_failed"

    def tamper_script(invocation, **kwargs):
        Path(invocation[-3]).write_text("Write-Output 'tampered'", encoding="utf-8")
        return _process_result()

    with pytest.raises(WindowsAuthenticodeAnalysisError) as captured:
        analyze_windows_authenticode_scoped(
            runtime,
            CASE_ID,
            evidence_id=imported.evidence_id,
            process_runner=tamper_script,
            powershell_resolver=lambda: _fake_powershell(tmp_path),
        )
    assert captured.value.code == "authenticode_script_invalid"
    assert not (runtime.traceusb_home / "_rt").exists()
