"""
Shared pytest fixtures for the ContextPilot backend test suite.
Uses in-memory mocks — no real PostgreSQL, Redis, or Gemini API calls in tests.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.schemas import (
    ContextChunk,
    ContextEvent,
    EventSource,
    EventType,
)


# ── Event factories ───────────────────────────────────────────────────────────

def make_event(**kwargs) -> ContextEvent:
    defaults = dict(
        id="test-id-1",
        timestamp=1_700_000_000_000,
        source=EventSource.vscode,
        event_type=EventType.file_edit,
        filepath="/home/user/project/src/auth.py",
        git_branch="feature/auth",
        session_id="session-abc",
        project_id="proj-123",
        content="def authenticate(user, password): ...",
    )
    defaults.update(kwargs)
    return ContextEvent(**defaults)


def make_chunk(**kwargs) -> ContextChunk:
    defaults = dict(
        id="chunk-1",
        event_type=EventType.file_edit,
        source=EventSource.vscode,
        filepath="/home/user/project/src/auth.py",
        git_branch="feature/auth",
        content="def authenticate(user, password): ...",
        session_id="session-abc",
        project_id="proj-123",
        created_at=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
        score=0.0,
    )
    defaults.update(kwargs)
    return ContextChunk(**defaults)


# ── Mock embeddings ───────────────────────────────────────────────────────────

MOCK_EMBEDDING = [0.1] * 768  # 768-dim zero vector for testing


@pytest.fixture
def mock_embed_texts():
    with patch("src.ingestion.embedder.embed_texts", new_callable=AsyncMock) as m:
        m.return_value = [MOCK_EMBEDDING]
        yield m


@pytest.fixture
def mock_embed_query():
    with patch("src.ingestion.embedder.embed_query", new_callable=AsyncMock) as m:
        m.return_value = MOCK_EMBEDDING
        yield m


# ── Mock DB session ───────────────────────────────────────────────────────────

@pytest.fixture
def mock_db_session():
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    return session


# ── Mock Redis ────────────────────────────────────────────────────────────────

@pytest.fixture
def mock_redis():
    r = AsyncMock()
    r.get = AsyncMock(return_value=None)
    r.set = AsyncMock()
    r.xadd = AsyncMock()
    r.xreadgroup = AsyncMock(return_value=[])
    r.xack = AsyncMock()
    r.ping = AsyncMock(return_value=True)
    return r
