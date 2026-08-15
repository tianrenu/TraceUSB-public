# Native EVTX Parser v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let TraceUSB parse native `.evtx` Evidence on Windows by converting it with OS-native PowerShell `Get-WinEvent`, then reusing the existing event-level Timeline parser.

**Architecture:** Add a focused EVTX conversion/orchestration service that writes a derived conversion JSON artifact and delegates event normalization to `windows_events.py`. Add a `/parse-evtx` endpoint and smoke/docs evidence; no new EvidenceRecord, Graph, Task, Command, or third-party dependency is introduced.

**Tech Stack:** Python 3.11, FastAPI, SQLModel/SQLite, PowerShell `Get-WinEvent`, existing TraceUSB RuntimePaths/Evidence/Audit/Timeline services.

---

## File Structure

- Create: `backend/app/services/evtx_events.py`
  - Converts native `.evtx` Evidence into derived JSON using injectable converter runners.
  - Writes `windows_events.evtx_converted` audit on commit.
  - Calls existing Windows event row normalizer and writes the existing `.events.json` derived artifact shape.
- Modify: `backend/app/api/events.py`
  - Adds request model and `POST /api/cases/{case_id}/events/parse-evtx`.
- Modify: `backend/app/services/importers.py`
  - Detect `.evtx` as `evtx` without trying to read it as UTF-8 text.
- Modify: `backend/app/services/log_import.py`
  - Avoid UTF-8 raw preview/IOC extraction failures for binary `.evtx`; record bounded metadata preview and `detected_format=evtx`.
- Modify: `backend/tests/test_windows_event_parser.py`
  - Add EVTX fake-converter service/API/timeline tests.
- Modify: `scripts/smoke_portable.py`
  - Add a Windows-only EVTX smoke using a generated temporary `.evtx` from `wevtutil epl Application`.
