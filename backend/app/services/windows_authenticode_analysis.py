from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from threading import Event
from typing import Any, Callable, Mapping

from app.core.paths import RuntimePaths
from app.services.command_process import (
    CommandProcessResult,
    run_command_process,
)
from app.services.evidence_gate import open_verified_binary_evidence
from app.services.file_sample_analysis import (
    FILE_SAMPLE_SOURCE_TYPE,
    MAX_FILE_SAMPLE_BYTES,
)
from app.services.windows_authenticode_profile import (
    WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA,
    WINDOWS_AUTHENTICODE_ENGINE_SCHEMA,
    WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES,
    WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT,
    WINDOWS_AUTHENTICODE_SCRIPT_SHA256,
    WINDOWS_AUTHENTICODE_TIMEOUT_SECONDS,
)


_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_HRESULT_PATTERN = re.compile(r"^0x[0-9a-f]{8}$")
_POWERSHELL_VERSION_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]+){1,4}$")
_SHA1_PATTERN = re.compile(r"^[0-9a-f]{40}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_HEX_PATTERN = re.compile(r"^[0-9a-f]{1,512}$")
_OID_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]+)+$")
_ENGINE_ROOT_KEYS = frozenset(
    {
        "schema_version",
        "engine_name",
        "powershell_version",
        "observed_at",
        "hresult",
        "certificate_present",
        "certificate",
    }
)
_CERTIFICATE_KEYS = frozenset(
    {
        "subject",
        "issuer",
        "thumbprint_sha1",
        "certificate_sha256",
        "serial_number",
        "not_before_utc",
        "not_after_utc",
        "signature_algorithm_oid",
        "public_key_algorithm_oid",
        "enhanced_key_usages",
    }
)
_EKU_KEYS = frozenset({"oid", "name"})
_SYSTEM_ENV_KEYS = (
    "SystemRoot",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
)

_HRESULT_STATUS = {
    "0x00000000": "valid",
    "0x800b0100": "not_signed",  # TRUST_E_NOSIGNATURE
    "0x80096010": "hash_mismatch",  # TRUST_E_BAD_DIGEST
    "0x800b0109": "untrusted_root",  # CERT_E_UNTRUSTEDROOT
    "0x800b0101": "expired",  # CERT_E_EXPIRED
    "0x800b010c": "revoked",  # CERT_E_REVOKED
    "0x800b0110": "wrong_usage",  # CERT_E_WRONG_USAGE
    "0x800b0111": "explicit_distrust",  # TRUST_E_EXPLICIT_DISTRUST
    "0x800b0004": "subject_not_trusted",  # TRUST_E_SUBJECT_NOT_TRUSTED
    "0x800b010a": "chain_error",  # CERT_E_CHAINING
    "0x800b0001": "unsupported",  # TRUST_E_PROVIDER_UNKNOWN
    "0x800b0002": "unsupported",  # TRUST_E_ACTION_UNKNOWN
    "0x800b0003": "unsupported",  # TRUST_E_SUBJECT_FORM_UNKNOWN
}


class WindowsAuthenticodeAnalysisError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        stdout_bytes: int = 0,
        stderr_bytes: int = 0,
    ):
        super().__init__(message)
        self.code = code
        self.stdout_bytes = max(0, int(stdout_bytes))
        self.stderr_bytes = max(0, int(stderr_bytes))


class WindowsAuthenticodeEvidenceInvalid(WindowsAuthenticodeAnalysisError):
    pass


class WindowsAuthenticodeOutputInvalid(WindowsAuthenticodeAnalysisError):
    pass


ProcessRunner = Callable[..., CommandProcessResult]
PowerShellResolver = Callable[..., Path]


