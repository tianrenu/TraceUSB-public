from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Any

from app.application.agent_runtime import (
    AgentMessageCompleted,
    McpToolCallCompleted,
    McpToolCallStarted,
    ProcessExited,
    ProtocolError,
    RuntimeEvent,
    TurnCompleted,
    TurnStarted,
    contains_runtime_secret_value,
    redact_runtime_secrets,
)
from app.application.ports import RuntimeProjectionStorePort, ToolRegistryPort
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    EvidenceGateStatus,
    InvestigationRun,
    InvestigationRunAggregate,
    MAX_ERROR_CHARS,
    RunStatus,
    RuntimeCallClaim,
    RuntimeCallDecision,
    RuntimeToolCallCorrelation,
    SideEffects,
    StepStatus,
    ToolCallStatus,
    ToolOutcome,
)
from app.services.audit import mirror_existing_audit_event
from app.services.cases import safe_case_dir, safe_case_managed_path
from app.services.runtime_failure_taxonomy import (
    safe_runtime_failure_detail,
    safe_runtime_interruption_detail,
)


TRACEUSB_MCP_SERVER_NAME = "traceusb"
TRACEUSB_RUNTIME_CALL_ID_META_KEY = "traceusb/runtimeCallId"
CODEX_TURN_METADATA_META_KEY = "x-codex-turn-metadata"
MCP_THREAD_ID_META_KEY = "threadId"
RUNTIME_AGENT_TURN_SCHEMA_VERSION = "traceusb.agent_turn.v1"
RUNTIME_PENDING_AGENT_TURN_SCHEMA_VERSION = "traceusb.agent_turn.pending.v1"
MAX_TERMINAL_ARTIFACT_ITEMS = 100
MAX_PENDING_MESSAGE_CHARS = 16_000

_FINALIZED_RUNTIME_RUN_STATUSES = frozenset(
    {
        RunStatus.COMPLETED,
        RunStatus.MAX_STEPS_REACHED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    }
)


class RuntimeProjectionError(RuntimeError):
    """Runtime event or MCP correlation cannot be projected safely."""


class RuntimeCorrelationInvalid(RuntimeProjectionError):
    pass


class RuntimeTerminalArtifactConflict(RuntimeProjectionError):
    pass


class RuntimePendingCheckpointConflict(RuntimeProjectionError):
    pass


def _canonical_runtime_home(runtime: RuntimePaths) -> Path:
    try:
        return Path(runtime.traceusb_home).resolve(strict=False)
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        raise RuntimeProjectionError(
            "Runtime projector requires a canonical TRACEUSB_HOME."
        ) from exc


def _single_runtime_authority_home(*runtimes: RuntimePaths) -> Path:
    homes = [_canonical_runtime_home(runtime) for runtime in runtimes]
    if not homes or any(home != homes[0] for home in homes[1:]):
        raise RuntimeProjectionError(
            "Runtime projector authorities must share one canonical TRACEUSB_HOME."
        )
    return homes[0]


