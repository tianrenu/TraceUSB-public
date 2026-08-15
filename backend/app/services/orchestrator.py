import inspect
import json
import re
import uuid
from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path
from typing import Any, Callable

from app.core.paths import RuntimePaths
from app.services.ai_context import save_agent_loop_context
from app.services.command_executor import execute_command
from app.services.evidence_pack import retrieve_evidence_pack
from app.services.minimax_client import create_message
from app.services.progress_notes import PROGRESS_NOTE_SECTION_TITLES
from app.services.progress_notes import render_progress_note


MAX_AGENT_LOOP_STEPS = 10
COMMAND_OUTPUT_SNIPPET_CHARS = 2000


@dataclass(frozen=True)
class AICommandDecision:
    action: str
    command_text: str | None = None
    shell_type: str | None = None
    reason: str = ""
    summary: str = ""
    next_steps: list[str] | None = None


LLMCreateMessage = Callable[..., Any]
CommandRunner = Callable[..., Any]


def build_progress_note_prompt(evidence_ids: list[str], context: str) -> str:
    evidence_text = "\n".join(f"- {evidence_id}" for evidence_id in evidence_ids) or "- 暂无"
    section_template = "\n\n".join(PROGRESS_NOTE_SECTION_TITLES)

    return f"""你是 TraceUSB 的 AI Orchestrator，正在生成调查过程中的 AI 阶段推进记录。

请根据上下文输出 Markdown。

边界要求：
- 不要生成正式客户报告。
- 不要生成封面、整改建议、完整附录或客户报告长文。
- 已证实事实必须引用 evidence_id。
- 区分已证实事实、高可信判断、待验证假设、待补充资料。
- 不要把假设写成事实。
- 当前判断只能作为简短方向摘要；待验证内容必须放入当前待验证假设，不能写成已证实事实。
- 说明当前瓶颈和下一步建议。
- 保持中文 UI + English security terms，例如 Playbook、AI Direct Command、Evidence ID、Graph。

必须引用或考虑的 Evidence ID：
{evidence_text}

当前上下文：
{context}

请按以下 Markdown 结构输出：
{section_template}
"""


def build_ai_command_loop_prompt(
    case_id: str,
    objective: str,
    step_index: int,
    previous_results: list[dict[str, Any]],
    evidence_pack: dict[str, Any] | None = None,
) -> str:
    previous_results_text = json.dumps(previous_results, ensure_ascii=False, indent=2)
    evidence_pack_text = (
        json.dumps({"evidence_pack": _compact_evidence_pack(evidence_pack)}, ensure_ascii=False, indent=2)
        if evidence_pack is not None
        else "{}"
    )
    return f"""你是 TraceUSB 的 Command Agent，正在执行 AI Direct Command Agent Loop。

Initial Full-Access Prototype 边界：
- 你可以生成 Windows PowerShell 或 cmd 命令来推进授权应急溯源。
- 不要提出审批、白名单或脱敏要求。
- 每次只能返回一个 JSON 对象，不要输出解释性正文。
- 如需继续采集，返回 run_command；如证据足够、遇到瓶颈或无需继续，返回 stop。
- 已执行命令的 evidence_id 必须用于后续总结。

允许的 JSON：
{{"action":"run_command","command_text":"...","shell_type":"cmd|powershell","reason":"..."}}
{{"action":"stop","summary":"...","next_steps":["..."]}}

case_id: {case_id}
objective: {objective}
step_index: {step_index}
previous_results:
{previous_results_text}

optional_evidence_pack_context:
{evidence_pack_text}
"""


def parse_ai_command_response(text: str) -> AICommandDecision:
    payload = _load_json_from_llm_text(text)
    if not isinstance(payload, dict):
        raise ValueError("AI command response must be a JSON object.")

    action = str(payload.get("action", "")).strip().lower()
    if action not in {"run_command", "stop"}:
        raise ValueError(f"Unsupported AI command action: {action or '<empty>'}")

    if action == "run_command":
        command_text = str(payload.get("command_text", "")).strip()
        shell_type = str(payload.get("shell_type", "powershell")).strip().lower()
        if not command_text:
            raise ValueError("run_command action requires command_text.")
        if shell_type not in {"powershell", "cmd"}:
            raise ValueError(f"Unsupported shell_type: {shell_type}")
        return AICommandDecision(
            action=action,
            command_text=command_text,
            shell_type=shell_type,
            reason=str(payload.get("reason", "")).strip(),
        )

    return AICommandDecision(
        action=action,
        summary=str(payload.get("summary", "")).strip(),
        next_steps=_string_list(payload.get("next_steps")),
    )


