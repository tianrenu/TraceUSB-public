from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
import asyncio
import json

import pytest
from sqlmodel import Session

from app.core.paths import RuntimePaths
from app.domain.codex_responses import CodexResponsesRequest
from app.db.models import (
    AgentToolCallRecord,
    EvidenceRecord,
    InvestigationRunRecord,
    utc_now,
)
from app.db.session import create_sqlite_engine
from app.services.cases import create_case_workspace
from app.services.cloud_evidence_egress import (
    CLOUD_EVIDENCE_TOOL_NAME,
    CloudEvidenceAuthorizationUnavailable,
    CloudEvidenceEgressService,
    CloudEvidenceGatewayEgress,
    CloudEvidenceScopeInvalid,
    CloudEvidenceTransferConflict,
)
from app.services.codex_minimax_gateway import CodexMiniMaxGateway


CASE_ID = "CASE-20260727-CLOUD"
OTHER_CASE_ID = "CASE-20260727-CLOUD-OTHER"
RUN_ID = "RUN-CLOUD-1"
CALL_ID = "AGTC-CLOUD-1"
EVIDENCE_ID = "EV-CLOUD-LOG"
RAW = b"2026-07-27T01:02:03Z src=192.0.2.10 dst=198.51.100.20 action=allowed\n"


@pytest.fixture
def cloud_runtime(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path / "TraceUSB")
    create_case_workspace(runtime, CASE_ID, "Cloud Evidence", "Synthetic")
    create_case_workspace(runtime, OTHER_CASE_ID, "Other", "Synthetic")
    _add_evidence(runtime, CASE_ID, EVIDENCE_ID, RAW, "firewall_log")
    _add_evidence(
        runtime,
        OTHER_CASE_ID,
        "EV-CROSS",
        b"cross case\n",
        "firewall_log",
    )
    _add_runtime_call(runtime, CASE_ID, RUN_ID, CALL_ID)
    return runtime


def test_authorized_excerpt_is_injected_once_and_never_written_to_audit(
    cloud_runtime,
):
    service = CloudEvidenceEgressService(cloud_runtime)
    authorization = _authorize(service)
    transfer = service.prepare_transfer(
        case_id=CASE_ID,
        run_id=RUN_ID,
        tool_call_id=CALL_ID,
        authorization_id=authorization["authorization_id"],
        evidence_id=EVIDENCE_ID,
        data_category="security_log",
        byte_start=0,
        byte_length=len(RAW),
        purpose="Inspect the complete synthetic firewall event.",
    )

    assert transfer["status"] == "prepared"
    assert transfer["raw_excerpt_in_payload"] is False
    assert RAW.decode() not in json.dumps(transfer, ensure_ascii=False)

    lease = service.begin_transfer(
        case_id=CASE_ID,
        run_id=RUN_ID,
        transfer_id=transfer["transfer_id"],
    )

    assert lease.inject_raw is True
    assert RAW.decode().strip() in lease.provider_content
    assert lease.excerpt_sha256 == sha256(RAW).hexdigest()
    sent = service.mark_provider_accepted(
        case_id=CASE_ID,
        run_id=RUN_ID,
        transfer_id=transfer["transfer_id"],
    )
    assert sent["status"] == "sent"
    assert sent["committed_bytes"] == len(RAW)

    replay = service.begin_transfer(
        case_id=CASE_ID,
        run_id=RUN_ID,
        transfer_id=transfer["transfer_id"],
    )
    assert replay.inject_raw is False
    assert RAW.decode().strip() not in replay.provider_content
    assert "already processed" in replay.provider_content

    listing = service.get_authorization(
        CASE_ID,
        authorization["authorization_id"],
    )
    assert listing["bytes_committed"] == len(RAW)
    audit_text = (cloud_runtime.case_dir(CASE_ID) / "audit.log").read_text(
        encoding="utf-8"
    )
    assert RAW.decode().strip() not in audit_text
    assert "raw_excerpt_in_audit" in audit_text


