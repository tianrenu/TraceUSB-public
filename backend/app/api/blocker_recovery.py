from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.api.settings import resolve_runtime_paths
from app.services.blocker_recovery import (
    BlockerRecoveryNotFoundError,
    BlockerRecoveryValidationError,
    link_reply_evidence_to_blocker,
)


router = APIRouter(
    prefix="/api/cases/{case_id}/blocker-recovery",
    tags=["blocker-recovery"],
)


class BlockerRecoveryLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str
    task_id: str
    request_pack_rel_path: str = ""
    request_item_id: str = ""
    request_item_source_ref: str = ""
    operator_note: str = ""


@router.post("/link")
def link_blocker_recovery_reply(case_id: str, request: BlockerRecoveryLinkRequest):
    try:
        return link_reply_evidence_to_blocker(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            evidence_id=request.evidence_id,
            task_id=request.task_id,
            request_pack_rel_path=request.request_pack_rel_path,
            request_item_id=request.request_item_id,
            request_item_source_ref=request.request_item_source_ref,
            operator_note=request.operator_note,
        )
    except BlockerRecoveryNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except BlockerRecoveryValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
