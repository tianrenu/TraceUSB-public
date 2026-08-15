from __future__ import annotations

import csv
import io
import json
import re
from typing import Any


_WMI_CANONICAL_STRING_LIMITS = {
    "Kind": 32,
    "Namespace": 1024,
    "Name": 1024,
    "ConsumerType": 512,
    "Query": 8192,
    "QueryLanguage": 128,
    "EventNamespace": 1024,
    "CommandLineTemplate": 8192,
    "ExecutablePath": 4096,
    "ScriptingEngine": 128,
    "ScriptText": 8192,
    "FilterRef": 4096,
    "ConsumerRef": 4096,
}
_WMI_CANONICAL_KEYS = frozenset(_WMI_CANONICAL_STRING_LIMITS)


def parse_services_json(text: str, evidence_id: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in _json_items(text):
        name = _first_text(item, "Name", "name")
        command = _first_text(item, "PathName", "path_name", "command")
        if not name and not command:
            continue
        records.append(
            _record(
                kind="service",
                name=name,
                command=command,
                user=_first_text(item, "StartName", "start_name", "user"),
                location=f"service:{name or command}",
                source="windows_services",
                evidence_id=evidence_id,
                raw=_selected_raw(
                    item,
                    "DisplayName",
                    "Name",
                    "PathName",
                    "StartMode",
                    "StartName",
                    "State",
                ),
            )
        )
    return records


def parse_startup_commands_json(text: str, evidence_id: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in _json_items(text):
        name = _first_text(item, "Name", "name")
        command = _first_text(item, "Command", "command")
        location = _first_text(item, "Location", "location")
        if not name and not command:
            continue
        records.append(
            _record(
                kind="startup_command",
                name=name,
                command=command,
                user=_first_text(item, "User", "user"),
                location=location,
                source="windows_startup_commands",
                evidence_id=evidence_id,
                raw=_selected_raw(item, "Command", "Location", "Name", "User"),
            )
        )
    return records


def parse_run_keys_text(text: str, evidence_id: str) -> list[dict[str, Any]]:
    stripped_text = text.lstrip("\ufeff \t\r\n")
    if stripped_text.startswith(("[", "{")):
        return _parse_run_keys_json(text, evidence_id)

    records: list[dict[str, Any]] = []
    current_key = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.upper().startswith("HKEY_"):
            current_key = stripped
            continue
        if not current_key:
            continue
        match = re.match(r"^\s*(?P<name>.+?)\s+REG_[A-Z0-9_]+\s+(?P<command>.+?)\s*$", line)
        if match is None:
            continue
        name = match.group("name").strip()
        command = match.group("command").strip()
        records.append(
            _record(
                kind="run_key",
                name=name,
                command=command,
                user="",
                location=current_key,
                source="windows_run_keys",
                evidence_id=evidence_id,
                raw={"key": current_key, "name": name, "command": command},
            )
        )
    return records


def _parse_run_keys_json(
    text: str,
    evidence_id: str,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in _json_items(text):
        key_path = _first_text(item, "KeyPath", "key_path", "key")
        name = _first_text(item, "Name", "name")
        command = _first_text(item, "Data", "data", "command")
        if not key_path or (not name and not command):
            continue
        records.append(
            _record(
                kind="run_key",
                name=name,
                command=command,
                user=_first_text(item, "UserSID", "user_sid", "user"),
                location=key_path,
                source="windows_run_keys",
                evidence_id=evidence_id,
                raw=_selected_raw(
                    item,
                    "KeyPath",
                    "Name",
                    "ValueType",
                    "Data",
                    "UserSID",
                ),
            )
        )
    return records


def parse_scheduled_tasks_csv(text: str, evidence_id: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO(text))
    for raw_row in reader:
        row = _clean_row(raw_row)
        name = _first_text(row, "TaskName", "Task Name", "task_name")
        command = _first_text(row, "Task To Run", "TaskToRun", "Action", "command")
        if not name and not command:
            continue
        records.append(
            _record(
                kind="scheduled_task",
                name=name,
                command=command,
                user=_first_text(row, "Run As User", "RunAsUser", "User"),
                location=name,
                source="windows_scheduled_tasks",
                evidence_id=evidence_id,
                raw=row,
            )
        )
    return records


def parse_wmi_persistence_json(
    text: str,
    evidence_id: str,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    kind_map = {
        "filter": "wmi_event_filter",
        "consumer": "wmi_event_consumer",
        "binding": "wmi_filter_consumer_binding",
    }
    for item in _canonical_wmi_items(text):
        raw_kind = item["Kind"]
        kind = kind_map.get(raw_kind)
        if kind is None:
            raise ValueError("WMI persistence Kind is outside the canonical contract")
        namespace = item["Namespace"]
        if namespace != r"root\subscription":
            raise ValueError(
                "WMI persistence Namespace is outside the canonical contract"
            )
        name = item["Name"]
        filter_ref = item["FilterRef"]
        consumer_ref = item["ConsumerRef"]
        if raw_kind == "filter":
            command = item["Query"]
        elif raw_kind == "consumer":
            command = next(
                (
                    item[field]
                    for field in (
                        "CommandLineTemplate",
                        "ExecutablePath",
                        "ScriptText",
                    )
                    if item[field]
                ),
                "",
            )
        else:
            command = consumer_ref
            if not name:
                name = (
                    f"{filter_ref} -> {consumer_ref}"
                    if filter_ref or consumer_ref
                    else "WMI binding"
                )
        if raw_kind in {"filter", "consumer"} and not name:
            raise ValueError("WMI persistence identity is empty")
        if raw_kind == "binding" and not filter_ref and not consumer_ref:
            raise ValueError("WMI persistence binding identity is empty")
        location = namespace
        if raw_kind == "binding" and filter_ref:
            location = (
                f"{namespace}:{filter_ref}"
                if namespace
                else filter_ref
            )
        records.append(
            _record(
                kind=kind,
                name=name,
                command=command,
                user="",
                location=location,
                source="windows_wmi_persistence",
                evidence_id=evidence_id,
                raw=_selected_raw(
                    item,
                    "Kind",
                    "Namespace",
                    "Name",
                    "ConsumerType",
                    "Query",
                    "QueryLanguage",
                    "EventNamespace",
                    "CommandLineTemplate",
                    "ExecutablePath",
                    "ScriptingEngine",
                    "ScriptText",
                    "FilterRef",
                    "ConsumerRef",
                ),
            )
        )
    return records


def _canonical_wmi_items(text: str) -> list[dict[str, str]]:
    try:
        payload = json.loads(text, object_pairs_hook=_unique_json_object)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON parse failed: {exc}") from exc
    if type(payload) is not list:
        raise ValueError("Canonical WMI persistence JSON root must be an array")

    items: list[dict[str, str]] = []
    for raw_item in payload:
        if type(raw_item) is not dict or frozenset(raw_item) != _WMI_CANONICAL_KEYS:
            raise ValueError("Canonical WMI persistence row schema is invalid")
        item: dict[str, str] = {}
        for field, maximum in _WMI_CANONICAL_STRING_LIMITS.items():
            value = raw_item[field]
            if type(value) is not str or len(value) > maximum:
                raise ValueError(
                    f"Canonical WMI persistence field is invalid: {field}"
                )
            item[field] = value
        items.append(item)
    return items


def _record(
    *,
    kind: str,
    name: str,
    command: str,
    user: str,
    location: str,
    source: str,
    evidence_id: str,
    raw: dict[str, Any],
) -> dict[str, Any]:
    return {
        "kind": kind,
        "name": name,
        "command": command,
        "path": _extract_executable_path(command),
        "user": user,
        "location": location,
        "source": source,
        "evidence_id": evidence_id,
        "raw": raw,
    }


def _json_items(text: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON parse failed: {exc}") from exc
    if payload is None:
        return []
    if isinstance(payload, dict):
        return [payload]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _extract_executable_path(command: str) -> str:
    text = command.strip()
    if not text:
        return ""

    quoted = re.search(r'"([^"]+?\.exe)"', text, flags=re.IGNORECASE)
    if quoted:
        return quoted.group(1)

    executable = re.search(
        r"(?i)([A-Z]:\\[^\"<>|]+?\.exe|%[A-Z0-9_]+%\\[^\"<>|]+?\.exe)",
        text,
    )
    if executable:
        return executable.group(1)

    first_token = text.split()[0] if text.split() else ""
    return first_token if first_token.lower().endswith(".exe") else ""


def _selected_raw(item: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {key: item[key] for key in keys if key in item}


def _clean_row(row: dict[str, Any]) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for key, value in row.items():
        if key is None:
            continue
        cleaned_key = str(key).lstrip("\ufeff").strip()
        cleaned[cleaned_key] = "" if value is None else str(value).strip()
    return cleaned


def _first_text(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""
