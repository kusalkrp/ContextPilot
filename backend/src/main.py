"""
ContextPilot FastAPI backend — entry point.

Runs at http://127.0.0.1:7723 (local only, never exposed to LAN/WAN).
No PostgreSQL or Redis required for Free + Pro tiers — all storage is
embedded (LanceDB + diskcache).
"""

from __future__ import annotations

import asyncio

import structlog
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.active_project import router as active_project_router
from src.api.routes import router
from src.api.snapshots import router as snapshots_router
from src.billing.stripe_webhooks import router as billing_router
from src.ingestion.embedder import check_fingerprint_consistency
from src.ingestion.worker import run_ingestion_worker
from src.models.settings import settings
from src.store.diskcache_store import init_cache
from src.store.retention import run_retention_scheduler
from src.sync.routes import router as sync_router

log = structlog.get_logger(__name__)

app = FastAPI(
    title="ContextPilot",
    description="AI Memory Layer for Developer Workflows",
    version="0.1.0",
    docs_url="/docs",
    redoc_url=None,
)

# CORS: allow only localhost origins (browser extension + VS Code webview)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:*", "http://127.0.0.1:*"],
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(router)
app.include_router(active_project_router)
app.include_router(snapshots_router)
app.include_router(sync_router)
app.include_router(billing_router)

_worker_task: asyncio.Task | None = None


@app.on_event("startup")
async def startup() -> None:
    global _worker_task

    log.info(
        "ContextPilot backend starting",
        host=settings.host,
        port=settings.port,
        storage=settings.storage_backend,
    )

    # Initialize embedded stores (no network calls, instant)
    init_cache(settings.diskcache_path)

    # Initialize LanceDB store singleton (creates ~/.contextpilot/data/ if absent)
    from src.store.event_store import get_store
    get_store()

    # Warn if embedding model changed since last run (silent, non-blocking)
    check_fingerprint_consistency()

    # Start background workers
    _worker_task = asyncio.create_task(run_ingestion_worker(), name="ingestion_worker")
    asyncio.create_task(run_retention_scheduler(), name="retention_scheduler")

    _worker_task.add_done_callback(
        lambda t: log.error("Ingestion worker died", exc=t.exception())
        if t.exception()
        else None
    )

    log.info("ContextPilot backend ready")


@app.on_event("shutdown")
async def shutdown() -> None:
    if _worker_task and not _worker_task.done():
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
    log.info("ContextPilot backend stopped")


if __name__ == "__main__":
    uvicorn.run(
        "src.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        log_level="info",
    )
