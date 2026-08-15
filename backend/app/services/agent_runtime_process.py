from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, cast

from app.application.agent_runtime import (
    MAX_RUNTIME_IDENTIFIER_CHARS,
    MAX_RUNTIME_TEXT_CHARS,
    ProcessExited,
    ProtocolError,
    RuntimeEvent,
    RuntimeMessageKind,
    RuntimeProtocolFailure,
    RuntimeThreadRef,
    RuntimeTurnRef,
    classify_runtime_message,
    parse_runtime_notification,
    redact_runtime_secrets,
)
from app.core.io_paths import io_path


DEFAULT_MAX_JSONL_BYTES: Final = 1_048_576
DEFAULT_MAX_STDERR_BYTES: Final = 16_000
DEFAULT_REQUEST_TIMEOUT_SECONDS: Final = 30.0
DEFAULT_SHUTDOWN_TIMEOUT_SECONDS: Final = 5.0
_STDERR_BASE_SECRET_CONTEXT_BYTES: Final = 16 * 1024
_STDERR_MAX_SECRET_CONTEXT_BYTES: Final = 32 * 1024
_STDERR_SECRET_CONTEXT_MARGIN_BYTES: Final = 512

_HOST_ENV_ALLOWLIST: Final = frozenset(
    {
        "APPDATA",
        "COMSPEC",
        "LOCALAPPDATA",
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "WINDIR",
    }
)
_EVENT_STREAM_END: Final = object()


@dataclass(frozen=True, slots=True)
class AgentRuntimeProcessConfig:
    executable: Path
    state_root: Path
    capability: str = field(repr=False)
    runtime_instance_id: str
    arguments: tuple[str, ...] = ("--listen", "stdio://", "--strict-config")
    client_name: str = "traceusb_backend"
    client_title: str = "TraceUSB Backend"
    client_version: str = "0.1.0"
    request_timeout_seconds: float = DEFAULT_REQUEST_TIMEOUT_SECONDS
    shutdown_timeout_seconds: float = DEFAULT_SHUTDOWN_TIMEOUT_SECONDS
    max_jsonl_bytes: int = DEFAULT_MAX_JSONL_BYTES
    max_stderr_bytes: int = DEFAULT_MAX_STDERR_BYTES
    job_object_enabled: bool | None = None
    system_secret_values: tuple[str, ...] = field(default=(), repr=False)

    def __post_init__(self) -> None:
        executable = Path(self.executable).resolve()
        state_root = Path(self.state_root).resolve()
        object.__setattr__(self, "executable", executable)
        object.__setattr__(self, "state_root", state_root)
        object.__setattr__(self, "arguments", tuple(str(item) for item in self.arguments))

        if (
            not self.capability
            or len(self.capability) > 4_096
            or _contains_control(self.capability)
        ):
            raise ValueError("Runtime capability is invalid.")
        _validate_identifier(self.runtime_instance_id, "runtime_instance_id")
        _validate_identifier(self.client_name, "client_name")
        _validate_identifier(self.client_title, "client_title")
        _validate_identifier(self.client_version, "client_version")
        if not math.isfinite(self.request_timeout_seconds) or self.request_timeout_seconds <= 0:
            raise ValueError("request_timeout_seconds must be positive and finite.")
        if not math.isfinite(self.shutdown_timeout_seconds) or self.shutdown_timeout_seconds <= 0:
            raise ValueError("shutdown_timeout_seconds must be positive and finite.")
        if self.max_jsonl_bytes < 128 or self.max_jsonl_bytes > 16 * 1024 * 1024:
            raise ValueError("max_jsonl_bytes is outside the supported range.")
        if self.max_stderr_bytes < 128 or self.max_stderr_bytes > MAX_RUNTIME_TEXT_CHARS:
            raise ValueError("max_stderr_bytes is outside the supported range.")
        if any(type(item) is not str or not item for item in self.arguments):
            raise ValueError("Runtime arguments must be non-empty strings.")
        if any(type(item) is not str for item in self.system_secret_values):
            raise ValueError("system_secret_values must contain strings.")