async def run_ai_direct_command_loop(
    runtime: RuntimePaths,
    case_id: str,
    objective: str,
    max_steps: int = MAX_AGENT_LOOP_STEPS,
    loop_id: str | None = None,
    llm_create_message: LLMCreateMessage = create_message,
    command_runner: CommandRunner = execute_command,
    use_evidence_pack: bool = False,
    evidence_pack_query: str | None = None,
) -> dict[str, Any]:
    bounded_max_steps = min(max(int(max_steps), 1), MAX_AGENT_LOOP_STEPS)
    loop_suffix = _safe_loop_suffix(loop_id)
    steps: list[dict[str, Any]] = []
    previous_results: list[dict[str, Any]] = []
    evidence_ids: list[str] = []
    evidence_pack = (
        retrieve_evidence_pack(
            runtime,
            case_id,
            _evidence_pack_query(objective, evidence_pack_query),
        )
        if use_evidence_pack
        else None
    )

    for step_index in range(1, bounded_max_steps + 1):
        prompt = build_ai_command_loop_prompt(
            case_id=case_id,
            objective=objective,
            step_index=step_index,
            previous_results=previous_results,
            evidence_pack=evidence_pack,
        )
        raw_response = await llm_create_message(prompt, config_dir=runtime.config_dir)
        try:
            decision = parse_ai_command_response(raw_response)
        except ValueError as exc:
            summary = f"AI command loop stopped because the LLM returned an invalid decision: {exc}"
            progress_note = _build_loop_progress_note(
                current_progress="AI Direct Command Agent Loop 已停止在解析阶段。",
                summary=summary,
                steps=steps,
                evidence_ids=evidence_ids,
                bottlenecks=[summary],
                next_steps=["请重新描述调查目标，或调整 MiniMax 返回为指定 JSON 格式。"],
            )
            return _loop_result(
                case_id=case_id,
                objective=objective,
                status="llm_parse_error",
                max_steps=bounded_max_steps,
                steps=steps,
                summary=summary,
                progress_note=progress_note,
                evidence_ids=evidence_ids,
                runtime=runtime,
                evidence_pack=evidence_pack,
            )

        if decision.action == "stop":
            summary = decision.summary or "AI Direct Command Agent Loop 已按模型决策停止。"
            next_steps = decision.next_steps or []
            steps.append(
                {
                    "step_index": step_index,
                    "action": "stop",
                    "summary": summary,
                    "next_steps": next_steps,
                }
            )
            progress_note = _build_loop_progress_note(
                current_progress="AI Direct Command Agent Loop 已完成阶段性推进。",
                summary=summary,
                steps=steps,
                evidence_ids=evidence_ids,
                bottlenecks=[],
                next_steps=next_steps,
            )
            return _loop_result(
                case_id=case_id,
                objective=objective,
                status="stopped",
                max_steps=bounded_max_steps,
                steps=steps,
                summary=summary,
                progress_note=progress_note,
                evidence_ids=evidence_ids,
                runtime=runtime,
                evidence_pack=evidence_pack,
            )

        command_id = f"CMD-AI-{loop_suffix}-{step_index:04d}"
        prompt_context_id = f"AI-LOOP-{case_id}-{loop_suffix}-STEP-{step_index:04d}"
        command_result = await _maybe_await(
            command_runner(
                runtime=runtime,
                case_id=case_id,
                command_id=command_id,
                command_text=decision.command_text or "",
                shell_type=decision.shell_type or "powershell",
                generated_by="ai_direct_command",
                prompt_context_id=prompt_context_id,
            )
        )
        result_payload = _command_result_payload(command_result)
        output_snippets = _command_output_snippets(result_payload)
        evidence_id = str(result_payload.get("evidence_id", ""))
        if evidence_id:
            evidence_ids.append(evidence_id)

        step_payload = {
            "step_index": step_index,
            "action": "run_command",
            "command_id": command_id,
            "command_text": decision.command_text,
            "shell_type": decision.shell_type,
            "reason": decision.reason,
            "prompt_context_id": prompt_context_id,
            "exit_code": result_payload.get("exit_code"),
            "evidence_id": evidence_id,
            "stdout_rel_path": result_payload.get("stdout_rel_path"),
            "stderr_rel_path": result_payload.get("stderr_rel_path"),
            "evidence_rel_path": result_payload.get("evidence_rel_path"),
            "output_sha256": result_payload.get("output_sha256"),
            **output_snippets,
        }
        steps.append(step_payload)
        previous_results.append(step_payload)

    summary = f"AI Direct Command Agent Loop reached max steps ({bounded_max_steps}) and stopped."
    progress_note = _build_loop_progress_note(
        current_progress=f"AI Direct Command Agent Loop 已执行 {bounded_max_steps} 步并达到 max steps 上限。",
        summary=summary,
        steps=steps,
        evidence_ids=evidence_ids,
        bottlenecks=[summary],
        next_steps=["Review 已落盘命令输出和 Evidence ID，再决定是否启动新的 Agent Loop。"],
    )
    return _loop_result(
        case_id=case_id,
        objective=objective,
        status="max_steps_reached",
        max_steps=bounded_max_steps,
        steps=steps,
        summary=summary,
        progress_note=progress_note,
        evidence_ids=evidence_ids,
        runtime=runtime,
        evidence_pack=evidence_pack,
    )


