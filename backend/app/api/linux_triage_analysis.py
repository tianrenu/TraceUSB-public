from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.api.settings import resolve_runtime_paths
from app.services.linux_triage_analysis import (
    LinuxTriageAnalysisNotFound,
    analyze_linux_triage,
)


router = APIRouter(prefix="/api/cases/{case_id}", tags=["linux-triage-analysis"])


class LinuxTriageAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commit: bool = False
    assume_year: int | None = None


@router.post("/linux-triage-analysis")
def run_linux_triage_analysis(
    case_id: str,
    request: LinuxTriageAnalysisRequest | None = None,
):
    body = request or LinuxTriageAnalysisRequest()
    try:
        return analyze_linux_triage(
            resolve_runtime_paths(),
            case_id,
            commit=body.commit,
            assume_year=body.assume_year,
        )
    except LinuxTriageAnalysisNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
