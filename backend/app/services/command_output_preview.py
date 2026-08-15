from __future__ import annotations

from pathlib import Path
import re
from typing import Any


COMMAND_PREVIEW_EDGE_CHARS = 1_000
COMMAND_PREVIEW_COMPLETE_BYTES = 2_000

_MAX_UTF8_BYTES_PER_CHAR = 4
_BASE_CONTEXT_BYTES = 16 * 1024
_MAX_KNOWN_SECRET_BYTES = 32 * 1024
_CONTEXT_MARGIN_BYTES = 512
_SECRET_MARKER = "[secret]"
_ASSIGNMENT_START = re.compile(
    r"(?i)\b(?:MiniMax_API_KEY|TRACEUSB_MCP_[A-Z0-9_]+)\s*[:=]\s*"
)
_MINIMAX_KEY_NAME = re.compile(re.escape("MiniMax_API_KEY"), re.IGNORECASE)


def build_command_output_preview(
    path: Path,
    secret_values: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Build a bounded, system-secret-safe command output preview.

    The evidence file is never rewritten. Large files are sampled through bounded
    prefix/suffix windows with enough adjacent context to identify a known secret
    that crosses a visible preview edge. Secrets too large for that guarantee use
    a fail-closed preview instead.
    """

    byte_count = path.stat().st_size
    normalized_secrets = tuple(value for value in secret_values if value)
    context_bytes = _context_window_bytes(normalized_secrets)
    truncated = byte_count > COMMAND_PREVIEW_COMPLETE_BYTES
    if context_bytes is None:
        return _fail_closed_preview(byte_count=byte_count, truncated=truncated)

    if not truncated:
        with path.open("rb") as stream:
            text = stream.read(COMMAND_PREVIEW_COMPLETE_BYTES).decode(
                "utf-8",
                errors="replace",
            )
        spans = _system_secret_spans(text, normalized_secrets)
        head_end = min(COMMAND_PREVIEW_EDGE_CHARS, len(text))
        tail_end = min(COMMAND_PREVIEW_EDGE_CHARS * 2, len(text))
        return {
            "byte_count": byte_count,
            "encoding": "utf-8-errors-replace",
            "truncated": False,
            "head": _render_safe_range(text, spans, 0, head_end, from_tail=False),
            "tail": _render_safe_range(
                text,
                spans,
                head_end,
                tail_end,
                from_tail=True,
            ),
        }

    edge_decode_bytes = COMMAND_PREVIEW_EDGE_CHARS * _MAX_UTF8_BYTES_PER_CHAR
    window_bytes = edge_decode_bytes + context_bytes
    with path.open("rb") as stream:
        prefix_text = stream.read(window_bytes).decode("utf-8", errors="replace")
        suffix_start = max(0, byte_count - window_bytes)
        stream.seek(suffix_start)
        suffix_text = stream.read(window_bytes).decode("utf-8", errors="replace")

    prefix_spans = _system_secret_spans(prefix_text, normalized_secrets)
    head_end = min(COMMAND_PREVIEW_EDGE_CHARS, len(prefix_text))
    head = _render_safe_range(
        prefix_text,
        prefix_spans,
        0,
        head_end,
        from_tail=False,
    )

    tail_start = max(0, len(suffix_text) - COMMAND_PREVIEW_EDGE_CHARS)
    if suffix_start == 0:
        # A byte-truncated multibyte file can still decode to <= 1,000
        # characters, causing the prefix/suffix windows to cover the same
        # text. Keep the visible ranges non-overlapping while retaining the
        # raw-byte ``truncated`` meaning.
        tail_start = max(head_end, tail_start)
    suffix_spans = _system_secret_spans(suffix_text, normalized_secrets)
    tail = _render_safe_range(
        suffix_text,
        suffix_spans,
        tail_start,
        len(suffix_text),
        from_tail=True,
    )

    return {
        "byte_count": byte_count,
        "encoding": "utf-8-errors-replace",
        "truncated": True,
        "head": head,
        "tail": tail,
    }


def redact_system_secrets(text: str, secret_values: tuple[str, ...] = ()) -> str:
    spans = _system_secret_spans(
        text,
        tuple(value for value in secret_values if value),
    )
    return _render_safe_range(text, spans, 0, len(text), from_tail=False)


def _context_window_bytes(secret_values: tuple[str, ...]) -> int | None:
    longest_secret_bytes = max(
        (len(value.encode("utf-8")) for value in secret_values),
        default=0,
    )
    if longest_secret_bytes > _MAX_KNOWN_SECRET_BYTES:
        return None
    return max(
        _BASE_CONTEXT_BYTES,
        longest_secret_bytes + _CONTEXT_MARGIN_BYTES,
    )


def _system_secret_spans(
    text: str,
    secret_values: tuple[str, ...],
) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for match in _ASSIGNMENT_START.finditer(text):
        spans.append((match.start(), _assignment_end(text, match.end())))
    spans.extend((match.start(), match.end()) for match in _MINIMAX_KEY_NAME.finditer(text))
    for secret in sorted(set(secret_values), key=len, reverse=True):
        start = 0
        while True:
            index = text.find(secret, start)
            if index < 0:
                break
            spans.append((index, index + len(secret)))
            start = index + max(1, len(secret))
    return _merge_spans(spans)


def _assignment_end(text: str, value_start: int) -> int:
    if value_start >= len(text):
        return value_start
    first = text[value_start]
    if first in {"'", '"'}:
        index = value_start + 1
        while index < len(text):
            current = text[index]
            if current == first:
                return index + 1
            if current in "\r\n":
                return index
            index += 1
        return len(text)

    index = value_start
    while index < len(text) and not text[index].isspace() and text[index] not in ";,":
        index += 1
    return index


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _render_safe_range(
    text: str,
    spans: list[tuple[int, int]],
    start: int,
    end: int,
    *,
    from_tail: bool,
) -> str:
    if end <= start:
        return ""
    parts: list[str] = []
    cursor = start
    for secret_start, secret_end in spans:
        if secret_end <= start:
            continue
        if secret_start >= end:
            break
        visible_secret_start = max(start, secret_start)
        if visible_secret_start > cursor:
            parts.append(text[cursor:visible_secret_start])
        parts.append(_SECRET_MARKER)
        cursor = max(cursor, min(end, secret_end))
    if cursor < end:
        parts.append(text[cursor:end])
    rendered = "".join(parts)
    if from_tail:
        return rendered[-COMMAND_PREVIEW_EDGE_CHARS:]
    return rendered[:COMMAND_PREVIEW_EDGE_CHARS]


def _fail_closed_preview(*, byte_count: int, truncated: bool) -> dict[str, Any]:
    return {
        "byte_count": byte_count,
        "encoding": "utf-8-errors-replace",
        "truncated": truncated,
        "head": _SECRET_MARKER if byte_count else "",
        "tail": _SECRET_MARKER if truncated else "",
    }


__all__ = [
    "COMMAND_PREVIEW_COMPLETE_BYTES",
    "COMMAND_PREVIEW_EDGE_CHARS",
    "build_command_output_preview",
    "redact_system_secrets",
]
