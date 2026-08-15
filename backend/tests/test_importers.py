from pathlib import Path

from app.services.importers import build_raw_preview, detect_format, load_csv_rows, load_json, load_text
from app.services.ioc import extract_iocs, extract_ipv4s


REPO_ROOT = Path(__file__).resolve().parents[2]
SCENARIO = REPO_ROOT / "samples" / "scenarios" / "multi-hop-trace-001"


def test_boundary_firewall_fixture_loads():
    rows = load_csv_rows(SCENARIO / "02_boundary_firewall.csv")

    assert len(rows) == 4
    assert rows[0]["dst_ip"] == "203.0.113.23"


def test_bulletin_ioc_extraction():
    text = load_text(SCENARIO / "01_bulletin.txt")

    assert "203.0.113.23" in extract_ipv4s(text)
    assert "203.0.113.10" in extract_ipv4s(text)


def test_load_text_supports_utf8_bom(tmp_path):
    path = tmp_path / "bom.txt"
    path.write_bytes(b"\xef\xbb\xbfTraceUSB IOC 203.0.113.23")

    assert load_text(path) == "TraceUSB IOC 203.0.113.23"


def test_load_json_and_detect_format_for_json(tmp_path):
    path = tmp_path / "events.json"
    path.write_text('[{"src_ip":"10.1.1.7","dst_ip":"203.0.113.23"}]', encoding="utf-8")

    assert detect_format(path) == "json"
    assert load_json(path)[0]["dst_ip"] == "203.0.113.23"


def test_detect_format_recognizes_native_evtx_without_text_decode(tmp_path):
    path = tmp_path / "security.evtx"
    path.write_bytes(b"ElfFile\x00\xff\xfe")

    assert detect_format(path) == "evtx"


def test_detect_format_falls_back_to_content_when_extension_is_unknown(tmp_path):
    path = tmp_path / "evidence.export"
    path.write_text("event_time,src_ip,dst_ip\n2026-06-24T02:14:31Z,10.0.0.5,203.0.113.23\n", encoding="utf-8")

    assert detect_format(path) == "csv"


def test_build_raw_preview_truncates_csv_rows(tmp_path):
    path = tmp_path / "events.csv"
    path.write_text("src_ip,dst_ip\n10.0.0.1,203.0.113.23\n10.0.0.2,203.0.113.24\n", encoding="utf-8")

    preview = build_raw_preview(path, limit=1)

    assert preview["format"] == "csv"
    assert preview["row_count"] == 2
    assert preview["truncated"] is True
    assert preview["rows"] == [{"src_ip": "10.0.0.1", "dst_ip": "203.0.113.23"}]


def test_load_csv_rows_preserves_field_names_and_raw_strings():
    rows = load_csv_rows(SCENARIO / "02_boundary_firewall.csv")
    first = rows[0]

    assert "raw_message" in first
    assert isinstance(first["src_port"], str)
    assert first["src_port"] == "49812"
    assert "203.0.113.23" in first["raw_message"]


def test_extract_ipv4s_deduplicates_and_preserves_first_seen_order():
    text = "203.0.113.10 then 203.0.113.23 then 203.0.113.10 then 10.10.0.1"

    assert extract_ipv4s(text) == ["203.0.113.10", "203.0.113.23", "10.10.0.1"]


def test_extract_ipv4s_rejects_invalid_ipv4_candidates():
    text = "invalid 999.1.1.1 valid 192.168.50.23 invalid 1.2.3.256"

    assert extract_ipv4s(text) == ["192.168.50.23"]


def test_extract_ipv4s_respects_token_boundaries():
    text = "host192.0.2.4 suffix 192.0.2.4host valid 192.0.2.4"

    assert extract_ipv4s(text) == ["192.0.2.4"]


def test_extract_ipv4s_accepts_sentence_punctuation_without_prefix_match():
    text = (
        "Observed 203.0.113.23. "
        "Reject prefix extraction from 203.0.113.23.9 "
        "or 203.0.113.23.example."
    )

    assert extract_ipv4s(text) == ["203.0.113.23"]


def test_extract_iocs_returns_p0_ioc_types_with_deduped_values():
    text = """
    IOC 203.0.113.23 calls https://c2.example.net/dropper.exe and c2.example.net.
    Contact ir@example.org. MD5 d41d8cd98f00b204e9800998ecf8427e.
    Repeated 203.0.113.23 and https://c2.example.net/dropper.exe
    """

    result = extract_iocs(text)

    assert result["ipv4"] == ["203.0.113.23"]
    assert "c2.example.net" in result["domain"]
    assert result["url"] == ["https://c2.example.net/dropper.exe"]
    assert result["email"] == ["ir@example.org"]
    assert result["hash"] == ["d41d8cd98f00b204e9800998ecf8427e"]
