from __future__ import annotations

"""Pure, server-owned policy helpers for MiniMax serial read batches.

The provider compatibility path is intentionally opt-in.  This module contains
only deterministic validation and alias derivation; it does not execute tools,
write a Case, or change the default Gateway behaviour.
"""

from dataclasses import dataclass
from enum import Enum
import json
from typing import Any, Callable, Collection, Iterable, Mapping

from app.domain.investigation_runs import SideEffects, ToolCategory, ToolManifest


SERIAL_READ_BATCH_POLICY_VERSION = "traceusb.serial_read_batch_policy.v1"
SERIAL_READ_BATCH_ALLOWED_TOOL_NAMES = frozenset(
    {
        "case_status_read",
        "evidence_search",
    }
)
SERIAL_READ_BATCH_MAX_CALLS = 2
SERIAL_READ_BATCH_MAX_EVENT_BYTES = 256 * 1024
SERIAL_READ_BATCH_MAX_ARGUMENT_BYTES = 32 * 1024
SERIAL_READ_BATCH_MAX_TEXT_BYTES = 64 * 1024
SERIAL_READ_BATCH_MAX_CALL_ID_CHARS = 256
SERIAL_READ_BATCH_MAX_WALL_CLOCK_SECONDS = 120.0


class SerialReadBatchPolicy(str, Enum):
    REJECT = "reject"
    SERIAL_READ_BATCH_V1 = "serial_read_batch_v1"


class SerialReadBatchValidationError(ValueError):
    """Raised when a provider frame cannot satisfy the serial-read contract."""


@dataclass(frozen=True, slots=True)
class ValidatedSerialReadToolCall:
    block_index: int
    call_id: str
    provider_name: str
    raw_arguments: str
    arguments: dict[str, Any]


def coerce_serial_read_batch_policy(
    value: SerialReadBatchPolicy,
) -> SerialReadBatchPolicy:
    """Require a server-owned enum; never coerce request/env strings."""

    if not isinstance(value, SerialReadBatchPolicy):
        raise SerialReadBatchValidationError("Serial read batch policy must be server-owned.")
    return value


def derive_read_only_provider_aliases(
    manifests: Iterable[ToolManifest],
    *,
    namespace: str = "mcp__traceusb",
    allowed_tool_names: Collection[str] = SERIAL_READ_BATCH_ALLOWED_TOOL_NAMES,
) -> frozenset[str]:
    """Derive provider aliases from the actual Registry manifest.

    Keeping this derivation next to the pure predicate prevents a hand-written
    allowlist from silently drifting when the Runtime Registry changes.  A
    tool is eligible only when the manifest explicitly marks it as READ and
    every declared side effect is false.
    """

    if not isinstance(namespace, str) or not namespace:
        raise SerialReadBatchValidationError("Tool namespace is invalid.")
    aliases: set[str] = set()
    empty_effects = SideEffects()
    allowed_names = frozenset(allowed_tool_names)
    for manifest in manifests:
        if not isinstance(manifest, ToolManifest):
            raise SerialReadBatchValidationError("Tool manifest is invalid.")
        if (
            manifest.name not in allowed_names
            or manifest.category != ToolCategory.READ
            or manifest.side_effects != empty_effects
        ):
            continue
        aliases.add(f"{namespace}__{manifest.name}")
    return frozenset(aliases)


def parse_strict_json_object(raw: str) -> dict[str, Any]:
    """Parse one finite JSON object and reject duplicate keys."""

    if not isinstance(raw, str) or not raw:
        raise SerialReadBatchValidationError("Tool arguments are not a JSON object.")

    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise SerialReadBatchValidationError("Duplicate JSON object key.")
            result[key] = value
        return result

    def reject_constant(_value: str) -> None:
        raise SerialReadBatchValidationError("Non-finite JSON number.")

    try:
        parsed = json.loads(
            raw,
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )
    except SerialReadBatchValidationError:
        raise
    except (json.JSONDecodeError, TypeError, ValueError):
        raise SerialReadBatchValidationError("Tool arguments are not valid JSON.") from None
    if type(parsed) is not dict:
        raise SerialReadBatchValidationError("Tool arguments are not a JSON object.")
    return parsed