def analyze_windows_authenticode_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    evidence_id: str,
    source_tool_call_id: str | None = None,
    cancellation: Event | None = None,
    process_runner: ProcessRunner = run_command_process,
    powershell_resolver: PowerShellResolver | None = None,
) -> dict[str, Any]:
    if os.name != "nt" and powershell_resolver is None:
        raise WindowsAuthenticodeAnalysisError(
            "authenticode_host_unsupported",
            "Windows Authenticode analysis requires a Windows host.",
        )

    scratch: Path | None = None
    runtime_root: Path | None = None
    runtime_root_created = False
    try:
        with open_verified_binary_evidence(
            runtime,
            case_id,
            evidence_id,
            deny_delete=True,
        ) as (record, evidence_file):
            if record.source_type != FILE_SAMPLE_SOURCE_TYPE:
                raise WindowsAuthenticodeEvidenceInvalid(
                    "authenticode_source_type_invalid",
                    "Windows Authenticode analysis only accepts file_sample Evidence.",
                )
            if record.size <= 0 or record.size > MAX_FILE_SAMPLE_BYTES:
                raise WindowsAuthenticodeEvidenceInvalid(
                    "authenticode_evidence_invalid",
                    "File-sample Evidence size is outside the Authenticode limit.",
                )
            try:
                evidence_path = runtime.abs_from_rel(record.stored_rel_path)
            except ValueError as exc:
                raise WindowsAuthenticodeEvidenceInvalid(
                    "authenticode_evidence_invalid",
                    "File-sample Evidence path is invalid.",
                ) from exc

            before_size = os.fstat(evidence_file.fileno()).st_size
            before_sha256 = _sha256_stream(evidence_file)
            if (
                before_size != record.size
                or before_sha256 != str(record.sha256).lower()
            ):
                raise WindowsAuthenticodeEvidenceInvalid(
                    "authenticode_evidence_invalid",
                    "File-sample Evidence failed pre-execution integrity verification.",
                )

            scratch, runtime_root, runtime_root_created = _create_scratch(runtime)
            script_path = scratch / "windows_authenticode_analyze.ps1"
            script_path.write_text(
                WINDOWS_AUTHENTICODE_POWERSHELL_SCRIPT,
                encoding="utf-8",
                newline="\n",
            )
            _verify_script(script_path)
            resolver = powershell_resolver or resolve_windows_powershell
            try:
                powershell_path = resolver()
            except (OSError, RuntimeError, ValueError) as exc:
                raise WindowsAuthenticodeAnalysisError(
                    "authenticode_engine_unavailable",
                    "Canonical Windows PowerShell 5.1 is unavailable.",
                ) from exc
            invocation = build_authenticode_invocation(
                powershell_path,
                script_path=script_path,
                evidence_path=evidence_path,
            )
            environment = build_authenticode_environment(
                powershell_path,
                scratch,
            )
            try:
                process_result = process_runner(
                    invocation,
                    cwd=scratch,
                    environment=environment,
                    timeout_seconds=WINDOWS_AUTHENTICODE_TIMEOUT_SECONDS,
                    cancellation=cancellation,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                raise WindowsAuthenticodeAnalysisError(
                    "authenticode_process_start_failed",
                    "The server-owned Authenticode verifier could not start.",
                ) from exc

            _verify_script(script_path)
            _raise_for_process_result(process_result)
            parsed = parse_windows_authenticode_engine_output(
                process_result.stdout
            )

            after_size = os.fstat(evidence_file.fileno()).st_size
            after_sha256 = _sha256_stream(evidence_file)
            if after_size != before_size or after_sha256 != before_sha256:
                raise WindowsAuthenticodeEvidenceInvalid(
                    "authenticode_evidence_changed",
                    "File-sample Evidence changed during Authenticode analysis.",
                    stdout_bytes=len(process_result.stdout),
                    stderr_bytes=len(process_result.stderr),
                )

            status = status_from_hresult(parsed["hresult"])
            return _project_analysis(
                parsed,
                evidence_id=evidence_id,
                evidence_size=before_size,
                evidence_sha256=before_sha256,
                status=status,
                source_tool_call_id=source_tool_call_id,
                process_result=process_result,
            )
    except ValueError as exc:
        raise WindowsAuthenticodeEvidenceInvalid(
            "authenticode_evidence_invalid",
            "File-sample Evidence failed the current-Case integrity gate.",
        ) from exc
    finally:
        if scratch is not None and runtime_root is not None:
            _remove_owned_scratch(
                scratch,
                runtime_root,
                remove_runtime_root=runtime_root_created,
            )


def parse_windows_authenticode_engine_output(value: bytes) -> dict[str, Any]:
    if not value or len(value) > WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode engine output size is invalid.",
            stdout_bytes=len(value),
        )
    try:
        text = value.decode("utf-8", errors="strict")
        payload = json.loads(text, object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode engine output is not strict UTF-8 JSON.",
            stdout_bytes=len(value),
        ) from exc
    if type(payload) is not dict or set(payload) != _ENGINE_ROOT_KEYS:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode engine root schema is invalid.",
            stdout_bytes=len(value),
        )
    if (
        payload["schema_version"] != WINDOWS_AUTHENTICODE_ENGINE_SCHEMA
        or payload["engine_name"] != "winverifytrust_embedded_offline"
    ):
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode engine identity is invalid.",
            stdout_bytes=len(value),
        )
    powershell_version = _bounded_text(
        payload["powershell_version"],
        64,
        "powershell_version",
    )
    if _POWERSHELL_VERSION_PATTERN.fullmatch(powershell_version) is None:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode PowerShell version is invalid.",
            stdout_bytes=len(value),
        )
    observed_at = _utc_timestamp(payload["observed_at"], "observed_at")
    hresult = _bounded_text(payload["hresult"], 10, "hresult")
    if _HRESULT_PATTERN.fullmatch(hresult) is None:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode HRESULT is invalid.",
            stdout_bytes=len(value),
        )
    certificate_present = payload["certificate_present"]
    if type(certificate_present) is not bool:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode certificate presence flag is invalid.",
            stdout_bytes=len(value),
        )
    certificate = payload["certificate"]
    if certificate_present:
        certificate = _strict_certificate(certificate)
    elif certificate is not None:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Absent Authenticode certificate must be null.",
            stdout_bytes=len(value),
        )
    return {
        "schema_version": WINDOWS_AUTHENTICODE_ENGINE_SCHEMA,
        "engine_name": "winverifytrust_embedded_offline",
        "powershell_version": powershell_version,
        "observed_at": observed_at,
        "hresult": hresult,
        "certificate_present": certificate_present,
        "certificate": certificate,
    }


