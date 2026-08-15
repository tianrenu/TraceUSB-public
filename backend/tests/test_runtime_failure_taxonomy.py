from __future__ import annotations

from app.services.runtime_failure_taxonomy import (
    SERVER_OWNED_RUNTIME_FAILURE_CODES,
    is_server_owned_runtime_failure_code,
    safe_runtime_failure_detail,
    safe_runtime_interruption_detail,
)


def test_server_owned_runtime_failure_taxonomy_is_explicit_and_bounded():
    assert len(SERVER_OWNED_RUNTIME_FAILURE_CODES) == 23
    for code in SERVER_OWNED_RUNTIME_FAILURE_CODES:
        assert is_server_owned_runtime_failure_code(code)
        detail = safe_runtime_failure_detail(code, fallback="generic")
        assert detail
        assert "MiniMax_API_KEY" not in detail
        assert "runtime.json" not in detail


def test_unknown_runtime_failure_code_uses_generic_description():
    assert not is_server_owned_runtime_failure_code("runtime_provider_payload")
    assert safe_runtime_failure_detail(
        "runtime_provider_payload",
        fallback="Runtime protocol boundary failed.",
    ) == "Runtime protocol boundary failed."


def test_interruption_detail_keeps_only_server_authored_labels():
    assert safe_runtime_interruption_detail("soft budget stop") == "soft budget stop"
    assert (
        safe_runtime_interruption_detail(
            "provider payload path=C:\\customer\\runtime.json MiniMax_API_KEY=secret"
        )
        == "Runtime Turn was interrupted before a durable terminal state."
    )
