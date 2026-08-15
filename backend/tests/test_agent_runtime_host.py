from __future__ import annotations

import asyncio
from hashlib import sha256
import json
from pathlib import Path
import socket

from fastapi import FastAPI
import httpx
import pytest

from app.core.paths import RuntimePaths
from app.services.agent_runtime_config import agent_runtime_state_root
from app.services.agent_runtime_host import (
    AgentRuntimeHost,
    AgentRuntimeHostError,
    LoopbackASGIServer,
)
from app.services.agent_runtime_process import AgentRuntimeProcessConfig
from app.services.cases import create_case_workspace


COMMIT = "b24aa20107f365a1d0f06de9e0b28df5c516c7dd"
CASE_ID = "CASE-20260718-HOST"
RUN_ID = "AGRUN-0123456789abcdef0123456789abcdef"


class FakeRuntimeProcess:
    def __init__(self, config: AgentRuntimeProcessConfig, *, fail_initialize=False):
        self.config = config
        self.fail_initialize = fail_initialize
        self.initialized = False
        self.closed = False

    async def initialize(self) -> None:
        if self.fail_initialize:
            raise RuntimeError("synthetic initialize failure")
        self.initialized = True

    async def close(self) -> None:
        self.closed = True


def _sha(data: bytes) -> str:
    return sha256(data).hexdigest()


def _runtime_home(tmp_path: Path) -> RuntimePaths:
    runtime = RuntimePaths.from_home(tmp_path)
    create_case_workspace(runtime, CASE_ID, "Runtime Host", "TraceUSB Lab")
    root = tmp_path / "runtime" / "agent"
    component = root / COMMIT
    config_dir = root / "config"
    component.mkdir(parents=True)
    config_dir.mkdir(parents=True)
    binary = component / "traceusb-agent-runtime.exe"
    template = config_dir / "traceusb-runtime.toml"
    binary_bytes = b"synthetic-agent-runtime"
    template_bytes = (
        b'model = "traceusb-runtime-probe"\n'
        b'model_provider = "traceusb_gateway"\n'
        b'[model_providers.traceusb_gateway]\n'
        b'base_url = "http://127.0.0.1:{TRACEUSB_GATEWAY_PORT}/v1"\n'
        b'wire_api = "responses"\n'
        b'requires_openai_auth = false\n'
    )
    binary.write_bytes(binary_bytes)
    template.write_bytes(template_bytes)
    (root / "codex-source.lock.json").write_text(
        json.dumps(
            {
                "schema_version": "traceusb.codex_source_lock.v1",
                "repository": "https://github.com/openai/codex",
                "commit": COMMIT,
                "license": "Apache-2.0",
                "build_component": "traceusb-agent-runtime",
                "release_artifacts": {
                    "runtime_binary_sha256": _sha(binary_bytes),
                    "runtime_config_sha256": _sha(template_bytes),
                },
            }
        ),
        encoding="utf-8",
    )
    return runtime


def _app(name: str) -> FastAPI:
    app = FastAPI()

    @app.get("/health")
    async def health():
        return {"service": name}

    return app


def _port_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.2)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def test_loopback_asgi_server_uses_os_ephemeral_port_and_closes():
    async def exercise():
        server = LoopbackASGIServer(_app("standalone"))
        await server.start()
        async with httpx.AsyncClient() as client:
            response = await client.get(f"http://127.0.0.1:{server.port}/health")
        port = server.port
        await server.close()
        await server.close()
        return response, port

    response, port = asyncio.run(exercise())

    assert response.status_code == 200
    assert response.json() == {"service": "standalone"}
    assert 1 <= port <= 65535
    assert _port_closed(port)


