from __future__ import annotations

import asyncio
from enum import StrEnum
from pathlib import Path
import socket
from typing import Any, Callable, Protocol

import uvicorn

from app.application.agent_runtime import AgentRuntimePort
from app.core.paths import RuntimePaths
from app.services.agent_runtime_config import (
    agent_runtime_state_root,
    materialize_agent_runtime_config,
    resolve_agent_runtime_component,
)
from app.services.agent_runtime_process import (
    AgentRuntimeProcess,
    AgentRuntimeProcessConfig,
)


LOOPBACK_HOST = "127.0.0.1"
DEFAULT_SERVER_STARTUP_TIMEOUT_SECONDS = 10.0
DEFAULT_SERVER_SHUTDOWN_TIMEOUT_SECONDS = 5.0


class AgentRuntimeHostError(RuntimeError):
    """A bounded, non-secret startup/ownership failure at the Runtime host boundary.

    ``code`` and ``phase`` are server-owned diagnostics.  They deliberately do not
    carry the wrapped exception text: component paths, process stderr and provider
    configuration must never become durable Run error details.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str = "runtime_host_start_failed",
        phase: str = "unknown",
    ):
        self.code = code
        self.phase = phase
        super().__init__(message)


class _HostState(StrEnum):
    NEW = "new"
    STARTING = "starting"
    RUNNING = "running"
    CLOSING = "closing"
    CLOSED = "closed"
    FAILED = "failed"


class HostRuntimeProcessPort(AgentRuntimePort, Protocol):
    @property
    def pid(self) -> int | None: ...

    async def initialize(self) -> None: ...

    async def close(self) -> None: ...


RuntimeProcessFactory = Callable[[AgentRuntimeProcessConfig], HostRuntimeProcessPort]


class LoopbackASGIServer:
    """Small async Uvicorn owner with an OS-assigned loopback port."""

    def __init__(
        self,
        app: Any,
        *,
        startup_timeout_seconds: float = DEFAULT_SERVER_STARTUP_TIMEOUT_SECONDS,
        shutdown_timeout_seconds: float = DEFAULT_SERVER_SHUTDOWN_TIMEOUT_SECONDS,
    ):
        if startup_timeout_seconds <= 0 or shutdown_timeout_seconds <= 0:
            raise ValueError("Loopback server timeouts must be positive.")
        self._app = app
        self._startup_timeout_seconds = float(startup_timeout_seconds)
        self._shutdown_timeout_seconds = float(shutdown_timeout_seconds)
        self._socket: socket.socket | None = None
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        self._port: int | None = None
        self._started_once = False

    @property
    def port(self) -> int:
        if self._port is None:
            raise AgentRuntimeHostError("Loopback server has no assigned port.")
        return self._port

    async def start(self) -> None:
        if self._started_once:
            raise AgentRuntimeHostError("Loopback server cannot be restarted.")
        self._started_once = True
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((LOOPBACK_HOST, 0))
            listener.listen(socket.SOMAXCONN)
            listener.setblocking(False)
            self._port = int(listener.getsockname()[1])
            self._socket = listener
            self._server = uvicorn.Server(
                uvicorn.Config(
                    self._app,
                    host=LOOPBACK_HOST,
                    port=self._port,
                    access_log=False,
                    log_config=None,
                    log_level="error",
                    lifespan="off",
                    ws="none",
                )
            )
            self._task = asyncio.create_task(
                self._server.serve(sockets=[listener]),
                name=f"traceusb-loopback-{self._port}",
            )
            deadline = asyncio.get_running_loop().time() + self._startup_timeout_seconds
            while not self._server.started:
                if self._task.done():
                    await self._task
                    raise AgentRuntimeHostError("Loopback server stopped during startup.")
                if asyncio.get_running_loop().time() >= deadline:
                    raise AgentRuntimeHostError("Loopback server startup timed out.")
                await asyncio.sleep(0.01)
        except BaseException:
            await self.close()
            raise

    async def close(self) -> None:
        server = self._server
        task = self._task
        if server is not None:
            server.should_exit = True
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(
                    asyncio.shield(task), timeout=self._shutdown_timeout_seconds
                )
            except TimeoutError:
                if server is not None:
                    server.force_exit = True
                try:
                    await asyncio.wait_for(
                        asyncio.shield(task), timeout=self._shutdown_timeout_seconds
                    )
                except TimeoutError:
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
        elif task is not None:
            # Retrieve a completed task exception so it is never lost as an
            # unobserved background failure during cleanup.
            try:
                task.result()
            except (asyncio.CancelledError, Exception):
                pass
        if self._socket is not None:
            self._socket.close()

    async def wait_stopped(self) -> None:
        task = self._task
        if task is None:
            raise AgentRuntimeHostError("Loopback server has not started.")
        await asyncio.shield(task)


class AgentRuntimeHost:
    """Own one Run's Gateway, MCP listener, config, and sidecar process."""

    def __init__(
        self,
        runtime: RuntimePaths,
        *,
        case_id: str,
        run_id: str,
        runtime_instance_id: str,
        capability: str,
        gateway_app: Any,
        mcp_app: Any,
        process_factory: RuntimeProcessFactory = AgentRuntimeProcess,
        system_secret_values: tuple[str, ...] = (),
        job_object_enabled: bool | None = None,
    ):
        if not runtime_instance_id or len(runtime_instance_id) > 256:
            raise ValueError("runtime_instance_id is invalid.")
        if not capability or len(capability) > 4_096:
            raise ValueError("Runtime capability is invalid.")
        self._runtime = runtime
        self._case_id = case_id
        self._run_id = run_id
        self._runtime_instance_id = runtime_instance_id
        self._capability = capability
        self._gateway_server = LoopbackASGIServer(gateway_app)
        self._mcp_server = LoopbackASGIServer(mcp_app)
        self._process_factory = process_factory
        self._system_secret_values = tuple(system_secret_values)
        self._job_object_enabled = job_object_enabled
        self._state_root = agent_runtime_state_root(runtime, case_id, run_id)
        self._config_path: Path | None = None
        self._process: HostRuntimeProcessPort | None = None
        self._state = _HostState.NEW

    @property
    def gateway_port(self) -> int:
        return self._gateway_server.port

    @property
    def mcp_port(self) -> int:
        return self._mcp_server.port

    @property
    def state_root(self) -> Path:
        return self._state_root

    @property
    def config_path(self) -> Path:
        if self._config_path is None:
            raise AgentRuntimeHostError("Runtime config is not materialized.")
        return self._config_path

    async def start(self) -> HostRuntimeProcessPort:
        if self._state is not _HostState.NEW:
            raise AgentRuntimeHostError("Agent runtime host cannot be restarted.")
        self._state = _HostState.STARTING
        try:
            try:
                component = resolve_agent_runtime_component(self._runtime)
            except Exception as exc:
                raise AgentRuntimeHostError(
                    "Agent runtime host did not start.",
                    code="runtime_component_resolve_failed",
                    phase="component_resolve",
                ) from exc
            try:
                await self._gateway_server.start()
            except Exception as exc:
                raise AgentRuntimeHostError(
                    "Agent runtime host did not start.",
                    code="runtime_gateway_listener_start_failed",
                    phase="gateway_listener_start",
                ) from exc
            try:
                await self._mcp_server.start()
            except Exception as exc:
                raise AgentRuntimeHostError(
                    "Agent runtime host did not start.",
                    code="runtime_mcp_listener_start_failed",
                    phase="mcp_listener_start",
                ) from exc
            try:
                self._config_path = materialize_agent_runtime_config(
                    component,
                    state_root=self._state_root,
                    gateway_port=self.gateway_port,
                    mcp_port=self.mcp_port,
                )
            except Exception as exc:
                raise AgentRuntimeHostError(
                    "Agent runtime host did not start.",
                    code="runtime_config_materialization_failed",
                    phase="config_materialization",
                ) from exc
            try:
                process_config = AgentRuntimeProcessConfig(
                    executable=component.executable,
                    state_root=self._state_root,
                    capability=self._capability,
                    runtime_instance_id=self._runtime_instance_id,
                    system_secret_values=(
                        self._capability,
                        *self._system_secret_values,
                    ),
                    job_object_enabled=self._job_object_enabled,
                )
                self._process = self._process_factory(process_config)
                await self._process.initialize()
            except Exception as exc:
                raise AgentRuntimeHostError(
                    "Agent runtime host did not start.",
                    code="runtime_process_initialize_failed",
                    phase="process_initialize",
                ) from exc
            self._state = _HostState.RUNNING
            return self._process
        except asyncio.CancelledError:
            await self._close_resources(suppress_errors=True)
            self._state = _HostState.FAILED
            raise
        except AgentRuntimeHostError:
            await self._close_resources(suppress_errors=True)
            self._state = _HostState.FAILED
            raise
        except Exception as exc:
            await self._close_resources(suppress_errors=True)
            self._state = _HostState.FAILED
            raise AgentRuntimeHostError(
                "Agent runtime host did not start.",
                code="runtime_host_start_failed",
                phase="unknown",
            ) from exc

    async def close(self) -> None:
        if self._state in {_HostState.CLOSED, _HostState.FAILED}:
            return
        if self._state is _HostState.NEW:
            self._state = _HostState.CLOSED
            return
        self._state = _HostState.CLOSING
        try:
            await self._close_resources(suppress_errors=False)
        finally:
            self._state = _HostState.CLOSED

    async def wait_listener_failure(self) -> str:
        if self._state is not _HostState.RUNNING:
            raise AgentRuntimeHostError("Agent runtime host is not running.")
        gateway_waiter = asyncio.create_task(
            self._gateway_server.wait_stopped(),
            name=f"traceusb-gateway-watch-{self._run_id}",
        )
        mcp_waiter = asyncio.create_task(
            self._mcp_server.wait_stopped(),
            name=f"traceusb-mcp-watch-{self._run_id}",
        )
        waiters = {
            gateway_waiter: "gateway",
            mcp_waiter: "mcp",
        }
        try:
            done, _pending = await asyncio.wait(
                waiters,
                return_when=asyncio.FIRST_COMPLETED,
            )
            stopped = gateway_waiter if gateway_waiter in done else mcp_waiter
            service = waiters[stopped]
            try:
                await stopped
            except asyncio.CancelledError:
                raise
            except Exception:
                # The listener stopping is the authority. The Turn driver maps it
                # to a fixed durable error and never persists Uvicorn internals.
                pass
            return service
        finally:
            for waiter in waiters:
                if not waiter.done():
                    waiter.cancel()
            await asyncio.gather(*waiters, return_exceptions=True)

    async def _close_resources(self, *, suppress_errors: bool) -> None:
        failures: list[BaseException] = []
        if self._process is not None:
            try:
                await self._process.close()
            except BaseException as exc:
                failures.append(exc)
        for server in (self._mcp_server, self._gateway_server):
            try:
                await server.close()
            except BaseException as exc:
                failures.append(exc)
        if failures and not suppress_errors:
            raise AgentRuntimeHostError("Agent runtime host cleanup failed.") from failures[0]


__all__ = [
    "AgentRuntimeHost",
    "AgentRuntimeHostError",
    "HostRuntimeProcessPort",
    "LOOPBACK_HOST",
    "LoopbackASGIServer",
    "RuntimeProcessFactory",
]
