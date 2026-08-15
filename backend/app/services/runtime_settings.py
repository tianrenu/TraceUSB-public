from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


DEFAULT_ACTIVE_CASE_ID = "CASE-20260624-demo"
RUNTIME_SETTINGS_FILENAME = "runtime_settings.json"
RECENT_CASE_LIMIT = 5

INVALID_JSON_WARNING = "runtime_settings.json is invalid; using fallback active case."
CANNOT_READ_JSON_WARNING = (
    "runtime_settings.json cannot be read; using fallback active case."
)
NON_OBJECT_JSON_WARNING = (
    "runtime_settings.json must be a JSON object; using fallback active case."
)
NO_CASES_WARNING = (
    "No readable case exists under TRACEUSB_HOME/cases; no active case is selected."
)
MISSING_PERSISTED_ACTIVE_CASE_WARNING = (
    "Persisted active_case_id is not available under current TRACEUSB_HOME."
)


@dataclass(frozen=True)
class RuntimeSettingsState:
    active_case_id: str | None
    recent_case_ids: list[str]
    warnings: list[str]


def runtime_settings_path(config_dir: str | Path) -> Path:
    return Path(config_dir) / RUNTIME_SETTINGS_FILENAME


def read_runtime_settings(config_dir: str | Path) -> RuntimeSettingsState:
    settings_file = runtime_settings_path(config_dir)
    if not settings_file.exists():
        return RuntimeSettingsState(active_case_id=None, recent_case_ids=[], warnings=[])

    try:
        settings_text = settings_file.read_text(encoding="utf-8")
        payload = json.loads(settings_text)
    except (OSError, UnicodeDecodeError):
        return RuntimeSettingsState(
            active_case_id=None,
            recent_case_ids=[],
            warnings=[CANNOT_READ_JSON_WARNING],
        )
    except json.JSONDecodeError:
        return RuntimeSettingsState(
            active_case_id=None,
            recent_case_ids=[],
            warnings=[INVALID_JSON_WARNING],
        )

    if not isinstance(payload, dict):
        return RuntimeSettingsState(
            active_case_id=None,
            recent_case_ids=[],
            warnings=[NON_OBJECT_JSON_WARNING],
        )

    active_case_id = _normalize_active_case_id(payload.get("active_case_id"))

    recent_case_ids = payload.get("recent_case_ids")
    if not isinstance(recent_case_ids, list):
        recent_case_ids = []

    return RuntimeSettingsState(
        active_case_id=active_case_id,
        recent_case_ids=_normalize_recent_case_ids(None, recent_case_ids),
        warnings=[],
    )


def write_runtime_settings(
    config_dir: str | Path,
    *,
    active_case_id: str | None,
    recent_case_ids: Iterable[str],
) -> RuntimeSettingsState:
    active_case_id = _normalize_active_case_id(active_case_id)
    normalized_recent_case_ids = _normalize_recent_case_ids(
        active_case_id,
        recent_case_ids,
    )
    state = RuntimeSettingsState(
        active_case_id=active_case_id,
        recent_case_ids=normalized_recent_case_ids,
        warnings=[],
    )

    settings_file = runtime_settings_path(config_dir)
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(
        json.dumps(
            {
                "active_case_id": state.active_case_id,
                "recent_case_ids": state.recent_case_ids,
            },
            ensure_ascii=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return state


def choose_active_case(
    *,
    persisted: RuntimeSettingsState,
    available_case_ids: Iterable[str],
) -> RuntimeSettingsState:
    available_set = {
        case_id for case_id in available_case_ids if isinstance(case_id, str)
    }
    sorted_available_case_ids = sorted(available_set)
    warnings = list(persisted.warnings)

    if persisted.active_case_id in available_set:
        active_case_id = persisted.active_case_id
    else:
        if persisted.active_case_id is not None and available_set:
            warnings.append(MISSING_PERSISTED_ACTIVE_CASE_WARNING)

        if DEFAULT_ACTIVE_CASE_ID in available_set:
            active_case_id = DEFAULT_ACTIVE_CASE_ID
        elif sorted_available_case_ids:
            active_case_id = sorted_available_case_ids[0]
        else:
            active_case_id = None
            warnings.append(NO_CASES_WARNING)

    if available_set:
        recent_case_ids = _normalize_recent_case_ids(
            active_case_id,
            persisted.recent_case_ids,
        )
        recent_case_ids = [
            case_id for case_id in recent_case_ids if case_id in available_set
        ]
        recent_case_ids = _normalize_recent_case_ids(active_case_id, recent_case_ids)
    else:
        recent_case_ids = []

    return RuntimeSettingsState(
        active_case_id=active_case_id,
        recent_case_ids=recent_case_ids,
        warnings=warnings,
    )


def _normalize_active_case_id(active_case_id: object) -> str | None:
    if not isinstance(active_case_id, str):
        return None
    return active_case_id.strip() or None


def _normalize_recent_case_ids(
    active_case_id: str | None,
    recent_case_ids: Iterable[str],
) -> list[str]:
    normalized: list[str] = []

    for case_id in [active_case_id, *list(recent_case_ids)]:
        if not isinstance(case_id, str):
            continue
        case_id = case_id.strip()
        if not case_id:
            continue
        if case_id in normalized:
            continue
        normalized.append(case_id)
        if len(normalized) == RECENT_CASE_LIMIT:
            break

    return normalized
