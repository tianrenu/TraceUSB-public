from __future__ import annotations

from hashlib import sha256

from app.services.registry_hive_profile import (
    REGISTRY_HIVE_HELPER_SCRIPT,
    REGISTRY_HIVE_HELPER_SHA256,
    REGISTRY_HIVE_MAX_BYTES,
    REGISTRY_HIVE_MAX_IOC_CANDIDATES,
    REGISTRY_HIVE_MAX_KEYS,
    REGISTRY_HIVE_MAX_TOTAL_VALUES,
    REGISTRY_HIVE_MEMORY_HARD_LIMIT_BYTES,
    REGISTRY_HIVE_MEMORY_SOFT_LIMIT_BYTES,
    REGISTRY_HIVE_STDERR_LIMIT_BYTES,
    REGISTRY_HIVE_STDOUT_LIMIT_BYTES,
    REGISTRY_HIVE_TIMEOUT_SECONDS,
)


def test_registry_hive_helper_digest_and_resource_profile_are_locked() -> None:
    assert sha256(REGISTRY_HIVE_HELPER_SCRIPT.encode("utf-8")).hexdigest() == (
        REGISTRY_HIVE_HELPER_SHA256
    )
    assert REGISTRY_HIVE_MAX_BYTES == 512 * 1024 * 1024
    assert REGISTRY_HIVE_MAX_KEYS == 8
    assert REGISTRY_HIVE_MAX_TOTAL_VALUES == 256
    assert REGISTRY_HIVE_MAX_IOC_CANDIDATES == 100
    assert REGISTRY_HIVE_TIMEOUT_SECONDS == 45
    assert REGISTRY_HIVE_STDOUT_LIMIT_BYTES == 4 * 1024 * 1024
    assert REGISTRY_HIVE_STDERR_LIMIT_BYTES == 256 * 1024
    assert REGISTRY_HIVE_MEMORY_SOFT_LIMIT_BYTES == 768 * 1024 * 1024
    assert REGISTRY_HIVE_MEMORY_HARD_LIMIT_BYTES == 896 * 1024 * 1024


def test_registry_hive_helper_uses_only_locked_primary_hive_surface() -> None:
    script = REGISTRY_HIVE_HELPER_SCRIPT
    assert "from Registry import Registry as RegistryModule" in script
    assert "from Registry import RegistryParse" in script
    assert "traceusb.registry_hive_engine.v1" in script
    assert "transaction_logs_applied" in script
    assert "RegistryLog" not in script
    assert ".LOG1" not in script
    assert ".LOG2" not in script


def test_registry_hive_helper_has_no_network_install_or_command_surface() -> None:
    folded = REGISTRY_HIVE_HELPER_SCRIPT.casefold()
    for forbidden in (
        "urllib",
        "requests",
        "http://",
        "https://",
        "subprocess",
        "os.system",
        "shell=true",
        "pip install",
        "site-packages",
    ):
        assert forbidden not in folded
