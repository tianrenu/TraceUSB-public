from __future__ import annotations

import json
from pathlib import Path
import struct
from threading import Event
from typing import Any

import pytest

from app.core.paths import RuntimePaths
from app.services.case_read import (
    list_audit_events,
    list_commands,
    list_evidence,
    list_tasks,
    read_graph,
)
from app.services.cases import create_case_workspace
from app.services.image_ocr_analysis import (
    ImageOcrAnalysisError,
    ImageOcrEvidenceInvalid,
)
import app.services.investigation_tools as investigation_tools_module
from app.services.investigation_tools import (
    InvestigationToolRegistry,
    ToolInputInvalid,
)
from app.services.log_import import import_evidence_path


CASE_ID = "CASE-20260730-IMAGE-OCR-TOOL"
RAW_MARKER = "TRACEUSB-IMAGE-OCR-RAW-MARKER"


def _runtime_with_image(tmp_path: Path) -> tuple[RuntimePaths, str]:
    runtime = RuntimePaths.from_home(tmp_path / "home")
    create_case_workspace(runtime, CASE_ID, "Image OCR Tool", "Synthetic")
    source = tmp_path / "screen.png"
    source.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">IIBBBBB", 1200, 360, 8, 2, 0, 0, 0)
        + RAW_MARKER.encode("ascii")
    )
    imported = import_evidence_path(
        runtime,
        CASE_ID,
        source,
        "image_file",
    )
    return runtime, imported.evidence_id


def _analysis_result(evidence_id: str) -> dict[str, Any]:
    region = {"x": 40.0, "y": 50.0, "width": 500.0, "height": 40.0}
    text = "TraceUSB IOC 203.0.113.23 c2.example.test"
    return {
        "schema_version": "traceusb.image_ocr_analysis.v1",
        "requested_evidence_ids": [evidence_id],
        "consumed_evidence_ids": [evidence_id],
        "source": {
            "evidence_id": evidence_id,
            "byte_size": 64,
            "sha256": "1" * 64,
        },
        "engine": {
            "name": "windows_media_ocr",
            "powershell_version": "5.1.26100.7462",
            "script_sha256": "2" * 64,
            "recognizer_language": "zh-Hans-CN",
            "available_recognizer_languages": ["zh-Hans-CN"],
            "max_image_dimension": 10_000,
            "job_object_used": True,
        },
        "observed_at": "2026-07-30T01:02:03+00:00",
        "image": {
            "format": "png",
            "width": 1200,
            "height": 360,
            "pixel_count": 432_000,
        },
        "text_chunks": [text],
        "text_observed": True,
        "text_character_count": len(text),
        "returned_text_character_count": len(text),
        "text_truncated": False,
        "text_angle_degrees": 0.0,
        "line_count": 1,
        "returned_line_count": 1,
        "lines_truncated": False,
        "word_count": 2,
        "returned_word_count": 2,
        "words_truncated": False,
        "lines": [
            {
                "line_index": 0,
                "text": text,
                "text_truncated": False,
                "region": region,
                "words": [
                    {
                        "word_index": 0,
                        "text": "203.0.113.23",
                        "region": {
                            "x": 230.0,
                            "y": 50.0,
                            "width": 150.0,
                            "height": 40.0,
                        },
                    },
                    {
                        "word_index": 1,
                        "text": "c2.example.test",
                        "region": {
                            "x": 390.0,
                            "y": 50.0,
                            "width": 150.0,
                            "height": 40.0,
                        },
                    },
                ],
            }
        ],
        "ioc_candidate_count": 2,
        "ioc_candidates": [
            {
                "candidate_id": "OCR-IOC-0001",
                "kind": "ipv4",
                "value": "203.0.113.23",
                "line_index": 0,
                "region": region,
                "ocr_derived": True,
                "confirmed_fact": False,
            },
            {
                "candidate_id": "OCR-IOC-0002",
                "kind": "domain",
                "value": "c2.example.test",
                "line_index": 0,
                "region": region,
                "ocr_derived": True,
                "confirmed_fact": False,
            },
        ],
        "coverage": {
            "source_evidence_verified_before": True,
            "source_evidence_verified_after": True,
            "format_scope": ["png", "jpeg"],
            "image_byte_limit": 32 * 1024 * 1024,
            "image_dimension_limit": 10_000,
            "image_pixel_limit": 40_000_000,
            "text_character_limit": 64_000,
            "line_limit": 100,
            "word_limit": 2_000,
            "line_word_limit": 100,
            "network_used": False,
            "language_or_model_downloaded": False,
            "raw_image_returned": False,
            "source_tool_call_id": "AGTC-IMAGE-OCR",
            "limitations": ["ocr_text_may_contain_character_and_line_errors"],
        },
        "limitations": [
            "ocr_text_may_contain_character_and_line_errors",
            "zero_text_is_not_proof_of_no_visible_text",
        ],
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "external_lookup_performed": False,
        "network_used": False,
        "raw_image_not_returned": True,
        "host_path_not_returned": True,
        "ocr_text_is_not_original_image_fact": True,
        "ioc_candidates_are_ocr_derived": True,
        "zero_text_is_not_absence_proof": True,
    }


