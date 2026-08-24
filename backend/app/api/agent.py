from __future__ import annotations

from datetime import datetime
import os
from typing import Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.settings import resolve_runtime_paths
from app.application.agent_chat import (
    AgentChatBackendUnavailable,
    AgentChatConfigurationError,
    create_agent_chat_application_service,
    resolve_agent_chat_mode,
)
from app.application.agent_runs import (
    AgentRunNotFound,
    AgentRunStartupError,
    get_agent_run_application_service,
)
from app.db.migrations.runner import CaseMigrationFailed
from app.services.agent_runtime_composition import (
    AgentRuntimeCapacityExceeded,
    AgentRuntimeCompositionError,
)
from app.services.action_approvals import (
    ActionApprovalBusy,
    ActionApprovalConflict,
    ActionApprovalOrphaned,
    ActionApprovalOutcomeUnknown,
    ActionApprovalService,
    ActionApprovalValidationError,
)
from app.services.case_read import CaseReadNotFound
from app.services.cloud_evidence_egress import (
    CLOUD_EVIDENCE_POLICY_VERSION,
    DATA_CATEGORIES,
    CloudEvidenceAuthorizationUnavailable,
    CloudEvidenceEgressError,
    CloudEvidenceEgressService,
    CloudEvidenceScopeInvalid,
    CloudEvidenceTransferConflict,
    MAX_AUTHORIZATION_TTL,
    MAX_EXCERPT_BYTES,
    MAX_TOTAL_BYTES,
)
from app.services.investigation_store import RunConflict, RunNotFound
from app.services.audit import AuditMirrorError
from app.services.runtime_confirmations import (
    RuntimeConfirmationConflict,
    RuntimeConfirmationOrphaned,
    RuntimeConfirmationResolutionUnknown,
    RuntimeConfirmationService,
    RuntimeConfirmationValidationError,
)
from app.services.staged_attachments import (
    StagedAttachmentAuditMirrorFailed,
    list_staged_attachments,
    stage_attachment,
    staged_attachment_to_dict,
)


router = APIRouter(prefix="/api/agent", tags=["agent"])


class AgentConversationContextRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str = Field(
        min_length=45,
        max_length=45,
        pattern=r"^AGTURN-AGRUN-[0-9a-f]{32}$",
    )


class AgentTurnMaterialRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["attachment", "evidence"]
    id: str = Field(min_length=4, max_length=256)

    @model_validator(mode="after")
    def validate_id_for_kind(self):
        if self.kind == "attachment":
            if not self.id.startswith("ATT-") or len(self.id) != 36:
                raise ValueError("attachment material id is invalid.")
        elif not self.id.startswith("EV-"):
            raise ValueError("evidence material id is invalid.")
        return self


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=256)
    message: str = Field(min_length=1, max_length=16_000)
    conversation_context: list[AgentConversationContextRef] | None = Field(
        default=None,
        max_length=3,
    )
    material_refs: list[AgentTurnMaterialRef] | None = Field(
        default=None,
        max_length=8,
    )

    @model_validator(mode="after")
    def validate_unique_conversation_turns(self):
        turn_ids = [
            item.turn_id for item in (self.conversation_context or [])
        ]
        if len(set(turn_ids)) != len(turn_ids):
            raise ValueError("conversation_context turn_id values must be unique.")
        material_identities = [
            (item.kind, item.id) for item in (self.material_refs or [])
        ]
        if len(set(material_identities)) != len(material_identities):
            raise ValueError("material_refs values must be unique.")
        return self

    def conversation_context_payload(self) -> list[dict[str, str]] | None:
        if self.conversation_context is None:
            return None
        return [
            item.model_dump(mode="json")
            for item in self.conversation_context
        ]

    def material_refs_payload(self) -> list[dict[str, str]] | None:
        if self.material_refs is None:
            return None
        return [item.model_dump(mode="json") for item in self.material_refs]


class AgentRunCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=256)


class ConfirmationResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=256)
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=2_000)


class ActionApprovalResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=256)
    decision: Literal["approved", "rejected"]
    operator_label: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=2_000)


class CloudEvidenceAuthorizationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=256)
    authorization_source: str = Field(min_length=1, max_length=2_000)
    authorization_source_ref: str = Field(min_length=1, max_length=2_000)
    operator_label: str = Field(min_length=1, max_length=2_000)
    allowed_data_categories: list[str] = Field(min_length=1, max_length=7)
    allowed_evidence_ids: list[str] = Field(min_length=1, max_length=100)
    expires_at: datetime
    max_excerpt_bytes: int = Field(default=MAX_EXCERPT_BYTES, ge=1, le=MAX_EXCERPT_BYTES)
    max_total_bytes: int = Field(default=MAX_TOTAL_BYTES, ge=1, le=MAX_TOTAL_BYTES)


class CloudEvidenceAuthorizationRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1, max_length=256)
    operator_label: str = Field(min_length=1, max_length=2_000)
    reason: str = Field(min_length=1, max_length=2_000)


@router.get("/confirmations")
def get_confirmations(
    case_id: str = Query(..., min_length=1, max_length=256),
    limit: int = Query(20, ge=1, le=50),
):
    try:
        return RuntimeConfirmationService(resolve_runtime_paths()).list(
            case_id=case_id,
            limit=limit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except RuntimeConfirmationConflict as exc:
        raise _confirmation_http_error(409, "confirmation_authority_conflict", exc)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.get("/confirmations/{confirmation_id}")
def get_confirmation(
    confirmation_id: str,
    case_id: str = Query(..., min_length=1, max_length=256),
):
    try:
        return RuntimeConfirmationService(resolve_runtime_paths()).get(
            case_id=case_id,
            confirmation_id=confirmation_id,
        )
    except RuntimeConfirmationValidationError as exc:
        raise _confirmation_validation_http_error(exc)
    except RuntimeConfirmationConflict as exc:
        raise _confirmation_http_error(409, "confirmation_authority_conflict", exc)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.post("/confirmations/{confirmation_id}/resolve")
def resolve_confirmation(
    confirmation_id: str,
    request: ConfirmationResolveRequest,
):
    try:
        return RuntimeConfirmationService(resolve_runtime_paths()).resolve(
            case_id=request.case_id,
            confirmation_id=confirmation_id,
            decision=request.decision,
            note=request.note,
        )
    except RuntimeConfirmationResolutionUnknown as exc:
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": exc.code,
                    "message": _safe_detail(str(exc)),
                    "confirmation_id": exc.confirmation_id,
                    "decision": exc.decision,
                    "decision_committed": True,
                    "retry_requires_exact_payload": True,
                }
            },
        )
    except RuntimeConfirmationValidationError as exc:
        raise _confirmation_validation_http_error(exc)
    except RuntimeConfirmationOrphaned as exc:
        raise _confirmation_http_error(409, "confirmation_source_missing", exc)
    except RuntimeConfirmationConflict as exc:
        raise _confirmation_http_error(409, "confirmation_conflict", exc)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.get("/action-approvals")
def get_action_approvals(
    case_id: str = Query(..., min_length=1, max_length=256),
    limit: int = Query(20, ge=1, le=50),
):
    try:
        return ActionApprovalService(resolve_runtime_paths()).list(
            case_id=case_id,
            limit=limit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.get("/action-approvals/{approval_id}")
def get_action_approval(
    approval_id: str,
    case_id: str = Query(..., min_length=1, max_length=256),
):
    try:
        return ActionApprovalService(resolve_runtime_paths()).get(
            case_id=case_id,
            approval_id=approval_id,
        )
    except ActionApprovalValidationError as exc:
        raise _action_approval_validation_http_error(exc)
    except ActionApprovalOrphaned as exc:
        raise _action_approval_http_error(409, exc.code, exc)
    except ActionApprovalConflict as exc:
        raise _action_approval_http_error(409, exc.code, exc)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.post("/action-approvals/{approval_id}/resolve")
def resolve_action_approval(
    approval_id: str,
    request: ActionApprovalResolveRequest,
):
    try:
        return ActionApprovalService(resolve_runtime_paths()).resolve(
            case_id=request.case_id,
            approval_id=approval_id,
            decision=request.decision,
            operator_label=request.operator_label,
            note=request.note,
        )
    except ActionApprovalOutcomeUnknown as exc:
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": exc.code,
                    "message": _safe_detail(str(exc)),
                    "approval_id": exc.approval_id,
                    "decision_committed": True,
                    "retry_requires_exact_payload": True,
                }
            },
        )
    except ActionApprovalValidationError as exc:
        raise _action_approval_validation_http_error(exc)
    except ActionApprovalOrphaned as exc:
        raise _action_approval_http_error(409, exc.code, exc)
    except ActionApprovalBusy as exc:
        raise _action_approval_http_error(409, exc.code, exc)
    except ActionApprovalConflict as exc:
        raise _action_approval_http_error(409, exc.code, exc)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.get("/cloud-evidence-authorizations")
