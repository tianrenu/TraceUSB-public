from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from app.api.settings import resolve_runtime_paths
from app.services.case_read import CaseReadNotFound
from app.services.evidence_bundle import (
    EvidenceBundleHygieneError,
    save_case_evidence_bundle,
)
from app.services.evidence_bundle_history import (
    DEFAULT_HISTORY_LIMIT,
    MAX_HISTORY_LIMIT,
    EvidenceBundleAuthorityError,
    EvidenceBundleHistoryError,
    EvidenceBundleIntegrityError,
    list_case_evidence_bundles,
    resolve_case_evidence_bundle_download,
)
from app.services.exports import save_audit_log_export


router = APIRouter(prefix="/api/cases/{case_id}/exports", tags=["exports"])


@router.post("/audit-log")
def save_case_audit_log_export(case_id: str):
    try:
        return save_audit_log_export(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/bundle")
def save_case_evidence_bundle_export(case_id: str):
    try:
        return save_case_evidence_bundle(resolve_runtime_paths(), case_id)
    except EvidenceBundleHygieneError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/bundles")
def list_case_evidence_bundle_exports(
    case_id: str,
    limit: int = Query(DEFAULT_HISTORY_LIMIT, ge=1, le=MAX_HISTORY_LIMIT),
):
    try:
        return list_case_evidence_bundles(
            resolve_runtime_paths(),
            case_id,
            limit=limit,
        )
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (EvidenceBundleHistoryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/bundles/{bundle_id}/download")
def download_case_evidence_bundle_artifact(
    case_id: str,
    bundle_id: str,
    artifact: str = Query("zip"),
):
    try:
        resolved = resolve_case_evidence_bundle_download(
            resolve_runtime_paths(),
            case_id,
            bundle_id,
            artifact,
        )
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (EvidenceBundleAuthorityError, EvidenceBundleIntegrityError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (EvidenceBundleHistoryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(
        resolved["path"],
        media_type=resolved["media_type"],
        filename=resolved["filename"],
    )