def test_image_ocr_manifest_is_exact_evidence_only_command(tmp_path: Path):
    runtime, evidence_id = _runtime_with_image(tmp_path)
    registry = InvestigationToolRegistry(runtime)
    manifest = next(
        item for item in registry.manifest() if item.name == "image_ocr_analyze"
    )

    assert manifest.category.value == "command"
    assert manifest.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_command": True,
    }
    assert set(manifest.input_schema["properties"]) == {"evidence_id"}
    assert manifest.input_schema["required"] == ["evidence_id"]
    assert manifest.input_schema["additionalProperties"] is False
    registry.validate(
        "image_ocr_analyze",
        "1.0.0",
        {"evidence_id": evidence_id},
    )

    for invalid in (
        {},
        {"evidence_id": ""},
        {"evidence_id": f" {evidence_id}"},
        {"evidence_id": evidence_id, "path": r"C:\customer\screen.png"},
        {"evidence_id": evidence_id, "language": "en-US"},
        {"evidence_id": evidence_id, "decoder": "tesseract"},
        {"evidence_id": evidence_id, "crop": [0, 0, 100, 100]},
    ):
        with pytest.raises(ToolInputInvalid):
            registry.validate("image_ocr_analyze", "1.0.0", invalid)


def test_image_ocr_projects_bounded_advisory_result_and_no_domain_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, evidence_id = _runtime_with_image(tmp_path)
    before = {
        "evidence": list_evidence(runtime, CASE_ID),
        "tasks": list_tasks(runtime, CASE_ID),
        "graph": read_graph(runtime, CASE_ID),
        "audits": list_audit_events(runtime, CASE_ID),
        "commands": list_commands(runtime, CASE_ID),
        "tree": sorted(
            path.relative_to(runtime.case_dir(CASE_ID)).as_posix()
            for path in runtime.case_dir(CASE_ID).rglob("*")
        ),
    }
    captured: dict[str, Any] = {}

    def analyze(runtime_arg, case_id, **kwargs):
        captured["runtime"] = runtime_arg
        captured["case_id"] = case_id
        captured.update(kwargs)
        return _analysis_result(kwargs["evidence_id"])

    monkeypatch.setattr(
        investigation_tools_module,
        "analyze_image_ocr_scoped",
        analyze,
    )
    registry = InvestigationToolRegistry(runtime)
    cancellation = Event()
    outcome = registry.execute(
        "image_ocr_analyze",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "image_ocr_analyze",
            "1.0.0",
            {"evidence_id": evidence_id},
        ),
        runtime_tool_call_id="AGTC-IMAGE-OCR",
        tool_cancellation=cancellation,
    )

    assert outcome.status.value == "completed"
    assert outcome.side_effects.model_dump() == {
        "writes_case_db": False,
        "writes_files": False,
        "writes_audit": False,
        "calls_llm": False,
        "executes_command": True,
    }
    assert outcome.evidence_refs == [evidence_id]
    assert not outcome.artifact_refs
    assert not outcome.audit_refs
    assert outcome.details["content_type"] == "image_ocr_analysis"
    assert outcome.details["schema_version"] == (
        "traceusb.image_ocr_analysis.v1"
    )
    assert outcome.details["text_chunks"][0].startswith("TraceUSB IOC")
    assert outcome.details["lines"][0]["region"]["x"] == 40.0
    assert outcome.details["ioc_candidates"][0]["ocr_derived"] is True
    assert outcome.details["raw_image_not_returned"] is True
    assert outcome.details["host_path_not_returned"] is True
    assert outcome.details["confirmed_fact"] is False
    assert outcome.details["malware_confirmed"] is False
    assert outcome.details["host_infection_confirmed"] is False
    assert captured["runtime"] is runtime
    assert captured["case_id"] == CASE_ID
    assert captured["source_tool_call_id"] == "AGTC-IMAGE-OCR"
    assert captured["cancellation"] is cancellation
    serialized = json.dumps(outcome.model_dump(mode="json"), ensure_ascii=False)
    assert RAW_MARKER not in serialized
    assert str(tmp_path) not in serialized
    assert list_evidence(runtime, CASE_ID) == before["evidence"]
    assert list_tasks(runtime, CASE_ID) == before["tasks"]
    assert read_graph(runtime, CASE_ID) == before["graph"]
    assert list_audit_events(runtime, CASE_ID) == before["audits"]
    assert list_commands(runtime, CASE_ID) == before["commands"]
    assert sorted(
        path.relative_to(runtime.case_dir(CASE_ID)).as_posix()
        for path in runtime.case_dir(CASE_ID).rglob("*")
    ) == before["tree"]


