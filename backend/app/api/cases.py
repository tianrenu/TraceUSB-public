from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr

from app.api.settings import resolve_runtime_paths
from app.services.audit import AuditMirrorError
from app.services.case_bootstrap import (
    CaseBootstrapAuthorityError,
    complete_case_bootstrap,
    read_case_bootstrap,
)
from app.services.case_read import CaseReadNotFound
from app.services.cases import (
    CaseAlreadyExistsError,
    CaseCreationCleanupError,
    create_case_workspace_strict,
)


router = APIRouter(prefix="/api", tags=["cases"])


class CreateCaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: StrictStr
    name: StrictStr
    customer_name: StrictStr = ""


class CompleteCaseBootstrapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operator_label: StrictStr
    authorization_basis: StrictStr
    authorized_target_scope: StrictStr
    investigation_objective: StrictStr
    authorization_confirmed: StrictBool


@router.post("/cases")
def create_case(request: CreateCaseRequest):
    runtime = resolve_runtime_paths()
    try:
        case = create_case_workspace_strict(
            runtime=runtime,
            case_id=request.case_id,
            name=request.name,
            customer_name=request.customer_name,
        )
    except CaseAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail="Case already exists.") from exc
    except CaseCreationCleanupError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "case_create_outcome_unknown",
                "message": "Case creation failed and cleanup could not be verified.",
            },
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(
            status_code=500,
            detail="Case workspace could not be created.",
        ) from exc

    return {
        "case_id": case.case_id,
        "name": case.name,
        "customer_name": case.customer_name,
        "status": "active",
        "case_dir_abs": str(case.case_dir_abs),
        "case_dir_rel": case.case_dir_rel,
        "created": True,
    }


@router.get("/cases/{case_id}/bootstrap")
def get_case_bootstrap(case_id: str):
    runtime = resolve_runtime_paths()
    try:
        return read_case_bootstrap(runtime, case_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CaseReadNotFound as exc:
        raise HTTPException(status_code=404, detail="Case not found.") from exc
    except CaseBootstrapAuthorityError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "case_bootstrap_authority_invalid",
                "message": "The latest Case bootstrap authority is invalid.",
            },
        ) from exc


@router.post("/cases/{case_id}/bootstrap")
def post_case_bootstrap(
    case_id: str,
    request: CompleteCaseBootstrapRequest,
):
    runtime = resolve_runtime_paths()
    try:
        return complete_case_bootstrap(
            runtime,
            case_id,
            operator_label=request.operator_label,
            authorization_basis=request.authorization_basis,
            authorized_target_scope=request.authorized_target_scope,
            investigation_objective=request.investigation_objective,
            authorization_confirmed=request.authorization_confirmed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CaseReadNotFound as exc:
        raise HTTPException(status_code=404, detail="Case not found.") from exc
    except AuditMirrorError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "case_bootstrap_audit_mirror_failed",
                "message": "Case bootstrap was committed but its Audit mirror failed.",
                "bootstrap_committed": True,
                "retry_requires_exact_payload": True,
            },
        ) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "case_bootstrap_failed",
                "message": "Case bootstrap could not be completed.",
            },
        ) from exc