def validate_serial_read_batch_tool_calls(
    frames: Iterable[Mapping[str, Any]],
    *,
    allowed_provider_aliases: Collection[str],
    max_calls: int = SERIAL_READ_BATCH_MAX_CALLS,
    argument_validator: Callable[[str, dict[str, Any]], None] | None = None,
) -> tuple[ValidatedSerialReadToolCall, ...]:
    """Validate complete provider tool frames before any downstream emission."""

    if type(max_calls) is not int or max_calls < 1:
        raise SerialReadBatchValidationError("Batch limit is invalid.")
    aliases = frozenset(allowed_provider_aliases)
    collected: list[ValidatedSerialReadToolCall] = []
    seen_ids: set[str] = set()
    previous_index: int | None = None
    for frame in frames:
        if not isinstance(frame, Mapping):
            raise SerialReadBatchValidationError("Provider tool frame is invalid.")
        index = frame.get("block_index")
        call_id = frame.get("call_id")
        provider_name = frame.get("provider_name")
        raw_arguments = frame.get("raw_arguments")
        if type(index) is not int or index < 0:
            raise SerialReadBatchValidationError("Provider block index is invalid.")
        if previous_index is not None and index <= previous_index:
            raise SerialReadBatchValidationError("Provider block order is not stable.")
        previous_index = index
        if (
            not isinstance(call_id, str)
            or not call_id
            or len(call_id) > SERIAL_READ_BATCH_MAX_CALL_ID_CHARS
            or call_id in seen_ids
        ):
            raise SerialReadBatchValidationError("Provider call ID is missing or duplicated.")
        if not isinstance(provider_name, str) or provider_name not in aliases:
            raise SerialReadBatchValidationError("Provider tool is outside read-only policy.")
        if not isinstance(raw_arguments, str):
            raise SerialReadBatchValidationError("Provider arguments are invalid.")
        if len(raw_arguments.encode("utf-8")) > SERIAL_READ_BATCH_MAX_ARGUMENT_BYTES:
            raise SerialReadBatchValidationError("Provider arguments exceed the batch limit.")
        arguments = parse_strict_json_object(raw_arguments)
        if argument_validator is not None:
            try:
                argument_validator(provider_name, arguments)
            except Exception:
                raise SerialReadBatchValidationError(
                    "Provider arguments failed the server Registry schema."
                ) from None
        seen_ids.add(call_id)
        collected.append(
            ValidatedSerialReadToolCall(
                block_index=index,
                call_id=call_id,
                provider_name=provider_name,
                raw_arguments=raw_arguments,
                arguments=arguments,
            )
        )
        if len(collected) > max_calls:
            raise SerialReadBatchValidationError("Serial read batch exceeds its limit.")
    if not 1 <= len(collected) <= max_calls:
        raise SerialReadBatchValidationError("Serial read batch must contain one or two calls.")
    return tuple(collected)


__all__ = [
    "SERIAL_READ_BATCH_ALLOWED_TOOL_NAMES",
    "SERIAL_READ_BATCH_MAX_ARGUMENT_BYTES",
    "SERIAL_READ_BATCH_MAX_CALL_ID_CHARS",
    "SERIAL_READ_BATCH_MAX_CALLS",
    "SERIAL_READ_BATCH_MAX_EVENT_BYTES",
    "SERIAL_READ_BATCH_MAX_TEXT_BYTES",
    "SERIAL_READ_BATCH_MAX_WALL_CLOCK_SECONDS",
    "SERIAL_READ_BATCH_POLICY_VERSION",
    "SerialReadBatchPolicy",
    "SerialReadBatchValidationError",
    "ValidatedSerialReadToolCall",
    "coerce_serial_read_batch_policy",
    "derive_read_only_provider_aliases",
    "parse_strict_json_object",
    "validate_serial_read_batch_tool_calls",
]
