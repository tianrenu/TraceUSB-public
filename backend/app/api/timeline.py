from fastapi import APIRouter, HTTPException, Query

from app.api.settings import resolve_runtime_paths
from app.services.case_read import CaseReadNotFound
from app.services.timeline import build_case_timeline


router = APIRouter(prefix="/api", tags=["timeline"])


@router.get("/cases/{case_id}/timeline")
def get_case_timeline(
    case_id: str,
    source_types: str | None = Query(default=None),
    limit: int | None = Query(default=None),
):
    selected_source_types = (
        [item.strip() for item in source_types.split(",")]
        if source_types is not None
        else None
    )
    try:
        return build_case_timeline(
            resolve_runtime_paths(),
            case_id,
            source_types=selected_source_types,
            limit=limit,
        )
    except CaseReadNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
