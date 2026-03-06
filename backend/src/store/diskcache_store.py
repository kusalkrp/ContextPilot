"""
diskcache-backed cache layer — replaces Redis for Free + Pro tiers.

Backed by SQLite files in ~/.contextpilot/cache/.
Sub-millisecond reads for warm cache; ~1–5ms cold. Acceptable for MCP tool calls.
No server, no port, no configuration.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import diskcache as dc
import structlog

log = structlog.get_logger(__name__)

_cache: dc.Cache | None = None
_cache_path: str = ""


def init_cache(cache_path: str) -> None:
    global _cache, _cache_path
    _cache_path = cache_path
    path = Path(cache_path).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    _cache = dc.Cache(str(path))
    log.info("diskcache initialized", path=str(path))


def _get() -> dc.Cache:
    if _cache is None:
        raise RuntimeError("diskcache not initialized — call init_cache() first")
    return _cache


# ── Recent chunks (hot path for /session/recent) ──────────────────────────────

async def get_cached_recent(project_id: str) -> list | None:
    cache = _get()
    result = await asyncio.to_thread(cache.get, f"recent:{project_id}", None)
    return result  # type: ignore[return-value]


async def cache_recent_chunks(project_id: str, chunks: list) -> None:
    cache = _get()
    await asyncio.to_thread(cache.set, f"recent:{project_id}", chunks, 4 * 3600)


async def invalidate_recent(project_id: str) -> None:
    cache = _get()
    await asyncio.to_thread(cache.delete, f"recent:{project_id}")


# ── Session summaries (LangGraph reconstruction cache) ────────────────────────

async def get_cached_summary(session_key: str) -> dict | None:
    cache = _get()
    result = await asyncio.to_thread(cache.get, f"summary:{session_key}", None)
    return result  # type: ignore[return-value]


async def cache_session_summary(session_key: str, payload: dict) -> None:
    cache = _get()
    await asyncio.to_thread(cache.set, f"summary:{session_key}", payload, 7 * 24 * 3600)


# ── Health ────────────────────────────────────────────────────────────────────

def check_cache_health() -> bool:
    try:
        cache = _get()
        cache.set("__health__", True, 10)
        return True
    except Exception:
        return False
