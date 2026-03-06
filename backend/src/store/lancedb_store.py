"""
LanceDB-backed context store — Free + Pro tier default.

Stores all data in ~/.contextpilot/data/ as file-based Lance tables.
No server, no port, no elevated permissions required.
Compatible with Continue.dev, Cursor — same pattern they use locally.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lancedb
import pyarrow as pa
import structlog

from src.models.schemas import ContextChunk, ContextEvent, EventSource, EventType
from src.store.base import ContextStore

log = structlog.get_logger(__name__)

# ── PyArrow table schemas ──────────────────────────────────────────────────────

EVENTS_SCHEMA = pa.schema([
    pa.field("id", pa.string()),
    pa.field("session_id", pa.string()),
    pa.field("project_id", pa.string()),
    pa.field("event_type", pa.string()),
    pa.field("source", pa.string()),
    pa.field("filepath", pa.string()),
    pa.field("git_branch", pa.string()),
    pa.field("content", pa.string()),
    pa.field("vector", pa.list_(pa.float32(), 768)),
    pa.field("model_fingerprint", pa.string()),
    pa.field("created_ts", pa.float64()),   # Unix timestamp
    pa.field("deleted_ts", pa.float64()),   # -1.0 = not deleted
])

SESSIONS_SCHEMA = pa.schema([
    pa.field("id", pa.string()),
    pa.field("project_id", pa.string()),
    pa.field("git_branch", pa.string()),
    pa.field("started_ts", pa.float64()),
    pa.field("ended_ts", pa.float64()),
    pa.field("summary", pa.string()),
    pa.field("event_count", pa.int64()),
])

PROJECTS_SCHEMA = pa.schema([
    pa.field("id", pa.string()),
    pa.field("name", pa.string()),
    pa.field("root_path", pa.string()),
    pa.field("created_ts", pa.float64()),
])

SNAPSHOTS_SCHEMA = pa.schema([
    pa.field("id", pa.string()),
    pa.field("project_id", pa.string()),
    pa.field("name", pa.string()),
    pa.field("description", pa.string()),
    pa.field("summary", pa.string()),
    pa.field("key_files_json", pa.string()),
    pa.field("event_count", pa.int64()),
    pa.field("git_branch", pa.string()),
    pa.field("created_ts", pa.float64()),
])


class LanceDBStore(ContextStore):
    def __init__(self, data_path: str) -> None:
        path = Path(data_path).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        self._db = lancedb.connect(str(path))
        self._events = self._db.create_table(
            "context_events", schema=EVENTS_SCHEMA, exist_ok=True
        )
        self._sessions = self._db.create_table(
            "work_sessions", schema=SESSIONS_SCHEMA, exist_ok=True
        )
        self._projects = self._db.create_table(
            "projects", schema=PROJECTS_SCHEMA, exist_ok=True
        )
        self._snapshots = self._db.create_table(
            "snapshots", schema=SNAPSHOTS_SCHEMA, exist_ok=True
        )
        log.info("LanceDB store initialized", path=str(path))

    # ── Project + Session ──────────────────────────────────────────────────────

    async def ensure_project(self, project_id: str, root_path: str) -> None:
        existing = await asyncio.to_thread(
            lambda: self._projects.search()
            .where(f"id = '{project_id}'")
            .limit(1)
            .to_list()
        )
        if not existing:
            await asyncio.to_thread(
                self._projects.add,
                [{
                    "id": project_id,
                    "name": root_path.split("/")[-1] or root_path,
                    "root_path": root_path,
                    "created_ts": time.time(),
                }],
            )

    async def ensure_session(
        self,
        session_id: str,
        project_id: str,
        git_branch: str | None,
        started_at: datetime,
    ) -> None:
        existing = await asyncio.to_thread(
            lambda: self._sessions.search()
            .where(f"id = '{session_id}'")
            .limit(1)
            .to_list()
        )
        if not existing:
            await asyncio.to_thread(
                self._sessions.add,
                [{
                    "id": session_id,
                    "project_id": project_id,
                    "git_branch": git_branch or "",
                    "started_ts": started_at.timestamp(),
                    "ended_ts": -1.0,
                    "summary": "",
                    "event_count": 0,
                }],
            )

    # ── Events ────────────────────────────────────────────────────────────────

    async def insert_event(self, event: ContextEvent) -> None:
        vector: list[float] = list(event.embedding) if event.embedding else [0.0] * 768
        await asyncio.to_thread(
            self._events.add,
            [{
                "id": event.id,
                "session_id": event.session_id,
                "project_id": event.project_id,
                "event_type": event.event_type.value,
                "source": event.source.value,
                "filepath": event.filepath or "",
                "git_branch": event.git_branch or "",
                "content": event.content,
                "vector": vector,
                "model_fingerprint": event.model_fingerprint or "",
                "created_ts": event.timestamp / 1000.0,
                "deleted_ts": -1.0,
            }],
        )

    async def get_recent(self, project_id: str, limit: int = 20) -> list[ContextChunk]:
        rows = await asyncio.to_thread(
            lambda: self._events.search()
            .where(f"project_id = '{project_id}' AND deleted_ts = -1.0")
            .limit(limit * 3)
            .to_list()
        )
        rows.sort(key=lambda r: r["created_ts"], reverse=True)
        return [_row_to_chunk(r) for r in rows[:limit]]

    async def hybrid_query(
        self,
        query_embedding: list[float],
        project_id: str | None = None,
        filepath: str | None = None,
        lookback_days: int | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        where_parts = ["deleted_ts = -1.0"]
        if project_id:
            where_parts.append(f"project_id = '{project_id}'")
        if lookback_days:
            cutoff = time.time() - lookback_days * 86400
            where_parts.append(f"created_ts >= {cutoff}")
        where_clause = " AND ".join(where_parts)

        df = await asyncio.to_thread(
            lambda: self._events.search(query_embedding)
            .metric("cosine")
            .where(where_clause)
            .limit(limit * 5)
            .to_pandas()
        )

        now_ts = time.time()
        results: list[dict[str, Any]] = []
        for _, row in df.iterrows():
            # filepath post-filter (LanceDB doesn't support ILIKE)
            if filepath and filepath.lower() not in (row.get("filepath") or "").lower():
                continue
            distance = float(row.get("_distance", 1.0))
            cosine_score = max(0.0, 1.0 - distance)
            age_hours = (now_ts - float(row["created_ts"])) / 3600.0
            created_at = datetime.fromtimestamp(float(row["created_ts"]), tz=timezone.utc)
            results.append({
                "id": row["id"],
                "event_type": row["event_type"],
                "source": row["source"],
                "filepath": row["filepath"] or None,
                "git_branch": row["git_branch"] or None,
                "content": row["content"],
                "session_id": row["session_id"],
                "project_id": row["project_id"],
                "created_at": created_at,
                "cosine_score": cosine_score,
                "age_hours": age_hours,
            })
        return results

    async def get_session_events(
        self, project_id: str, lookback_hours: int = 8
    ) -> list[ContextChunk]:
        cutoff = time.time() - lookback_hours * 3600
        rows = await asyncio.to_thread(
            lambda: self._events.search()
            .where(
                f"project_id = '{project_id}' AND created_ts >= {cutoff} AND deleted_ts = -1.0"
            )
            .limit(200)
            .to_list()
        )
        rows.sort(key=lambda r: r["created_ts"], reverse=True)
        return [_row_to_chunk(r) for r in rows]

    async def update_session_summary(self, session_id: str, summary: str) -> None:
        await asyncio.to_thread(
            lambda: self._sessions.update(
                where=f"id = '{session_id}'",
                values={"summary": summary, "ended_ts": time.time()},
            )
        )

    async def count_events(self, project_id: str) -> int:
        rows = await asyncio.to_thread(
            lambda: self._events.search()
            .where(f"project_id = '{project_id}' AND deleted_ts = -1.0")
            .limit(1_000_000)
            .to_list()
        )
        return len(rows)

    # ── Retention ─────────────────────────────────────────────────────────────

    async def soft_delete_old_events(self, older_than_days: int) -> int:
        cutoff = time.time() - older_than_days * 86400
        now_ts = time.time()
        await asyncio.to_thread(
            lambda: self._events.update(
                where=f"created_ts < {cutoff} AND deleted_ts = -1.0",
                values={"deleted_ts": now_ts},
            )
        )
        return 0  # LanceDB update doesn't return rowcount

    async def purge_deleted_events(self, deleted_before_days: int) -> int:
        cutoff = time.time() - deleted_before_days * 86400
        await asyncio.to_thread(
            lambda: self._events.delete(f"deleted_ts > 0 AND deleted_ts < {cutoff}")
        )
        return 0

    # ── Snapshots ─────────────────────────────────────────────────────────────

    async def insert_snapshot(
        self,
        snapshot_id: str,
        project_id: str,
        name: str,
        description: str | None,
        summary: str,
        event_count: int,
        key_files: list[str],
        git_branch: str | None,
    ) -> None:
        await asyncio.to_thread(
            self._snapshots.add,
            [{
                "id": snapshot_id,
                "project_id": project_id,
                "name": name,
                "description": description or "",
                "summary": summary,
                "key_files_json": json.dumps(key_files),
                "event_count": event_count,
                "git_branch": git_branch or "",
                "created_ts": time.time(),
            }],
        )

    async def list_snapshots(self, project_id: str) -> list[dict[str, Any]]:
        rows = await asyncio.to_thread(
            lambda: self._snapshots.search()
            .where(f"project_id = '{project_id}'")
            .limit(50)
            .to_list()
        )
        rows.sort(key=lambda r: r["created_ts"], reverse=True)
        return rows

    async def get_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        rows = await asyncio.to_thread(
            lambda: self._snapshots.search()
            .where(f"id = '{snapshot_id}'")
            .limit(1)
            .to_list()
        )
        return rows[0] if rows else None

    async def delete_snapshot(self, snapshot_id: str) -> bool:
        existing = await self.get_snapshot(snapshot_id)
        if not existing:
            return False
        await asyncio.to_thread(
            lambda: self._snapshots.delete(f"id = '{snapshot_id}'")
        )
        return True

    def is_healthy(self) -> bool:
        try:
            self._events.search().limit(1).to_list()
            return True
        except Exception:
            return False


# ── Helpers ───────────────────────────────────────────────────────────────────

def _row_to_chunk(row: dict[str, Any]) -> ContextChunk:
    created_at = datetime.fromtimestamp(float(row["created_ts"]), tz=timezone.utc)
    return ContextChunk(
        id=row["id"],
        event_type=EventType(row["event_type"]),
        source=EventSource(row["source"]),
        filepath=row["filepath"] or None,
        git_branch=row["git_branch"] or None,
        content=row["content"],
        session_id=row["session_id"],
        project_id=row["project_id"],
        created_at=created_at,
    )
