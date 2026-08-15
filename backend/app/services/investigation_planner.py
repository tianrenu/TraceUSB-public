from __future__ import annotations

import json
import re
from itertools import islice
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Literal

from pydantic import ValidationError

from app.application.ports import PlannerPort
from app.core.config import get_minimax_api_key_values
from app.domain.investigation_runs import (
    CaseSnapshot,
    PlanDraft,
    PlanStepDraft,
    PlannerMode,
    ToolCategory,
    ToolManifest,
    canonical_json,
    sanitize_bounded,
)
from app.services.investigation_tools import (
    InvestigationToolRegistry,
    ToolInputInvalid,
    ToolNotFound,
)


_SECRET_NAME = "MiniMax_API_KEY"
_MAX_PROMPT_CHARS = 30_000
_MAX_PROMPT_BYTES = 30_000
_MAX_CONTEXT_CHARS = 27_000
_MAX_CONTEXT_BYTES = 27_000
_MAX_RESPONSE_CHARS = 64 * 1024
_MAX_RESPONSE_BYTES = 64 * 1024
_IPV4_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_JSON_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.IGNORECASE | re.DOTALL)


class PlannerError(RuntimeError):
    """Base class for bounded Planner failures."""


class PlanInvalid(PlannerError):
    pass


class PlannerUnavailable(PlannerError):
    pass


class MiniMaxPlanner(PlannerPort):
    mode = PlannerMode.MINIMAX

    def __init__(
        self,
        create_message: Callable[[str], Awaitable[str]],
        *,
        config_dir: str | Path | None = None,
        secret_values: Iterable[str] = (),
    ):
        self._create_message = create_message
        self._config_dir = config_dir
        self._injected_secrets = tuple(str(value) for value in secret_values if str(value))

    async def plan(
        self,
        snapshot: CaseSnapshot,
        goal: str,
        registry_manifest: list[ToolManifest],
        max_steps: int,
    ) -> PlanDraft:
        _validate_max_steps(max_steps)
        secrets = _secret_values(self._config_dir, self._injected_secrets)
        prompt = _planner_prompt(snapshot, goal, registry_manifest, max_steps, secrets)
        try:
            response = await self._create_message(prompt)
        except Exception as exc:
            raise PlannerUnavailable("MiniMax planner unavailable") from exc

        try:
            _validate_response_bounds(response)
            if _text_has_secret(response, secrets):
                raise ValueError("Planner response crossed the secret boundary")
            payload = _parse_json_response(response)
            draft = PlanDraft.model_validate(payload, strict=True)
            if len(draft.steps) > max_steps:
                raise ValueError("Planner exceeded requested max_steps")
            if _contains_secret(draft, secrets):
                raise ValueError("Planner response crossed the secret boundary")
            return draft
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError, RecursionError) as exc:
            raise PlanInvalid("MiniMax returned an invalid typed plan") from exc


class DeterministicPlanner(PlannerPort):
    def __init__(
        self,
        mode: Literal["deterministic_no_key", "deterministic_test"],
        *,
        config_dir: str | Path | None = None,
        secret_values: Iterable[str] = (),
    ):
        try:
            self.mode = PlannerMode(mode)
        except ValueError as exc:
            raise ValueError("Deterministic planner mode must be explicit") from exc
        if self.mode not in {PlannerMode.DETERMINISTIC_NO_KEY, PlannerMode.DETERMINISTIC_TEST}:
            raise ValueError("Deterministic planner cannot claim MiniMax mode")
        self._config_dir = config_dir
        self._injected_secrets = tuple(str(value) for value in secret_values if str(value))

    async def plan(
        self,
        snapshot: CaseSnapshot,
        goal: str,
        registry_manifest: list[ToolManifest],
        max_steps: int,
    ) -> PlanDraft:
        del snapshot, registry_manifest
        _validate_max_steps(max_steps)
        query = _first_valid_ipv4(goal) or "203.0.113.23"
        templates = [
            ("status", "读取案件状态", "case_status_read", {}),
            ("search", "检索关键 Evidence", "evidence_search", {"query": query, "limit": 10}),
            ("notebook", "汇总调查进展", "notebook_summary", {}),
            ("review", "生成 Investigation Review", "investigation_review_generate", {}),
            ("report", "生成阶段性报告草稿", "final_report_draft_generate", {"variant": "brief"}),
        ]
        steps: list[PlanStepDraft] = []
        for index, (key, title, tool_name, arguments) in enumerate(templates[:max_steps]):
            steps.append(
                PlanStepDraft(
                    client_step_key=key,
                    title=title,
                    tool_name=tool_name,
                    tool_version="1.0.0",
                    arguments=arguments,
                    depends_on=[] if index == 0 else [steps[index - 1].client_step_key],
                )
            )
        secrets = _secret_values(self._config_dir, self._injected_secrets)
        clean_goal = str(_sanitize_planner_value(goal, secrets))
        return PlanDraft(
            goal_summary=clean_goal or "分析当前案件",
            steps=steps,
            stop_reason=f"由 {self.mode.value} 生成 limited durable plan。",
        )