def status_from_hresult(value: str) -> str:
    if _HRESULT_PATTERN.fullmatch(value) is None:
        raise ValueError("HRESULT must be canonical lowercase hexadecimal.")
    return _HRESULT_STATUS.get(value, "trust_error")


def resolve_windows_powershell(
    inherited: Mapping[str, str] | None = None,
) -> Path:
    source = os.environ if inherited is None else inherited
    system_root = source.get("SystemRoot") or source.get("WINDIR")
    if type(system_root) is not str or not system_root.strip():
        raise FileNotFoundError("SystemRoot is unavailable.")
    expected = (
        Path(system_root)
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    )
    resolved = expected.resolve(strict=True)
    if os.path.normcase(str(resolved)) != os.path.normcase(
        str(expected.absolute())
    ):
        raise ValueError("Windows PowerShell path uses an alias.")
    metadata = resolved.lstat()
    if (
        not stat.S_ISREG(metadata.st_mode)
        or resolved.is_symlink()
        or getattr(metadata, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError("Windows PowerShell must be a canonical regular file.")
    return resolved


def build_authenticode_invocation(
    powershell_path: Path,
    *,
    script_path: Path,
    evidence_path: Path,
) -> list[str]:
    if not powershell_path.is_absolute():
        raise ValueError("PowerShell path must be absolute.")
    if not script_path.is_absolute() or not evidence_path.is_absolute():
        raise ValueError("Authenticode paths must be absolute.")
    return [
        str(powershell_path),
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-TargetPath",
        str(evidence_path),
    ]


def build_authenticode_environment(
    powershell_path: Path,
    scratch: Path,
    inherited: Mapping[str, str] | None = None,
) -> dict[str, str]:
    source = os.environ if inherited is None else inherited
    environment = {
        key: source[key]
        for key in _SYSTEM_ENV_KEYS
        if type(source.get(key)) is str and source[key]
    }
    system32 = powershell_path.parents[2]
    temp_dir = scratch / "temp"
    environment.update(
        {
            "PATH": os.pathsep.join(
                (str(powershell_path.parent), str(system32))
            ),
            "TEMP": str(temp_dir),
            "TMP": str(temp_dir),
        }
    )
    return environment


def _raise_for_process_result(result: CommandProcessResult) -> None:
    stdout_bytes = len(result.stdout)
    stderr_bytes = len(result.stderr)
    if result.cancelled:
        raise WindowsAuthenticodeAnalysisError(
            "authenticode_cancelled",
            "Authenticode verification was cancelled.",
            stdout_bytes=stdout_bytes,
            stderr_bytes=stderr_bytes,
        )
    if result.timed_out:
        raise WindowsAuthenticodeAnalysisError(
            "authenticode_timed_out",
            "Authenticode verification timed out.",
            stdout_bytes=stdout_bytes,
            stderr_bytes=stderr_bytes,
        )
    if (
        stdout_bytes > WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES
        or stderr_bytes > WINDOWS_AUTHENTICODE_MAX_OUTPUT_BYTES
    ):
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_oversized",
            "Authenticode verifier output exceeded its bound.",
            stdout_bytes=stdout_bytes,
            stderr_bytes=stderr_bytes,
        )
    if result.return_code != 0 or result.stderr:
        raise WindowsAuthenticodeAnalysisError(
            "authenticode_process_failed",
            "Authenticode verifier returned a controlled failure.",
            stdout_bytes=stdout_bytes,
            stderr_bytes=stderr_bytes,
        )


def _project_analysis(
    parsed: dict[str, Any],
    *,
    evidence_id: str,
    evidence_size: int,
    evidence_sha256: str,
    status: str,
    source_tool_call_id: str | None,
    process_result: CommandProcessResult,
) -> dict[str, Any]:
    limitations = [
        "catalog_signatures_not_checked",
        "revocation_not_checked",
        "current_host_trust_store_and_time_apply",
        "primary_embedded_signature_only",
        "timestamp_and_nested_signatures_not_projected",
        "signature_status_is_not_a_malware_verdict",
    ]
    signature_integrity_valid: bool | None = None
    if status == "valid":
        signature_integrity_valid = True
    elif status == "hash_mismatch":
        signature_integrity_valid = False
    return {
        "schema_version": WINDOWS_AUTHENTICODE_ANALYSIS_SCHEMA,
        "requested_evidence_ids": [evidence_id],
        "consumed_evidence_ids": [evidence_id],
        "source": {
            "evidence_id": evidence_id,
            "byte_size": evidence_size,
            "sha256": evidence_sha256,
        },
        "engine": {
            "name": parsed["engine_name"],
            "powershell_version": parsed["powershell_version"],
            "script_sha256": WINDOWS_AUTHENTICODE_SCRIPT_SHA256,
            "job_object_used": process_result.job_object_used,
        },
        "observed_at": parsed["observed_at"],
        "trust": {
            "status": status,
            "hresult": parsed["hresult"],
            "signature_present": parsed["certificate_present"],
            "signature_integrity_valid": signature_integrity_valid,
            "current_host_trust_accepted": status == "valid",
        },
        "signer_certificate": parsed["certificate"],
        "coverage": {
            "source_evidence_verified_before": True,
            "source_evidence_verified_after": True,
            "embedded_signature_checked": True,
            "catalog_signature_checked": False,
            "primary_signature_only": True,
            "network_retrieval_disabled": True,
            "revocation_checked": False,
            "current_host_trust_store_used": True,
            "sample_executed": False,
            "external_lookup_performed": False,
            "source_tool_call_id": source_tool_call_id,
            "limitations": limitations,
        },
        "limitations": limitations,
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "external_lookup_performed": False,
        "network_retrieval_disabled": True,
        "revocation_checked": False,
        "catalog_signature_checked": False,
        "primary_signature_only": True,
        "raw_payload_not_returned": True,
        "host_path_not_returned": True,
    }


def _strict_certificate(value: Any) -> dict[str, Any]:
    if type(value) is not dict or set(value) != _CERTIFICATE_KEYS:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode certificate schema is invalid.",
        )
    thumbprint = _bounded_text(value["thumbprint_sha1"], 40, "thumbprint_sha1")
    certificate_sha256 = _bounded_text(
        value["certificate_sha256"],
        64,
        "certificate_sha256",
    )
    serial_number = _bounded_text(value["serial_number"], 512, "serial_number")
    signature_oid = _bounded_text(
        value["signature_algorithm_oid"],
        128,
        "signature_algorithm_oid",
    )
    public_key_oid = _bounded_text(
        value["public_key_algorithm_oid"],
        128,
        "public_key_algorithm_oid",
    )
    if (
        _SHA1_PATTERN.fullmatch(thumbprint) is None
        or _SHA256_PATTERN.fullmatch(certificate_sha256) is None
        or _HEX_PATTERN.fullmatch(serial_number) is None
        or _OID_PATTERN.fullmatch(signature_oid) is None
        or _OID_PATTERN.fullmatch(public_key_oid) is None
    ):
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode certificate identifiers are invalid.",
        )
    usages = value["enhanced_key_usages"]
    if type(usages) is not list or len(usages) > 32:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            "Authenticode enhanced key usages are invalid.",
        )
    normalized_usages: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in usages:
        if type(item) is not dict or set(item) != _EKU_KEYS:
            raise WindowsAuthenticodeOutputInvalid(
                "authenticode_output_invalid",
                "Authenticode enhanced key usage schema is invalid.",
            )
        oid = _bounded_text(item["oid"], 128, "eku_oid")
        name = _bounded_text(item["name"], 512, "eku_name", allow_empty=True)
        if _OID_PATTERN.fullmatch(oid) is None or (oid, name) in seen:
            raise WindowsAuthenticodeOutputInvalid(
                "authenticode_output_invalid",
                "Authenticode enhanced key usage is invalid.",
            )
        seen.add((oid, name))
        normalized_usages.append({"oid": oid, "name": name})
    normalized_usages.sort(key=lambda item: (item["oid"], item["name"]))
    return {
        "subject": _bounded_text(
            value["subject"],
            2048,
            "certificate_subject",
            allow_empty=True,
        ),
        "issuer": _bounded_text(
            value["issuer"],
            2048,
            "certificate_issuer",
            allow_empty=True,
        ),
        "thumbprint_sha1": thumbprint,
        "certificate_sha256": certificate_sha256,
        "serial_number": serial_number,
        "not_before_utc": _utc_timestamp(
            value["not_before_utc"],
            "not_before_utc",
        ),
        "not_after_utc": _utc_timestamp(
            value["not_after_utc"],
            "not_after_utc",
        ),
        "signature_algorithm_oid": signature_oid,
        "public_key_algorithm_oid": public_key_oid,
        "enhanced_key_usages": normalized_usages,
    }


