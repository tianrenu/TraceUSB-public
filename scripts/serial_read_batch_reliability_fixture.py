"""Test-only oracle for ``serial_read_batch_v1`` provider-frame reliability.

This module remains test-only.  It is a small deterministic fixture/oracle used
to close the compatibility evidence gap without adding a durable batch id,
database table, Tool, or a second authority.  The production Gateway now has a
dormant, explicitly server-owned opt-in policy, while composition still uses
the historical fail-closed ``REJECT`` default.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

from app.services.serial_read_batch_policy import (
    SerialReadBatchValidationError,
    validate_serial_read_batch_tool_calls,
)


@dataclass(frozen=True)
class BatchObservation:
    scenario: str
    status: str
    reason: str
    provider_tool_call_count: int
    downstream_event_count: int
    ordered_call_ids: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario,
            "status": self.status,
            "reason": self.reason,
            "provider_tool_call_count": self.provider_tool_call_count,
            "downstream_event_count": self.downstream_event_count,
            "ordered_call_ids": list(self.ordered_call_ids),
            "validation_boundary_satisfied": self.status == "pass"
            or self.status in {"reject", "cancelled", "timed_out"}
            and self.downstream_event_count == 0,
        }


def preemit_abort(scenario: str, status: str) -> BatchObservation:
    """Represent a provider cancel/timeout before message validation completes."""

    if status not in {"cancelled", "timed_out"}:
        raise ValueError("preemit_abort status must be cancelled or timed_out")
    return BatchObservation(
        scenario=scenario,
        status=status,
        reason="provider_aborted_before_terminal_message",
        provider_tool_call_count=0,
        downstream_event_count=0,
        ordered_call_ids=(),
    )


def make_tool_batch_stream(
    tool_names: Iterable[str],
    *,
    call_ids: Iterable[str] | None = None,
    arguments: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Build a sanitized Anthropic stream with one or more tool blocks."""

    names = tuple(tool_names)
    ids = tuple(call_ids or (f"call-{index + 1}" for index in range(len(names))))
    args = tuple(arguments or ("{}" for _ in names))
    if len(names) != len(ids) or len(names) != len(args):
        raise ValueError("tool_names, call_ids and arguments must have equal lengths")
    events: list[dict[str, Any]] = [
        {
            "type": "message_start",
            "message": {"usage": {"input_tokens": 0}},
        }
    ]
    for index, (name, call_id, raw_args) in enumerate(zip(names, ids, args, strict=True)):
        events.extend(
            [
                {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {
                        "type": "tool_use",
                        "id": call_id,
                        "name": name,
                        "input": {},
                    },
                },
                {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {
                        "type": "input_json_delta",
                        "partial_json": raw_args,
                    },
                },
                {"type": "content_block_stop", "index": index},
            ]
        )
    events.extend(
        [
            {
                "type": "message_delta",
                "delta": {"stop_reason": "tool_use"},
                "usage": {"output_tokens": 0},
            },
            {"type": "message_stop"},
        ]
    )
    return events