def get_cloud_evidence_authorizations(
    case_id: str = Query(..., min_length=1, max_length=256),
):
    try:
        return {
            "authorizations": CloudEvidenceEgressService(
                resolve_runtime_paths()
            ).list_authorizations(case_id),
            "policy": {
                "policy_version": CLOUD_EVIDENCE_POLICY_VERSION,
                "default_deny": True,
                "max_authorization_ttl_seconds": int(
                    MAX_AUTHORIZATION_TTL.total_seconds()
                ),
                "max_excerpt_bytes": MAX_EXCERPT_BYTES,
                "max_total_bytes": MAX_TOTAL_BYTES,
                "data_categories": sorted(DATA_CATEGORIES),
            },
            "raw_excerpt_in_response": False,
        }
    except CloudEvidenceEgressError as exc:
        raise _cloud_evidence_http_error(exc)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.post("/cloud-evidence-authorizations", status_code=201)
def create_cloud_evidence_authorization(
    request: CloudEvidenceAuthorizationCreateRequest,
):
    try:
        return CloudEvidenceEgressService(
            resolve_runtime_paths()
        ).create_authorization(
            case_id=request.case_id,
            authorization_source=request.authorization_source,
            authorization_source_ref=request.authorization_source_ref,
            operator_label=request.operator_label,
            allowed_data_categories=request.allowed_data_categories,
            allowed_evidence_ids=request.allowed_evidence_ids,
            expires_at=request.expires_at,
            max_excerpt_bytes=request.max_excerpt_bytes,
            max_total_bytes=request.max_total_bytes,
        )
    except CloudEvidenceEgressError as exc:
        raise _cloud_evidence_http_error(exc)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.post("/cloud-evidence-authorizations/{authorization_id}/revoke")
def revoke_cloud_evidence_authorization(
    authorization_id: str,
    request: CloudEvidenceAuthorizationRevokeRequest,
):
    try:
        return CloudEvidenceEgressService(
            resolve_runtime_paths()
        ).revoke_authorization(
            case_id=request.case_id,
            authorization_id=authorization_id,
            operator_label=request.operator_label,
            reason=request.reason,
        )
    except CloudEvidenceEgressError as exc:
        raise _cloud_evidence_http_error(exc)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.get("/cloud-evidence-transfers")
def get_cloud_evidence_transfers(
    case_id: str = Query(..., min_length=1, max_length=256),
):
    try:
        return {
            "transfers": CloudEvidenceEgressService(
                resolve_runtime_paths()
            ).list_transfers(case_id),
            "raw_excerpt_in_response": False,
        }
    except CloudEvidenceEgressError as exc:
        raise _cloud_evidence_http_error(exc)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.post("/attachments")
