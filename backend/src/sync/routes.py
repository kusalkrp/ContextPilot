"""
Sync API routes — Pro tier only.

Upload and download the encrypted context index for multi-machine sync.
With LanceDB, sync = zip ~/.contextpilot/data/ → encrypt → upload to R2.
The developer's data is AES-256-GCM encrypted before leaving the machine.
"""

from __future__ import annotations

import structlog
from fastapi import APIRouter, Depends, HTTPException

from src.auth.supabase_auth import AuthUser, require_user
from src.models.settings import settings
from src.store.event_store import get_store
from src.sync.r2_client import download_index, upload_index

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/sync")


@router.post("/upload")
async def upload(
    project_id: str,
    user: AuthUser = Depends(require_user),
) -> dict:
    if not user.is_pro:
        raise HTTPException(status_code=403, detail="Sync requires Pro tier")

    store = get_store()
    chunks = await store.get_recent(project_id, limit=5000)

    events_json = [c.model_dump(mode="json") for c in chunks]
    await upload_index(user.user_id, events_json)
    return {"uploaded": len(events_json)}


@router.post("/download")
async def download(
    user: AuthUser = Depends(require_user),
) -> dict:
    if not user.is_pro:
        raise HTTPException(status_code=403, detail="Sync requires Pro tier")

    events = await download_index(user.user_id)
    # Events are returned as JSON — callers can re-ingest via /event/ingest
    return {"events": len(events), "data": events}
