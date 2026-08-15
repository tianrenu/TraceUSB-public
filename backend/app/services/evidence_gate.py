from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from typing import BinaryIO, Iterator

from sqlmodel import Session, select

from app.application.ports import EvidenceGatePort
from app.core.paths import RuntimePaths
from app.db.models import CommandRecord, EvidenceRecord
from app.db.session import create_sqlite_engine
from app.domain.investigation_runs import (
    Claim,
    ClaimClassification,
    EvidenceGateStatus,
    GateResult,
    ToolOutcome,
)
from app.services.cases import safe_case_dir, safe_case_managed_path


class EvidenceGate(EvidenceGatePort):
    MAX_RESULT_REFS = 100
    MAX_COMMAND_EVIDENCE_BYTES = 1_000_000
    MAX_CROSS_CASE_DATABASES = 200

    def __init__(self, runtime: RuntimePaths):
        self.runtime = runtime

    def evaluate(self, case_id: str, tool_call_id: str, outcome: ToolOutcome) -> GateResult:
        case_dir = safe_case_dir(self.runtime, case_id)
        db_path = case_dir / "case.db"
        if not db_path.is_file():
            raise ValueError("Case database was not found.")
        confirmed_present = any(
            claim.classification is ClaimClassification.CONFIRMED for claim in outcome.claims
        )
        warnings: set[str] = set()
        rejected = False
        downgraded = False
        passed_refs: set[str] = set()
        ref_cache: dict[str, str] = {}
        evaluated_claims: list[Claim] = []
        engine = create_sqlite_engine(db_path)
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("BEGIN")
                try:
                    for claim in outcome.claims:
                        if (
                            claim.classification is ClaimClassification.CONFIRMED
                            and claim.source_tool_call_id != tool_call_id
                        ):
                            warnings.add("evidence_gate.source_tool_call_mismatch")
                            rejected = True
                            evaluated_claims.append(
                                claim.model_copy(
                                    update={"classification": ClaimClassification.HYPOTHESIS}
                                )
                                if claim.classification is ClaimClassification.CONFIRMED
                                else claim
                            )
                            continue
                        if claim.classification is not ClaimClassification.CONFIRMED:
                            evaluated_claims.append(claim)
                            continue
                        disposition = self._evaluate_confirmed_claim(
                            session,
                            case_id,
                            case_dir,
                            claim,
                            warnings,
                            passed_refs,
                            ref_cache,
                        )
                        if disposition == "rejected":
                            rejected = True
                            evaluated_claims.append(
                                claim.model_copy(
                                    update={"classification": ClaimClassification.HYPOTHESIS}
                                )
                            )
                        elif disposition == "downgraded":
                            downgraded = True
                            evaluated_claims.append(
                                claim.model_copy(
                                    update={"classification": ClaimClassification.HYPOTHESIS}
                                )
                            )
                        else:
                            evaluated_claims.append(claim)
                    for evidence_id in sorted(set(outcome.evidence_refs)):
                        disposition = self._evaluate_ref(
                            session,
                            case_id,
                            case_dir,
                            evidence_id,
                            warnings,
                            ref_cache,
                        )
                        if disposition == "rejected":
                            rejected = True
                        elif disposition == "downgraded":
                            downgraded = True
                        else:
                            passed_refs.add(evidence_id)
                finally:
                    session.rollback()
        finally:
            engine.dispose()

        refs = sorted(passed_refs)
        if len(refs) > self.MAX_RESULT_REFS:
            refs = refs[: self.MAX_RESULT_REFS]
            warnings.add("evidence_gate.refs_truncated")
        status = (
            EvidenceGateStatus.NOT_APPLICABLE
            if not confirmed_present
            else EvidenceGateStatus.REJECTED
            if rejected
            else EvidenceGateStatus.DOWNGRADED
            if downgraded
            else EvidenceGateStatus.PASSED
        )
        evaluated_outcome = outcome.model_copy(
            update={"claims": evaluated_claims, "evidence_refs": refs}
        )
        return GateResult(
            status=status,
            outcome=evaluated_outcome,
            warnings=sorted(warnings)[:100],
            evidence_refs=refs,
        )

    def _evaluate_confirmed_claim(
        self,
        session: Session,
        case_id: str,
        case_dir: Path,
        claim: Claim,
        warnings: set[str],
        passed_refs: set[str],
        ref_cache: dict[str, str],
    ) -> str:
        if not claim.evidence_ids:
            warnings.add("evidence_gate.evidence_not_found")
            return "rejected"
        disposition = "passed"
        for evidence_id in sorted(set(claim.evidence_ids)):
            evidence_disposition = self._evaluate_ref(
                session,
                case_id,
                case_dir,
                evidence_id,
                warnings,
                ref_cache,
            )
            if evidence_disposition == "rejected":
                return "rejected"
            if evidence_disposition == "downgraded":
                disposition = "downgraded"
            else:
                passed_refs.add(evidence_id)
        return disposition

    def _evaluate_ref(
        self,
        session: Session,
        case_id: str,
        case_dir: Path,
        evidence_id: str,
        warnings: set[str],
        ref_cache: dict[str, str],
    ) -> str:
        cached = ref_cache.get(evidence_id)
        if cached is not None:
            return cached
        evidence = session.exec(
            select(EvidenceRecord).where(
                EvidenceRecord.case_id == case_id,
                EvidenceRecord.evidence_id == evidence_id,
            )
        ).first()
        if evidence is None:
            warning = (
                "evidence_gate.cross_case_evidence"
                if self._exists_in_other_case(case_id, evidence_id)
                else "evidence_gate.evidence_not_found"
            )
            warnings.add(warning)
            ref_cache[evidence_id] = "rejected"
            return "rejected"
        disposition = self._validate_evidence(session, evidence, case_dir, warnings)
        ref_cache[evidence_id] = disposition
        return disposition

    def _validate_evidence(
        self,
        session: Session,
        evidence: EvidenceRecord,
        case_dir: Path,
        warnings: set[str],
    ) -> str:
        if (
            not str(evidence.source_type or "").strip()
            or re.fullmatch(r"[0-9a-fA-F]{64}", str(evidence.sha256 or "")) is None
            or type(evidence.size) is not int
            or evidence.size < 0
        ):
            warnings.add("evidence_gate.metadata_incomplete")
            return "downgraded"
        try:
            resolved = self._resolve_case_managed_file(
                evidence.stored_rel_path,
                case_dir,
            )
        except (OSError, ValueError):
            warnings.add("evidence_gate.path_unrecoverable")
            return "downgraded"
        try:
            with _open_verified_case_file(resolved, case_dir) as evidence_file:
                if os.fstat(evidence_file.fileno()).st_size != evidence.size:
                    warnings.add("evidence_gate.size_mismatch")
                    return "downgraded"
                if evidence.source_type == "command_output":
                    evidence_bytes = evidence_file.read(
                        self.MAX_COMMAND_EVIDENCE_BYTES + 1
                    )
                    return self._validate_command_output(
                        session,
                        evidence,
                        evidence_bytes,
                        case_dir,
                        warnings,
                    )
                if _sha256_stream(evidence_file).lower() != evidence.sha256.lower():
                    warnings.add("evidence_gate.sha256_mismatch")
                    return "downgraded"
        except FileNotFoundError:
            warnings.add("evidence_gate.file_missing")
            return "downgraded"
        except (OSError, ValueError):
            warnings.add("evidence_gate.path_unrecoverable")
            return "downgraded"
        return "passed"


    def _validate_command_output(
        self,
        session: Session,
        evidence: EvidenceRecord,
        evidence_bytes: bytes,
        case_dir: Path,
        warnings: set[str],
    ) -> str:
        if evidence.size > self.MAX_COMMAND_EVIDENCE_BYTES:
            warnings.add("evidence_gate.command_integrity_invalid")
            return "downgraded"
        try:
            if len(evidence_bytes) > self.MAX_COMMAND_EVIDENCE_BYTES:
                raise ValueError("Command Evidence exceeds the bounded size.")
            payload = json.loads(evidence_bytes.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Command Evidence must be a JSON object.")
            if not evidence.related_command_id:
                warnings.add("evidence_gate.command_identity_mismatch")
                return "downgraded"
            command = session.exec(
                select(CommandRecord).where(
                    CommandRecord.case_id == evidence.case_id,
                    CommandRecord.command_id == evidence.related_command_id,
                )
            ).first()
            if command is None:
                warnings.add("evidence_gate.command_identity_mismatch")
                return "downgraded"
            identity_matches = (
                payload.get("case_id") == evidence.case_id
                and payload.get("evidence_id") == evidence.evidence_id
                and payload.get("evidence_rel_path") == evidence.stored_rel_path
                and payload.get("command_id") == evidence.related_command_id
                and command.command_id == evidence.related_command_id
                and command.case_id == evidence.case_id
                and command.evidence_id == evidence.evidence_id
                and command.evidence_rel_path == evidence.stored_rel_path
                and command.output_sha256 == evidence.sha256
            )
            if not identity_matches:
                warnings.add("evidence_gate.command_identity_mismatch")
                return "downgraded"
            recorded_sha = str(payload.pop("output_sha256", ""))
            if (
                recorded_sha.lower() != evidence.sha256.lower()
                or command.output_sha256.lower() != recorded_sha.lower()
            ):
                warnings.add("evidence_gate.sha256_mismatch")
                return "downgraded"
            stdout_path = self._resolve_case_managed_file(
                payload.get("stdout_rel_path"),
                case_dir,
            )
            stderr_path = self._resolve_case_managed_file(
                payload.get("stderr_rel_path"),
                case_dir,
            )
            canonical = json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            with (
                _open_verified_case_file(stdout_path, case_dir) as stdout_file,
                _open_verified_case_file(stderr_path, case_dir) as stderr_file,
            ):
                actual_sha = _composite_output_sha256(
                    stdout_file,
                    stderr_file,
                    canonical,
                )
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
            warnings.add("evidence_gate.command_integrity_invalid")
            return "downgraded"
        if actual_sha.lower() != evidence.sha256.lower():
            warnings.add("evidence_gate.sha256_mismatch")
            return "downgraded"
        return "passed"

    def _resolve_case_managed_file(self, rel_path: str, case_dir: Path) -> Path:
        if not isinstance(rel_path, str) or not rel_path:
            raise ValueError("Managed artifact relative path is missing.")
        relative_to_home = Path(rel_path)
        case_prefix = Path("cases") / case_dir.name
        relative_to_case = relative_to_home.relative_to(case_prefix)
        return safe_case_managed_path(
            self.runtime,
            case_dir.name,
            relative_to_case,
        )

    def _exists_in_other_case(self, case_id: str, evidence_id: str) -> bool:
        try:
            home = self.runtime.traceusb_home.resolve(strict=True)
            cases_root = self.runtime.cases_root.resolve(strict=True)
            candidates = sorted(self.runtime.cases_root.glob("*/case.db"))[
                : self.MAX_CROSS_CASE_DATABASES
            ]
        except OSError:
            return False
        for candidate in candidates:
            try:
                resolved = candidate.resolve(strict=True)
                resolved.relative_to(cases_root)
                resolved.relative_to(home)
                if resolved.parent.name == case_id:
                    continue
                uri = f"file:{resolved.as_posix()}?mode=ro"
                with closing(sqlite3.connect(uri, uri=True, timeout=0.2)) as connection:
                    connection.execute("PRAGMA query_only = ON")
                    row = connection.execute(
                        "SELECT 1 FROM evidence WHERE evidence_id = ? LIMIT 1",
                        (evidence_id,),
                    ).fetchone()
                if row is not None:
                    return True
            except (OSError, ValueError, sqlite3.Error):
                continue
        return False

@contextmanager
def open_verified_text_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
) -> Iterator[tuple[EvidenceRecord, BinaryIO]]:
    """Open one immutable current-Case text Evidence under the existing file guard.

    The file descriptor remains open across full-file integrity verification and
    excerpt reads so a path replacement cannot create a TOCTOU gap. Composite
    Command Evidence is deliberately excluded because its recorded digest is not
    the JSON container file digest.
    """

    with open_verified_binary_evidence(
        runtime,
        case_id,
        evidence_id,
    ) as (evidence, evidence_file):
        yield evidence, evidence_file