class PlanValidator:
    def __init__(
        self,
        registry: InvestigationToolRegistry,
        *,
        secret_values: Iterable[str] = (),
    ):
        self._registry = registry
        self._injected_secrets = tuple(str(value) for value in secret_values if str(value))

    def validate(self, case_id: str, draft: PlanDraft) -> PlanDraft:
        try:
            typed = PlanDraft.model_validate(draft.model_dump(mode="python"), strict=True)
        except (AttributeError, ValidationError, TypeError, ValueError) as exc:
            raise PlanInvalid("Plan does not satisfy the typed schema") from exc

        if not 1 <= len(typed.steps) <= 10:
            raise PlanInvalid("Plan must contain 1 to 10 steps")
        secrets = tuple(dict.fromkeys([*self._registry.secret_values(), *self._injected_secrets]))
        if _contains_secret(typed, secrets):
            raise PlanInvalid("Plan crosses the MiniMax secret boundary")

        manifests = {(item.name, item.version): item for item in self._registry.manifest()}
        keys = [step.client_step_key for step in typed.steps]
        if len(keys) != len(set(keys)):
            raise PlanInvalid("Plan step keys must be unique")
        known_keys = set(keys)

        validated_steps: list[PlanStepDraft] = []
        for index, step in enumerate(typed.steps):
            manifest = manifests.get((step.tool_name, step.tool_version))
            if manifest is None:
                raise PlanInvalid("Plan references an unknown tool or version")
            if manifest.category not in {ToolCategory.READ, ToolCategory.WRITE_ARTIFACT}:
                raise PlanInvalid("Tool category is outside the Phase 1 durable allow-set")
            if any(dependency not in known_keys for dependency in step.depends_on):
                raise PlanInvalid("Plan dependency does not exist")
            expected_dependencies = [] if index == 0 else [typed.steps[index - 1].client_step_key]
            if step.depends_on != expected_dependencies:
                raise PlanInvalid("Phase 1 requires a linear plan")
            try:
                arguments = self._registry.validate(
                    step.tool_name,
                    step.tool_version,
                    step.arguments,
                ).model_dump(mode="python")
            except (ToolNotFound, ToolInputInvalid) as exc:
                raise PlanInvalid("Plan contains invalid tool arguments") from exc
            if "case_id" in arguments and arguments["case_id"] != case_id:
                raise PlanInvalid("Plan cannot override the server Case")
            validated_steps.append(step.model_copy(update={"arguments": arguments}))

        _reject_cycles(validated_steps)
        return typed.model_copy(update={"steps": validated_steps})


