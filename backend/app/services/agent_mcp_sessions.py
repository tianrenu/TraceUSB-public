from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from hashlib import sha256
import secrets
from threading import RLock
from typing import Callable, Iterable
from uuid import uuid4

from app.application.agent_runtime import TRACEUSB_DOMAIN_MCP_TOOL_ORDER
from app.services.cases import validate_case_id


MAX_DOMAIN_TOOL_STEPS = 10
MAX_SESSION_TTL_SECONDS = 3_600
AGENT_MCP_TOOL_NAMES = TRACEUSB_DOMAIN_MCP_TOOL_ORDER


class AgentMcpSessionState(StrEnum):
    ACTIVE = "active"
    REVOKED = "revoked"
    EXPIRED = "expired"
    MAX_STEPS_REACHED = "max_steps_reached"


class AgentMcpSessionError(RuntimeError):
    def __init__(self, error_code: str, message: str):
        super().__init__(message)
        self.error_code = error_code


class AgentMcpCapabilityRejected(AgentMcpSessionError):
    def __init__(self):
        super().__init__("invalid_capability", "MCP capability is invalid or unavailable.")


class AgentMcpToolForbidden(AgentMcpSessionError):
    def __init__(self):
        super().__init__("tool_not_allowed", "MCP tool is not allowed for this session.")


class AgentMcpMaxStepsReached(AgentMcpSessionError):
    def __init__(self):
        super().__init__("max_steps_reached", "Run reached the 10-step domain tool limit.")


class AgentMcpSessionBusy(AgentMcpSessionError):
    def __init__(self):
        super().__init__(
            "session_busy",
            "Case has an in-flight domain Tool step; runtime rotation is unavailable.",
        )


@dataclass(frozen=True, slots=True)
class AgentMcpSessionGrant:
    capability: str = field(repr=False)
    session_id: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class AgentMcpSessionBinding:
    session_id: str
    capability_sha256: str
    case_id: str
    run_id: str
    runtime_instance_id: str
    allowed_tools: frozenset[str]
    issued_at: datetime
    expires_at: datetime
    generation: int
    steps_reserved: int
    in_flight_steps: int
    state: AgentMcpSessionState