def validate_provider_batch(
    frames: Iterable[dict[str, Any]],
    *,
    allowed_read_tools: Iterable[str],
    scenario: str = "synthetic",
    argument_validator: Callable[[str, dict[str, Any]], None] | None = None,
) -> BatchObservation:
    """Validate a complete provider message before any downstream emission.

    The validator intentionally models only the candidate compatibility
    contract.  It never creates a durable ToolCall and never executes a Tool.
    """

    allowed = set(allowed_read_tools)
    blocks: dict[int, dict[str, Any]] = {}
    block_order: list[int] = []
    stop_reason: str | None = None
    started = False
    terminal = False
    provider_tool_call_count = 0
    try:
        for frame in frames:
            if not isinstance(frame, dict) or terminal:
                raise ValueError("stream_lifecycle")
            frame_type = frame.get("type")
            if frame_type == "ping":
                continue
            if frame_type == "message_start":
                if started or not isinstance(frame.get("message"), dict):
                    raise ValueError("message_start")
                started = True
                continue
            if not started:
                raise ValueError("message_start_missing")
            if frame_type == "content_block_start":
                index = frame.get("index")
                content = frame.get("content_block")
                if type(index) is not int or index < 0 or index in blocks:
                    raise ValueError("duplicate_or_invalid_index")
                if not isinstance(content, dict) or content.get("type") != "tool_use":
                    raise ValueError("mixed_or_non_read_block")
                if content.get("input") != {}:
                    raise ValueError("non_empty_initial_input")
                call_id = content.get("id")
                name = content.get("name")
                if not isinstance(call_id, str) or not call_id:
                    raise ValueError("missing_call_id")
                if not isinstance(name, str) or not name:
                    raise ValueError("missing_tool_name")
                provider_tool_call_count += 1
                if provider_tool_call_count > 2:
                    raise ValueError("count_exceeds_two")
                block_order.append(index)
                blocks[index] = {
                    "call_id": call_id,
                    "name": name,
                    "chunks": [],
                    "stopped": False,
                }
                continue
            if frame_type == "content_block_delta":
                index = frame.get("index")
                block = blocks.get(index)
                delta = frame.get("delta")
                if block is None or block["stopped"] or not isinstance(delta, dict):
                    raise ValueError("delta_without_open_block")
                if delta.get("type") != "input_json_delta" or not isinstance(
                    delta.get("partial_json"), str
                ):
                    raise ValueError("invalid_argument_delta")
                block["chunks"].append(delta["partial_json"])
                continue
            if frame_type == "content_block_stop":
                index = frame.get("index")
                block = blocks.get(index)
                if block is None or block["stopped"]:
                    raise ValueError("invalid_block_stop")
                block["stopped"] = True
                continue
            if frame_type == "message_delta":
                if stop_reason is not None or any(not item["stopped"] for item in blocks.values()):
                    raise ValueError("message_delta_before_blocks_stopped")
                delta = frame.get("delta")
                if not isinstance(delta, dict) or delta.get("stop_reason") != "tool_use":
                    raise ValueError("stop_reason_mismatch")
                stop_reason = "tool_use"
                continue
            if frame_type == "message_stop":
                if stop_reason != "tool_use" or any(
                    not item["stopped"] for item in blocks.values()
                ):
                    raise ValueError("truncated_or_missing_stop")
                terminal = True
                continue
            raise ValueError("unsupported_frame")
        if not terminal or not started:
            raise ValueError("truncated_stream")
        if provider_tool_call_count not in {1, 2}:
            raise ValueError("tool_call_count")
        if block_order != list(range(len(blocks))):
            raise ValueError("provider_ordinal_not_stable")
        validate_serial_read_batch_tool_calls(
            (
                {
                    "block_index": index,
                    "call_id": blocks[index]["call_id"],
                    "provider_name": blocks[index]["name"],
                    "raw_arguments": "".join(blocks[index]["chunks"]) or "{}",
                }
                for index in block_order
            ),
            allowed_provider_aliases=allowed,
            max_calls=2,
            argument_validator=argument_validator,
        )
    except (SerialReadBatchValidationError, TypeError, ValueError) as exc:
        return BatchObservation(
            scenario=scenario,
            status="reject",
            reason=str(exc),
            provider_tool_call_count=provider_tool_call_count,
            downstream_event_count=0,
            ordered_call_ids=(),
        )
    return BatchObservation(
        scenario=scenario,
        status="pass",
        reason="validated_before_emission",
        provider_tool_call_count=provider_tool_call_count,
        # This is an oracle count only.  A future production adapter may emit
        # the buffered Responses events after this point; the oracle never
        # performs that emission or creates durable state.
        downstream_event_count=1 + (provider_tool_call_count * 3) + 1,
        ordered_call_ids=tuple(blocks[index]["call_id"] for index in block_order),
    )


def reliability_matrix(
    *,
    read_tool: str,
    write_tool: str,
    argument_validator: Callable[[str, dict[str, Any]], None] | None = None,
) -> list[BatchObservation]:
    """Return the fixed candidate reliability matrix."""

    read = read_tool
    write = write_tool
    cases: list[tuple[str, list[dict[str, Any]] | None]] = [
        ("happy_two_read", make_tool_batch_stream((read, read))),
        (
            "malformed_json",
            make_tool_batch_stream((read, read), arguments=("{}", "{bad")),
        ),
        (
            "duplicate_json_key",
            make_tool_batch_stream(
                (read, read),
                arguments=('{"scope":"summary","scope":"all"}', "{}"),
            ),
        ),
        (
            "non_finite_json",
            make_tool_batch_stream((read, read), arguments=('{"value":NaN}', "{}")),
        ),
        (
            "duplicate_index",
            make_tool_batch_stream((read, read))[:4]
            + [
                {
                    "type": "content_block_start",
                    "index": 0,
                    "content_block": {
                        "type": "tool_use",
                        "id": "call-2",
                        "name": read,
                        "input": {},
                    },
                }
            ],
        ),
        (
            "duplicate_call_id",
            make_tool_batch_stream((read, read), call_ids=("same", "same")),
        ),
        ("unknown_alias", make_tool_batch_stream(("mcp__traceusb__unknown", read))),
        ("mixed_read_write", make_tool_batch_stream((read, write))),
        ("count_exceeds_two", make_tool_batch_stream((read, read, read))),
        (
            "truncated",
            make_tool_batch_stream((read, read))[:-1],
        ),
        (
            "stop_reason_mismatch",
            [
                *make_tool_batch_stream((read,)),
            ],
        ),
        ("cancel_during_buffer", None),
        ("timeout_during_buffer", None),
    ]
    for name, frames in cases:
        if name == "stop_reason_mismatch":
            message_delta = next(
                frame for frame in frames if frame.get("type") == "message_delta"
            )
            message_delta["delta"]["stop_reason"] = "end_turn"
            break
    observations: list[BatchObservation] = []
    for name, frames in cases:
        if name == "cancel_during_buffer":
            observations.append(preemit_abort(name, "cancelled"))
        elif name == "timeout_during_buffer":
            observations.append(preemit_abort(name, "timed_out"))
        else:
            assert frames is not None
            observations.append(
                validate_provider_batch(
                    frames,
                    allowed_read_tools={read},
                    scenario=name,
                    argument_validator=argument_validator,
                )
            )
    return observations
