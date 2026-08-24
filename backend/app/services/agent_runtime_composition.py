from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Any, Callable
from uuid import uuid4

from app.api.internal_agent_gateway import create_internal_agent_gateway_app
from app.api.internal_agent_mcp import create_internal_agent_mcp_app
from app.application.agent_runtime import (
    TRACEUSB_DOMAIN_MCP_TOOL_NAMES,
    redact_runtime_secrets,
)
from app.core.config import get_minimax_api_key, get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import CreateRuntimeRun, InvestigationRun, RuntimeOwnerLease
from app.services.agent_mcp_sessions import AgentMcpSessionGrant, AgentMcpSessionRegistry
from app.services.agent_mcp_tools import AgentMcpToolBridge
from app.services.agent_runtime_host import (
    AgentRuntimeHost,
    AgentRuntimeHostError,
    HostRuntimeProcessPort,
    RuntimeProcessFactory,
)
from app.services.agent_runtime_process import AgentRuntimeProcess
from app.services.case_read import read_case
from app.services.cases import validate_case_id
from app.services.codex_minimax_gateway import (
    CodexMiniMaxGateway,
    MiniMaxAnthropicTransport,
)
from app.services.minimax_gateway_diagnostics import MiniMaxGatewayDiagnostics
from app.services.minimax_single_tool_turn_policy import (
    MiniMaxSingleToolTurnPolicy,
    coerce_minimax_single_tool_turn_policy,
)
from app.services.serial_read_batch_policy import (
    SerialReadBatchPolicy,
    SerialReadBatchValidationError,
    coerce_serial_read_batch_policy,
    derive_read_only_provider_aliases,
)
from app.services.codex_test_provider import ScriptedCodexTestProvider
from app.services.cloud_evidence_egress import CloudEvidenceGatewayEgress
from app.services.investigation_store import RunStoreError, SQLiteRuntimeProjectionStore
from app.services.investigation_tools import DURABLE_TOOL_VERSION, InvestigationToolRegistry
from app.services.runtime_conversation_context import (
    RuntimeConversationContext,
    resolve_runtime_conversation_context,
)
from app.services.runtime_event_projector import RuntimeEventProjector
from app.services.runtime_event_stream_diagnostics import (
    RuntimeEventStreamDiagnosticsPort,
)
from app.services.runtime_turn_materials import render_runtime_turn_material_input


RUNTIME_SESSION_TTL_SECONDS = 3_600
RUNTIME_ALLOWED_TOOLS = TRACEUSB_DOMAIN_MCP_TOOL_NAMES
# Server-owned compatibility posture.  The generic Gateway and product
# composition remain fail-closed until the live provider Gate is conclusive;
# the candidate policy can only be supplied explicitly by a reviewed probe or
# test.  No request/env/UI switch is permitted.
SERIAL_READ_BATCH_POLICY = SerialReadBatchPolicy.REJECT
RuntimeStoreFactory = Callable[[RuntimePaths], SQLiteRuntimeProjectionStore]

_SAFE_START_FAILURE_DETAILS = {
    "runtime_component_resolve_failed": (
        "Pinned Agent Runtime component could not be resolved before the Turn started."
    ),
    "runtime_gateway_listener_start_failed": (
        "Gateway listener could not start before the Turn started."
    ),
    "runtime_mcp_listener_start_failed": (
        "MCP listener could not start before the Turn started."
    ),
    "runtime_config_materialization_failed": (
        "Agent Runtime configuration could not be materialized before the Turn started."
    ),
    "runtime_process_initialize_failed": (
        "Agent Runtime process could not initialize before the Turn started."
    ),
    "runtime_durable_store_failed": (
        "Runtime durable state could not be written before the Turn started."
    ),
    "runtime_reservation_failed": (
        "Runtime reservation could not be created before the Turn started."
    ),
    "runtime_host_start_failed": (
        "Agent Runtime host could not start before the Turn started."
    ),
    "runtime_composition_failed": (
        "Runtime composition failed before the Turn started."
    ),
}


