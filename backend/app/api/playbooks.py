import subprocess

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.settings import resolve_runtime_paths
from app.services.playbooks.windows_quick_triage import (
    WindowsQuickTriageNotFound,
    run_windows_quick_triage,
)


router = APIRouter(prefix="/api/playbooks", tags=["playbooks"])


class WindowsQuickTriageRequest(BaseModel):
    case_id: str
    run_id: str | None = None
    target_host: str | None = None


@router.post("/windows-quick-triage/run")
def post_windows_quick_triage(request: WindowsQuickTriageRequest):
    try:
        return run_windows_quick_triage(
            runtime=resolve_runtime_paths(),
            case_id=request.case_id,
            run_id=_blank_to_none(request.run_id),
            target_host=_blank_to_none(request.target_host),
        )
    except WindowsQuickTriageNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except subprocess.TimeoutExpired as exc:
        timeout_seconds = exc.timeout if exc.timeout is not None else 0
        raise HTTPException(
            status_code=504,
            detail={
                "error": "quick_triage_timeout",
                "timeout_seconds": timeout_seconds,
                "message": f"Windows Quick Triage timed out after {timeout_seconds} seconds.",
            },
        ) from exc
    except (ValueError, FileExistsError, NotADirectoryError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None

