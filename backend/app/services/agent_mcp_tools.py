from __future__ import annotations

import json
import math
from pathlib import Path
from threading import Event, RLock, Thread
from typing import Annotated, Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.application.agent_runtime import contains_runtime_secret_value
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    ArtifactRef,
    EvidenceGateStatus,
    RuntimeCallDecision,
    SideEffects,
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
)
from app.services.agent_mcp_sessions import (
    AGENT_MCP_TOOL_NAMES,
    AgentMcpMaxStepsReached,
    AgentMcpSessionBinding,
    AgentMcpSessionBusy,
    AgentMcpSessionError,
    AgentMcpSessionRegistry,
    AgentMcpToolForbidden,
)
from app.services.investigation_tools import (
    DURABLE_TOOL_VERSION,
    InvestigationToolRegistry,
)
from app.services.investigation_store import RunStoreError
from app.services.investigation_claims import CLAIM_TOOL_NAME, claim_gate_status
from app.services.runtime_event_projector import (
    RuntimeCorrelationInvalid,
    RuntimeEventProjector,
)
from app.services.runtime_event_stream_diagnostics import (
    RuntimeEventStreamDiagnosticsPort,
    safe_runtime_diagnostics_call,
)
from app.services.runtime_confirmations import CONFIRMATION_REQUEST_TOOL


TOOL_OUTCOME_SCHEMA_VERSION = "traceusb.tool_outcome.v1"
MAX_OUTCOME_ITEMS = 100
MAX_OUTCOME_TEXT_CHARS = 4_000
MAX_OUTCOME_ERROR_CHARS = 2_000
MAX_OUTCOME_NESTING_DEPTH = 8
RUNTIME_OWNER_HEARTBEAT_SECONDS = 60.0


def _single_runtime_authority_home(*runtimes: RuntimePaths) -> Path:
    try:
        homes = [Path(runtime.traceusb_home).resolve(strict=False) for runtime in runtimes]
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        raise ValueError("Agent MCP authority requires a canonical TRACEUSB_HOME.") from exc
    if not homes or any(home != homes[0] for home in homes[1:]):
        raise ValueError(
            "Agent MCP authorities must share one canonical TRACEUSB_HOME."
        )
    return homes[0]


BoundedOutcomeRef = Annotated[str, Field(min_length=1, max_length=256)]


