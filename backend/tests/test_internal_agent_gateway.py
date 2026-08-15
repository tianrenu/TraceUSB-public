from __future__ import annotations

from collections.abc import AsyncIterator
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.internal_agent_gateway import create_internal_agent_gateway_app
from app.domain.codex_responses import CodexResponsesRequest
from app.services.codex_minimax_gateway import CodexMiniMaxGateway


FIXTURES = Path(__file__).parent / "fixtures" / "minimax_protocol"
CAPABILITY = "synthetic-gateway-capability"
RUNTIME_INSTANCE_ID = "runtime-gateway-test"


def _request_payload() -> dict:
    return json.loads(
        (FIXTURES / "requests" / "basic.responses.json").read_text(encoding="utf-8")
    )


def _provider_events() -> list[dict]:
    return [
        json.loads(line)
        for line in (
            FIXTURES / "streams" / "text.minimax.jsonl"
        ).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


async def _events(items: list[dict]) -> AsyncIterator[dict]:
    for item in items:
        yield item


def _gateway(*, secret_values=()) -> CodexMiniMaxGateway:
    return CodexMiniMaxGateway(
        lambda _payload: _events(_provider_events()),
        response_id_factory=lambda: "resp_gateway_api",
        secret_values=secret_values,
    )


def _client(gateway: CodexMiniMaxGateway | None = None) -> TestClient:
    return TestClient(
        create_internal_agent_gateway_app(
            gateway or _gateway(),
            capability=CAPABILITY,
            runtime_instance_id=RUNTIME_INSTANCE_ID,
        ),
        client=("127.0.0.1", 51235),
    )


def _headers(**overrides: str) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "X-TraceUSB-Gateway-Capability": CAPABILITY,
        "X-TraceUSB-Runtime-Instance": RUNTIME_INSTANCE_ID,
    }
    headers.update(overrides)
    return headers


def test_gateway_endpoint_streams_exact_responses_sse():
    response = _client().post(
        "/v1/responses",
        headers=_headers(),
        json=_request_payload(),
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-store"
    assert "event: response.created" in response.text
    assert "event: response.completed" in response.text
    assert '"id":"resp_gateway_api"' in response.text


def test_gateway_requires_loopback_capability_and_runtime_binding():
    app = create_internal_agent_gateway_app(
        _gateway(),
        capability=CAPABILITY,
        runtime_instance_id=RUNTIME_INSTANCE_ID,
    )
    remote = TestClient(app, client=("192.0.2.10", 51235)).post(
        "/v1/responses",
        headers=_headers(),
        json=_request_payload(),
    )
    missing = _client().post(
        "/v1/responses",
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        json=_request_payload(),
    )
    wrong_runtime = _client().post(
        "/v1/responses",
        headers=_headers(**{"X-TraceUSB-Runtime-Instance": "other-runtime"}),
        json=_request_payload(),
    )

    assert remote.status_code == 403
    assert missing.status_code == 401
    assert wrong_runtime.status_code == 401
    assert CAPABILITY not in remote.text + missing.text + wrong_runtime.text


def test_gateway_rejects_non_loopback_origin_and_wrong_media_contract():
    bad_origin = _client().post(
        "/v1/responses",
        headers=_headers(Origin="https://example.invalid"),
        json=_request_payload(),
    )
    bad_content_type = _client().post(
        "/v1/responses",
        headers=_headers(**{"Content-Type": "text/plain"}),
        content=json.dumps(_request_payload()),
    )
    bad_accept = _client().post(
        "/v1/responses",
        headers=_headers(Accept="application/json"),
        json=_request_payload(),
    )

    assert bad_origin.status_code == 403
    assert bad_content_type.status_code == 415
    assert bad_accept.status_code == 406


def test_gateway_rejects_malformed_duplicate_and_oversized_json():
    malformed = _client().post(
        "/v1/responses",
        headers=_headers(),
        content=b"{not-json",
    )
    duplicate = _client().post(
        "/v1/responses",
        headers=_headers(),
        content=b'{"model":"first","model":"second"}',
    )
    oversized = _client().post(
        "/v1/responses",
        headers=_headers(),
        content=b"{" + b"x" * 1_048_576 + b"}",
    )

    assert malformed.status_code == 400
    assert duplicate.status_code == 400
    assert oversized.status_code == 413


def test_gateway_semantic_failure_is_secret_free_responses_event():
    secret = "synthetic-minimax-secret"
    payload = _request_payload()
    payload["input"][1]["content"][0]["text"] = f"echo {secret}"

    response = _client(_gateway(secret_values=(secret,))).post(
        "/v1/responses",
        headers=_headers(),
        json=payload,
    )

    assert response.status_code == 200
    assert "event: response.failed" in response.text
    assert '"code":"invalid_request"' in response.text
    assert secret not in response.text
    assert CAPABILITY not in response.text


def test_gateway_schema_failure_returns_bounded_http_error():
    payload = _request_payload()
    payload["unknown_field"] = "must-fail"

    response = _client().post(
        "/v1/responses",
        headers=_headers(),
        json=payload,
    )

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_responses_request"}


def test_gateway_class_converts_provider_failure_to_same_response_id():
    async def failed_provider(_payload: dict) -> AsyncIterator[dict]:
        if False:
            yield {}
        raise OSError("synthetic provider failure")

    gateway = CodexMiniMaxGateway(
        failed_provider,
        response_id_factory=lambda: "resp_gateway_failed",
    )
    response = _client(gateway).post(
        "/v1/responses",
        headers=_headers(),
        json=_request_payload(),
    )

    assert response.status_code == 200
    assert "event: response.failed" in response.text
    assert '"id":"resp_gateway_failed"' in response.text
    assert "synthetic provider failure" not in response.text


def test_gateway_class_contains_unexpected_provider_failure():
    secret = "unexpected-provider-secret"

    async def failed_provider(_payload: dict) -> AsyncIterator[dict]:
        if False:
            yield {}
        raise RuntimeError(f"unexpected provider failure {secret}")

    gateway = CodexMiniMaxGateway(
        failed_provider,
        response_id_factory=lambda: "resp_gateway_unexpected",
        secret_values=(secret,),
    )
    response = _client(gateway).post(
        "/v1/responses",
        headers=_headers(),
        json=_request_payload(),
    )

    assert response.status_code == 200
    assert "event: response.failed" in response.text
    assert '"code":"gateway_error"' in response.text
    assert secret not in response.text