def build_runtime_environment(
    *,
    codex_home: Path,
    capability: str,
    runtime_instance_id: str,
    host_environment: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build the only host environment visible to the derived runtime."""

    source = os.environ if host_environment is None else host_environment
    environment = {
        key: value
        for key, value in source.items()
        if key.upper() in _HOST_ENV_ALLOWLIST and type(value) is str
    }
    environment.update(
        {
            # The pinned Runtime creates its own session rollout path below
            # CODEX_HOME.  Windows' ordinary path APIs can reject that path at
            # the MAX_PATH boundary even though the directory was created
            # successfully.  Keep the canonical path in TraceUSB state and
            # expose only the I/O-safe extended-length representation to the
            # child Runtime.  The Runtime strips the prefix again in protocol
            # metadata, while all host-side authority continues to use normal
            # canonical paths.
            "CODEX_HOME": str(io_path(codex_home)),
            "CODEX_EXEC_SERVER_URL": "none",
            "NO_COLOR": "1",
            "TRACEUSB_GATEWAY_CAPABILITY": capability,
            "TRACEUSB_MCP_CAPABILITY": capability,
            "TRACEUSB_MCP_RUNTIME_INSTANCE_ID": runtime_instance_id,
        }
    )
    return environment


class AgentRuntimeProcess:
    """Strict async supervisor for the pinned Codex app-server stdio surface."""

    def __init__(self, config: AgentRuntimeProcessConfig):
        self._config = config
        self._process: asyncio.subprocess.Process | None = None
        self._stdin_lock = asyncio.Lock()
        self._fatal_lock = asyncio.Lock()
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._next_request_id = 1
        self._events_queue: asyncio.Queue[RuntimeEvent | object] = asyncio.Queue()
        self._events_claimed = False
        self._initialized = False
        self._closing_expected = False
        self._fatal_failure: RuntimeProtocolFailure | None = None
        self._stdout_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._monitor_task: asyncio.Task[None] | None = None
        self._stderr_tail = bytearray()
        self._job: _WindowsJobObject | None = None

        host_minimax_key = os.environ.get("MiniMax_API_KEY", "")
        secrets = {
            config.capability,
            host_minimax_key,
            *config.system_secret_values,
        }
        self._secret_values = tuple(
            sorted((item for item in secrets if item), key=len, reverse=True)
        )
        longest_secret_bytes = max(
            (len(item.encode("utf-8")) for item in self._secret_values),
            default=0,
        )
        self._stderr_fail_closed = (
            longest_secret_bytes > _STDERR_MAX_SECRET_CONTEXT_BYTES
        )
        secret_context_bytes = max(
            _STDERR_BASE_SECRET_CONTEXT_BYTES,
            min(longest_secret_bytes, _STDERR_MAX_SECRET_CONTEXT_BYTES)
            + _STDERR_SECRET_CONTEXT_MARGIN_BYTES,
        )
        self._stderr_capture_bytes = self._config.max_stderr_bytes + secret_context_bytes

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None else None

    @property
    def initialized(self) -> bool:
        return self._initialized and self._fatal_failure is None

    async def initialize(self) -> None:
        if self.initialized:
            return
        if self._process is not None:
            raise RuntimeProtocolFailure(
                "runtime_not_restartable",
                "A runtime process instance cannot be initialized more than once.",
            )
        await self._spawn()
        try:
            result = await self._send_request(
                "initialize",
                {
                    "clientInfo": {
                        "name": self._config.client_name,
                        "title": self._config.client_title,
                        "version": self._config.client_version,
                    },
                    "capabilities": {"experimentalApi": False},
                },
            )
            _require_mapping(result, "initialize result")
            await self._send_notification("initialized")
            self._initialized = True
        except BaseException:
            await self._emit_fatal(
                "runtime_initialize_failed",
                "Runtime initialization did not complete.",
                terminate=True,
            )
            raise

    async def start_thread(
        self,
        *,
        model: str,
        model_provider: str,
        base_instructions: str,
        developer_instructions: str = "",
        ephemeral: bool = False,
    ) -> RuntimeThreadRef:
        self._require_ready()
        _validate_identifier(model, "model")
        _validate_identifier(model_provider, "model_provider")
        _validate_text(base_instructions, "base_instructions", allow_empty=False)
        _validate_text(developer_instructions, "developer_instructions", allow_empty=True)
        if type(ephemeral) is not bool:
            raise ValueError("ephemeral must be a boolean.")

        params: dict[str, Any] = {
            "model": model,
            "modelProvider": model_provider,
            "cwd": str(self._config.state_root),
            "approvalPolicy": "never",
            "sandbox": "read-only",
            "ephemeral": ephemeral,
            "baseInstructions": base_instructions,
        }
        if developer_instructions:
            params["developerInstructions"] = developer_instructions
        result = _require_mapping(await self._send_request("thread/start", params), "thread/start")
        thread = _require_mapping(result.get("thread"), "thread/start thread")
        thread_id = _require_identifier(thread.get("id"), "thread/start thread id")
        return RuntimeThreadRef(thread_id=thread_id)

    async def start_turn(
        self,
        thread_id: str,
        user_message: str,
        *,
        client_user_message_id: str | None = None,
    ) -> RuntimeTurnRef:
        self._require_ready()
        _validate_identifier(thread_id, "thread_id")
        _validate_text(user_message, "user_message", allow_empty=False)
        params: dict[str, Any] = {
            "threadId": thread_id,
            "input": [
                {
                    "type": "text",
                    "text": user_message,
                    "textElements": [],
                }
            ],
        }
        if client_user_message_id is not None:
            _validate_identifier(client_user_message_id, "client_user_message_id")
            params["clientUserMessageId"] = client_user_message_id
        result = _require_mapping(await self._send_request("turn/start", params), "turn/start")
        turn = _require_mapping(result.get("turn"), "turn/start turn")
        turn_id = _require_identifier(turn.get("id"), "turn/start turn id")
        return RuntimeTurnRef(thread_id=thread_id, turn_id=turn_id)

    async def resume_thread(self, thread_id: str) -> RuntimeThreadRef:
        self._require_ready()
        _validate_identifier(thread_id, "thread_id")
        result = _require_mapping(
            await self._send_request("thread/resume", {"threadId": thread_id}),
            "thread/resume",
        )
        thread = _require_mapping(result.get("thread"), "thread/resume thread")
        resumed_id = _require_identifier(thread.get("id"), "thread/resume thread id")
        if resumed_id != thread_id:
            raise RuntimeProtocolFailure(
                "thread_resume_mismatch",
                "Runtime resumed a different thread identifier.",
            )
        return RuntimeThreadRef(thread_id=resumed_id)

    async def cancel_turn(self, thread_id: str, turn_id: str) -> None:
        self._require_ready()
        _validate_identifier(thread_id, "thread_id")
        _validate_identifier(turn_id, "turn_id")
        result = await self._send_request(
            "turn/interrupt", {"threadId": thread_id, "turnId": turn_id}
        )
        _require_mapping(result, "turn/interrupt")

    async def events(self) -> AsyncIterator[RuntimeEvent]:
        if self._events_claimed:
            raise RuntimeError("Runtime event stream already has a consumer.")
        self._events_claimed = True
        while True:
            event = await self._events_queue.get()
            if event is _EVENT_STREAM_END:
                return
            yield cast(RuntimeEvent, event)

    async def close(self) -> None:
        process = self._process
        if process is None:
            return
        # A cleanup call after a protocol/process failure must not rewrite the
        # observed exit into an operator-requested shutdown.
        if self._fatal_failure is None:
            self._closing_expected = True
        self._initialized = False
        self._fail_pending(
            RuntimeProtocolFailure("runtime_closed", "Runtime process is closing.")
        )
        if process.stdin is not None and not process.stdin.is_closing():
            process.stdin.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(
                    process.stdin.wait_closed(),
                    timeout=min(1.0, self._config.shutdown_timeout_seconds),
                )
        if self._monitor_task is not None:
            try:
                await asyncio.wait_for(
                    asyncio.shield(self._monitor_task),
                    timeout=self._config.shutdown_timeout_seconds,
                )
            except TimeoutError:
                self._terminate_process()
                try:
                    await asyncio.wait_for(
                        asyncio.shield(self._monitor_task),
                        timeout=self._config.shutdown_timeout_seconds,
                    )
                except TimeoutError:
                    self._kill_process()
                    await asyncio.wait_for(
                        asyncio.shield(self._monitor_task),
                        timeout=self._config.shutdown_timeout_seconds,
                    )
        await self._join_reader_tasks()

    async def __aenter__(self) -> AgentRuntimeProcess:
        await self.initialize()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.close()

    async def _spawn(self) -> None:
        if not self._config.executable.is_file():
            raise FileNotFoundError(f"Runtime executable not found: {self._config.executable}")
        self._config.state_root.mkdir(parents=True, exist_ok=True)
        environment = build_runtime_environment(
            codex_home=self._config.state_root,
            capability=self._config.capability,
            runtime_instance_id=self._config.runtime_instance_id,
        )
        options: dict[str, Any] = {
            "stdin": asyncio.subprocess.PIPE,
            "stdout": asyncio.subprocess.PIPE,
            "stderr": asyncio.subprocess.PIPE,
            "cwd": str(self._config.state_root),
            "env": environment,
            "limit": self._config.max_jsonl_bytes + 1,
        }
        if os.name == "nt":
            options["creationflags"] = 0x00000200  # CREATE_NEW_PROCESS_GROUP
        self._process = await asyncio.create_subprocess_exec(
            str(self._config.executable),
            *self._config.arguments,
            **options,
        )
        enabled = (
            os.name == "nt"
            if self._config.job_object_enabled is None
            else self._config.job_object_enabled
        )
        if enabled:
            if os.name != "nt":
                await self._stop_spawned_process()
                raise RuntimeError(
                    "Windows Job Object supervision is unavailable on this platform."
                )
            try:
                self._job = _WindowsJobObject(self._process.pid)
            except BaseException:
                await self._stop_spawned_process()
                raise

        self._stdout_task = asyncio.create_task(
            self._read_stdout(), name="traceusb-agent-runtime-stdout"
        )
        self._stderr_task = asyncio.create_task(
            self._read_stderr(), name="traceusb-agent-runtime-stderr"
        )
        self._monitor_task = asyncio.create_task(
            self._monitor_process(), name="traceusb-agent-runtime-monitor"
        )

    async def _send_request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._require_process()
        request_id = self._next_request_id
        self._next_request_id += 1
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[request_id] = future
        try:
            await self._write_message({"method": method, "id": request_id, "params": params})
            try:
                response = await asyncio.wait_for(
                    asyncio.shield(future),
                    timeout=self._config.request_timeout_seconds,
                )
            except TimeoutError as exc:
                failure = RuntimeProtocolFailure(
                    "runtime_request_timeout",
                    f"Runtime request {method} timed out.",
                )
                await self._emit_fatal(failure.code, failure.detail, terminate=True)
                raise failure from exc
        finally:
            self._pending.pop(request_id, None)

        if "error" in response:
            error = response["error"]
            message = error.get("message") if type(error) is dict else None
            detail = message if type(message) is str else "Runtime returned an error response."
            raise RuntimeProtocolFailure(
                "runtime_response_error",
                redact_runtime_secrets(detail, secret_values=self._secret_values),
            )
        return _require_mapping(response.get("result"), f"{method} result")

    async def _send_notification(self, method: str, params: dict[str, Any] | None = None) -> None:
        message: dict[str, Any] = {"method": method}
        if params is not None:
            message["params"] = params
        await self._write_message(message)

    async def _write_message(self, message: dict[str, Any]) -> None:
        process = self._require_process()
        if self._fatal_failure is not None:
            raise self._fatal_failure
        data = (
            json.dumps(
                message,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
            + b"\n"
        )
        if len(data) - 1 > self._config.max_jsonl_bytes:
            failure = RuntimeProtocolFailure(
                "runtime_request_oversized", "Runtime request exceeds the JSONL byte limit."
            )
            await self._emit_fatal(failure.code, failure.detail, terminate=True)
            raise failure
        if process.stdin is None or process.stdin.is_closing():
            raise RuntimeProtocolFailure("runtime_stdin_closed", "Runtime stdin is closed.")
        async with self._stdin_lock:
            process.stdin.write(data)
            try:
                await asyncio.wait_for(
                    process.stdin.drain(),
                    timeout=self._config.request_timeout_seconds,
                )
            except TimeoutError as exc:
                failure = RuntimeProtocolFailure(
                    "runtime_stdin_timeout", "Runtime stdin did not accept the request."
                )
                await self._emit_fatal(failure.code, failure.detail, terminate=True)
                raise failure from exc
            except (BrokenPipeError, ConnectionResetError) as exc:
                failure = RuntimeProtocolFailure(
                    "runtime_stdin_closed", "Runtime stdin closed while writing."
                )
                await self._emit_fatal(failure.code, failure.detail, terminate=True)
                raise failure from exc

    async def _read_stdout(self) -> None:
        process = self._require_process()
        assert process.stdout is not None
        while True:
            try:
                raw = await process.stdout.readuntil(b"\n")
            except asyncio.LimitOverrunError:
                await self._emit_fatal(
                    "runtime_jsonl_oversized",
                    "Runtime emitted a JSONL record above the byte limit.",
                    terminate=True,
                )
                await self._drain_stdout_after_fatal(process.stdout)
                return
            except asyncio.IncompleteReadError as exc:
                if exc.partial:
                    code = (
                        "runtime_jsonl_oversized"
                        if len(exc.partial) > self._config.max_jsonl_bytes
                        else "runtime_jsonl_partial_eof"
                    )
                    await self._emit_fatal(
                        code,
                        "Runtime stdout ended inside a JSONL record.",
                        terminate=True,
                    )
                    return
                if self._closing_expected:
                    return
                try:
                    await asyncio.wait_for(
                        asyncio.shield(process.wait()), timeout=0.05
                    )
                except TimeoutError:
                    await self._emit_fatal(
                        "runtime_stdout_eof",
                        "Runtime stdout closed while the process was still active.",
                        terminate=True,
                    )
                return
            except ValueError:
                await self._emit_fatal(
                    "runtime_jsonl_oversized",
                    "Runtime emitted a JSONL record above the byte limit.",
                    terminate=True,
                )
                await self._drain_stdout_after_fatal(process.stdout)
                return
            except (ConnectionError, OSError):
                await self._emit_fatal(
                    "runtime_stdout_read",
                    "Runtime stdout could not be read.",
                    terminate=True,
                )
                return

            if len(raw) - 1 > self._config.max_jsonl_bytes:
                await self._emit_fatal(
                    "runtime_jsonl_oversized",
                    "Runtime emitted a JSONL record above the byte limit.",
                    terminate=True,
                )
                await self._drain_stdout_after_fatal(process.stdout)
                return
            body = raw[:-1]
            if body.endswith(b"\r"):
                body = body[:-1]
            try:
                text = body.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                await self._emit_fatal(
                    "runtime_jsonl_utf8",
                    "Runtime emitted non-UTF-8 JSONL bytes.",
                    terminate=True,
                )
                return
            try:
                payload = _strict_json_loads(text)
                envelope = classify_runtime_message(payload)
                if envelope.kind is RuntimeMessageKind.RESPONSE:
                    self._accept_response(envelope.payload)
                    continue
                if envelope.kind is RuntimeMessageKind.REQUEST:
                    raise RuntimeProtocolFailure(
                        "runtime_request_unsupported",
                        "Runtime issued an unsupported server request.",
                    )
                event = parse_runtime_notification(
                    envelope.payload, secret_values=self._secret_values
                )
                if event is not None:
                    await self._events_queue.put(event)
            except RuntimeProtocolFailure as exc:
                await self._emit_fatal(exc.code, exc.detail, terminate=True)
                return
            except Exception as exc:  # noqa: BLE001 - untrusted protocol boundary
                await self._emit_fatal(
                    "runtime_wire_invalid",
                    f"Runtime JSONL message failed bounded validation: {type(exc).__name__}.",
                    terminate=True,
                )
                return

    async def _read_stderr(self) -> None:
        process = self._require_process()
        assert process.stderr is not None
        while True:
            try:
                chunk = await process.stderr.read(4_096)
            except (ConnectionError, OSError):
                return
            if not chunk:
                return
            self._stderr_tail.extend(chunk)
            excess = len(self._stderr_tail) - self._stderr_capture_bytes
            if excess > 0:
                del self._stderr_tail[:excess]

    async def _drain_stdout_after_fatal(self, stream: asyncio.StreamReader) -> None:
        # On Windows, Process.wait() can remain pending until redirected pipe
        # data is consumed. LimitOverrunError deliberately leaves the bytes in
        # StreamReader, so discard them in fixed-size chunks after terminating
        # the untrusted runtime. No discarded bytes enter logs or events.
        async def drain() -> None:
            while True:
                chunk = await stream.read(4_096)
                if not chunk:
                    return

        try:
            await asyncio.wait_for(
                drain(), timeout=self._config.shutdown_timeout_seconds
            )
        except TimeoutError:
            self._kill_process()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    drain(), timeout=self._config.shutdown_timeout_seconds
                )

    async def _monitor_process(self) -> None:
        process = self._require_process()
        return_code = await process.wait()
        # Process.wait() only proves the child has exited. Buffered stdout may
        # still be queued in StreamReader while _read_stdout() is projecting
        # the final Tool/Turn events. Drain both readers before publishing the
        # terminal ProcessExited event and the event-stream sentinel so a
        # consumer cannot silently miss the tail of a completed turn.
        await self._join_reader_tasks()
        self._close_job()
        stderr_tail = self._safe_stderr_tail()
        if not self._closing_expected and self._fatal_failure is None:
            if return_code != 0:
                detail = f"Runtime exited with code {return_code}."
                if stderr_tail:
                    detail += f" stderr: {stderr_tail}"
                await self._emit_fatal(
                    "runtime_exit_nonzero", detail, terminate=False
                )
            else:
                await self._emit_fatal(
                    "runtime_stdout_eof",
                    "Runtime exited before an expected shutdown.",
                    terminate=False,
                )
        await self._events_queue.put(
            ProcessExited(
                return_code=return_code,
                expected=self._closing_expected,
                stderr_tail=stderr_tail,
            )
        )
        await self._events_queue.put(_EVENT_STREAM_END)

    def _accept_response(self, payload: dict[str, Any]) -> None:
        request_id = payload.get("id")
        if type(request_id) is not int:
            raise RuntimeProtocolFailure(
                "runtime_response_id", "Runtime response id must be an integer."
            )
        future = self._pending.get(request_id)
        if future is None or future.done():
            raise RuntimeProtocolFailure(
                "runtime_response_unmatched", "Runtime response id is not pending."
            )
        future.set_result(payload)

    async def _emit_fatal(self, code: str, detail: str, *, terminate: bool) -> None:
        async with self._fatal_lock:
            if self._fatal_failure is not None:
                if terminate:
                    self._terminate_process()
                return
            safe_detail = redact_runtime_secrets(
                detail, secret_values=self._secret_values
            )
            failure = RuntimeProtocolFailure(code, safe_detail)
            self._fatal_failure = failure
            self._initialized = False
            self._fail_pending(failure)
            await self._events_queue.put(
                ProtocolError(code=code, detail=safe_detail, fatal=True)
            )
            if terminate:
                self._terminate_process()

    def _fail_pending(self, failure: RuntimeProtocolFailure) -> None:
        for future in tuple(self._pending.values()):
            if not future.done():
                future.set_exception(failure)

    def _terminate_process(self) -> None:
        process = self._process
        if process is None or process.returncode is not None:
            self._close_job()
            return
        if self._job is not None:
            self._close_job()
            return
        with contextlib.suppress(ProcessLookupError):
            process.terminate()

    async def _stop_spawned_process(self) -> None:
        process = self._require_process()
        self._terminate_process()
        try:
            await asyncio.wait_for(
                asyncio.shield(process.wait()),
                timeout=self._config.shutdown_timeout_seconds,
            )
        except TimeoutError:
            self._kill_process()
            await asyncio.wait_for(
                asyncio.shield(process.wait()),
                timeout=self._config.shutdown_timeout_seconds,
            )

    def _kill_process(self) -> None:
        process = self._process
        if process is None or process.returncode is not None:
            self._close_job()
            return
        self._close_job()
        with contextlib.suppress(ProcessLookupError):
            process.kill()

    def _close_job(self) -> None:
        if self._job is not None:
            self._job.close()
            self._job = None

    async def _join_reader_tasks(self) -> None:
        tasks = [task for task in (self._stdout_task, self._stderr_task) if task is not None]
        if tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*tasks, return_exceptions=True),
                    timeout=self._config.shutdown_timeout_seconds,
                )
            except TimeoutError:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    def _safe_stderr_tail(self) -> str:
        raw = bytes(self._stderr_tail)
        if raw and self._stderr_fail_closed:
            return "[secret]"
        text = raw.decode("utf-8", errors="replace")
        safe = redact_runtime_secrets(text, secret_values=self._secret_values)
        return _utf8_tail(safe, self._config.max_stderr_bytes)

    def _require_process(self) -> asyncio.subprocess.Process:
        if self._process is None:
            raise RuntimeProtocolFailure("runtime_not_started", "Runtime process is not started.")
        return self._process

    def _require_ready(self) -> None:
        if self._fatal_failure is not None:
            raise self._fatal_failure
        if not self._initialized:
            raise RuntimeProtocolFailure(
                "runtime_not_initialized", "Runtime process is not initialized."
            )


class _DuplicateJsonKey(ValueError):
    pass


def _strict_json_loads(text: str) -> Any:
    def pairs_hook(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise _DuplicateJsonKey("Duplicate JSON object key.")
            result[key] = value
        return result

    def reject_constant(_value: str) -> None:
        raise ValueError("Non-finite JSON number.")

    try:
        value = json.loads(
            text,
            object_pairs_hook=pairs_hook,
            parse_constant=reject_constant,
        )
    except (json.JSONDecodeError, UnicodeError, _DuplicateJsonKey, ValueError) as exc:
        raise RuntimeProtocolFailure(
            "runtime_jsonl_malformed", "Runtime emitted malformed JSONL."
        ) from exc
    _reject_non_finite(value)
    return value


def _reject_non_finite(value: Any) -> None:
    if type(value) is float and not math.isfinite(value):
        raise RuntimeProtocolFailure(
            "runtime_jsonl_malformed", "Runtime emitted a non-finite JSON number."
        )
    if type(value) is list:
        for item in value:
            _reject_non_finite(item)
    elif type(value) is dict:
        for item in value.values():
            _reject_non_finite(item)


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if type(value) is not dict:
        raise RuntimeProtocolFailure("runtime_response_shape", f"Invalid {label} object.")
    return value


def _require_identifier(value: Any, label: str) -> str:
    if type(value) is not str:
        raise RuntimeProtocolFailure("runtime_response_shape", f"Invalid {label}.")
    try:
        _validate_identifier(value, label)
    except ValueError as exc:
        raise RuntimeProtocolFailure(
            "runtime_response_shape", f"Invalid {label}."
        ) from exc
    return value


def _validate_identifier(value: str, label: str) -> None:
    if (
        type(value) is not str
        or not value
        or len(value) > MAX_RUNTIME_IDENTIFIER_CHARS
        or _contains_control(value)
    ):
        raise ValueError(f"{label} is invalid.")


def _validate_text(value: str, label: str, *, allow_empty: bool) -> None:
    if (
        type(value) is not str
        or (not allow_empty and not value)
        or len(value) > MAX_RUNTIME_TEXT_CHARS
        or "\x00" in value
    ):
        raise ValueError(f"{label} is invalid.")


def _contains_control(value: str) -> bool:
    return any(character in value for character in ("\x00", "\r", "\n"))


def _utf8_tail(value: str, max_bytes: int) -> str:
    encoded = value.encode("utf-8")
    if len(encoded) <= max_bytes:
        return value
    tail = encoded[-max_bytes:].decode("utf-8", errors="replace")
    while len(tail.encode("utf-8")) > max_bytes:
        tail = tail[1:]
    return tail


class _WindowsJobObject:
    """KILL_ON_JOB_CLOSE wrapper with optional process/job commit ceilings."""

    def __init__(
        self,
        pid: int,
        *,
        process_memory_limit_bytes: int | None = None,
        job_memory_limit_bytes: int | None = None,
    ):
        import ctypes
        from ctypes import wintypes

        for value, label in (
            (process_memory_limit_bytes, "process_memory_limit_bytes"),
            (job_memory_limit_bytes, "job_memory_limit_bytes"),
        ):
            if value is not None and (type(value) is not int or value <= 0):
                raise ValueError(f"{label} must be a positive integer.")

        class IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class BasicLimitInformation(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class ExtendedLimitInformation(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimitInformation),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._kernel32 = kernel32
        self._handle = handle
        try:
            information = ExtendedLimitInformation()
            limit_flags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if process_memory_limit_bytes is not None:
                limit_flags |= 0x00000100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
                information.ProcessMemoryLimit = process_memory_limit_bytes
            if job_memory_limit_bytes is not None:
                limit_flags |= 0x00000200  # JOB_OBJECT_LIMIT_JOB_MEMORY
                information.JobMemoryLimit = job_memory_limit_bytes
            information.BasicLimitInformation.LimitFlags = limit_flags
            if not kernel32.SetInformationJobObject(
                handle, 9, ctypes.byref(information), ctypes.sizeof(information)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            process_handle = kernel32.OpenProcess(0x0101, False, pid)
            if not process_handle:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                if not kernel32.AssignProcessToJobObject(handle, process_handle):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                kernel32.CloseHandle(process_handle)
        except BaseException:
            self.close()
            raise

    def terminate(self, exit_code: int = 1) -> None:
        handle = getattr(self, "_handle", None)
        if handle and not self._kernel32.TerminateJobObject(handle, exit_code):
            import ctypes

            raise ctypes.WinError(ctypes.get_last_error())

    def close(self) -> None:
        handle = getattr(self, "_handle", None)
        if handle:
            self._kernel32.CloseHandle(handle)
            self._handle = None


CodexAgentRuntimeProcess = AgentRuntimeProcess


__all__ = [
    "AgentRuntimeProcess",
    "AgentRuntimeProcessConfig",
    "CodexAgentRuntimeProcess",
    "DEFAULT_MAX_JSONL_BYTES",
    "DEFAULT_MAX_STDERR_BYTES",
    "build_runtime_environment",
]