- Modify docs:
  - `docs/design/08_LOG_IMPORT_AND_PARSING.md`
  - `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
  - `docs/design/21_PORTABLE_PACKAGING.md`
  - `docs/design/22_P0_STATUS_MATRIX.md`

---

### Task 1: EVTX Import Format Guardrails

**Files:**
- Modify: `backend/app/services/importers.py`
- Modify: `backend/app/services/log_import.py`
- Test: `backend/tests/test_log_import.py`

- [ ] **Step 1: Write failing tests**

Add tests proving `.evtx` can be imported as `windows_event_log` without UTF-8 decode failure and gets a binary-safe preview.

```python
def test_import_evtx_evidence_records_binary_safe_preview(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260628-evtximport", "EVTX Import", "Synthetic Lab")
    source = tmp_path / "sample.evtx"
    source.write_bytes(b"ElfFile\x00\x01binary")

    result = import_evidence_path(runtime, case.case_id, source, "windows_event_log")

    assert result.detected_format == "evtx"
    assert result.parser_status == "parsed"
    assert result.raw_preview["format"] == "evtx"
    assert result.raw_preview["binary"] is True
    assert result.raw_preview["size"] == source.stat().st_size
    assert result.ioc_summary == {"ipv4": [], "domain": [], "url": [], "md5": [], "sha1": [], "sha256": [], "email": []}
```

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_log_import.py::test_import_evtx_evidence_records_binary_safe_preview -q
Pop-Location
```

Expected: FAIL because `.evtx` is currently detected through `load_text()` and can raise `UnicodeDecodeError`.

- [ ] **Step 3: Implement minimal guardrails**

Implementation target:

```python
def detect_format(path: str | Path, text: str | None = None) -> str:
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix == ".evtx":
        return "evtx"
    ...
```

In `log_import._parse_imported_artifact`, branch on `.evtx` before `load_text(stored_path)`:

```python
if stored_path.suffix.lower() == ".evtx":
    detected_format = "evtx"
    ioc_summary = extract_iocs("")
    raw_preview = {
        "format": "evtx",
        "binary": True,
        "size": stored_path.stat().st_size,
        "message": "Native Windows Event Log Evidence; use parse-evtx to derive event-level Timeline observations.",
    }
else:
    text = load_text(stored_path)
    detected_format = detect_format(stored_path, text)
    ...
```

- [ ] **Step 4: Run GREEN**

Run the same focused test and then:

```powershell
Push-Location backend
python -m pytest tests/test_importers.py tests/test_log_import.py -q
Pop-Location
```

Expected: all selected tests pass.

---

### Task 2: EVTX Conversion and Parse Service

**Files:**
- Create: `backend/app/services/evtx_events.py`
- Modify: `backend/app/services/windows_events.py`
- Test: `backend/tests/test_windows_event_parser.py`

- [ ] **Step 1: Write failing service tests**

Add tests using a fake converter runner:

```python
def test_parse_evtx_event_evidence_converts_then_writes_event_artifact(tmp_path):
    runtime, evidence = _workspace_with_binary_evtx(tmp_path, "CASE-20260628-evtxservice")

    result = parse_evtx_event_evidence(
        runtime,
        "CASE-20260628-evtxservice",
        evidence.evidence_id,
        max_events=5,
        preview=False,
        converter_runner=_fake_evtx_runner,
    )

    assert result["status"] == "parsed"
    assert result["conversion"]["status"] == "converted"
    assert result["conversion"]["rel_path"].endswith(f"{evidence.evidence_id}.evtx.converted.json")
    assert Path(result["conversion"]["abs_path"]).is_file()
    assert result["parse"]["event_count"] == 2
    assert result["parse"]["events"][0]["evidence_id"] == evidence.evidence_id
    assert result["audit"]["action_type"] == "windows_events.evtx_converted"
```

```python
def test_parse_evtx_event_evidence_preview_is_read_only(tmp_path):
    runtime, evidence = _workspace_with_binary_evtx(tmp_path, "CASE-20260628-evtxpreview")

    result = parse_evtx_event_evidence(
        runtime,
        "CASE-20260628-evtxpreview",
        evidence.evidence_id,
        preview=True,
        converter_runner=_fake_evtx_runner,
    )

    case_dir = tmp_path / "cases" / "CASE-20260628-evtxpreview"
    assert result["status"] == "parsed"
    assert not (case_dir / "derived").exists()
    assert all(event["action_type"] != "windows_events.evtx_converted" for event in list_audit_events(runtime, "CASE-20260628-evtxpreview"))
```

```python
def test_parse_evtx_event_evidence_conversion_failure_does_not_write_parse_artifact(tmp_path):
    runtime, evidence = _workspace_with_binary_evtx(tmp_path, "CASE-20260628-evtxfail")

    result = parse_evtx_event_evidence(
        runtime,
        "CASE-20260628-evtxfail",
        evidence.evidence_id,
        preview=False,
        converter_runner=_failing_evtx_runner,
    )

    case_dir = tmp_path / "cases" / "CASE-20260628-evtxfail"
    assert result["status"] == "conversion_failed"
    assert result["blockers"][0]["type"] == "evtx_conversion_failed"
    assert not (case_dir / "derived" / "events" / f"{evidence.evidence_id}.events.json").exists()
```

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py::test_parse_evtx_event_evidence_converts_then_writes_event_artifact -q
Pop-Location
```

Expected: FAIL because `parse_evtx_event_evidence` does not exist.

- [ ] **Step 3: Implement service**

Create `evtx_events.py` with:

```python
@dataclass(frozen=True)
class EvtxConversionResult:
    status: str
    rows: list[dict[str, Any]]
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
```

```python
def parse_evtx_event_evidence(
    runtime: RuntimePaths,
    case_id: str,
    evidence_id: str,
    *,
    max_events: int = DEFAULT_MAX_EVENTS,
    preview: bool = False,
    converter_runner: EvtxConverterRunner | None = None,
) -> dict[str, Any]:
    ...
```

Default runner behavior:

```python
completed = subprocess.run(
    [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        EVTX_CONVERSION_SCRIPT,
        str(evtx_path),
        str(safe_max_events),
    ],
    capture_output=True,
    text=True,
    encoding="utf-8",
    errors="replace",
    timeout=EVTX_CONVERSION_TIMEOUT_SECONDS,
)
```

PowerShell output script must select ISO time:

```powershell
Get-WinEvent -Path $EventPath -MaxEvents $MaxEvents |
  Select-Object @{Name='TimeCreated';Expression={$_.TimeCreated.ToUniversalTime().ToString('o')}}, Id, ProviderName, LevelDisplayName, LogName, MachineName, RecordId, Message |
  ConvertTo-Json -Depth 4
```

- [ ] **Step 4: Run GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py -q
Pop-Location
```

Expected: EVTX and existing JSON/CSV event parser tests pass.

---

### Task 3: API Contract

**Files:**
- Modify: `backend/app/api/events.py`
- Test: `backend/tests/test_windows_event_parser.py`

- [ ] **Step 1: Write failing API tests**

Add:

```python
def test_parse_evtx_event_parser_api_contract(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    runtime, evidence = _workspace_with_binary_evtx(tmp_path, "CASE-20260628-evtxapi")

    response = client.post(
        "/api/cases/CASE-20260628-evtxapi/events/parse-evtx",
        json={"evidence_id": evidence.evidence_id, "preview": True},
    )

    assert response.status_code == 200
    assert response.json()["evidence_id"] == evidence.evidence_id
```

For deterministic unit tests, monkeypatch the service default converter or use a small helper endpoint injection pattern in tests.

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py::test_parse_evtx_event_parser_api_contract -q
Pop-Location
```

Expected: 404 route missing.

- [ ] **Step 3: Implement endpoint**

In `events.py`, add:

```python
@router.post("/parse-evtx")
def parse_case_evtx_events(case_id: str, request: ParseWindowsEventsRequest):
    try:
        return parse_evtx_event_evidence(...)
    except WindowsEventEvidenceNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (WindowsEventParseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 4: Run GREEN**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py tests/test_api_p0.py -q
Pop-Location
```

Expected: selected API/event tests pass.

---

### Task 4: Smoke and Documentation

**Files:**
- Modify: `scripts/smoke_portable.py`
- Modify: `docs/design/08_LOG_IMPORT_AND_PARSING.md`
- Modify: `docs/design/20_P0_FASTAPI_ENDPOINTS.md`
- Modify: `docs/design/21_PORTABLE_PACKAGING.md`
- Modify: `docs/design/22_P0_STATUS_MATRIX.md`
- Test: `backend/tests/test_smoke_portable_helpers.py`

- [ ] **Step 1: Add smoke helper tests first**

Add helper tests for EVTX smoke keys and Windows-only generation guard if helper functions are factored out.

- [ ] **Step 2: Run RED**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_smoke_portable_helpers.py -q
Pop-Location
```

Expected: fails until helper is added or smoke key contract is updated.

- [ ] **Step 3: Implement smoke path**

In `scripts/smoke_portable.py`:

- Generate a temporary `.evtx` on Windows with `wevtutil epl Application <sample.evtx> /ow:true` under the smoke temp area.
- Import it through `/api/imports/evidence` as `windows_event_log`.
- Call `/api/cases/{case_id}/events/parse-evtx`.
- Read Timeline and verify event-level entry has source Evidence ID.
- Add output keys:
  - `evtx_import_status`
  - `evtx_parse_status`
  - `evtx_conversion_status`
  - `evtx_converted_artifact_exists`
  - `evtx_timeline_has_event_level_entry`
  - `evtx_event_has_evidence_id`

- [ ] **Step 4: Update docs**

Update docs to state that P0 native `.evtx` support uses Windows OS-native conversion and no third-party parser dependency.

- [ ] **Step 5: Run final verification for this slice**

Run:

```powershell
Push-Location backend
python -m pytest tests/test_windows_event_parser.py tests/test_log_import.py tests/test_timeline.py tests/test_smoke_portable_helpers.py -q
Pop-Location

Push-Location backend
python -m pytest -q
Pop-Location
```

Then run portable smoke if the current portable build is present or after rebuilding:

```powershell
scripts\build_portable.ps1 -Clean
python scripts\smoke_portable.py --home dist\TraceUSB-portable --case-id CASE-20260628-EVTX-SMOKE
```

Expected:

- Focused tests pass.
- Full backend tests pass.
- Portable smoke prints EVTX keys with parse/conversion/timeline evidence.

---

## Self-Review

- Spec coverage: covers OS-native conversion, no new dependencies, Evidence ID, derived artifacts, failure path, API, smoke and docs.
- Placeholder scan: no TODO/TBD placeholders.
- Type consistency: service name `parse_evtx_event_evidence`, endpoint `/parse-evtx`, audit `windows_events.evtx_converted`, converted artifact suffix `.evtx.converted.json` are consistent across tasks.
- Repo constraint: repository is not a Git repo; commit steps are intentionally omitted and replaced by verification plus status matrix updates.
