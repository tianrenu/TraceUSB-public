from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.settings import resolve_runtime_paths
from app.services.evtx_events import parse_evtx_event_evidence
from app.services.windows_events import (
    WindowsEventEvidenceNotFound,
    WindowsEventParseError,
    parse_windows_event_evidence,
)


router = APIRouter(prefix="/api/cases/{case_id}/events", tags=["events"])


class ParseWindowsEventsRequest(BaseModel):
    evidence_id: str
    max_events: int = 500
    preview: bool = False


@router.post("/parse")
def parse_case_windows_events(case_id: str, request: ParseWindowsEventsRequest):
    try:
        return parse_windows_event_evidence(
            resolve_runtime_paths(),
            case_id,
            request.evidence_id,
            max_events=request.max_events,
            preview=request.preview,
        )
    except WindowsEventEvidenceNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (WindowsEventParseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/parse-evtx")
def parse_case_evtx_events(case_id: str, request: ParseWindowsEventsRequest):
    try:
        return parse_evtx_event_evidence(
            resolve_runtime_paths(),
            case_id,
            request.evidence_id,
            max_events=request.max_events,
            preview=request.preview,
        )
    except WindowsEventEvidenceNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (WindowsEventParseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
