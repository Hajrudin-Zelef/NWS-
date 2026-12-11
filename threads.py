"""Threads de conversation — persistance via SQLAlchemy (SQLite / PostgreSQL).

Ce module conserve **l'API publique historique** (``create_thread``,
``add_message``, ``get_thread``, …) mais délègue désormais à
``infra.repositories.threads``. Les routes n'ont donc pas à changer, et le même
code fonctionne en mode Simple (SQLite) et Échelle (PostgreSQL).
"""

from __future__ import annotations

from infra.repositories import threads as _repo

# --- API publique (compatibilité) ---
get_thread_summary = _repo.get_thread_summary
set_thread_summary = _repo.set_thread_summary
get_thread_context_tokens = _repo.get_thread_context_tokens
create_thread = _repo.create_thread
add_message = _repo.add_message
get_thread = _repo.get_thread
list_threads = _repo.list_threads
delete_thread = _repo.delete_thread
get_thread_context = _repo.get_thread_context

# --- Helpers (remplacent les accès directs à l'ancien _get_db) ---
get_messages = _repo.get_messages
export_threads = _repo.export_threads
delete_all = _repo.delete_all
