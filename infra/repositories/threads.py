"""Repository threads / messages (SQLAlchemy synchrone).

Conserve l'API publique historique de ``threads.py`` (mêmes noms, mêmes
signatures, mêmes valeurs de retour), mais sur une couche SQLAlchemy qui
fonctionne à l'identique sur SQLite et PostgreSQL.
"""

from __future__ import annotations

import json
import logging
import time
import uuid

from sqlalchemy import delete, select

from infra.db import session_scope
from infra.models import Message, Thread

logger = logging.getLogger("nws.repo.threads")


def get_thread_summary(thread_id: str) -> str:
    with session_scope() as session:
        thread = session.get(Thread, thread_id)
        return (thread.summary or "") if thread else ""


def set_thread_summary(thread_id: str, summary: str) -> None:
    with session_scope() as session:
        thread = session.get(Thread, thread_id)
        if thread is not None:
            thread.summary = summary


def create_thread(first_question: str, client_id: str = "") -> str:
    thread_id = str(uuid.uuid4())
    now = time.time()
    title = first_question[:100].strip()
    with session_scope() as session:
        session.add(
            Thread(
                id=thread_id,
                client_id=client_id,
                title=title,
                created_at=now,
                updated_at=now,
                summary="",
            )
        )
        # Insère le thread avant le message : sans relationship() explicite,
        # l'ordre des INSERT n'est pas garanti et la FK messages.thread_id
        # échouerait selon l'ordre de traitement des mappers.
        session.flush()
        session.add(
            Message(
                id=str(uuid.uuid4()),
                thread_id=thread_id,
                role="user",
                content=first_question,
                created_at=now,
                meta="{}",
            )
        )
    logger.info("Thread cree: %s (%s)", thread_id[:8], title[:50])
    return thread_id


def add_message(
    thread_id: str, role: str, content: str, metadata: dict | None = None
) -> str:
    message_id = str(uuid.uuid4())
    now = time.time()
    with session_scope() as session:
        session.add(
            Message(
                id=message_id,
                thread_id=thread_id,
                role=role,
                content=content,
                created_at=now,
                meta=json.dumps(metadata or {}),
            )
        )
        thread = session.get(Thread, thread_id)
        if thread is not None:
            thread.updated_at = now
    return message_id


def _thread_to_dict(session, thread: Thread) -> dict:
    rows = list(
        session.execute(
            select(Message)
            .where(Message.thread_id == thread.id)
            .order_by(Message.created_at)
        ).scalars()
    )
    messages = [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "created_at": m.created_at,
            "metadata": json.loads(m.meta) if m.meta else {},
        }
        for m in rows
    ]
    return {
        "id": thread.id,
        "title": thread.title,
        "created_at": thread.created_at,
        "updated_at": thread.updated_at,
        "messages": messages,
    }


def get_thread(thread_id: str, client_id: str = "") -> dict | None:
    with session_scope() as session:
        thread = session.get(Thread, thread_id)
        if thread is None or (client_id and thread.client_id != client_id):
            return None
        return _thread_to_dict(session, thread)


def list_threads(limit: int = 50, client_id: str = "") -> list[dict]:
    with session_scope() as session:
        stmt = select(Thread).order_by(Thread.updated_at.desc()).limit(limit)
        if client_id:
            stmt = (
                select(Thread)
                .where(Thread.client_id == client_id)
                .order_by(Thread.updated_at.desc())
                .limit(limit)
            )
        rows = session.execute(stmt).scalars()
        return [
            {
                "id": t.id,
                "title": t.title,
                "created_at": t.created_at,
                "updated_at": t.updated_at,
            }
            for t in rows
        ]


def delete_thread(thread_id: str, client_id: str = "") -> bool:
    with session_scope() as session:
        thread = session.get(Thread, thread_id)
        if thread is None or (client_id and thread.client_id != client_id):
            return False
        session.execute(delete(Message).where(Message.thread_id == thread_id))
        session.delete(thread)
    logger.info("Thread supprime: %s", thread_id[:8])
    return True


def get_thread_context(
    thread_id: str, max_messages: int = 10, client_id: str = ""
) -> list[dict]:
    with session_scope() as session:
        thread = session.get(Thread, thread_id)
        if thread is None or (client_id and thread.client_id != client_id):
            return []
        rows = session.execute(
            select(Message.role, Message.content)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at.desc())
            .limit(max_messages)
        ).all()
    return [{"role": role, "content": content} for role, content in reversed(rows)]


def get_thread_context_tokens(
    thread_id: str, max_tokens: int = 16000, client_id: str = "",
    max_messages: int | None = None,
) -> tuple[str, list[dict]]:
    from core.tokens import fit_messages

    with session_scope() as session:
        thread = session.get(Thread, thread_id)
        if thread is None or (client_id and thread.client_id != client_id):
            return "", []
        summary = thread.summary or ""
        rows = session.execute(
            select(Message.role, Message.content)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at)
        ).all()

    messages = [{"role": role, "content": content} for role, content in rows]
    if max_messages is not None and max_messages > 0:
        messages = messages[-max_messages:]
    if summary:
        messages = [
            {"role": "user", "content": f"Resume des echanges precedents:\n{summary}"}
        ] + messages
    return summary, fit_messages(messages, max_tokens)


# --- Helpers pour les accès autrefois faits via threads._get_db() ---


def get_messages(thread_id: str) -> list[dict]:
    """Messages bruts (role, content) dans l'ordre chronologique."""
    with session_scope() as session:
        rows = session.execute(
            select(Message.role, Message.content)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at)
        ).all()
    return [{"role": role, "content": content} for role, content in rows]


def export_threads() -> list[dict]:
    """Export complet (threads + messages) pour l'admin."""
    with session_scope() as session:
        threads = list(
            session.execute(
                select(Thread).order_by(Thread.created_at.desc())
            ).scalars()
        )
        return [_thread_to_dict(session, t) for t in threads]


def delete_all() -> None:
    """Supprime tout l'historique (messages puis threads)."""
    with session_scope() as session:
        session.execute(delete(Message))
        session.execute(delete(Thread))
