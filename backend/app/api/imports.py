from pathlib import Path
from dataclasses import asdict

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from app.api.settings import resolve_runtime_paths
from app.services.log_import import (
    ALLOWED_SOURCE_TYPES,
    import_evidence_path,
    import_pasted_text,
    promote_ioc_to_graph,
)
from app.services.bundle_import import import_uploaded_bundle
from app.services.upload_import import import_uploaded_file
from app.services.scenarios import (
    DEFAULT_SCENARIO_CASE_ID,
    DEFAULT_SCENARIO_CASE_NAME,
    DEFAULT_SCENARIO_CUSTOMER_NAME,
    load_builtin_scenario,
)
from app.services.scenario_metadata import build_scenario_detail
from app.services.scenario_verify import ScenarioVerifyOptions, verify_scenario


router = APIRouter(prefix="/api/imports", tags=["imports"])


class LoadScenarioRequest(BaseModel):
    case_id: str | None = DEFAULT_SCENARIO_CASE_ID
    case_name: str = DEFAULT_SCENARIO_CASE_NAME
    customer_name: str = DEFAULT_SCENARIO_CUSTOMER_NAME


class VerifyScenarioRequest(BaseModel):
    case_id: str | None = None
    keep_case: bool = False


class ImportEvidenceRequest(BaseModel):
    case_id: str
    source_path: str
    source_type: str = "generic_log"


class PasteEvidenceRequest(BaseModel):
    case_id: str
    text: str
    source_type: str = "generic_log"
    filename: str | None = None


class PromoteIocRequest(BaseModel):
    case_id: str
    evidence_id: str
    ioc_type: str
    value: str


@router.get("/source-types")
def list_source_types():
    return {"source_types": list(ALLOWED_SOURCE_TYPES)}


@router.post("/evidence")
def import_evidence(request: ImportEvidenceRequest):
    try:
        result = import_evidence_path(
            runtime=resolve_runtime_paths(),
            case_id=request.case_id,
            source_path=request.source_path,
            source_type=request.source_type,
        )
        return asdict(result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (IsADirectoryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/upload")
def upload_evidence(
    case_id: str = Form(...),
    source_type: str = Form("generic_log"),
    file: UploadFile = File(...),
):
    try:
        result = import_uploaded_file(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            source_type=source_type,
            upload_filename=file.filename,
            file_obj=file.file,
        )
        return asdict(result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except IsADirectoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        detail = str(exc)
        if "exceeds maximum size" in detail:
            raise HTTPException(status_code=413, detail=detail) from exc
        raise HTTPException(status_code=400, detail=detail) from exc
    finally:
        file.file.close()


@router.post("/upload-bundle")
def upload_bundle(
    case_id: str = Form(...),
    source_type: str = Form("generic_log"),
    file: UploadFile = File(...),
):
    try:
        result = import_uploaded_bundle(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            source_type=source_type,
            upload_filename=file.filename,
            file_obj=file.file,
        )
        return asdict(result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except IsADirectoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        detail = str(exc)
        if "exceeds maximum size" in detail:
            raise HTTPException(status_code=413, detail=detail) from exc
        raise HTTPException(status_code=400, detail=detail) from exc
    finally:
        file.file.close()


@router.post("/paste")
def paste_evidence(request: PasteEvidenceRequest):
    try:
        result = import_pasted_text(
            runtime=resolve_runtime_paths(),
            case_id=request.case_id,
            text=request.text,
            source_type=request.source_type,
            filename=request.filename,
        )
        return asdict(result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (IsADirectoryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/iocs/promote")
def promote_ioc(request: PromoteIocRequest):
    try:
        return {
            "node": promote_ioc_to_graph(
                runtime=resolve_runtime_paths(),
                case_id=request.case_id,
                evidence_id=request.evidence_id,
                ioc_type=request.ioc_type,
                value=request.value,
            )
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/scenarios")
def list_scenarios():
    scenarios: list[dict[str, str | int]] = []
    seen: set[Path] = set()

    for scenarios_root in _scenario_root_candidates():
        if not scenarios_root.is_dir():
            continue
        for scenario_dir in sorted(path for path in scenarios_root.iterdir() if path.is_dir()):
            resolved = scenario_dir.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            scenarios.append(_scenario_summary(resolved))

    return {"scenarios": scenarios}


@router.get("/scenarios/{scenario_id}")
def get_scenario_detail(scenario_id: str):
    scenario_dir = _resolve_scenario_dir(scenario_id)
    if scenario_dir is None:
        raise HTTPException(status_code=404, detail=f"Scenario not found: {scenario_id}")
    return build_scenario_detail(
        scenario_dir=scenario_dir,
        repo_root=Path(__file__).resolve().parents[3],
    )


@router.post("/scenarios/{scenario_id}/load")
def load_scenario(scenario_id: str, request: LoadScenarioRequest):
    scenario_dir = _resolve_scenario_dir(scenario_id)
    if scenario_dir is None:
        raise HTTPException(status_code=404, detail=f"Scenario not found: {scenario_id}")

    try:
        return load_builtin_scenario(
            runtime=resolve_runtime_paths(),
            scenario_id=scenario_id,
            scenario_dir=scenario_dir,
            case_id=request.case_id,
            case_name=request.case_name,
            customer_name=request.customer_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/scenarios/{scenario_id}/verify")
def verify_scenario_endpoint(scenario_id: str, request: VerifyScenarioRequest):
    scenario_dir = _resolve_scenario_dir(scenario_id)
    if scenario_dir is None:
        raise HTTPException(status_code=404, detail=f"Scenario not found: {scenario_id}")

    try:
        return verify_scenario(
            runtime=resolve_runtime_paths(),
            scenario_dir=scenario_dir,
            options=ScenarioVerifyOptions(
                scenario_id=scenario_id,
                case_id=request.case_id,
                keep_case=request.keep_case,
            ),
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _scenario_root_candidates() -> list[Path]:
    runtime_root = resolve_runtime_paths().traceusb_home / "samples" / "scenarios"
    repo_root = Path(__file__).resolve().parents[3]
    repo_samples = repo_root / "samples" / "scenarios"
    return [runtime_root, repo_samples]


def _resolve_scenario_dir(scenario_id: str) -> Path | None:
    for scenarios_root in _scenario_root_candidates():
        if not scenarios_root.is_dir():
            continue
        candidate = (scenarios_root / scenario_id).resolve()
        try:
            candidate.relative_to(scenarios_root.resolve())
        except ValueError:
            continue
        if candidate.is_dir():
            return candidate
    return None


def _scenario_summary(scenario_dir: Path) -> dict[str, str | int]:
    readme = scenario_dir / "README.md"
    description = ""
    if readme.exists():
        description = _read_readme_summary(readme)

    return {
        "id": scenario_dir.name,
        "path": scenario_dir.as_posix(),
        "file_count": sum(1 for path in scenario_dir.rglob("*") if path.is_file()),
        "description": description,
    }


def _read_readme_summary(readme: Path) -> str:
    for line in readme.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return stripped
    return ""
