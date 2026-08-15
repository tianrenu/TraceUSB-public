import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import RuntimePaths
from app.main import app
from app.services.case_read import list_audit_events
import app.services.recommendations as recommendations_module
from app.services.recommendations import generate_case_recommendations


def load_demo_case(tmp_path, case_id="CASE-20260625-ai-rec"):
    client = TestClient(app)
    response = client.post(
        "/api/imports/scenarios/multi-hop-trace-001/load",
        json={
            "case_id": case_id,
            "case_name": "AI Recommendations Demo",
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200
    return RuntimePaths.from_home(tmp_path), case_id


def test_recommendations_use_backend_confirmed_facts_without_trusting_llm(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path)

    async def fake_llm(_prompt: str, max_tokens: int = 1200, **_kwargs) -> str:
        assert max_tokens == 1800
        return """
        {
          "confirmed_facts": ["LLM fake fact must be ignored"],
          "high_confidence_judgments": ["边界日志与 NAT/DHCP 链路支持优先调查 WIN-FIN-023。"],
          "hypotheses": ["WIN-FIN-023 可能存在异常进程，需要继续采集。"],
          "missing_info": ["需要补充主机登录用户和启动项证据。"],
          "recommended_tasks": ["执行 Windows Quick Triage。"],
          "recommended_commands": ["tasklist /svc"],
          "evidence_refs": ["EV-20260625-0002", "EV-HALLUCINATED-9999"]
        }
        """

    result = asyncio.run(
        generate_case_recommendations(
            runtime=runtime,
            case_id=case_id,
            focus="定位涉事主机",
            llm_create_message=fake_llm,
        )
    )

    assert result["case_id"] == case_id
    assert result["status"] == "generated"
    assert result["confirmed_facts"]
    assert "LLM fake fact must be ignored" not in result["confirmed_facts"]
    assert result["high_confidence_judgments"] == [
        "边界日志与 NAT/DHCP 链路支持优先调查 WIN-FIN-023。"
    ]
    assert result["evidence_refs"] == ["EV-20260625-0002"]
    assert any("EV-HALLUCINATED-9999" in warning for warning in result["warnings"])


def test_recommendations_invalid_json_degrades_without_500(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-invalid")

    async def fake_llm(*_args, **_kwargs) -> str:
        return "not json"

    result = asyncio.run(
        generate_case_recommendations(
            runtime=runtime,
            case_id=case_id,
            llm_create_message=fake_llm,
        )
    )

    assert result["status"] == "generated"
    assert result["confirmed_facts"]
    assert result["high_confidence_judgments"] == []
    assert any("invalid JSON" in warning for warning in result["warnings"])


def test_recommendations_persist_artifacts_and_audit_paths_under_home(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-audit")

    async def fake_llm(*_args, **_kwargs) -> str:
        return '{"recommended_tasks":["补充客户资料"],"evidence_refs":["EV-20260625-0001"]}'

    result = asyncio.run(
        generate_case_recommendations(
            runtime=runtime,
            case_id=case_id,
            llm_create_message=fake_llm,
        )
    )

    assert result["json_rel_path"].startswith(f"cases/{case_id}/ai/recommendations/")
    assert result["markdown_rel_path"].startswith(f"cases/{case_id}/ai/recommendations/")
    assert result["json_abs_path"].startswith(str(tmp_path.resolve()))
    assert result["markdown_abs_path"].startswith(str(tmp_path.resolve()))
    assert Path(result["json_abs_path"]).is_file()
    assert Path(result["markdown_abs_path"]).is_file()
    assert result["evidence_refs"] == ["EV-20260625-0001"]
    audits = list_audit_events(runtime, case_id)
    generated = [
        item for item in audits if item["action_type"] == "ai.recommendation.generated"
    ]
    assert generated
    assert generated[-1]["details"]["json_rel_path"] == result["json_rel_path"]
    assert generated[-1]["details"]["evidence_refs"] == ["EV-20260625-0001"]


def test_recommendations_accepts_runtime_and_case_id_as_positional_args(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-positional")

    async def fake_llm(*_args, **_kwargs) -> str:
        return '{"recommended_commands":["tasklist /svc"],"evidence_refs":["EV-20260625-0002"]}'

    result = asyncio.run(
        generate_case_recommendations(
            runtime,
            case_id,
            llm_create_message=fake_llm,
        )
    )

    assert result["case_id"] == case_id
    assert result["recommended_commands"] == ["tasklist /svc"]
    assert result["evidence_refs"] == ["EV-20260625-0002"]


def test_recommendations_same_second_generation_preserves_distinct_artifacts(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-collision")

    class FrozenDateTime:
        @staticmethod
        def now(_tz):
            return datetime(2026, 6, 25, 1, 2, 3, tzinfo=timezone.utc)

    responses = iter(
        [
            '{"recommended_tasks":["first recommendation"],"evidence_refs":["EV-20260625-0001"]}',
            '{"recommended_tasks":["second recommendation"],"evidence_refs":["EV-20260625-0002"]}',
        ]
    )

    async def fake_llm(*_args, **_kwargs) -> str:
        return next(responses)

    monkeypatch.setattr(recommendations_module, "datetime", FrozenDateTime)

    first = asyncio.run(
        generate_case_recommendations(runtime, case_id, llm_create_message=fake_llm)
    )
    second = asyncio.run(
        generate_case_recommendations(runtime, case_id, llm_create_message=fake_llm)
    )

    assert first["json_abs_path"] != second["json_abs_path"]
    assert first["markdown_abs_path"] != second["markdown_abs_path"]
    assert Path(first["json_abs_path"]).is_file()
    assert Path(second["json_abs_path"]).is_file()
    assert Path(first["markdown_abs_path"]).is_file()
    assert Path(second["markdown_abs_path"]).is_file()
    assert json.loads(Path(first["json_abs_path"]).read_text(encoding="utf-8"))[
        "recommended_tasks"
    ] == ["first recommendation"]
    assert json.loads(Path(second["json_abs_path"]).read_text(encoding="utf-8"))[
        "recommended_tasks"
    ] == ["second recommendation"]
    assert "first recommendation" in Path(first["markdown_abs_path"]).read_text(
        encoding="utf-8"
    )
    assert "second recommendation" in Path(second["markdown_abs_path"]).read_text(
        encoding="utf-8"
    )


def test_recommendations_parses_prefatory_text_with_fenced_json(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-preface")

    async def fake_llm(*_args, **_kwargs) -> str:
        return """
        下面是结构化建议：
        ```json
        {
          "high_confidence_judgments": ["优先核查 WIN-FIN-023。"],
          "recommended_tasks": ["执行 Windows Quick Triage。"],
          "evidence_refs": ["EV-20260625-0002"]
        }
        ```
        """

    result = asyncio.run(
        generate_case_recommendations(runtime, case_id, llm_create_message=fake_llm)
    )

    assert result["high_confidence_judgments"] == ["优先核查 WIN-FIN-023。"]
    assert result["recommended_tasks"] == ["执行 Windows Quick Triage。"]
    assert result["evidence_refs"] == ["EV-20260625-0002"]
    assert not any("invalid JSON" in warning for warning in result["warnings"])


def test_recommendations_parses_prefatory_text_with_spaced_json_fence(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-spaced-fence")

    async def fake_llm(*_args, **_kwargs) -> str:
        return """
        Result:
        ``` json
        {
          "missing_info": ["需要补充启动项证据。"],
          "recommended_commands": ["schtasks /query /fo LIST /v"],
          "evidence_refs": ["EV-20260625-0003"]
        }
        ```
        """

    result = asyncio.run(
        generate_case_recommendations(runtime, case_id, llm_create_message=fake_llm)
    )

    assert result["missing_info"] == ["需要补充启动项证据。"]
    assert result["recommended_commands"] == ["schtasks /query /fo LIST /v"]
    assert result["evidence_refs"] == ["EV-20260625-0003"]
    assert not any("invalid JSON" in warning for warning in result["warnings"])


def test_recommendations_default_prompt_does_not_include_evidence_pack(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-no-epack")
    prompts = []

    async def fake_llm(prompt: str, **_kwargs) -> str:
        prompts.append(prompt)
        return '{"recommended_tasks":["Review case status"],"evidence_refs":["EV-20260625-0001"]}'

    result = asyncio.run(
        generate_case_recommendations(
            runtime=runtime,
            case_id=case_id,
            focus="203.0.113.23",
            llm_create_message=fake_llm,
        )
    )

    assert prompts
    assert '"evidence_pack"' not in prompts[0]
    assert result.get("evidence_pack") is None


def test_recommendations_optionally_injects_evidence_pack(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime, case_id = load_demo_case(tmp_path, "CASE-20260625-ai-rec-epack")
    prompts = []

    async def fake_llm(prompt: str, **_kwargs) -> str:
        prompts.append(prompt)
        return '{"recommended_tasks":["Review Evidence Pack"],"evidence_refs":["EV-20260625-0001"]}'

    result = asyncio.run(
        generate_case_recommendations(
            runtime=runtime,
            case_id=case_id,
            focus="203.0.113.23",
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
    assert result["evidence_pack"]["results"]
    assert result["evidence_pack"]["results"][0]["advisory"] is True
    assert result["evidence_pack"]["side_effects"]["writes_case_db"] is False
