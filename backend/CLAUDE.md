# Backend — Claude Code Instructions

Layers 2, 3, 4 of ContextPilot. Python 3.11+, FastAPI, LanceDB, diskcache, LangGraph.

**No PostgreSQL or Redis required for Free + Pro tiers — all storage is embedded.**
Team tier only uses Docker Compose + Postgres + Redis (set `STORAGE_BACKEND=postgres`).

## Key Files

```
src/main.py                           — FastAPI app, startup/shutdown, background worker
src/models/settings.py               — Pydantic Settings (reads .env)
src/models/schemas.py                 — All Pydantic v2 data models
src/ingestion/worker.py               — asyncio.Queue consumer (no Redis needed)
src/ingestion/chunker.py              — Type-aware text chunker (Tree-sitter)
src/ingestion/embedder.py             — Gemini/Ollama embedding client
src/store/base.py                     — ContextStore abstract interface
src/store/lancedb_store.py            — LanceDB implementation (Free + Pro default)
src/store/postgres_store.py           — PostgreSQL implementation (Team tier only)
src/store/event_store.py              — Factory: get_store() returns active store
src/store/diskcache_store.py          — diskcache cache layer (replaces Redis)
src/query/scorer.py                   — 4-signal hybrid reranker
src/query/engine.py                   — RAG query pipeline
src/query/reconstruction_agent.py     — LangGraph session reconstruction graph
src/api/routes.py                     — All FastAPI route handlers
src/api/active_project.py             — GET/POST/DELETE /active-project
src/api/snapshots.py                  — Project Memory Snapshots
```

## Development (Free + Pro tier — zero Docker needed)

```bash
# Setup (one time)
cp .env.example .env
# Add GEMINI_API_KEY to .env

# Install deps
uv sync

# Start server (LanceDB auto-creates ~/.contextpilot/data/ on first run)
uv run uvicorn src.main:app --port 7723 --reload

# Type checking
uv run mypy src

# Linting
uv run ruff check src
uv run ruff format src
```

## Team Tier (shared Postgres + Redis)

```bash
# Requires docker-compose.yml at repo root
STORAGE_BACKEND=postgres  # in backend/.env
docker compose up -d
uv sync --extra team       # installs asyncpg, sqlalchemy, pgvector, redis
uv run uvicorn src.main:app --port 7723
```

## Endpoint Latency Targets

| Endpoint | Target | Hot path |
|----------|--------|----------|
| GET /health | < 5ms | always |
| GET /session/recent/{id} | < 20ms | diskcache |
| POST /query/context | < 150ms | LanceDB cosine |
| GET /session/reconstruct/{id} | < 3s (< 50ms cached) | LangGraph → diskcache |
| POST /event/ingest | < 1ms | asyncio.Queue.put_nowait() |

## Storage Layer

- **Free + Pro**: LanceDB (file-based, `~/.contextpilot/data/`) + diskcache (`~/.contextpilot/cache/`)
- **Team**: PostgreSQL + pgvector + Redis via `STORAGE_BACKEND=postgres`
- All callers use `get_store()` from `event_store.py` — never instantiate stores directly
- Cache calls use `get_cached_recent()` / `cache_recent_chunks()` from `diskcache_store.py`

## Ingestion Worker

- Runs as `asyncio.create_task` inside the FastAPI process
- Drains `capture_queue` (global `asyncio.Queue`, maxsize=10,000)
- `/event/ingest` calls `capture_queue.put_nowait()` and returns in < 1ms
- Worker runs `chunk → embed → store` asynchronously for each event

## LangGraph Agent

- `reconstruction_agent.py` builds a 4-node StateGraph
- Always checks diskcache before running the graph (< 5ms cache hit)
- Uses Gemini Flash only — never Gemini Pro — to keep cost < $0.002/reconstruction
- Cache key: `summary:project:{project_id}`, TTL 7 days

## Hybrid Scoring Weights

```
score = 0.4 * cosine + 0.3 * recency_decay + 0.2 * path_similarity + 0.1 * session_match
```
Adjust weights in `src/query/scorer.py` — do not change without benchmarking.