def _bounded_text(
    value: Any,
    limit: int,
    field: str,
    *,
    allow_empty: bool = False,
) -> str:
    if type(value) is not str or len(value) > limit:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            f"Authenticode {field} is invalid.",
        )
    if not allow_empty and not value:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            f"Authenticode {field} is empty.",
        )
    if any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            f"Authenticode {field} contains unsupported characters.",
        )
    return value


def _utc_timestamp(value: Any, field: str) -> str:
    text = _bounded_text(value, 64, field)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            f"Authenticode {field} is invalid.",
        ) from exc
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise WindowsAuthenticodeOutputInvalid(
            "authenticode_output_invalid",
            f"Authenticode {field} must be UTC.",
        )
    return parsed.astimezone(timezone.utc).isoformat()


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def _sha256_stream(stream) -> str:
    digest = sha256()
    stream.seek(0)
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest()


def _create_scratch(runtime: RuntimePaths) -> tuple[Path, Path, bool]:
    runtime_root = runtime.traceusb_home / "_rt"
    runtime_root_created = False
    scratch: Path | None = None
    try:
        home = runtime.traceusb_home.resolve(strict=True)
        _assert_directory_no_reparse(home)
        runtime_root = home / "_rt"
        if runtime_root.exists():
            _assert_directory_no_reparse(runtime_root)
        else:
            try:
                runtime_root.mkdir()
            except FileExistsError:
                _assert_directory_no_reparse(runtime_root)
            else:
                runtime_root_created = True
        _assert_directory_no_reparse(runtime_root)
        scratch = Path(
            tempfile.mkdtemp(
                prefix="authenticode-",
                dir=runtime_root,
            )
        )
        (scratch / "temp").mkdir()
        _assert_directory_no_reparse(scratch)
        _assert_directory_no_reparse(scratch / "temp")
        return scratch, runtime_root, runtime_root_created
    except (OSError, ValueError) as exc:
        if scratch is not None:
            _remove_owned_scratch(
                scratch,
                runtime_root,
                remove_runtime_root=runtime_root_created,
            )
        elif runtime_root_created:
            with contextlib.suppress(OSError):
                runtime_root.rmdir()
        raise WindowsAuthenticodeAnalysisError(
            "authenticode_scratch_failed",
            "Authenticode scratch workspace could not be created.",
        ) from exc


