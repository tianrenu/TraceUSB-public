from __future__ import annotations

import codecs
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BoundedUtf8Lines:
    lines: tuple[str, ...]
    byte_size: int
    bytes_read: int
    byte_truncated: bool
    line_truncated: bool
    scan_complete: bool
    limitations: tuple[str, ...]


def read_bounded_utf8_lines(
    path: Path,
    *,
    max_bytes: int,
    max_lines: int,
) -> BoundedUtf8Lines:
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    if max_lines < 1:
        raise ValueError("max_lines must be positive")

    byte_size = path.stat().st_size
    with path.open("rb") as file_obj:
        raw = file_obj.read(max_bytes + 1)
    byte_truncated = len(raw) > max_bytes
    bounded = raw[:max_bytes]
    decoder = codecs.getincrementaldecoder("utf-8-sig")("strict")
    text = decoder.decode(bounded, final=not byte_truncated)
    limitations: list[str] = []
    if byte_truncated:
        limitations.append("byte_limit_reached")
        last_line_break = max(text.rfind("\n"), text.rfind("\r"))
        text = text[: last_line_break + 1] if last_line_break >= 0 else ""

    all_lines = text.splitlines()
    line_truncated = len(all_lines) > max_lines
    if line_truncated:
        limitations.append("line_limit_reached")
    lines = tuple(all_lines[:max_lines])
    return BoundedUtf8Lines(
        lines=lines,
        byte_size=byte_size,
        bytes_read=len(bounded),
        byte_truncated=byte_truncated,
        line_truncated=line_truncated,
        scan_complete=not (byte_truncated or line_truncated),
        limitations=tuple(limitations),
    )


__all__ = ["BoundedUtf8Lines", "read_bounded_utf8_lines"]
