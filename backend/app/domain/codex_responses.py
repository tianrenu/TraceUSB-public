from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class CodexInputText(_WireModel):
    type: Literal["input_text"]
    text: str


class CodexOutputText(_WireModel):
    type: Literal["output_text"]
    text: str


CodexMessageContent = Annotated[
    CodexInputText | CodexOutputText,
    Field(discriminator="type"),
]


class CodexMessage(_WireModel):
    type: Literal["message"]
    id: str | None = None
    role: Literal["developer", "system", "user", "assistant"]
    content: list[CodexMessageContent]
    phase: Literal["commentary", "final_answer"] | None = None
    internal_chat_message_metadata_passthrough: dict[str, Any] | None = None


class CodexFunctionCall(_WireModel):
    type: Literal["function_call"]
    id: str | None = None
    name: str
    namespace: str | None = None
    arguments: str
    call_id: str
    internal_chat_message_metadata_passthrough: dict[str, Any] | None = None


class CodexFunctionCallOutput(_WireModel):
    type: Literal["function_call_output"]
    id: str | None = None
    call_id: str
    output: str
    internal_chat_message_metadata_passthrough: dict[str, Any] | None = None


CodexInputItem = Annotated[
    CodexMessage | CodexFunctionCall | CodexFunctionCallOutput,
    Field(discriminator="type"),
]


class CodexFunctionTool(_WireModel):
    type: Literal["function"]
    name: str
    description: str = ""
    parameters: dict[str, Any]
    strict: bool = False


class CodexNamespaceTool(_WireModel):
    type: Literal["namespace"]
    name: str
    description: str = ""
    tools: list[CodexFunctionTool]


CodexTool = Annotated[
    CodexFunctionTool | CodexNamespaceTool,
    Field(discriminator="type"),
]


class CodexReasoning(_WireModel):
    summary: Literal["auto"]


class CodexResponsesRequest(_WireModel):
    model: str
    instructions: str = ""
    input: list[CodexInputItem]
    tools: list[CodexTool] | None = None
    tool_choice: str
    parallel_tool_calls: bool
    reasoning: CodexReasoning | None = None
    store: bool
    stream: bool
    stream_options: dict[str, Any] | None = None
    include: list[str]
    service_tier: str | None = None
    prompt_cache_key: str | None = None
    text: dict[str, Any] | None = None
    client_metadata: dict[str, str] | None = None


class CodexResponseEvent(_WireModel):
    type: str
    response: dict[str, Any] | None = None
    item: dict[str, Any] | None = None
    item_id: str | None = None
    call_id: str | None = None
    delta: str | None = None


__all__ = [
    "CodexFunctionCall",
    "CodexFunctionCallOutput",
    "CodexFunctionTool",
    "CodexInputItem",
    "CodexMessage",
    "CodexNamespaceTool",
    "CodexResponseEvent",
    "CodexResponsesRequest",
    "CodexTool",
]
