import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.orchestrator import (
    MAX_AGENT_LOOP_STEPS,
    parse_ai_command_response,
    run_ai_direct_command_loop,
)
from app.services.orchestrator import build_progress_note_prompt
from app.services.progress_notes import render_progress_note


EXPECTED_PROGRESS_NOTE_SECTIONS = [
    "# AI 阶段推进记录",
    "## 当前进展",
    "## 已证实事实",
    "## 当前判断",
    "## 当前高可信判断",
    "## 当前待验证假设",
    "## 当前瓶颈",
    "## 待补充资料",
    "## 已执行命令摘要",
    "## 新增 Evidence ID",
    "## 下一步建议",
]


def _markdown_sections(markdown: str) -> list[str]:
    return [line for line in markdown.splitlines() if line.startswith("#")]


def _runtime_with_ai_case(tmp_path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(
        runtime,
        "CASE-20260624-ai",
        "AI Direct Command",
        "Synthetic Lab",
    )
    return runtime


def _assert_context_packet(result: dict) -> dict:
    context = result["context_packet"]
    assert context["context_id"].startswith("AICTX-")
    assert context["rel_path"].startswith(f"cases/{result['case_id']}/ai/context/")
    assert Path(context["abs_path"]).is_file()
    assert len(context["sha256"]) == 64
    assert context["audit"]["action_type"] == "ai.context.saved"
    assert context["audit"]["audit_id"]
    return json.loads(Path(context["abs_path"]).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class FakeCommandResult:
    command_id: str
    case_id: str
    command_text: str
    shell_type: str
    evidence_id: str
    exit_code: int
    stdout_rel_path: str = "cases/CASE-20260624-ai/evidence/commands/stdout.txt"
    stderr_rel_path: str = "cases/CASE-20260624-ai/evidence/commands/stderr.txt"
    evidence_rel_path: str = "cases/CASE-20260624-ai/evidence/commands/evidence.json"
    stdout_abs_path: str = "D:/TraceUSB/cases/CASE-20260624-ai/evidence/commands/stdout.txt"
    stderr_abs_path: str = "D:/TraceUSB/cases/CASE-20260624-ai/evidence/commands/stderr.txt"
    evidence_abs_path: str = "D:/TraceUSB/cases/CASE-20260624-ai/evidence/commands/evidence.json"
    output_sha256: str = "a" * 64


def test_ai_direct_command_loop_runs_command_then_stops_with_progress_note(tmp_path):
    runtime = _runtime_with_ai_case(tmp_path)
    llm_responses = iter(
        [
            '{"action":"run_command","command_text":"echo traceusb","shell_type":"cmd","reason":"collect marker"}',
            '{"action":"stop","summary":"EV-CMD-AI-0001 已完成采集。","next_steps":["Review EV-CMD-AI-0001"]}',
        ]
    )
    calls = []

    async def fake_llm(prompt: str, **_kwargs) -> str:
        assert "AI Direct Command" in prompt
        return next(llm_responses)

    def fake_runner(**kwargs):
        calls.append(kwargs)
        return FakeCommandResult(
            command_id=kwargs["command_id"],
            case_id=kwargs["case_id"],
            command_text=kwargs["command_text"],
            shell_type=kwargs["shell_type"],
            evidence_id="EV-CMD-AI-0001",
            exit_code=0,
        )

    result = asyncio.run(
        run_ai_direct_command_loop(
            runtime=runtime,
            case_id="CASE-20260624-ai",
            objective="检查网络连接",
            loop_id="LOOPBASE",
            llm_create_message=fake_llm,
            command_runner=fake_runner,
        )
    )

    assert result["status"] == "stopped"
    assert result["max_steps"] == MAX_AGENT_LOOP_STEPS
    assert result["evidence_ids"] == ["EV-CMD-AI-0001"]
    assert result["steps"][0]["command_id"] == "CMD-AI-LOOPBASE-0001"
    assert result["steps"][0]["evidence_id"] == "EV-CMD-AI-0001"
    assert calls == [
        {
            "runtime": runtime,
            "case_id": "CASE-20260624-ai",
            "command_id": "CMD-AI-LOOPBASE-0001",
            "command_text": "echo traceusb",
            "shell_type": "cmd",
            "generated_by": "ai_direct_command",
            "prompt_context_id": "AI-LOOP-CASE-20260624-ai-LOOPBASE-STEP-0001",
        }
    ]
    assert "EV-CMD-AI-0001" in result["progress_note"]
    assert "Review EV-CMD-AI-0001" in result["progress_note"]
    packet = _assert_context_packet(result)
    assert packet["status"] == "stopped"
    assert packet["steps"][0]["ai_reason"] == "collect marker"
    assert packet["steps"][0]["advisory_fields"] == ["ai_reason"]
    assert packet["steps"][1]["advisory_fields"] == ["summary", "next_steps"]


def test_ai_direct_command_loop_uses_injected_loop_id_in_command_id(tmp_path):
    runtime = _runtime_with_ai_case(tmp_path)
    llm_responses = iter(
        [
            '{"action":"run_command","command_text":"echo traceusb","shell_type":"cmd","reason":"collect marker"}',
            '{"action":"stop","summary":"EV-CMD-AI-LOOPTEST-0001 已完成采集。","next_steps":[]}',
        ]
    )
    calls = []

    async def fake_llm(_prompt: str, **_kwargs) -> str:
        return next(llm_responses)

    def fake_runner(**kwargs):
        calls.append(kwargs)
        return FakeCommandResult(
            command_id=kwargs["command_id"],
            case_id=kwargs["case_id"],
            command_text=kwargs["command_text"],
            shell_type=kwargs["shell_type"],
            evidence_id=f"EV-{kwargs['command_id']}",
            exit_code=0,
        )

    result = asyncio.run(
        run_ai_direct_command_loop(
            runtime=runtime,
            case_id="CASE-20260624-ai",
            objective="检查网络连接",
            loop_id="LOOPTEST",
            llm_create_message=fake_llm,
            command_runner=fake_runner,
        )
    )

    assert calls[0]["command_id"] == "CMD-AI-LOOPTEST-0001"
    assert result["steps"][0]["command_id"] == "CMD-AI-LOOPTEST-0001"


def test_ai_direct_command_loop_includes_stdout_stderr_snippets_in_next_prompt(tmp_path):
    runtime = _runtime_with_ai_case(tmp_path)
    prompts = []
    stdout_path = tmp_path / "stdout.txt"
    stderr_path = tmp_path / "stderr.txt"
    stdout_path.write_bytes("stdout-head-marker\nmiddle\nstdout-tail-marker".encode("utf-8"))
    stderr_path.write_bytes("stderr-head-marker\nmiddle\nstderr-tail-marker".encode("utf-8"))

    async def fake_llm(prompt: str, **_kwargs) -> str:
        prompts.append(prompt)
        if len(prompts) == 1:
            return '{"action":"run_command","command_text":"echo traceusb","shell_type":"cmd","reason":"collect marker"}'
        return '{"action":"stop","summary":"review snippets","next_steps":[]}'

    def fake_runner(**kwargs):
        return FakeCommandResult(
            command_id=kwargs["command_id"],
            case_id=kwargs["case_id"],
            command_text=kwargs["command_text"],
            shell_type=kwargs["shell_type"],
            evidence_id=f"EV-{kwargs['command_id']}",
            exit_code=0,
            stdout_abs_path=str(stdout_path),
            stderr_abs_path=str(stderr_path),
        )

    result = asyncio.run(
        run_ai_direct_command_loop(
            runtime=runtime,
            case_id="CASE-20260624-ai",
            objective="根据第一步输出继续判断",
            loop_id="SNIPPET",
            llm_create_message=fake_llm,
            command_runner=fake_runner,
        )
    )

    assert result["steps"][0]["stdout_head"] == "stdout-head-marker\nmiddle\nstdout-tail-marker"
    assert result["steps"][0]["stderr_tail"] == "stderr-head-marker\nmiddle\nstderr-tail-marker"
    assert "stdout-head-marker" in prompts[1]
    assert "stdout-tail-marker" in prompts[1]
    assert "stderr-head-marker" in prompts[1]
    assert "stderr-tail-marker" in prompts[1]


def test_ai_direct_command_loop_stops_after_max_steps(tmp_path):
    runtime = _runtime_with_ai_case(tmp_path)
    async def fake_llm(_prompt: str, **_kwargs) -> str:
        return '{"action":"run_command","command_text":"echo keep-going","shell_type":"cmd","reason":"continue"}'

    calls = []

    def fake_runner(**kwargs):
        calls.append(kwargs)
        return FakeCommandResult(
            command_id=kwargs["command_id"],
            case_id=kwargs["case_id"],
            command_text=kwargs["command_text"],
            shell_type=kwargs["shell_type"],
            evidence_id=f"EV-{kwargs['command_id']}",
            exit_code=0,
        )

    result = asyncio.run(
        run_ai_direct_command_loop(
            runtime=runtime,
            case_id="CASE-20260624-ai",
            objective="持续采集直到上限",
            max_steps=2,
            loop_id="MAX",
            llm_create_message=fake_llm,
            command_runner=fake_runner,
        )
    )

    assert result["status"] == "max_steps_reached"
    assert result["max_steps"] == 2
    assert len(calls) == 2
    assert [step["command_id"] for step in result["steps"]] == [
        "CMD-AI-MAX-0001",
        "CMD-AI-MAX-0002",
    ]
    assert "2" in result["summary"]
    assert "max steps" in result["summary"].lower()
    packet = _assert_context_packet(result)
    assert packet["status"] == "max_steps_reached"
    assert packet["steps"][0]["ai_reason"] == "continue"


def test_ai_direct_command_loop_parse_error_saves_context_packet(tmp_path):
    runtime = _runtime_with_ai_case(tmp_path)

    async def fake_llm(_prompt: str, **_kwargs) -> str:
        return "not-json"

    result = asyncio.run(
        run_ai_direct_command_loop(
            runtime=runtime,
            case_id="CASE-20260624-ai",
            objective="检查网络连接",
            loop_id="BADJSON",
            llm_create_message=fake_llm,
        )
    )

    assert result["status"] == "llm_parse_error"
    packet = _assert_context_packet(result)
    assert packet["status"] == "llm_parse_error"
    assert packet["steps"] == []


def test_ai_direct_command_loop_optionally_injects_evidence_pack(tmp_path):
    runtime = _runtime_with_ai_case(tmp_path)
    prompts = []

    async def fake_llm(prompt: str, **_kwargs) -> str:
        prompts.append(prompt)
        return '{"action":"stop","summary":"review evidence pack","next_steps":[]}'

    result = asyncio.run(
        run_ai_direct_command_loop(
            runtime=runtime,
            case_id="CASE-20260624-ai",
            objective="检查 203.0.113.23",
            max_steps=1,
            use_evidence_pack=True,
            evidence_pack_query="203.0.113.23",
            llm_create_message=fake_llm,
        )
    )

    assert prompts
    assert '"evidence_pack"' in prompts[0]
    assert result["evidence_pack"]["query"] == "203.0.113.23"
    assert isinstance(result["evidence_pack"]["limit"], int)
    assert isinstance(result["evidence_pack"]["snippet_chars"], int)
    assert result["evidence_pack"]["side_effects"]["executes_commands"] is False


def test_parse_ai_command_response_accepts_fenced_json():
    decision = parse_ai_command_response(
        """```json
{"action":"run_command","command_text":"netstat -ano","shell_type":"powershell","reason":"inspect connections"}
```"""
    )

    assert decision.action == "run_command"
    assert decision.command_text == "netstat -ano"
    assert decision.shell_type == "powershell"


def test_parse_ai_command_response_rejects_invalid_action():
    with pytest.raises(ValueError, match="Unsupported AI command action"):
        parse_ai_command_response('{"action":"delete_everything","summary":"bad"}')


def test_progress_note_renderer_includes_bottleneck_and_next_steps():
    note = render_progress_note(
        current_progress="已定位到 WIN-FIN-023。",
        facts=["EV-1 显示 203.0.113.23 被命中。"],
        judgment="WIN-FIN-023 是优先调查主机。",
        bottlenecks=["缺少启动项采集。"],
        next_steps=["执行 Windows Persistence Triage。"],
    )
    assert "## 当前瓶颈" in note
    assert "缺少启动项采集" in note
    assert "执行 Windows Persistence Triage" in note


def test_build_progress_note_prompt_mentions_evidence_ids():
    prompt = build_progress_note_prompt(["EV-1", "EV-2"], "Need next action")
    assert "EV-1" in prompt
    assert "Need next action" in prompt


def test_progress_note_renderer_uses_expected_markdown_title_and_sections():
    note = render_progress_note(
        current_progress="已完成边界日志关联。",
        facts=["EV-1 显示 IOC 命中。"],
        judgment="当前优先确认内网源主机。",
        bottlenecks=["缺少 NAT 日志。"],
        next_steps=["导入 NAT 日志。"],
    )

    assert _markdown_sections(note) == EXPECTED_PROGRESS_NOTE_SECTIONS


def test_progress_note_renderer_formats_lists_and_numbered_next_steps():
    note = render_progress_note(
        current_progress="已定位到候选主机。",
        facts=["EV-1 显示 IOC 命中。", "EV-2 显示 NAT 回溯。"],
        judgment="WIN-FIN-023 是高优先级候选。",
        bottlenecks=["缺少启动项采集。", "缺少计划任务采集。"],
        next_steps=["执行 Windows Persistence Triage。", "更新 Graph。"],
    )

    assert "- EV-1 显示 IOC 命中。" in note
    assert "- 缺少启动项采集。" in note
    assert "1. 执行 Windows Persistence Triage。" in note
    assert "2. 更新 Graph。" in note


def test_progress_note_renderer_outputs_placeholder_for_empty_lists():
    note = render_progress_note(
        current_progress="尚在整理证据。",
        facts=[],
        judgment="暂无足够判断。",
        bottlenecks=[],
        next_steps=[],
    )

    assert note.count("- 暂无") >= 2
    assert "## 下一步建议\n\n- 暂无" in note


def test_progress_note_renderer_outputs_fixed_sections_for_none_optional_fields():
    note = render_progress_note(
        current_progress="尚在整理证据。",
        facts=[],
        judgment="仅作为方向摘要，不替代高可信判断或待验证假设分区。",
        bottlenecks=[],
        next_steps=[],
        high_confidence_judgments=None,
        hypotheses=None,
        customer_questions=None,
        executed_commands=None,
        new_evidence_ids=None,
    )

    assert _markdown_sections(note) == EXPECTED_PROGRESS_NOTE_SECTIONS
    assert "## 当前高可信判断\n\n- 暂无" in note
    assert "## 当前待验证假设\n\n- 暂无" in note
    assert "## 待补充资料\n\n- 暂无" in note
    assert "## 已执行命令摘要\n\n- 暂无" in note
    assert "## 新增 Evidence ID\n\n- 暂无" in note


def test_progress_note_renderer_supports_optional_design_fields():
    note = render_progress_note(
        current_progress="已完成 AI Direct Command 初步采集。",
        facts=["EV-1 显示 netstat 输出已落盘。"],
        judgment="存在可疑外连方向。",
        bottlenecks=["缺少文件 hash。"],
        next_steps=["采集可疑文件 hash。"],
        high_confidence_judgments=["EV-1 与 EV-2 均指向 WIN-FIN-023。"],
        hypotheses=["可能存在持久化，需要启动项证据验证。"],
        customer_questions=["请补充 10.10.0.1 的 NAT 日志。"],
        executed_commands=["CMD-1: netstat -ano"],
        new_evidence_ids=["EV-1", "EV-2"],
    )

    for section in [
        "## 当前高可信判断",
        "## 当前待验证假设",
        "## 待补充资料",
        "## 已执行命令摘要",
        "## 新增 Evidence ID",
    ]:
        assert section in note
    assert "- CMD-1: netstat -ano" in note
    assert "- EV-2" in note


def test_build_progress_note_prompt_contains_required_generation_rules():
    prompt = build_progress_note_prompt(["EV-1"], "已有证据，需要阶段性推进记录。")

    assert "Markdown" in prompt
    assert "不要生成正式客户报告" in prompt
    assert "已证实事实必须引用 evidence_id" in prompt
    assert "区分已证实事实、高可信判断、待验证假设、待补充资料" in prompt
    assert "不要把假设写成事实" in prompt
    assert "当前瓶颈" in prompt
    assert "下一步建议" in prompt
    assert "当前判断只能作为简短方向摘要" in prompt
    assert "脱敏" not in prompt


def test_build_progress_note_prompt_uses_same_section_order_as_renderer():
    rendered_note = render_progress_note(
        current_progress="已定位到候选主机。",
        facts=["EV-1 显示 IOC 命中。"],
        judgment="当前判断只能作为方向摘要。",
        bottlenecks=["缺少启动项采集。"],
        next_steps=["执行 Windows Persistence Triage。"],
    )
    prompt = build_progress_note_prompt(["EV-1"], "Need progress note")

    assert _markdown_sections(rendered_note) == EXPECTED_PROGRESS_NOTE_SECTIONS
    assert _markdown_sections(prompt)[-len(EXPECTED_PROGRESS_NOTE_SECTIONS) :] == (
        EXPECTED_PROGRESS_NOTE_SECTIONS
    )
