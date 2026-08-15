import os
from enum import StrEnum
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values


MINIMAX_BASE_URL = "https://api.minimaxi.com/anthropic"
MINIMAX_MODEL = "MiniMax-M3"
ACTION_POLICY_PROFILE_ENV = "TRACEUSB_ACTION_POLICY_PROFILE"
ACTION_POLICY_VERSION = "traceusb.action_policy.5a.v1"


class ActionPolicyProfile(StrEnum):
    PROTOTYPE_FULL_ACCESS = "prototype_full_access"
    COMMERCIAL_5A = "commercial_5a"


def _read_local_env(config_dir: str | Path | None = None) -> dict[str, str | None]:
    for local_env_path in _local_env_path_candidates(config_dir):
        if local_env_path.exists():
            return dict(dotenv_values(local_env_path))
    return {}


def get_minimax_api_key(config_dir: str | Path | None = None) -> str | None:
    env_key = _clean_api_key(os.environ.get("MiniMax_API_KEY"))
    if env_key:
        return env_key

    local_key = _clean_api_key(_read_local_env(config_dir).get("MiniMax_API_KEY"))
    return local_key


def get_minimax_api_key_values(
    config_dir: str | Path | None = None,
) -> tuple[str, ...]:
    """Return every configured MiniMax credential value for secret scrubbing.

    Provider selection still uses :func:`get_minimax_api_key` and preserves
    environment-over-portable-file precedence.  Secret boundaries must be
    stricter: an inactive fallback value in ``config/local.env`` is still a
    credential that a Full-Access command can read and must never persist in a
    Case, response, log, or report.
    """

    env_key = _clean_api_key(os.environ.get("MiniMax_API_KEY"))
    local_key = _clean_api_key(_read_local_env(config_dir).get("MiniMax_API_KEY"))
    return tuple(
        dict.fromkeys(
            value
            for value in (env_key, local_key)
            if type(value) is str and value
        )
    )


def get_minimax_status(config_dir: str | Path | None = None) -> dict[str, str | bool]:
    return {
        "configured": get_minimax_api_key(config_dir=config_dir) is not None,
        "base_url": MINIMAX_BASE_URL,
        "model": MINIMAX_MODEL,
    }


def get_action_policy_profile(
    config_dir: str | Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> ActionPolicyProfile:
    source = os.environ if environment is None else environment
    raw_profile = source.get(ACTION_POLICY_PROFILE_ENV)
    if raw_profile is None:
        raw_profile = _read_local_env(config_dir).get(ACTION_POLICY_PROFILE_ENV)
    normalized = (
        ActionPolicyProfile.PROTOTYPE_FULL_ACCESS.value
        if raw_profile is None or not str(raw_profile).strip()
        else str(raw_profile).strip()
    )
    try:
        return ActionPolicyProfile(normalized)
    except ValueError as exc:
        raise ValueError(
            f"{ACTION_POLICY_PROFILE_ENV} must be one of: "
            + ", ".join(item.value for item in ActionPolicyProfile)
        ) from exc


def get_action_policy_status(
    config_dir: str | Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
) -> dict[str, str | bool]:
    profile = get_action_policy_profile(
        config_dir=config_dir,
        environment=environment,
    )
    return {
        "policy_version": ACTION_POLICY_VERSION,
        "profile": profile.value,
        "commercial_5a_enabled": profile is ActionPolicyProfile.COMMERCIAL_5A,
    }


def _clean_api_key(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _local_env_path_candidates(config_dir: str | Path | None) -> list[Path]:
    if config_dir is not None:
        return [Path(config_dir) / "local.env"]

    candidates: list[Path] = []
    traceusb_home = _clean_api_key(os.environ.get("TRACEUSB_HOME"))
    if traceusb_home:
        candidates.append(Path(traceusb_home) / "config" / "local.env")
    candidates.append(Path("config") / "local.env")
    return candidates
