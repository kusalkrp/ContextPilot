"""Tests for the active project auto-linking endpoint."""

from fastapi.testclient import TestClient
from src.main import app
import src.api.active_project as ap_module


class TestActiveProject:
    def setup_method(self):
        # Reset state before each test
        ap_module._active = {"project_id": None, "project_name": None, "updated_at": None}

    def test_get_returns_null_initially(self):
        with TestClient(app) as client:
            resp = client.get("/active-project")
        assert resp.status_code == 200
        assert resp.json()["project_id"] is None

    def test_set_then_get(self):
        with TestClient(app) as client:
            client.post("/active-project", json={
                "project_id": "proj-abc123",
                "project_name": "MyProject",
            })
            resp = client.get("/active-project")

        data = resp.json()
        assert data["project_id"] == "proj-abc123"
        assert data["project_name"] == "MyProject"
        assert data["updated_at"] is not None

    def test_set_overwrites_previous(self):
        with TestClient(app) as client:
            client.post("/active-project", json={"project_id": "old-proj"})
            client.post("/active-project", json={"project_id": "new-proj", "project_name": "New"})
            resp = client.get("/active-project")

        assert resp.json()["project_id"] == "new-proj"

    def test_delete_clears_project(self):
        with TestClient(app) as client:
            client.post("/active-project", json={"project_id": "proj-123"})
            client.delete("/active-project")
            resp = client.get("/active-project")

        assert resp.json()["project_id"] is None

    def test_set_without_name(self):
        with TestClient(app) as client:
            resp = client.post("/active-project", json={"project_id": "proj-xyz"})
        assert resp.status_code == 200
        assert resp.json()["project_name"] is None

    def test_set_requires_project_id(self):
        with TestClient(app) as client:
            resp = client.post("/active-project", json={"project_name": "NoID"})
        assert resp.status_code == 422
