from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.settings import resolve_runtime_paths
from app.services.nat_trace import (
    DEFAULT_TIME_WINDOW_MINUTES,
    NatTraceNotFound,
    NatTraceOptions,
    run_nat_trace,
)


router = APIRouter(prefix="/api", tags=["nat-trace"])


class NatTraceRequest(BaseModel):
    foreign_ioc: str | None = None
    public_egress_ip: str | None = None
    router_interface: str | None = None
    time_window_minutes: int = Field(default=DEFAULT_TIME_WINDOW_MINUTES, ge=0, le=1440)
    commit: bool = False


@router.post("/cases/{case_id}/nat-trace")
def post_case_nat_trace(case_id: str, request: NatTraceRequest):
    try:
        return run_nat_trace(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            options=NatTraceOptions(
                foreign_ioc=_blank_to_none(request.foreign_ioc),
                public_egress_ip=_blank_to_none(request.public_egress_ip),
                router_interface=_blank_to_none(request.router_interface),
                time_window_minutes=request.time_window_minutes,
                commit=request.commit,
            ),
        )
    except NatTraceNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