def test_authorization_is_exact_current_case_bounded_and_revocable(cloud_runtime):
    service = CloudEvidenceEgressService(cloud_runtime)
    with pytest.raises(CloudEvidenceScopeInvalid):
        service.create_authorization(
            case_id=CASE_ID,
            authorization_source="Customer email",
            authorization_source_ref="MAIL-1",
            operator_label="operator",
            allowed_data_categories=["security_log"],
            allowed_evidence_ids=["EV-CROSS"],
            expires_at=utc_now() + timedelta(hours=1),
        )
    with pytest.raises(CloudEvidenceScopeInvalid):
        service.create_authorization(
            case_id=CASE_ID,
            authorization_source="Customer email",
            authorization_source_ref="MAIL-1",
            operator_label="operator",
            allowed_data_categories=["security_log"],
            allowed_evidence_ids=[EVIDENCE_ID],
            expires_at=utc_now() + timedelta(days=2),
        )

    authorization = _authorize(service)
    revoked = service.revoke_authorization(
        case_id=CASE_ID,
        authorization_id=authorization["authorization_id"],
        operator_label="operator",
        reason="Synthetic customer withdrew authorization.",
    )
    assert revoked["status"] == "revoked"

    with pytest.raises(CloudEvidenceAuthorizationUnavailable):
        service.prepare_transfer(
            case_id=CASE_ID,
            run_id=RUN_ID,
            tool_call_id=CALL_ID,
            authorization_id=authorization["authorization_id"],
            evidence_id=EVIDENCE_ID,
            data_category="security_log",
            byte_start=0,
            byte_length=len(RAW),
            purpose="Must fail after revocation.",
        )


def test_transfer_rejects_tamper_category_and_toolcall_mismatch(cloud_runtime):
    service = CloudEvidenceEgressService(cloud_runtime)
    authorization = _authorize(service)

    with pytest.raises(CloudEvidenceScopeInvalid):
        service.prepare_transfer(
            case_id=CASE_ID,
            run_id=RUN_ID,
            tool_call_id=CALL_ID,
            authorization_id=authorization["authorization_id"],
            evidence_id=EVIDENCE_ID,
            data_category="customer_note",
            byte_start=0,
            byte_length=len(RAW),
            purpose="Wrong category.",
        )
    with pytest.raises(CloudEvidenceScopeInvalid):
        service.prepare_transfer(
            case_id=CASE_ID,
            run_id=RUN_ID,
            tool_call_id="AGTC-NOT-FOUND",
            authorization_id=authorization["authorization_id"],
            evidence_id=EVIDENCE_ID,
            data_category="security_log",
            byte_start=0,
            byte_length=len(RAW),
            purpose="Missing durable ToolCall.",
        )

    transfer = service.prepare_transfer(
        case_id=CASE_ID,
        run_id=RUN_ID,
        tool_call_id=CALL_ID,
        authorization_id=authorization["authorization_id"],
        evidence_id=EVIDENCE_ID,
        data_category="security_log",
        byte_start=0,
        byte_length=len(RAW),
        purpose="Prepare before tamper.",
    )
    path = cloud_runtime.traceusb_home / "cases" / CASE_ID / "evidence" / "cloud.log"
    path.write_bytes(b"tampered\n")
    with pytest.raises((CloudEvidenceTransferConflict, ValueError)):
        service.begin_transfer(
            case_id=CASE_ID,
            run_id=RUN_ID,
            transfer_id=transfer["transfer_id"],
        )


