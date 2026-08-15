from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CP_NS = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC_NS = "http://purl.org/dc/elements/1.1/"
DCTERMS_NS = "http://purl.org/dc/terms/"
DCTYPE_NS = "http://purl.org/dc/dcmitype/"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"


def write_docx_report(
    output_path: Path,
    report_model: dict[str, Any],
    *,
    created_at: datetime | None = None,
) -> None:
    created = created_at or datetime.now(timezone.utc)
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    created_text = created.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output_path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _content_types_xml())
        archive.writestr("_rels/.rels", _package_relationships_xml())
        archive.writestr("docProps/core.xml", _core_properties_xml(report_model, created_text))
        archive.writestr("docProps/app.xml", _app_properties_xml())
        archive.writestr("word/document.xml", _document_xml(report_model))
        archive.writestr("word/styles.xml", _styles_xml())


def _document_xml(report_model: dict[str, Any]) -> str:
    body_parts = [
        _paragraph(report_model.get("title", "TraceUSB 最终报告草稿"), style="Title")
    ]
    for section in report_model.get("sections", []):
        body_parts.append(_paragraph(section.get("heading", ""), style="Heading1"))
        for block in section.get("blocks", []):
            body_parts.append(_block_xml(block))

    body = "".join(body_parts)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}">'
        f"<w:body>{body}<w:sectPr>"
        '<w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
        'w:header="720" w:footer="720" w:gutter="0"/>'
        "</w:sectPr></w:body></w:document>"
    )


def _block_xml(block: dict[str, Any]) -> str:
    block_type = block.get("type")
    if block_type == "table":
        rows = block.get("rows", [])
        if not rows:
            return _paragraph(str(block.get("empty_text") or ""))
        return _table(block.get("headers", []), rows)
    if block_type == "bullet":
        return _paragraph(str(block.get("text") or ""), bullet=True, indent=int(block.get("indent", 0)))
    return _paragraph(str(block.get("text") or ""))


def _paragraph(text: str, *, style: str | None = None, bullet: bool = False, indent: int = 0) -> str:
    props: list[str] = []
    if style:
        props.append(f'<w:pStyle w:val="{_xml_attr(style)}"/>')
    if bullet:
        left = 720 + max(indent, 0) * 360
        props.append(f'<w:ind w:left="{left}" w:hanging="360"/>')
    prop_xml = f"<w:pPr>{''.join(props)}</w:pPr>" if props else ""
    return f"<w:p>{prop_xml}<w:r><w:t>{_xml_text(text)}</w:t></w:r></w:p>"


def _table(headers: list[Any], rows: list[list[Any]]) -> str:
    all_rows = [[str(value) for value in headers], *[[str(value) for value in row] for row in rows]]
    row_xml = "".join(_table_row(row) for row in all_rows)
    return (
        "<w:tbl>"
        "<w:tblPr>"
        '<w:tblW w:w="0" w:type="auto"/>'
        '<w:tblBorders>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        "</w:tblBorders>"
        "</w:tblPr>"
        f"{row_xml}"
        "</w:tbl>"
    )


def _table_row(values: list[str]) -> str:
    cells = "".join(
        f'<w:tc><w:tcPr><w:tcW w:w="2400" w:type="dxa"/></w:tcPr>'
        f"{_paragraph(value)}</w:tc>"
        for value in values
    )
    return f"<w:tr>{cells}</w:tr>"


def _content_types_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/docProps/core.xml" '
        'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        "</Types>"
    )


def _package_relationships_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{REL_NS}">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
        'Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" '
        'Target="docProps/app.xml"/>'
        "</Relationships>"
    )


def _core_properties_xml(report_model: dict[str, Any], created_text: str) -> str:
    title = str(report_model.get("title") or "TraceUSB 最终报告草稿")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<cp:coreProperties xmlns:cp="{CP_NS}" xmlns:dc="{DC_NS}" '
        f'xmlns:dcterms="{DCTERMS_NS}" xmlns:dcmitype="{DCTYPE_NS}" xmlns:xsi="{XSI_NS}">'
        f"<dc:title>{_xml_text(title)}</dc:title>"
        "<dc:creator>TraceUSB</dc:creator>"
        "<cp:lastModifiedBy>TraceUSB</cp:lastModifiedBy>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{created_text}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{created_text}</dcterms:modified>'
        "</cp:coreProperties>"
    )


def _app_properties_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
        'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        "<Application>TraceUSB</Application>"
        "</Properties>"
    )


def _styles_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{W_NS}">'
        '<w:style w:type="paragraph" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Title">'
        '<w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
        '<w:rPr><w:b/><w:sz w:val="32"/></w:rPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading1">'
        '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:spacing w:before="240" w:after="120"/></w:pPr>'
        '<w:rPr><w:b/><w:sz w:val="26"/></w:rPr>'
        "</w:style>"
        "</w:styles>"
    )


def _xml_text(value: str) -> str:
    return escape(value)


def _xml_attr(value: str) -> str:
    return escape(value, {'"': "&quot;"})