class RuntimeEventProjector:
    """Project one Codex Turn into TraceUSB's durable Run/Step/ToolCall state.

    Both stdio ``item/started`` and HTTP MCP ``tools/call`` observations enter
    through :meth:`ensure_runtime_call`; transport arrival order is never used
    as identity.
    """

    def __init__(
        self,
        runtime: RuntimePaths,
        store: RuntimeProjectionStorePort,
        tools: ToolRegistryPort,
        *,
        case_id: str,
        run_id: str,
        owner_instance_id: str,
        owner_generation: int,
        user_message: str = "",
        secret_values: tuple[str, ...] = (),
    ):
        self._authority_home = _single_runtime_authority_home(
            runtime,
            store.runtime,
            tools.runtime,
        )
        self._runtime = runtime
        self._store = store
        self._tools = tools
        self.case_id = case_id
        self.run_id = run_id
        self.owner_instance_id = owner_instance_id
        self.owner_generation = owner_generation
        self._secret_values_lock = RLock()
        configured_secrets = get_minimax_api_key_values(runtime.config_dir)
        self._secret_values = tuple(
            dict.fromkeys(
                value
                for value in (*configured_secrets, *secret_values)
                if type(value) is str and value
            )
        )
        secret_snapshot = self._secret_values
        self._store.remember_secret_values(secret_snapshot)
        self.user_message = redact_runtime_secrets(
            user_message,
            secret_values=secret_snapshot,
        )
        self._assistant_message = ""
        self._assistant_message_completed_at_ms = -1
        self._assistant_message_item_id: str | None = None
        self._manifests = {manifest.name: manifest for manifest in tools.manifest()}

    @property
    def tools(self) -> ToolRegistryPort:
        return self._tools

    @property
    def runtime(self) -> RuntimePaths:
        return self._runtime

    @property
    def authority_home(self) -> Path:
        self._assert_runtime_authority()
        return self._authority_home

    @property
    def secret_values(self) -> tuple[str, ...]:
        return self._refresh_secret_values()

    def remember_secret_values(self, secret_values: tuple[str, ...]) -> None:
        self._refresh_secret_values(secret_values)

    def _secret_values_snapshot(self) -> tuple[str, ...]:
        with self._secret_values_lock:
            return self._secret_values

    def _assert_runtime_authority(self) -> None:
        current_home = _single_runtime_authority_home(
            self._runtime,
            self._store.runtime,
            self._tools.runtime,
        )
        if current_home != self._authority_home:
            raise RuntimeProjectionError(
                "Runtime projector TRACEUSB_HOME changed after construction."
            )

    def _refresh_secret_values(
        self,
        additional_values: tuple[str, ...] = (),
    ) -> tuple[str, ...]:
        """Retain prior secrets and add the currently configured MiniMax key.

        A portable ``local.env`` file can be updated while a Turn is alive.  A
        projector-level snapshot alone would leave a newly configured value
        unredacted in the pending narrative checkpoint before the Store gets a
        chance to sanitize the terminal projection.
        """

        self._assert_runtime_authority()
        configured_secrets = get_minimax_api_key_values(self._runtime.config_dir)
        with self._secret_values_lock:
            self._secret_values = tuple(
                dict.fromkeys(
                    value
                    for value in (
                        *self._secret_values,
                        *configured_secrets,
                        *additional_values,
                    )
                    if type(value) is str and value
                )
            )
            secret_snapshot = self._secret_values
            self.user_message = redact_runtime_secrets(
                self.user_message,
                secret_values=secret_snapshot,
            )
            self._assistant_message = redact_runtime_secrets(
                self._assistant_message,
                secret_values=secret_snapshot,
            )
            _redact_existing_pending_terminal_checkpoint(
                self._runtime,
                self.case_id,
                self.run_id,
                secret_values=secret_snapshot,
            )
        self._store.remember_secret_values(secret_snapshot)
        return secret_snapshot

    def renew_runtime_owner(self) -> None:
        self._assert_runtime_authority()
        self._store.renew_runtime_owner(
            self.case_id,
            self.run_id,
            self.owner_instance_id,
            self.owner_generation,
        )

    def mark_runtime_call_running(self, tool_call_id: str) -> RuntimeCallClaim:
        self._assert_runtime_authority()
        return self._store.mark_runtime_call_running(
            self.case_id,
            tool_call_id,
            self.owner_instance_id,
            self.owner_generation,
        )

    def complete_runtime_call(
        self,
        tool_call_id: str,
        outcome: ToolOutcome,
        *,
        evidence_gate_status: EvidenceGateStatus = EvidenceGateStatus.NOT_APPLICABLE,
    ) -> ToolOutcome:
        self._refresh_secret_values()
        return self._store.complete_runtime_call(
            self.case_id,
            tool_call_id,
            self.owner_instance_id,
            self.owner_generation,
            outcome,
            evidence_gate_status=evidence_gate_status,
        )

    def settle_runtime_call_after_failure(
        self,
        tool_call_id: str,
        *,
        side_effects: SideEffects,
    ) -> ToolOutcome:
        """Return committed completion or durably mark the running call unknown."""

        self._assert_runtime_authority()
        existing = self._store.get_runtime_outcome(self.case_id, tool_call_id)
        if existing is not None:
            return existing
        unknown = ToolOutcome(
            status=ToolCallStatus.OUTCOME_UNKNOWN,
            summary="Tool execution outcome is unknown; do not retry automatically.",
            error_code="tool_outcome_unknown",
            side_effects=side_effects,
        )
        return self.complete_runtime_call(tool_call_id, unknown)

    def reconcile_runtime_command(self, tool_call_id: str) -> RuntimeCallClaim:
        self._refresh_secret_values()
        return self._store.reconcile_runtime_command(
            self.case_id,
            tool_call_id,
            self.owner_instance_id,
            self.owner_generation,
        )

    def interrupt_runtime_run(
        self,
        *,
        error_code: str,
        error_detail: str,
    ) -> InvestigationRun:
        secret_values = self._refresh_secret_values()
        return self._store.interrupt_runtime_run(
            self.case_id,
            self.run_id,
            self.owner_instance_id,
            self.owner_generation,
            error_code=error_code,
            error_detail=redact_runtime_secrets(
                error_detail,
                secret_values=secret_values,
            ),
        )

    def bind_runtime_turn(
        self,
        runtime_thread_id: str,
        runtime_turn_id: str,
    ) -> InvestigationRun:
        self._assert_runtime_authority()
        return self._store.bind_runtime_turn(
            self.case_id,
            self.run_id,
            self.owner_instance_id,
            self.owner_generation,
            runtime_thread_id,
            runtime_turn_id,
        )

    def ensure_runtime_call(
        self,
        *,
        runtime_thread_id: str,
        runtime_turn_id: str,
        runtime_call_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> RuntimeCallClaim:
        secret_values = self._refresh_secret_values()
        correlation = self._runtime_correlation(
            runtime_thread_id=runtime_thread_id,
            runtime_turn_id=runtime_turn_id,
            runtime_call_id=runtime_call_id,
            tool_name=tool_name,
            arguments=arguments,
            secret_values=secret_values,
        )
        observed = self._store.observe_runtime_call(correlation)
        if observed is not None and observed.decision in {
            RuntimeCallDecision.REPLAY_COMPLETED,
            RuntimeCallDecision.UNRESOLVED,
        }:
            return observed
        self.bind_runtime_turn(runtime_thread_id, runtime_turn_id)
        return self._store.ensure_runtime_call(
            correlation,
            self.owner_instance_id,
            self.owner_generation,
        )

    def observe_runtime_call(
        self,
        *,
        runtime_thread_id: str,
        runtime_turn_id: str,
        runtime_call_id: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> RuntimeCallClaim:
        secret_values = self._refresh_secret_values()
        correlation = self._runtime_correlation(
            runtime_thread_id=runtime_thread_id,
            runtime_turn_id=runtime_turn_id,
            runtime_call_id=runtime_call_id,
            tool_name=tool_name,
            arguments=arguments,
            secret_values=secret_values,
        )
        claim = self._store.observe_runtime_call(correlation)
        if claim is None or claim.decision in {
            RuntimeCallDecision.EXECUTE,
            RuntimeCallDecision.BUSY,
        }:
            raise RuntimeCorrelationInvalid(
                "Runtime completed a ToolCall before a durable MCP outcome existed."
            )
        return claim

    def _runtime_correlation(
        self,
        *,
        runtime_thread_id: str,
        runtime_turn_id: str,
        runtime_call_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        secret_values: tuple[str, ...],
    ) -> RuntimeToolCallCorrelation:
        self._assert_runtime_authority()
        manifest = self._manifests.get(tool_name)
        if manifest is None:
            raise RuntimeCorrelationInvalid("Runtime requested an unknown TraceUSB Tool.")
        if type(arguments) is not dict:
            raise RuntimeCorrelationInvalid("Runtime Tool arguments must be a JSON object.")

        # Validation is deliberately separate from persistence. The exact raw
        # JSON arguments remain part of the correlation hash; defaults added by
        # a Pydantic model must not make two different payloads look identical.
        self._tools.validate(tool_name, manifest.version, arguments)
        protected_input = (
            arguments.get("command_text")
            if tool_name == "windows_command_execute"
            else (
                json.dumps(arguments, ensure_ascii=False, sort_keys=True)
                if tool_name in {
                    "evidence_excerpt_share",
                    "nat_trace_analyze",
                    "triage_correlation_analyze",
                    "pcap_analyze",
                    "pcap_protocol_analyze",
                    "web_log_analyze",
                    "linux_triage_analyze",
                    "persistence_analyze",
                    "windows_event_analyze",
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
            if tool_name == "windows_command_execute":
                raise RuntimeCorrelationInvalid(
                    "Runtime Command input contains a protected system secret."
                )
            raise RuntimeCorrelationInvalid(
                "Runtime analyzer input contains a protected system secret."
            )
        return RuntimeToolCallCorrelation(
            case_id=self.case_id,
            run_id=self.run_id,
            runtime_thread_id=runtime_thread_id,
            runtime_turn_id=runtime_turn_id,
            runtime_call_id=runtime_call_id,
            tool_name=tool_name,
            tool_version=manifest.version,
            category=manifest.category,
            arguments=arguments,
        )

    def ensure_mcp_request(self, params: dict[str, Any]) -> RuntimeCallClaim:
        observation = parse_traceusb_mcp_call(params)
        return self.ensure_runtime_call(**observation)

    def project(self, event: RuntimeEvent) -> RuntimeCallClaim | InvestigationRun | None:
        secret_values = self._refresh_secret_values()
        if isinstance(event, TurnStarted):
            return self.bind_runtime_turn(event.thread_id, event.turn_id)

        if isinstance(event, (McpToolCallStarted, McpToolCallCompleted)):
            if event.server != TRACEUSB_MCP_SERVER_NAME:
                raise RuntimeCorrelationInvalid(
                    "Runtime MCP ToolCall did not originate from the pinned TraceUSB server."
                )
            observation = {
                "runtime_thread_id": event.thread_id,
                "runtime_turn_id": event.turn_id,
                "runtime_call_id": event.runtime_call_id,
                "tool_name": event.tool,
                "arguments": event.arguments,
            }
            if isinstance(event, McpToolCallCompleted):
                return self.observe_runtime_call(**observation)
            return self.ensure_runtime_call(**observation)

        if isinstance(event, AgentMessageCompleted):
            self.bind_runtime_turn(event.thread_id, event.turn_id)
            with self._secret_values_lock:
                secret_values = self._secret_values
                if event.completed_at_ms >= self._assistant_message_completed_at_ms:
                    assistant_message = redact_runtime_secrets(
                        event.text,
                        secret_values=secret_values,
                    )
                    allow_same_timestamp_sequential_update = (
                        event.completed_at_ms
                        == self._assistant_message_completed_at_ms
                        and self._assistant_message_item_id is not None
                        and event.item_id != self._assistant_message_item_id
                    )
                    checkpoint = _write_or_update_pending_terminal_checkpoint(
                        self._runtime,
                        self.case_id,
                        self.run_id,
                        runtime_thread_id=event.thread_id,
                        runtime_turn_id=event.turn_id,
                        user_message=self.user_message,
                        assistant_message=assistant_message,
                        completed_at_ms=event.completed_at_ms,
                        allow_same_timestamp_sequential_update=(
                            allow_same_timestamp_sequential_update
                        ),
                    )
                    self.user_message = checkpoint["user_message"]
                    self._assistant_message = checkpoint["assistant_message"]
                    self._assistant_message_completed_at_ms = checkpoint[
                        "completed_at_ms"
                    ]
                    self._assistant_message_item_id = event.item_id
            return None

        if isinstance(event, TurnCompleted):
            if event.status == "interrupted":
                return self.interrupt_runtime_run(
                    error_code="runtime_turn_interrupted",
                    error_detail=safe_runtime_interruption_detail(event.error),
                )
            return self.finalize_turn(event)

        if isinstance(event, ProcessExited):
            if event.expected:
                return None
            return self.interrupt_runtime_run(
                error_code="runtime_process_exited",
                error_detail=safe_runtime_failure_detail(
                    "runtime_process_exited",
                    fallback="Runtime process exited before a durable terminal state.",
                ),
            )

        if isinstance(event, ProtocolError):
            if not event.fatal:
                return None
            return self.interrupt_runtime_run(
                error_code=event.code,
                error_detail=safe_runtime_failure_detail(
                    event.code,
                    fallback="Runtime protocol boundary failed.",
                ),
            )

        return None

    def finalize_turn(self, event: TurnCompleted) -> InvestigationRun:
        secret_values = self._refresh_secret_values()
        if event.status == "interrupted":
            return self.interrupt_runtime_run(
                error_code="runtime_turn_interrupted",
                error_detail=safe_runtime_interruption_detail(event.error),
            )

        aggregate = self._store.get_run(self.case_id, self.run_id)
        durable_run = aggregate.run
        if durable_run.status in _FINALIZED_RUNTIME_RUN_STATUSES:
            return self._replay_finalized_turn(
                event,
                aggregate,
                secret_values=secret_values,
            )
        if (
            durable_run.terminal_artifact_rel_path
            or durable_run.terminal_artifact_sha256
            or durable_run.terminal_audit_id
        ):
            raise RuntimeTerminalArtifactConflict(
                "Runtime terminal projection is only partially durable."
            )
        _require_resolved_terminal_outcomes(aggregate)

        bound = self.bind_runtime_turn(event.thread_id, event.turn_id)
        aggregate = self._store.get_run(self.case_id, self.run_id)
        _require_resolved_terminal_outcomes(aggregate)
        target_status = _terminal_run_status(
            event.status,
            bound.status,
            durable_step_count=len(aggregate.steps),
            max_steps=bound.max_steps,
        )
        self._refresh_secret_values()
        with self._secret_values_lock:
            secret_values = self._secret_values
            error_detail = _bounded_terminal_error_detail(
                event.error,
                secret_values=secret_values,
            )
            self._restore_pending_terminal_checkpoint(
                event,
                secret_values=secret_values,
            )
            payload = self._terminal_payload(
                runtime_thread_id=event.thread_id,
                runtime_turn_id=event.turn_id,
                target_status=target_status,
                error_detail=error_detail,
            )
            rel_path, artifact_sha256 = _write_or_adopt_terminal_artifact(
                self._runtime,
                self.case_id,
                self.run_id,
                payload,
            )
        error_code = _terminal_error_code(target_status)
        finalized = self._store.finalize_runtime_run(
            self.case_id,
            self.run_id,
            self.owner_instance_id,
            self.owner_generation,
            target_status,
            rel_path,
            artifact_sha256,
            error_code=error_code,
            error_detail=error_detail,
        )
        self._mirror_finalized_turn(finalized)
        return finalized

    def _replay_finalized_turn(
        self,
        event: TurnCompleted,
        aggregate: InvestigationRunAggregate,
        *,
        secret_values: tuple[str, ...],
    ) -> InvestigationRun:
        run = aggregate.run
        _require_resolved_terminal_outcomes(aggregate)
        if (
            run.runtime_thread_id != event.thread_id
            or run.runtime_turn_id != event.turn_id
        ):
            raise RuntimeCorrelationInvalid(
                "Runtime terminal event conflicts with the durable Turn correlation."
            )
        if not (
            run.terminal_artifact_rel_path
            and run.terminal_artifact_sha256
            and run.terminal_audit_id
        ):
            raise RuntimeTerminalArtifactConflict(
                "Durable runtime terminal projection is incomplete."
            )

        target_status = _terminal_run_status(
            event.status,
            run.status,
            durable_step_count=len(aggregate.steps),
            max_steps=run.max_steps,
        )
        error_code = _terminal_error_code(target_status)
        error_detail = _bounded_terminal_error_detail(
            event.error,
            secret_values=secret_values,
        )
        if (
            target_status is not run.status
            or error_code != run.error_code
            or error_detail != run.error_detail
        ):
            raise RuntimeTerminalArtifactConflict(
                "Runtime terminal event conflicts with durable terminal state."
            )

        finalized = self._store.finalize_runtime_run(
            self.case_id,
            self.run_id,
            self.owner_instance_id,
            self.owner_generation,
            target_status,
            run.terminal_artifact_rel_path,
            run.terminal_artifact_sha256,
            error_code=error_code,
            error_detail=error_detail,
        )
        self._mirror_finalized_turn(finalized)
        return finalized

    def _restore_pending_terminal_checkpoint(
        self,
        event: TurnCompleted,
        *,
        secret_values: tuple[str, ...],
    ) -> None:
        checkpoint = _load_pending_terminal_checkpoint(
            self._runtime,
            self.case_id,
            self.run_id,
            runtime_thread_id=event.thread_id,
            runtime_turn_id=event.turn_id,
        )
        if checkpoint is None:
            return
        checkpoint_user_message = redact_runtime_secrets(
            checkpoint["user_message"],
            secret_values=secret_values,
        )
        if self.user_message and self.user_message != checkpoint_user_message:
            raise RuntimePendingCheckpointConflict(
                "Pending runtime terminal checkpoint conflicts with the user message."
            )
        self.user_message = checkpoint_user_message
        checkpoint_completed_at_ms = checkpoint["completed_at_ms"]
        checkpoint_assistant_message = redact_runtime_secrets(
            checkpoint["assistant_message"],
            secret_values=secret_values,
        )
        if checkpoint_completed_at_ms < self._assistant_message_completed_at_ms:
            return
        if (
            checkpoint_completed_at_ms == self._assistant_message_completed_at_ms
            and self._assistant_message
            and self._assistant_message != checkpoint_assistant_message
        ):
            raise RuntimePendingCheckpointConflict(
                "Pending runtime terminal checkpoint conflicts with the final narrative."
            )
        self._assistant_message = checkpoint_assistant_message
        self._assistant_message_completed_at_ms = checkpoint_completed_at_ms

    def _mirror_finalized_turn(self, finalized: InvestigationRun) -> None:
        case_dir = safe_case_dir(self._runtime, self.case_id)
        mirror_existing_audit_event(case_dir, finalized.terminal_audit_id)
        _remove_pending_terminal_checkpoint(
            self._runtime,
            self.case_id,
            self.run_id,
        )

    def _terminal_payload(
        self,
        *,
        runtime_thread_id: str,
        runtime_turn_id: str,
        target_status: RunStatus,
        error_detail: str,
    ) -> dict[str, Any]:
        aggregate = self._store.get_run(self.case_id, self.run_id)
        steps = sorted(aggregate.steps, key=lambda item: (item.sequence, item.step_id))
        step_by_id = {step.step_id: step for step in steps}
        tool_calls = sorted(
            aggregate.tool_calls,
            key=lambda item: (
                step_by_id.get(item.step_id).sequence
                if item.step_id in step_by_id
                else 0,
                item.attempt_no,
                item.tool_call_id,
            ),
        )
        evidence_refs = _ordered_unique(
            evidence_id
            for call in tool_calls
            for evidence_id in call.evidence_refs
        )
        artifact_refs = _ordered_unique_mappings(
            artifact.model_dump(mode="json")
            for call in tool_calls
            for artifact in call.artifact_refs
        )
        audit_refs = _ordered_unique(
            audit_id for call in tool_calls for audit_id in call.audit_refs
        )
        blockers = _ordered_unique_mappings(
            blocker
            for call in tool_calls
            for blocker in call.result_summary.get("blockers", [])
            if type(blocker) is dict
        )
        side_effects = {
            "writes_case_db": any(
                call.side_effects.writes_case_db for call in tool_calls
            ),
            "writes_files": True,
            "writes_audit": True,
            "executes_commands": any(
                call.side_effects.executes_command for call in tool_calls
            ),
        }
        return {
            "schema_version": RUNTIME_AGENT_TURN_SCHEMA_VERSION,
            "case_id": self.case_id,
            "run_id": self.run_id,
            "turn_id": f"AGTURN-{self.run_id}",
            "runtime_thread_id": runtime_thread_id,
            "runtime_turn_id": runtime_turn_id,
            "status": target_status.value,
            "user_message": self.user_message,
            "assistant_message": self._assistant_message,
            "plan": [
                {
                    "step_id": step.step_id,
                    "sequence": step.sequence,
                    "title": step.title,
                    "tool_name": step.tool_name,
                    "tool_version": step.tool_version,
                    "status": step.status.value,
                }
                for step in steps
            ],
            "tool_calls": [
                {
                    "tool_call_id": call.tool_call_id,
                    "step_id": call.step_id,
                    "attempt_no": call.attempt_no,
                    "tool_name": call.tool_name,
                    "tool_version": call.tool_version,
                    "category": call.category.value,
                    "status": call.status.value,
                    "input": call.input,
                    "input_sha256": call.input_sha256,
                    "result_summary": call.result_summary,
                    "evidence_refs": list(call.evidence_refs),
                    "artifact_refs": [
                        artifact.model_dump(mode="json")
                        for artifact in call.artifact_refs
                    ],
                    "audit_refs": list(call.audit_refs),
                    "side_effects": call.side_effects.model_dump(mode="json"),
                    "error_code": call.error_code,
                    "error_detail": call.error_detail,
                }
                for call in tool_calls[:MAX_TERMINAL_ARTIFACT_ITEMS]
            ],
            "evidence_refs": evidence_refs,
            "artifact_refs": artifact_refs,
            "audit_refs": audit_refs,
            "blockers": blockers,
            "next_suggestions": [],
            "truncated_counts": {
                "tool_calls": max(
                    0,
                    len(tool_calls) - MAX_TERMINAL_ARTIFACT_ITEMS,
                ),
            },
            "error_detail": error_detail,
            "advisory": True,
            "confirmed_fact": False,
            "side_effects": side_effects,
        }


def parse_traceusb_mcp_call(params: dict[str, Any]) -> dict[str, Any]:
    if type(params) is not dict:
        raise RuntimeCorrelationInvalid("MCP ToolCall params must be a JSON object.")
    tool_name = params.get("name")
    arguments = params.get("arguments", {})
    metadata = params.get("_meta")
    if type(tool_name) is not str or not tool_name:
        raise RuntimeCorrelationInvalid("MCP ToolCall name is invalid.")
    if type(arguments) is not dict:
        raise RuntimeCorrelationInvalid("MCP ToolCall arguments must be a JSON object.")
    if type(metadata) is not dict:
        raise RuntimeCorrelationInvalid("TraceUSB runtime correlation metadata is missing.")

    runtime_call_id = metadata.get(TRACEUSB_RUNTIME_CALL_ID_META_KEY)
    direct_thread_id = metadata.get(MCP_THREAD_ID_META_KEY)
    turn_metadata = metadata.get(CODEX_TURN_METADATA_META_KEY)
    if type(turn_metadata) is not dict:
        raise RuntimeCorrelationInvalid("Codex Turn metadata is missing from MCP ToolCall.")
    metadata_thread_id = turn_metadata.get("thread_id")
    runtime_turn_id = turn_metadata.get("turn_id")
    if (
        type(runtime_call_id) is not str
        or not runtime_call_id
        or type(direct_thread_id) is not str
        or not direct_thread_id
        or type(metadata_thread_id) is not str
        or direct_thread_id != metadata_thread_id
        or type(runtime_turn_id) is not str
        or not runtime_turn_id
    ):
        raise RuntimeCorrelationInvalid("MCP runtime correlation metadata conflicts.")
    return {
        "runtime_thread_id": direct_thread_id,
        "runtime_turn_id": runtime_turn_id,
        "runtime_call_id": runtime_call_id,
        "tool_name": tool_name,
        "arguments": arguments,
    }


def _ordered_unique(values: Any) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if type(value) is not str or not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
        if len(result) >= MAX_TERMINAL_ARTIFACT_ITEMS:
            break
    return result


def _ordered_unique_mappings(values: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in values:
        if type(value) is not dict:
            continue
        key = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
        if len(result) >= MAX_TERMINAL_ARTIFACT_ITEMS:
            break
    return result


def _terminal_run_status(
    runtime_status: str,
    durable_status: RunStatus,
    *,
    durable_step_count: int,
    max_steps: int,
) -> RunStatus:
    if durable_status is RunStatus.MAX_STEPS_REACHED:
        return RunStatus.MAX_STEPS_REACHED
    if runtime_status == "completed":
        if durable_step_count >= max_steps:
            return RunStatus.MAX_STEPS_REACHED
        return RunStatus.COMPLETED
    if runtime_status == "failed":
        return RunStatus.FAILED
    raise RuntimeProjectionError("Runtime Turn terminal status is unsupported.")


def _terminal_error_code(target_status: RunStatus) -> str:
    if target_status is RunStatus.FAILED:
        return "runtime_turn_failed"
    return ""


def _require_resolved_terminal_outcomes(
    aggregate: InvestigationRunAggregate,
) -> None:
    latest_calls_by_step = {}
    for call in aggregate.tool_calls:
        existing = latest_calls_by_step.get(call.step_id)
        if existing is None or call.attempt_no > existing.attempt_no:
            latest_calls_by_step[call.step_id] = call
    latest_calls = tuple(latest_calls_by_step.values())

    if any(
        call.status in {ToolCallStatus.VALIDATED, ToolCallStatus.RUNNING}
        for call in latest_calls
    ) or any(
        step.status in {StepStatus.PLANNED, StepStatus.READY, StepStatus.RUNNING}
        for step in aggregate.steps
    ):
        raise RuntimeProjectionError(
            "Runtime Turn cannot finalize while a ToolCall is active."
        )
    if any(
        call.status is ToolCallStatus.OUTCOME_UNKNOWN
        for call in latest_calls
    ) or any(
        step.status is StepStatus.OUTCOME_UNKNOWN for step in aggregate.steps
    ):
        raise RuntimeProjectionError(
            "Runtime Turn cannot finalize while a ToolCall outcome is unresolved."
        )


def _bounded_terminal_error_detail(
    error_detail: str,
    *,
    secret_values: tuple[str, ...],
) -> str:
    return redact_runtime_secrets(
        error_detail,
        secret_values=secret_values,
    )[:MAX_ERROR_CHARS]


def _pending_terminal_checkpoint_path(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
) -> Path:
    return safe_case_managed_path(
        runtime,
        case_id,
        Path("ai") / "runtime" / "pending" / f"AGTURN-{run_id}.json",
    )


def _write_or_update_pending_terminal_checkpoint(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    *,
    runtime_thread_id: str,
    runtime_turn_id: str,
    user_message: str,
    assistant_message: str,
    completed_at_ms: int,
    allow_same_timestamp_sequential_update: bool = False,
) -> dict[str, Any]:
    path = _pending_terminal_checkpoint_path(runtime, case_id, run_id)
    existing = _read_pending_terminal_checkpoint(path) if path.exists() else None
    canonical_user_message = user_message
    if existing is not None:
        _validate_pending_terminal_checkpoint(
            existing,
            case_id=case_id,
            run_id=run_id,
            runtime_thread_id=runtime_thread_id,
            runtime_turn_id=runtime_turn_id,
        )
        existing_user_message = existing["user_message"]
        if user_message and user_message != existing_user_message:
            raise RuntimePendingCheckpointConflict(
                "Pending runtime terminal checkpoint conflicts with the user message."
            )
        canonical_user_message = existing_user_message

    pending = {
        "schema_version": RUNTIME_PENDING_AGENT_TURN_SCHEMA_VERSION,
        "case_id": case_id,
        "run_id": run_id,
        "runtime_thread_id": runtime_thread_id,
        "runtime_turn_id": runtime_turn_id,
        "user_message": canonical_user_message,
        "assistant_message": assistant_message,
        "completed_at_ms": completed_at_ms,
    }
    _validate_pending_terminal_checkpoint(
        pending,
        case_id=case_id,
        run_id=run_id,
        runtime_thread_id=runtime_thread_id,
        runtime_turn_id=runtime_turn_id,
    )
    if existing is not None:
        existing_completed_at_ms = existing["completed_at_ms"]
        if existing_completed_at_ms > completed_at_ms:
            return existing
        if existing_completed_at_ms == completed_at_ms:
            if _canonical_json(existing) != _canonical_json(pending):
                if not allow_same_timestamp_sequential_update:
                    raise RuntimePendingCheckpointConflict(
                        "Pending runtime terminal checkpoint conflicts at the same event time."
                    )
            else:
                return existing

    _atomic_write_case_json(
        runtime,
        case_id,
        Path("ai") / "runtime" / "pending" / f"AGTURN-{run_id}.json",
        pending,
    )
    return pending


def _load_pending_terminal_checkpoint(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    *,
    runtime_thread_id: str,
    runtime_turn_id: str,
) -> dict[str, Any] | None:
    path = _pending_terminal_checkpoint_path(runtime, case_id, run_id)
    if not path.exists():
        return None
    payload = _read_pending_terminal_checkpoint(path)
    _validate_pending_terminal_checkpoint(
        payload,
        case_id=case_id,
        run_id=run_id,
        runtime_thread_id=runtime_thread_id,
        runtime_turn_id=runtime_turn_id,
    )
    return payload


def _read_pending_terminal_checkpoint(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_non_finite_json,
        )
    except RuntimeProjectionError:
        raise RuntimePendingCheckpointConflict(
            "Pending runtime terminal checkpoint is not canonical JSON."
        ) from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        raise RuntimePendingCheckpointConflict(
            "Pending runtime terminal checkpoint is unreadable."
        ) from None
    if type(payload) is not dict:
        raise RuntimePendingCheckpointConflict(
            "Pending runtime terminal checkpoint must be a JSON object."
        )
    return payload


def _validate_pending_terminal_checkpoint(
    payload: dict[str, Any],
    *,
    case_id: str,
    run_id: str,
    runtime_thread_id: str,
    runtime_turn_id: str,
) -> None:
    required_keys = {
        "schema_version",
        "case_id",
        "run_id",
        "runtime_thread_id",
        "runtime_turn_id",
        "user_message",
        "assistant_message",
        "completed_at_ms",
    }
    expected_identity = {
        "schema_version": RUNTIME_PENDING_AGENT_TURN_SCHEMA_VERSION,
        "case_id": case_id,
        "run_id": run_id,
        "runtime_thread_id": runtime_thread_id,
        "runtime_turn_id": runtime_turn_id,
    }
    if set(payload) != required_keys or any(
        payload.get(key) != value for key, value in expected_identity.items()
    ):
        raise RuntimePendingCheckpointConflict(
            "Pending runtime terminal checkpoint conflicts with this Run."
        )
    for key in ("user_message", "assistant_message"):
        value = payload.get(key)
        if type(value) is not str or len(value) > MAX_PENDING_MESSAGE_CHARS:
            raise RuntimePendingCheckpointConflict(
                "Pending runtime terminal checkpoint has invalid narrative fields."
            )
    completed_at_ms = payload.get("completed_at_ms")
    if type(completed_at_ms) is not int or completed_at_ms < 0:
        raise RuntimePendingCheckpointConflict(
            "Pending runtime terminal checkpoint has an invalid event time."
        )


def _redact_existing_pending_terminal_checkpoint(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    *,
    secret_values: tuple[str, ...],
) -> None:
    """Adopt newly configured secrets into an already-written checkpoint."""

    path = _pending_terminal_checkpoint_path(runtime, case_id, run_id)
    if not path.exists():
        return
    payload = _read_pending_terminal_checkpoint(path)
    runtime_thread_id = payload.get("runtime_thread_id")
    runtime_turn_id = payload.get("runtime_turn_id")
    if (
        type(runtime_thread_id) is not str
        or not runtime_thread_id
        or len(runtime_thread_id) > 256
        or type(runtime_turn_id) is not str
        or not runtime_turn_id
        or len(runtime_turn_id) > 256
    ):
        raise RuntimePendingCheckpointConflict(
            "Pending runtime terminal checkpoint has invalid runtime correlation."
        )
    _validate_pending_terminal_checkpoint(
        payload,
        case_id=case_id,
        run_id=run_id,
        runtime_thread_id=runtime_thread_id,
        runtime_turn_id=runtime_turn_id,
    )
    sanitized = {
        **payload,
        "user_message": redact_runtime_secrets(
            payload["user_message"],
            secret_values=secret_values,
        ),
        "assistant_message": redact_runtime_secrets(
            payload["assistant_message"],
            secret_values=secret_values,
        ),
    }
    if _canonical_json(sanitized) == _canonical_json(payload):
        return
    _atomic_write_case_json(
        runtime,
        case_id,
        Path("ai") / "runtime" / "pending" / f"AGTURN-{run_id}.json",
        sanitized,
    )


def _remove_pending_terminal_checkpoint(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
) -> None:
    _pending_terminal_checkpoint_path(runtime, case_id, run_id).unlink(
        missing_ok=True
    )


def _write_or_adopt_terminal_artifact(
    runtime: RuntimePaths,
    case_id: str,
    run_id: str,
    payload: dict[str, Any],
) -> tuple[str, str]:
    relative_path = Path("ai") / "agent" / f"AGTURN-{run_id}.json"
    output_dir = safe_case_managed_path(runtime, case_id, Path("ai") / "agent")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = safe_case_managed_path(runtime, case_id, relative_path)
    if output_path.exists():
        _validate_existing_terminal_artifact(output_path, payload)
    else:
        output_path = _atomic_write_case_json(
            runtime,
            case_id,
            relative_path,
            payload,
        )
    return runtime.rel_to_home(output_path).as_posix(), _sha256_file(output_path)


def _validate_existing_terminal_artifact(
    path: Path,
    expected: dict[str, Any],
) -> None:
    try:
        payload = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_non_finite_json,
        )
    except RuntimeProjectionError:
        raise RuntimeTerminalArtifactConflict(
            "Existing runtime terminal Artifact is not canonical JSON."
        ) from None
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        TypeError,
        ValueError,
    ):
        raise RuntimeTerminalArtifactConflict(
            "Existing runtime terminal Artifact is unreadable."
        ) from None
    try:
        exact = type(payload) is dict and _canonical_json(payload) == _canonical_json(
            expected
        )
    except (TypeError, ValueError):
        exact = False
    if not exact:
        raise RuntimeTerminalArtifactConflict(
            "Existing runtime terminal Artifact conflicts with the canonical payload."
        )
    try:
        exact_bytes = path.read_bytes() == _deterministic_json_bytes(expected)
    except (OSError, TypeError, ValueError):
        exact_bytes = False
    if not exact_bytes:
        raise RuntimeTerminalArtifactConflict(
            "Existing runtime terminal Artifact conflicts with deterministic bytes."
        )


def _atomic_write_case_json(
    runtime: RuntimePaths,
    case_id: str,
    relative_path: Path,
    payload: dict[str, Any],
) -> Path:
    path = safe_case_managed_path(runtime, case_id, relative_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = safe_case_managed_path(runtime, case_id, relative_path)
    serialized = _deterministic_json_bytes(payload)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        path = safe_case_managed_path(runtime, case_id, relative_path)
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return path


def _deterministic_json_bytes(payload: dict[str, Any]) -> bytes:
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise RuntimeProjectionError("JSON object contains duplicate keys.")
        value[key] = item
    return value


def _reject_non_finite_json(value: str) -> Any:
    raise RuntimeProjectionError(f"Non-finite JSON value is invalid: {value}")


def _sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


__all__ = [
    "CODEX_TURN_METADATA_META_KEY",
    "MCP_THREAD_ID_META_KEY",
    "RUNTIME_AGENT_TURN_SCHEMA_VERSION",
    "RUNTIME_PENDING_AGENT_TURN_SCHEMA_VERSION",
    "RuntimeCorrelationInvalid",
    "RuntimeEventProjector",
    "RuntimePendingCheckpointConflict",
    "RuntimeProjectionError",
    "RuntimeTerminalArtifactConflict",
    "TRACEUSB_MCP_SERVER_NAME",
    "TRACEUSB_RUNTIME_CALL_ID_META_KEY",
    "parse_traceusb_mcp_call",
]