def test_concurrent_begin_commits_quota_once(cloud_runtime):
    service = CloudEvidenceEgressService(cloud_runtime)
    authorization = _authorize(service)
    transfer = service.prepare_transfer(
        case_id=CASE_ID,
        run_id=RUN_ID,
        tool_call_id=CALL_ID,
        authorization_id=authorization["authorization_id"],
        evidence_id=EVIDENCE_ID,
        data_category="security_log",
        byte_start=0,
        byte_length=len(RAW),
        purpose="Concurrent exact begin.",
    )

    def begin():
        return CloudEvidenceEgressService(cloud_runtime).begin_transfer(
            case_id=CASE_ID,
            run_id=RUN_ID,
            transfer_id=transfer["transfer_id"],
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        leases = list(pool.map(lambda _item: begin(), range(2)))

    assert sum(item.inject_raw for item in leases) == 1
    authorization_after = service.get_authorization(
        CASE_ID,
        authorization["authorization_id"],
    )
    assert authorization_after["bytes_committed"] == len(RAW)


def test_gateway_injects_exact_raw_once_then_replays_only_sanitized_marker(
    cloud_runtime,
):
    service = CloudEvidenceEgressService(cloud_runtime)
    authorization = _authorize(service)
    transfer = _prepare(
        service,
        authorization["authorization_id"],
        call_id=CALL_ID,
        byte_start=0,
        byte_length=len(RAW),
    )
    outcome = _opaque_outcome(transfer["transfer_id"])
    assert RAW.decode().strip() not in outcome
    request = _gateway_request([(CALL_ID, outcome)])
    captured: list[dict] = []

    async def provider(payload):
        captured.append(payload)
        for event in _provider_text_events():
            yield event

    gateway = CodexMiniMaxGateway(
        provider,
        response_id_factory=lambda: "resp_cloud_once",
        evidence_egress=CloudEvidenceGatewayEgress(
            cloud_runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
        ),
    )

    first_events = asyncio.run(_collect_gateway(gateway, request))
    first_payload = json.dumps(captured[-1], ensure_ascii=False)
    assert first_events[-1]["type"] == "response.completed"
    assert first_payload.count(RAW.decode().strip()) == 1
    assert service.get_transfer(CASE_ID, transfer["transfer_id"])["status"] == "sent"

    replay_events = asyncio.run(_collect_gateway(gateway, request))
    replay_payload = json.dumps(captured[-1], ensure_ascii=False)
    assert replay_events[-1]["type"] == "response.completed"
    assert RAW.decode().strip() not in replay_payload
    assert "already processed" in replay_payload


def test_gateway_transport_failure_marks_unknown_and_never_auto_retries_raw(
    cloud_runtime,
):
    service = CloudEvidenceEgressService(cloud_runtime)
    authorization = _authorize(service)
    transfer = _prepare(
        service,
        authorization["authorization_id"],
        call_id=CALL_ID,
        byte_start=0,
        byte_length=len(RAW),
    )
    request = _gateway_request(
        [(CALL_ID, _opaque_outcome(transfer["transfer_id"]))]
    )
    captured: list[dict] = []

    async def failing_provider(payload):
        captured.append(payload)
        if False:
            yield {}
        raise OSError("synthetic transport failure")

    gateway = CodexMiniMaxGateway(
        failing_provider,
        response_id_factory=lambda: "resp_cloud_unknown",
        evidence_egress=CloudEvidenceGatewayEgress(
            cloud_runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
        ),
    )

    events = asyncio.run(_collect_gateway(gateway, request))

    assert events[-1]["type"] == "response.failed"
    assert RAW.decode().strip() in json.dumps(captured[-1], ensure_ascii=False)
    assert (
        service.get_transfer(CASE_ID, transfer["transfer_id"])["status"]
        == "outcome_unknown"
    )

    replay_capture: list[dict] = []

    async def replay_provider(payload):
        replay_capture.append(payload)
        for event in _provider_text_events():
            yield event

    replay_gateway = CodexMiniMaxGateway(
        replay_provider,
        response_id_factory=lambda: "resp_cloud_unknown_replay",
        evidence_egress=CloudEvidenceGatewayEgress(
            cloud_runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
        ),
    )
    asyncio.run(_collect_gateway(replay_gateway, request))
    replay_payload = json.dumps(replay_capture[-1], ensure_ascii=False)
    assert RAW.decode().strip() not in replay_payload
    assert "outcome_unknown" in replay_payload


def test_gateway_revocation_and_secret_excerpt_fail_before_provider_egress(
    cloud_runtime,
    monkeypatch,
):
    service = CloudEvidenceEgressService(cloud_runtime)
    authorization = _authorize(service)
    revoked_transfer = _prepare(
        service,
        authorization["authorization_id"],
        call_id=CALL_ID,
        byte_start=0,
        byte_length=len(RAW),
    )
    service.revoke_authorization(
        case_id=CASE_ID,
        authorization_id=authorization["authorization_id"],
        operator_label="operator",
        reason="Synthetic revocation before provider send.",
    )
    provider_called = False

    async def provider(_payload):
        nonlocal provider_called
        provider_called = True
        for event in _provider_text_events():
            yield event

    revoked_gateway = CodexMiniMaxGateway(
        provider,
        response_id_factory=lambda: "resp_cloud_revoked",
        evidence_egress=CloudEvidenceGatewayEgress(
            cloud_runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
        ),
    )
    revoked_events = asyncio.run(
        _collect_gateway(
            revoked_gateway,
            _gateway_request(
                [(CALL_ID, _opaque_outcome(revoked_transfer["transfer_id"]))]
            ),
        )
    )
    assert revoked_events[-1]["type"] == "response.failed"
    assert provider_called is False

    secret = RAW.decode().strip()
    monkeypatch.setenv("MiniMax_API_KEY", secret)
    other_call_id = "AGTC-CLOUD-SECRET"
    _add_runtime_call(cloud_runtime, CASE_ID, RUN_ID, other_call_id)
    new_authorization = _authorize(service)
    secret_transfer = _prepare(
        service,
        new_authorization["authorization_id"],
        call_id=other_call_id,
        byte_start=0,
        byte_length=len(RAW),
    )
    secret_gateway = CodexMiniMaxGateway(
        provider,
        response_id_factory=lambda: "resp_cloud_secret",
        secret_values=(secret,),
        evidence_egress=CloudEvidenceGatewayEgress(
            cloud_runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
        ),
    )
    secret_events = asyncio.run(
        _collect_gateway(
            secret_gateway,
            _gateway_request(
                [(other_call_id, _opaque_outcome(secret_transfer["transfer_id"]))]
            ),
        )
    )
    serialized_events = json.dumps(secret_events, ensure_ascii=False)
    assert secret_events[-1]["type"] == "response.failed"
    assert secret not in serialized_events
    assert provider_called is False
    assert secret not in (
        cloud_runtime.case_dir(CASE_ID) / "audit.log"
    ).read_text(encoding="utf-8")


def test_provider_accept_audit_mirror_failure_is_durable_sent_and_replay_safe(
    cloud_runtime,
    monkeypatch,
):
    service = CloudEvidenceEgressService(cloud_runtime)
    authorization = _authorize(service)
    transfer = _prepare(
        service,
        authorization["authorization_id"],
        call_id=CALL_ID,
        byte_start=0,
        byte_length=len(RAW),
    )
    request = _gateway_request(
        [(CALL_ID, _opaque_outcome(transfer["transfer_id"]))]
    )
    real_mirror = __import__(
        "app.services.cloud_evidence_egress",
        fromlist=["mirror_existing_audit_event"],
    ).mirror_existing_audit_event
    calls = 0

    def fail_second_mirror(case_dir, audit_id):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("synthetic sent audit mirror failure")
        return real_mirror(case_dir, audit_id)

    monkeypatch.setattr(
        "app.services.cloud_evidence_egress.mirror_existing_audit_event",
        fail_second_mirror,
    )
    captured: list[dict] = []

    async def provider(payload):
        captured.append(payload)
        for event in _provider_text_events():
            yield event

    gateway = CodexMiniMaxGateway(
        provider,
        response_id_factory=lambda: "resp_cloud_mirror",
        evidence_egress=CloudEvidenceGatewayEgress(
            cloud_runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
        ),
    )
    events = asyncio.run(_collect_gateway(gateway, request))

    assert events[-1]["type"] == "response.failed"
    assert service.get_transfer(CASE_ID, transfer["transfer_id"])["status"] == "sent"

    calls = 0
    captured.clear()
    replay_events = asyncio.run(_collect_gateway(gateway, request))
    replay_payload = json.dumps(captured[-1], ensure_ascii=False)
    assert replay_events[-1]["type"] == "response.completed"
    assert RAW.decode().strip() not in replay_payload
    assert "already processed" in replay_payload


def test_gateway_only_injects_new_prepared_transfer_from_complete_history(
    cloud_runtime,
):
    service = CloudEvidenceEgressService(cloud_runtime)
    authorization = _authorize(service)
    first_length = 20
    first = _prepare(
        service,
        authorization["authorization_id"],
        call_id=CALL_ID,
        byte_start=0,
        byte_length=first_length,
    )
    first_lease = service.begin_transfer(
        case_id=CASE_ID,
        run_id=RUN_ID,
        transfer_id=first["transfer_id"],
    )
    service.mark_provider_accepted(
        case_id=CASE_ID,
        run_id=RUN_ID,
        transfer_id=first["transfer_id"],
    )
    second_call_id = "AGTC-CLOUD-2"
    _add_runtime_call(cloud_runtime, CASE_ID, RUN_ID, second_call_id)
    second_start = first_length
    second_length = len(RAW) - second_start
    second = _prepare(
        service,
        authorization["authorization_id"],
        call_id=second_call_id,
        byte_start=second_start,
        byte_length=second_length,
    )
    request = _gateway_request(
        [
            (CALL_ID, _opaque_outcome(first["transfer_id"])),
            (second_call_id, _opaque_outcome(second["transfer_id"])),
        ]
    )
    captured: list[dict] = []

    async def provider(payload):
        captured.append(payload)
        for event in _provider_text_events():
            yield event

    gateway = CodexMiniMaxGateway(
        provider,
        response_id_factory=lambda: "resp_cloud_history",
        evidence_egress=CloudEvidenceGatewayEgress(
            cloud_runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
        ),
    )
    asyncio.run(_collect_gateway(gateway, request))
    serialized = json.dumps(captured[-1], ensure_ascii=False)

    assert first_lease.provider_content.split("RAW_UTF8_BEGIN\n", 1)[1].split(
        "\nRAW_UTF8_END", 1
    )[0] not in serialized
    assert RAW[second_start:].decode().strip() in serialized
    assert serialized.count("[TRACEUSB_AUTHORIZED_EVIDENCE_EXCERPT]") == 1
    assert "already processed" in serialized


def _authorize(service: CloudEvidenceEgressService):
    return service.create_authorization(
        case_id=CASE_ID,
        authorization_source="Synthetic customer email",
        authorization_source_ref="MAIL-SYNTHETIC-1",
        operator_label="local-operator",
        allowed_data_categories=["security_log"],
        allowed_evidence_ids=[EVIDENCE_ID],
        expires_at=utc_now() + timedelta(hours=1),
        max_excerpt_bytes=1024,
        max_total_bytes=4096,
    )


def _prepare(
    service: CloudEvidenceEgressService,
    authorization_id: str,
    *,
    call_id: str,
    byte_start: int,
    byte_length: int,
):
    return service.prepare_transfer(
        case_id=CASE_ID,
        run_id=RUN_ID,
        tool_call_id=call_id,
        authorization_id=authorization_id,
        evidence_id=EVIDENCE_ID,
        data_category="security_log",
        byte_start=byte_start,
        byte_length=byte_length,
        purpose=f"Share synthetic bytes {byte_start}:{byte_start + byte_length}.",
    )


def _opaque_outcome(transfer_id: str) -> str:
    return json.dumps(
        {
            "tool_name": CLOUD_EVIDENCE_TOOL_NAME,
            "details": {
                "content_type": "cloud_evidence_excerpt_prepared",
                "transfer_id": transfer_id,
                "raw_excerpt_in_outcome": False,
            },
        },
        ensure_ascii=False,
        sort_keys=True,
    )


def _gateway_request(outputs: list[tuple[str, str]]) -> CodexResponsesRequest:
    input_items: list[dict] = [
        {
            "type": "message",
            "role": "user",
            "content": [{"type": "input_text", "text": "Analyze authorized Evidence."}],
        }
    ]
    for call_id, output in outputs:
        input_items.extend(
            [
                {
                    "type": "function_call",
                    "namespace": "mcp__traceusb",
                    "name": CLOUD_EVIDENCE_TOOL_NAME,
                    "arguments": "{}",
                    "call_id": call_id,
                },
                {
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": output,
                },
            ]
        )
    return CodexResponsesRequest.model_validate(
        {
            "model": "traceusb-runtime",
            "instructions": "Use only managed authorized Evidence.",
            "input": input_items,
            "tools": [
                {
                    "type": "namespace",
                    "name": "mcp__traceusb",
                    "description": "TraceUSB domain tools.",
                    "tools": [
                        {
                            "type": "function",
                            "name": CLOUD_EVIDENCE_TOOL_NAME,
                            "description": "Share an authorized Evidence excerpt.",
                            "parameters": {
                                "type": "object",
                                "properties": {},
                                "additionalProperties": False,
                            },
                            "strict": True,
                        }
                    ],
                }
            ],
            "tool_choice": "auto",
            "parallel_tool_calls": False,
            "reasoning": {"summary": "auto"},
            "store": False,
            "stream": True,
            "include": ["reasoning.encrypted_content"],
        }
    )


async def _collect_gateway(gateway, request):
    return [event async for event in gateway.stream_events(request)]


def _provider_text_events():
    return [
        {
            "type": "message_start",
            "message": {
                "id": "msg_cloud",
                "type": "message",
                "role": "assistant",
                "content": [],
                "usage": {"input_tokens": 10, "cache_read_input_tokens": 0},
            },
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "text", "text": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": "Synthetic analysis complete."},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn", "stop_sequence": None},
            "usage": {"output_tokens": 4},
        },
        {"type": "message_stop"},
    ]