class AgentMcpSessionRegistry:
    """进程内、短生命周期的 MCP capability registry。

    Raw capability 只在 ``issue`` 的 grant 中返回一次；registry 仅保存 SHA-256。
    因为没有持久化入口，backend restart 会自然使所有旧 capability 失效。
    """

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        max_steps: int = MAX_DOMAIN_TOOL_STEPS,
    ):
        if type(max_steps) is not int or max_steps != MAX_DOMAIN_TOOL_STEPS:
            raise ValueError("Agent MCP max_steps must be the strict integer literal 10.")
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._max_steps = max_steps
        self._lock = RLock()
        self._by_digest: dict[str, AgentMcpSessionBinding] = {}
        self._session_to_digest: dict[str, str] = {}
        self._active_by_run: dict[tuple[str, str], str] = {}
        self._active_by_case: dict[str, str] = {}
        self._in_flight_by_case: dict[str, int] = {}
        self._latest_by_run: dict[tuple[str, str], str] = {}

    def issue(
        self,
        *,
        case_id: str,
        run_id: str,
        runtime_instance_id: str,
        allowed_tools: Iterable[str],
        ttl_seconds: int,
    ) -> AgentMcpSessionGrant:
        validate_case_id(case_id)
        _validate_identifier("run_id", run_id)
        _validate_identifier("runtime_instance_id", runtime_instance_id)
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= MAX_SESSION_TTL_SECONDS:
            raise ValueError("ttl_seconds must be a strict integer from 1 to 3600.")
        tools = _validate_allowed_tools(allowed_tools)
        issued_at = _aware_now(self._clock)
        expires_at = issued_at + timedelta(seconds=ttl_seconds)
        capability = secrets.token_urlsafe(32)
        digest = _capability_digest(capability)
        session_id = f"MCPSESSION-{uuid4().hex}"
        run_key = (case_id, run_id)

        with self._lock:
            if self._in_flight_by_case.get(case_id, 0) > 0:
                raise AgentMcpSessionBusy()
            generation = 1
            steps_reserved = 0
            previous_session_id = self._latest_by_run.get(run_key)
            if previous_session_id:
                previous_digest = self._session_to_digest.get(previous_session_id)
                previous = self._by_digest.get(previous_digest or "")
                if previous is not None:
                    generation = previous.generation + 1
                    steps_reserved = previous.steps_reserved
            active_session_id = self._active_by_case.get(case_id)
            if active_session_id:
                active_digest = self._session_to_digest.get(active_session_id)
                active = self._by_digest.get(active_digest or "")
                if active is not None:
                    self._by_digest[active.capability_sha256] = replace(
                        active,
                        state=AgentMcpSessionState.REVOKED,
                    )
                    self._remove_active_if_current(active)
            state = (
                AgentMcpSessionState.MAX_STEPS_REACHED
                if steps_reserved >= self._max_steps
                else AgentMcpSessionState.ACTIVE
            )
            binding = AgentMcpSessionBinding(
                session_id=session_id,
                capability_sha256=digest,
                case_id=case_id,
                run_id=run_id,
                runtime_instance_id=runtime_instance_id,
                allowed_tools=tools,
                issued_at=issued_at,
                expires_at=expires_at,
                generation=generation,
                steps_reserved=steps_reserved,
                in_flight_steps=0,
                state=state,
            )
            self._by_digest[digest] = binding
            self._session_to_digest[session_id] = digest
            self._active_by_run[run_key] = session_id
            self._active_by_case[case_id] = session_id
            self._latest_by_run[run_key] = session_id

        return AgentMcpSessionGrant(
            capability=capability,
            session_id=session_id,
            expires_at=expires_at,
        )

    def authorize(
        self,
        capability: str,
        *,
        runtime_instance_id: str,
        tool_name: str | None = None,
    ) -> AgentMcpSessionBinding:
        with self._lock:
            return self._authorize_locked(
                capability,
                runtime_instance_id=runtime_instance_id,
                tool_name=tool_name,
            )

    def reserve_tool_step(
        self,
        capability: str,
        *,
        runtime_instance_id: str,
        tool_name: str,
    ) -> AgentMcpSessionBinding:
        with self._lock:
            binding = self._authorize_locked(
                capability,
                runtime_instance_id=runtime_instance_id,
                tool_name=tool_name,
            )
            if self._in_flight_by_case.get(binding.case_id, 0) > 0:
                raise AgentMcpSessionBusy()
            if binding.state == AgentMcpSessionState.MAX_STEPS_REACHED:
                raise AgentMcpMaxStepsReached()
            if binding.steps_reserved >= self._max_steps:
                exhausted = replace(binding, state=AgentMcpSessionState.MAX_STEPS_REACHED)
                self._by_digest[binding.capability_sha256] = exhausted
                raise AgentMcpMaxStepsReached()
            reserved_steps = binding.steps_reserved + 1
            reserved = replace(
                binding,
                steps_reserved=reserved_steps,
                in_flight_steps=binding.in_flight_steps + 1,
                state=(
                    AgentMcpSessionState.MAX_STEPS_REACHED
                    if reserved_steps >= self._max_steps
                    else AgentMcpSessionState.ACTIVE
                ),
            )
            self._by_digest[binding.capability_sha256] = reserved
            self._in_flight_by_case[binding.case_id] = (
                self._in_flight_by_case.get(binding.case_id, 0) + 1
            )
            return reserved

    def complete_tool_step(self, session_id: str) -> AgentMcpSessionBinding:
        """释放已 reservation 的 handler execution slot；不回退 step budget。"""

        with self._lock:
            digest = self._session_to_digest.get(session_id)
            binding = self._by_digest.get(digest or "")
            if binding is None or binding.in_flight_steps <= 0:
                raise RuntimeError("Agent MCP Tool step completion has no reservation.")
            completed = replace(
                binding,
                in_flight_steps=binding.in_flight_steps - 1,
            )
            self._by_digest[binding.capability_sha256] = completed
            case_in_flight = self._in_flight_by_case.get(binding.case_id, 0)
            if case_in_flight <= 1:
                self._in_flight_by_case.pop(binding.case_id, None)
            else:
                self._in_flight_by_case[binding.case_id] = case_in_flight - 1
            return completed

    def revoke(self, session_id: str) -> None:
        with self._lock:
            digest = self._session_to_digest.get(session_id)
            binding = self._by_digest.get(digest or "")
            if binding is None:
                return
            self._by_digest[binding.capability_sha256] = replace(
                binding,
                state=AgentMcpSessionState.REVOKED,
            )
            self._remove_active_if_current(binding)

    def revoke_runtime(self, runtime_instance_id: str) -> int:
        revoked = 0
        with self._lock:
            for digest, binding in tuple(self._by_digest.items()):
                if (
                    binding.runtime_instance_id == runtime_instance_id
                    and binding.state != AgentMcpSessionState.REVOKED
                ):
                    self._by_digest[digest] = replace(
                        binding,
                        state=AgentMcpSessionState.REVOKED,
                    )
                    self._remove_active_if_current(binding)
                    revoked += 1
        return revoked

    def snapshot(self, session_id: str) -> AgentMcpSessionBinding:
        with self._lock:
            digest = self._session_to_digest.get(session_id)
            binding = self._by_digest.get(digest or "")
            if binding is None:
                raise KeyError("Unknown Agent MCP session.")
            return self._expire_if_needed_locked(binding)

    def _authorize_locked(
        self,
        capability: str,
        *,
        runtime_instance_id: str,
        tool_name: str | None,
    ) -> AgentMcpSessionBinding:
        if not isinstance(capability, str) or not capability:
            raise AgentMcpCapabilityRejected()
        binding = self._by_digest.get(_capability_digest(capability))
        if binding is None:
            raise AgentMcpCapabilityRejected()
        binding = self._expire_if_needed_locked(binding)
        if binding.state in {AgentMcpSessionState.REVOKED, AgentMcpSessionState.EXPIRED}:
            raise AgentMcpCapabilityRejected()
        if binding.runtime_instance_id != runtime_instance_id:
            raise AgentMcpCapabilityRejected()
        if tool_name is not None and tool_name not in binding.allowed_tools:
            raise AgentMcpToolForbidden()
        return binding

    def _expire_if_needed_locked(
        self,
        binding: AgentMcpSessionBinding,
    ) -> AgentMcpSessionBinding:
        if (
            binding.state
            in {AgentMcpSessionState.ACTIVE, AgentMcpSessionState.MAX_STEPS_REACHED}
            and _aware_now(self._clock) >= binding.expires_at
        ):
            binding = replace(binding, state=AgentMcpSessionState.EXPIRED)
            self._by_digest[binding.capability_sha256] = binding
            self._remove_active_if_current(binding)
        return binding

    def _remove_active_if_current(self, binding: AgentMcpSessionBinding) -> None:
        run_key = (binding.case_id, binding.run_id)
        if self._active_by_run.get(run_key) == binding.session_id:
            self._active_by_run.pop(run_key, None)
        if self._active_by_case.get(binding.case_id) == binding.session_id:
            self._active_by_case.pop(binding.case_id, None)


