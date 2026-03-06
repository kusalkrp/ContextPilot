# ContextPilot
> AI Memory Layer for Developer Workflows. Local-first. Zero config. Passive capture.

ContextPilot silently captures your dev workflow across editor, terminal, and browser — then surfaces the exact right context at the exact right moment, automatically injected into every AI tool you already use via MCP.

## Quick Start

### Prerequisites
- Node.js 20+, Python 3.11+, [uv](https://docs.astral.sh/uv/)
- PostgreSQL 16 with pgvector extension
- Redis 7+
- Gemini API key (or Ollama running locally)

### 1. Backend

```bash
cd backend
cp .env.example .env
# Edit .env — add GEMINI_API_KEY and DATABASE_URL

uv sync

# Create database and run migrations
createdb contextpilot
psql -d contextpilot -f ../scripts/migrations/001_initial_schema.sql

# Start (binds to 127.0.0.1:7723)
uv run uvicorn src.main:app --port 7723 --reload
```

### 2. MCP Server

```bash
cd packages/mcp-server
npm install
npm run build
```

### 3. VS Code Extension

```bash
cd packages/vscode-extension
npm install
npm run build
# Press F5 in VS Code to launch Extension Development Host
```

Once the extension is active, it automatically:
- Registers the MCP server with VS Code LM API
- Starts capturing file opens, edits, terminal commands, git branches
- Makes ContextPilot tools available in Cursor, Claude Code, and Copilot Chat

## Architecture

```
┌─────────────────────┐    Redis Stream    ┌──────────────────────────────┐
│   VS Code Extension │ ─── cp:events ──▶ │   FastAPI Backend (:7723)    │
│   (L1 Capture)      │                   │   L2: Ingestion Worker        │
│                     │                   │   L3: PostgreSQL + pgvector   │
│   Browser Extension │ ── HTTP POST ───▶ │   L4: LangGraph Query Engine  │
└─────────────────────┘                   └──────────────────────────────┘
         │ MCP stdio                                    │
         ▼                                             ▼
┌─────────────────────┐                   ┌──────────────────────────────┐
│   MCP Server        │ ◀── tool calls ── │   Cursor / Claude Code /     │
│   (L5 Injection)    │ ──▶ context ────▶ │   VS Code Copilot / Windsurf │
└─────────────────────┘                   └──────────────────────────────┘
```

## MCP Tools

| Tool | Description |
|------|-------------|
| `get_recent_context` | Recent work events for the current project |
| `query_context` | Semantic search over full work history |
| `get_session_summary` | "Where was I?" narrative summary |

## Project Structure

```
packages/vscode-extension/   ← TypeScript VS Code extension (L1)
packages/browser-extension/  ← Manifest V3 browser extension (L1, Week 3)
packages/mcp-server/         ← Node.js MCP server (L5)
backend/                     ← Python FastAPI backend (L2+L3+L4)
scripts/migrations/          ← SQL schema migrations
```

See `ContextPilot_SystemDesign.md` for the full system design.
