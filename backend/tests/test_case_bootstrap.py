import json

from fastapi.testclient import TestClient
from sqlmodel import select

from app.core.paths import RuntimePaths
from app.db.models import AuditEventRecord
from app.db.session import create_session
from app.main import app
from app.services.audit import AuditMirrorConflict, mirror_existing_audit_event
from app.services.cases import create_case_workspace_strict


CASE_ID = "CASE-20260729-FIRST-RUN"


def _case_payload(case_id: str = CASE_ID) -> dict[str, str]:
    return {
        "case_id": case_id,
        "name": "异常外联调查",
        "customer_name": "合成客户",
    }


def _bootstrap_payload(**overrides) -> dict[str, object]:
    payload: dict[str, object] = {
        "operator_label": "现场应急人员",
        "authorization_basis": "客户授权工单 IR-2026-001",
        "authorized_target_scope": "192.168.10.0/24\nWIN-IR-01",
        "investigation_objective": "确认异常外联源主机并形成证据约束结论",
        "authorization_confirmed": True,
    }
    payload.update(overrides)
    return payload


def _create_case(client: TestClient, case_id: str = CASE_ID):
    response = client.post("/api/cases", json=_case_payload(case_id))
    assert response.status_code == 200, response.text
    return response


def _bootstrap_audits(runtime: RuntimePaths, case_id: str = CASE_ID):
    with create_session(runtime.case_dir(case_id) / "case.db") as session:
        return session.exec(
            select(AuditEventRecord)
            .where(
                AuditEventRecord.case_id == case_id,
                AuditEventRecord.action_type == "case.bootstrap.completed",
            )
            .order_by(AuditEventRecord.created_at, AuditEventRecord.audit_id)
        ).all()


def test_operator_case_create_is_strict_normalized_and_audited(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    response = client.post(
        "/api/cases",
        json={
            "case_id": f"  {CASE_ID}  ",
            "name": "  Cafe\u0301 事件  ",
            "customer_name": "  合成客户  ",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["case_id"] == CASE_ID
    assert payload["name"] == "Café 事件"
    assert payload["customer_name"] == "合成客户"
    assert payload["created"] is True
    assert payload["case_dir_rel"] == f"cases/{CASE_ID}"
    assert (tmp_path / payload["case_dir_rel"] / "case.db").is_file()
    assert "MiniMax_API_KEY" not in response.text

    duplicate = client.post("/api/cases", json=_case_payload())
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "Case already exists."


def test_operator_case_create_rejects_existing_incomplete_entry(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    case_dir = tmp_path / "cases" / CASE_ID
    case_dir.mkdir(parents=True)
    marker = case_dir / "operator-marker.txt"
    marker.write_text("keep", encoding="utf-8")

    response = TestClient(app).post("/api/cases", json=_case_payload())

    assert response.status_code == 409
    assert marker.read_text(encoding="utf-8") == "keep"
    assert not (case_dir / "case.db").exists()


def test_operator_case_create_rejects_control_length_and_invalid_date(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    invalid_payloads = [
        {**_case_payload(), "name": "bad\nname"},
        {**_case_payload(), "name": "x" * 161},
        {**_case_payload(), "customer_name": "bad\u202ename"},
        {**_case_payload("CASE-20260230-invalid")},
        {**_case_payload("CASE-20260729-" + "x" * 100)},
    ]
    for payload in invalid_payloads:
        response = client.post("/api/cases", json=payload)
        assert response.status_code == 400, response.text
    assert not (tmp_path / "cases").exists()


def test_strict_case_create_cleans_only_new_owned_workspace_on_initial_audit_failure(
    tmp_path, monkeypatch
):
    runtime = RuntimePaths.from_home(tmp_path)

    def fail_audit(*_args, **_kwargs):
        raise OSError("synthetic audit failure")

    monkeypatch.setattr("app.services.cases.append_audit_event", fail_audit)

    try:
        create_case_workspace_strict(
            runtime,
            CASE_ID,
            "Synthetic create failure",
            "Synthetic",
        )
    except OSError:
        pass
    else:
        raise AssertionError("strict create unexpectedly succeeded")

    assert not runtime.case_dir(CASE_ID).exists()


def test_bootstrap_get_is_pending_and_read_only(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client)
    runtime = RuntimePaths.from_home(tmp_path)
    db_path = runtime.case_dir(CASE_ID) / "case.db"
    before = db_path.read_bytes()

    first = client.get(f"/api/cases/{CASE_ID}/bootstrap")
    second = client.get(f"/api/cases/{CASE_ID}/bootstrap")

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["status"] == "pending"
    assert first.json()["completed"] is False
    assert first.json()["bootstrap"] is None
    assert first.json()["side_effects"]["writes_case_db"] is False
    assert db_path.read_bytes() == before
    assert _bootstrap_audits(runtime) == []


def test_bootstrap_complete_exact_replay_and_update_are_durable(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client)
    runtime = RuntimePaths.from_home(tmp_path)

    first = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(),
    )
    replay = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(),
    )
    updated = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(
            investigation_objective="确认异常外联源主机并输出正式报告"
        ),
    )
    current = client.get(f"/api/cases/{CASE_ID}/bootstrap")

    assert first.status_code == replay.status_code == updated.status_code == 200
    first_bootstrap = first.json()["bootstrap"]
    replay_bootstrap = replay.json()["bootstrap"]
    assert first_bootstrap["audit"] == replay_bootstrap["audit"]
    assert first_bootstrap["bootstrap_id"] == replay_bootstrap["bootstrap_id"]
    assert first_bootstrap["replayed"] is False
    assert replay_bootstrap["replayed"] is True
    assert updated.json()["bootstrap"]["audit"] != first_bootstrap["audit"]
    assert current.status_code == 200
    assert current.json()["status"] == "completed"
    assert (
        current.json()["bootstrap"]["investigation_objective"]
        == "确认异常外联源主机并输出正式报告"
    )
    assert current.json()["bootstrap"]["workflow_state_only"] is True
    assert current.json()["bootstrap"]["confirmed_fact"] is False
    assert current.json()["side_effects"]["writes_case_db"] is False
    assert len(_bootstrap_audits(runtime)) == 2
    audit_text = (runtime.case_dir(CASE_ID) / "audit.log").read_text(encoding="utf-8")
    assert first_bootstrap["audit"]["audit_id"] in audit_text
    assert updated.json()["bootstrap"]["audit"]["audit_id"] in audit_text


def test_bootstrap_captures_server_policy_and_normalizes_multiline_text(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("TRACEUSB_ACTION_POLICY_PROFILE", "commercial_5a")
    client = TestClient(app)
    _create_case(client)

    response = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(
            operator_label="  Analyst 01  ",
            authorization_basis="  工单 A\r\n客户邮件 B  ",
            authorized_target_scope="  10.0.0.0/24\rHOST-01  ",
        ),
    )

    assert response.status_code == 200
    bootstrap = response.json()["bootstrap"]
    assert bootstrap["operator_label"] == "Analyst 01"
    assert bootstrap["authorization_basis"] == "工单 A\n客户邮件 B"
    assert bootstrap["authorized_target_scope"] == "10.0.0.0/24\nHOST-01"
    assert bootstrap["action_policy_profile"] == "commercial_5a"
    assert len(bootstrap["payload_sha256"]) == 64


def test_bootstrap_rejects_false_coerced_or_forbidden_inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client)

    false_response = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(authorization_confirmed=False),
    )
    coerced_response = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(authorization_confirmed="true"),
    )
    control_response = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(authorized_target_scope="10.0.0.1\u202eevil"),
    )
    blank_response = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(authorization_basis=" \t "),
    )

    assert false_response.status_code == 400
    assert coerced_response.status_code == 422
    assert control_response.status_code == 400
    assert blank_response.status_code == 400
    assert _bootstrap_audits(RuntimePaths.from_home(tmp_path)) == []


