"""Tests for the Project Memory Snapshots API."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.main import app


def _mock_reconstruction():
    return {
        "summary": "Working on authentication module. Completed JWT validation.",
        "key_files": ["/proj/src/auth.py", "/proj/src/models.py"],
        "last_task": "Implemented JWT middleware",
        "project_id": "proj-123",
    }


def _mock_snapshot_dict(**overrides) -> dict:
    base = {
        "id": "snap-1",
        "project_id": "proj-123",
        "name": "First snapshot",
        "description": "",
        "summary": "Some summary",
        "event_count": 42,
        "key_files_json": '["/proj/src/auth.py"]',
        "git_branch": "main",
        "created_ts": datetime.now(timezone.utc).timestamp(),
    }
    base.update(overrides)
    return base


def _mock_store() -> MagicMock:
    store = MagicMock()
    store.count_events = AsyncMock(return_value=42)
    store.insert_snapshot = AsyncMock()
    store.list_snapshots = AsyncMock(return_value=[_mock_snapshot_dict()])
    store.get_snapshot = AsyncMock(return_value=_mock_snapshot_dict())
    store.delete_snapshot = AsyncMock(return_value=True)
    return store


class TestCreateSnapshot:
    def test_create_returns_snapshot(self):
        with patch("src.api.snapshots.reconstruct_session", new_callable=AsyncMock,
                   return_value=_mock_reconstruction()), \
             patch("src.api.snapshots.get_store", return_value=_mock_store()):
            with TestClient(app) as client:
                resp = client.post("/snapshot/create", json={
                    "project_id": "proj-123",
                    "name": "Finished auth module",
                    "git_branch": "feature/auth",
                })

        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "Finished auth module"
        assert data["project_id"] == "proj-123"
        assert data["git_branch"] == "feature/auth"
        assert "summary" in data
        assert "id" in data

    def test_create_requires_name(self):
        with TestClient(app) as client:
            resp = client.post("/snapshot/create", json={"project_id": "proj-123"})
        assert resp.status_code == 422

    def test_create_requires_project_id(self):
        with TestClient(app) as client:
            resp = client.post("/snapshot/create", json={"name": "Test"})
        assert resp.status_code == 422


class TestListSnapshots:
    def test_list_returns_array(self):
        store = _mock_store()
        store.list_snapshots = AsyncMock(return_value=[
            _mock_snapshot_dict(name="First snapshot", git_branch="main"),
        ])
        with patch("src.api.snapshots.get_store", return_value=store):
            with TestClient(app) as client:
                resp = client.get("/snapshot/list/proj-123")

        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["name"] == "First snapshot"

    def test_list_empty_project(self):
        store = _mock_store()
        store.list_snapshots = AsyncMock(return_value=[])
        with patch("src.api.snapshots.get_store", return_value=store):
            with TestClient(app) as client:
                resp = client.get("/snapshot/list/nonexistent-proj")

        assert resp.status_code == 200
        assert resp.json() == []


class TestDeleteSnapshot:
    def test_delete_existing(self):
        store = _mock_store()
        store.delete_snapshot = AsyncMock(return_value=True)
        with patch("src.api.snapshots.get_store", return_value=store):
            with TestClient(app) as client:
                resp = client.delete("/snapshot/some-uuid-here")

        assert resp.status_code == 200
        assert "deleted" in resp.json()

    def test_delete_nonexistent_returns_404(self):
        store = _mock_store()
        store.delete_snapshot = AsyncMock(return_value=False)
        with patch("src.api.snapshots.get_store", return_value=store):
            with TestClient(app) as client:
                resp = client.delete("/snapshot/nonexistent-id")

        assert resp.status_code == 404
