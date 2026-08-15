from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.settings import resolve_runtime_paths
from app.services.persistence_analysis import (
    PersistenceAnalysisNotFound,
    analyze_persistence,
)


router = APIRouter(prefix="/api", tags=["persistence-analysis"])


class PersistenceAnalysisRequest(BaseModel):
    commit: bool = False


@router.post("/cases/{case_id}/persistence-analysis")
def post_case_persistence_analysis(case_id: str, request: PersistenceAnalysisRequest):
    try:
        return analyze_persistence(resolve_runtime_paths(), case_id, commit=request.commit)
    except PersistenceAnalysisNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
