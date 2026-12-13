"""Comptage de tokens et fenetrage d'historique (tiktoken)."""

from __future__ import annotations

import logging
import threading

logger = logging.getLogger("websearch-agent.tokens")

# Chargement paresseux et tente une seule fois : sans fichier en cache
# (TIKTOKEN_CACHE_DIR, pre-rempli dans l'image Docker), tiktoken telecharge
# l'encodage ; a l'import, cela bloquait le demarrage hors-ligne.
_UNLOADED = object()
_ENC: object = _UNLOADED
_enc_lock = threading.Lock()


def _encoding():
    global _ENC
    if _ENC is _UNLOADED:
        with _enc_lock:
            if _ENC is _UNLOADED:
                try:
                    import tiktoken

                    _ENC = tiktoken.get_encoding("cl100k_base")
                except Exception as exc:  # silent-ok: estimation par caracteres
                    logger.warning("tiktoken indisponible, estimation par caracteres: %s", exc)
                    _ENC = None
    return _ENC


def count(text: str) -> int:
    if not text:
        return 0
    enc = _encoding()
    if enc is None:
        return max(1, len(text) // 4)
    return len(enc.encode(text, disallowed_special=()))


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
