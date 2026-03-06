"""
Abstract storage interface for ContextPilot.

LanceDBStore is the default (Free + Pro tier — embedded, zero install).
PostgresStore is the Team tier variant (Docker Compose, shared index).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from src.models.schemas import ContextChunk, ContextEvent


class ContextStore(ABC):
    @abstractmethod
    async def ensure_project(self, project_id: str, root_path: str) -> None: ...

    @abstractmethod
    async def ensure_session(
        self,
        session_id: str,
        project_id: str,
        git_branch: str | None,
        started_at: datetime,
    ) -> None: ...

    @abstractmethod
    async def insert_event(self, event: ContextEvent) -> None: ...

    @abstractmethod
    async def get_recent(self, project_id: str, limit: int = 20) -> list[ContextChunk]: ...

    @abstractmethod
    async def hybrid_query(
        self,
        query_embedding: list[float],
        project_id: str | None = None,
        filepath: str | None = None,
        lookback_days: int | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def get_session_events(
        self, project_id: str, lookback_hours: int = 8
    ) -> list[ContextChunk]: ...

    @abstractmethod
    async def update_session_summary(self, session_id: str, summary: str) -> None: ...

    @abstractmethod
    async def count_events(self, project_id: str) -> int: ...

    @abstractmethod
    async def soft_delete_old_events(self, older_than_days: int) -> int: ...

    @abstractmethod
    async def purge_deleted_events(self, deleted_before_days: int) -> int: ...

    @abstractmethod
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
    ) -> None: ...

    @abstractmethod
    async def list_snapshots(self, project_id: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def get_snapshot(self, snapshot_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    async def delete_snapshot(self, snapshot_id: str) -> bool: ...

    @abstractmethod
    def is_healthy(self) -> bool: ...