class TraceUSBToolOutcomeV1(BaseModel):
    """MCP ``structuredContent`` 的唯一稳定输出契约。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["traceusb.tool_outcome.v1"]
    tool_name: str = Field(min_length=1, max_length=256)
    status: ToolCallStatus
    summary: str = Field(max_length=MAX_OUTCOME_TEXT_CHARS)
    details: dict[str, Any] = Field(max_length=MAX_OUTCOME_ITEMS)
    evidence_ids: list[BoundedOutcomeRef] = Field(max_length=MAX_OUTCOME_ITEMS)
    artifact_refs: list[ArtifactRef] = Field(max_length=MAX_OUTCOME_ITEMS)
    audit_ids: list[BoundedOutcomeRef] = Field(max_length=MAX_OUTCOME_ITEMS)
    side_effects: SideEffects
    error_code: str = Field(max_length=256)
    error_detail: str = Field(max_length=MAX_OUTCOME_ERROR_CHARS)
    retryable: bool = Field(strict=True)

    _bounded_details = field_validator("details", mode="before")(
        lambda value: _validate_bounded_details(value, depth=0)
    )


class AgentMcpToolBridge:
    """把 MCP transport call 收敛到 TraceUSB typed Tool Registry。"""

    def __init__(
        self,
        runtime: RuntimePaths,
        sessions: AgentMcpSessionRegistry,
        *,
        tool_registry: InvestigationToolRegistry | None = None,
        runtime_projector: RuntimeEventProjector | None = None,
        runtime_event_diagnostics: RuntimeEventStreamDiagnosticsPort | None = None,
        heartbeat_interval_seconds: float = RUNTIME_OWNER_HEARTBEAT_SECONDS,
    ):
        if (
            isinstance(heartbeat_interval_seconds, bool)
            or not isinstance(heartbeat_interval_seconds, (int, float))
            or not math.isfinite(float(heartbeat_interval_seconds))
            or heartbeat_interval_seconds <= 0
        ):
            raise ValueError("heartbeat_interval_seconds must be a positive finite number.")
        tools = tool_registry or InvestigationToolRegistry(runtime)
        authority_home = _single_runtime_authority_home(runtime, tools.runtime)
        if runtime_projector is not None:
            if runtime_projector.tools is not tools:
                raise ValueError(
                    "Agent MCP Bridge and Runtime projector must share one Tool Registry."
                )
            projector_home = runtime_projector.authority_home
            if projector_home != authority_home:
                raise ValueError(
                    "Agent MCP authorities must share one canonical TRACEUSB_HOME."
                )
        self._runtime = runtime
        self._sessions = sessions
        self._tools = tools
        self._runtime_projector = runtime_projector
        self._runtime_event_diagnostics = runtime_event_diagnostics
        self._authority_home = authority_home
        self._heartbeat_interval_seconds = float(heartbeat_interval_seconds)
        self._secret_values_lock = RLock()
        self._secret_values: tuple[str, ...] = ()
        self._active_cancellations_lock = RLock()
        self._active_cancellations: set[Event] = set()
        self._remember_secret_values(())

    @property
    def sessions(self) -> AgentMcpSessionRegistry:
        return self._sessions

    def authorize_session(
        self,
        capability: str,
        *,
        runtime_instance_id: str,
    ) -> AgentMcpSessionBinding:
        return self._sessions.authorize(
            capability,
            runtime_instance_id=runtime_instance_id,
        )

    def cancel_active_tools(self) -> int:
        with self._active_cancellations_lock:
            active = tuple(self._active_cancellations)
        for cancellation in active:
            cancellation.set()
        return len(active)

    def list_tools(
        self,
        capability: str,
        *,
        runtime_instance_id: str,
    ) -> list[dict[str, Any]]:
        self._assert_runtime_authority()
        binding = self.authorize_session(
            capability,
            runtime_instance_id=runtime_instance_id,
        )
        self._remember_secret_values((capability,))
        manifests = {
            item.name: item
            for item in self._tools.manifest()
            if item.name in AGENT_MCP_TOOL_NAMES
        }
        result: list[dict[str, Any]] = []
        for tool_name in AGENT_MCP_TOOL_NAMES:
            if not self._tool_available(binding, tool_name):
                continue
            manifest = manifests.get(tool_name)
            if manifest is None:
                continue
            is_read = manifest.category == ToolCategory.READ
            result.append(
                {
                    "name": manifest.name,
                    "description": manifest.description,
                    "inputSchema": manifest.input_schema,
                    "outputSchema": TraceUSBToolOutcomeV1.model_json_schema(),
                    "annotations": {
                        "readOnlyHint": is_read,
                        "destructiveHint": not is_read,
                        "idempotentHint": is_read,
                        "openWorldHint": manifest.category == ToolCategory.COMMAND,
                    },
                }
            )
        return result

    def call_tool(
        self,
        capability: str,
        *,
        runtime_instance_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        runtime_metadata: dict[str, Any] | None = None,
    ) -> ToolOutcome:
        self._assert_runtime_authority()
        binding = self.authorize_session(
            capability,
            runtime_instance_id=runtime_instance_id,
        )
        self._remember_secret_values((capability,))
        if not self._tool_available(binding, tool_name):
            raise AgentMcpToolForbidden()
        if tool_name in {
            "nat_trace_analyze",
            "triage_correlation_analyze",
            "pcap_analyze",
            "pcap_protocol_analyze",
            "web_log_analyze",
            "linux_triage_analyze",
            "persistence_analyze",
            "windows_evtx_parse",
            "windows_event_analyze",
            "file_sample_analyze",
            "safe_archive_inventory",
            "dns_log_analyze",
            "windows_host_collect",
            "windows_persistence_collect",
            "windows_authenticode_analyze",
            "image_ocr_analyze",
            "registry_hive_analyze",
            "yara_x_scan",
        }:
            self._reject_protected_command_input(
                tool_name,
                arguments,
                secret_values=self._secret_values_snapshot(),
            )
        if self._runtime_projector is not None:
            outcome = self._call_durable_runtime_tool(
                binding=binding,
                capability=capability,
                runtime_instance_id=runtime_instance_id,
                tool_name=tool_name,
                arguments=arguments,
                runtime_metadata=runtime_metadata,
            )
            if _requires_session_barrier(tool_name, outcome):
                self._sessions.revoke(binding.session_id)
            return outcome
        typed_arguments = self._tools.validate(
            tool_name,
            DURABLE_TOOL_VERSION,
            arguments,
        )
        if (
            tool_name == "windows_command_execute"
            and contains_runtime_secret_value(
                typed_arguments.command_text,
                secret_values=self._secret_values_snapshot(),
            )
        ):
            raise AgentMcpSessionError(
                "runtime_secret_input",
                "TraceUSB Command input contains a protected system secret.",
            )
        reserved = self._sessions.reserve_tool_step(
            capability,
            runtime_instance_id=runtime_instance_id,
            tool_name=tool_name,
        )
        if reserved.case_id != binding.case_id or reserved.run_id != binding.run_id:
            raise RuntimeError("Agent MCP session binding changed during Tool reservation.")
        tool_cancellation = (
            Event()
            if tool_name
            in {
                "windows_command_execute",
                "pcap_protocol_analyze",
                "windows_host_collect",
                "windows_persistence_collect",
                "windows_authenticode_analyze",
                "image_ocr_analyze",
                "registry_hive_analyze",
                "yara_x_scan",
            }
            else None
        )
        if tool_cancellation is not None:
            with self._active_cancellations_lock:
                self._active_cancellations.add(tool_cancellation)
        try:
            return self._tools.execute(
                tool_name,
                DURABLE_TOOL_VERSION,
                reserved.case_id,
                typed_arguments,
                runtime_secret_values=self._secret_values_snapshot(),
                tool_cancellation=tool_cancellation,
            )
        finally:
            self._sessions.complete_tool_step(reserved.session_id)
            if tool_cancellation is not None:
                with self._active_cancellations_lock:
                    self._active_cancellations.discard(tool_cancellation)

    def _call_durable_runtime_tool(
        self,
        *,
        binding: AgentMcpSessionBinding,
        capability: str,
        runtime_instance_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        runtime_metadata: dict[str, Any] | None,
    ) -> ToolOutcome:
        projector = self._runtime_projector
        assert projector is not None
        if projector.case_id != binding.case_id or projector.run_id != binding.run_id:
            raise RuntimeError("Runtime projector does not match the MCP Case/Run binding.")
        bridge_secret_values = self._secret_values_snapshot()
        self._reject_protected_command_input(
            tool_name,
            arguments,
            secret_values=bridge_secret_values,
        )
        projector.remember_secret_values(bridge_secret_values)
        try:
            claim = projector.ensure_mcp_request(
                {
                    "name": tool_name,
                    "arguments": arguments,
                    "_meta": runtime_metadata,
                }
            )
        except RuntimeCorrelationInvalid as exc:
            raise AgentMcpSessionError(
                "runtime_correlation_invalid",
                "TraceUSB runtime ToolCall correlation is invalid.",
            ) from exc
        except RunStoreError as exc:
            raise AgentMcpSessionError(
                "runtime_projection_conflict",
                "TraceUSB durable runtime projection rejected this ToolCall.",
            ) from exc

        safe_runtime_diagnostics_call(
            self._runtime_event_diagnostics,
            "record_mcp_stage",
            "request_accepted",
        )

        if claim.decision is RuntimeCallDecision.REPLAY_COMPLETED:
            safe_runtime_diagnostics_call(
                self._runtime_event_diagnostics,
                "record_mcp_stage",
                "replay_completed",
            )
            return _required_claim_outcome(claim.outcome)
        if claim.decision is RuntimeCallDecision.MAX_STEPS_REACHED:
            raise AgentMcpMaxStepsReached()
        if claim.decision is RuntimeCallDecision.BUSY:
            raise AgentMcpSessionBusy()
        if claim.decision is RuntimeCallDecision.UNRESOLVED:
            requested_runtime_call_id = (
                runtime_metadata.get("traceusb/runtimeCallId")
                if type(runtime_metadata) is dict
                else None
            )
            if (
                claim.runtime_call_id == requested_runtime_call_id
                and tool_name == "windows_command_execute"
            ):
                reconciled = projector.reconcile_runtime_command(claim.tool_call_id)
                if reconciled.decision is RuntimeCallDecision.REPLAY_COMPLETED:
                    safe_runtime_diagnostics_call(
                        self._runtime_event_diagnostics,
                        "record_mcp_stage",
                        "replay_completed",
                    )
                    return _required_claim_outcome(reconciled.outcome)
            unresolved = _required_claim_outcome(claim.outcome)
            safe_runtime_diagnostics_call(
                self._runtime_event_diagnostics,
                "record_mcp_stage",
                "outcome_unknown",
            )
            self._sessions.revoke(binding.session_id)
            return unresolved
        if claim.decision is not RuntimeCallDecision.EXECUTE:
            raise RuntimeError("Unsupported durable runtime ToolCall decision.")

        projector_secret_values = projector.secret_values
        self._remember_secret_values(projector_secret_values)
        execution_secret_values = self._secret_values_snapshot()
        reserved = self._sessions.reserve_tool_step(
            capability,
            runtime_instance_id=runtime_instance_id,
            tool_name=tool_name,
        )
        if reserved.case_id != binding.case_id or reserved.run_id != binding.run_id:
            self._sessions.complete_tool_step(reserved.session_id)
            raise RuntimeError("Agent MCP session binding changed during Tool reservation.")
        tool_cancellation = (
            Event()
            if tool_name
            in {
                "windows_command_execute",
                "pcap_protocol_analyze",
                "windows_host_collect",
                "windows_persistence_collect",
                "windows_authenticode_analyze",
                "image_ocr_analyze",
                "registry_hive_analyze",
                "yara_x_scan",
            }
            else None
        )
        if tool_cancellation is not None:
            with self._active_cancellations_lock:
                self._active_cancellations.add(tool_cancellation)
        try:
            running = projector.mark_runtime_call_running(claim.tool_call_id)
            if running.decision is RuntimeCallDecision.REPLAY_COMPLETED:
                safe_runtime_diagnostics_call(
                    self._runtime_event_diagnostics,
                    "record_mcp_stage",
                    "replay_completed",
                )
                return _required_claim_outcome(running.outcome)
            if running.decision is RuntimeCallDecision.BUSY:
                raise AgentMcpSessionBusy()
            if running.decision is RuntimeCallDecision.UNRESOLVED:
                safe_runtime_diagnostics_call(
                    self._runtime_event_diagnostics,
                    "record_mcp_stage",
                    "outcome_unknown",
                )
                return _required_claim_outcome(running.outcome)
            if running.decision is not RuntimeCallDecision.EXECUTE:
                raise RuntimeError("Durable ToolCall did not enter the running state.")
            safe_runtime_diagnostics_call(
                self._runtime_event_diagnostics,
                "record_mcp_stage",
                "running",
            )
            try:
                typed_arguments = self._tools.validate(
                    tool_name,
                    DURABLE_TOOL_VERSION,
                    arguments,
                )
                outcome = self._execute_with_owner_heartbeat(
                    lambda: self._tools.execute(
                        tool_name,
                        DURABLE_TOOL_VERSION,
                        binding.case_id,
                        typed_arguments,
                        runtime_tool_call_id=claim.tool_call_id,
                        runtime_run_id=binding.run_id,
                        runtime_secret_values=execution_secret_values,
                        tool_cancellation=tool_cancellation,
                    ),
                    possible_side_effects=self.possible_side_effects(tool_name),
                )
                durable = projector.complete_runtime_call(
                    claim.tool_call_id,
                    outcome,
                    evidence_gate_status=(
                        claim_gate_status(outcome)
                        if tool_name == CLAIM_TOOL_NAME
                        else EvidenceGateStatus.NOT_APPLICABLE
                    ),
                )
                safe_runtime_diagnostics_call(
                    self._runtime_event_diagnostics,
                    "record_mcp_stage",
                    "completed",
                )
            except Exception:
                try:
                    durable = projector.settle_runtime_call_after_failure(
                        claim.tool_call_id,
                        side_effects=self.possible_side_effects(tool_name),
                    )
                except Exception:
                    self._sessions.revoke(reserved.session_id)
                    raise
            if durable.status is ToolCallStatus.OUTCOME_UNKNOWN:
                safe_runtime_diagnostics_call(
                    self._runtime_event_diagnostics,
                    "record_mcp_stage",
                    "outcome_unknown",
                )
                self._sessions.revoke(reserved.session_id)
            safe_runtime_diagnostics_call(
                self._runtime_event_diagnostics,
                "record_mcp_stage",
                "settled",
            )
            return durable
        finally:
            # The durable RUNNING/OUTCOME_UNKNOWN state is the cross-process
            # side-effect gate.  The registry reservation is only a current-
            # process concurrency slot and must never survive handler return,
            # including when both completion and settlement persistence fail.
            self._sessions.complete_tool_step(reserved.session_id)
            if tool_cancellation is not None:
                with self._active_cancellations_lock:
                    self._active_cancellations.discard(tool_cancellation)

    def _execute_with_owner_heartbeat(
        self,
        execute: Callable[[], ToolOutcome],
        *,
        possible_side_effects: SideEffects,
    ) -> ToolOutcome:
        projector = self._runtime_projector
        assert projector is not None
        stopped = Event()
        heartbeat_errors: list[Exception] = []
        projector.renew_runtime_owner()

        def heartbeat() -> None:
            while not stopped.wait(self._heartbeat_interval_seconds):
                try:
                    projector.renew_runtime_owner()
                except Exception as exc:  # noqa: BLE001 - lease loss is fail closed
                    heartbeat_errors.append(exc)
                    return

        heartbeat_thread = Thread(
            target=heartbeat,
            name="traceusb-runtime-owner-heartbeat",
            daemon=True,
        )
        heartbeat_thread.start()
        try:
            try:
                outcome = execute()
            except Exception:  # noqa: BLE001 - side effects may already have happened
                outcome = ToolOutcome(
                    status=ToolCallStatus.OUTCOME_UNKNOWN,
                    summary=(
                        "Tool execution outcome is unknown; do not retry automatically."
                    ),
                    error_code="tool_outcome_unknown",
                    side_effects=possible_side_effects,
                )
        finally:
            stopped.set()
            heartbeat_thread.join(timeout=5)
        if heartbeat_thread.is_alive() or heartbeat_errors:
            raise RuntimeError("Runtime owner heartbeat failed during Tool execution.")
        return outcome

    def possible_side_effects(self, tool_name: str) -> SideEffects:
        """返回执行异常时不能排除的领域副作用。"""

        if tool_name not in AGENT_MCP_TOOL_NAMES:
            return SideEffects()
        for manifest in self._tools.manifest():
            if manifest.name == tool_name:
                return manifest.side_effects
        return SideEffects()

    def _tool_available(
        self,
        binding: AgentMcpSessionBinding,
        tool_name: str,
    ) -> bool:
        if tool_name not in AGENT_MCP_TOOL_NAMES or tool_name not in binding.allowed_tools:
            return False
        return not (
            tool_name == CLAIM_TOOL_NAME and self._runtime_projector is None
        )

    def _assert_runtime_authority(self) -> None:
        current_home = _single_runtime_authority_home(
            self._runtime,
            self._tools.runtime,
        )
        projector = self._runtime_projector
        if (
            current_home != self._authority_home
            or (
                projector is not None
                and (
                    projector.tools is not self._tools
                    or projector.authority_home != current_home
                )
            )
        ):
            raise RuntimeError(
                "Agent MCP authority changed after Bridge construction."
            )

    def _remember_secret_values(self, secret_values: tuple[str, ...]) -> None:
        configured_secrets = get_minimax_api_key_values(self._runtime.config_dir)
        with self._secret_values_lock:
            self._secret_values = tuple(
                dict.fromkeys(
                    value
                    for value in (
                        *self._secret_values,
                        *configured_secrets,
                        *secret_values,
                    )
                    if type(value) is str and value
                )
            )

    def _secret_values_snapshot(self) -> tuple[str, ...]:
        with self._secret_values_lock:
            return self._secret_values

    @staticmethod
    def _reject_protected_command_input(
        tool_name: str,
        arguments: dict[str, Any],
        *,
        secret_values: tuple[str, ...],
    ) -> None:
        protected_input = (
            arguments.get("command_text")
            if tool_name == "windows_command_execute"
            else (
                json.dumps(arguments, ensure_ascii=False, sort_keys=True)
                if tool_name in {
                    "ioc_candidate_promote",
                    "evidence_excerpt_share",
                    "nat_trace_analyze",
                    "triage_correlation_analyze",
                    "pcap_analyze",
                    "pcap_protocol_analyze",
                    "web_log_analyze",
                    "linux_triage_analyze",
                    "persistence_analyze",
                    "windows_evtx_parse",
                    "windows_event_analyze",
                    "file_sample_analyze",
                    "safe_archive_inventory",
                    "dns_log_analyze",
                    "windows_host_collect",
                    "windows_persistence_collect",
                    "windows_authenticode_analyze",
                    "image_ocr_analyze",
                    "registry_hive_analyze",
                    "yara_x_scan",
                }
                else None
            )
        )
        if type(protected_input) is str and contains_runtime_secret_value(
            protected_input,
            secret_values=secret_values,
        ):
            raise AgentMcpSessionError(
                "runtime_correlation_invalid",
                "TraceUSB runtime ToolCall correlation is invalid.",
            )

    @staticmethod
    def structured_outcome(tool_name: str, outcome: ToolOutcome) -> dict[str, Any]:
        structured = TraceUSBToolOutcomeV1(
            schema_version=TOOL_OUTCOME_SCHEMA_VERSION,
            tool_name=tool_name,
            status=outcome.status,
            summary=outcome.summary,
            details=outcome.details,
            evidence_ids=list(outcome.evidence_refs),
            artifact_refs=list(outcome.artifact_refs),
            audit_ids=list(outcome.audit_refs),
            side_effects=outcome.side_effects,
            error_code=outcome.error_code,
            error_detail=outcome.error_detail,
            retryable=False,
        )
        return structured.model_dump(mode="json")


def _requires_session_barrier(
    tool_name: str,
    outcome: ToolOutcome,
) -> bool:
    approval = outcome.details.get("approval")
    if (
        tool_name == "windows_command_execute"
        and outcome.status is ToolCallStatus.COMPLETED
        and outcome.details.get("content_type")
        == "policy_action_approval_request"
        and outcome.details.get("executes_command") is False
        and isinstance(approval, dict)
        and approval.get("status") == "pending"
        and approval.get("approval_id")
    ):
        return True
    confirmation = outcome.details.get("confirmation")
    return bool(
        tool_name == CONFIRMATION_REQUEST_TOOL
        and outcome.status is ToolCallStatus.COMPLETED
        and outcome.details.get("content_type")
        == "operator_confirmation_request"
        and isinstance(confirmation, dict)
        and confirmation.get("status") == "pending"
        and confirmation.get("confirmation_id")
    )


def _required_claim_outcome(outcome: ToolOutcome | None) -> ToolOutcome:
    if outcome is None:
        raise RuntimeError("Durable runtime decision has no persisted ToolOutcome.")
    return outcome


def _validate_bounded_details(value: Any, *, depth: int) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Tool outcome details must be a JSON object.")
    _validate_bounded_detail_value(value, depth=depth)
    return value


def _validate_bounded_detail_value(value: Any, *, depth: int) -> None:
    if depth > MAX_OUTCOME_NESTING_DEPTH:
        raise ValueError("Tool outcome details exceed the nesting limit.")
    if value is None or type(value) in (bool, int):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("Tool outcome details require finite numbers.")
        return
    if isinstance(value, str):
        if len(value) > MAX_OUTCOME_TEXT_CHARS:
            raise ValueError("Tool outcome detail text exceeds the length limit.")
        return
    if isinstance(value, list):
        if len(value) > MAX_OUTCOME_ITEMS:
            raise ValueError("Tool outcome detail list exceeds the item limit.")
        for item in value:
            _validate_bounded_detail_value(item, depth=depth + 1)
        return
    if isinstance(value, dict):
        if len(value) > MAX_OUTCOME_ITEMS:
            raise ValueError("Tool outcome detail object exceeds the item limit.")
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 256:
                raise ValueError("Tool outcome detail keys must be bounded strings.")
            _validate_bounded_detail_value(item, depth=depth + 1)
        return
    raise ValueError("Tool outcome details must contain JSON-compatible values.")


__all__ = [
    "AGENT_MCP_TOOL_NAMES",
    "AgentMcpToolBridge",
    "TOOL_OUTCOME_SCHEMA_VERSION",
    "TraceUSBToolOutcomeV1",
]
