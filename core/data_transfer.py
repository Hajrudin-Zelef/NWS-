"""Import de conversations (JSON) vers la base NWS.

Validation stricte avant écriture : structure, rôles, tailles, limites.
Aucun secret, aucune donnée de configuration.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

MAX_THREADS = 1000
MAX_MESSAGES = 10_000
MAX_CONTENT = 100_000
ROLES = {"user", "assistant", "system", "tool"}


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):  # silent-ok: date invalide -> defaut
        return default


def import_conversations(payload: Any, dry_run: bool = True) -> dict:
    if isinstance(payload, dict):
        payload = payload.get("threads")
    if not isinstance(payload, list):
        raise ValueError("Format attendu : liste de conversations ou {threads: [...]}.")
    if len(payload) > MAX_THREADS:
        raise ValueError(f"Trop de conversations (max {MAX_THREADS}).")

    normalized: list[dict] = []
    total_messages = 0
    now = time.time()
    for index, thread in enumerate(payload):
        if not isinstance(thread, dict):
            raise ValueError(f"Conversation #{index + 1} invalide.")
        messages = thread.get("messages")
        if not isinstance(messages, list) or not messages:
            raise ValueError(f"Conversation #{index + 1} sans messages.")
        total_messages += len(messages)
        if total_messages > MAX_MESSAGES:
            raise ValueError(f"Trop de messages (max {MAX_MESSAGES}).")
        clean_messages = []
        for message in messages:
            if not isinstance(message, dict):
                raise ValueError(f"Message invalide dans la conversation #{index + 1}.")
            role = str(message.get("role") or "user").lower()
            if role not in ROLES:
                raise ValueError(f"Role invalide : {role!r}.")
            content = message.get("content")
            if not isinstance(content, str) or len(content) > MAX_CONTENT:
                raise ValueError("Contenu de message invalide ou trop long.")
            clean_messages.append({
                "role": role,
                "content": content,
                "created_at": _number(message.get("created_at"), now),
                "metadata": message.get("metadata") if isinstance(message.get("metadata"), dict) else {},
            })
        title = str(thread.get("title") or clean_messages[0]["content"][:100]).strip()[:200]
        created = _number(thread.get("created_at"), clean_messages[0]["created_at"])
        updated = _number(thread.get("updated_at"), clean_messages[-1]["created_at"])
        normalized.append({
            "title": title or "Conversation importee",
            "created_at": created,
            "updated_at": updated,
            "messages": clean_messages,
        })

    summary = {"dry_run": dry_run, "threads": len(normalized), "messages": total_messages}
    if dry_run:
        return summary

    from infra.db import session_scope
    from infra.models import Message, Thread

    with session_scope() as session:
        for thread in normalized:
            thread_id = str(uuid.uuid4())
            session.add(
                Thread(
                    id=thread_id,
                    client_id="",
                    title=thread["title"],
                    created_at=thread["created_at"],
                    updated_at=thread["updated_at"],
                    summary="",
                )
            )
            session.flush()
            for message in thread["messages"]:
                session.add(
                    Message(
                        id=str(uuid.uuid4()),
                        thread_id=thread_id,
                        role=message["role"],
                        content=message["content"],
                        created_at=message["created_at"],
                        meta=json.dumps(message["metadata"], ensure_ascii=False),
                    )
                )
    return {**summary, "imported": True}