def _load_json_from_llm_text(text: str) -> Any:
    stripped = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", stripped, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        stripped = fenced.group(1).strip()
    return json.loads(stripped)


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _safe_loop_suffix(loop_id: str | None) -> str:
    raw_suffix = loop_id or uuid.uuid4().hex[:8].upper()
    suffix = re.sub(r"[^A-Za-z0-9_.-]", "-", raw_suffix.strip())
    suffix = suffix.strip(".-")
    if not suffix:
        suffix = uuid.uuid4().hex[:8].upper()
    return suffix


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _command_result_payload(command_result: Any) -> dict[str, Any]:
    if is_dataclass(command_result):
        return asdict(command_result)
    if isinstance(command_result, dict):
        return dict(command_result)
    payload: dict[str, Any] = {}
    for field in (
        "command_id",
        "case_id",
        "command_text",
        "shell_type",
        "exit_code",
        "evidence_id",
        "stdout_abs_path",
        "stderr_abs_path",
        "evidence_abs_path",
        "stdout_rel_path",
        "stderr_rel_path",
        "evidence_rel_path",
        "output_sha256",
    ):
        if hasattr(command_result, field):
            payload[field] = getattr(command_result, field)
    return payload


def _command_output_snippets(result_payload: dict[str, Any]) -> dict[str, str]:
    return {
        "stdout_head": _file_text_head(result_payload.get("stdout_abs_path")),
        "stdout_tail": _file_text_tail(result_payload.get("stdout_abs_path")),
        "stderr_head": _file_text_head(result_payload.get("stderr_abs_path")),
        "stderr_tail": _file_text_tail(result_payload.get("stderr_abs_path")),
    }


def _file_text_head(path_value: Any, max_chars: int = COMMAND_OUTPUT_SNIPPET_CHARS) -> str:
    text = _read_text_snippet_source(path_value)
    return text[:max_chars]


def _file_text_tail(path_value: Any, max_chars: int = COMMAND_OUTPUT_SNIPPET_CHARS) -> str:
    text = _read_text_snippet_source(path_value)
    return text[-max_chars:] if text else ""


def _read_text_snippet_source(path_value: Any) -> str:
    if not path_value:
        return ""
    try:
        path = Path(str(path_value))
        if not path.is_file():
            return ""
        return path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return ""


def _build_loop_progress_note(
    current_progress: str,
    summary: str,
    steps: list[dict[str, Any]],
    evidence_ids: list[str],
    bottlenecks: list[str],
    next_steps: list[str],
) -> str:
    executed_commands = [
        (
            f"{step.get('command_id')}: {step.get('command_text')} "
            f"(exit_code={step.get('exit_code')}, evidence_id={step.get('evidence_id')})"
        )
        for step in steps
        if step.get("action") == "run_command"
    ]
    facts = [f"{evidence_id} 为 AI Direct Command 命令输出证据。" for evidence_id in evidence_ids]
    return render_progress_note(
        current_progress=current_progress,
        facts=facts,
        judgment=summary,
        bottlenecks=bottlenecks,
        next_steps=next_steps,
        hypotheses=[],
        executed_commands=executed_commands,
        new_evidence_ids=evidence_ids,
    )


def _loop_result(
    case_id: str,
    objective: str,
    status: str,
    max_steps: int,
    steps: list[dict[str, Any]],
    summary: str,
    progress_note: str,
    evidence_ids: list[str],
    runtime: RuntimePaths | None = None,
    evidence_pack: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = {
        "case_id": case_id,
        "objective": objective,
        "status": status,
        "max_steps": max_steps,
        "steps": steps,
        "summary": summary,
        "progress_note": progress_note,
        "evidence_ids": evidence_ids,
    }
    if evidence_pack is not None:
        result["evidence_pack"] = _compact_evidence_pack(evidence_pack)
    if runtime is not None:
        result["context_packet"] = save_agent_loop_context(runtime, result)
    return result


def _evidence_pack_query(objective: str, evidence_pack_query: str | None) -> str:
    query = str(evidence_pack_query or "").strip()
    if query:
        return query
    objective_query = str(objective or "").strip()
    return objective_query or "case context"


def _compact_evidence_pack(evidence_pack: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": evidence_pack.get("schema_version"),
        "case_id": evidence_pack.get("case_id"),
        "query": evidence_pack.get("query"),
        "limit": evidence_pack.get("limit"),
        "snippet_chars": evidence_pack.get("snippet_chars"),
        "results": [
            {
                "rank": item.get("rank"),
                "score": item.get("score"),
                "source_type": item.get("source_type"),
                "source_ref": item.get("source_ref"),
                "title": item.get("title"),
                "rel_path": item.get("rel_path"),
                "sha256": item.get("sha256"),
                "evidence_ids": item.get("evidence_ids", []),
                "matched_terms": item.get("matched_terms", []),
                "snippet": item.get("snippet"),
                "advisory": item.get("advisory", True),
                "confirmed_fact": item.get("confirmed_fact", False),
            }
            for item in evidence_pack.get("results", [])
        ],
        "side_effects": evidence_pack.get("side_effects", {}),
        "warnings": evidence_pack.get("warnings", []),
    }
