"""
Ingestion worker — drains the in-process asyncio.Queue and writes to LanceDB.

Pipeline per event:
  1. Normalize: validate raw JSON from HTTP POST
  2. Chunk: type-aware splitting (Tree-sitter for code)
  3. Embed: Gemini or Ollama
  4. Store: write to LanceDB (or Postgres for Team tier)

The capture queue is an asyncio.Queue — no Redis required.
VS Code extension POSTs events to /event/ingest → enqueued instantly → worker drains.
"""

from __future__ import annotations

import asyncio
import structlog
from datetime import datetime, timezone

from src.ingestion.chunker import chunk_content
from src.ingestion.embedder import embed_texts, get_model_fingerprint
from src.models.schemas import ContextEvent, EventSource, EventType
from src.store.event_store import get_store

log = structlog.get_logger(__name__)

# Global capture queue — shared between /event/ingest endpoint and this worker.
# maxsize=10_000: back-pressure if worker falls behind (e.g. slow embedding).
capture_queue: asyncio.Queue[ContextEvent] = asyncio.Queue(maxsize=10_000)


async def _process_event(event: ContextEvent) -> None:
    """Chunk → embed → store a single event."""
    store = get_store()
    chunks = chunk_content(event.content, event.event_type, filepath=event.filepath)

    try:
        embeddings = await embed_texts(chunks)
    except Exception as exc:
        log.warning("Embedding failed, storing without vectors", error=str(exc))
        embeddings = [None] * len(chunks)  # type: ignore[list-item]

    fingerprint = get_model_fingerprint()

    try:
        await store.ensure_project(event.project_id, event.project_id)
        await store.ensure_session(
            event.session_id,
            event.project_id,
            event.git_branch,
            datetime.fromtimestamp(event.timestamp / 1000, tz=timezone.utc),
        )
    except Exception as exc:
        log.warning("ensure_project/session failed", error=str(exc))

    for chunk_text, embedding in zip(chunks, embeddings):
        chunk_event = event.model_copy(
            update={
                "content": chunk_text,
                "embedding": embedding,
                "model_fingerprint": fingerprint,
            }
        )
        try:
            await store.insert_event(chunk_event)
        except Exception as exc:
            log.error("Failed to store chunk", event_id=event.id, error=str(exc))


async def run_ingestion_worker() -> None:
    """
    Main ingestion loop. Runs indefinitely as a background asyncio task.
    Drains capture_queue one event at a time; batching happens naturally
    via asyncio.Queue back-pressure.
    """
    log.info("Ingestion worker started (asyncio.Queue — no Redis required)")

    while True:
        try:
            # Wait up to 1s so CancelledError is checked regularly
            event = await asyncio.wait_for(capture_queue.get(), timeout=1.0)
            await _process_event(event)
            capture_queue.task_done()
        except asyncio.TimeoutError:
            continue  # nothing to process, loop back
        except asyncio.CancelledError:
            log.info("Ingestion worker shutting down")
            break
        except Exception as exc:
            log.error("Ingestion worker error", error=str(exc))
            await asyncio.sleep(0.5)
