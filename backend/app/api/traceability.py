from fastapi import APIRouter, HTTPException

from app.api.settings import resolve_runtime_paths
from app.services.traceability import (
    TraceabilityNotFound,
    build_edge_traceability,
    build_evidence_traceability,
)


router = APIRouter(prefix="/api", tags=["traceability"])


@router.get("/cases/{case_id}/traceability/edges/{edge_id}")
def get_edge_traceability(case_id: str, edge_id: str):
    try:
        return build_edge_traceability(resolve_runtime_paths(), case_id, edge_id)
    except TraceabilityNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/cases/{case_id}/traceability/evidence/{evidence_id}")
def get_evidence_traceability(case_id: str, evidence_id: str):
    try:
        return build_evidence_traceability(resolve_runtime_paths(), case_id, evidence_id)
    except TraceabilityNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
