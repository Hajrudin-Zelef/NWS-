"""Modèles SQLAlchemy (schéma partagé SQLite / PostgreSQL).

Les noms de tables et de colonnes reprennent **exactement** le schéma SQLite
historique, afin que les données existantes restent lisibles et que la migration
Simple → Échelle soit directe.

Le portage est incrémental : ce module est enrichi au fur et à mesure
(threads/messages ici ; clients, api_calls, métriques ensuite).
"""

from __future__ import annotations

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Thread(Base):
    __tablename__ = "threads"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    client_id: Mapped[str] = mapped_column(String, nullable=False, default="", index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        Index("idx_messages_thread", "thread_id"),
        Index("idx_messages_thread_created", "thread_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("threads.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    # Nom de colonne historique « metadata » (attribut renommé car réservé).
    meta: Mapped[str] = mapped_column("metadata", Text, default="{}")


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    api_key_hash: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    client_secret_hash: Mapped[str] = mapped_column(
        String, unique=True, nullable=False, default=""
    )
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[float] = mapped_column(Float, nullable=False)
    last_used_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    active: Mapped[int] = mapped_column(Integer, default=1)
    request_count: Mapped[int] = mapped_column(Integer, default=0)
    scopes: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    rate_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    plan: Mapped[str] = mapped_column(String, nullable=False, default="basic")
    concurrency: Mapped[int | None] = mapped_column(Integer, nullable=True)
    daily_request_cap: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    allowed_models: Mapped[str] = mapped_column(Text, nullable=False, default="")
    allowed_sources: Mapped[str] = mapped_column(Text, nullable=False, default="")
    allowed_plugins: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    allowed_tools: Mapped[str] = mapped_column(Text, nullable=False, default="[]")


class ClientLog(Base):
    __tablename__ = "client_logs"
    __table_args__ = (
        Index("idx_client_logs_client", "client_id"),
        Index("idx_client_logs_timestamp", "timestamp"),
        Index("idx_client_logs_client_time", "client_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str | None] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), nullable=True
    )
    endpoint: Mapped[str] = mapped_column(String, nullable=False)
    method: Mapped[str] = mapped_column(String, nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    timestamp: Mapped[float] = mapped_column(Float, nullable=False)
    query: Mapped[str | None] = mapped_column(Text, nullable=True)
    tools_used: Mapped[str | None] = mapped_column(Text, nullable=True)
    path: Mapped[str | None] = mapped_column(String, nullable=True)
    models_used: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cached: Mapped[int] = mapped_column(Integer, default=0)