@contextmanager
def open_verified_binary_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    *,
    deny_delete: bool = False,
) -> Iterator[tuple[EvidenceRecord, BinaryIO]]:
    """Open one immutable current-Case raw Evidence using one verified handle.

    The context verifies Case membership, canonical path, regular-file identity,
    recorded size and full SHA256 before yielding the same seekable binary handle.
    Composite Command Evidence is excluded because its digest covers stdout,
    stderr and canonical command metadata rather than the JSON container alone.
    """

    case_dir = safe_case_dir(runtime, case_id)
    db_path = case_dir / "case.db"
    if not db_path.is_file():
        raise ValueError("Case database was not found.")
    engine = create_sqlite_engine(db_path)
    try:
        with Session(engine) as session:
            session.connection().exec_driver_sql("BEGIN")
            try:
                evidence = session.exec(
                    select(EvidenceRecord).where(
                        EvidenceRecord.case_id == case_id,
                        EvidenceRecord.evidence_id == evidence_id,
                    )
                ).first()
                if evidence is None:
                    raise ValueError("Evidence was not found in the current Case.")
                if evidence.source_type == "command_output":
                    raise ValueError(
                        "Composite Command Evidence is not a raw binary source."
                    )
                if (
                    not str(evidence.source_type or "").strip()
                    or re.fullmatch(r"[0-9a-fA-F]{64}", str(evidence.sha256 or ""))
                    is None
                    or type(evidence.size) is not int
                    or evidence.size < 0
                ):
                    raise ValueError("Evidence metadata is incomplete.")
                resolved = EvidenceGate(runtime)._resolve_case_managed_file(
                    evidence.stored_rel_path,
                    case_dir,
                )
                with _open_verified_case_file(
                    resolved,
                    case_dir,
                    deny_delete=deny_delete,
                ) as evidence_file:
                    if os.fstat(evidence_file.fileno()).st_size != evidence.size:
                        raise ValueError("Evidence size does not match its record.")
                    if _sha256_stream(evidence_file).lower() != evidence.sha256.lower():
                        raise ValueError("Evidence SHA256 does not match its record.")
                    evidence_file.seek(0)
                    yield evidence, evidence_file
            finally:
                session.rollback()
    finally:
        engine.dispose()


