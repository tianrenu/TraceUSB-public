from __future__ import annotations

from enum import StrEnum
import re
from typing import Annotated, Literal, TypeAlias

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.domain.investigation_runs import ClaimClassification, MAX_ITEMS, MAX_TEXT_CHARS


CLAIM_PROJECTION_SCHEMA_VERSION = "traceusb.claim_projection.v1"
CLAIM_PROJECTION_V2_SCHEMA_VERSION = "traceusb.claim_projection.v2"
_REF_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$")


class ClaimDecision(StrEnum):
    ACCEPTED = "accepted"
    DOWNGRADED = "downgraded"
    REJECTED = "rejected"


class FindingCategory(StrEnum):
    INCIDENT_ATTRIBUTION = "incident_attribution"
    INDEPENDENT_SECURITY_FINDING = "independent_security_finding"
    NEGATIVE_OBSERVATION = "negative_observation"
    CONTROL_VALIDATION = "control_validation"


class FindingDisposition(StrEnum):
    ATTRIBUTED = "attributed"
    UNRESOLVED_DUE_EVIDENCE_GAP = "unresolved_due_evidence_gap"
    EXCLUDED = "excluded"
    CONFIRMED = "confirmed"
    SUSPECTED = "suspected"
    NO_HIT_OBSERVED = "no_hit_observed"
    EFFECTIVE_IN_TEST_WINDOW = "effective_in_test_window"
    INEFFECTIVE_IN_TEST_WINDOW = "ineffective_in_test_window"
    INCONCLUSIVE = "inconclusive"


class ClaimDomainModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


BoundedClaimRef = Annotated[str, Field(min_length=1, max_length=256)]


def _sorted_unique_refs(value) -> list[str]:
    if value is None:
        raise TypeError("Claim references must be an explicit list.")
    if not isinstance(value, (list, tuple)):
        raise TypeError("Claim references must be a list.")
    normalized: set[str] = set()
    for item in value:
        if type(item) is not str or _REF_PATTERN.fullmatch(item) is None:
            raise ValueError("Claim references must use bounded canonical identifiers.")
        normalized.add(item)
    if len(normalized) > MAX_ITEMS:
        raise ValueError("Claim reference list exceeds the bounded limit.")
    return sorted(normalized)


def _bounded_text(value: str) -> str:
    if type(value) is not str:
        raise TypeError("Claim text must be a string.")
    normalized = value.strip()
    if not normalized:
        raise ValueError("Claim text must not be empty.")
    if len(normalized) > MAX_TEXT_CHARS:
        raise ValueError("Claim text exceeds the bounded limit.")
    return normalized


def _sorted_unique_texts(value) -> list[str]:
    if value is None or not isinstance(value, (list, tuple)):
        raise TypeError("Finding text collections must be an explicit list.")
    normalized = {_bounded_text(item) for item in value}
    if len(normalized) > MAX_ITEMS:
        raise ValueError("Finding text collection exceeds the bounded limit.")
    return sorted(normalized)


class FindingTimeRange(ClaimDomainModel):
    start: str | None = Field(default=None, max_length=MAX_TEXT_CHARS)
    end: str | None = Field(default=None, max_length=MAX_TEXT_CHARS)

    @field_validator("start", "end")
    @classmethod
    def _normalize_optional_time(cls, value: str | None) -> str | None:
        return None if value is None else _bounded_text(value)


class FindingCoverage(ClaimDomainModel):
    time_range: FindingTimeRange
    data_source_evidence_ids: list[BoundedClaimRef] = Field(
        min_length=1,
        max_length=MAX_ITEMS,
    )
    targets: list[str] = Field(min_length=1, max_length=MAX_ITEMS)
    query_or_method: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    collection_position: str | None = Field(default=None, max_length=MAX_TEXT_CHARS)
    known_limitations: list[str] = Field(max_length=MAX_ITEMS)

    _normalize_data_sources = field_validator(
        "data_source_evidence_ids", mode="before"
    )(_sorted_unique_refs)
    _normalize_targets = field_validator("targets", mode="before")(
        _sorted_unique_texts
    )
    _normalize_query = field_validator("query_or_method")(_bounded_text)
    _normalize_limitations = field_validator("known_limitations", mode="before")(
        _sorted_unique_texts
    )

    @field_validator("collection_position")
    @classmethod
    def _normalize_position(cls, value: str | None) -> str | None:
        return None if value is None else _bounded_text(value)


