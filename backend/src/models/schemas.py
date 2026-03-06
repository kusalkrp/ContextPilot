"""
Pydantic v2 schemas for all internal data structures.
These are the canonical shapes used across the entire backend.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class EventSource(str, Enum):
    vscode = "vscode"
    browser = "browser"


class EventType(str, Enum):
    file_open = "file_open"
    file_edit = "file_edit"
    terminal_command = "terminal_command"
    terminal_output = "terminal_output"
    git_branch = "git_branch"
    debug_start = "debug_start"
    ai_chat_open = "ai_chat_open"
    browser_tab = "browser_tab"


class ContextEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: int  # epoch ms
    source: EventSource
    event_type: EventType
    filepath: str | None = None
    git_branch: str | None = None
    session_id: str
    project_id: str
    content: str
    model_fingerprint: str | None = None
    embedding: list[float] | None = None


class ContextChunk(BaseModel):
    id: str
    event_type: EventType
    source: EventSource
    filepath: str | None
    git_branch: str | None
    content: str
    session_id: str
    project_id: str
    created_at: datetime
    score: float = 0.0


class RankedContextChunk(ContextChunk):
    cosine_score: float = 0.0
    recency_score: float = 0.0
    path_score: float = 0.0
    session_score: float = 0.0


class QueryRequest(BaseModel):
    query: str
    project_id: str | None = None
    filepath: str | None = None
    lookback_days: int | None = None
    limit: int = 10


class QueryResponse(BaseModel):
    chunks: list[RankedContextChunk]
    confidence: float


class SessionSummary(BaseModel):
    project_id: str
    summary: str
    key_files: list[str]
    last_task: str
    cached: bool = False


class IngestRequest(BaseModel):
    """Direct ingest from extensions (bypasses Redis queue)."""
    events: list[ContextEvent]


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "0.1.0"
    db: bool = False
    redis: bool = False
    embedding_model: str = ""
    model_fingerprint: str = ""
