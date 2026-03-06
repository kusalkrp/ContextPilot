"""
FastAPI route definitions.

Endpoints:
  POST /query/context                    — Main RAG query (< 150ms target)
  GET  /session/reconstruct/{project_id} — Session reconstruction (< 3s, cached < 50ms)
  GET  /session/recent/{project_id}      — Last N events (< 20ms, diskcache hot path)
  POST /event/ingest                     — Enqueue events into asyncio.Queue (< 1ms)
  GET  /health                           — Health check
"""

from __future__ import annotations

import asyncio

import structlog
from fastapi import APIRouter, HTTPException, Query

from src.ingestion.embedder import get_model_fingerprint
from src.ingestion.worker import capture_queue
from src.models.schemas import (
    ContextChunk,
    HealthResponse,
    IngestRequest,
    QueryRequest,
    QueryResponse,
    SessionSummary,
)
from src.models.settings import settings
from src.query.engine import query_context
from src.query.reconstruction_agent import reconstruct_session
from src.store.diskcache_store import cache_recent_chunks, check_cache_health, get_cached_recent
from src.store.event_store import get_store

log = structlog.get_logger(__name__)
router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    store = get_store()
    db_ok = store.is_healthy()
    cache_ok = check_cache_health()
    return HealthResponse(
        status="ok",
        db=db_ok,
        redis=cache_ok,  # field reused for cache health indicator
        embedding_model=settings.embedding_model,
        model_fingerprint=get_model_fingerprint(),
    )


@router.post("/query/context", response_model=QueryResponse)
async def query_context_endpoint(request: QueryRequest) -> QueryResponse:
    return await query_context(request)


@router.get("/session/reconstruct/{project_id}", response_model=SessionSummary)
async def reconstruct_session_endpoint(
    project_id: str,
    lookback_hours: int = Query(default=8, ge=1, le=168),
) -> SessionSummary:
    try:
        result = await reconstruct_session(project_id, lookback_hours)
        return SessionSummary(**result)
    except Exception as exc:
        log.error("Session reconstruction failed", project_id=project_id, error=str(exc))
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/session/recent/{project_id}")
async def recent_events(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=50),
) -> dict:
    # Hot path: check diskcache first (< 5ms)
    cached = await get_cached_recent(project_id)
    if cached:
        return {"events": cached[:limit], "from_cache": True}

    store = get_store()
    chunks = await store.get_recent(project_id, limit=limit)
    result = [c.model_dump(mode="json") for c in chunks]

    # Cache for next call — 4h TTL
    await cache_recent_chunks(project_id, result)

    return {"events": result, "from_cache": False}


@router.post("/event/ingest")
async def ingest_events(request: IngestRequest) -> dict:
    """
    Enqueue captured events into the asyncio.Queue — returns in < 1ms.
    The background worker drains the queue asynchronously (chunk + embed + store).
    """
    queued = 0
    for event in request.events:
        try:
            capture_queue.put_nowait(event)
            queued += 1
        except asyncio.QueueFull:
            log.warning("Capture queue full — dropping event", event_id=event.id)

    return {"queued": queued, "queue_size": capture_queue.qsize()}
