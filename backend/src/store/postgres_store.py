"""
PostgreSQL + pgvector-backed context store — Team tier only.

Requires STORAGE_BACKEND=postgres and a running Postgres instance (docker-compose.yml).
Install Team tier deps: uv sync --extra team

This wraps the original pgvector queries behind the ContextStore interface so
the rest of the codebase is unchanged when running in Team tier mode.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any

import sqlalchemy as sa
import structlog

from src.models.schemas import ContextChunk, ContextEvent, EventSource, EventType
from src.store.base import ContextStore

log = structlog.get_logger(__name__)


class PostgresStore(ContextStore):
    """Requires: asyncpg, sqlalchemy[asyncio], pgvector (uv sync --extra team)."""

    def __init__(self) -> None:
        # Import here so missing team deps don't break Free/Pro startup
        from src.store.database import get_db_session  # type: ignore[import]
        self._get_session = get_db_session
        log.info("PostgresStore initialized (Team tier)")

    async def ensure_project(self, project_id: str, root_path: str) -> None:
        async with self._get_session() as db:
            await db.execute(
                sa.text("""
                    INSERT INTO projects (id, name, root_path, created_at)
                    VALUES (:id, :name, :root_path, NOW())
                    ON CONFLICT (id) DO NOTHING
                """),
                {"id": project_id, "name": root_path.split("/")[-1] or root_path, "root_path": root_path},
            )

    async def ensure_session(
        self, session_id: str, project_id: str, git_branch: str | None, started_at: datetime
    ) -> None:
        async with self._get_session() as db:
            await db.execute(
                sa.text("""
                    INSERT INTO work_sessions (id, project_id, git_branch, started_at, event_count)
                    VALUES (:id, :project_id, :git_branch, :started_at, 0)
                    ON CONFLICT (id) DO UPDATE SET event_count = work_sessions.event_count + 1
                """),
                {"id": session_id, "project_id": project_id, "git_branch": git_branch, "started_at": started_at},
            )

    async def insert_event(self, event: ContextEvent) -> None:
        embedding_str: str | None = None
        if event.embedding:
            embedding_str = "[" + ",".join(str(x) for x in event.embedding) + "]"
        async with self._get_session() as db:
            await db.execute(
                sa.text("""
                    INSERT INTO context_events
                        (id, session_id, project_id, event_type, source, filepath,
                         git_branch, content, embedding, model_fingerprint, created_at)
                    VALUES
                        (:id, :session_id, :project_id, :event_type, :source, :filepath,
                         :git_branch, :content, :embedding::vector, :model_fingerprint, :created_at)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": event.id,
                    "session_id": event.session_id,
                    "project_id": event.project_id,
                    "event_type": event.event_type.value,
                    "source": event.source.value,
                    "filepath": event.filepath,
                    "git_branch": event.git_branch,
                    "content": event.content,
                    "embedding": embedding_str,
                    "model_fingerprint": event.model_fingerprint,
                    "created_at": datetime.fromtimestamp(event.timestamp / 1000, tz=timezone.utc),
                },
            )

    async def get_recent(self, project_id: str, limit: int = 20) -> list[ContextChunk]:
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("""
                    SELECT id, event_type, source, filepath, git_branch, content,
                           session_id, project_id, created_at
                    FROM context_events
                    WHERE deleted_at IS NULL AND project_id = :project_id
                    ORDER BY created_at DESC LIMIT :limit
                """),
                {"project_id": project_id, "limit": limit},
            )
            return [_pg_row_to_chunk(r) for r in result.mappings().all()]

    async def hybrid_query(
        self,
        query_embedding: list[float],
        project_id: str | None = None,
        filepath: str | None = None,
        lookback_days: int | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        lookback_cutoff = None
        if lookback_days:
            lookback_cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("""
                    SELECT id, event_type, source, filepath, git_branch, content,
                           session_id, project_id, created_at,
                           1 - (embedding <=> :emb::vector) AS cosine_score,
                           EXTRACT(EPOCH FROM (NOW() - created_at)) / 3600.0 AS age_hours
                    FROM context_events
                    WHERE deleted_at IS NULL
                      AND (:project_id IS NULL OR project_id = :project_id)
                      AND (:filepath IS NULL OR filepath ILIKE :fp_pattern)
                      AND (:cutoff IS NULL OR created_at >= :cutoff)
                      AND embedding IS NOT NULL
                    ORDER BY embedding <=> :emb::vector
                    LIMIT :candidate_limit
                """),
                {
                    "emb": embedding_str,
                    "project_id": project_id,
                    "filepath": filepath,
                    "fp_pattern": f"%{filepath}%" if filepath else None,
                    "cutoff": lookback_cutoff,
                    "candidate_limit": limit * 5,
                },
            )
            return [dict(r) for r in result.mappings().all()]

    async def get_session_events(self, project_id: str, lookback_hours: int = 8) -> list[ContextChunk]:
        since = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("""
                    SELECT id, event_type, source, filepath, git_branch, content,
                           session_id, project_id, created_at
                    FROM context_events
                    WHERE deleted_at IS NULL AND project_id = :project_id AND created_at >= :since
                    ORDER BY created_at DESC LIMIT 200
                """),
                {"project_id": project_id, "since": since},
            )
            return [_pg_row_to_chunk(r) for r in result.mappings().all()]

    async def update_session_summary(self, session_id: str, summary: str) -> None:
        async with self._get_session() as db:
            await db.execute(
                sa.text("UPDATE work_sessions SET summary = :summary, ended_at = NOW() WHERE id = :id"),
                {"summary": summary, "id": session_id},
            )

    async def count_events(self, project_id: str) -> int:
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("SELECT COUNT(*) FROM context_events WHERE project_id = :project_id AND deleted_at IS NULL"),
                {"project_id": project_id},
            )
            return result.scalar() or 0

    async def soft_delete_old_events(self, older_than_days: int) -> int:
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("""
                    UPDATE context_events SET deleted_at = NOW()
                    WHERE deleted_at IS NULL AND created_at < NOW() - (INTERVAL '1 day' * :days)
                """).bindparams(days=older_than_days),
            )
            return result.rowcount

    async def purge_deleted_events(self, deleted_before_days: int) -> int:
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("DELETE FROM context_events WHERE deleted_at IS NOT NULL AND deleted_at < NOW() - (INTERVAL '1 day' * :days)").bindparams(days=deleted_before_days),
            )
            return result.rowcount

    async def insert_snapshot(self, snapshot_id: str, project_id: str, name: str,
                              description: str | None, summary: str, event_count: int,
                              key_files: list[str], git_branch: str | None) -> None:
        async with self._get_session() as db:
            await db.execute(
                sa.text("""
                    INSERT INTO snapshots (id, project_id, name, description, summary,
                                          event_count, key_files, git_branch, created_at)
                    VALUES (:id, :project_id, :name, :description, :summary,
                            :event_count, :key_files::jsonb, :git_branch, NOW())
                """),
                {"id": snapshot_id, "project_id": project_id, "name": name,
                 "description": description, "summary": summary, "event_count": event_count,
                 "key_files": json.dumps(key_files), "git_branch": git_branch},
            )

    async def list_snapshots(self, project_id: str) -> list[dict[str, Any]]:
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("SELECT * FROM snapshots WHERE project_id = :project_id ORDER BY created_at DESC LIMIT 50"),
                {"project_id": project_id},
            )
            rows = result.mappings().all()
        # Normalize to match LanceDB row format
        return [_pg_snapshot_to_dict(r) for r in rows]

    async def get_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("SELECT * FROM snapshots WHERE id = :id"), {"id": snapshot_id}
            )
            row = result.mappings().first()
        return _pg_snapshot_to_dict(row) if row else None

    async def delete_snapshot(self, snapshot_id: str) -> bool:
        async with self._get_session() as db:
            result = await db.execute(
                sa.text("DELETE FROM snapshots WHERE id = :id"), {"id": snapshot_id}
            )
        return result.rowcount > 0

    def is_healthy(self) -> bool:
        return True  # checked via separate DB ping in health endpoint


def _pg_row_to_chunk(row: Any) -> ContextChunk:
    return ContextChunk(
        id=str(row["id"]),
        event_type=EventType(row["event_type"]),
        source=EventSource(row["source"]),
        filepath=row["filepath"],
        git_branch=row["git_branch"],
        content=row["content"],
        session_id=str(row["session_id"]),
        project_id=row["project_id"],
        created_at=row["created_at"],
    )


def _pg_snapshot_to_dict(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "project_id": row["project_id"],
        "name": row["name"],
        "description": row.get("description") or "",
        "summary": row.get("summary") or "",
        "key_files_json": json.dumps(json.loads(row.get("key_files") or "[]")),
        "event_count": row.get("event_count", 0),
        "git_branch": row.get("git_branch") or "",
        "created_ts": row["created_at"].timestamp() if hasattr(row["created_at"], "timestamp") else float(row["created_at"]),
    }
