from __future__ import annotations

import asyncio
import hmac
from ipaddress import ip_address
import json
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError

from app.domain.codex_responses import CodexResponsesRequest
from app.services.codex_minimax_gateway import (
    CodexMiniMaxGateway,
    encode_sse_event,
)


GATEWAY_ROUTE = "/v1/responses"
MAX_GATEWAY_REQUEST_BYTES = 1_048_576
GATEWAY_CAPABILITY_HEADER = "x-traceusb-gateway-capability"
RUNTIME_INSTANCE_HEADER = "x-traceusb-runtime-instance"


def create_internal_agent_gateway_app(
    gateway: CodexMiniMaxGateway,
    *,
    capability: str,
    runtime_instance_id: str,
) -> FastAPI:
    """Create a loopback-only, capability-bound Responses gateway."""

    if not capability or len(capability) > 4_096:
        raise ValueError("Gateway capability is invalid.")
    if not runtime_instance_id or len(runtime_instance_id) > 256:
        raise ValueError("Runtime instance identifier is invalid.")

    app = FastAPI(
        title="TraceUSB Internal Agent Gateway",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.post(GATEWAY_ROUTE, include_in_schema=False)
    async def post_responses(request: Request):
        if not _is_loopback(request.client.host if request.client else ""):
            return _http_error(403, "loopback_required")
        origin = request.headers.get("origin")
        if origin and not _is_loopback_origin(origin):
            return _http_error(403, "origin_not_allowed")
        if not _bound_header_matches(
            request.headers.get(GATEWAY_CAPABILITY_HEADER, ""), capability
        ) or not _bound_header_matches(
            request.headers.get(RUNTIME_INSTANCE_HEADER, ""), runtime_instance_id
        ):
            return _http_error(401, "invalid_gateway_binding")
        if (
            request.headers.get("content-type", "")
            .split(";", 1)[0]
            .strip()
            .lower()
            != "application/json"
        ):
            return _http_error(415, "content_type_required")
        accepts = {
            item.split(";", 1)[0].strip().lower()
            for item in request.headers.get("accept", "").split(",")
        }
        if "text/event-stream" not in accepts:
            return _http_error(406, "event_stream_required")

        try:
            payload = await _read_bounded_json(request)
            typed_request = CodexResponsesRequest.model_validate(payload)
        except _RequestTooLarge:
            return _http_error(413, "request_too_large")
        except ValidationError:
            return _http_error(400, "invalid_responses_request")
        except (UnicodeDecodeError, json.JSONDecodeError, _DuplicateJsonKey, ValueError):
            return _http_error(400, "invalid_json")

        async def encoded_events():
            try:
                async for event in gateway.stream_events(typed_request):
                    yield encode_sse_event(event)
            except asyncio.CancelledError:
                raise

        return StreamingResponse(
            encoded_events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
            },
        )

    return app


class _RequestTooLarge(ValueError):
    pass


class _DuplicateJsonKey(ValueError):
    pass


async def _read_bounded_json(request: Request) -> dict[str, Any]:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            length = int(content_length)
        except ValueError:
            raise ValueError("Invalid content length.") from None
        if length < 0:
            raise ValueError("Invalid content length.")
        if length > MAX_GATEWAY_REQUEST_BYTES:
            raise _RequestTooLarge()

    raw = await request.body()
    if len(raw) > MAX_GATEWAY_REQUEST_BYTES:
        raise _RequestTooLarge()
    text = raw.decode("utf-8", errors="strict")

    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise _DuplicateJsonKey()
            result[key] = value
        return result

    def reject_constant(_value: str) -> None:
        raise ValueError("Non-finite JSON number.")

    payload = json.loads(
        text,
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )
    if type(payload) is not dict:
        raise ValueError("Gateway request must be a JSON object.")
    return payload


def _bound_header_matches(candidate: str, expected: str) -> bool:
    return bool(candidate) and hmac.compare_digest(candidate, expected)


def _is_loopback(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host.lower() == "localhost"


def _is_loopback_origin(origin: str) -> bool:
    try:
        parsed = urlsplit(origin)
        return all(
            (
                origin == origin.strip(),
                parsed.scheme in {"http", "https"},
                bool(parsed.netloc),
                parsed.username is None,
                parsed.password is None,
                parsed.path in {"", "/"},
                not parsed.query,
                not parsed.fragment,
                _is_loopback(parsed.hostname or ""),
            )
        )
    except ValueError:
        return False


def _http_error(status_code: int, code: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": code})


__all__ = [
    "GATEWAY_CAPABILITY_HEADER",
    "GATEWAY_ROUTE",
    "MAX_GATEWAY_REQUEST_BYTES",
    "RUNTIME_INSTANCE_HEADER",
    "create_internal_agent_gateway_app",
]
