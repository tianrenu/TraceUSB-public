import json

from fastapi.testclient import TestClient

from app.main import app


def _create_case(client: TestClient, case_id: str, name: str | None = None) -> None:
    response = client.post(
        "/api/cases",
        json={
            "case_id": case_id,
            "name": name or case_id,
            "customer_name": "Synthetic Lab",
        },
    )
    assert response.status_code == 200


def test_settings_returns_runtime_context_and_available_cases(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo", "Demo Case")
    _create_case(client, "CASE-20260627-alpha", "Alpha Case")

    response = client.get("/api/settings")

    assert response.status_code == 200
    payload = response.json()
    assert payload["traceusb_home_abs"] == str(tmp_path.resolve())
    assert payload["cases_root_abs"] == str((tmp_path / "cases").resolve())
    assert payload["default_cases_root_abs"] == str((tmp_path / "cases").resolve())
    assert payload["active_case_id"] == "CASE-20260624-demo"
    assert [case["case_id"] for case in payload["available_cases"]] == [
        "CASE-20260624-demo",
        "CASE-20260627-alpha",
    ]
    assert payload["recent_case_ids"] == ["CASE-20260624-demo"]
    assert payload["warnings"] == []


def test_settings_falls_back_to_first_case_when_demo_is_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260627-zulu")
    _create_case(client, "CASE-20260627-alpha")

    response = client.get("/api/settings")

    assert response.status_code == 200
    assert response.json()["active_case_id"] == "CASE-20260627-alpha"


def test_fresh_home_has_no_active_case_and_case_bound_reads_do_not_mutate(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    missing_case_id = "CASE-20260624-demo"

    settings = client.get("/api/settings")
    responses = [
        client.get(
            "/api/agent/confirmations",
            params={"case_id": missing_case_id},
        ),
        client.get(
            "/api/agent/action-approvals",
            params={"case_id": missing_case_id},
        ),
        client.get(
            "/api/agent/attachments",
            params={"case_id": missing_case_id},
        ),
        client.get(
            "/api/agent/runs",
            params={"case_id": missing_case_id},
        ),
    ]

    assert settings.status_code == 200
    assert settings.json()["active_case_id"] is None
    assert settings.json()["available_cases"] == []
    assert settings.json()["warnings"] == [
        "No readable case exists under TRACEUSB_HOME/cases; "
        "no active case is selected."
    ]
    assert [response.status_code for response in responses] == [404, 404, 404, 404]
    assert not (tmp_path / "cases").exists()
    assert not (
        tmp_path / "cases" / missing_case_id / "case.db"
    ).exists()


def test_settings_skips_incomplete_case_database_without_mutating_it(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260627-valid")
    incomplete_db = (
        tmp_path / "cases" / "CASE-20260624-demo" / "case.db"
    )
    incomplete_db.parent.mkdir(parents=True)
    incomplete_db.write_bytes(b"")

    response = client.get("/api/settings")

    assert response.status_code == 200
    assert response.json()["active_case_id"] == "CASE-20260627-valid"
    assert [
        case["case_id"] for case in response.json()["available_cases"]
    ] == ["CASE-20260627-valid"]
    assert incomplete_db.read_bytes() == b""


def test_settings_never_returns_minimax_api_key_value_or_name(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setenv("MiniMax_API_KEY", secret_key)
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo")

    response = client.get("/api/settings")

    assert response.status_code == 200
    assert secret_key not in response.text
    assert "MiniMax_API_KEY" not in response.text


def test_settings_warning_does_not_echo_malicious_persisted_active_case(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260627-alpha", "Alpha Case")
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "runtime_settings.json").write_text(
        json.dumps(
            {
                "active_case_id": "MiniMax_API_KEY",
                "recent_case_ids": ["MiniMax_API_KEY"],
            }
        ),
        encoding="utf-8",
    )

    response = client.get("/api/settings")

    assert response.status_code == 200
    assert "MiniMax_API_KEY" not in response.text
    assert response.json()["warnings"] == [
        "Persisted active_case_id is not available under current TRACEUSB_HOME."
    ]


def test_put_active_case_persists_existing_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo")
    _create_case(client, "CASE-20260627-active")

    response = client.put(
        "/api/settings/active-case",
        json={"case_id": " CASE-20260627-active "},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["active_case_id"] == "CASE-20260627-active"
    assert payload["recent_case_ids"][0] == "CASE-20260627-active"
    settings_file = tmp_path / "config" / "runtime_settings.json"
    assert settings_file.is_file()
    assert "CASE-20260627-active" in settings_file.read_text(encoding="utf-8")

    restored = client.get("/api/settings")
    assert restored.status_code == 200
    assert restored.json()["active_case_id"] == "CASE-20260627-active"


def test_put_active_case_write_failure_does_not_leak_secret(tmp_path, monkeypatch):
    secret_key = "test-minimax-key-that-must-not-leak"

    def raise_secret_oserror(*_args, **_kwargs):
        raise OSError(f"MiniMax_API_KEY {secret_key}")

    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    monkeypatch.setattr("app.api.settings.write_runtime_settings", raise_secret_oserror)
    client = TestClient(app)
    _create_case(client, "CASE-20260627-active")

    response = client.put(
        "/api/settings/active-case",
        json={"case_id": "CASE-20260627-active"},
    )

    assert response.status_code == 500
    assert "MiniMax_API_KEY" not in response.text
    assert secret_key not in response.text
    assert response.json()["detail"] == "Failed to write runtime settings."


def test_put_active_case_rejects_unknown_case(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo")

    response = client.put(
        "/api/settings/active-case",
        json={"case_id": "CASE-20260627-missing"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Case not found."


def test_put_active_case_unknown_case_does_not_echo_secret_like_case_id(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    client = TestClient(app)
    _create_case(client, "CASE-20260624-demo")

    response = client.put(
        "/api/settings/active-case",
        json={"case_id": "CASE-20260627-MiniMax_API_KEY"},
    )

    assert response.status_code == 404
    assert "MiniMax_API_KEY" not in response.text
    assert response.json()["detail"] == "Case not found."


def test_put_active_case_rejects_invalid_case_id(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEUSB_HOME", str(tmp_path))
    response = TestClient(app).put(
        "/api/settings/active-case",
        json={"case_id": "../outside"},
    )

    assert response.status_code == 400
