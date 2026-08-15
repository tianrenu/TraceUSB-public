from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.settings import resolve_runtime_paths
from app.services.cases import safe_case_dir
from app.services.tasks import (
    InvalidTaskTransitionError,
    TaskNotFoundError,
    TaskValidationError,
    create_task,
    transition_task,
    update_task_metadata,
)


router = APIRouter(prefix="/api/cases/{case_id}/tasks", tags=["tasks"])


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    status: str = "ready"
    priority: int = Field(default=50, ge=0, le=100)
    blocker_reason: str = ""
    related_evidence_id: str | None = None
    source: str = "manual"
    source_ref: str = ""


class TaskTransitionRequest(BaseModel):
    to_status: str
    blocker_reason: str = ""
    note: str = ""
    new_evidence_id: str | None = None


class TaskMetadataRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    priority: int | None = Field(default=None, ge=0, le=100)
    blocker_reason: str | None = None
    related_evidence_id: str | None = None
    source_ref: str | None = None

    def supplied_updates(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


@router.post("")
def create_case_task(case_id: str, request: TaskCreateRequest):
    runtime = resolve_runtime_paths()
    try:
        task = create_task(
            case_dir=safe_case_dir(runtime, case_id),
            case_id=case_id,
            title=request.title,
            status=request.status,
            priority=request.priority,
            blocker_reason=request.blocker_reason,
            related_evidence_id=request.related_evidence_id,
            source=request.source,
            source_ref=request.source_ref,
        )
        return {"task": task, "audit": {"action_type": "task.created"}}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (TaskValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{task_id}/transition")
def transition_case_task(case_id: str, task_id: str, request: TaskTransitionRequest):
    runtime = resolve_runtime_paths()
    try:
        return transition_task(
            case_dir=safe_case_dir(runtime, case_id),
            case_id=case_id,
            task_id=task_id,
            to_status=request.to_status,
            blocker_reason=request.blocker_reason,
            note=request.note,
            new_evidence_id=request.new_evidence_id,
        )
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTaskTransitionError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "invalid_task_transition",
                "from_status": exc.from_status,
                "to_status": exc.to_status,
                "allowed_to_status": exc.allowed_to_status,
            },
        ) from exc
    except (TaskValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/{task_id}/metadata")
def update_case_task_metadata(case_id: str, task_id: str, request: TaskMetadataRequest):
    runtime = resolve_runtime_paths()
    try:
        task = update_task_metadata(
            case_dir=safe_case_dir(runtime, case_id),
            case_id=case_id,
            task_id=task_id,
            updates=request.supplied_updates(),
        )
        return {"task": task, "audit": {"action_type": "task.updated"}}
    except TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (TaskValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
