from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import re
import shutil
import stat
import unicodedata

from app.core.io_paths import io_path
from app.core.paths import RuntimePaths
from app.db.init_db import init_db
from app.db.models import CaseRecord, utc_now
from app.db.session import create_session
from app.services.audit import append_audit_event


@dataclass(frozen=True)
class CaseWorkspace:
    case_id: str
    name: str
    customer_name: str
    case_dir_abs: Path
    case_dir_rel: str


STANDARD_CASE_DIRS = (
    Path("evidence/raw"),
    Path("evidence/commands"),
    Path("imports"),
    Path("reports"),
    Path("exports/audit"),
    Path("tasks"),
    Path("graph"),
    Path("ai_notes"),
)


CASE_ID_PATTERN = re.compile(r"^CASE-(\d{8})(?:-[A-Za-z0-9_-]+)?$")
CASE_ID_MAX_LENGTH = 96
CASE_NAME_MAX_LENGTH = 160
CUSTOMER_NAME_MAX_LENGTH = 160


class CaseAlreadyExistsError(FileExistsError):
    """Raised when an operator create-only request targets any existing path."""


class CaseCreationCleanupError(RuntimeError):
    """Raised when a failed create-only request cannot safely remove its workspace."""


def validate_case_id(case_id: str) -> str:
    match = CASE_ID_PATTERN.fullmatch(case_id)
    if not match:
        raise ValueError("case_id must match CASE-YYYYMMDD or CASE-YYYYMMDD-<suffix>.")

    datetime.strptime(match.group(1), "%Y%m%d")
    return match.group(1)


def normalize_case_create_fields(
    case_id: str,
    name: str,
    customer_name: str,
) -> tuple[str, str, str]:
    normalized_case_id = _normalize_single_line(
        case_id,
        field_name="case_id",
        minimum=1,
        maximum=CASE_ID_MAX_LENGTH,
    )
    validate_case_id(normalized_case_id)
    normalized_name = _normalize_single_line(
        name,
        field_name="name",
        minimum=1,
        maximum=CASE_NAME_MAX_LENGTH,
    )
    normalized_customer_name = _normalize_single_line(
        customer_name,
        field_name="customer_name",
        minimum=0,
        maximum=CUSTOMER_NAME_MAX_LENGTH,
    )
    return normalized_case_id, normalized_name, normalized_customer_name


def safe_case_dir(runtime: RuntimePaths, case_id: str) -> Path:
    validate_case_id(case_id)
    requested_case_dir = runtime.case_dir(case_id)
    requested_case_dir_abs = Path(os.path.abspath(requested_case_dir))
    try:
        case_dir = requested_case_dir.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError("case_dir could not be resolved safely.") from exc
    try:
        case_dir.relative_to(runtime.traceusb_home)
    except ValueError as exc:
        raise ValueError("case_dir must stay under TRACEUSB_HOME.") from exc
    if case_dir != requested_case_dir_abs:
        raise ValueError(
            "case_dir must not use a symlink, junction, or reparse alias."
        )
    return case_dir


def safe_case_managed_path(
    runtime: RuntimePaths,
    case_id: str,
    relative_path: str | Path,
) -> Path:
    """Resolve one TraceUSB-managed Case child without following aliases.

    Evidence, runtime checkpoints and other system-owned outputs must stay below
    the canonical Case directory.  Checking only the Case root is insufficient:
    an existing descendant junction could otherwise redirect a write into a
    different Case.  Non-existing descendants are allowed so callers can create
    their deterministic directory tree after this check.
    """

    case_dir = safe_case_dir(runtime, case_id)
    relative = Path(relative_path)
    if (
        relative.is_absolute()
        or not relative.parts
        or any(part in {".", ".."} for part in relative.parts)
    ):
        raise ValueError("Managed Case path must be a non-empty relative path.")

    requested = Path(os.path.abspath(case_dir / relative))
    try:
        requested.relative_to(case_dir)
    except ValueError as exc:
        raise ValueError("Managed Case path must stay under the canonical Case.") from exc
    try:
        resolved = requested.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError("Managed Case path could not be resolved safely.") from exc
    try:
        resolved.relative_to(case_dir)
    except ValueError as exc:
        raise ValueError(
            "Managed Case path must not use an alias outside the canonical Case."
        ) from exc
    if resolved != requested:
        raise ValueError(
            "Managed Case path must not use a symlink, junction, or reparse alias."
        )
    return requested


