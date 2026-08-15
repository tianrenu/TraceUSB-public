from __future__ import annotations

"""Server-owned MiniMax single-tool-turn compatibility policy.

The provider-native mapping is deliberately dormant by default.  A caller must
pass the enum value owned by the server; request, environment, or model output
strings are never coerced into enabling the compatibility path.
"""

from enum import Enum


MINIMAX_SINGLE_TOOL_TURN_POLICY_VERSION = (
    "traceusb.minimax_single_tool_turn_policy.v1"
)


class MiniMaxSingleToolTurnPolicy(str, Enum):
    REJECT = "reject"
    NATIVE_DISABLE_PARALLEL_V1 = "native_disable_parallel_v1"


def coerce_minimax_single_tool_turn_policy(
    value: MiniMaxSingleToolTurnPolicy,
) -> MiniMaxSingleToolTurnPolicy:
    """Require an explicit server-owned policy enum."""

    if not isinstance(value, MiniMaxSingleToolTurnPolicy):
        raise ValueError("MiniMax single-tool-turn policy must be server-owned.")
    return value


__all__ = [
    "MINIMAX_SINGLE_TOOL_TURN_POLICY_VERSION",
    "MiniMaxSingleToolTurnPolicy",
    "coerce_minimax_single_tool_turn_policy",
]
