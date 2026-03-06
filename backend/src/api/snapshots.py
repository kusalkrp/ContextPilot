"""
Project Memory Snapshots API — Pro feature.

Endpoints:
  POST /snapshot/create              — Create a named snapshot of current context state
  GET  /snapshot/list/{project_id}   — List all snapshots for a project
  GET  /snapshot/{snapshot_id}       — Get a single snapshot
  DELETE /snapshot/{snapshot_id}     — Delete a snapshot

Uses LanceDB store (or Postgres for Team tier) via the storage adapter.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.query.reconstruction_agent import reconstruct_session
from src.store.event_store import get_store

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/snapshot")


# ── Schemas ───────────────────────────────────────────────────────────────────

class CreateSnapshotRequest(BaseModel):
    project_id: str
    name: str
    description: str | None = None
    git_branch: str | None = None


class SnapshotResponse(BaseModel):
    id: str
    project_id: str
    name: str
    description: str | None
    summary: str
    event_count: int
    key_files: list[str]
    git_branch: str | None
    created_at: datetime


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/create", response_model=SnapshotResponse)
async def create_snapshot(req: CreateSnapshotRequest) -> SnapshotResponse:
    """Creates a named snapshot of the current context state with an LLM summary."""
    store = get_store()

    reconstruction = await reconstruct_session(req.project_id, lookback_hours=24)
    event_count = await store.count_events(req.project_id)
    snapshot_id = str(uuid.uuid4())
    key_files = reconstruction.get("key_files", [])

    await store.insert_snapshot(
        snapshot_id=snapshot_id,
        project_id=req.project_id,
        name=req.name,
        description=req.description,
        summary=reconstruction.get("summary", ""),
        event_count=event_count,
        key_files=key_files,
        git_branch=req.git_branch,
    )

    log.info("Snapshot created", id=snapshot_id, project=req.project_id, name=req.name)

    return SnapshotResponse(
        id=snapshot_id,
        project_id=req.project_id,
        name=req.name,
        description=req.description,
        summary=reconstruction.get("summary", ""),
        event_count=event_count,
        key_files=key_files,
        git_branch=req.git_branch,
        created_at=datetime.now(timezone.utc),
    )


@router.get("/list/{project_id}", response_model=list[SnapshotResponse])
async def list_snapshots(project_id: str) -> list[SnapshotResponse]:
    store = get_store()
    rows = await store.list_snapshots(project_id)
    return [_row_to_response(r) for r in rows]


@router.get("/{snapshot_id}", response_model=SnapshotResponse)
async def get_snapshot(snapshot_id: str) -> SnapshotResponse:
    store = get_store()
    row = await store.get_snapshot(snapshot_id)
    if not row:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return _row_to_response(row)


@router.delete("/{snapshot_id}")
async def delete_snapshot(snapshot_id: str) -> dict:
    store = get_store()
    deleted = await store.delete_snapshot(snapshot_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return {"deleted": snapshot_id}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _row_to_response(row: dict) -> SnapshotResponse:
    created_at = datetime.fromtimestamp(float(row["created_ts"]), tz=timezone.utc)
    key_files = json.loads(row.get("key_files_json") or "[]")
    return SnapshotResponse(
        id=row["id"],
        project_id=row["project_id"],
        name=row["name"],
        description=row.get("description") or None,
        summary=row.get("summary") or "",
        event_count=int(row.get("event_count", 0)),
        key_files=key_files,
        git_branch=row.get("git_branch") or None,
        created_at=created_at,
    )
