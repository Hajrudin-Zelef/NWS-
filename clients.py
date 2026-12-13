"""Clients API — gestion des clés d'API pour les apps connectées.

Ce module conserve **l'API publique historique** (``create_client``,
``get_client``, ``log_request``, …) et les constantes de scopes, mais délègue
toute la persistance à ``infra.repositories.clients`` (SQLAlchemy, SQLite ou
PostgreSQL). Les routes n'ont donc pas à changer.
"""

from __future__ import annotations

from infra.repositories.clients import (
    AVAILABLE_SCOPES,
    DEFAULT_RATE_LIMIT,
    DEFAULT_SCOPES,
    _generate_api_key,
    _generate_client_secret,
    _hash_api_key,
    _hash_value,
    activate_client,
    authenticate_client,
    column_names,
    create_client,
    deactivate_client,
    delete_client,
    get_client,
    get_client_by_api_key,
    get_client_logs,
    get_client_stats,
    get_last_client_log,
    list_recent_logs,
    list_clients,
    log_request,
    raw_client_row,
    regenerate_api_key,
    update_client_plan,
    update_client_quota,
    update_client_rate_limit,
    update_client_restrictions,
    update_client_scopes,
)

__all__ = [
    "AVAILABLE_SCOPES",
    "DEFAULT_RATE_LIMIT",
    "DEFAULT_SCOPES",
    "activate_client",
    "authenticate_client",
    "column_names",
    "create_client",
    "deactivate_client",
    "delete_client",
    "get_client",
    "get_client_by_api_key",
    "get_client_logs",
    "get_client_stats",
    "get_last_client_log",
    "list_recent_logs",
    "list_clients",
    "log_request",
    "raw_client_row",
    "regenerate_api_key",
    "update_client_plan",
    "update_client_quota",
    "update_client_rate_limit",
    "update_client_restrictions",
    "update_client_scopes",
]
