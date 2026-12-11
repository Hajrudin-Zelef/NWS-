"""Comptage de tokens et fenetrage d'historique (tiktoken)."""

from __future__ import annotations

import logging

logger = logging.getLogger("websearch-agent.tokens")

try:
    import tiktoken

    _ENC = tiktoken.get_encoding("cl100k_base")
except Exception as exc:  # pragma: no cover - dependance de secours
    logger.warning("tiktoken indisponible, estimation par caracteres: %s", exc)
    _ENC = None


def count(text: str) -> int:
    if not text:
        return 0
    if _ENC is None:
        return max(1, len(text) // 4)
    return len(_ENC.encode(text, disallowed_special=()))


def count_message(message: dict) -> int:
    total = 4
    total += count(str(message.get("content") or ""))
    for call in message.get("tool_calls") or []:
        total += count(str(call))
    return total


def count_messages(messages: list[dict]) -> int:
    return sum(count_message(m) for m in messages)


def fit_messages(messages: list[dict], max_tokens: int) -> list[dict]:
    """Garde le message systeme puis les messages les plus recents dans le budget."""
    if not messages:
        return []
    system = [m for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]
    budget = max(0, max_tokens - count_messages(system))
    kept: list[dict] = []
    for message in reversed(rest):
        cost = count_message(message)
        if cost > budget:
            break
        budget -= cost
        kept.append(message)
    kept.reverse()
    return system + kept