def _sha256_stream(stream: BinaryIO) -> str:
    digest = sha256()
    stream.seek(0)
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _composite_output_sha256(
    stdout_stream: BinaryIO,
    stderr_stream: BinaryIO,
    canonical: bytes,
) -> str:
    digest = sha256()
    for stream in (stdout_stream, stderr_stream):
        stream.seek(0)
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    digest.update(canonical)
    return digest.hexdigest()


@contextmanager
def _open_verified_case_file(
    path: Path,
    case_dir: Path,
    *,
    mode: str = "rb",
    deny_delete: bool = False,
) -> Iterator[BinaryIO]:
    """Open one private Case file and verify the exact opened object.

    Resolving a path before ``open()`` is insufficient because a writable Case
    tree can be changed to a junction, reparse point or symlink between those
    operations.  This helper opens once, resolves the final path from that same
    OS handle, and only then allows callers to read or hash the stream.
    """

    requested = Path(os.path.abspath(path))
    canonical_case_dir = Path(os.path.abspath(case_dir))
    try:
        requested.relative_to(canonical_case_dir)
    except ValueError as exc:
        raise ValueError("Opened Evidence path must stay inside its Case.") from exc

    if mode not in {"rb", "r+b"}:
        raise ValueError("Verified Case files require a bounded binary mode.")
    if deny_delete and mode != "rb":
        raise ValueError("Delete-denying verification is read-only.")

    stream_context = (
        _windows_open_without_delete_sharing(requested)
        if deny_delete and os.name == "nt"
        else requested.open(mode)
    )
    with stream_context as stream:
        opened_stat = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened_stat.st_mode) or opened_stat.st_nlink != 1:
            raise ValueError("Opened Evidence must be a private regular file.")

        final_path = _final_path_from_open_file(stream)
        try:
            final_path.relative_to(canonical_case_dir)
        except ValueError as exc:
            raise ValueError(
                "Opened Evidence resolved outside its canonical Case."
            ) from exc
        if not _paths_equal(final_path, requested):
            raise ValueError(
                "Opened Evidence must not use a symlink, junction, or reparse alias."
            )
        stream.seek(0)
        yield stream