def _add_evidence(runtime, case_id, evidence_id, content, source_type):
    case_dir = runtime.case_dir(case_id)
    path = case_dir / "evidence" / "cloud.log"
    path.write_bytes(content)
    with Session(create_sqlite_engine(case_dir / "case.db")) as session:
        session.add(
            EvidenceRecord(
                evidence_id=evidence_id,
                case_id=case_id,
                source_type=source_type,
                original_filename=path.name,
                stored_abs_path=str(path.resolve()),
                stored_rel_path=runtime.rel_to_home(path).as_posix(),
                sha256=sha256(content).hexdigest(),
                size=len(content),
                parser_status="parsed",
            )
        )
        session.commit()


def _add_runtime_call(runtime, case_id, run_id, call_id):
    db_path = runtime.case_dir(case_id) / "case.db"
    with Session(create_sqlite_engine(db_path)) as session:
        if session.get(InvestigationRunRecord, run_id) is None:
            session.add(
                InvestigationRunRecord(
                    run_id=run_id,
                    case_id=case_id,
                    goal="Share an authorized synthetic Evidence excerpt.",
                    status="running",
                    planner_mode="codex_runtime",
                    owner_instance_id="owner-cloud",
                )
            )
        session.add(
            AgentToolCallRecord(
                tool_call_id=call_id,
                run_id=run_id,
                step_id=f"STEP-{call_id}",
                case_id=case_id,
                attempt_no=1,
                tool_name=CLOUD_EVIDENCE_TOOL_NAME,
                tool_version="1.0.0",
                category="read_only",
                status="running",
                idempotency_key=f"cloud-egress-{call_id}",
                input_json="{}",
                input_sha256=sha256(b"{}").hexdigest(),
            )
        )
        session.commit()