_ALLOWED_DISPOSITIONS = {
    FindingCategory.INCIDENT_ATTRIBUTION: {
        FindingDisposition.ATTRIBUTED,
        FindingDisposition.UNRESOLVED_DUE_EVIDENCE_GAP,
        FindingDisposition.EXCLUDED,
    },
    FindingCategory.INDEPENDENT_SECURITY_FINDING: {
        FindingDisposition.CONFIRMED,
        FindingDisposition.SUSPECTED,
    },
    FindingCategory.NEGATIVE_OBSERVATION: {
        FindingDisposition.NO_HIT_OBSERVED,
    },
    FindingCategory.CONTROL_VALIDATION: {
        FindingDisposition.EFFECTIVE_IN_TEST_WINDOW,
        FindingDisposition.INEFFECTIVE_IN_TEST_WINDOW,
        FindingDisposition.INCONCLUSIVE,
    },
}


class FindingMetadata(ClaimDomainModel):
    finding_category: FindingCategory
    disposition: FindingDisposition
    coverage: FindingCoverage

    @field_validator("finding_category", mode="before")
    @classmethod
    def _parse_category(cls, value):
        return FindingCategory(value)

    @field_validator("disposition", mode="before")
    @classmethod
    def _parse_disposition(cls, value):
        return FindingDisposition(value)

    @model_validator(mode="after")
    def _validate_semantics(self) -> "FindingMetadata":
        if self.disposition not in _ALLOWED_DISPOSITIONS[self.finding_category]:
            raise ValueError("Finding disposition is invalid for its category.")
        if self.finding_category in {
            FindingCategory.NEGATIVE_OBSERVATION,
            FindingCategory.CONTROL_VALIDATION,
        } and (
            self.coverage.time_range.start is None
            or self.coverage.time_range.end is None
        ):
            raise ValueError(
                "Negative observations and control validations require a bounded time range."
            )
        if (
            self.disposition is FindingDisposition.UNRESOLVED_DUE_EVIDENCE_GAP
            and not self.coverage.known_limitations
        ):
            raise ValueError(
                "Unresolved attribution requires explicit known limitations."
            )
        return self