def create_attachment(
    case_id: str = Form(...),
    file: UploadFile = File(...),
):
    try:
        result = stage_attachment(
            resolve_runtime_paths(),
            case_id,
            file.filename,
            file.file,
        )
        return staged_attachment_to_dict(result)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except StagedAttachmentAuditMirrorFailed as exc:
        raise HTTPException(status_code=500, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        detail = _safe_detail(str(exc))
        status_code = 413 if "exceeds maximum size" in detail else 400
        raise HTTPException(status_code=status_code, detail=detail) from exc
    finally:
        file.file.close()


@router.get("/attachments")
def get_attachments(
    case_id: str = Query(...),
    limit: int = Query(50, ge=1, le=50),
):
    try:
        return {
            "attachments": [
                staged_attachment_to_dict(item)
                for item in list_staged_attachments(
                    resolve_runtime_paths(),
                    case_id,
                    limit=limit,
                )
            ]
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.post("/chat")
async def chat(request: AgentChatRequest):
    try:
        service = create_agent_chat_application_service()
        status_code, payload = await service.dispatch_turn(
            resolve_agent_chat_mode(),
            resolve_runtime_paths(),
            case_id=request.case_id,
            user_message=request.message,
            conversation_context=request.conversation_context_payload(),
            material_refs=request.material_refs_payload(),
        )
        return JSONResponse(status_code=status_code, content=payload)
    except (AgentChatBackendUnavailable, AgentChatConfigurationError) as exc:
        raise HTTPException(status_code=503, detail=_safe_detail(str(exc))) from exc
    except (CaseReadNotFound, CaseMigrationFailed, RunNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except (AgentRuntimeCapacityExceeded, RunConflict) as exc:
        raise HTTPException(status_code=409, detail=_safe_detail(str(exc))) from exc
    except (AgentRunStartupError, AgentRuntimeCompositionError) as exc:
        raise HTTPException(status_code=503, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.post("/runs", status_code=202)
async def create_run(request: AgentChatRequest):
    try:
        return await create_agent_chat_application_service().start_async_run(
            resolve_agent_chat_mode(),
            resolve_runtime_paths(),
            case_id=request.case_id,
            user_message=request.message,
            conversation_context=request.conversation_context_payload(),
            material_refs=request.material_refs_payload(),
        )
    except (AgentChatBackendUnavailable, AgentChatConfigurationError) as exc:
        raise HTTPException(status_code=503, detail=_safe_detail(str(exc))) from exc
    except (CaseReadNotFound, CaseMigrationFailed, RunNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except (AgentRuntimeCapacityExceeded, RunConflict) as exc:
        raise HTTPException(status_code=409, detail=_safe_detail(str(exc))) from exc
    except (AgentRunStartupError, AgentRuntimeCompositionError) as exc:
        raise HTTPException(status_code=503, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.get("/runs")
def list_runs(
    case_id: str = Query(..., min_length=1, max_length=256),
    limit: int = Query(20, ge=1, le=50),
):
    try:
        return get_agent_run_application_service().list_runs(
            resolve_runtime_paths(),
            case_id=case_id,
            limit=limit,
        )
    except (AgentRunNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


@router.post("/runs/{run_id}/cancel")
async def cancel_run(
    run_id: str,
    request: AgentRunCancelRequest,
):
    try:
        status_code, payload = await get_agent_run_application_service().cancel_run(
            resolve_runtime_paths(),
            case_id=request.case_id,
            run_id=run_id,
        )
        return JSONResponse(status_code=status_code, content=payload)
    except (AgentRunNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except (RunConflict, ValueError) as exc:
        raise HTTPException(status_code=409, detail=_safe_detail(str(exc))) from exc
    except (AuditMirrorError, OSError) as exc:
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": "runtime_cancel_audit_mirror_unknown",
                    "message": _safe_detail(str(exc)),
                    "decision_committed": True,
                    "retry_requires_exact_payload": True,
                }
            },
        )


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    try:
        return get_agent_run_application_service().get_run(
            resolve_runtime_paths(),
            run_id=run_id,
        )
    except AgentRunNotFound as exc:
        raise HTTPException(status_code=404, detail=_safe_detail(str(exc))) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_safe_detail(str(exc))) from exc


def _safe_detail(message: str) -> str:
    blocked = ["MiniMax_API_KEY"]
    secret_value = os.environ.get("MiniMax_API_KEY", "")
    if secret_value:
        blocked.append(secret_value)
    safe = message
    for value in blocked:
        safe = safe.replace(value, "[secret]")
    return safe


def _confirmation_validation_http_error(
    exc: RuntimeConfirmationValidationError,
) -> HTTPException:
    status_code = 404 if exc.code == "confirmation_not_found" else 400
    return _confirmation_http_error(status_code, exc.code, exc)


def _confirmation_http_error(
    status_code: int,
    code: str,
    exc: Exception,
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={
            "code": code,
            "message": _safe_detail(str(exc)),
        },
    )


def _action_approval_validation_http_error(
    exc: ActionApprovalValidationError,
) -> HTTPException:
    status_code = 404 if exc.code == "action_approval_not_found" else 400
    return _action_approval_http_error(status_code, exc.code, exc)


def _action_approval_http_error(
    status_code: int,
    code: str,
    exc: Exception,
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={
            "code": code,
            "message": _safe_detail(str(exc)),
        },
    )


def _cloud_evidence_http_error(exc: CloudEvidenceEgressError) -> HTTPException:
    status_code = (
        404
        if isinstance(exc, CloudEvidenceAuthorizationUnavailable)
        else 409
        if isinstance(exc, CloudEvidenceTransferConflict)
        else 400
        if isinstance(exc, CloudEvidenceScopeInvalid)
        else 500
    )
    return HTTPException(
        status_code=status_code,
        detail={
            "code": exc.code,
            "message": _safe_detail(str(exc)),
            "raw_excerpt_in_error": False,
        },
    )
