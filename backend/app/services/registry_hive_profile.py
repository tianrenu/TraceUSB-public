from __future__ import annotations


REGISTRY_HIVE_TOOL_NAME = "registry_hive_analyze"
REGISTRY_HIVE_SOURCE_TYPE = "registry_hive"
REGISTRY_HIVE_ANALYSIS_SCHEMA = "traceusb.registry_hive_analysis.v1"
REGISTRY_HIVE_ENGINE_SCHEMA = "traceusb.registry_hive_engine.v1"
REGISTRY_HIVE_REQUEST_SCHEMA = "traceusb.registry_hive_request.v1"
REGISTRY_HIVE_ENGINE_NAME = "python-registry"
REGISTRY_HIVE_ENGINE_COMMIT = (
    "e649a288b8c62e341eee4a6b95a1337a41c1c163"
)
REGISTRY_HIVE_ROOT_SENTINEL = "@ROOT"

REGISTRY_HIVE_MAX_BYTES = 512 * 1024 * 1024
REGISTRY_HIVE_MAX_KEYS = 8
REGISTRY_HIVE_MAX_KEY_PATH_CHARS = 512
REGISTRY_HIVE_MAX_KEY_SEGMENTS = 32
REGISTRY_HIVE_MAX_KEY_SEGMENT_CHARS = 128
REGISTRY_HIVE_MAX_DIRECT_SUBKEYS = 64
REGISTRY_HIVE_MAX_VALUES_PER_KEY = 64
REGISTRY_HIVE_MAX_TOTAL_VALUES = 256
REGISTRY_HIVE_MAX_VALUE_NAME_CHARS = 512
REGISTRY_HIVE_MAX_STRING_CHARS = 2_048
REGISTRY_HIVE_MAX_MULTI_STRING_ITEMS = 32
REGISTRY_HIVE_MAX_MULTI_STRING_ITEM_CHARS = 512
REGISTRY_HIVE_MAX_IOC_CANDIDATES = 100

REGISTRY_HIVE_TIMEOUT_SECONDS = 45
REGISTRY_HIVE_STDOUT_LIMIT_BYTES = 4 * 1024 * 1024
REGISTRY_HIVE_STDERR_LIMIT_BYTES = 256 * 1024
REGISTRY_HIVE_STDOUT_LINE_LIMIT_BYTES = 4 * 1024 * 1024
REGISTRY_HIVE_MEMORY_SOFT_LIMIT_BYTES = 768 * 1024 * 1024
REGISTRY_HIVE_MEMORY_HARD_LIMIT_BYTES = 896 * 1024 * 1024


