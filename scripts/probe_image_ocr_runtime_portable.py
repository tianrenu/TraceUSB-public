from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4


sys.dont_write_bytecode = True

_SMOKE_PATH = Path(__file__).resolve().with_name("smoke_portable.py")
_SMOKE_SPEC = importlib.util.spec_from_file_location(
    "traceusb_image_ocr_runtime_smoke_helpers",
    _SMOKE_PATH,
)
if _SMOKE_SPEC is None or _SMOKE_SPEC.loader is None:
    raise RuntimeError("Could not load portable smoke helpers.")
_SMOKE = importlib.util.module_from_spec(_SMOKE_SPEC)
_SMOKE_SPEC.loader.exec_module(_SMOKE)

prepare_smoke_case_target = _SMOKE.prepare_smoke_case_target
remove_smoke_case = _SMOKE.remove_smoke_case
verify_package_manifest_before_smoke = _SMOKE.verify_package_manifest_before_smoke

DEFAULT_CASE_ID = "CASE-20260730-PORTABLE-IMAGE-OCR"
RUNTIME_INSTANCE_ID = "RUNTIME-PORTABLE-IMAGE-OCR-PROBE"
SYNTHETIC_SECRET = "image-ocr-probe-secret-must-not-leak"
RAW_ONLY_SENTINEL = b"TRACEUSB_IMAGE_OCR_RAW_ONLY_SENTINEL"

