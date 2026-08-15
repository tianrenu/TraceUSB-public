from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.settings import resolve_runtime_paths
from app.services.minimax_client import MiniMaxNotConfigured
from app.services.orchestrator import MAX_AGENT_LOOP_STEPS, run_ai_direct_command_loop
from app.services.progress_notes import render_progress_note
from app.services.recommendations import generate_case_recommendations


router = APIRouter(prefix="/api/ai", tags=["ai"])


class ProgressNoteRequest(BaseModel):
    current_progress: str = ""
    facts: list[str] = Field(default_factory=list)
    judgment: str = ""
    bottlenecks: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    high_confidence_judgments: list[str] | None = None
    hypotheses: list[str] | None = None
    customer_questions: list[str] | None = None
    executed_commands: list[str] | None = None
    new_evidence_ids: list[str] | None = None


class DirectCommandLoopRequest(BaseModel):
    case_id: str
    objective: str
    max_steps: int = Field(default=MAX_AGENT_LOOP_STEPS, ge=1, le=MAX_AGENT_LOOP_STEPS)
    use_evidence_pack: bool = False
    evidence_pack_query: str | None = None


class RecommendationsRequest(BaseModel):
    case_id: str
    focus: str = ""
    use_evidence_pack: bool = False
    evidence_pack_query: str | None = None


@router.post("/progress-note")
def create_progress_note(request: ProgressNoteRequest):
    return {
        "markdown": render_progress_note(
            current_progress=request.current_progress,
            facts=request.facts,
            judgment=request.judgment,
            bottlenecks=request.bottlenecks,
            next_steps=request.next_steps,
            high_confidence_judgments=request.high_confidence_judgments,
            hypotheses=request.hypotheses,
            customer_questions=request.customer_questions,
            executed_commands=request.executed_commands,
            new_evidence_ids=request.new_evidence_ids,
        )
    }


@router.post("/direct-command-loop")
async def create_direct_command_loop(request: DirectCommandLoopRequest):
    runtime = resolve_runtime_paths()
    try:
        return await run_ai_direct_command_loop(
            runtime=runtime,
            case_id=request.case_id,
            objective=request.objective,
            max_steps=request.max_steps,
            use_evidence_pack=request.use_evidence_pack,
            evidence_pack_query=request.evidence_pack_query,
        )
    except MiniMaxNotConfigured as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "minimax_not_configured",
                "message": "MiniMax is not configured. Configure the API key before starting AI Direct Command.",
            },
        ) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, FileExistsError, NotADirectoryError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/recommendations")
async def create_ai_recommendations(request: RecommendationsRequest):
    runtime = resolve_runtime_paths()
    try:
        return await generate_case_recommendations(
            runtime=runtime,
            case_id=request.case_id,
            focus=request.focus,
            use_evidence_pack=request.use_evidence_pack,
            evidence_pack_query=request.evidence_pack_query,
        )
    except MiniMaxNotConfigured as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "minimax_not_configured",
                "message": "MiniMax is not configured. Configure the API key before generating AI Recommendations.",
            },
        ) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, FileExistsError, NotADirectoryError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/progress-note/sample")
def create_sample_progress_note():
    return {
        "markdown": render_progress_note(
            current_progress="已导入内置 multi-hop-trace-001 样例并完成边界日志初步关联。",
            facts=[
                "EV-SAMPLE-001 显示通报 IOC 已命中边界通信日志。",
                "EV-SAMPLE-002 显示候选内网地址仍需结合 NAT 与 DHCP 证据确认。",
            ],
            judgment="当前优先推进 NAT 回溯与 Windows Quick Triage，不把候选主机直接写成最终事实。",
            bottlenecks=["缺少目标时间窗内完整 NAT 映射与主机活体采集输出。"],
            next_steps=[
                "导入路由器 NAT 日志并关联边界日志时间窗。",
                "对候选 Windows 主机执行网络连接与进程采集命令。",
            ],
            high_confidence_judgments=["边界通信命中具备继续溯源价值。"],
            hypotheses=["候选内网地址可能对应下游 Windows 终端，需要后续 evidence_id 验证。"],
            customer_questions=["请补充目标时间窗内路由器 NAT 日志和 DHCP 租约记录。"],
            executed_commands=["CMD-SAMPLE-001: echo sample command placeholder"],
            new_evidence_ids=["EV-SAMPLE-001", "EV-SAMPLE-002"],
        )
    }