def create_case_workspace(
    runtime: RuntimePaths,
    case_id: str,
    name: str,
    customer_name: str,
) -> CaseWorkspace:
    case_dir = safe_case_dir(runtime, case_id)
    io_path(case_dir).mkdir(parents=True, exist_ok=True)
    for rel_dir in STANDARD_CASE_DIRS:
        managed_dir = safe_case_managed_path(runtime, case_id, rel_dir)
        io_path(managed_dir).mkdir(parents=True, exist_ok=True)
        safe_case_managed_path(runtime, case_id, rel_dir)

    workspace = CaseWorkspace(
        case_id=case_id,
        name=name,
        customer_name=customer_name,
        case_dir_abs=case_dir,
        case_dir_rel=runtime.rel_to_home(case_dir).as_posix(),
    )
    db_path = case_dir / "case.db"
    init_db(db_path)
    with create_session(db_path) as session:
        existing = session.get(CaseRecord, case_id)
        now = utc_now()
        if existing is None:
            session.add(
                CaseRecord(
                    case_id=case_id,
                    name=name,
                    customer_name=customer_name,
                    status="active",
                    case_dir_abs=str(case_dir),
                    case_dir_rel=workspace.case_dir_rel,
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            existing.name = name
            existing.customer_name = customer_name
            existing.status = "active"
            existing.case_dir_abs = str(case_dir)
            existing.case_dir_rel = workspace.case_dir_rel
            existing.updated_at = now
            session.add(existing)
        session.commit()

    append_audit_event(
        case_dir,
        "case.created",
        {
            "case_id": case_id,
            "name": name,
            "customer_name": customer_name,
            "case_dir_abs": str(case_dir),
            "case_dir_rel": workspace.case_dir_rel,
            "status": "active",
        },
    )
    return workspace


def create_case_workspace_strict(
    runtime: RuntimePaths,
    case_id: str,
    name: str,
    customer_name: str,
) -> CaseWorkspace:
    """Create one operator-requested Case without updating or reusing an existing path.

    The internal ``create_case_workspace`` helper intentionally remains idempotent for
    fixtures, restore paths, and deterministic internal workflows.  The HTTP-facing
    create path reserves the canonical Case root with an exclusive mkdir, then removes
    only that newly owned root if initialization or the initial Audit fails.
    """

    case_id, name, customer_name = normalize_case_create_fields(
        case_id,
        name,
        customer_name,
    )
    case_dir = safe_case_dir(runtime, case_id)
    try:
        io_path(case_dir).mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise CaseAlreadyExistsError("Case already exists.") from exc
    except OSError:
        # Do not expose host paths or filesystem error strings through the API.
        raise RuntimeError("Case workspace could not be created.") from None

    try:
        return create_case_workspace(
            runtime=runtime,
            case_id=case_id,
            name=name,
            customer_name=customer_name,
        )
    except Exception:
        try:
            _remove_owned_case_directory(runtime, case_id, case_dir)
        except Exception as cleanup_exc:
            raise CaseCreationCleanupError(
                "Case creation failed and cleanup could not be completed safely."
            ) from cleanup_exc
        raise


def _normalize_single_line(
    value: object,
    *,
    field_name: str,
    minimum: int,
    maximum: int,
) -> str:
    if type(value) is not str:
        raise ValueError(f"{field_name} must be a string.")
    normalized = unicodedata.normalize("NFC", value).strip()
    if not minimum <= len(normalized) <= maximum:
        if minimum == 0:
            raise ValueError(f"{field_name} must not exceed {maximum} characters.")
        raise ValueError(
            f"{field_name} must contain {minimum}-{maximum} characters."
        )
    if any(_is_forbidden_text_character(character) for character in normalized):
        raise ValueError(f"{field_name} contains a forbidden control character.")
    return normalized


def _is_forbidden_text_character(character: str) -> bool:
    return unicodedata.category(character) in {"Cc", "Cf", "Cs"}


def _remove_owned_case_directory(
    runtime: RuntimePaths,
    case_id: str,
    case_dir: Path,
) -> None:
    expected = safe_case_dir(runtime, case_id)
    cases_root = runtime.cases_root.resolve()
    if (
        expected != case_dir
        or expected.parent != cases_root
        or expected.name != case_id
        or not io_path(expected).is_dir()
    ):
        raise CaseCreationCleanupError(
            "Refusing to clean a Case directory outside the owned workspace."
        )
    if _tree_contains_reparse_or_symlink(expected):
        raise CaseCreationCleanupError(
            "Refusing to clean a Case directory that contains an alias."
        )
    shutil.rmtree(io_path(expected))


def _tree_contains_reparse_or_symlink(root: Path) -> bool:
    pending = [root]
    while pending:
        current = pending.pop()
        with os.scandir(io_path(current)) as entries:
            for entry in entries:
                try:
                    attributes = entry.stat(follow_symlinks=False).st_file_attributes
                except AttributeError:
                    attributes = 0
                if entry.is_symlink() or attributes & getattr(
                    stat,
                    "FILE_ATTRIBUTE_REPARSE_POINT",
                    0,
                ):
                    return True
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
    return False