_FIXTURE_SCRIPT = r"""
param(
    [Parameter(Mandatory = $true)]
    [string]$OutputDirectory
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$bitmap = New-Object System.Drawing.Bitmap 2200, 1200
try {
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.Clear([System.Drawing.Color]::White)
        $graphics.TextRenderingHint =
            [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $cjkFont = New-Object System.Drawing.Font(
            'Microsoft YaHei UI',
            56,
            [System.Drawing.FontStyle]::Bold,
            [System.Drawing.GraphicsUnit]::Pixel
        )
        $arialFont = New-Object System.Drawing.Font(
            'Arial',
            56,
            [System.Drawing.FontStyle]::Regular,
            [System.Drawing.GraphicsUnit]::Pixel
        )
        $segoeFont = New-Object System.Drawing.Font(
            'Segoe UI',
            56,
            [System.Drawing.FontStyle]::Regular,
            [System.Drawing.GraphicsUnit]::Pixel
        )
        $tahomaFont = New-Object System.Drawing.Font(
            'Tahoma',
            56,
            [System.Drawing.FontStyle]::Regular,
            [System.Drawing.GraphicsUnit]::Pixel
        )
        try {
            $lines = @(
                'IPv4 203.0.113.23',
                'URL http://203.0.113.23/path',
                'IP=203.0.113.23',
                '203.0.113.23',
                'Domain c2.example.test'
            )
            $fontRows = @(
                [pscustomobject]@{ Label = 'Segoe UI'; Font = $segoeFont },
                [pscustomobject]@{ Label = 'Arial'; Font = $arialFont },
                [pscustomobject]@{ Label = 'Tahoma'; Font = $tahomaFont }
            )
            $y = 20
            foreach ($fontRow in $fontRows) {
                foreach ($line in $lines) {
                    $graphics.DrawString(
                        ($fontRow.Label + ' ' + $line),
                        $fontRow.Font,
                        [System.Drawing.Brushes]::Black,
                        20,
                        $y
                    )
                    $y += 65
                }
            }
            $cjk = 'TraceUSB ' +
                [string][char]0x8C03 +
                [string][char]0x67E5 +
                [string][char]0x53D6 +
                [string][char]0x8BC1 +
                ' OCR'
            $graphics.DrawString(
                $cjk,
                $cjkFont,
                [System.Drawing.Brushes]::Black,
                40,
                1030
            )
            $bitmap.Save(
                (Join-Path $OutputDirectory 'synthetic-screen.png'),
                [System.Drawing.Imaging.ImageFormat]::Png
            )
            $bitmap.Save(
                (Join-Path $OutputDirectory 'synthetic-screen.jpg'),
                [System.Drawing.Imaging.ImageFormat]::Jpeg
            )
        }
        finally {
            $cjkFont.Dispose()
            $arialFont.Dispose()
            $segoeFont.Dispose()
            $tahomaFont.Dispose()
        }
    }
    finally {
        $graphics.Dispose()
    }
}
finally {
    $bitmap.Dispose()
}
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the Windows-only durable MCP Runtime image OCR probe "
            "against a TraceUSB source or packaged home."
        )
    )
    parser.add_argument(
        "--home",
        default="dist/TraceUSB-portable",
        help="TraceUSB source or portable root directory.",
    )
    parser.add_argument(
        "--case-id",
        default=DEFAULT_CASE_ID,
        help="Fresh synthetic Case ID owned by this probe.",
    )
    parser.add_argument(
        "--backend-root",
        default=None,
        help=(
            "Optional backend directory for a source-tree probe. Defaults to "
            "<home>/backend."
        ),
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the synthetic Case and imported fixture Evidence.",
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help="Skip strict package-manifest verification for a source-tree probe.",
    )
    return parser


def _print_results(results: dict[str, Any]) -> None:
    for key, value in results.items():
        print(f"{key}={value}")


def _runtime_metadata(call_id: str) -> dict[str, Any]:
    return {
        "threadId": "thread-portable-image-ocr",
        "x-codex-turn-metadata": {
            "thread_id": "thread-portable-image-ocr",
            "turn_id": "turn-portable-image-ocr",
        },
        "traceusb/runtimeCallId": call_id,
    }


def _powershell_executable() -> Path:
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows")).resolve()
    executable = (
        system_root
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    ).resolve()
    if not executable.is_file():
        raise FileNotFoundError("Windows PowerShell 5.1 was not found.")
    if os.path.commonpath((str(system_root), str(executable))) != str(system_root):
        raise RuntimeError("Windows PowerShell resolved outside SystemRoot.")
    return executable


def _generate_fixtures(temp_root: Path) -> tuple[Path, Path]:
    script_path = temp_root / "generate-image-ocr-fixtures.ps1"
    script_path.write_text(_FIXTURE_SCRIPT, encoding="utf-8-sig", newline="\r\n")
    environment = {
        "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
        "WINDIR": os.environ.get("WINDIR", r"C:\Windows"),
        "TEMP": str(temp_root),
        "TMP": str(temp_root),
    }
    completed = subprocess.run(
        [
            str(_powershell_executable()),
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-OutputDirectory",
            str(temp_root),
        ],
        cwd=temp_root,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError("Synthetic PNG/JPEG fixture generation failed.")
    png_path = temp_root / "synthetic-screen.png"
    jpeg_path = temp_root / "synthetic-screen.jpg"
    for path in (png_path, jpeg_path):
        if not path.is_file() or path.stat().st_size <= 0:
            raise RuntimeError("Synthetic image fixture was not generated.")
        with path.open("ab") as stream:
            stream.write(b"\n" + RAW_ONLY_SENTINEL + b"\n")
    return png_path, jpeg_path


def _valid_word_rectangles(details: dict[str, Any]) -> bool:
    image = details.get("image")
    lines = details.get("lines")
    if type(image) is not dict or type(lines) is not list or not lines:
        return False
    width = image.get("width")
    height = image.get("height")
    if type(width) is not int or type(height) is not int:
        return False
    word_count = 0
    for line in lines:
        if type(line) is not dict:
            return False
        words = line.get("words")
        if type(words) is not list:
            return False
        for word in words:
            if type(word) is not dict or type(word.get("region")) is not dict:
                return False
            region = word["region"]
            values = [
                region.get("x"),
                region.get("y"),
                region.get("width"),
                region.get("height"),
            ]
            if not all(
                type(value) in {int, float}
                and not isinstance(value, bool)
                and math.isfinite(float(value))
                for value in values
            ):
                return False
            x, y, region_width, region_height = map(float, values)
            if (
                x < 0
                or y < 0
                or region_width < 0
                or region_height < 0
                or x + region_width > width + 0.01
                or y + region_height > height + 0.01
            ):
                return False
            word_count += 1
    return word_count > 0


def _completed_image_result(
    outcome: Any,
    *,
    evidence_id: str,
    expected_format: str,
    schema: str,
    script_sha256: str,
) -> bool:
    details = outcome.details
    image = details.get("image", {})
    engine = details.get("engine", {})
    coverage = details.get("coverage", {})
    return (
        outcome.status.value == "completed"
        and details.get("schema_version") == schema
        and outcome.evidence_refs == [evidence_id]
        and image.get("format") == expected_format
        and image.get("width") == 2200
        and image.get("height") == 1200
        and image.get("pixel_count") == 2_640_000
        and engine.get("name") == "windows_media_ocr"
        and bool(engine.get("recognizer_language"))
        and bool(engine.get("available_recognizer_languages"))
        and engine.get("script_sha256") == script_sha256
        and engine.get("job_object_used") is True
        and details.get("text_observed") is True
        and details.get("returned_line_count", 0) > 0
        and details.get("returned_word_count", 0) > 0
        and _valid_word_rectangles(details)
        and coverage.get("source_evidence_verified_before") is True
        and coverage.get("source_evidence_verified_after") is True
        and coverage.get("network_used") is False
        and coverage.get("language_or_model_downloaded") is False
        and coverage.get("raw_image_returned") is False
        and details.get("raw_image_not_returned") is True
        and details.get("host_path_not_returned") is True
        and details.get("confirmed_fact") is False
        and details.get("malware_confirmed") is False
        and details.get("host_infection_confirmed") is False
        and details.get("incident_attribution") is False
        and outcome.side_effects.executes_command is True
        and outcome.side_effects.writes_case_db is False
        and outcome.side_effects.writes_files is False
        and outcome.side_effects.writes_audit is False
    )


def main() -> int:
    args = build_parser().parse_args()
    home = Path(args.home).resolve()
    if not home.is_dir():
        raise FileNotFoundError(f"TraceUSB home not found: {home}")
    backend_root = (
        Path(args.backend_root).resolve()
        if args.backend_root
        else home / "backend"
    )
    if not backend_root.joinpath("app").is_dir():
        raise FileNotFoundError(f"TraceUSB backend not found: {backend_root}")

    if not args.skip_manifest_verify:
        manifest = verify_package_manifest_before_smoke(home)
        if not manifest["manifest_verified"]:
            _print_results(manifest)
            return 1

    results: dict[str, Any] = {
        "image_ocr_probe_windows": os.name == "nt",
        "image_ocr_tool_boundary_exact_42": False,
        "image_ocr_png_completed": False,
        "image_ocr_jpeg_completed": False,
        "image_ocr_chinese_english_observed": False,
        "image_ocr_ipv4_domain_candidates_observed": False,
        "image_ocr_word_rectangles_bounded": False,
        "image_ocr_durable_replay_without_engine_rerun": False,
        "image_ocr_tamper_new_call_fail_closed": False,
        "image_ocr_source_type_fail_closed": False,
        "image_ocr_projection_secret_path_raw_safe": False,
        "image_ocr_no_fact_or_case_domain_writes": False,
        "image_ocr_scratch_cleanup": False,
        "image_ocr_cleanup_owned_case": not args.keep_case,
        "image_ocr_fixtures_local_only": True,
    }
    if os.name != "nt":
        results["image_ocr_portable_probe_pass"] = False
        _print_results(results)
        return 1

    prepare_smoke_case_target(home, args.case_id)
    case_owned = True
    sys.path.insert(0, str(backend_root))
    temp_dir = TemporaryDirectory(prefix="traceusb-image-ocr-probe-")
    temp_root = Path(temp_dir.name)

    original_key = os.environ.get("MiniMax_API_KEY")
    original_analyze = None
    tampered_path: Path | None = None
    original_image_bytes: bytes | None = None
    os.environ["MiniMax_API_KEY"] = SYNTHETIC_SECRET
    try:
        png_source, jpeg_source = _generate_fixtures(temp_root)

        from app.application.agent_runtime import (
            TRACEUSB_DOMAIN_MCP_TOOL_ORDER,
            TurnStarted,
        )
        from app.core.config import get_minimax_api_key_values
        from app.core.paths import RuntimePaths
        from app.domain.investigation_runs import CreateRuntimeRun, ToolCallStatus
        from app.services import investigation_tools as investigation_tools_module
        from app.services.agent_mcp_sessions import AgentMcpSessionRegistry
        from app.services.agent_mcp_tools import (
            AgentMcpToolBridge,
            TraceUSBToolOutcomeV1,
        )
        from app.services.case_read import (
            list_audit_events,
            list_commands,
            list_evidence,
            list_tasks,
            read_graph,
        )
        from app.services.cases import create_case_workspace
        from app.services.image_ocr_profile import (
            IMAGE_OCR_ANALYSIS_SCHEMA,
            IMAGE_OCR_SCRIPT_SHA256,
        )
        from app.services.investigation_store import SQLiteRuntimeProjectionStore
        from app.services.investigation_tools import InvestigationToolRegistry
        from app.services.log_import import import_evidence_path
        from app.services.runtime_event_projector import RuntimeEventProjector

        runtime = RuntimePaths.from_home(home)
        create_case_workspace(
            runtime,
            args.case_id,
            "Portable Image OCR Probe",
            "TraceUSB Local Synthetic Lab",
        )
        png = import_evidence_path(
            runtime,
            args.case_id,
            png_source,
            "image_file",
        )
        jpeg = import_evidence_path(
            runtime,
            args.case_id,
            jpeg_source,
            "image_file",
        )
        wrong_source = temp_root / "wrong-source.log"
        wrong_source.write_text("synthetic local log fixture\n", encoding="utf-8")
        wrong = import_evidence_path(
            runtime,
            args.case_id,
            wrong_source,
            "web_log",
        )

        engine_calls: list[str] = []
        original_analyze = investigation_tools_module.analyze_image_ocr_scoped

        def observed_analyze(*call_args, **call_kwargs):
            engine_calls.append(str(call_kwargs.get("evidence_id") or ""))
            return original_analyze(*call_args, **call_kwargs)

        investigation_tools_module.analyze_image_ocr_scoped = observed_analyze

        registry = InvestigationToolRegistry(runtime)
        manifest_names = [item.name for item in registry.manifest()]
        results["image_ocr_tool_boundary_exact_42"] = (
            manifest_names == list(TRACEUSB_DOMAIN_MCP_TOOL_ORDER)
            and len(manifest_names) == 42
            and len(set(manifest_names)) == 42
            and "registry_hive_analyze" in manifest_names
            and "yara_x_scan" in manifest_names
            and manifest_names[-6:]
            == [
                "windows_host_collect",
                "windows_persistence_collect",
                "windows_authenticode_analyze",
                "image_ocr_analyze",
                "registry_hive_analyze",
                "yara_x_scan",
            ]
        )

        store = SQLiteRuntimeProjectionStore(runtime)
        run = store.create_runtime_run(
            CreateRuntimeRun(
                case_id=args.case_id,
                goal="OCR local PNG and JPEG fixtures without network access.",
            )
        )
        lease = store.acquire_runtime_owner(
            args.case_id,
            run.run_id,
            str(uuid4()),
            owner_observed_pid=os.getpid(),
        )
        projector = RuntimeEventProjector(
            runtime,
            store,
            registry,
            case_id=args.case_id,
            run_id=run.run_id,
            owner_instance_id=lease.owner_instance_id,
            owner_generation=lease.owner_generation,
            user_message="Analyze local PNG and JPEG Evidence with Windows OCR.",
        )
        projector.project(
            TurnStarted(
                thread_id="thread-portable-image-ocr",
                turn_id="turn-portable-image-ocr",
                status="inProgress",
            )
        )
        sessions = AgentMcpSessionRegistry()
        grant = sessions.issue(
            case_id=args.case_id,
            run_id=run.run_id,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            allowed_tools=set(TRACEUSB_DOMAIN_MCP_TOOL_ORDER),
            ttl_seconds=300,
        )
        bridge = AgentMcpToolBridge(
            runtime,
            sessions,
            tool_registry=registry,
            runtime_projector=projector,
        )

        evidence_before = list_evidence(runtime, args.case_id)
        audits_before = list_audit_events(runtime, args.case_id)
        commands_before = list_commands(runtime, args.case_id)
        tasks_before = list_tasks(runtime, args.case_id)
        graph_before = read_graph(runtime, args.case_id)

        png_metadata = _runtime_metadata("call-portable-image-ocr-png")
        png_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="image_ocr_analyze",
            arguments={"evidence_id": png.evidence_id},
            runtime_metadata=png_metadata,
        )
        png_structured = bridge.structured_outcome(
            "image_ocr_analyze",
            png_outcome,
        )
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(png_structured, ensure_ascii=False),
            strict=True,
        )
        results["image_ocr_png_completed"] = _completed_image_result(
            png_outcome,
            evidence_id=png.evidence_id,
            expected_format="png",
            schema=IMAGE_OCR_ANALYSIS_SCHEMA,
            script_sha256=IMAGE_OCR_SCRIPT_SHA256,
        )

        jpeg_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="image_ocr_analyze",
            arguments={"evidence_id": jpeg.evidence_id},
            runtime_metadata=_runtime_metadata("call-portable-image-ocr-jpeg"),
        )
        jpeg_structured = bridge.structured_outcome(
            "image_ocr_analyze",
            jpeg_outcome,
        )
        TraceUSBToolOutcomeV1.model_validate_json(
            json.dumps(jpeg_structured, ensure_ascii=False),
            strict=True,
        )
        results["image_ocr_jpeg_completed"] = _completed_image_result(
            jpeg_outcome,
            evidence_id=jpeg.evidence_id,
            expected_format="jpeg",
            schema=IMAGE_OCR_ANALYSIS_SCHEMA,
            script_sha256=IMAGE_OCR_SCRIPT_SHA256,
        )

        completed_details = [png_outcome.details, jpeg_outcome.details]
        observed_text = "\n".join(
            "".join(details.get("text_chunks", []))
            for details in completed_details
        )
        results["image_ocr_chinese_english_observed"] = (
            "traceusb" in observed_text.lower()
            and any("\u4e00" <= character <= "\u9fff" for character in observed_text)
        )
        candidate_pairs = {
            (candidate.get("kind"), candidate.get("value"))
            for details in completed_details
            for candidate in details.get("ioc_candidates", [])
            if type(candidate) is dict
        }
        results["image_ocr_ipv4_domain_candidates_observed"] = (
            ("ipv4", "203.0.113.23") in candidate_pairs
            and ("domain", "c2.example.test") in candidate_pairs
        )
        results["image_ocr_word_rectangles_bounded"] = all(
            _valid_word_rectangles(details) for details in completed_details
        )

        png_record = next(
            item
            for item in evidence_before
            if item["evidence_id"] == png.evidence_id
        )
        tampered_path = runtime.abs_from_rel(png_record["stored_rel_path"])
        original_image_bytes = tampered_path.read_bytes()
        changed = bytearray(original_image_bytes)
        changed[-1] ^= 0x01
        tampered_path.write_bytes(changed)
        calls_before_replay = list(engine_calls)
        replay = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="image_ocr_analyze",
            arguments={"evidence_id": png.evidence_id},
            runtime_metadata=png_metadata,
        )
        results["image_ocr_durable_replay_without_engine_rerun"] = (
            replay == png_outcome and engine_calls == calls_before_replay
        )

        rejected = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="image_ocr_analyze",
            arguments={"evidence_id": png.evidence_id},
            runtime_metadata=_runtime_metadata(
                "call-portable-image-ocr-tampered-new"
            ),
        )
        results["image_ocr_tamper_new_call_fail_closed"] = (
            rejected.status is ToolCallStatus.FAILED
            and rejected.error_code == "image_ocr_evidence_invalid"
            and rejected.details.get("partial_result_returned") is False
            and rejected.details.get("confirmed_fact") is False
            and engine_calls == calls_before_replay
        )
        tampered_path.write_bytes(original_image_bytes)
        tampered_path = None
        original_image_bytes = None

        wrong_outcome = bridge.call_tool(
            grant.capability,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
            tool_name="image_ocr_analyze",
            arguments={"evidence_id": wrong.evidence_id},
            runtime_metadata=_runtime_metadata(
                "call-portable-image-ocr-wrong-source"
            ),
        )
        results["image_ocr_source_type_fail_closed"] = (
            wrong_outcome.status is ToolCallStatus.FAILED
            and wrong_outcome.error_code == "image_ocr_source_type_invalid"
            and wrong_outcome.details.get("consumed_evidence_ids") == []
            and wrong_outcome.details.get("partial_result_returned") is False
            and len(engine_calls) == 2
        )

        serialized = json.dumps(
            [png_structured, jpeg_structured],
            ensure_ascii=False,
            sort_keys=True,
        )
        known_secrets = (
            grant.capability,
            SYNTHETIC_SECRET,
            *get_minimax_api_key_values(runtime.config_dir),
        )
        results["image_ocr_projection_secret_path_raw_safe"] = (
            not any(value and value in serialized for value in known_secrets)
            and str(home) not in serialized
            and str(temp_root) not in serialized
            and RAW_ONLY_SENTINEL.decode("ascii") not in serialized
            and png_source.name not in serialized
            and jpeg_source.name not in serialized
            and "stored_abs_path" not in serialized
            and "stored_rel_path" not in serialized
            and "TargetPath" not in serialized
            and '"raw_image":' not in serialized
            and png_outcome.details.get("raw_image_not_returned") is True
            and png_outcome.details.get("host_path_not_returned") is True
        )
        results["image_ocr_no_fact_or_case_domain_writes"] = (
            list_evidence(runtime, args.case_id) == evidence_before
            and list_audit_events(runtime, args.case_id) == audits_before
            and list_commands(runtime, args.case_id) == commands_before
            and list_tasks(runtime, args.case_id) == tasks_before
            and read_graph(runtime, args.case_id) == graph_before
            and all(
                details.get("advisory_only") is True
                and details.get("confirmed_fact") is False
                and details.get("ocr_text_is_not_original_image_fact") is True
                and details.get("ioc_candidates_are_ocr_derived") is True
                and details.get("zero_text_is_not_absence_proof") is True
                for details in completed_details
            )
        )
        results["image_ocr_scratch_cleanup"] = not (
            runtime.traceusb_home / "_rt" / "image-ocr"
        ).exists()

        required_keys = (
            "image_ocr_probe_windows",
            "image_ocr_tool_boundary_exact_42",
            "image_ocr_png_completed",
            "image_ocr_jpeg_completed",
            "image_ocr_chinese_english_observed",
            "image_ocr_ipv4_domain_candidates_observed",
            "image_ocr_word_rectangles_bounded",
            "image_ocr_durable_replay_without_engine_rerun",
            "image_ocr_tamper_new_call_fail_closed",
            "image_ocr_source_type_fail_closed",
            "image_ocr_projection_secret_path_raw_safe",
            "image_ocr_no_fact_or_case_domain_writes",
            "image_ocr_scratch_cleanup",
            "image_ocr_cleanup_owned_case",
        )
        results["image_ocr_portable_probe_pass"] = all(
            results[key] is True for key in required_keys
        )
        _print_results(results)
        return 0 if results["image_ocr_portable_probe_pass"] else 1
    except Exception as exc:  # pragma: no cover - probe diagnostic
        results["image_ocr_probe_error_type"] = type(exc).__name__
        results["image_ocr_portable_probe_pass"] = False
        _print_results(results)
        return 1
    finally:
        if original_analyze is not None:
            try:
                from app.services import investigation_tools as investigation_tools_module

                investigation_tools_module.analyze_image_ocr_scoped = original_analyze
            except Exception:
                pass
        if tampered_path is not None and original_image_bytes is not None:
            tampered_path.write_bytes(original_image_bytes)
        if original_key is None:
            os.environ.pop("MiniMax_API_KEY", None)
        else:
            os.environ["MiniMax_API_KEY"] = original_key
        temp_dir.cleanup()
        if case_owned and not args.keep_case:
            remove_smoke_case(
                home,
                args.case_id,
                owned_by_this_run=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
