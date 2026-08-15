from fastapi import APIRouter

from app.api.settings import resolve_runtime_paths
from app.services.readiness import build_readiness_report


router = APIRouter(prefix="/api", tags=["readiness"])


@router.get("/system/readiness")
def get_system_readiness():
    return build_readiness_report(resolve_runtime_paths())
