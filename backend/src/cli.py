"""
CLI utilities for ContextPilot backend maintenance.

Usage:
  uv run python -m src.cli rebuild-index   # Re-embed all stored events with current model
  uv run python -m src.cli purge           # Physically delete soft-deleted events
"""

from __future__ import annotations

import asyncio
import sys

import structlog

log = structlog.get_logger(__name__)


async def rebuild_index() -> None:
    """
    Re-embeds all stored context events using the current embedding model.
    Run this after switching EMBEDDING_MODEL in .env (e.g. gemini → ollama).
    """
    from src.ingestion.embedder import embed_texts, get_model_fingerprint, _write_fingerprint
    from src.store.event_store import get_store

    fingerprint = get_model_fingerprint()
    log.info("Rebuilding index", fingerprint=fingerprint)

    store = get_store()
    offset = 0
    batch_size = 50
    total = 0

    while True:
        # Fetch a batch of recent events; LanceDB / Postgres both support limit
        chunks = await store.get_recent("", limit=batch_size)  # empty project_id = all projects
        if not chunks or len(chunks) == offset:
            break

        texts = [c.content for c in chunks[offset:offset + batch_size]]
        if not texts:
            break

        try:
            embeddings = await embed_texts(texts)
        except Exception as exc:
            log.error("Embedding batch failed", offset=offset, error=str(exc))
            offset += batch_size
            continue

        # Re-insert as new events with updated embeddings via the store abstraction
        for chunk, embedding in zip(chunks[offset:offset + batch_size], embeddings):
            from src.models.schemas import ContextEvent
            event = ContextEvent(
                id=chunk.id,
                session_id=chunk.session_id,
                project_id=chunk.project_id,
                event_type=chunk.event_type,
                source=chunk.source,
                filepath=chunk.filepath,
                git_branch=chunk.git_branch,
                content=chunk.content,
                embedding=embedding,
                model_fingerprint=fingerprint,
                timestamp=int(chunk.created_at.timestamp() * 1000),
            )
            await store.insert_event(event)

        total += len(texts)
        log.info("Progress", processed=total)
        offset += batch_size

    _write_fingerprint(fingerprint)
    log.info("Index rebuild complete", total=total, fingerprint=fingerprint)


async def purge_deleted() -> None:
    """Physically remove soft-deleted events older than 7 days."""
    from src.store.event_store import get_store

    store = get_store()
    count = await store.purge_deleted_events(deleted_before_days=7)
    log.info("Purged deleted events", count=count)


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == "rebuild-index":
        asyncio.run(rebuild_index())
    elif cmd == "purge":
        asyncio.run(purge_deleted())
    else:
        print(f"Unknown command: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
