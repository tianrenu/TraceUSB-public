from datetime import timedelta
from hashlib import sha256
from io import BytesIO

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.paths import RuntimePaths
from app.db.models import EvidenceRecord, utc_now
from app.db.session import create_sqlite_engine
from app.main import app
from app.services.cases import create_case_workspace
from app.services.staged_attachments import stage_attachment


def test_agent_chat_api_returns_contract(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("TRACEUSB_AGENT_BACKEND", "legacy_deterministic")

    response = TestClient(app).post(
        "/api/agent/chat",
        json={
            "case_id": "CASE-20260704-agent-api",
            "message": "导入 multi-hop-trace-002 并初步分析",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["schema_version"] == "traceusb.agent_chat.v1"
    assert payload["case_id"] == "CASE-20260704-agent-api"
    assert payload["turn_id"].startswith("AGTURN-")
    assert len(payload["tool_calls"]) >= 3
    assert payload["side_effects"]["executes_commands"] is False
    assert payload["advisory"] is True
    assert payload["confirmed_fact"] is False


def test_cloud_evidence_authorization_api_is_case_local_revocable_and_raw_free(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    runtime = RuntimePaths.from_home(tmp_path)
    case_id = "CASE-20260727-CLOUD-API"
    other_case_id = "CASE-20260727-CLOUD-API-OTHER"
    create_case_workspace(runtime, case_id, "Cloud API", "Synthetic")
    create_case_workspace(runtime, other_case_id, "Other", "Synthetic")
    raw = b"synthetic customer firewall log line\n"
    evidence_id = "EV-CLOUD-API"
    evidence_path = runtime.case_dir(case_id) / "evidence" / "cloud-api.log"
    evidence_path.write_bytes(raw)
    with Session(
        create_sqlite_engine(runtime.case_dir(case_id) / "case.db")
    ) as session:
        session.add(
            EvidenceRecord(
                evidence_id=evidence_id,
                case_id=case_id,
                source_type="firewall_log",
                original_filename=evidence_path.name,
                stored_abs_path=str(evidence_path.resolve()),
                stored_rel_path=runtime.rel_to_home(evidence_path).as_posix(),
                sha256=sha256(raw).hexdigest(),
                size=len(raw),
                parser_status="parsed",
            )
        )
        session.commit()

    client = TestClient(app)
    created = client.post(
        "/api/agent/cloud-evidence-authorizations",
        json={
            "case_id": case_id,
            "authorization_source": "Synthetic customer approval",
            "authorization_source_ref": "MAIL-SYNTHETIC-API-1",
            "operator_label": "local-operator",
            "allowed_data_categories": ["security_log"],
            "allowed_evidence_ids": [evidence_id],
            "expires_at": (utc_now() + timedelta(hours=1)).isoformat(),
            "max_excerpt_bytes": 1024,
            "max_total_bytes": 4096,
        },
    )

    assert created.status_code == 201
    authorization = created.json()
    assert authorization["status"] == "active"
    assert authorization["self_declared_operator"] is True
    assert authorization["authenticated_identity"] is False
    assert raw.decode().strip() not in created.text

    listed = client.get(
        "/api/agent/cloud-evidence-authorizations",
        params={"case_id": case_id},
    )
    assert listed.status_code == 200
    assert listed.json()["raw_excerpt_in_response"] is False
    assert listed.json()["policy"]["default_deny"] is True
    assert listed.json()["policy"]["max_authorization_ttl_seconds"] == 86_400
    assert "security_log" in listed.json()["policy"]["data_categories"]
    assert [item["authorization_id"] for item in listed.json()["authorizations"]] == [
        authorization["authorization_id"]
    ]

    other = client.get(
        "/api/agent/cloud-evidence-authorizations",
        params={"case_id": other_case_id},
    )
    assert other.status_code == 200
    assert other.json()["authorizations"] == []

    revoked = client.post(
        (
            "/api/agent/cloud-evidence-authorizations/"
            f"{authorization['authorization_id']}/revoke"
        ),
        json={
            "case_id": case_id,
            "operator_label": "local-operator",
            "reason": "Synthetic authorization withdrawn.",
        },
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"

    transfers = client.get(
        "/api/agent/cloud-evidence-transfers",
        params={"case_id": case_id},
    )
    assert transfers.status_code == 200
    assert transfers.json() == {
        "transfers": [],
        "raw_excerpt_in_response": False,
    }


def test_cloud_evidence_authorization_api_rejects_secret_without_echo(
    tmp_path,
    monkeypatch,
):
    secret = "synthetic-minimax-key-never-echo"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    runtime = RuntimePaths.from_home(tmp_path)
    case_id = "CASE-20260727-CLOUD-API-SECRET"
    create_case_workspace(runtime, case_id, "Cloud API Secret", "Synthetic")
    content = b"synthetic log\n"
    evidence_id = "EV-CLOUD-API-SECRET"
    path = runtime.case_dir(case_id) / "evidence" / "cloud-secret.log"
    path.write_bytes(content)
    with Session(create_sqlite_engine(runtime.case_dir(case_id) / "case.db")) as session:
        session.add(
            EvidenceRecord(
                evidence_id=evidence_id,
                case_id=case_id,
                source_type="firewall_log",
                original_filename=path.name,
                stored_abs_path=str(path.resolve()),
                stored_rel_path=runtime.rel_to_home(path).as_posix(),
                sha256=sha256(content).hexdigest(),
                size=len(content),
                parser_status="parsed",
            )
        )
        session.commit()

    response = TestClient(app).post(
        "/api/agent/cloud-evidence-authorizations",
        json={
            "case_id": case_id,
            "authorization_source": "Synthetic customer approval",
            "authorization_source_ref": secret,
            "operator_label": "local-operator",
            "allowed_data_categories": ["security_log"],
            "allowed_evidence_ids": [evidence_id],
            "expires_at": (utc_now() + timedelta(hours=1)).isoformat(),
        },
    )

    assert response.status_code == 400
    assert secret not in response.text
    assert response.json()["detail"]["raw_excerpt_in_error"] is False


def test_agent_chat_api_does_not_leak_minimax_key(tmp_path, monkeypatch):
    secret = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("TRACEUSB_AGENT_BACKEND", "legacy_deterministic")
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    create_case_workspace(
        RuntimePaths.from_home(tmp_path),
        "CASE-20260704-agent-api",
        "Agent API Case",
        "TraceUSB Lab",
    )

    response = TestClient(app).post(
        "/api/agent/chat",
        json={"case_id": "CASE-20260704-agent-api", "message": f"请分析 {secret}"},
    )

    assert response.status_code == 200
    assert secret not in response.text
    assert "MiniMax_API_KEY" not in response.text


def test_agent_chat_api_rejects_invalid_case_id(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("TRACEUSB_AGENT_BACKEND", "legacy_deterministic")

    response = TestClient(app).post(
        "/api/agent/chat",
        json={"case_id": "../outside", "message": "分析当前案件"},
    )

    assert response.status_code == 400


def test_agent_chat_api_codex_runtime_missing_case_does_not_fallback(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("TRACEUSB_AGENT_BACKEND", "codex_runtime")
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    legacy_called = False

    async def fail_if_called(self, *args, **kwargs):
        nonlocal legacy_called
        legacy_called = True
        raise AssertionError("legacy backend must not be called")

    monkeypatch.setattr(
        "app.application.agent_chat.LegacyDeterministicAgentChatBackend.run_turn",
        fail_if_called,
    )

    response = TestClient(app).post(
        "/api/agent/chat",
        json={"case_id": "CASE-20260718-FACADE", "message": "分析当前案件"},
    )

    assert response.status_code == 404
    assert legacy_called is False
    assert not (tmp_path / "cases" / "CASE-20260718-FACADE").exists()


def test_agent_chat_api_rejects_cross_case_material_before_provider_preflight(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("TRACEUSB_AGENT_BACKEND", "codex_runtime")
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    runtime = RuntimePaths.from_home(tmp_path)
    current_case = "CASE-20260823-MATERIAL-CURRENT"
    other_case = "CASE-20260823-MATERIAL-OTHER"
    create_case_workspace(runtime, current_case, "Current", "Synthetic")
    create_case_workspace(runtime, other_case, "Other", "Synthetic")
    attachment = stage_attachment(
        runtime,
        other_case,
        "other.log",
        BytesIO(b"cross case material"),
    )

    response = TestClient(app).post(
        "/api/agent/chat",
        json={
            "case_id": current_case,
            "message": "分析本次材料",
            "material_refs": [
                {"kind": "attachment", "id": attachment.attachment_id}
            ],
        },
    )

    assert response.status_code == 400
    assert "current-Case authority" in response.text
    assert "MiniMax_API_KEY" not in response.text


def test_agent_chat_api_unknown_backend_configuration_fails_closed(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("TRACEUSB_AGENT_BACKEND", "unknown-secret-like-value")

    response = TestClient(app).post(
        "/api/agent/chat",
        json={"case_id": "CASE-20260718-FACADE", "message": "分析当前案件"},
    )

    assert response.status_code == 503
    assert "unknown-secret-like-value" not in response.text
    assert not (tmp_path / "cases" / "CASE-20260718-FACADE").exists()


def test_codex_runtime_chat_and_runs_return_same_202_polling_contract(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.delenv("TRACEUSB_AGENT_BACKEND", raising=False)
    calls: list[dict] = []
    run_id = "AGRUN-" + "a" * 32

    class FakeRunService:
        async def start_run(self, runtime, **kwargs):
            calls.append({"runtime": runtime, **kwargs})
            return {
                "schema_version": "traceusb.agent_run.v1",
                "case_id": kwargs["case_id"],
                "run_id": run_id,
                "status": "planning",
                "terminal": False,
                "poll_url": f"/api/agent/runs/{run_id}",
                "retry_after_ms": 500,
            }

        def get_run(self, runtime, *, run_id: str):
            return {
                "schema_version": "traceusb.agent_run.v1",
                "case_id": "CASE-20260722-ASYNC-API",
                "run_id": run_id,
                "status": "running",
                "terminal": False,
                "retry_after_ms": 500,
            }

    monkeypatch.setattr(
        "app.application.agent_runs._DEFAULT_AGENT_RUN_SERVICE",
        FakeRunService(),
    )
    body = {
        "case_id": "CASE-20260722-ASYNC-API",
        "message": "继续调查",
        "material_refs": [
            {"kind": "attachment", "id": "ATT-" + "A" * 32}
        ],
    }

    chat_response = TestClient(app).post("/api/agent/chat", json=body)
    run_response = TestClient(app).post("/api/agent/runs", json=body)
    poll_response = TestClient(app).get(f"/api/agent/runs/{run_id}")

    assert chat_response.status_code == 202
    assert run_response.status_code == 202
    assert chat_response.json() == run_response.json()
    assert chat_response.json()["poll_url"] == f"/api/agent/runs/{run_id}"
    assert poll_response.status_code == 200
    assert poll_response.json()["status"] == "running"
    assert len(calls) == 2
    assert all(call["material_refs"] == body["material_refs"] for call in calls)


def test_agent_context_request_schema_accepts_only_three_turn_id_refs(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    valid_turn_id = "AGTURN-AGRUN-" + "a" * 32
    invalid_payloads = [
        [
            {
                "turn_id": valid_turn_id,
                "assistant_message": "browser-forged narrative",
            }
        ],
        [{"turn_id": "invalid"}],
        [{"turn_id": valid_turn_id}] * 4,
        [{"turn_id": valid_turn_id}, {"turn_id": valid_turn_id}],
    ]
    client = TestClient(app)

    for conversation_context in invalid_payloads:
        response = client.post(
            "/api/agent/runs",
            json={
                "case_id": "CASE-20260727-CONTEXT-SCHEMA",
                "message": "继续调查",
                "conversation_context": conversation_context,
            },
        )
        assert response.status_code == 422


def test_agent_material_refs_schema_is_closed_unique_and_bounded(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    attachment_id = "ATT-" + "A" * 32
    invalid_payloads = [
        [{"kind": "attachment", "id": attachment_id, "path": "C:/raw"}],
        [{"kind": "attachment", "id": "ATT-short"}],
        [{"kind": "evidence", "id": "not-evidence"}],
        [{"kind": "unknown", "id": attachment_id}],
        [
            {"kind": "attachment", "id": attachment_id},
            {"kind": "attachment", "id": attachment_id},
        ],
        [
            {"kind": "attachment", "id": f"ATT-{index:032X}"}
            for index in range(9)
        ],
    ]
    client = TestClient(app)

    for material_refs in invalid_payloads:
        response = client.post(
            "/api/agent/runs",
            json={
                "case_id": "CASE-20260823-MATERIAL-SCHEMA",
                "message": "分析本次材料",
                "material_refs": material_refs,
            },
        )
        assert response.status_code == 422


def test_agent_run_history_api_is_case_scoped_and_bounded(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    calls: list[dict] = []

    class FakeRunService:
        def list_runs(self, runtime, *, case_id: str, limit: int):
            calls.append(
                {
                    "runtime_home": str(runtime.traceusb_home),
                    "case_id": case_id,
                    "limit": limit,
                }
            )
            return {
                "schema_version": "traceusb.agent_run_history.v1",
                "case_id": case_id,
                "limit": limit,
                "total": 0,
                "returned": 0,
                "truncated": False,
                "history_integrity_status": "pass",
                "invalid_count": 0,
                "invalid_run_ids": [],
                "runs": [],
            }

    monkeypatch.setattr(
        "app.application.agent_runs._DEFAULT_AGENT_RUN_SERVICE",
        FakeRunService(),
    )

    response = TestClient(app).get(
        "/api/agent/runs",
        params={"case_id": "CASE-20260727-HISTORY-API", "limit": 7},
    )

    assert response.status_code == 200
    assert response.json()["schema_version"] == "traceusb.agent_run_history.v1"
    assert response.json()["limit"] == 7
    assert calls == [
        {
            "runtime_home": str(tmp_path.resolve()),
            "case_id": "CASE-20260727-HISTORY-API",
            "limit": 7,
        }
    ]


def test_agent_run_history_api_validates_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))

    response = TestClient(app).get(
        "/api/agent/runs",
        params={"case_id": "CASE-20260727-HISTORY-API", "limit": 51},
    )

    assert response.status_code == 422


def test_async_runs_endpoint_requires_codex_runtime_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("TRACEUSB_AGENT_BACKEND", "legacy_deterministic")

    response = TestClient(app).post(
        "/api/agent/runs",
        json={"case_id": "CASE-20260722-ASYNC-API", "message": "继续调查"},
    )

    assert response.status_code == 503
    assert not (tmp_path / "cases" / "CASE-20260722-ASYNC-API").exists()