def _assert_directory_no_reparse(path: Path) -> None:
    value = path.lstat()
    if (
        not stat.S_ISDIR(value.st_mode)
        or path.is_symlink()
        or getattr(value, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError("Authenticode scratch path must be a canonical directory.")


def _verify_script(path: Path) -> None:
    value = path.lstat()
    if (
        not stat.S_ISREG(value.st_mode)
        or path.is_symlink()
        or getattr(value, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE
        or sha256(path.read_bytes()).hexdigest()
        != WINDOWS_AUTHENTICODE_SCRIPT_SHA256
    ):
        raise WindowsAuthenticodeAnalysisError(
            "authenticode_script_invalid",
            "Server-owned Authenticode script failed its integrity check.",
        )


def _remove_owned_scratch(
    scratch: Path,
    runtime_root: Path,
    *,
    remove_runtime_root: bool,
) -> None:
    if (
        scratch.parent != runtime_root
        or not scratch.name.startswith("authenticode-")
    ):
        return
    with contextlib.suppress(OSError, ValueError):
        if scratch.exists():
            _assert_directory_no_reparse(scratch)
            shutil.rmtree(scratch)
    if remove_runtime_root:
        with contextlib.suppress(OSError):
            runtime_root.rmdir()


__all__ = [
    "WindowsAuthenticodeAnalysisError",
    "WindowsAuthenticodeEvidenceInvalid",
    "WindowsAuthenticodeOutputInvalid",
    "analyze_windows_authenticode_scoped",
    "build_authenticode_environment",
    "build_authenticode_invocation",
    "parse_windows_authenticode_engine_output",
    "resolve_windows_powershell",
    "status_from_hresult",
]
