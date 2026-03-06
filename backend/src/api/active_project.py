"""
Active project endpoint.
The VS Code extension writes the current project_id here on activation.
The browser extension polls this to auto-link captured tabs to the right project.

Intentionally simple — no DB, no auth. Just an in-memory value.
Only one project can be "active" at a time (the foreground VS Code window).
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/active-project")

_active: dict = {"project_id": None, "project_name": None, "updated_at": None}


class ActiveProjectPayload(BaseModel):
    project_id: str
    project_name: str | None = None


class ActiveProjectResponse(BaseModel):
    project_id: str | None
    project_name: str | None
    updated_at: str | None


@router.get("", response_model=ActiveProjectResponse)
async def get_active_project() -> ActiveProjectResponse:
    """
    Called by the browser extension every 30s to discover the active VS Code project.
    Returns null project_id if VS Code isn't running or hasn't reported yet.
    """
    return ActiveProjectResponse(**_active)


@router.post("", response_model=ActiveProjectResponse)
async def set_active_project(payload: ActiveProjectPayload) -> ActiveProjectResponse:
    """
    Called by the VS Code extension on activation and project switch.
    Overwrites the previous active project.
    """
    from datetime import datetime, timezone
    _active["project_id"] = payload.project_id
    _active["project_name"] = payload.project_name
    _active["updated_at"] = datetime.now(timezone.utc).isoformat()
    return ActiveProjectResponse(**_active)


@router.delete("")
async def clear_active_project() -> dict:
    """Called by VS Code extension on deactivate."""
    _active["project_id"] = None
    _active["project_name"] = None
    _active["updated_at"] = None
    return {"cleared": True}
