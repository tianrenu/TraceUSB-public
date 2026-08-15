from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

from app.core.paths import RuntimePaths
from app.services.audit import append_audit_event
from app.services.action_policy import verify_vetted_internal_collection
from app.services.case_read import CaseReadNotFound, list_evidence
from app.services.cases import safe_case_dir
from app.services.windows_events import (
    ABSOLUTE_MAX_EVENTS,
    DEFAULT_MAX_EVENTS,
    WINDOWS_EVENT_PARSER_NAME,
    WindowsEventEvidenceNotFound,
    WindowsEventParseError,
    analyze_windows_event_authentication_rows,
    normalize_windows_event_rows,
)


EVTX_CONVERTER_NAME = "windows_evtx_get_winevent_v2"
EVTX_CONVERSION_TIMEOUT_SECONDS = 60
CONVERSION_STDERR_SNIPPET_CHARS = 2000

EVTX_CONVERSION_SCRIPT = r"""
param([string]$EventPath, [int]$MaxEvents)
$ErrorActionPreference = 'Stop'
$AllowedEventDataNames = @(
  'TargetUserName',
  'TargetDomainName',
  'LogonType',
  'IpAddress',
  'IpPort',
  'WorkstationName',
  'AuthenticationPackageName',
  'Status',
  'SubStatus'
)
Get-WinEvent -Path $EventPath -MaxEvents $MaxEvents |
  ForEach-Object {
    $EventRecord = $_
    $EventData = [ordered]@{}
    $EventDataExtractionStatus = 'not_applicable'
    $IsAuthenticationEvent = (
      ($EventRecord.Id -eq 4624 -or $EventRecord.Id -eq 4625) -and
      [string]::Equals(
        [string]$EventRecord.ProviderName,
        'Microsoft-Windows-Security-Auditing',
        [System.StringComparison]::OrdinalIgnoreCase
      ) -and
      [string]::Equals(
        [string]$EventRecord.LogName,
        'Security',
        [System.StringComparison]::OrdinalIgnoreCase
      )
    )
    if ($IsAuthenticationEvent) {
      $EventDataExtractionStatus = 'missing'
      try {
        $EventXml = New-Object System.Xml.XmlDocument
        $EventXml.XmlResolver = $null
        $EventXml.LoadXml($EventRecord.ToXml())
        $DataNodes = $EventXml.SelectNodes(
          "/*[local-name()='Event']/*[local-name()='EventData']/*[local-name()='Data']"
        )
        foreach ($DataNode in $DataNodes) {
          $Name = [string]$DataNode.GetAttribute('Name')
          if ($AllowedEventDataNames -ccontains $Name) {
            $Value = [string]$DataNode.InnerText
            if ($EventData.Contains($Name)) {
              $Existing = $EventData[$Name]
              if ($Existing -is [System.Array]) {
                $EventData[$Name] = @($Existing) + @($Value)
              } else {
                $EventData[$Name] = @($Existing, $Value)
              }
            } else {
              $EventData[$Name] = $Value
            }
          }
        }
        if ($EventData.Count -gt 0) {
          $EventDataExtractionStatus = 'extracted'
        }
      } catch {
        $EventData = [ordered]@{}
        $EventDataExtractionStatus = 'failed'
      }
    }
    [pscustomobject]@{
      TimeCreated = $EventRecord.TimeCreated.ToUniversalTime().ToString('o')
      Id = $EventRecord.Id
      ProviderName = $EventRecord.ProviderName
      LevelDisplayName = $EventRecord.LevelDisplayName
      LogName = $EventRecord.LogName
      MachineName = $EventRecord.MachineName
      RecordId = $EventRecord.RecordId
      Message = $EventRecord.Message
      EventData = $EventData
      EventDataExtractionStatus = $EventDataExtractionStatus
    }
  } |
  ConvertTo-Json -Depth 6
"""


@dataclass(frozen=True)
class EvtxConversionResult:
    status: str
    rows: list[dict[str, Any]]
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0


EvtxConverterRunner = Callable[[Path, int], EvtxConversionResult]