def test_image_ocr_rejects_wrong_source_and_tampered_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    runtime, evidence_id = _runtime_with_image(tmp_path)
    generic = tmp_path / "sample.bin"
    generic.write_bytes(b"MZsynthetic")
    wrong_source = import_evidence_path(
        runtime,
        CASE_ID,
        generic,
        "file_sample",
    )
    calls = 0

    def should_not_run(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _analysis_result(evidence_id)

    monkeypatch.setattr(
        investigation_tools_module,
        "analyze_image_ocr_scoped",
        should_not_run,
    )
    registry = InvestigationToolRegistry(runtime)
    wrong = registry.execute(
        "image_ocr_analyze",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "image_ocr_analyze",
            "1.0.0",
            {"evidence_id": wrong_source.evidence_id},
        ),
        runtime_tool_call_id="AGTC-IMAGE-OCR-WRONG",
    )
    assert wrong.status.value == "failed"
    assert wrong.error_code == "image_ocr_source_type_invalid"
    assert wrong.details["partial_result_returned"] is False

    stored_rel = next(
        item["stored_rel_path"]
        for item in list_evidence(runtime, CASE_ID)
        if item["evidence_id"] == evidence_id
    )
    runtime.abs_from_rel(stored_rel).write_bytes(b"tampered")
    tampered = registry.execute(
        "image_ocr_analyze",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "image_ocr_analyze",
            "1.0.0",
            {"evidence_id": evidence_id},
        ),
        runtime_tool_call_id="AGTC-IMAGE-OCR-TAMPER",
    )
    assert tampered.status.value == "failed"
    assert tampered.error_code == "image_ocr_evidence_invalid"
    assert tampered.details["gate_warnings"]
    assert calls == 0


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (
            ImageOcrAnalysisError(
                "image_ocr_host_unsupported",
                "synthetic",
            ),
            "blocked",
        ),
        (
            ImageOcrAnalysisError(
                "image_ocr_engine_unavailable",
                "synthetic",
            ),
            "blocked",
        ),
        (
            ImageOcrAnalysisError(
                "image_ocr_language_unavailable",
                "synthetic",
                available_languages=["zh-Hans-CN"],
            ),
            "blocked",
        ),
        (
            ImageOcrAnalysisError(
                "image_ocr_cancelled",
                "synthetic",
                stdout_bytes=10,
            ),
            "cancelled",
        ),
        (
            ImageOcrAnalysisError(
                "image_ocr_timed_out",
                "synthetic",
                stderr_bytes=11,
            ),
            "timed_out",
        ),
        (
            ImageOcrAnalysisError(
                "image_ocr_output_invalid",
                "synthetic",
                stdout_bytes=12,
                stderr_bytes=13,
            ),
            "failed",
        ),
        (
            ImageOcrEvidenceInvalid(
                "image_ocr_evidence_changed",
                "synthetic",
                stdout_bytes=14,
            ),
            "failed",
        ),
    ],
)
def test_image_ocr_maps_controlled_failures_without_partial_observation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: ImageOcrAnalysisError,
    expected_status: str,
):
    runtime, evidence_id = _runtime_with_image(tmp_path)

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(
        investigation_tools_module,
        "analyze_image_ocr_scoped",
        fail,
    )
    registry = InvestigationToolRegistry(runtime)
    outcome = registry.execute(
        "image_ocr_analyze",
        "1.0.0",
        CASE_ID,
        registry.validate(
            "image_ocr_analyze",
            "1.0.0",
            {"evidence_id": evidence_id},
        ),
        runtime_tool_call_id="AGTC-IMAGE-OCR-FAILURE",
    )

    assert outcome.status.value == expected_status
    assert outcome.error_code == error.code
    assert outcome.details["content_type"] == "image_ocr_analysis_rejected"
    assert outcome.details["partial_result_returned"] is False
    assert "text_chunks" not in outcome.details
    assert "lines" not in outcome.details
    assert "ioc_candidates" not in outcome.details
    assert outcome.details["raw_image_not_returned"] is True
    assert outcome.details["host_path_not_returned"] is True
    assert outcome.details["confirmed_fact"] is False
    if error.code == "image_ocr_language_unavailable":
        assert outcome.details["available_recognizer_languages"] == [
            "zh-Hans-CN"
        ]