def _planner_prompt(
    snapshot: CaseSnapshot,
    goal: str,
    registry_manifest: list[ToolManifest],
    max_steps: int,
    secret_values: tuple[str, ...],
) -> str:
    clean_goal = _sanitize_planner_value(goal, secret_values)
    clean_snapshot = _sanitize_planner_value(snapshot.model_dump(mode="json"), secret_values)
    clean_manifest = _sanitize_planner_value(
        [item.model_dump(mode="json") for item in registry_manifest], secret_values
    )
    context = json.dumps(
        {
            "goal": clean_goal,
            "case_snapshot": clean_snapshot,
            "tool_registry": clean_manifest,
            "max_steps": max_steps,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    context = _bounded_utf8_text(
        context,
        max_chars=_MAX_CONTEXT_CHARS,
        max_bytes=_MAX_CONTEXT_BYTES,
    )
    prompt = (
        "你是 TraceUSB Investigation Planner。只返回一个符合 PlanDraft schema 的 JSON object；"
        "不得调用未列出的 tool，不得覆盖 case_id，步骤必须为线性依赖，最多 max_steps 步。\n"
        f"BOUNDED_CONTEXT={context}"
    )
    return _bounded_utf8_text(
        prompt,
        max_chars=_MAX_PROMPT_CHARS,
        max_bytes=_MAX_PROMPT_BYTES,
    )


def _parse_json_response(response: str) -> object:
    if not isinstance(response, str):
        raise TypeError("Planner response must be text")
    candidate = response.strip()
    fence = _JSON_FENCE_RE.match(candidate)
    if fence:
        candidate = fence.group(1).strip()
    return json.loads(candidate)


def _validate_response_bounds(response: Any) -> None:
    if not isinstance(response, str):
        raise TypeError("Planner response must be text")
    if len(response) > _MAX_RESPONSE_CHARS:
        raise ValueError("Planner response exceeds character limit")
    if len(response.encode("utf-8")) > _MAX_RESPONSE_BYTES:
        raise ValueError("Planner response exceeds byte limit")


def _validate_max_steps(max_steps: int) -> None:
    if type(max_steps) is not int or not 1 <= max_steps <= 10:
        raise PlanInvalid("max_steps must be an integer from 1 to 10")


def _first_valid_ipv4(value: str) -> str | None:
    for candidate in _IPV4_RE.findall(value):
        if all(0 <= int(part) <= 255 for part in candidate.split(".")):
            return candidate
    return None


def _contains_secret(value: PlanDraft, secret_values: tuple[str, ...]) -> bool:
    serialized = canonical_json(value.model_dump(mode="json"))
    if _SECRET_NAME.casefold() in serialized.casefold():
        return True
    return any(secret in serialized for secret in secret_values)


def _secret_values(
    config_dir: str | Path | None,
    injected: tuple[str, ...] = (),
) -> tuple[str, ...]:
    values = [*injected, *get_minimax_api_key_values(config_dir)]
    return tuple(dict.fromkeys(values))


_MINIMAX_KEY_ASSIGNMENT = re.compile(
    r'''(?ix)\bMiniMax_API_KEY\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s;,]+)'''
)


def _redact_minimax_key_values(value: Any, depth: int = 0) -> Any:
    if depth >= 8:
        return "[truncated]"
    if isinstance(value, str):
        return _MINIMAX_KEY_ASSIGNMENT.sub("[secret]", value)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in islice(value.items(), 100):
            original_key = str(key)
            normalized_key = re.sub(r"[^a-z0-9]", "", original_key.lower())
            redacted_key = _MINIMAX_KEY_ASSIGNMENT.sub("[secret]", original_key)
            result[redacted_key] = (
                "[secret]"
                if normalized_key == "minimaxapikey"
                else _redact_minimax_key_values(item, depth + 1)
            )
        return result
    if isinstance(value, (list, tuple)):
        return [_redact_minimax_key_values(item, depth + 1) for item in value[:100]]
    return value


def _sanitize_planner_value(value: Any, secret_values: tuple[str, ...]) -> Any:
    return sanitize_bounded(
        _redact_minimax_key_values(value),
        secret_values=secret_values,
    )


def _text_has_secret(value: str, secret_values: tuple[str, ...]) -> bool:
    if _SECRET_NAME.casefold() in value.casefold():
        return True
    return any(secret in value for secret in secret_values)


def _bounded_utf8_text(
    value: str,
    *,
    max_chars: int,
    max_bytes: int,
) -> str:
    encoded = value.encode("utf-8")
    if len(value) <= max_chars and len(encoded) <= max_bytes:
        return value
    marker = "[truncated]"
    char_bounded = value[: max(0, max_chars - len(marker))]
    byte_budget = max(0, max_bytes - len(marker.encode("utf-8")))
    byte_bounded = char_bounded.encode("utf-8")[:byte_budget].decode("utf-8", errors="ignore")
    return byte_bounded + marker


def _reject_cycles(steps: list[PlanStepDraft]) -> None:
    graph = {step.client_step_key: step.depends_on for step in steps}
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(key: str) -> None:
        if key in visiting:
            raise PlanInvalid("Plan dependency graph contains a cycle")
        if key in visited:
            return
        visiting.add(key)
        for dependency in graph[key]:
            visit(dependency)
        visiting.remove(key)
        visited.add(key)

    for key in graph:
        visit(key)


__all__ = [
    "DeterministicPlanner",
    "MiniMaxPlanner",
    "PlanInvalid",
    "PlannerError",
    "PlannerUnavailable",
    "PlanValidator",
]
