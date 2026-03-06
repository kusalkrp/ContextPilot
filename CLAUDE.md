# ContextPilot — Claude Code Instructions

> AI Memory Layer for Developer Workflows. Local-first. Zero config. Passive capture.

## Project Overview

ContextPilot is a 5-layer system that captures developer workflow context and injects it into AI tools via MCP.

```
packages/vscode-extension/   ← L1: Capture (TypeScript)
packages/browser-extension/  ← L1: Capture (Manifest V3)
packages/mcp-server/         ← L5: Injection (Node.js + MCP SDK)
backend/                     ← L2+L3+L4: Ingest, Store, Query (Python + FastAPI)
scripts/                     ← DB migrations, setup scripts
```

## Architecture Summary

| Layer | Name | Tech |
|-------|------|------|
| L1 | Capture | VS Code Extension API, Manifest V3 |
| L2 | Ingestion Pipeline | FastAPI worker, Tree-sitter, Gemini Embeddings |
| L3 | Context Store | PostgreSQL + pgvector, Redis Streams |
| L4 | Query & Reasoning | LangGraph, Gemini Flash, FastAPI |
| L5 | Injection (MCP) | Node.js MCP SDK (stdio), VS Code LM API |

## Critical Constraints (Non-Negotiable)

- **VS Code extension MUST use < 5MB RAM, < 0.5% CPU at idle**
- **Every event handler in the extension MUST complete in < 2ms**
- **All heavy work (embedding, chunking) goes to FastAPI worker via Redis**
- **All data stays local. MCP server binds to 127.0.0.1 only**
- **Secret scrubbing runs synchronously before any event is enqueued**

## Technology Choices

- Python backend: **uv** for package management, **FastAPI** async framework
- TypeScript: strict mode, no `any`, compile with `tsc --noEmit` to check
- Database: PostgreSQL 16 + pgvector extension, Redis 7+
- Embeddings: Gemini `text-embedding-004` (768-dim), fallback: Ollama `nomic-embed-text`
- Agent orchestration: LangGraph (Python)
- MCP: `@modelcontextprotocol/sdk` (Node.js, stdio transport)

## Environment Variables

```bash
# backend/.env (never commit)
DATABASE_URL=postgresql://localhost:5432/contextpilot
REDIS_URL=redis://localhost:6379
GEMINI_API_KEY=<your key>
OLLAMA_BASE_URL=http://localhost:11434  # optional fallback

# packages/mcp-server/.env
CONTEXTPILOT_API_URL=http://127.0.0.1:7723
```

## Running the Stack

```bash
# Start backend
cd backend && uv run uvicorn src.main:app --port 7723 --reload

# Start MCP server (stdio, launched by VS Code extension automatically)
cd packages/mcp-server && node dist/index.js --mcp

# VS Code extension: press F5 in vscode-extension/ to launch Extension Development Host
```

## Code Conventions

- Python: snake_case, type hints everywhere, Pydantic v2 models for all schemas
- TypeScript: camelCase, strict null checks, no `any`
- All async Python functions must be `async def`
- Redis keys: namespaced as `cp:{type}:{id}` (e.g. `cp:events`, `cp:session:{id}`)
- PostgreSQL UUIDs as primary keys (uuid_generate_v4())
- Use `structlog` for all logging (never `print()`)

## Week-by-Week Build Order

- **Week 1-2**: Core pipeline — VS Code events → Redis → PostgreSQL → MCP (no UI)
- **Week 3**: Browser extension + LangGraph session reconstruction
- **Week 4**: VS Code sidebar WebView UI + Ollama fallback
- **Week 5**: Auth (Supabase) + E2E sync (Cloudflare R2) + Stripe billing
- **Week 6**: Beta launch prep — onboarding, perf audit, Product Hunt

## Key File Locations

- System design: `ContextPilot_SystemDesign.md`
- DB migrations: `scripts/migrations/`
- PostgreSQL schema: `scripts/migrations/001_initial_schema.sql`
- Secret scrubber patterns: `packages/vscode-extension/src/scrubber/patterns.ts`
- Hybrid scoring logic: `backend/src/query/scorer.py`
- LangGraph reconstruction agent: `backend/src/query/reconstruction_agent.py`
