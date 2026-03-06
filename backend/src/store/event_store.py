"""
Event store routing — returns the active ContextStore implementation.

Default: LanceDBStore (Free + Pro tier — zero install, file-based).
Team tier: PostgresStore (set STORAGE_BACKEND=postgres in env).

All callers import `get_store()` instead of instantiating directly.
"""

from __future__ import annotations

from src.models.settings import settings
from src.store.base import ContextStore

_store: ContextStore | None = None


def get_store() -> ContextStore:
    """Return the singleton store. Initialized once on first call."""
    global _store
    if _store is None:
        _store = _build_store()
    return _store


def _build_store() -> ContextStore:
    if settings.storage_backend == "postgres":
        # Team tier: PostgreSQL + pgvector (requires DATABASE_URL)
        from src.store.postgres_store import PostgresStore
        return PostgresStore()
    # Default: LanceDB (Free + Pro tier)
    from src.store.lancedb_store import LanceDBStore
    return LanceDBStore(settings.lancedb_path)


# Backward-compat alias used by older callers
EventStore = ContextStore
