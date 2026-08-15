from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from starlette.datastructures import UploadFile

from app.api.settings import resolve_runtime_paths
from app.services.case_archive import (
    CaseArchiveConflictError,
    CaseArchiveError,
    CaseArchiveHygieneError,
    export_case_archive,
    list_case_archives,
    resolve_case_archive_download,
    restore_case_archive,
)


router = APIRouter(prefix="/api", tags=["case-archives"])


@router.post("/cases/{case_id}/archive")
def export_case_archive_endpoint(case_id: str):
    try:
        return export_case_archive(resolve_runtime_paths(), case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (CaseArchiveHygieneError, CaseArchiveError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/cases/{case_id}/archives")
def list_case_archives_endpoint(case_id: str):
    try:
        return list_case_archives(resolve_runtime_paths(), case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (CaseArchiveError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/cases/{case_id}/archives/{archive_id}/download")
def download_case_archive_artifact_endpoint(
    case_id: str,
    archive_id: str,
    artifact: str = Query("zip"),
):
    try:
        resolved = resolve_case_archive_download(
            resolve_runtime_paths(),
            case_id,
            archive_id,
            artifact,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (CaseArchiveError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(
        resolved["path"],
        media_type=resolved["media_type"],
        filename=resolved["filename"],
    )


@router.post("/case-archives/restore")
async def restore_case_archive_endpoint(request: Request):
    file = await _read_restore_upload(request)
    try:
        return restore_case_archive(
            resolve_runtime_paths(),
            file.file,
            file.filename or "case-archive.zip",
        )
    except CaseArchiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (CaseArchiveHygieneError, CaseArchiveError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await file.close()


async def _read_restore_upload(request: Request) -> UploadFile:
    try:
        form = await request.form()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Malformed case archive upload.") from exc
    file = form.get("file")
    if not isinstance(file, UploadFile):
        raise HTTPException(status_code=400, detail="Case archive ZIP file is required.")
    return file