def test_runtime_host_starts_two_bound_listeners_and_materializes_config(
    tmp_path: Path,
):
    runtime = _runtime_home(tmp_path)
    processes: list[FakeRuntimeProcess] = []

    def factory(config: AgentRuntimeProcessConfig):
        process = FakeRuntimeProcess(config)
        processes.append(process)
        return process

    async def exercise():
        host = AgentRuntimeHost(
            runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
            runtime_instance_id="runtime-host-test",
            capability="synthetic-host-capability",
            gateway_app=_app("gateway"),
            mcp_app=_app("mcp"),
            process_factory=factory,
        )
        process = await host.start()
        async with httpx.AsyncClient() as client:
            gateway = await client.get(
                f"http://127.0.0.1:{host.gateway_port}/health"
            )
            mcp = await client.get(f"http://127.0.0.1:{host.mcp_port}/health")
        config_text = host.config_path.read_text(encoding="utf-8")
        state_root = host.state_root
        ports = (host.gateway_port, host.mcp_port)
        await host.close()
        return process, gateway, mcp, config_text, state_root, ports

    process, gateway, mcp, config_text, state_root, ports = asyncio.run(exercise())

    assert process is processes[0]
    assert process.initialized is True
    assert process.closed is True
    assert gateway.json() == {"service": "gateway"}
    assert mcp.json() == {"service": "mcp"}
    assert ports[0] != ports[1]
    assert f"127.0.0.1:{ports[0]}/v1" in config_text
    assert f"127.0.0.1:{ports[1]}/internal/agent/mcp" in config_text
    assert "synthetic-host-capability" not in config_text
    assert state_root == agent_runtime_state_root(runtime, CASE_ID, RUN_ID)
    assert processes[0].config.state_root == state_root
    assert processes[0].config.capability == "synthetic-host-capability"
    assert all(_port_closed(port) for port in ports)


def test_runtime_host_cleans_listeners_when_process_initialize_fails(tmp_path: Path):
    runtime = _runtime_home(tmp_path)
    process: FakeRuntimeProcess | None = None

    def factory(config: AgentRuntimeProcessConfig):
        nonlocal process
        process = FakeRuntimeProcess(config, fail_initialize=True)
        return process

    async def exercise():
        host = AgentRuntimeHost(
            runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
            runtime_instance_id="runtime-host-test",
            capability="synthetic-host-capability",
            gateway_app=_app("gateway"),
            mcp_app=_app("mcp"),
            process_factory=factory,
        )
        with pytest.raises(AgentRuntimeHostError, match="did not start") as exc_info:
            await host.start()
        return host.gateway_port, host.mcp_port, exc_info.value.code, exc_info.value.phase

    gateway_port, mcp_port, error_code, phase = asyncio.run(exercise())

    assert process is not None and process.closed is True
    assert error_code == "runtime_process_initialize_failed"
    assert phase == "process_initialize"
    assert _port_closed(gateway_port)
    assert _port_closed(mcp_port)


def test_runtime_host_cannot_restart_after_close(tmp_path: Path):
    runtime = _runtime_home(tmp_path)

    async def exercise():
        host = AgentRuntimeHost(
            runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
            runtime_instance_id="runtime-host-test",
            capability="synthetic-host-capability",
            gateway_app=_app("gateway"),
            mcp_app=_app("mcp"),
            process_factory=FakeRuntimeProcess,
        )
        await host.start()
        await host.close()
        with pytest.raises(AgentRuntimeHostError, match="cannot be restarted"):
            await host.start()

    asyncio.run(exercise())


@pytest.mark.parametrize("service", ["gateway", "mcp"])
def test_runtime_host_reports_listener_stopping_while_running(
    tmp_path: Path,
    service: str,
):
    runtime = _runtime_home(tmp_path)

    async def exercise():
        host = AgentRuntimeHost(
            runtime,
            case_id=CASE_ID,
            run_id=RUN_ID,
            runtime_instance_id="runtime-host-test",
            capability="synthetic-host-capability",
            gateway_app=_app("gateway"),
            mcp_app=_app("mcp"),
            process_factory=FakeRuntimeProcess,
        )
        await host.start()
        watcher = asyncio.create_task(host.wait_listener_failure())
        await getattr(host, f"_{service}_server").close()
        stopped = await asyncio.wait_for(watcher, timeout=1.0)
        await host.close()
        return stopped

    assert asyncio.run(exercise()) == service
