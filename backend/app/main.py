from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.ai import router as ai_router
from app.api.agent import router as agent_router
from app.api.blocker_recovery import router as blocker_recovery_router
from app.api.case_archives import router as case_archives_router
from app.api.case_read import router as case_read_router
from app.api.cases import router as cases_router
from app.api.commands import router as commands_router
from app.api.exports import router as exports_router
from app.api.events import router as events_router
from app.api.health import router as health_router
from app.api.imports import router as imports_router
from app.api.investigation_handoffs import (
    router as investigation_handoffs_router,
)
from app.api.linux_triage_analysis import router as linux_triage_analysis_router
from app.api.mapping import router as mapping_router
from app.api.nat_trace import router as nat_trace_router
from app.api.persistence_analysis import router as persistence_analysis_router
from app.api.playbooks import router as playbooks_router
from app.api.readiness import router as readiness_router
from app.api.reports import router as reports_router
from app.api.settings import router as settings_router
from app.api.tasks import router as tasks_router
from app.api.timeline import router as timeline_router
from app.api.traceability import router as traceability_router
from app.api.triage_correlation import router as triage_correlation_router
from app.api.web_log_analysis import router as web_log_analysis_router
from app.api.settings import resolve_runtime_paths
from app.application.agent_runs import get_agent_run_application_service


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    service = get_agent_run_application_service()
    service.recover_expired_owners(resolve_runtime_paths())
    try:
        yield
    finally:
        await service.registry.shutdown()


def create_app(frontend_dist: Path | None = None) -> FastAPI:
    traceusb_app = FastAPI(title="TraceUSB", version="0.1.0", lifespan=_lifespan)
    traceusb_app.include_router(settings_router)
    traceusb_app.include_router(cases_router)
    traceusb_app.include_router(case_read_router)
    traceusb_app.include_router(case_archives_router)
    traceusb_app.include_router(imports_router)
    traceusb_app.include_router(investigation_handoffs_router)
    traceusb_app.include_router(mapping_router)
    traceusb_app.include_router(nat_trace_router)
    traceusb_app.include_router(triage_correlation_router)
    traceusb_app.include_router(persistence_analysis_router)
    traceusb_app.include_router(traceability_router)
    traceusb_app.include_router(timeline_router)
    traceusb_app.include_router(events_router)
    traceusb_app.include_router(exports_router)
    traceusb_app.include_router(commands_router)
    traceusb_app.include_router(playbooks_router)
    traceusb_app.include_router(ai_router)
    traceusb_app.include_router(agent_router)
    traceusb_app.include_router(tasks_router)
    traceusb_app.include_router(blocker_recovery_router)
    traceusb_app.include_router(web_log_analysis_router)
    traceusb_app.include_router(linux_triage_analysis_router)
    traceusb_app.include_router(reports_router)
    traceusb_app.include_router(readiness_router)
    traceusb_app.include_router(health_router)

    resolved_frontend_dist = (
        Path(__file__).resolve().parents[2] / "frontend" / "dist"
        if frontend_dist is None
        else Path(frontend_dist)
    )
    if (resolved_frontend_dist / "index.html").is_file():
        traceusb_app.mount(
            "/",
            StaticFiles(directory=resolved_frontend_dist, html=True),
            name="frontend",
        )

    return traceusb_app


app = create_app()