def parse_evtx_event_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    *,
    max_events: int = DEFAULT_MAX_EVENTS,
    preview: bool = False,
    converter_runner: EvtxConverterRunner | None = None,
) -> dict[str, Any]:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir() or not (case_dir / "case.db").is_file():
        raise WindowsEventEvidenceNotFound(f"Case not found: {case_id}")

    safe_max_events = _normalize_max_events(max_events)
    evidence = _find_evidence(runtime, case_id, evidence_id)
    source_path = Path(str(evidence["stored_abs_path"]))
    if not source_path.is_file():
        raise WindowsEventEvidenceNotFound(f"Evidence file not found: {evidence_id}")
    if source_path.suffix.lower() != ".evtx":
        raise WindowsEventParseError("parse-evtx requires a native .evtx Evidence file.")
    if evidence.get("source_type") != "windows_event_log":
        raise WindowsEventParseError(
            "parse-evtx requires source_type=windows_event_log Evidence."
        )

    runner = converter_runner or _run_get_winevent_converter
    conversion = _run_conversion(runner, source_path, safe_max_events)
    if conversion.status != "converted":
        return {
            "case_id": case_id,
            "evidence_id": evidence_id,
            "status": "conversion_failed",
            "conversion": {
                "status": conversion.status,
                "event_count": 0,
                "abs_path": "",
                "rel_path": "",
                "sha256": "",
                "exit_code": conversion.exit_code,
                "stderr_snippet": _snippet(conversion.stderr),
            },
            "parse": None,
            "blockers": [
                {
                    "type": "evtx_conversion_failed",
                    "severity": "warning",
                    "message": _snippet(conversion.stderr)
                    or "EVTX conversion did not return converted rows.",
                }
            ],
        }

    converted_payload = {
        "case_id": case_id,
        "evidence_id": evidence_id,
        "converter_name": EVTX_CONVERTER_NAME,
        "converted_at": datetime.now(timezone.utc).isoformat(),
        "max_events": safe_max_events,
        "event_count": len(conversion.rows),
        "source_sha256": evidence["sha256"],
        "source_rel_path": evidence["stored_rel_path"],
        "source_abs_path": evidence["stored_abs_path"],
        "events": conversion.rows,
    }
    if preview:
        conversion_artifact = {
            "abs_path": "",
            "rel_path": "",
            "sha256": "",
        }
        conversion_audit = {"action_type": "", "audit_id": None}
    else:
        conversion_artifact = _write_json_artifact(
            runtime,
            case_dir,
            evidence_id,
            "evtx.converted",
            converted_payload,
        )
        conversion_audit_id = append_audit_event(
            case_dir,
            "windows_events.evtx_converted",
            {
                "case_id": case_id,
                "evidence_id": evidence_id,
                "converter_name": EVTX_CONVERTER_NAME,
                "event_count": len(conversion.rows),
                "max_events": safe_max_events,
                "source_sha256": evidence["sha256"],
                "abs_path": conversion_artifact["abs_path"],
                "rel_path": conversion_artifact["rel_path"],
                "sha256": conversion_artifact["sha256"],
            },
        )
        conversion_audit = {
            "action_type": "windows_events.evtx_converted",
            "audit_id": conversion_audit_id,
        }

    parsed = normalize_windows_event_rows(
        conversion.rows,
        case_id=case_id,
        evidence_id=evidence_id,
        max_events=safe_max_events,
    )
    parsed["authentication_analysis"] = analyze_windows_event_authentication_rows(
        conversion.rows,
        case_id=case_id,
        evidence_id=evidence_id,
        max_events=safe_max_events,
    )
    parsed["source_sha256"] = str(evidence["sha256"])
    parsed["source_rel_path"] = str(evidence["stored_rel_path"])
    parsed["source_abs_path"] = str(evidence["stored_abs_path"])
    parsed["status"] = _status_for_counts(
        parsed["event_count"], parsed["skipped_count"]
    )

    if preview:
        parsed["abs_path"] = ""
        parsed["rel_path"] = ""
        parsed["sha256"] = ""
        parsed["audit"] = {"action_type": "", "audit_id": None}
    else:
        parse_artifact = _write_json_artifact(
            runtime,
            case_dir,
            evidence_id,
            "events",
            parsed,
        )
        parsed.update(parse_artifact)
        parse_audit_id = append_audit_event(
            case_dir,
            "windows_events.parsed",
            {
                "case_id": case_id,
                "evidence_id": evidence_id,
                "event_count": parsed["event_count"],
                "skipped_count": parsed["skipped_count"],
                "truncated": parsed["truncated"],
                "parser_name": WINDOWS_EVENT_PARSER_NAME,
                "source_sha256": parsed["source_sha256"],
                "abs_path": parsed["abs_path"],
                "rel_path": parsed["rel_path"],
                "sha256": parsed["sha256"],
                "conversion_rel_path": conversion_artifact["rel_path"],
            },
        )
        parsed["audit"] = {
            "action_type": "windows_events.parsed",
            "audit_id": parse_audit_id,
        }

    return {
        "case_id": case_id,
        "evidence_id": evidence_id,
        "status": parsed["status"],
        "conversion": {
            "status": "converted",
            "event_count": len(conversion.rows),
            "abs_path": conversion_artifact["abs_path"],
            "rel_path": conversion_artifact["rel_path"],
            "sha256": conversion_artifact["sha256"],
            "exit_code": conversion.exit_code,
        },
        "parse": parsed,
        "audit": conversion_audit,
        "blockers": [],
    }


