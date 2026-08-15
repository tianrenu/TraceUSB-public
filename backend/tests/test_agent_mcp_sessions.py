from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from app.services.agent_mcp_sessions import (
    AgentMcpCapabilityRejected,
    AgentMcpMaxStepsReached,
    AgentMcpSessionRegistry,
    AgentMcpSessionBusy,
    AgentMcpSessionState,
    AgentMcpToolForbidden,
)


CASE_ID = "CASE-20260716-MCP-SESSION"


def _registry(now: list[datetime]) -> AgentMcpSessionRegistry:
    return AgentMcpSessionRegistry(clock=lambda: now[0])


def _issue(registry: AgentMcpSessionRegistry):
    return registry.issue(
        case_id=CASE_ID,
        run_id="RUN-MCP-001",
        runtime_instance_id="RUNTIME-MCP-001",
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=60,
    )


def test_issue_keeps_only_capability_digest_and_hides_raw_token_from_repr():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)

    grant = _issue(registry)
    binding = registry.authorize(
        grant.capability,
        runtime_instance_id="RUNTIME-MCP-001",
    )

    assert binding.case_id == CASE_ID
    assert binding.run_id == "RUN-MCP-001"
    assert binding.runtime_instance_id == "RUNTIME-MCP-001"
    assert binding.capability_sha256 != grant.capability
    assert len(binding.capability_sha256) == 64
    assert grant.capability not in repr(grant)
    assert grant.capability not in repr(binding)
    assert grant.capability not in repr(registry)


@pytest.mark.parametrize("mutation", ["forged", "expired", "revoked", "runtime_mismatch"])
def test_invalid_capabilities_share_one_bounded_error_and_do_not_reserve_steps(mutation: str):
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)
    grant = _issue(registry)
    capability = grant.capability
    runtime_instance_id = "RUNTIME-MCP-001"
    if mutation == "forged":
        capability = grant.capability[:-1] + ("A" if grant.capability[-1] != "A" else "B")
    elif mutation == "expired":
        now[0] += timedelta(seconds=60)
    elif mutation == "revoked":
        registry.revoke(grant.session_id)
    elif mutation == "runtime_mismatch":
        runtime_instance_id = "RUNTIME-MCP-OTHER"

    with pytest.raises(AgentMcpCapabilityRejected) as exc_info:
        registry.reserve_tool_step(
            capability,
            runtime_instance_id=runtime_instance_id,
            tool_name="case_status_read",
        )

    assert exc_info.value.error_code == "invalid_capability"
    assert capability not in str(exc_info.value)
    snapshot = registry.snapshot(grant.session_id)
    assert snapshot.steps_reserved == 0


def test_disallowed_tool_does_not_consume_step_budget():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)
    grant = _issue(registry)

    with pytest.raises(AgentMcpToolForbidden):
        registry.reserve_tool_step(
            grant.capability,
            runtime_instance_id="RUNTIME-MCP-001",
            tool_name="evidence_search",
        )

    assert registry.snapshot(grant.session_id).steps_reserved == 0


def test_capability_issuance_rejects_tools_outside_agent_mcp_boundary():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)

    with pytest.raises(ValueError, match="outside the Agent MCP boundary"):
        registry.issue(
            case_id=CASE_ID,
            run_id="RUN-MCP-HIDDEN",
            runtime_instance_id="RUNTIME-MCP-HIDDEN",
            allowed_tools={"traceusb_unknown_tool"},
            ttl_seconds=60,
        )


def test_step_reservation_is_atomic_and_rejects_the_eleventh_before_execution():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)
    grant = _issue(registry)

    def reserve_once() -> str:
        while True:
            try:
                reservation = registry.reserve_tool_step(
                    grant.capability,
                    runtime_instance_id="RUNTIME-MCP-001",
                    tool_name="case_status_read",
                )
                registry.complete_tool_step(reservation.session_id)
                return "accepted"
            except AgentMcpSessionBusy:
                continue
            except AgentMcpMaxStepsReached:
                return "max_steps_reached"

    with ThreadPoolExecutor(max_workers=11) as pool:
        results = list(pool.map(lambda _index: reserve_once(), range(11)))

    assert results.count("accepted") == 10
    assert results.count("max_steps_reached") == 1
    snapshot = registry.snapshot(grant.session_id)
    assert snapshot.steps_reserved == 10
    assert snapshot.state == AgentMcpSessionState.MAX_STEPS_REACHED


def test_tenth_successful_reservation_marks_session_max_steps_reached_immediately():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)
    grant = _issue(registry)

    for _index in range(10):
        reservation = registry.reserve_tool_step(
            grant.capability,
            runtime_instance_id="RUNTIME-MCP-001",
            tool_name="case_status_read",
        )
        registry.complete_tool_step(reservation.session_id)

    snapshot = registry.snapshot(grant.session_id)
    assert snapshot.steps_reserved == 10
    assert snapshot.state == AgentMcpSessionState.MAX_STEPS_REACHED


def test_backend_restart_invalidates_old_capability():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    old_registry = _registry(now)
    grant = _issue(old_registry)
    restarted_registry = _registry(now)

    with pytest.raises(AgentMcpCapabilityRejected):
        restarted_registry.authorize(
            grant.capability,
            runtime_instance_id="RUNTIME-MCP-001",
        )