REGISTRY_HIVE_HELPER_SCRIPT = r'''from __future__ import annotations

import argparse
from datetime import timezone
from hashlib import sha256
import json
from pathlib import Path
import sys


ENGINE_SCHEMA = "traceusb.registry_hive_engine.v1"
REQUEST_SCHEMA = "traceusb.registry_hive_request.v1"
ENGINE_COMMIT = "e649a288b8c62e341eee4a6b95a1337a41c1c163"
ROOT_SENTINEL = "@ROOT"
MAX_KEYS = 8
MAX_DIRECT_SUBKEYS = 64
MAX_VALUES_PER_KEY = 64
MAX_TOTAL_VALUES = 256
MAX_VALUE_NAME_CHARS = 512
MAX_STRING_CHARS = 2048
MAX_MULTI_STRING_ITEMS = 32
MAX_MULTI_STRING_ITEM_CHARS = 512
sys.dont_write_bytecode = True


def utc_text(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def bounded_text(value, limit):
    text = str(value)
    return text[:limit], len(text) > limit


def failure(status, error_code):
    return {
        "schema_version": ENGINE_SCHEMA,
        "engine_name": "python-registry",
        "engine_commit": ENGINE_COMMIT,
        "status": status,
        "error_code": error_code,
        "observed_at": utc_text(__import__("datetime").datetime.now(timezone.utc)),
        "transaction_logs_applied": False,
        "hive": None,
        "keys": [],
        "totals": {
            "requested_key_count": 0,
            "found_key_count": 0,
            "returned_value_count": 0,
        },
        "truncation": {"subkeys": False, "values": False},
    }


def load_request(path):
    with path.open("r", encoding="utf-8") as source:
        value = json.load(source)
    if (
        type(value) is not dict
        or set(value) != {"schema_version", "key_paths"}
        or value.get("schema_version") != REQUEST_SCHEMA
        or type(value.get("key_paths")) is not list
        or not 1 <= len(value["key_paths"]) <= MAX_KEYS
        or any(type(item) is not str or not item for item in value["key_paths"])
    ):
        raise ValueError("request")
    return value["key_paths"]


def raw_bytes(value):
    data = value.raw_data()
    if isinstance(data, bytes):
        return data
    if isinstance(data, bytearray):
        return bytes(data)
    return bytes(data)


def project_value(value, RegistryModule, RegistryParse):
    name, name_truncated = bounded_text(value.name(), MAX_VALUE_NAME_CHARS)
    type_code = int(value.value_type())
    type_name, _ = bounded_text(value.value_type_str(), 64)
    raw = raw_bytes(value)
    data = None
    data_sha256 = None
    truncated = False
    string_types = {
        RegistryModule.RegSZ,
        RegistryModule.RegExpandSZ,
    }
    integer_types = {
        RegistryModule.RegDWord,
        RegistryModule.RegQWord,
        RegistryModule.RegBigEndian,
    }
    if type_code in string_types:
        kind = "string"
        data, truncated = bounded_text(value.value(), MAX_STRING_CHARS)
    elif type_code == RegistryModule.RegLink:
        kind = "string"
        data, truncated = bounded_text(
            raw.decode("utf-16le").rstrip("\x00"),
            MAX_STRING_CHARS,
        )
    elif type_code == RegistryModule.RegMultiSZ:
        kind = "multi_string"
        projected = []
        original = value.value()
        if type(original) is not list:
            raise ValueError("multi_string")
        for item in original[:MAX_MULTI_STRING_ITEMS]:
            text, item_truncated = bounded_text(
                item,
                MAX_MULTI_STRING_ITEM_CHARS,
            )
            projected.append(text)
            truncated = truncated or item_truncated
        truncated = truncated or len(original) > MAX_MULTI_STRING_ITEMS
        data = projected
    elif type_code in integer_types:
        kind = "integer"
        integer = value.value()
        if type(integer) is not int:
            raise ValueError("integer")
        data = integer
    elif type_code == RegistryParse.RegBoolean:
        kind = "boolean"
        boolean = value.value()
        if type(boolean) is not bool:
            raise ValueError("boolean")
        data = boolean
    else:
        kind = "binary" if type_code == RegistryModule.RegBin else "opaque"
        data_sha256 = sha256(raw).hexdigest()
    return {
        "name": name,
        "name_truncated": name_truncated,
        "type_code": type_code,
        "type_name": type_name,
        "kind": kind,
        "data": data,
        "data_length": len(raw),
        "data_sha256": data_sha256,
        "truncated": truncated,
    }


def missing_key(path):
    return {
        "requested_path": path,
        "found": False,
        "last_write_time_utc": None,
        "total_subkey_count": 0,
        "returned_subkey_count": 0,
        "subkeys_truncated": False,
        "direct_subkeys": [],
        "total_value_count": 0,
        "returned_value_count": 0,
        "values_truncated": False,
        "values": [],
    }


def project_key(
    registry,
    path,
    RegistryModule,
    RegistryParse,
    remaining_values,
):
    try:
        key = registry.root() if path == ROOT_SENTINEL else registry.open(path)
    except RegistryModule.RegistryKeyNotFoundException:
        return missing_key(path), remaining_values
    subkeys = sorted(
        key.subkeys(),
        key=lambda item: (item.name().casefold(), item.name()),
    )
    subkey_names = [
        bounded_text(item.name(), 512)[0]
        for item in subkeys[:MAX_DIRECT_SUBKEYS]
    ]
    subkey_name_truncated = any(
        len(str(item.name())) > 512
        for item in subkeys[:MAX_DIRECT_SUBKEYS]
    )
    values = sorted(
        key.values(),
        key=lambda item: (item.name().casefold(), item.name()),
    )
    value_limit = min(MAX_VALUES_PER_KEY, remaining_values)
    projected_values = [
        project_value(item, RegistryModule, RegistryParse)
        for item in values[:value_limit]
    ]
    remaining_values -= len(projected_values)
    return {
        "requested_path": path,
        "found": True,
        "last_write_time_utc": utc_text(key.timestamp()),
        "total_subkey_count": int(key.subkeys_number()),
        "returned_subkey_count": len(subkey_names),
        "subkeys_truncated": (
            len(subkeys) > len(subkey_names) or subkey_name_truncated
        ),
        "direct_subkeys": subkey_names,
        "total_value_count": int(key.values_number()),
        "returned_value_count": len(projected_values),
        "values_truncated": len(values) > len(projected_values),
        "values": projected_values,
    }, remaining_values


def completed(hive_path, key_paths, RegistryModule, RegistryParse):
    with hive_path.open("rb") as source:
        registry = RegistryModule.Registry(source)
    regf = registry._regf
    recovery = regf.recovery_required()
    keys = []
    remaining_values = MAX_TOTAL_VALUES
    for path in key_paths:
        projected, remaining_values = project_key(
            registry,
            path,
            RegistryModule,
            RegistryParse,
            remaining_values,
        )
        keys.append(projected)
    returned_values = sum(item["returned_value_count"] for item in keys)
    return {
        "schema_version": ENGINE_SCHEMA,
        "engine_name": "python-registry",
        "engine_commit": ENGINE_COMMIT,
        "status": "completed",
        "error_code": None,
        "observed_at": utc_text(__import__("datetime").datetime.now(timezone.utc)),
        "transaction_logs_applied": False,
        "hive": {
            "hive_type": registry.hive_type().value or "unknown",
            "format_major": int(regf.major_version()),
            "format_minor": int(regf.minor_version()),
            "primary_file": bool(regf.is_primary_file()),
            "sequence1": int(regf.hive_sequence1()),
            "sequence2": int(regf.hive_sequence2()),
            "sequence_numbers_match": bool(regf.validate_sequence_numbers()),
            "checksum_valid": bool(regf.validate_checksum()),
            "recovery_required_header": bool(recovery.recover_header),
            "recovery_required_data": bool(recovery.recover_data),
            "base_hive_may_be_stale_or_inconsistent": bool(
                recovery.recover_header or recovery.recover_data
            ),
            "modification_time_utc": utc_text(regf.modification_timestamp()),
        },
        "keys": keys,
        "totals": {
            "requested_key_count": len(key_paths),
            "found_key_count": sum(1 for item in keys if item["found"]),
            "returned_value_count": returned_values,
        },
        "truncation": {
            "subkeys": any(item["subkeys_truncated"] for item in keys),
            "values": any(item["values_truncated"] for item in keys),
        },
    }


def main():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--hive", required=True)
    parser.add_argument("--request", required=True)
    args = parser.parse_args()
    pack_root = Path(args.pack_root)
    hive_path = Path(args.hive)
    request_path = Path(args.request)
    if not pack_root.is_absolute() or not hive_path.is_absolute() or not request_path.is_absolute():
        raise ValueError("absolute")
    sys.path.insert(0, str(pack_root))
    from Registry import Registry as RegistryModule
    from Registry import RegistryParse
    key_paths = load_request(request_path)
    try:
        result = completed(
            hive_path,
            key_paths,
            RegistryModule,
            RegistryParse,
        )
    except MemoryError:
        result = failure("resource_limit", "registry_hive_resource_limit")
    except (
        RegistryParse.RegistryException,
        UnicodeError,
        ValueError,
        OSError,
        OverflowError,
    ):
        result = failure("parse_failed", "registry_hive_parse_failed")
    sys.stdout.write(
        json.dumps(
            result,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
'''