def _capability_digest(capability: str) -> str:
    return sha256(capability.encode("utf-8", errors="strict")).hexdigest()


def _aware_now(clock: Callable[[], datetime]) -> datetime:
    value = clock()
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Agent MCP clock must return a timezone-aware datetime.")
    return value


def _validate_identifier(name: str, value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 256:
        raise ValueError(f"{name} must be a bounded non-empty string.")
    return value


def _validate_allowed_tools(values: Iterable[str]) -> frozenset[str]:
    if isinstance(values, (str, bytes)):
        raise ValueError("allowed_tools must be an iterable of tool names.")
    tools = frozenset(values)
    if not tools or len(tools) > len(AGENT_MCP_TOOL_NAMES):
        raise ValueError(
            "allowed_tools must contain 1 to "
            f"{len(AGENT_MCP_TOOL_NAMES)} tool names."
        )
    for tool_name in tools:
        _validate_identifier("tool_name", tool_name)
    unsupported = tools.difference(AGENT_MCP_TOOL_NAMES)
    if unsupported:
        raise ValueError("allowed_tools contains a Tool outside the Agent MCP boundary.")
    return tools


__all__ = [
    "AGENT_MCP_TOOL_NAMES",
    "AgentMcpCapabilityRejected",
    "AgentMcpMaxStepsReached",
    "AgentMcpSessionBinding",
    "AgentMcpSessionError",
    "AgentMcpSessionGrant",
    "AgentMcpSessionRegistry",
    "AgentMcpSessionBusy",
    "AgentMcpSessionState",
    "AgentMcpToolForbidden",
    "MAX_DOMAIN_TOOL_STEPS",
]
