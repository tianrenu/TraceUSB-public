from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.settings import resolve_runtime_paths
from app.services.case_status import build_case_status
from app.services.ai_context import list_agent_loop_contexts, read_agent_loop_context
from app.services.case_read import (
    CaseReadNotFound,
    list_audit_events,
    list_cases,
    list_commands,
    list_evidence,
    list_tasks,
    read_case,
    read_graph,
)
from app.services.evidence_pack import retrieve_evidence_pack
from app.services.evidence_search import search_evidence
from app.services.notebook import build_case_notebook
from app.services.mission_control import build_case_mission
from app.services.case_findings import build_case_findings
from app.services.case_dossier import build_case_dossier, build_case_dossier_v2
from app.services.response_guidance import build_response_guidance
from app.services.artifact_view import read_case_artifact


router = APIRouter(prefix="/api", tags=["case-read"])


class EvidencePackRequest(BaseModel):
    query: str
    limit: int = 8
    snippet_chars: int = 700


@router.get("/cases")
def get_cases():
    return {"cases": list_cases(resolve_runtime_paths())}


@router.get("/cases/{case_id}")
def get_case(case_id: str):
    return _read_or_404(lambda: read_case(resolve_runtime_paths(), case_id))


@router.get("/cases/{case_id}/ai/contexts")
def get_case_ai_contexts(case_id: str):
    return _read_or_404(lambda: list_agent_loop_contexts(resolve_runtime_paths(), case_id))


@router.get("/cases/{case_id}/ai/contexts/{context_id}")
def get_case_ai_context(case_id: str, context_id: str):
    return _read_or_404(
        lambda: read_agent_loop_context(resolve_runtime_paths(), case_id, context_id)
    )


@router.get("/cases/{case_id}/graph")
def get_case_graph(case_id: str):
    return _read_or_404(lambda: read_graph(resolve_runtime_paths(), case_id))


@router.get("/cases/{case_id}/evidence")
def get_case_evidence(case_id: str):
    return _read_or_404(lambda: {"evidence": list_evidence(resolve_runtime_paths(), case_id)})


@router.get("/cases/{case_id}/evidence/search")
def search_case_evidence(
    case_id: str,
    q: str,
    source_type: str | None = None,
    limit: int = 50,
):
    return _read_or_404(
        lambda: search_evidence(
            resolve_runtime_paths(),
            case_id,
            q,
            source_type=source_type,
            limit=limit,
        )
    )


@router.post("/cases/{case_id}/evidence-pack/retrieve")
def retrieve_case_evidence_pack(case_id: str, request: EvidencePackRequest):
    return _read_or_404(
        lambda: retrieve_evidence_pack(
            resolve_runtime_paths(),
            case_id,
            request.query,
            limit=request.limit,
            snippet_chars=request.snippet_chars,
        )
    )


@router.get("/cases/{case_id}/tasks")
def get_case_tasks(case_id: str):
    return _read_or_404(lambda: {"tasks": list_tasks(resolve_runtime_paths(), case_id)})


@router.get("/cases/{case_id}/commands")
def get_case_commands(case_id: str):
    return _read_or_404(lambda: {"commands": list_commands(resolve_runtime_paths(), case_id)})


@router.get("/cases/{case_id}/audit")
def get_case_audit(case_id: str):
    return _read_or_404(
        lambda: {"audit_events": list_audit_events(resolve_runtime_paths(), case_id)}
    )


@router.get("/cases/{case_id}/artifacts/view")
def view_case_artifact(
    case_id: str,
    ref_type: str,
    ref: str,
    artifact: str = "raw",
    offset: int = 0,
    limit: int = 65536,
):
    return _read_or_404(
        lambda: read_case_artifact(
            resolve_runtime_paths(),
            case_id,
            ref_type,
            ref,
            artifact=artifact,
            offset=offset,
            limit=limit,
        )
    )


@router.get("/cases/{case_id}/notebook")
def get_case_notebook(case_id: str):
    return _read_or_404(lambda: build_case_notebook(resolve_runtime_paths(), case_id))


@router.get("/cases/{case_id}/mission")
def get_case_mission(case_id: str):
    return _read_or_404(lambda: build_case_mission(resolve_runtime_paths(), case_id))


@router.get("/cases/{case_id}/findings")
def get_case_findings(case_id: str):
    return _read_or_404(lambda: build_case_findings(resolve_runtime_paths(), case_id))


@router.get("/cases/{case_id}/dossier")
def get_case_dossier(case_id: str):
    return _read_or_404(lambda: build_case_dossier_v2(resolve_runtime_paths(), case_id))


@router.get("/cases/{case_id}/dossier/v1")
def get_case_dossier_v1(case_id: str):
    """Compatibility projection for pre-v2 inspectors."""

    return _read_or_404(lambda: build_case_dossier(resolve_runtime_paths(), case_id))


@router.get("/cases/{case_id}/response-guidance")
def get_case_response_guidance(case_id: str):
    return _read_or_404(
        lambda: build_response_guidance(resolve_runtime_paths(), case_id)
    )


@router.get("/cases/{case_id}/status")
def get_case_status(case_id: str):
    return _read_or_404(lambda: build_case_status(resolve_runtime_paths(), case_id))


def _read_or_404(read_action):
    try:
        return read_action()
    except (CaseReadNotFound, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
