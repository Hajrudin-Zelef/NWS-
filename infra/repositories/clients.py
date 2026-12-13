"""Repository clients / logs d'appels (SQLAlchemy synchrone).

Conserve l'API publique historique de ``clients.py`` (mêmes fonctions, mêmes
valeurs de retour) sur une couche SQLAlchemy commune SQLite / PostgreSQL.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid

from sqlalchemy import delete, func, select, update

from infra.db import session_scope
from infra.models import Client, ClientLog

logger = logging.getLogger("nws.repo.clients")

AVAILABLE_SCOPES = {
    "read": "Lire les conversations et rechercher",
    "write": "Envoyer des messages et creer des threads",
    "admin": "Gerer les settings, clients et administration",
    "connector:read": "Utiliser les connecteurs installes",
    "mcp:tools": "Appeler les serveurs MCP installes",
}
DEFAULT_SCOPES = ["read", "write"]
DEFAULT_RATE_LIMIT = 30


def _generate_api_key() -> str:
    return f"ws_{secrets.token_hex(16)}"


def _generate_client_secret() -> str:
    return f"cs_{secrets.token_hex(20)}"


def _hash_value(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _hash_api_key(api_key: str) -> str:
    return _hash_value(api_key)


def _json_list(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except (json.JSONDecodeError, TypeError):
        logger.debug("liste JSON invalide ignoree", exc_info=True)
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


def _client_to_dict(client: Client) -> dict:
    try:
        scopes = json.loads(client.scopes or "[]")
    except (json.JSONDecodeError, TypeError):
        logger.debug("scopes invalides ignores", exc_info=True)
        scopes = []
    return {
        "id": client.id,
        "name": client.name,
        "description": client.description or "",
        "created_at": client.created_at,
        "last_used_at": client.last_used_at,
        "active": bool(client.active),
        "request_count": client.request_count or 0,
        "scopes": scopes,
        "rate_limit": client.rate_limit,
        "plan": (client.plan or "basic"),
        "concurrency": client.concurrency,
        "daily_request_cap": client.daily_request_cap or 0,
        "allowed_models": _json_list(client.allowed_models),
        "allowed_sources": _json_list(client.allowed_sources),
        "allowed_plugins": _json_list(client.allowed_plugins),
        "allowed_tools": _json_list(client.allowed_tools),
    }


def create_client(
    name: str,
    description: str = "",
    scopes: list[str] | None = None,
    rate_limit: int | None = None,
    plan: str = "basic",
) -> dict:
    if not name or len(name) > 80:
        raise ValueError("Le nom doit faire entre 1 et 80 caractères")
    if description and len(description) > 500:
        raise ValueError("La description ne doit pas dépasser 500 caractères")
    from core.plans import PLANS, get as get_plan

    plan_spec = get_plan(plan)
    if plan_spec.name not in PLANS:
        raise ValueError("Plan inconnu")
    if rate_limit is None:
        rate_limit = plan_spec.rate_limit
    if rate_limit < 0 or rate_limit > 10000:
        raise ValueError("Le rate limit doit être 0 (illimite) ou entre 1 et 10000")

    client_id = str(uuid.uuid4())
    api_key = _generate_api_key()
    client_secret = _generate_client_secret()
    scopes = scopes if scopes is not None else DEFAULT_SCOPES.copy()
    now = time.time()

    with session_scope() as session:
        session.add(
            Client(
                id=client_id,
                name=name,
                api_key_hash=_hash_api_key(api_key),
                client_secret_hash=_hash_value(client_secret),
                description=description,
                created_at=now,
                active=1,
                request_count=0,
                scopes=json.dumps(scopes),
                rate_limit=rate_limit,
                plan=plan_spec.name,
            )
        )
    logger.info("Client créé: %s (%s)", name, client_id)
    return {
        "id": client_id,
        "name": name,
        "api_key": api_key,
        "client_secret": client_secret,
        "description": description,
        "scopes": scopes,
        "rate_limit": rate_limit,
        "plan": plan_spec.name,
        "created_at": now,
        "active": True,
        "request_count": 0,
        "allowed_models": [],
        "allowed_sources": [],
        "allowed_plugins": [],
        "allowed_tools": [],
    }


def list_clients(include_inactive: bool = False) -> list[dict]:
    with session_scope() as session:
        stmt = select(Client).order_by(Client.created_at.desc())
        if not include_inactive:
            stmt = stmt.where(Client.active == 1)
        return [_client_to_dict(c) for c in session.execute(stmt).scalars()]


def get_client(client_id: str) -> dict | None:
    with session_scope() as session:
        client = session.get(Client, client_id)
        return _client_to_dict(client) if client else None


def get_client_by_api_key(api_key: str) -> dict | None:
    with session_scope() as session:
        client = session.execute(
            select(Client).where(Client.api_key_hash == _hash_api_key(api_key))
        ).scalar_one_or_none()
        if client and client.active:
            return _client_to_dict(client)
        return None


def authenticate_client(client_id: str, client_secret: str) -> dict | None:
    with session_scope() as session:
        client = session.get(Client, client_id)
        if not client or not client.active or not client.client_secret_hash:
            return None
        if not hmac.compare_digest(
            _hash_value(client_secret), client.client_secret_hash
        ):
            return None
        return _client_to_dict(client)


def _set_active(client_id: str, active: int) -> bool:
    with session_scope() as session:
        result = session.execute(
            update(Client).where(Client.id == client_id).values(active=active)
        )
        return result.rowcount > 0


def deactivate_client(client_id: str) -> bool:
    return _set_active(client_id, 0)


def activate_client(client_id: str) -> bool:
    return _set_active(client_id, 1)


def delete_client(client_id: str) -> bool:
    with session_scope() as session:
        client = session.get(Client, client_id)
        if client is None:
            return False
        session.execute(delete(ClientLog).where(ClientLog.client_id == client_id))
        session.delete(client)
        return True


def regenerate_api_key(client_id: str) -> dict | None:
    client = get_client(client_id)
    if not client:
        return None
    new_api_key = _generate_api_key()
    new_secret = _generate_client_secret()
    with session_scope() as session:
        session.execute(
            update(Client)
            .where(Client.id == client_id)
            .values(
                api_key_hash=_hash_api_key(new_api_key),
                client_secret_hash=_hash_value(new_secret),
            )
        )
    logger.info("Clé régénérée pour client: %s (%s)", client["name"], client_id)
    return {
        "id": client_id,
        "name": client["name"],
        "api_key": new_api_key,
        "client_secret": new_secret,
    }


def update_client_scopes(client_id: str, scopes: list[str]) -> dict | None:
    if not get_client(client_id):
        return None
    invalid = set(scopes) - set(AVAILABLE_SCOPES.keys())
    if invalid:
        raise ValueError(f"Scopes invalides: {', '.join(invalid)}")
    with session_scope() as session:
        session.execute(
            update(Client).where(Client.id == client_id).values(scopes=json.dumps(scopes))
        )
    return get_client(client_id)


def update_client_plan(client_id: str, plan: str) -> dict | None:
    from core.plans import get as get_plan

    if not get_client(client_id):
        return None
    spec = get_plan(plan)
    with session_scope() as session:
        session.execute(
            update(Client)
            .where(Client.id == client_id)
            .values(plan=spec.name, rate_limit=spec.rate_limit)
        )
    return get_client(client_id)


def update_client_rate_limit(client_id: str, rate_limit: int) -> dict | None:
    if not get_client(client_id):
        return None
    if rate_limit < 0 or rate_limit > 10000:
        raise ValueError("Rate limit doit etre 0 (illimite) ou entre 1 et 10000")
    with session_scope() as session:
        session.execute(
            update(Client).where(Client.id == client_id).values(rate_limit=rate_limit)
        )
    return get_client(client_id)


def _clean_list(values: list[str] | None, label: str) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list):
        raise ValueError(f"{label} doit etre une liste")
    cleaned = []
    for value in values:
        text = str(value).strip()
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned[:200]


def update_client_restrictions(
    client_id: str,
    allowed_models: list[str] | None = None,
    allowed_sources: list[str] | None = None,
    allowed_plugins: list[str] | None = None,
    allowed_tools: list[str] | None = None,
) -> dict | None:
    """Met a jour les restrictions fournies (None = laisser inchange)."""
    if not get_client(client_id):
        return None
    values: dict[str, str] = {}
    if allowed_models is not None:
        values["allowed_models"] = json.dumps(_clean_list(allowed_models, "allowed_models"))
    if allowed_sources is not None:
        values["allowed_sources"] = json.dumps(_clean_list(allowed_sources, "allowed_sources"))
    if allowed_plugins is not None:
        values["allowed_plugins"] = json.dumps(_clean_list(allowed_plugins, "allowed_plugins"))
    if allowed_tools is not None:
        values["allowed_tools"] = json.dumps(_clean_list(allowed_tools, "allowed_tools"))
    if values:
        with session_scope() as session:
            session.execute(update(Client).where(Client.id == client_id).values(**values))
    return get_client(client_id)


def update_client_quota(
    client_id: str,
    concurrency: int | None,
    daily_request_cap: int,
) -> dict | None:
    if not get_client(client_id):
        return None
    if concurrency is not None:
        if not isinstance(concurrency, int) or concurrency < 1 or concurrency > 64:
            raise ValueError("concurrency doit etre entre 1 et 64 (ou null)")
    if not isinstance(daily_request_cap, int) or daily_request_cap < 0 or daily_request_cap > 1_000_000:
        raise ValueError("daily_request_cap doit etre 0 (illimite) ou entre 1 et 1000000")
    with session_scope() as session:
        session.execute(
            update(Client)
            .where(Client.id == client_id)
            .values(concurrency=concurrency, daily_request_cap=daily_request_cap)
        )
    return get_client(client_id)


def log_request(
    client_id: str,
    endpoint: str,
    method: str,
    status_code: int,
    ip_address: str = "",
    user_agent: str = "",
    metadata: dict | None = None,
):
    now = time.time()
    query = tools_used = path = models_used = ""
    response_time_ms = 0
    cached = 0
    if metadata:
        query = str(metadata.get("query", ""))[:100]
        tools_used = ",".join(metadata.get("tools_used", []))[:200]
        path = str(metadata.get("path", ""))[:200]
        models_used = ",".join(metadata.get("models_used", []))[:200]
        response_time_ms = metadata.get("response_time_ms", 0)
        cached = 1 if metadata.get("cached", False) else 0

    with session_scope() as session:
        session.add(
            ClientLog(
                client_id=client_id,
                endpoint=endpoint[:200],
                method=method[:10],
                status_code=status_code,
                ip_address=str(ip_address)[:45],
                user_agent=str(user_agent)[:200],
                timestamp=now,
                query=query,
                tools_used=tools_used,
                path=path,
                models_used=models_used,
                response_time_ms=response_time_ms,
                cached=cached,
            )
        )
        session.execute(
            update(Client)
            .where(Client.id == client_id)
            .values(request_count=Client.request_count + 1, last_used_at=now)
        )


def get_client_logs(client_id: str, limit: int = 50) -> list[dict]:
    with session_scope() as session:
        rows = session.execute(
            select(ClientLog)
            .where(ClientLog.client_id == client_id)
            .order_by(ClientLog.timestamp.desc())
            .limit(limit)
        ).scalars()
        return [_log_to_dict(r) for r in rows]


def list_recent_logs(limit: int = 50) -> list[dict]:
    """Derniers appels toutes apps confondues (inspecteur admin)."""
    with session_scope() as session:
        rows = session.execute(
            select(ClientLog).order_by(ClientLog.timestamp.desc()).limit(max(1, min(limit, 200)))
        ).scalars()
        return [_log_to_dict(row) for row in rows]


def get_last_client_log(client_id: str, endpoint: str) -> dict | None:
    """Dernier log pour un client/endpoint (tests, diagnostic)."""
    with session_scope() as session:
        row = session.execute(
            select(ClientLog)
            .where(ClientLog.client_id == client_id, ClientLog.endpoint == endpoint)
            .order_by(ClientLog.timestamp.desc())
            .limit(1)
        ).scalar_one_or_none()
        return _log_to_dict(row) if row else None


def _log_to_dict(row: ClientLog) -> dict:
    return {
        "id": row.id,
        "client_id": row.client_id,
        "endpoint": row.endpoint,
        "method": row.method,
        "status_code": row.status_code,
        "ip_address": row.ip_address,
        "user_agent": row.user_agent,
        "timestamp": row.timestamp,
        "query": row.query,
        "tools_used": row.tools_used,
        "path": row.path,
        "models_used": row.models_used,
        "response_time_ms": row.response_time_ms,
        "cached": row.cached,
    }


def get_client_stats() -> dict:
    with session_scope() as session:
        total = session.execute(select(func.count()).select_from(Client)).scalar_one()
        active = session.execute(
            select(func.count()).select_from(Client).where(Client.active == 1)
        ).scalar_one()
        total_requests = session.execute(
            select(func.coalesce(func.sum(Client.request_count), 0))
        ).scalar_one()
        top = session.execute(
            select(Client.name, Client.request_count, Client.last_used_at)
            .where(Client.active == 1)
            .order_by(Client.request_count.desc())
            .limit(5)
        ).all()
    return {
        "total_clients": total,
        "active_clients": active,
        "total_requests": total_requests,
        "top_clients": [
            {"name": name, "request_count": count, "last_used_at": last}
            for name, count, last in top
        ],
    }


# --- Helpers pour les tests / diagnostic (remplacent clients._get_db) ---


def column_names(table: str = "clients") -> list[str]:
    from sqlalchemy import inspect

    from infra.db import get_engine

    return [c["name"] for c in inspect(get_engine()).get_columns(table)]


def raw_client_row(client_id: str) -> dict | None:
    """Ligne brute (tous les champs, hash compris) — usage test/diagnostic."""
    with session_scope() as session:
        client = session.get(Client, client_id)
        if client is None:
            return None
        return {
            "id": client.id,
            "name": client.name,
            "api_key_hash": client.api_key_hash,
            "client_secret_hash": client.client_secret_hash,
            "description": client.description,
            "created_at": client.created_at,
            "last_used_at": client.last_used_at,
            "active": client.active,
            "request_count": client.request_count,
            "scopes": client.scopes,
            "rate_limit": client.rate_limit,
            "plan": client.plan,
        }
