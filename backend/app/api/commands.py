from dataclasses import asdict
from pathlib import Path
import subprocess

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.settings import resolve_runtime_paths
from app.services.action_approvals import (
    ActionApprovalBusy,
    ActionApprovalConflict,
    ActionApprovalOrphaned,
    ActionApprovalOutcomeUnknown,
    ActionApprovalValidationError,
)
from app.services.command_executor import (
    CommandActionApprovalRequired,
    CommandExecutionUncertain,
    CommandPolicyContext,
    CommandPolicyContextInvalid,
    CommandPolicyExecutionUnknown,
    execute_command,
)


router = APIRouter(prefix="/api/commands", tags=["commands"])


class RunCommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    command_id: str
    command_text: str
    shell_type: str = "powershell"
    cwd: str | None = None
    timeout_seconds: int = Field(default=120, gt=0)
    target: str = Field(default="", max_length=1_000)
    purpose: str = Field(default="", max_length=2_000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=20)
    task_ids: list[str] = Field(default_factory=list, max_length=20)
    policy_approval_id: str | None = Field(
        default=None,
        pattern=r"^APRV-[0-9A-F]{24}$",
    )


@router.post("/run")
def run_command(request: RunCommandRequest):
    if request.shell_type.lower() not in {"powershell", "cmd"}:
        raise HTTPException(status_code=400, detail=f"Unsupported shell_type: {request.shell_type}")

    runtime = resolve_runtime_paths()
    try:
        result = execute_command(
            runtime=runtime,
            case_id=request.case_id,
            command_id=request.command_id,
            command_text=request.command_text,
            shell_type=request.shell_type,
            cwd=Path(request.cwd) if request.cwd else None,
            timeout_seconds=request.timeout_seconds,
            policy_context=CommandPolicyContext(
                source_type="direct_command",
                source_ref=request.command_id,
                target=request.target,
                purpose=request.purpose,
                evidence_ids=tuple(request.evidence_ids),
                task_ids=tuple(request.task_ids),
                policy_approval_id=request.policy_approval_id or "",
            ),
        )
    except CommandActionApprovalRequired as exc:
        approval = exc.approval
        return JSONResponse(
            status_code=428,
            content={
                "detail": {
                    "code": "action_approval_required",
                    "message": "This exact high-risk action requires operator approval.",
                    "approval": {
                        "approval_id": approval["approval_id"],
                        "status": approval["status"],
                        "policy_version": approval["policy_version"],
                        "policy_profile": approval["policy_profile"],
                        "action_digest": approval["action_digest"],
                        "target": approval["target"],
                        "purpose": approval["purpose"],
                        "risk_tier": approval["risk_tier"],
                        "risk_categories": approval["risk_categories"],
                        "approval_expires_at": approval["approval_expires_at"],
                        "one_action": True,
                        "one_use": True,
                    },
                    "audit_refs": list(exc.audit_refs),
                    "command_executed": False,
                }
            },
        )
    except (ActionApprovalValidationError, CommandPolicyContextInvalid) as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "code": getattr(exc, "code", "command_policy_context_invalid"),
                "message": str(exc),
            },
        ) from exc
    except (ActionApprovalConflict, ActionApprovalOrphaned, ActionApprovalBusy) as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": getattr(exc, "code", "action_approval_conflict"),
                "message": str(exc),
            },
        ) from exc
    except ActionApprovalOutcomeUnknown as exc:
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": exc.code,
                    "message": str(exc),
                    "approval_id": exc.approval_id,
                    "command_executed": False,
                    "retry_forbidden": True,
                }
            },
        )
    except CommandPolicyExecutionUnknown as exc:
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": "command_policy_outcome_unknown",
                    "message": str(exc),
                    "approval_id": exc.approval_id,
                    "retry_forbidden": True,
                }
            },
        )
    except CommandExecutionUncertain as exc:
        return JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": "command_policy_outcome_unknown",
                    "message": str(exc),
                    "approval_id": exc.result.policy_approval_id,
                    "command_id": exc.result.command_id,
                    "evidence_id": exc.result.evidence_id,
                    "retry_forbidden": True,
                }
            },
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except subprocess.TimeoutExpired as exc:
        timeout_seconds = exc.timeout if exc.timeout is not None else request.timeout_seconds
        raise HTTPException(
            status_code=504,
            detail={
                "error": "command_timeout",
                "timeout_seconds": timeout_seconds,
                "command_id": request.command_id,
                "message": f"Command timed out after {timeout_seconds} seconds: {request.command_text}",
            },
        ) from exc
    except (ValueError, FileExistsError, NotADirectoryError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return asdict(result)