# Updated together with REGISTRY_HIVE_HELPER_SCRIPT.
REGISTRY_HIVE_HELPER_SHA256 = (
    "fcacf731797cd6c655f7e9be3a619de0d4a6aa94f438f09f6d4908cccab58ed9"
)


__all__ = [
    "REGISTRY_HIVE_ANALYSIS_SCHEMA",
    "REGISTRY_HIVE_ENGINE_COMMIT",
    "REGISTRY_HIVE_ENGINE_NAME",
    "REGISTRY_HIVE_ENGINE_SCHEMA",
    "REGISTRY_HIVE_HELPER_SCRIPT",
    "REGISTRY_HIVE_HELPER_SHA256",
    "REGISTRY_HIVE_MAX_BYTES",
    "REGISTRY_HIVE_MAX_DIRECT_SUBKEYS",
    "REGISTRY_HIVE_MAX_IOC_CANDIDATES",
    "REGISTRY_HIVE_MAX_KEYS",
    "REGISTRY_HIVE_MAX_KEY_PATH_CHARS",
    "REGISTRY_HIVE_MAX_KEY_SEGMENT_CHARS",
    "REGISTRY_HIVE_MAX_KEY_SEGMENTS",
    "REGISTRY_HIVE_MAX_MULTI_STRING_ITEM_CHARS",
    "REGISTRY_HIVE_MAX_MULTI_STRING_ITEMS",
    "REGISTRY_HIVE_MAX_STRING_CHARS",
    "REGISTRY_HIVE_MAX_TOTAL_VALUES",
    "REGISTRY_HIVE_MAX_VALUE_NAME_CHARS",
    "REGISTRY_HIVE_MAX_VALUES_PER_KEY",
    "REGISTRY_HIVE_MEMORY_HARD_LIMIT_BYTES",
    "REGISTRY_HIVE_MEMORY_SOFT_LIMIT_BYTES",
    "REGISTRY_HIVE_REQUEST_SCHEMA",
    "REGISTRY_HIVE_ROOT_SENTINEL",
    "REGISTRY_HIVE_SOURCE_TYPE",
    "REGISTRY_HIVE_STDERR_LIMIT_BYTES",
    "REGISTRY_HIVE_STDOUT_LIMIT_BYTES",
    "REGISTRY_HIVE_STDOUT_LINE_LIMIT_BYTES",
    "REGISTRY_HIVE_TIMEOUT_SECONDS",
    "REGISTRY_HIVE_TOOL_NAME",
]
