from __future__ import annotations

import json
import os
from threading import Lock
from typing import Any, AsyncIterator, Iterable, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError


TEST_CODEX_PROVIDER_SCRIPT_ENV = "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT"
TEST_CODEX_PROVIDER_SCHEMA_VERSION = "traceusb.test_codex_provider_script.v1"
MAX_TEST_PROVIDER_SCRIPT_BYTES = 64 * 1024
MAX_TEST_PROVIDER_STEPS = 10


class CodexTestProviderScriptInvalid(ValueError):
    pass


class _ToolStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["tool"]
    tool_name: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    call_id: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    arguments: dict[str, Any]


class _ToolBatchCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    call_id: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    arguments: dict[str, Any]


class _ToolBatchStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["tool_batch"]
    calls: list[_ToolBatchCall] = Field(min_length=2, max_length=2)


class _TextStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["text"]
    text: str = Field(min_length=1, max_length=16_000)


_STEP_ADAPTER = TypeAdapter(_ToolStep | _ToolBatchStep | _TextStep)


class _Script(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["traceusb.test_codex_provider_script.v1"]
    required_request_text: str = Field(min_length=1, max_length=2_000)
    steps: list[dict[str, Any]] = Field(
        min_length=1,
        max_length=MAX_TEST_PROVIDER_STEPS,
    )


class ScriptedCodexTestProvider:
    """Closed, explicit synthetic provider used only by packaged smoke tests.

    Normal TraceUSB startup never forwards this environment value. The provider
    validates the real translated MiniMax request and emits Anthropic-compatible
    stream events; it does not replace the Codex Runtime, Gateway, MCP bridge, or
    durable investigation writers.
    """

    def __init__(
        self,
        script: _Script,
        steps: tuple[_ToolStep | _ToolBatchStep | _TextStep, ...],
    ):
        self._script = script
        self._steps = steps
        self._index = 0
        self._lock = Lock()

    @classmethod
    def from_environment(
        cls,
        environment: Mapping[str, str] | None = None,
        *,
        secret_values: Iterable[str] = (),
    ) -> ScriptedCodexTestProvider | None:
        source = os.environ if environment is None else environment
        raw = source.get(TEST_CODEX_PROVIDER_SCRIPT_ENV)
        if raw is None:
            return None
        if type(raw) is not str or not raw:
            raise CodexTestProviderScriptInvalid(
                "Test Codex provider script is empty."
            )
        if len(raw.encode("utf-8")) > MAX_TEST_PROVIDER_SCRIPT_BYTES:
            raise CodexTestProviderScriptInvalid(
                "Test Codex provider script exceeds the size limit."
            )
        if "MiniMax_API_KEY" in raw or any(
            value and value in raw for value in secret_values
        ):
            raise CodexTestProviderScriptInvalid(
                "Test Codex provider script contains a protected secret."
            )
        try:
            payload = json.loads(raw)
            script = _Script.model_validate(payload)
            steps = tuple(_STEP_ADAPTER.validate_python(item) for item in script.steps)
        except (json.JSONDecodeError, ValidationError, TypeError):
            raise CodexTestProviderScriptInvalid(
                "Test Codex provider script is invalid."
            ) from None
        if not isinstance(steps[-1], _TextStep):
            raise CodexTestProviderScriptInvalid(
                "Test Codex provider script must end with a text step."
            )
        call_ids = [
            call_id
            for step in steps
            for call_id in _step_tool_call_ids(step)
        ]
        if len(call_ids) != len(set(call_ids)):
            raise CodexTestProviderScriptInvalid(
                "Test Codex provider call IDs must be unique."
            )
        return cls(script, steps)

    async def stream(
        self,
        payload: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        with self._lock:
            if self._index >= len(self._steps):
                raise CodexTestProviderScriptInvalid(
                    "Test Codex provider received an unexpected extra request."
                )
            step_index = self._index
            step = self._steps[step_index]
            self._index += 1

        _validate_request_text(payload, self._script.required_request_text)
        if step_index:
            previous = self._steps[step_index - 1]
            for call_id in _step_tool_call_ids(previous):
                _validate_tool_result(payload, call_id)

        message_id = f"msg_traceusb_test_{step_index + 1}"
        yield {
            "type": "message_start",
            "message": {
                "id": message_id,
                "type": "message",
                "role": "assistant",
                "content": [],
                "usage": {"input_tokens": 1},
            },
        }
        if isinstance(step, (_ToolStep, _ToolBatchStep)):
            calls = (
                (step,)
                if isinstance(step, _ToolStep)
                else tuple(step.calls)
            )
            for index, call in enumerate(calls):
                provider_name = _resolve_provider_tool_name(payload, call.tool_name)
                raw_arguments = json.dumps(
                    call.arguments,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                )
                yield {
                    "type": "content_block_start",
                    "index": index,
                    "content_block": {
                        "type": "tool_use",
                        "id": call.call_id,
                        "name": provider_name,
                        "input": {},
                    },
                }
                yield {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {
                        "type": "input_json_delta",
                        "partial_json": raw_arguments,
                    },
                }
                yield {"type": "content_block_stop", "index": index}
            stop_reason = "tool_use"
        else:
            yield {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            }
            yield {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": step.text},
            }
            stop_reason = "end_turn"
            yield {"type": "content_block_stop", "index": 0}
        yield {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 1},
        }
        yield {"type": "message_stop"}


def _step_tool_call_ids(
    step: _ToolStep | _ToolBatchStep | _TextStep,
) -> tuple[str, ...]:
    if isinstance(step, _ToolStep):
        return (step.call_id,)
    if isinstance(step, _ToolBatchStep):
        return tuple(call.call_id for call in step.calls)
    return ()


def _validate_request_text(payload: dict[str, Any], required: str) -> None:
    messages = payload.get("messages")
    if not isinstance(messages, list):
        raise CodexTestProviderScriptInvalid(
            "Test Codex provider request messages are invalid."
        )
    text = json.dumps(messages, ensure_ascii=False, sort_keys=True)
    if required not in text:
        raise CodexTestProviderScriptInvalid(
            "Test Codex provider request marker is missing."
        )


def _validate_tool_result(payload: dict[str, Any], call_id: str) -> None:
    messages = payload.get("messages")
    if not isinstance(messages, list):
        raise CodexTestProviderScriptInvalid(
            "Test Codex provider request messages are invalid."
        )
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        if any(
            isinstance(item, dict)
            and item.get("type") == "tool_result"
            and item.get("tool_use_id") == call_id
            for item in content
        ):
            return
    raise CodexTestProviderScriptInvalid(
        "Test Codex provider continuation is missing the prior Tool result."
    )


def _resolve_provider_tool_name(
    payload: dict[str, Any],
    tool_name: str,
) -> str:
    tools = payload.get("tools")
    if not isinstance(tools, list):
        raise CodexTestProviderScriptInvalid(
            "Test Codex provider request Tool manifest is invalid."
        )
    matches = []
    for item in tools:
        if not isinstance(item, dict):
            continue
        provider_name = item.get("name")
        if isinstance(provider_name, str) and (
            provider_name == tool_name
            or provider_name.endswith(f"__{tool_name}")
        ):
            matches.append(provider_name)
    if len(matches) != 1:
        raise CodexTestProviderScriptInvalid(
            "Test Codex provider Tool is missing or ambiguous."
        )
    return matches[0]


__all__ = [
    "MAX_TEST_PROVIDER_SCRIPT_BYTES",
    "ScriptedCodexTestProvider",
    "TEST_CODEX_PROVIDER_SCHEMA_VERSION",
    "TEST_CODEX_PROVIDER_SCRIPT_ENV",
    "CodexTestProviderScriptInvalid",
]
