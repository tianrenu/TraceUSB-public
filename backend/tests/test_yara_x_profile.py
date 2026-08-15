from __future__ import annotations

from app.services.yara_x_profile import (
    YARA_RULESET_PACK_MAX_BYTES,
    YARA_RULE_SOURCE_MAX_FILES,
    YARA_RULE_SOURCE_TOTAL_MAX_BYTES,
    YARA_X_ALLOWED_MODULES,
    YARA_X_ENGINE_TIMEOUT_SECONDS,
    YARA_X_MAX_MATCHES_PER_PATTERN,
    YARA_X_MAX_MATCHING_RULES,
    YARA_X_MAX_STRING_OCCURRENCES,
    YARA_X_MEMORY_HARD_LIMIT_BYTES,
    YARA_X_MEMORY_SOFT_LIMIT_BYTES,
    YARA_X_NAMESPACE,
    YARA_X_SAMPLE_MAX_BYTES,
    YARA_X_STDERR_LIMIT_BYTES,
    YARA_X_STDOUT_LIMIT_BYTES,
    YARA_X_WALL_TIMEOUT_SECONDS,
)


def test_yara_x_resource_and_result_profile_is_locked() -> None:
    assert YARA_X_SAMPLE_MAX_BYTES == 256 * 1024 * 1024
    assert YARA_RULESET_PACK_MAX_BYTES == 16 * 1024 * 1024
    assert YARA_RULE_SOURCE_TOTAL_MAX_BYTES == 8 * 1024 * 1024
    assert YARA_RULE_SOURCE_MAX_FILES == 32
    assert YARA_X_ENGINE_TIMEOUT_SECONDS == 45
    assert YARA_X_WALL_TIMEOUT_SECONDS == 60
    assert YARA_X_STDOUT_LIMIT_BYTES == 8 * 1024 * 1024
    assert YARA_X_STDERR_LIMIT_BYTES == 256 * 1024
    assert YARA_X_MEMORY_SOFT_LIMIT_BYTES == 1536 * 1024 * 1024
    assert YARA_X_MEMORY_HARD_LIMIT_BYTES == 2048 * 1024 * 1024
    assert YARA_X_MAX_MATCHES_PER_PATTERN == 8
    assert YARA_X_MAX_MATCHING_RULES == 256
    assert YARA_X_MAX_STRING_OCCURRENCES == 1024


def test_yara_x_static_module_and_namespace_policy_is_closed() -> None:
    assert YARA_X_NAMESPACE == "traceusb_rules"
    assert YARA_X_ALLOWED_MODULES == (
        "crx",
        "dex",
        "dotnet",
        "elf",
        "hash",
        "lnk",
        "macho",
        "math",
        "pe",
        "string",
        "time",
        "zip",
    )