def _run_conversion(
    runner: EvtxConverterRunner, evtx_path: Path, max_events: int
) -> EvtxConversionResult:
    try:
        return runner(evtx_path, max_events)
    except Exception as exc:
        return EvtxConversionResult(
            status="conversion_failed",
            rows=[],
            stderr=str(exc),
            exit_code=1,
        )


def _run_get_winevent_converter(evtx_path: Path, max_events: int) -> EvtxConversionResult:
    if os.name != "nt":
        return EvtxConversionResult(
            status="conversion_unavailable",
            rows=[],
            stderr="Get-WinEvent conversion requires Windows.",
            exit_code=1,
        )

    verify_vetted_internal_collection(
        EVTX_CONVERTER_NAME,
        EVTX_CONVERSION_SCRIPT,
    )
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            f"& {{\n{EVTX_CONVERSION_SCRIPT}\n}}",
            str(evtx_path),
            str(max_events),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=EVTX_CONVERSION_TIMEOUT_SECONDS,
        check=False,
    )
    if completed.returncode != 0:
        return EvtxConversionResult(
            status="conversion_failed",
            rows=[],
            stdout=completed.stdout,
            stderr=completed.stderr,
            exit_code=completed.returncode,
        )
    rows = _rows_from_converter_stdout(completed.stdout)
    return EvtxConversionResult(
        status="converted",
        rows=rows,
        stdout=completed.stdout,
        stderr=completed.stderr,
        exit_code=completed.returncode,
    )


def _rows_from_converter_stdout(stdout: str) -> list[dict[str, Any]]:
    stripped = stdout.strip()
    if not stripped:
        return []
    parsed = json.loads(stripped)
    if isinstance(parsed, list):
        return [row for row in parsed if isinstance(row, dict)]
    if isinstance(parsed, dict):
        return [parsed]
    raise WindowsEventParseError("EVTX converter returned unsupported JSON output.")


def _find_evidence(runtime: RuntimePaths, case_id: str, evidence_id: str) -> dict[str, Any]:
    try:
        evidence_items = list_evidence(runtime, case_id)
    except CaseReadNotFound as exc:
        raise WindowsEventEvidenceNotFound(str(exc)) from exc
    for item in evidence_items:
        if item["evidence_id"] == evidence_id:
            return item
    raise WindowsEventEvidenceNotFound(f"Evidence not found in case: {evidence_id}")


def _write_json_artifact(
    runtime: RuntimePaths,
    case_dir: Path,
    evidence_id: str,
    suffix: str,
    payload: dict[str, Any],
) -> dict[str, str]:
    output_dir = case_dir / "derived" / "events"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = (output_dir / f"{evidence_id}.{suffix}.json").resolve()
    artifact_payload = {
        **payload,
        "abs_path": str(output_path),
        "rel_path": runtime.rel_to_home(output_path).as_posix(),
    }
    output_path.write_text(
        json.dumps(artifact_payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )
    digest = sha256(output_path.read_bytes()).hexdigest()
    return {
        "abs_path": str(output_path),
        "rel_path": runtime.rel_to_home(output_path).as_posix(),
        "sha256": digest,
    }


def _normalize_max_events(value: int) -> int:
    if value < 1:
        raise WindowsEventParseError("max_events must be positive.")
    return min(value, ABSOLUTE_MAX_EVENTS)


def _status_for_counts(event_count: int, skipped_count: int) -> str:
    if event_count == 0:
        return "parsed_empty"
    if skipped_count:
        return "parsed_with_warnings"
    return "parsed"


def _snippet(value: str) -> str:
    return value[:CONVERSION_STDERR_SNIPPET_CHARS]
