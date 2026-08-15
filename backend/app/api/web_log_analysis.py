from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.api.settings import resolve_runtime_paths
from app.services.web_log_analysis import WebLogAnalysisNotFound, analyze_web_logs


router = APIRouter(prefix="/api/cases/{case_id}", tags=["web-log-analysis"])


class WebLogAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commit: bool = False
    assume_year: int | None = None


@router.post("/web-log-analysis")
def run_web_log_analysis(case_id: str, request: WebLogAnalysisRequest | None = None):
    body = request or WebLogAnalysisRequest()
    try:
        return analyze_web_logs(
            resolve_runtime_paths(),
            case_id,
            commit=body.commit,
            assume_year=body.assume_year,
        )
    except WebLogAnalysisNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
