from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


FIELD_ACTION_SCHEMA_VERSION = "traceusb.field_action.v1"
MAX_FIELD_ACTION_ITEMS = 20
MAX_FIELD_ACTION_TEXT = 2_000


def _bounded_text(value: str) -> str:
    if type(value) is not str:
        raise TypeError("Field Action text must be a string.")
    normalized = value.strip()
    if not normalized:
        raise ValueError("Field Action text must not be empty.")
    if value != normalized:
        raise ValueError("Field Action text must not have surrounding whitespace.")
    if len(value) > MAX_FIELD_ACTION_TEXT:
        raise ValueError("Field Action text exceeds the bounded limit.")
    return value


def _bounded_unique_texts(value) -> list[str]:
    if not isinstance(value, (list, tuple)):
        raise TypeError("Field Action collections must be explicit lists.")
    normalized = [_bounded_text(item) for item in value]
    if not normalized:
        raise ValueError("Field Action collection must not be empty.")
    if len(normalized) > MAX_FIELD_ACTION_ITEMS:
        raise ValueError("Field Action collection exceeds the bounded limit.")
    if len(normalized) != len(set(normalized)):
        raise ValueError("Field Action collection items must be unique.")
    return normalized


class FieldActionMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["traceusb.field_action.v1"] = (
        FIELD_ACTION_SCHEMA_VERSION
    )
    why_human_required: str = Field(
        min_length=1,
        max_length=MAX_FIELD_ACTION_TEXT,
    )
    target: str = Field(min_length=1, max_length=MAX_FIELD_ACTION_TEXT)
    preservation_warning: str = Field(
        min_length=1,
        max_length=MAX_FIELD_ACTION_TEXT,
    )
    steps: list[str] = Field(
        min_length=1,
        max_length=MAX_FIELD_ACTION_ITEMS,
    )
    stop_conditions: list[str] = Field(
        min_length=1,
        max_length=MAX_FIELD_ACTION_ITEMS,
    )
    required_returns: list[str] = Field(
        min_length=1,
        max_length=MAX_FIELD_ACTION_ITEMS,
    )
    authorization_requirements: str = Field(
        min_length=1,
        max_length=MAX_FIELD_ACTION_TEXT,
    )
    failure_recording: str = Field(
        min_length=1,
        max_length=MAX_FIELD_ACTION_TEXT,
    )

    _normalize_why = field_validator("why_human_required")(_bounded_text)
    _normalize_target = field_validator("target")(_bounded_text)
    _normalize_preservation = field_validator("preservation_warning")(
        _bounded_text
    )
    _normalize_authorization = field_validator("authorization_requirements")(
        _bounded_text
    )
    _normalize_failure = field_validator("failure_recording")(_bounded_text)
    _normalize_steps = field_validator("steps", mode="before")(
        _bounded_unique_texts
    )
    _normalize_stops = field_validator("stop_conditions", mode="before")(
        _bounded_unique_texts
    )
    _normalize_returns = field_validator("required_returns", mode="before")(
        _bounded_unique_texts
    )


__all__ = [
    "FIELD_ACTION_SCHEMA_VERSION",
    "FieldActionMetadata",
    "MAX_FIELD_ACTION_ITEMS",
    "MAX_FIELD_ACTION_TEXT",
]