class ClaimProposal(ClaimDomainModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    requested_classification: Literal["advisory", "hypothesis", "confirmed"]
    evidence_ids: list[BoundedClaimRef] = Field(max_length=MAX_ITEMS)
    source_tool_call_ids: list[BoundedClaimRef] = Field(
        min_length=1,
        max_length=MAX_ITEMS,
    )
    finding: FindingMetadata | None = None

    _normalize_text = field_validator("text")(_bounded_text)
    _normalize_evidence = field_validator("evidence_ids", mode="before")(
        _sorted_unique_refs
    )
    _normalize_sources = field_validator("source_tool_call_ids", mode="before")(
        _sorted_unique_refs
    )


class ClaimProjection(ClaimDomainModel):
    schema_version: Literal["traceusb.claim_projection.v1"] = (
        CLAIM_PROJECTION_SCHEMA_VERSION
    )
    claim_id: BoundedClaimRef
    decision: ClaimDecision
    requested_classification: ClaimClassification
    effective_classification: ClaimClassification
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    requested_evidence_ids: list[BoundedClaimRef] = Field(
        default_factory=list,
        max_length=MAX_ITEMS,
    )
    valid_evidence_ids: list[BoundedClaimRef] = Field(
        default_factory=list,
        max_length=MAX_ITEMS,
    )
    source_tool_call_ids: list[BoundedClaimRef] = Field(
        default_factory=list,
        max_length=MAX_ITEMS,
    )
    warnings: list[BoundedClaimRef] = Field(default_factory=list, max_length=MAX_ITEMS)
    audit_id: BoundedClaimRef
    advisory: bool = Field(strict=True)
    confirmed_fact: bool = Field(strict=True)

    _normalize_text = field_validator("text")(_bounded_text)
    _normalize_requested_evidence = field_validator(
        "requested_evidence_ids",
        mode="before",
    )(_sorted_unique_refs)
    _normalize_valid_evidence = field_validator(
        "valid_evidence_ids",
        mode="before",
    )(_sorted_unique_refs)
    _normalize_sources = field_validator("source_tool_call_ids", mode="before")(
        _sorted_unique_refs
    )
    _normalize_warnings = field_validator("warnings", mode="before")(
        _sorted_unique_refs
    )

    @model_validator(mode="after")
    def _validate_gate_invariants(self) -> "ClaimProjection":
        eligible = (
            self.decision is ClaimDecision.ACCEPTED
            and self.effective_classification is ClaimClassification.CONFIRMED
            and bool(self.valid_evidence_ids)
            and bool(self.audit_id)
        )
        if self.confirmed_fact is not eligible or self.advisory is eligible:
            raise ValueError("Claim confirmation flags do not match the Gate decision.")
        if self.decision is ClaimDecision.DOWNGRADED and (
            self.requested_classification is not ClaimClassification.CONFIRMED
            or self.effective_classification is not ClaimClassification.HYPOTHESIS
        ):
            raise ValueError("Only a confirmed request may be downgraded to hypothesis.")
        if (
            self.decision is ClaimDecision.ACCEPTED
            and self.effective_classification is not self.requested_classification
        ):
            raise ValueError("An accepted Claim must preserve its requested classification.")
        if (
            self.decision is ClaimDecision.REJECTED
            and self.effective_classification is ClaimClassification.CONFIRMED
        ):
            raise ValueError("A rejected Claim cannot remain confirmed.")
        if not set(self.valid_evidence_ids).issubset(
            self.requested_evidence_ids
        ):
            raise ValueError("Validated Evidence must be a requested Evidence subset.")
        if eligible and not self.source_tool_call_ids:
            raise ValueError("A confirmed Claim requires durable source ToolCalls.")
        return self


class ClaimProjectionV2(ClaimDomainModel):
    schema_version: Literal["traceusb.claim_projection.v2"] = (
        CLAIM_PROJECTION_V2_SCHEMA_VERSION
    )
    claim_id: BoundedClaimRef
    decision: ClaimDecision
    requested_classification: ClaimClassification
    effective_classification: ClaimClassification
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    requested_evidence_ids: list[BoundedClaimRef] = Field(
        default_factory=list, max_length=MAX_ITEMS
    )
    valid_evidence_ids: list[BoundedClaimRef] = Field(
        default_factory=list, max_length=MAX_ITEMS
    )
    source_tool_call_ids: list[BoundedClaimRef] = Field(
        default_factory=list, max_length=MAX_ITEMS
    )
    warnings: list[BoundedClaimRef] = Field(default_factory=list, max_length=MAX_ITEMS)
    audit_id: BoundedClaimRef
    advisory: bool = Field(strict=True)
    confirmed_fact: bool = Field(strict=True)
    finding: FindingMetadata

    _normalize_text = field_validator("text")(_bounded_text)
    _normalize_requested_evidence = field_validator(
        "requested_evidence_ids", mode="before"
    )(_sorted_unique_refs)
    _normalize_valid_evidence = field_validator(
        "valid_evidence_ids", mode="before"
    )(_sorted_unique_refs)
    _normalize_sources = field_validator("source_tool_call_ids", mode="before")(
        _sorted_unique_refs
    )
    _normalize_warnings = field_validator("warnings", mode="before")(
        _sorted_unique_refs
    )

    @model_validator(mode="after")
    def _validate_gate_invariants(self) -> "ClaimProjectionV2":
        eligible = (
            self.decision is ClaimDecision.ACCEPTED
            and self.effective_classification is ClaimClassification.CONFIRMED
            and bool(self.valid_evidence_ids)
            and bool(self.audit_id)
        )
        if self.confirmed_fact is not eligible or self.advisory is eligible:
            raise ValueError("Claim confirmation flags do not match the Gate decision.")
        if self.decision is ClaimDecision.DOWNGRADED and (
            self.requested_classification is not ClaimClassification.CONFIRMED
            or self.effective_classification is not ClaimClassification.HYPOTHESIS
        ):
            raise ValueError("Only a confirmed request may be downgraded to hypothesis.")
        if (
            self.decision is ClaimDecision.ACCEPTED
            and self.effective_classification is not self.requested_classification
        ):
            raise ValueError("An accepted Claim must preserve its requested classification.")
        if (
            self.decision is ClaimDecision.REJECTED
            and self.effective_classification is ClaimClassification.CONFIRMED
        ):
            raise ValueError("A rejected Claim cannot remain confirmed.")
        if not set(self.valid_evidence_ids).issubset(self.requested_evidence_ids):
            raise ValueError("Validated Evidence must be a requested Evidence subset.")
        if (
            self.decision is ClaimDecision.ACCEPTED
            and not set(self.finding.coverage.data_source_evidence_ids).issubset(
                self.valid_evidence_ids
            )
        ):
            raise ValueError("Finding Coverage must reference validated Claim Evidence.")
        if eligible and not self.source_tool_call_ids:
            raise ValueError("A confirmed Claim requires durable source ToolCalls.")
        return self


AnyClaimProjection: TypeAlias = ClaimProjection | ClaimProjectionV2


def parse_claim_projection(value) -> AnyClaimProjection:
    if not isinstance(value, dict):
        raise TypeError("Claim projection must be an object.")
    version = value.get("schema_version")
    if version == CLAIM_PROJECTION_SCHEMA_VERSION:
        return ClaimProjection.model_validate(value)
    if version == CLAIM_PROJECTION_V2_SCHEMA_VERSION:
        return ClaimProjectionV2.model_validate(value)
    raise ValueError("Unsupported Claim projection schema version.")


class ConfirmedSurfaceClaim(ClaimDomainModel):
    claim_id: BoundedClaimRef
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    evidence_ids: tuple[BoundedClaimRef, ...] = Field(
        min_length=1,
        max_length=MAX_ITEMS,
    )
    source_tool_call_ids: tuple[BoundedClaimRef, ...] = Field(
        default_factory=tuple,
        max_length=MAX_ITEMS,
    )
    audit_id: BoundedClaimRef
    finding: FindingMetadata | None = None

    _normalize_text = field_validator("text")(_bounded_text)
    _normalize_evidence = field_validator("evidence_ids", mode="before")(
        _sorted_unique_refs
    )
    _normalize_sources = field_validator("source_tool_call_ids", mode="before")(
        _sorted_unique_refs
    )


class ReportConfirmedClaimInput(ConfirmedSurfaceClaim):
    pass


class GraphConfirmedClaimInput(ConfirmedSurfaceClaim):
    pass


__all__ = [
    "CLAIM_PROJECTION_SCHEMA_VERSION",
    "CLAIM_PROJECTION_V2_SCHEMA_VERSION",
    "AnyClaimProjection",
    "ClaimDecision",
    "ClaimProposal",
    "ClaimProjection",
    "ClaimProjectionV2",
    "FindingCategory",
    "FindingCoverage",
    "FindingDisposition",
    "FindingMetadata",
    "FindingTimeRange",
    "ConfirmedSurfaceClaim",
    "GraphConfirmedClaimInput",
    "ReportConfirmedClaimInput",
    "parse_claim_projection",
]