def _windows_open_without_delete_sharing(path: Path) -> BinaryIO:
    import ctypes
    from ctypes import wintypes
    import msvcrt

    generic_read = 0x80000000
    file_share_read = 0x00000001
    file_share_write = 0x00000002
    open_existing = 3
    file_attribute_normal = 0x00000080
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    handle = create_file(
        str(path),
        generic_read,
        file_share_read | file_share_write,
        None,
        open_existing,
        file_attribute_normal,
        None,
    )
    invalid_handle = ctypes.c_void_p(-1).value
    if handle in {None, invalid_handle}:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(
            int(handle),
            os.O_RDONLY | getattr(os, "O_BINARY", 0),
        )
    except Exception:
        kernel32.CloseHandle(wintypes.HANDLE(handle))
        raise
    return os.fdopen(descriptor, "rb")


def _final_path_from_open_file(stream: BinaryIO) -> Path:
    if os.name == "nt":
        return _windows_final_path_from_open_file(stream)

    descriptor_path = Path("/proc/self/fd") / str(stream.fileno())
    if not descriptor_path.exists():
        raise OSError(
            "This platform cannot verify the final path of an opened Evidence file."
        )
    return Path(os.path.abspath(os.readlink(descriptor_path)))


def _windows_final_path_from_open_file(stream: BinaryIO) -> Path:
    import ctypes
    from ctypes import wintypes
    import msvcrt

    handle_value = msvcrt.get_osfhandle(stream.fileno())
    if handle_value == -1:
        raise OSError("Evidence file descriptor has no valid Windows handle.")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_final_path = kernel32.GetFinalPathNameByHandleW
    get_final_path.argtypes = (
        wintypes.HANDLE,
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
    )
    get_final_path.restype = wintypes.DWORD

    capacity = 32_768
    while True:
        buffer = ctypes.create_unicode_buffer(capacity)
        length = get_final_path(
            wintypes.HANDLE(handle_value),
            buffer,
            capacity,
            0,
        )
        if length == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        if length < capacity:
            return _normalize_windows_final_path(buffer.value)
        capacity = length + 1
        if capacity > 1_048_576:
            raise OSError("Opened Evidence final path exceeds the safe bound.")


def _normalize_windows_final_path(value: str) -> Path:
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    return Path(os.path.abspath(value))


def _paths_equal(left: Path, right: Path) -> bool:
    return os.path.normcase(os.path.normpath(str(left))) == os.path.normcase(
        os.path.normpath(str(right))
    )

__all__ = [
    "EvidenceGate",
    "open_verified_binary_evidence",
    "open_verified_text_evidence",
]
