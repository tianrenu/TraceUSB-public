from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from app.api.settings import resolve_runtime_paths
from app.services.case_read import CaseReadNotFound
from app.services.reports import (
    save_final_report_draft_artifact,
    save_final_report_draft_docx_artifact,
    save_final_report_draft_pdf_artifact,
    save_progress_note_artifact,
)
from app.services.investigation_review import (
    InvestigationReviewConsumerConflict,
    InvestigationReviewConsumerNotFound,
    read_investigation_review_for_consumption,
    save_investigation_review_artifact,
)
from app.services.request_pack import save_customer_request_pack_artifact
from app.services.final_report_delivery import (
    FinalReportDeliveryConflict,
    FinalReportDeliveryInvalid,
    FinalReportDeliveryNotFound,
    list_final_report_delivery,
    resolve_final_report_download,
)


router = APIRouter(prefix="/api/cases/{case_id}/reports", tags=["reports"])


@router.post("/progress-note")
def save_case_progress_note(case_id: str):
    try:
        return save_progress_note_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/request-pack")
def save_case_customer_request_pack(case_id: str):
    try:
        return save_customer_request_pack_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/review")
def save_case_investigation_review(case_id: str):
    try:
        return save_investigation_review_artifact(resolve_runtime_paths(), case_id)
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/review/consumer")
def get_case_investigation_review_consumer(case_id: str):
    """Return only the revalidated, bounded Review consumer projection."""

    try:
        return read_investigation_review_for_consumption(
            resolve_runtime_paths(),
            case_id,
        )
    except InvestigationReviewConsumerNotFound as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": InvestigationReviewConsumerNotFound.code},
        ) from exc
    except InvestigationReviewConsumerConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": InvestigationReviewConsumerConflict.code},
        ) from exc
    except ValueError as exc:
        # Only case-id/path validation reaches this branch.  Do not echo any
        # filesystem path or artifact contents in the HTTP response.
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_case_id"},
        ) from exc


@router.get("/final-delivery")
def get_case_final_report_delivery(
    case_id: str,
    limit: int = Query(100, ge=1, le=100),
):
    try:
        return list_final_report_delivery(
            resolve_runtime_paths(),
            case_id,
            limit=limit,
        )
    except FinalReportDeliveryNotFound as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": FinalReportDeliveryNotFound.code},
        ) from exc
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "case_not_found"},
        ) from exc
    except FinalReportDeliveryInvalid as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": FinalReportDeliveryInvalid.code},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_case_id"},
        ) from exc


@router.get("/final-delivery/{report_id}/download")
def download_case_final_report_delivery(case_id: str, report_id: str):
    try:
        resolved = resolve_final_report_download(
            resolve_runtime_paths(),
            case_id,
            report_id,
        )
    except FinalReportDeliveryNotFound as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": FinalReportDeliveryNotFound.code},
        ) from exc
    except FinalReportDeliveryConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": FinalReportDeliveryConflict.code},
        ) from exc
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "case_not_found"},
        ) from exc
    except FinalReportDeliveryInvalid as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": FinalReportDeliveryInvalid.code},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_case_id"},
        ) from exc
    return Response(
        content=resolved["content"],
        media_type=resolved["media_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{resolved["filename"]}"',
            "Content-Length": str(resolved["size"]),
            "X-TraceUSB-SHA256": resolved["sha256"],
        },
    )


@router.post("/final-draft")
def save_case_final_report_draft(case_id: str, variant: str = "full"):
    try:
        return save_final_report_draft_artifact(
            resolve_runtime_paths(),
            case_id,
            variant=variant,
        )
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/final-draft/docx")
def save_case_final_report_draft_docx(case_id: str, variant: str = "full"):
    try:
        return save_final_report_draft_docx_artifact(
            resolve_runtime_paths(),
            case_id,
            variant=variant,
        )
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/final-draft/pdf")
def save_case_final_report_draft_pdf(case_id: str, variant: str = "full"):
    try:
        return save_final_report_draft_pdf_artifact(
            resolve_runtime_paths(),
            case_id,
            variant=variant,
        )
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
