"""
Integration tests for FastAPI routes using httpx.AsyncClient.
All external dependencies (store, cache, embedder) are mocked.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.main import app
from src.models.schemas import ContextChunk, EventSource, EventType, QueryResponse, RankedContextChunk


def _mock_store(healthy: bool = True) -> MagicMock:
    store = MagicMock()
    store.is_healthy.return_value = healthy
    store.get_recent = AsyncMock(return_value=[])
    store.ensure_project = AsyncMock()
    store.ensure_session = AsyncMock()
    store.insert_event = AsyncMock()
    return store


# ── Health ────────────────────────────────────────────────────────────────────

class TestHealthEndpoint:
    def test_health_returns_200(self):
        with patch("src.api.routes.get_store", return_value=_mock_store(True)), \
             patch("src.api.routes.check_cache_health", return_value=True), \
             patch("src.api.routes.get_model_fingerprint", return_value="abc123"):
            with TestClient(app) as client:
                resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["db"] is True
        assert data["redis"] is True

    def test_health_reports_db_down(self):
        with patch("src.api.routes.get_store", return_value=_mock_store(False)), \
             patch("src.api.routes.check_cache_health", return_value=True), \
             patch("src.api.routes.get_model_fingerprint", return_value="abc"):
            with TestClient(app) as client:
                resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["db"] is False


# ── Query context ─────────────────────────────────────────────────────────────

class TestQueryContextEndpoint:
    def _mock_chunk(self) -> RankedContextChunk:
        return RankedContextChunk(
            id="chunk-1",
            event_type=EventType.file_edit,
            source=EventSource.vscode,
            filepath="/proj/src/auth.py",
            git_branch="main",
            content="def authenticate(): ...",
            session_id="session-1",
            project_id="proj-123",
            created_at=datetime.now(timezone.utc),
            score=0.85,
        )

    def test_query_returns_chunks(self):
        mock_response = QueryResponse(chunks=[self._mock_chunk()], confidence=0.85)

        with patch("src.api.routes.query_context", new_callable=AsyncMock, return_value=mock_response):
            with TestClient(app) as client:
                resp = client.post(
                    "/query/context",
                    json={"query": "authentication logic", "project_id": "proj-123"},
                )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["chunks"]) == 1
        assert data["confidence"] == pytest.approx(0.85)
        assert data["chunks"][0]["filepath"] == "/proj/src/auth.py"

    def test_query_empty_result(self):
        mock_response = QueryResponse(chunks=[], confidence=0.0)
        with patch("src.api.routes.query_context", new_callable=AsyncMock, return_value=mock_response):
            with TestClient(app) as client:
                resp = client.post("/query/context", json={"query": "nonexistent stuff"})
        assert resp.status_code == 200
        assert resp.json()["chunks"] == []

    def test_query_missing_body_returns_422(self):
        with TestClient(app) as client:
            resp = client.post("/query/context", json={})
        assert resp.status_code == 422


# ── Recent events ─────────────────────────────────────────────────────────────

class TestRecentEventsEndpoint:
    def _mock_chunks(self, n=3) -> list[ContextChunk]:
        return [
            ContextChunk(
                id=f"chunk-{i}",
                event_type=EventType.file_open,
                source=EventSource.vscode,
                filepath=f"/proj/src/file{i}.py",
                git_branch="main",
                content=f"Content {i}",
                session_id="session-1",
                project_id="proj-123",
                created_at=datetime.now(timezone.utc),
            )
            for i in range(n)
        ]

    def test_returns_from_cache(self):
        cached = [{"id": "c1", "content": "cached"}]
        with patch("src.api.routes.get_cached_recent", new_callable=AsyncMock, return_value=cached):
            with TestClient(app) as client:
                resp = client.get("/session/recent/proj-123")
        assert resp.status_code == 200
        data = resp.json()
        assert data["from_cache"] is True
        assert len(data["events"]) == 1

    def test_falls_back_to_store(self):
        chunks = self._mock_chunks(5)
        store = _mock_store()
        store.get_recent = AsyncMock(return_value=chunks)
        with patch("src.api.routes.get_cached_recent", new_callable=AsyncMock, return_value=None), \
             patch("src.api.routes.cache_recent_chunks", new_callable=AsyncMock), \
             patch("src.api.routes.get_store", return_value=store):
            with TestClient(app) as client:
                resp = client.get("/session/recent/proj-123?limit=5")
        assert resp.status_code == 200
        data = resp.json()
        assert data["from_cache"] is False
        assert len(data["events"]) == 5

    def test_limit_capped_at_50(self):
        with patch("src.api.routes.get_cached_recent", new_callable=AsyncMock, return_value=[]):
            with TestClient(app) as client:
                resp = client.get("/session/recent/proj-123?limit=999")
        # FastAPI Query(le=50) should reject this
        assert resp.status_code == 422


# ── Direct ingest ─────────────────────────────────────────────────────────────

class TestDirectIngestEndpoint:
    def test_ingest_single_event(self):
        with TestClient(app) as client:
            resp = client.post(
                "/event/ingest",
                json={
                    "events": [{
                        "timestamp": 1_700_000_000_000,
                        "source": "vscode",
                        "event_type": "file_edit",
                        "session_id": "session-1",
                        "project_id": "proj-123",
                        "content": "def foo(): pass",
                        "filepath": "/proj/src/foo.py",
                    }]
                },
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["queued"] >= 1
        assert "queue_size" in data

    def test_ingest_empty_events(self):
        with TestClient(app) as client:
            resp = client.post("/event/ingest", json={"events": []})
        assert resp.status_code == 200
        assert resp.json()["queued"] == 0