def test_bootstrap_missing_case_does_not_create_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)

    get_response = client.get(f"/api/cases/{CASE_ID}/bootstrap")
    post_response = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(),
    )

    assert get_response.status_code == 404
    assert post_response.status_code == 404
    assert not (tmp_path / "cases" / CASE_ID).exists()


def test_bootstrap_mirror_failure_exact_retry_repairs_without_duplicate(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client)
    runtime = RuntimePaths.from_home(tmp_path)
    calls = 0

    def fail_once(case_dir, audit_id):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise AuditMirrorConflict("synthetic mirror failure")
        return mirror_existing_audit_event(case_dir, audit_id)

    monkeypatch.setattr(
        "app.services.case_bootstrap.mirror_existing_audit_event",
        fail_once,
    )

    failed = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(),
    )
    repaired = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(),
    )

    assert failed.status_code == 500
    assert failed.json()["detail"] == {
        "code": "case_bootstrap_audit_mirror_failed",
        "message": "Case bootstrap was committed but its Audit mirror failed.",
        "bootstrap_committed": True,
        "retry_requires_exact_payload": True,
    }
    assert repaired.status_code == 200
    assert repaired.json()["bootstrap"]["replayed"] is True
    audits = _bootstrap_audits(runtime)
    assert len(audits) == 1
    assert audits[0].audit_id in (
        runtime.case_dir(CASE_ID) / "audit.log"
    ).read_text(encoding="utf-8")


def test_bootstrap_invalid_latest_authority_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client)
    runtime = RuntimePaths.from_home(tmp_path)
    with create_session(runtime.case_dir(CASE_ID) / "case.db") as session:
        session.add(
            AuditEventRecord(
                audit_id="AUD-corrupt-bootstrap",
                case_id=CASE_ID,
                action_type="case.bootstrap.completed",
                target=CASE_ID,
                details_json=json.dumps({"schema_version": "corrupt"}),
            )
        )
        session.commit()

    response = client.get(f"/api/cases/{CASE_ID}/bootstrap")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "case_bootstrap_authority_invalid"


def test_case_and_bootstrap_internal_failures_do_not_echo_secret(
    tmp_path, monkeypatch
):
    secret = "test-secret-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))

    def fail_create(*_args, **_kwargs):
        raise RuntimeError(f"MiniMax_API_KEY {secret}")

    monkeypatch.setattr("app.api.cases.create_case_workspace_strict", fail_create)
    create_response = TestClient(app).post("/api/cases", json=_case_payload())
    assert create_response.status_code == 500
    assert secret not in create_response.text
    assert "MiniMax_API_KEY" not in create_response.text

    monkeypatch.undo()
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client)

    def fail_bootstrap(*_args, **_kwargs):
        raise RuntimeError(f"MiniMax_API_KEY {secret}")

    monkeypatch.setattr("app.api.cases.complete_case_bootstrap", fail_bootstrap)
    bootstrap_response = client.post(
        f"/api/cases/{CASE_ID}/bootstrap",
        json=_bootstrap_payload(),
    )
    assert bootstrap_response.status_code == 500
    assert secret not in bootstrap_response.text
    assert "MiniMax_API_KEY" not in bootstrap_response.text
