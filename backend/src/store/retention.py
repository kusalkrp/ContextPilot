"""
Retention policy enforcement.

Free tier: 30-day rolling window (soft delete → physical purge after 7 more days).
Pro tier: unlimited history.

Runs as a periodic background task — once per day is sufficient.
Works with both LanceDB (default) and Postgres (Team tier) via the storage adapter.
"""

from __future__ import annotations

import asyncio

import structlog

from src.models.settings import settings
from src.store.event_store import get_store

log = structlog.get_logger(__name__)


async def run_retention_pass() -> None:
    """Soft-delete old free-tier events, then physically purge old soft-deleted rows."""
    store = get_store()

    soft_deleted = await store.soft_delete_old_events(
        older_than_days=settings.free_tier_days
    )
    if soft_deleted:
        log.info("Retention: soft-deleted old events", count=soft_deleted)

    purged = await store.purge_deleted_events(deleted_before_days=7)
    if purged:
        log.info("Retention: purged soft-deleted events", count=purged)


async def run_retention_scheduler() -> None:
    """Run retention once per day in the background."""
    log.info("Retention scheduler started")
    while True:
        try:
            await run_retention_pass()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            log.error("Retention pass failed", error=str(exc))
        await asyncio.sleep(24 * 3600)
