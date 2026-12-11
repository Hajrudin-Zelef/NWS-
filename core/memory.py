"""
Resume glissant des threads longs (execution en arriere-plan).

Au-dela d'un seuil de tokens, les echanges les plus anciens sont condenses par un
appel LLM court. Le resume est stocke sur le thread et reutilise a la place des
messages tronques. Aucune latence pour l'utilisateur : la fonction est planifiee
apres l'envoi de la reponse.
"""

from __future__ import annotations

import logging

from core.model_catalog import DEFAULT_MODEL, resolve
from core.opencode import client_for, reasoning_kwargs, session_id
from core.secrets import get_secret
from core.tokens import count_messages

logger = logging.getLogger("websearch-agent.memory")

DEFAULT_THRESHOLD = 12000
SUMMARY_MAX_CHARS = 900


def _messages(thread_id: str) -> list[dict]:
    import threads

    return threads.get_messages(thread_id)


def needs_summary(thread_id: str, threshold: int = DEFAULT_THRESHOLD) -> bool:
    import threads

    messages = _messages(thread_id)
    summary = threads.get_thread_summary(thread_id)
    payload = ([{"role": "user", "content": summary}] if summary else []) + messages
    return count_messages(payload) > threshold


async def maybe_summarize(thread_id: str, model_id: str | None = None,
                          threshold: int = DEFAULT_THRESHOLD) -> bool:
    """Condense les messages anciens si le thread depasse le seuil."""
    if not get_secret("OPENCODE_API_KEY"):
        return False
    import threads

    if not needs_summary(thread_id, threshold):
        return False
    messages = _messages(thread_id)
    if len(messages) < 6:
        return False
    older = messages[: max(2, len(messages) // 2)]
    previous = threads.get_thread_summary(thread_id)
    meta = resolve(model_id or DEFAULT_MODEL)
    transcript = "\n".join(f"{m['role']}: {m['content'][:600]}" for m in older)
    prompt = (
        "Condense la conversation suivante en un resume factuel de 200 mots maximum, "
        "en conservant les decisions, chiffres et conclusions utiles. "
        "Ne rajoute aucune information.\n\n"
        + (f"Resume precedent:\n{previous}\n\n" if previous else "")
        + transcript
    )
    try:
        client = client_for(meta["id"], 40.0, session_id("memory", thread_id))
        response = await client.chat.completions.create(
            model=meta["id"],
            messages=[{"role": "user", "content": prompt}],
            max_tokens=400,
            **reasoning_kwargs(meta["id"]),
        )
        summary = (response.choices[0].message.content or "").strip()[:SUMMARY_MAX_CHARS]
        if not summary:
            return False
        await __import__("asyncio").to_thread(threads.set_thread_summary, thread_id, summary)
        logger.info("resume glissant mis a jour pour %s (%d chars)", thread_id, len(summary))
        return True
    except Exception as exc:
        logger.warning("resume glissant echoue: %s", exc, exc_info=True)
        return False
