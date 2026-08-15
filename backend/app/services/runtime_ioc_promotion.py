from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any, Mapping

from app.application.agent_runtime import contains_runtime_secret_value
from app.core.config import get_minimax_api_key_values
from app.core.paths import RuntimePaths
from app.domain.investigation_runs import (
    ToolCallStatus,
    ToolCategory,
    ToolOutcome,
    canonical_json,
)
from app.services.evidence_gate import EvidenceGate
from app.services.investigation_store import SQLiteRuntimeProjectionStore
from app.services.ioc_promotion import (
    IocPromotionConflict,
    IocPromotionValidationError,
    RUNTIME_IOC_PROMOTION_SOURCE,
    promote_ioc_candidate_to_graph,
)


RUNTIME_IOC_CANDIDATE_PROMOTE = "ioc_candidate_promote"


class RuntimeIocPromotionError(RuntimeError):
    """The Runtime IOC promotion could not preserve server-bound authority."""


class RuntimeIocPromotionConflict(RuntimeIocPromotionError):
    pass


class RuntimeIocPromotionValidationError(RuntimeIocPromotionError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class RuntimeIocPromotionService:
    def __init__(
        self,
        runtime: RuntimePaths,
        *,
        store: SQLiteRuntimeProjectionStore | None = None,
        evidence_gate: EvidenceGate | None = None,
    ):
        self._runtime = runtime
        self._store = store or SQLiteRuntimeProjectionStore(runtime)
        self._evidence_gate = evidence_gate or EvidenceGate(runtime)
        homes = {
            Path(item.traceusb_home).resolve(strict=False)
            for item in (runtime, self._store.runtime, self._evidence_gate.runtime)
        }
        if len(homes) != 1:
            raise ValueError(
                "Runtime IOC promotion authorities must share one TRACEUSB_HOME."
            )
        self._authority_home = homes.pop()

    def promote(
        self,
        *,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        normalized = _plain_mapping(arguments)
        self._reject_secrets(normalized, secret_values)
        self._validate_context(case_id, run_id, tool_call_id, normalized)
        evidence_id = str(normalized["evidence_id"])
        self._validate_evidence(case_id, tool_call_id, evidence_id)
        audit_id = _runtime_ioc_audit_id(case_id, run_id, tool_call_id)
        try:
            return promote_ioc_candidate_to_graph(
                self._runtime,
                case_id,
                evidence_id,
                str(normalized["ioc_type"]),
                str(normalized["value"]),
                audit_id=audit_id,
                promotion_source=RUNTIME_IOC_PROMOTION_SOURCE,
                source_ref=tool_call_id,
            )
        except IocPromotionValidationError as exc:
            raise RuntimeIocPromotionValidationError(exc.code, str(exc)) from exc
        except IocPromotionConflict as exc:
            raise RuntimeIocPromotionConflict(str(exc)) from exc

    def _validate_context(
        self,
        case_id: str,
        run_id: str,
        tool_call_id: str,
        arguments: dict[str, Any],
    ) -> None:
        if Path(self._runtime.traceusb_home).resolve(strict=False) != self._authority_home:
            raise RuntimeIocPromotionConflict(
                "Runtime IOC promotion TRACEUSB_HOME authority changed."
            )
        aggregate = self._store.get_run(case_id, run_id)
        current = next(
            (item for item in aggregate.tool_calls if item.tool_call_id == tool_call_id),
            None,
        )
        if (
            aggregate.run.case_id != case_id
            or aggregate.run.run_id != run_id
            or current is None
            or current.case_id != case_id
            or current.run_id != run_id
            or current.tool_name != RUNTIME_IOC_CANDIDATE_PROMOTE
            or current.category is not ToolCategory.WRITE_CASE
            or current.status is not ToolCallStatus.RUNNING
            or canonical_json(current.input) != canonical_json(arguments)
        ):
            raise RuntimeIocPromotionConflict(
                "IOC promotion requires the matching running durable ToolCall."
            )

    def _validate_evidence(
        self,
        case_id: str,
        tool_call_id: str,
        evidence_id: str,
    ) -> None:
        gate = self._evidence_gate.evaluate(
            case_id,
            tool_call_id,
            ToolOutcome(
                status=ToolCallStatus.COMPLETED,
                evidence_refs=[evidence_id],
            ),
        )
        if gate.evidence_refs != [evidence_id] or gate.warnings:
            raise RuntimeIocPromotionValidationError(
                "ioc_evidence_invalid",
                "IOC candidate Evidence did not pass the current Case integrity gate.",
            )

    def _reject_secrets(
        self,
        arguments: Mapping[str, Any],
        secret_values: tuple[str, ...],
    ) -> None:
        configured = get_minimax_api_key_values(self._runtime.config_dir)
        values = tuple(dict.fromkeys((*configured, *secret_values)))
        if contains_runtime_secret_value(
            canonical_json(arguments),
            secret_values=values,
        ):
            raise RuntimeIocPromotionValidationError(
                "runtime_secret_input",
                "IOC candidate promotion input contains a protected system secret.",
            )


def _runtime_ioc_audit_id(case_id: str, run_id: str, tool_call_id: str) -> str:
    digest = sha256(
        canonical_json(
            {
                "case_id": case_id,
                "run_id": run_id,
                "tool_call_id": tool_call_id,
                "tool_name": RUNTIME_IOC_CANDIDATE_PROMOTE,
            }
        ).encode("utf-8")
    ).hexdigest()[:24]
    return f"AUD-AGIOCPROM-{digest}"


def _plain_mapping(arguments: Mapping[str, Any]) -> dict[str, Any]:
    return {str(key): value for key, value in arguments.items()}