def _safe_start_failure_detail(code: str) -> str:
    """Map an internal startup code to a fixed, non-secret durable detail."""

    return _SAFE_START_FAILURE_DETAILS.get(
        code,
        _SAFE_START_FAILURE_DETAILS["runtime_composition_failed"],
    )


class AgentRuntimeCompositionError(RuntimeError):
    """Bounded Runtime composition failure without raw startup diagnostics."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "runtime_composition_failed",
        phase: str = "unknown",
    ):
        self.code = code
        self.phase = phase
        super().__init__(message)


class AgentRuntimeCapacityExceeded(AgentRuntimeCompositionError):
    pass


class AgentRuntimeAdmissionController:
    """Process-wide one-active-Turn gate for the initial production migration."""

    def __init__(self):
        self._lock = RLock()
        self._active_token: str | None = None
        self._active_case_id: str | None = None

    def acquire(self, case_id: str) -> AgentRuntimeAdmissionLease:
        validate_case_id(case_id)
        with self._lock:
            if self._active_token is not None:
                raise AgentRuntimeCapacityExceeded(
                    "Another Codex Runtime Turn is already active on this machine."
                )
            token = uuid4().hex
            self._active_token = token
            self._active_case_id = case_id
            return AgentRuntimeAdmissionLease(self, token, case_id)

    def _release(self, token: str) -> None:
        with self._lock:
            if self._active_token != token:
                return
            self._active_token = None
            self._active_case_id = None


class AgentRuntimeAdmissionLease:
    def __init__(
        self,
        controller: AgentRuntimeAdmissionController,
        token: str,
        case_id: str,
    ):
        self._controller = controller
        self._token = token
        self.case_id = case_id
        self._released = False

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        self._controller._release(self._token)


@dataclass(frozen=True, slots=True)
class AgentRuntimeExecutionContext:
    runtime_instance_id: str
    owner_instance_id: str
    run: InvestigationRun
    lease: RuntimeOwnerLease
    sessions: AgentMcpSessionRegistry
    grant: AgentMcpSessionGrant
    projector: RuntimeEventProjector
    bridge: AgentMcpToolBridge
    host: AgentRuntimeHost
    process: HostRuntimeProcessPort
    runtime_input_message: str
    runtime_event_diagnostics: RuntimeEventStreamDiagnosticsPort | None


@dataclass(frozen=True, slots=True)
class AgentRuntimeExecutionReservation:
    runtime_instance_id: str
    owner_instance_id: str
    run: InvestigationRun
    lease: RuntimeOwnerLease


_DEFAULT_ADMISSION = AgentRuntimeAdmissionController()


class AgentRuntimeExecution:
    """Compose and own one new durable Codex Runtime execution boundary."""

    def __init__(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        user_message: str,
        admission: AgentRuntimeAdmissionController = _DEFAULT_ADMISSION,
        process_factory: RuntimeProcessFactory = AgentRuntimeProcess,
        store_factory: RuntimeStoreFactory = SQLiteRuntimeProjectionStore,
        bootstrap_refs: dict[str, Any] | None = None,
        conversation_context: RuntimeConversationContext | None = None,
        serial_read_batch_policy: SerialReadBatchPolicy = SERIAL_READ_BATCH_POLICY,
        single_tool_turn_policy: MiniMaxSingleToolTurnPolicy = (
            MiniMaxSingleToolTurnPolicy.REJECT
        ),
        gateway_diagnostics: MiniMaxGatewayDiagnostics | None = None,
        runtime_event_diagnostics: RuntimeEventStreamDiagnosticsPort | None = None,
    ):
        validate_case_id(case_id)
        if not user_message:
            raise ValueError("user_message must not be empty.")
        try:
            serial_read_batch_policy = coerce_serial_read_batch_policy(
                serial_read_batch_policy
            )
        except SerialReadBatchValidationError:
            raise ValueError("serial_read_batch_policy must be server-owned.") from None
        try:
            single_tool_turn_policy = coerce_minimax_single_tool_turn_policy(
                single_tool_turn_policy
            )
        except ValueError:
            raise ValueError("single_tool_turn_policy must be server-owned.") from None
        self._runtime = runtime
        self._case_id = case_id
        self._user_message = user_message
        self._serial_read_batch_policy = serial_read_batch_policy
        self._single_tool_turn_policy = single_tool_turn_policy
        self._gateway_diagnostics = gateway_diagnostics
        self._runtime_event_diagnostics = runtime_event_diagnostics
        self._admission = admission
        self._process_factory = process_factory
        self._store_factory = store_factory
        self._conversation_context = (
            conversation_context
            or resolve_runtime_conversation_context(
                runtime,
                case_id=case_id,
                requested_context=None,
            )
        )
        self._bootstrap_refs = dict(
            bootstrap_refs
            or {"entrypoint": "agent_chat_production_migration_preview"}
        )
        self._bootstrap_refs.update(self._conversation_context.bootstrap_refs())
        self._runtime_input_message: str | None = None
        self._admission_lease: AgentRuntimeAdmissionLease | None = None
        self._reservation: AgentRuntimeExecutionReservation | None = None
        self._context: AgentRuntimeExecutionContext | None = None
        self._store: SQLiteRuntimeProjectionStore | None = None
        self._projector: RuntimeEventProjector | None = None
        self._sessions: AgentMcpSessionRegistry | None = None
        self._grant: AgentMcpSessionGrant | None = None
        self._host: AgentRuntimeHost | None = None
        self._bridge: AgentMcpToolBridge | None = None
        self._started_once = False
        self._closed = False
        self._test_provider: ScriptedCodexTestProvider | None = None
        self._runtime_thread_id = ""
        self._runtime_turn_id = ""
        self._startup_failure_code = "runtime_composition_failed"
        self._startup_failure_phase = "unknown"

    def reserve(self) -> AgentRuntimeExecutionReservation:
        """Durably create and claim this Run before any background task starts."""

        if self._started_once or self._reservation is not None or self._closed:
            raise AgentRuntimeCompositionError(
                "Agent runtime execution cannot be reserved more than once."
            )
        # Establish current-Case authority before provider/runtime preflight.
        # Otherwise an absent MiniMax key or component can mask a missing Case
        # as a deployment 503 instead of the deterministic Case 404.
        read_case(self._runtime, self._case_id)
        self._admission_lease = self._admission.acquire(self._case_id)
        try:
            configured_secrets = get_minimax_api_key_values(
                config_dir=self._runtime.config_dir
            )
            self._test_provider = ScriptedCodexTestProvider.from_environment(
                secret_values=configured_secrets,
            )
            if (
                self._test_provider is None
                and get_minimax_api_key(config_dir=self._runtime.config_dir) is None
            ):
                raise AgentRuntimeCompositionError("MiniMax is not configured.")
            self._runtime_input_message = (
                self._conversation_context.render_runtime_input(
                    render_runtime_turn_material_input(
                        self._user_message,
                        bootstrap_refs=self._bootstrap_refs,
                    ),
                    secret_values=configured_secrets,
                )
            )
            self._store = self._store_factory(self._runtime)
            owner_instance_id = str(uuid4())
            run, lease = self._store.reserve_runtime_run(
                CreateRuntimeRun(
                    case_id=self._case_id,
                    goal=self._user_message,
                    bootstrap_refs=self._bootstrap_refs,
                ),
                owner_instance_id,
            )
            self._reservation = AgentRuntimeExecutionReservation(
                runtime_instance_id=f"runtime-{uuid4().hex}",
                owner_instance_id=owner_instance_id,
                run=run,
                lease=lease,
            )
            return self._reservation
        except Exception:
            self._revoke_and_release()
            raise

    async def start(self) -> AgentRuntimeExecutionContext:
        if self._started_once:
            raise AgentRuntimeCompositionError(
                "Agent runtime execution cannot be restarted."
            )
        try:
            reservation = self._reservation or self.reserve()
        except AgentRuntimeCapacityExceeded:
            raise
        except AgentRuntimeCompositionError:
            raise
        except RunStoreError:
            self._startup_failure_code = "runtime_durable_store_failed"
            self._startup_failure_phase = "durable_store"
            raise AgentRuntimeCompositionError(
                "Runtime durable state could not be written.",
                code=self._startup_failure_code,
                phase=self._startup_failure_phase,
            ) from None
        except Exception:
            self._startup_failure_code = "runtime_reservation_failed"
            self._startup_failure_phase = "durable_store"
            raise AgentRuntimeCompositionError(
                "Runtime reservation could not be created.",
                code=self._startup_failure_code,
                phase=self._startup_failure_phase,
            ) from None
        self._started_once = True
        try:
            api_key = get_minimax_api_key(config_dir=self._runtime.config_dir)
            if api_key is None and self._test_provider is None:
                raise AgentRuntimeCompositionError("MiniMax is not configured.")
            configured_secrets = get_minimax_api_key_values(
                config_dir=self._runtime.config_dir
            )
            if self._store is None:
                raise AgentRuntimeCompositionError("Runtime reservation store is missing.")
            run = reservation.run
            owner_instance_id = reservation.owner_instance_id
            runtime_instance_id = reservation.runtime_instance_id
            lease = reservation.lease
            tools = InvestigationToolRegistry(self._runtime)
            self._sessions = AgentMcpSessionRegistry()
            self._grant = self._sessions.issue(
                case_id=self._case_id,
                run_id=run.run_id,
                runtime_instance_id=runtime_instance_id,
                allowed_tools=RUNTIME_ALLOWED_TOOLS,
                ttl_seconds=RUNTIME_SESSION_TTL_SECONDS,
            )
            turn_secrets = tuple(
                dict.fromkeys((*configured_secrets, self._grant.capability))
            )
            if self._runtime_input_message is None:
                raise AgentRuntimeCompositionError(
                    "Runtime input was not prepared before process start."
                )
            self._projector = RuntimeEventProjector(
                self._runtime,
                self._store,
                tools,
                case_id=self._case_id,
                run_id=run.run_id,
                owner_instance_id=lease.owner_instance_id,
                owner_generation=lease.owner_generation,
                user_message=self._user_message,
                secret_values=turn_secrets,
            )
            bridge = AgentMcpToolBridge(
                self._runtime,
                self._sessions,
                tool_registry=tools,
                runtime_projector=self._projector,
                runtime_event_diagnostics=self._runtime_event_diagnostics,
            )
            self._bridge = bridge
            serial_read_batch_read_aliases = derive_read_only_provider_aliases(
                tools.manifest()
            )

            def validate_serial_read_batch_arguments(
                provider_name: str,
                arguments: dict[str, Any],
            ) -> None:
                prefix = "mcp__traceusb__"
                if not provider_name.startswith(prefix):
                    raise ValueError("Serial read provider alias is invalid.")
                tools.validate(
                    provider_name[len(prefix) :],
                    DURABLE_TOOL_VERSION,
                    arguments,
                )

            if self._test_provider is None:
                assert api_key is not None
                provider_stream = MiniMaxAnthropicTransport(api_key).stream
            else:
                provider_stream = self._test_provider.stream
            gateway = CodexMiniMaxGateway(
                provider_stream,
                response_id_factory=lambda: f"resp_traceusb_{uuid4().hex}",
                secret_values=turn_secrets,
                single_tool_turn_policy=self._single_tool_turn_policy,
                serial_read_batch_policy=self._serial_read_batch_policy,
                serial_read_batch_read_aliases=serial_read_batch_read_aliases,
                serial_read_batch_argument_validator=validate_serial_read_batch_arguments,
                diagnostics=self._gateway_diagnostics,
                evidence_egress=CloudEvidenceGatewayEgress(
                    self._runtime,
                    case_id=self._case_id,
                    run_id=run.run_id,
                ),
            )
            self._host = AgentRuntimeHost(
                self._runtime,
                case_id=self._case_id,
                run_id=run.run_id,
                runtime_instance_id=runtime_instance_id,
                capability=self._grant.capability,
                gateway_app=create_internal_agent_gateway_app(
                    gateway,
                    capability=self._grant.capability,
                    runtime_instance_id=runtime_instance_id,
                ),
                mcp_app=create_internal_agent_mcp_app(bridge),
                process_factory=self._process_factory,
                system_secret_values=turn_secrets,
            )
            process = await self._host.start()
            observed_pid = getattr(process, "pid", None)
            if type(observed_pid) is int and observed_pid > 0:
                lease = self._store.acquire_runtime_owner(
                    self._case_id,
                    run.run_id,
                    owner_instance_id,
                    owner_observed_pid=observed_pid,
                )
            current_run = self._store.get_run(self._case_id, run.run_id).run
            self._context = AgentRuntimeExecutionContext(
                runtime_instance_id=runtime_instance_id,
                owner_instance_id=owner_instance_id,
                run=current_run,
                lease=lease,
                sessions=self._sessions,
                grant=self._grant,
                projector=self._projector,
                bridge=bridge,
                host=self._host,
                process=process,
                runtime_input_message=redact_runtime_secrets(
                    self._runtime_input_message,
                    secret_values=turn_secrets,
                ),
                runtime_event_diagnostics=self._runtime_event_diagnostics,
            )
            return self._context
        except AgentRuntimeCapacityExceeded:
            raise
        except AgentRuntimeCompositionError as exc:
            self._startup_failure_code = exc.code
            self._startup_failure_phase = exc.phase
            await self._cleanup_failed_start(
                error_code=exc.code,
                error_detail=_safe_start_failure_detail(exc.code),
            )
            raise
        except AgentRuntimeHostError as exc:
            self._startup_failure_code = exc.code
            self._startup_failure_phase = exc.phase
            await self._cleanup_failed_start(
                error_code=exc.code,
                error_detail=_safe_start_failure_detail(exc.code),
            )
            raise AgentRuntimeCompositionError(
                "Agent runtime composition did not start.",
                code=exc.code,
                phase=exc.phase,
            ) from exc
        except RunStoreError:
            self._startup_failure_code = "runtime_durable_store_failed"
            self._startup_failure_phase = "durable_store"
            await self._cleanup_failed_start(
                error_code=self._startup_failure_code,
                error_detail=_safe_start_failure_detail(self._startup_failure_code),
            )
            raise AgentRuntimeCompositionError(
                "Agent runtime durable state could not be written.",
                code=self._startup_failure_code,
                phase=self._startup_failure_phase,
            ) from None
        except Exception as exc:
            await self._cleanup_failed_start()
            raise AgentRuntimeCompositionError(
                "Agent runtime composition did not start.",
                code="runtime_composition_failed",
                phase="unknown",
            ) from exc

    def bind_runtime_turn(self, thread_id: str, turn_id: str) -> None:
        if type(thread_id) is not str or not thread_id:
            raise ValueError("thread_id must be a non-empty string.")
        if type(turn_id) is not str or not turn_id:
            raise ValueError("turn_id must be a non-empty string.")
        self._runtime_thread_id = thread_id
        self._runtime_turn_id = turn_id

    async def cancel_for_operator(self) -> bool:
        """Cooperatively interrupt the current Runtime Turn, never a PID."""

        context = self._context
        if context is None or not self._runtime_thread_id or not self._runtime_turn_id:
            return False
        await context.process.cancel_turn(
            self._runtime_thread_id,
            self._runtime_turn_id,
        )
        return True

    async def abort_reservation(
        self,
        *,
        error_code: str,
        error_detail: str,
    ) -> None:
        """Durably dispose a reservation whose background task did not start."""

        if self._started_once:
            raise AgentRuntimeCompositionError(
                "Started runtime execution cannot abort only its reservation."
            )
        self._closed = True
        disposed = self._interrupt_reservation(
            error_code=error_code,
            error_detail=error_detail,
        )
        self._revoke_and_release()
        if not disposed:
            raise AgentRuntimeCompositionError(
                "Runtime reservation failure disposition was not persisted."
            )

    async def fail(
        self,
        *,
        error_code: str,
        error_detail: str,
    ) -> None:
        """Best-effort durable failure disposition for a background runner."""

        if self._closed:
            self._interrupt_reservation(
                error_code=error_code,
                error_detail=error_detail,
            )
            return
        self._closed = True
        if self._bridge is not None:
            self._bridge.cancel_active_tools()
        if self._host is not None:
            try:
                await self._host.close()
            except BaseException:
                pass
        projected = False
        if self._projector is not None:
            try:
                self._projector.interrupt_runtime_run(
                    error_code=error_code,
                    error_detail=error_detail,
                )
                projected = True
            except BaseException:
                pass
        if not projected:
            self._interrupt_reservation(
                error_code=error_code,
                error_detail=error_detail,
            )
        self._revoke_and_release()

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        failures: list[BaseException] = []
        if self._bridge is not None:
            self._bridge.cancel_active_tools()
        if self._host is not None:
            try:
                await self._host.close()
            except BaseException as exc:
                failures.append(exc)
        if self._projector is not None:
            try:
                self._projector.interrupt_runtime_run(
                    error_code="runtime_execution_closed",
                    error_detail="Runtime execution closed before a new terminal event.",
                )
            except BaseException as exc:
                failures.append(exc)
        self._revoke_and_release()
        if failures:
            raise AgentRuntimeCompositionError(
                "Agent runtime execution cleanup failed."
            ) from failures[0]

    async def _cleanup_failed_start(
        self,
        *,
        error_code: str | None = None,
        error_detail: str | None = None,
    ) -> None:
        if self._bridge is not None:
            self._bridge.cancel_active_tools()
        if self._host is not None:
            try:
                await self._host.close()
            except BaseException:
                pass
        if self._projector is not None:
            try:
                self._projector.interrupt_runtime_run(
                    error_code=error_code or self._startup_failure_code,
                    error_detail=error_detail or _safe_start_failure_detail(
                        error_code or self._startup_failure_code
                    ),
                )
            except BaseException:
                pass
        self._interrupt_reservation(
            error_code=error_code or self._startup_failure_code,
            error_detail=error_detail or _safe_start_failure_detail(
                error_code or self._startup_failure_code
            ),
        )
        self._revoke_and_release()

    def _interrupt_reservation(self, *, error_code: str, error_detail: str) -> bool:
        if self._store is None or self._reservation is None:
            return False
        try:
            self._store.interrupt_runtime_run(
                self._case_id,
                self._reservation.run.run_id,
                self._reservation.owner_instance_id,
                self._reservation.lease.owner_generation,
                error_code=error_code,
                error_detail=error_detail,
            )
            return True
        except Exception:
            # Projector cleanup may already have finalized the same generation.
            return False

    def _revoke_and_release(self) -> None:
        if self._sessions is not None and self._grant is not None:
            self._sessions.revoke(self._grant.session_id)
        if self._admission_lease is not None:
            self._admission_lease.release()


__all__ = [
    "AgentRuntimeAdmissionController",
    "AgentRuntimeAdmissionLease",
    "AgentRuntimeCapacityExceeded",
    "AgentRuntimeCompositionError",
    "AgentRuntimeExecution",
    "AgentRuntimeExecutionContext",
    "AgentRuntimeExecutionReservation",
    "RUNTIME_ALLOWED_TOOLS",
    "RUNTIME_SESSION_TTL_SECONDS",
    "RuntimeStoreFactory",
]