def test_rotating_after_revoke_inherits_generation_and_step_budget():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)
    first = _issue(registry)
    for _index in range(4):
        reservation = registry.reserve_tool_step(
            first.capability,
            runtime_instance_id="RUNTIME-MCP-001",
            tool_name="case_status_read",
        )
        registry.complete_tool_step(reservation.session_id)
    registry.revoke(first.session_id)

    second = registry.issue(
        case_id=CASE_ID,
        run_id="RUN-MCP-001",
        runtime_instance_id="RUNTIME-MCP-002",
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=60,
    )

    binding = registry.authorize(
        second.capability,
        runtime_instance_id="RUNTIME-MCP-002",
    )
    assert binding.generation == 2
    assert binding.steps_reserved == 4


def test_direct_rotation_revokes_old_capability_and_preserves_same_run_budget():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)
    first = _issue(registry)
    for _index in range(3):
        reservation = registry.reserve_tool_step(
            first.capability,
            runtime_instance_id="RUNTIME-MCP-001",
            tool_name="case_status_read",
        )
        registry.complete_tool_step(reservation.session_id)

    second = registry.issue(
        case_id=CASE_ID,
        run_id="RUN-MCP-001",
        runtime_instance_id="RUNTIME-MCP-002",
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=60,
    )

    with pytest.raises(AgentMcpCapabilityRejected):
        registry.authorize(
            first.capability,
            runtime_instance_id="RUNTIME-MCP-001",
        )
    current = registry.authorize(
        second.capability,
        runtime_instance_id="RUNTIME-MCP-002",
    )
    assert current.generation == 2
    assert current.steps_reserved == 3


def test_same_case_different_run_rotates_owner_without_inheriting_other_run_budget():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)
    first = _issue(registry)
    for _index in range(2):
        reservation = registry.reserve_tool_step(
            first.capability,
            runtime_instance_id="RUNTIME-MCP-001",
            tool_name="case_status_read",
        )
        registry.complete_tool_step(reservation.session_id)

    second = registry.issue(
        case_id=CASE_ID,
        run_id="RUN-MCP-002",
        runtime_instance_id="RUNTIME-MCP-002",
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=60,
    )

    assert registry.snapshot(first.session_id).state == AgentMcpSessionState.REVOKED
    with pytest.raises(AgentMcpCapabilityRejected):
        registry.authorize(
            first.capability,
            runtime_instance_id="RUNTIME-MCP-001",
        )
    second_binding = registry.authorize(
        second.capability,
        runtime_instance_id="RUNTIME-MCP-002",
    )
    assert second_binding.run_id == "RUN-MCP-002"
    assert second_binding.generation == 1
    assert second_binding.steps_reserved == 0

    resumed_first = registry.issue(
        case_id=CASE_ID,
        run_id="RUN-MCP-001",
        runtime_instance_id="RUNTIME-MCP-003",
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=60,
    )
    assert registry.snapshot(second.session_id).state == AgentMcpSessionState.REVOKED
    resumed_binding = registry.authorize(
        resumed_first.capability,
        runtime_instance_id="RUNTIME-MCP-003",
    )
    assert resumed_binding.generation == 2
    assert resumed_binding.steps_reserved == 2


def test_concurrent_rotation_leaves_one_active_case_owner_with_monotonic_generation():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)

    def issue_once(index: int):
        return registry.issue(
            case_id=CASE_ID,
            run_id="RUN-MCP-CONCURRENT",
            runtime_instance_id=f"RUNTIME-MCP-{index:03d}",
            allowed_tools={"case_status_read", "windows_command_execute"},
            ttl_seconds=60,
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        grants = list(pool.map(issue_once, range(8)))

    snapshots = [registry.snapshot(grant.session_id) for grant in grants]
    active = [item for item in snapshots if item.state == AgentMcpSessionState.ACTIVE]
    assert len(active) == 1
    assert active[0].generation == 8
    assert sorted(item.generation for item in snapshots) == list(range(1, 9))


def test_case_rotation_is_rejected_until_in_flight_reservation_finishes():
    now = [datetime(2026, 7, 16, tzinfo=timezone.utc)]
    registry = _registry(now)
    first = _issue(registry)
    reservation = registry.reserve_tool_step(
        first.capability,
        runtime_instance_id="RUNTIME-MCP-001",
        tool_name="windows_command_execute",
    )

    with pytest.raises(AgentMcpSessionBusy):
        registry.reserve_tool_step(
            first.capability,
            runtime_instance_id="RUNTIME-MCP-001",
            tool_name="case_status_read",
        )
    assert registry.snapshot(first.session_id).steps_reserved == 1

    with pytest.raises(AgentMcpSessionBusy) as exc_info:
        registry.issue(
            case_id=CASE_ID,
            run_id="RUN-MCP-002",
            runtime_instance_id="RUNTIME-MCP-002",
            allowed_tools={"case_status_read", "windows_command_execute"},
            ttl_seconds=60,
        )

    assert exc_info.value.error_code == "session_busy"
    assert registry.snapshot(first.session_id).in_flight_steps == 1
    registry.revoke(first.session_id)
    with pytest.raises(AgentMcpSessionBusy):
        registry.issue(
            case_id=CASE_ID,
            run_id="RUN-MCP-002",
            runtime_instance_id="RUNTIME-MCP-002",
            allowed_tools={"case_status_read", "windows_command_execute"},
            ttl_seconds=60,
        )

    registry.complete_tool_step(reservation.session_id)
    second = registry.issue(
        case_id=CASE_ID,
        run_id="RUN-MCP-002",
        runtime_instance_id="RUNTIME-MCP-002",
        allowed_tools={"case_status_read", "windows_command_execute"},
        ttl_seconds=60,
    )
    assert registry.authorize(
        second.capability,
        runtime_instance_id="RUNTIME-MCP-002",
    ).in_flight_steps == 0
