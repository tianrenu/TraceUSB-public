import asyncio

import pytest

from app.core.config import (
    get_minimax_api_key,
    get_minimax_api_key_values,
    get_minimax_status,
)
from app.services import minimax_client
from app.services.minimax_client import MiniMaxNotConfigured, create_message


def test_minimax_status_does_not_expose_key(monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "secret-value")

    status = get_minimax_status()

    assert status["configured"] is True
    assert "secret-value" not in str(status)


def test_minimax_status_false_without_environment_or_local_env(tmp_path, monkeypatch):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)

    status = get_minimax_status(config_dir=tmp_path)

    assert status == {
        "configured": False,
        "base_url": "https://api.minimaxi.com/anthropic",
        "model": "MiniMax-M3",
    }
    assert "MiniMax_API_KEY" not in str(status)


def test_minimax_environment_key_takes_priority_over_local_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "env-secret-value")
    (tmp_path / "local.env").write_text("MiniMax_API_KEY=local-secret-value\n", encoding="utf-8")

    assert get_minimax_api_key(config_dir=tmp_path) == "env-secret-value"
    status = get_minimax_status(config_dir=tmp_path)

    assert status["configured"] is True
    assert "env-secret-value" not in str(status)
    assert "local-secret-value" not in str(status)


def test_secret_scrubbing_collects_environment_and_inactive_portable_fallback(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("MiniMax_API_KEY", "env-secret-value")
    (tmp_path / "local.env").write_text(
        "MiniMax_API_KEY=local-secret-value\n",
        encoding="utf-8",
    )

    assert get_minimax_api_key_values(config_dir=tmp_path) == (
        "env-secret-value",
        "local-secret-value",
    )


def test_get_minimax_api_key_reads_portable_local_env(tmp_path, monkeypatch):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    (tmp_path / "local.env").write_text("MiniMax_API_KEY=portable-secret-value\n", encoding="utf-8")

    assert get_minimax_api_key(config_dir=tmp_path) == "portable-secret-value"
    assert "portable-secret-value" not in str(get_minimax_status(config_dir=tmp_path))


def test_get_minimax_api_key_defaults_to_traceusb_home_config(tmp_path, monkeypatch):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    traceusb_home = tmp_path / "traceusb"
    config_dir = traceusb_home / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "local.env").write_text("MiniMax_API_KEY=portable-home-key\n", encoding="utf-8")
    monkeypatch.setenv("TRACEUSB_HOME", str(traceusb_home))

    assert get_minimax_api_key() == "portable-home-key"
    status = get_minimax_status()

    assert status["configured"] is True
    assert "portable-home-key" not in str(status)


def test_create_message_raises_not_configured_without_key(tmp_path, monkeypatch):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    monkeypatch.delenv("TRACEUSB_FAKE_MINIMAX_RESPONSES", raising=False)

    with pytest.raises(MiniMaxNotConfigured) as exc_info:
        asyncio.run(create_message("Summarize evidence", config_dir=tmp_path))

    assert "MiniMax_API_KEY" in str(exc_info.value)
    assert "secret" not in str(exc_info.value).lower()


def test_create_message_uses_fake_minimax_response_sequence_without_api_key(monkeypatch):
    monkeypatch.delenv("MiniMax_API_KEY", raising=False)
    monkeypatch.setenv(
        "TRACEUSB_FAKE_MINIMAX_RESPONSES",
        '["{\\"action\\":\\"run_command\\",\\"command_text\\":\\"echo traceusb\\",\\"shell_type\\":\\"cmd\\"}",'
        '"{\\"action\\":\\"stop\\",\\"summary\\":\\"done\\",\\"next_steps\\":[]}"]',
    )
    monkeypatch.setattr(minimax_client, "_FAKE_RESPONSE_INDEX", 0)

    first = asyncio.run(create_message("first"))
    second = asyncio.run(create_message("second"))
    third = asyncio.run(create_message("third"))

    assert '"run_command"' in first
    assert '"stop"' in second
    assert third == second


def test_create_message_posts_anthropic_payload_and_hides_key(monkeypatch):
    api_key = "test-key-for-header"
    monkeypatch.setenv("MiniMax_API_KEY", api_key)
    monkeypatch.delenv("TRACEUSB_FAKE_MINIMAX_RESPONSES", raising=False)
    requests = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"content": [{"type": "text", "text": "hello"}]}

    class FakeAsyncClient:
        def __init__(self, *, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, *, json, headers):
            requests.append((url, json, headers, self.timeout))
            return FakeResponse()

    monkeypatch.setattr(minimax_client.httpx, "AsyncClient", FakeAsyncClient)

    result = asyncio.run(create_message("Summarize evidence", max_tokens=256))

    assert result == "hello"
    assert len(requests) == 1
    url, payload, headers, timeout = requests[0]
    assert url == "https://api.minimaxi.com/anthropic/v1/messages"
    assert payload == {
        "model": "MiniMax-M3",
        "max_tokens": 256,
        "messages": [{"role": "user", "content": "Summarize evidence"}],
    }
    assert set(headers) == {"x-api-key", "anthropic-version", "content-type"}
    assert headers["x-api-key"] == api_key
    assert headers["anthropic-version"] == "2023-06-01"
    assert headers["content-type"] == "application/json"
    assert timeout == 60
    assert api_key not in result


def test_create_message_concatenates_multiple_text_blocks(monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "test-key-for-text")
    monkeypatch.delenv("TRACEUSB_FAKE_MINIMAX_RESPONSES", raising=False)

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "content": [
                    {"type": "text", "text": "hello"},
                    {"type": "tool_use", "name": "ignored"},
                    {"type": "text", "text": "world"},
                ]
            }

    class FakeAsyncClient:
        def __init__(self, *, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, *, json, headers):
            return FakeResponse()

    monkeypatch.setattr(minimax_client.httpx, "AsyncClient", FakeAsyncClient)

    assert asyncio.run(create_message("Summarize evidence")) == "hello\nworld"
