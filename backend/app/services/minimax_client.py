import json
import os
from pathlib import Path
from typing import Any

import httpx

from app.core.config import MINIMAX_BASE_URL, MINIMAX_MODEL, get_minimax_api_key


MESSAGES_ENDPOINT = "/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


class MiniMaxNotConfigured(RuntimeError):
    pass


_FAKE_RESPONSE_INDEX = 0


async def create_message(
    prompt: str,
    max_tokens: int = 1200,
    *,
    config_dir: str | Path | None = None,
) -> str:
    fake_response = _fake_minimax_response()
    if fake_response is not None:
        return fake_response

    api_key = get_minimax_api_key(config_dir=config_dir)
    if api_key is None:
        raise MiniMaxNotConfigured("MiniMax is not configured. Set MiniMax_API_KEY.")

    payload = {
        "model": MINIMAX_MODEL,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "content-type": "application/json",
    }
    url = f"{MINIMAX_BASE_URL.rstrip('/')}{MESSAGES_ENDPOINT}"

    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()

    return _extract_text(data)


def _fake_minimax_response() -> str | None:
    raw_value = os.environ.get("TRACEUSB_FAKE_MINIMAX_RESPONSES")
    if not raw_value:
        return None

    global _FAKE_RESPONSE_INDEX
    try:
        parsed = json.loads(raw_value)
    except json.JSONDecodeError:
        return raw_value

    if isinstance(parsed, str):
        return parsed
    if isinstance(parsed, list) and parsed:
        index = min(_FAKE_RESPONSE_INDEX, len(parsed) - 1)
        _FAKE_RESPONSE_INDEX += 1
        selected = parsed[index]
        return selected if isinstance(selected, str) else json.dumps(selected, ensure_ascii=False)
    return ""


def _extract_text(data: dict[str, Any]) -> str:
    content = data.get("content", [])
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    text_blocks = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        text = block.get("text", "")
        if text:
            text_blocks.append(text)
    return "\n".join(text_blocks)
