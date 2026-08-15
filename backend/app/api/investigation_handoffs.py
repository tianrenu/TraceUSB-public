from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from starlette.datastructures import UploadFile

from app.api.settings import resolve_runtime_paths
from app.services.case_archive import (
    CaseArchiveConflictError,
    CaseArchiveError,
    CaseArchiveHygieneError,
)
from app.services.investigation_handoff import (
    DEFAULT_HISTORY_LIMIT,
    MAX_HISTORY_LIMIT,
    InvestigationHandoffAuthorityError,
    InvestigationHandoffError,
    InvestigationHandoffHygieneError,
    InvestigationHandoffIntegrityError,
    export_investigation_handoff,
    list_investigation_handoffs,
    resolve_investigation_handoff_download,
    restore_investigation_handoff,
)


router = APIRouter(prefix="/api", tags=["investigation-handoffs"])


@router.post("/cases/{case_id}/handoffs")
def export_investigation_handoff_endpoint(case_id: str):
    try:
        return export_investigation_handoff(
            resolve_runtime_paths(),
            case_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (
        InvestigationHandoffHygieneError,
        InvestigationHandoffIntegrityError,
        InvestigationHandoffError,
        CaseArchiveHygieneError,
        CaseArchiveError,
        ValueError,
    ) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/cases/{case_id}/handoffs")
def list_investigation_handoffs_endpoint(
    case_id: str,
    limit: int = Query(
        DEFAULT_HISTORY_LIMIT,
        ge=1,
        le=MAX_HISTORY_LIMIT,
    ),
):
    try:
        return list_investigation_handoffs(
            resolve_runtime_paths(),
            case_id,
            limit=limit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (InvestigationHandoffError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/cases/{case_id}/handoffs/{handoff_id}/download"
)
def download_investigation_handoff_artifact_endpoint(
    case_id: str,
    handoff_id: str,
    artifact: str = Query("zip"),
):
    try:
        resolved = resolve_investigation_handoff_download(
            resolve_runtime_paths(),
            case_id,
            handoff_id,
            artifact,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (
        InvestigationHandoffAuthorityError,
        InvestigationHandoffIntegrityError,
    ) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (InvestigationHandoffError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(
        resolved["path"],
        media_type=resolved["media_type"],
        filename=resolved["filename"],
    )


@router.post("/investigation-handoffs/restore")
async def restore_investigation_handoff_endpoint(request: Request):
    file = await _read_restore_upload(request)
    try:
        return restore_investigation_handoff(
            resolve_runtime_paths(),
            file.file,
            file.filename or "investigation-handoff.zip",
        )
    except CaseArchiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (
        InvestigationHandoffHygieneError,
        InvestigationHandoffIntegrityError,
        InvestigationHandoffError,
        CaseArchiveHygieneError,
        CaseArchiveError,
        ValueError,
    ) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await file.close()


async def _read_restore_upload(request: Request) -> UploadFile:
    try:
        form = await request.form()
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="Malformed Investigation Handoff upload.",
        ) from exc
    file = form.get("file")
    if not isinstance(file, UploadFile):
        raise HTTPException(
            status_code=400,
            detail="Investigation Handoff ZIP file is required.",
        )
    return file
