from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas


CJK_FONT = "STSong-Light"
BODY_FONT = "Helvetica"
BOLD_FONT = "Helvetica-Bold"
PAGE_WIDTH, PAGE_HEIGHT = A4
LEFT_MARGIN = 18 * mm
RIGHT_MARGIN = 18 * mm
TOP_MARGIN = 18 * mm
BOTTOM_MARGIN = 18 * mm


def write_pdf_report(
    output_path: Path,
    report_model: dict[str, Any],
    *,
    created_at: datetime | None = None,
) -> None:
    created = created_at or datetime.now(timezone.utc)
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    created_text = created.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    _register_fonts()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    pdf = canvas.Canvas(str(output_path), pagesize=A4, pageCompression=0)
    pdf.setCreator("TraceUSB")
    pdf.setAuthor("TraceUSB")
    pdf.setTitle("TraceUSB Final Report Draft")
    renderer = _PdfRenderer(pdf)

    title = _clean_text(report_model.get("title") or "TraceUSB 最终报告草稿")
    renderer.heading(title, level=0)
    renderer.paragraph(f"Generated At UTC: {created_text}", size=9)

    for section in report_model.get("sections", []):
        renderer.heading(_clean_text(section.get("heading", "")), level=1)
        for block in section.get("blocks", []):
            renderer.block(block)

    pdf.save()


class _PdfRenderer:
    def __init__(self, pdf: canvas.Canvas) -> None:
        self.pdf = pdf
        self.y = PAGE_HEIGHT - TOP_MARGIN
        self.max_width = PAGE_WIDTH - LEFT_MARGIN - RIGHT_MARGIN

    def heading(self, text: str, *, level: int) -> None:
        if level == 0:
            self._draw_wrapped(text, size=17, bold=True, leading=22, gap_after=8)
            return
        self._draw_wrapped(text, size=13, bold=True, leading=17, gap_before=8, gap_after=4)

    def paragraph(self, text: str, *, size: int = 10, indent: int = 0) -> None:
        self._draw_wrapped(text, size=size, indent=indent, leading=13, gap_after=2)

    def bullet(self, text: str, *, indent: int = 0) -> None:
        self._draw_wrapped(f"- {text}", size=10, indent=indent * 14, leading=13, gap_after=2)

    def block(self, block: dict[str, Any]) -> None:
        block_type = block.get("type")
        if block_type == "table":
            self.table(block)
        elif block_type == "bullet":
            self.bullet(_clean_text(block.get("text", "")), indent=int(block.get("indent", 0)))
        else:
            self.paragraph(_clean_text(block.get("text", "")))

    def table(self, block: dict[str, Any]) -> None:
        rows = block.get("rows", [])
        if not rows:
            self.paragraph(_clean_text(block.get("empty_text", "")))
            return
        headers = [_clean_text(value) for value in block.get("headers", [])]
        all_rows = [headers, *[[_clean_text(value) for value in row] for row in rows]]
        column_count = max(len(headers), max((len(row) for row in all_rows), default=0), 1)
        column_widths = _table_column_widths(headers, column_count, self.max_width)
        for row_index, row in enumerate(all_rows):
            self._table_row(row, column_widths, header=row_index == 0)
        self.y -= 4

    def _table_row(
        self,
        row: list[str],
        column_widths: list[float],
        *,
        header: bool,
    ) -> None:
        font_size = 8 if header else 7
        leading = 10 if header else 9
        font_name = _font_for_text(" ".join(row), bold=header)
        wrapped_cells: list[list[str]] = []
        for column_index, column_width in enumerate(column_widths):
            cell = row[column_index] if column_index < len(row) else ""
            wrapped_cells.append(
                _wrap_text(_bound_cell_text(cell), font_name, font_size, column_width - 4)
            )
        row_lines = max((len(lines) for lines in wrapped_cells), default=1)
        self._ensure_space(row_lines * leading + 2)
        start_y = self.y
        x = LEFT_MARGIN
        for column_width, lines in zip(column_widths, wrapped_cells, strict=False):
            for line_index, line in enumerate(lines):
                self.pdf.setFont(font_name, font_size)
                self.pdf.drawString(x, start_y - (line_index * leading), line)
            x += column_width
        self.y -= row_lines * leading + 2

    def _draw_wrapped(
        self,
        text: str,
        *,
        size: int,
        leading: int,
        bold: bool = False,
        indent: int = 0,
        gap_before: int = 0,
        gap_after: int = 0,
    ) -> None:
        self.y -= gap_before
        font_name = _font_for_text(text, bold=bold)
        available_width = self.max_width - indent
        for line in _wrap_text(text, font_name, size, available_width):
            self._ensure_space(leading)
            self.pdf.setFont(font_name, size)
            self.pdf.drawString(LEFT_MARGIN + indent, self.y, line)
            self.y -= leading
        self.y -= gap_after

    def _ensure_space(self, needed: int) -> None:
        if self.y - needed >= BOTTOM_MARGIN:
            return
        self.pdf.showPage()
        self.y = PAGE_HEIGHT - TOP_MARGIN


def _register_fonts() -> None:
    registered = pdfmetrics.getRegisteredFontNames()
    if CJK_FONT not in registered:
        pdfmetrics.registerFont(UnicodeCIDFont(CJK_FONT))


def _font_for_text(text: str, *, bold: bool) -> str:
    if _contains_non_ascii(text):
        return CJK_FONT
    return BOLD_FONT if bold else BODY_FONT


def _contains_non_ascii(text: str) -> bool:
    return any(ord(char) > 127 for char in text)


def _clean_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.replace("`", "")
    text = text.replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", text).strip()


def _bound_cell_text(text: str, *, max_chars: int = 96) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[: max_chars - 14]}...[truncated]"


def _table_column_widths(headers: list[str], column_count: int, max_width: float) -> list[float]:
    if column_count == 5 and "SHA256" in headers:
        return [
            max_width * 0.15,
            max_width * 0.12,
            max_width * 0.11,
            max_width * 0.50,
            max_width * 0.12,
        ]
    return [max_width / column_count for _ in range(column_count)]


def _wrap_text(text: str, font_name: str, size: int, max_width: float) -> list[str]:
    if not text:
        return [""]
    words = text.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if pdfmetrics.stringWidth(candidate, font_name, size) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
        split_word = _split_long_token(word, font_name, size, max_width)
        lines.extend(split_word[:-1])
        current = split_word[-1] if split_word else ""
    if current:
        lines.append(current)
    return lines or [text]


def _split_long_token(token: str, font_name: str, size: int, max_width: float) -> list[str]:
    parts: list[str] = []
    current = ""
    for char in token:
        candidate = current + char
        if not current or pdfmetrics.stringWidth(candidate, font_name, size) <= max_width:
            current = candidate
            continue
        parts.append(current)
        current = char
    if current:
        parts.append(current)
    return parts
