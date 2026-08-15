from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.settings import resolve_runtime_paths
from app.services.triage_correlation import TriageCorrelationNotFound, correlate_triage


router = APIRouter(prefix="/api", tags=["triage-correlation"])


class TriageCorrelationRequest(BaseModel):
    commit: bool = False


@router.post("/cases/{case_id}/triage-correlation")
def post_case_triage_correlation(case_id: str, request: TriageCorrelationRequest):
    try:
        return correlate_triage(resolve_runtime_paths(), case_id, commit=request.commit)
    except TriageCorrelationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
