from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import re
from typing import Any

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord, StagedAttachmentRecord
from app.services.case_read import case_read_only_session


RUNTIME_TURN_MATERIALS_SCHEMA_VERSION = "traceusb.runtime_turn_materials.v1"
MAX_RUNTIME_TURN_MATERIALS = 8
_MATERIAL_KINDS = frozenset({"attachment", "evidence"})
_ATTACHMENT_ID_PATTERN = re.compile(r"^ATT-[0-9A-F]{32}$")
_EVIDENCE_ID_PATTERN = re.compile(r"^EV-[A-Za-z0-9_-]{1,128}$")
_SELECTABLE_ATTACHMENT_STATUSES = frozenset({"staged", "importing", "imported"})
_REQUEST_KEYS = frozenset({"kind", "id"})
_BOOTSTRAP_METADATA_KEYS = frozenset(
    {
        "turn_materials_count",
        "turn_material_refs",
        "turn_materials_sha256",
    }
)


@dataclass(frozen=True, slots=True)
class RuntimeTurnMaterialRef:
    kind: str
    id: str

    def as_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "id": self.id}


@dataclass(frozen=True, slots=True)
class RuntimeTurnMaterialContext:
    refs: tuple[RuntimeTurnMaterialRef, ...]
    sha256: str
    schema_version: str = RUNTIME_TURN_MATERIALS_SCHEMA_VERSION

    @property
    def count(self) -> int:
        return len(self.refs)

    def bootstrap_refs(self) -> dict[str, Any]:
        if not self.refs:
            return {}
        return {
            "turn_materials_schema_version": self.schema_version,
            "turn_materials_count": self.count,
            "turn_material_refs": [item.as_dict() for item in self.refs],
            "turn_materials_sha256": self.sha256,
        }


def resolve_runtime_turn_material_context(
    runtime: RuntimePaths,
    *,
    case_id: str,
    requested_materials: Any,
) -> RuntimeTurnMaterialContext:
    refs = _validate_requested_materials(requested_materials)
    if refs:
        with case_read_only_session(runtime, case_id) as session:
            for ref in refs:
                if ref.kind == "attachment":
                    record = session.get(StagedAttachmentRecord, ref.id)
                    if (
                        record is None
                        or record.case_id != case_id
                        or record.status not in _SELECTABLE_ATTACHMENT_STATUSES
                    ):
                        raise ValueError(
                            "material_refs attachment is not valid current-Case authority."
                        )
                else:
                    record = session.get(EvidenceRecord, ref.id)
                    if record is None or record.case_id != case_id:
                        raise ValueError(
                            "material_refs evidence is not valid current-Case authority."
                        )
    return RuntimeTurnMaterialContext(refs=refs, sha256=_material_refs_sha256(refs))


def runtime_turn_material_metadata(
    bootstrap_refs: dict[str, Any],
) -> dict[str, Any] | None:
    schema_version = bootstrap_refs.get("turn_materials_schema_version")
    if schema_version is None and not any(
        key in bootstrap_refs for key in _BOOTSTRAP_METADATA_KEYS
    ):
        return None
    count = bootstrap_refs.get("turn_materials_count")
    raw_refs = bootstrap_refs.get("turn_material_refs")
    digest = bootstrap_refs.get("turn_materials_sha256")
    if (
        schema_version != RUNTIME_TURN_MATERIALS_SCHEMA_VERSION
        or type(count) is not int
        or not 1 <= count <= MAX_RUNTIME_TURN_MATERIALS
        or type(raw_refs) is not list
        or len(raw_refs) != count
        or type(digest) is not str
        or re.fullmatch(r"[0-9a-f]{64}", digest) is None
    ):
        raise ValueError("Durable current-turn material metadata is invalid.")
    refs = _validate_requested_materials(raw_refs)
    if len(refs) != count or not hmac.compare_digest(
        digest,
        _material_refs_sha256(refs),
    ):
        raise ValueError("Durable current-turn material metadata is invalid.")
    return {
        "schema_version": schema_version,
        "count": count,
        "refs": [item.as_dict() for item in refs],
        "sha256": digest,
        "advisory": True,
        "confirmed_fact": False,
    }


def render_runtime_turn_material_input(
    user_message: str,
    *,
    bootstrap_refs: dict[str, Any],
) -> str:
    if type(user_message) is not str or not user_message:
        raise ValueError("user_message must be a non-empty string.")
    metadata = runtime_turn_material_metadata(bootstrap_refs)
    if metadata is None:
        return user_message
    payload = json.dumps(
        {
            **metadata,
            "authority": "server_resolved_current_case_material_refs",
            "semantic_boundary": (
                "current-turn focal context only; not raw file content, Evidence, "
                "confirmed fact, or an exclusive authorization boundary; resolve and "
                "validate every ref through current TraceUSB Tools and Evidence Gate"
            ),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return (
        "[TraceUSB current turn material refs v1]\n"
        f"{payload}\n"
        "[/TraceUSB current turn material refs v1]\n\n"
        f"{user_message}"
    )


def _validate_requested_materials(value: Any) -> tuple[RuntimeTurnMaterialRef, ...]:
    if value is None:
        return ()
    if type(value) is not list or len(value) > MAX_RUNTIME_TURN_MATERIALS:
        raise ValueError("material_refs must be a list with at most 8 references.")
    refs: list[RuntimeTurnMaterialRef] = []
    seen: set[tuple[str, str]] = set()
    for item in value:
        if type(item) is not dict or set(item) != _REQUEST_KEYS:
            raise ValueError("material_refs items must contain only kind and id.")
        kind = item.get("kind")
        ref_id = item.get("id")
        if type(kind) is not str or kind not in _MATERIAL_KINDS:
            raise ValueError("material_refs contains an invalid kind.")
        if type(ref_id) is not str or not _valid_ref_id(kind, ref_id):
            raise ValueError("material_refs contains an invalid id.")
        identity = (kind, ref_id)
        if identity in seen:
            raise ValueError("material_refs values must be unique.")
        seen.add(identity)
        refs.append(RuntimeTurnMaterialRef(kind=kind, id=ref_id))
    return tuple(refs)


def _valid_ref_id(kind: str, ref_id: str) -> bool:
    pattern = _ATTACHMENT_ID_PATTERN if kind == "attachment" else _EVIDENCE_ID_PATTERN
    return pattern.fullmatch(ref_id) is not None


def _material_refs_sha256(refs: tuple[RuntimeTurnMaterialRef, ...]) -> str:
    canonical = json.dumps(
        {
            "schema_version": RUNTIME_TURN_MATERIALS_SCHEMA_VERSION,
            "refs": [item.as_dict() for item in refs],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


__all__ = [
    "MAX_RUNTIME_TURN_MATERIALS",
    "RUNTIME_TURN_MATERIALS_SCHEMA_VERSION",
    "RuntimeTurnMaterialContext",
    "RuntimeTurnMaterialRef",
    "render_runtime_turn_material_input",
    "resolve_runtime_turn_material_context",
    "runtime_turn_material_metadata",
]
