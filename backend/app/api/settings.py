import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.config import get_minimax_status
from app.core.paths import RuntimePaths
from app.services.case_read import list_cases
from app.services.cases import safe_case_dir, validate_case_id
from app.services.runtime_settings import (
    choose_active_case,
    read_runtime_settings,
    write_runtime_settings,
)


router = APIRouter(prefix="/api", tags=["settings"])


class ActiveCaseRequest(BaseModel):
    case_id: str


def resolve_runtime_paths() -> RuntimePaths:
    configured_home = os.environ.get("TRACEUSB_HOME")
    if configured_home:
        return RuntimePaths.from_home(configured_home)

    cwd = Path.cwd().resolve()
    if cwd.name.lower() == "backend" and (cwd / "app").is_dir():
        return RuntimePaths.from_home(cwd.parent)
    return RuntimePaths.from_home(cwd)


@router.get("/settings")
def get_settings():
    runtime = resolve_runtime_paths()
    return _settings_response(runtime)


@router.put("/settings/active-case")
def update_active_case(request: ActiveCaseRequest):
    runtime = resolve_runtime_paths()
    case_id = request.case_id.strip()
    try:
        validate_case_id(case_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    available_cases = list_cases(runtime)
    available_case_ids = {case["case_id"] for case in available_cases}
    if case_id not in available_case_ids:
        raise HTTPException(status_code=404, detail="Case not found.")

    try:
        safe_case_dir(runtime, case_id)
        persisted = read_runtime_settings(runtime.config_dir)
        write_runtime_settings(
            runtime.config_dir,
            active_case_id=case_id,
            recent_case_ids=persisted.recent_case_ids,
        )
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="Failed to write runtime settings.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _settings_response(runtime, available_cases=available_cases)


def _settings_response(
    runtime: RuntimePaths,
    *,
    available_cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    available_cases = (
        available_cases if available_cases is not None else list_cases(runtime)
    )
    persisted = read_runtime_settings(runtime.config_dir)
    selected = choose_active_case(
        persisted=persisted,
        available_case_ids=[case["case_id"] for case in available_cases],
    )

    return {
        "minimax": get_minimax_status(config_dir=runtime.config_dir),
        "traceusb_home_abs": str(runtime.traceusb_home),
        "cases_root_abs": str(runtime.cases_root.resolve()),
        "default_cases_root_abs": str(runtime.cases_root.resolve()),
        "active_case_id": selected.active_case_id,
        "available_cases": available_cases,
        "recent_case_ids": selected.recent_case_ids,
        "warnings": selected.warnings,
        "admin": {
            "is_admin": _is_admin(),
        },
        "agent_loop_max_steps": 10,
    }


def _is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False
