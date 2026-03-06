# ContextPilot
## AI Memory Layer for Developer Workflows

> *"Stop reconstructing context. Start staying in flow."*

**Comprehensive System Design | v1.0 | March 2026**

---

## Table of Contents

1. [Product Overview & Problem Statement](#01-product-overview--problem-statement)
2. [High-Level Architecture](#02-high-level-architecture)
3. [Layer 1 — Capture Layer](#03-layer-1--capture-layer)
4. [Layer 2 — Ingestion Pipeline](#04-layer-2--ingestion-pipeline)
5. [Layer 3 — Context Store](#05-layer-3--context-store)
6. [Layer 4 — Query & Reasoning Engine](#06-layer-4--query--reasoning-engine)
7. [Layer 5 — Injection Layer (MCP Server)](#07-layer-5--injection-layer-mcp-server)
8. [Data Privacy & Security Design](#08-data-privacy--security-design)
9. [Monetization & Pricing Architecture](#09-monetization--pricing-architecture)
10. [6-Week Build Roadmap](#10-6-week-build-roadmap)
11. [Risks & Mitigations](#11-risks--mitigations)
12. [Complete Technology Stack](#12-complete-technology-stack)

---

## 01. Product Overview & Problem Statement

### The Core Problem

Every developer loses between 30–90 minutes per day reconstructing context. This is not a skill gap — it is a tooling gap. Developer context lives scattered across four disconnected surfaces:

- **VS Code** — open files, terminal history, git branch, AI chat
- **Browser** — dozens of tabs, docs pages, Stack Overflow answers
- **AI tools** — Cursor Composer sessions, Claude chat threads, Copilot conversations
- **Memory** — mental models that evaporate overnight or between tasks

When a developer context-switches (between tasks, projects, or even after a break), they must manually reassemble all of this. There is no tool that owns the connective tissue between surfaces. ContextPilot closes that gap.

### The Solution in One Sentence

> **ContextPilot** is a local-first AI agent that silently captures your entire dev workflow across editor, terminal, and browser — then surfaces the exact right context at the exact right moment, automatically injected into every AI tool you already use.

### Key Design Principles

- **Local-first** — All data stays on the developer's machine. Zero telemetry by default.
- **Zero configuration** — Works immediately after install. No YAML, no RAG setup, no manual rules.
- **Passive capture** — Developer does nothing extra. The agent observes normal workflow.
- **Universal injection** — Context flows into every AI tool via MCP — no per-tool setup.
- **Compounding value** — Every day of use makes the tool smarter and harder to abandon.

---

## 02. High-Level Architecture

ContextPilot has five distinct layers that work together. Each layer has a single responsibility and a clean interface to the next.

### Layer Overview

| Layer | Name | Responsibility | Technology |
|-------|------|---------------|------------|
| L1 | Capture Layer | Observes editor, terminal, browser events passively | VS Code Extension API, Manifest V3 |
| L2 | Ingestion Pipeline | Cleans, chunks, and embeds captured events | FastAPI worker, pgvector, Gemini Embeddings |
| L3 | Context Store | Stores vectors + structured metadata persistently | PostgreSQL + pgvector, Redis cache |
| L4 | Query & Reasoning Engine | RAG retrieval + LangGraph session reconstruction agent | LangGraph, Gemini Flash, FastAPI |
| L5 | Injection Layer | Exposes context to all AI tools via MCP standard | MCP Server (stdio/HTTP), VS Code LM API |

### Data Flow (End to End)

1. Developer opens a file, runs a terminal command, or visits a browser tab.
2. L1 (Capture) fires a lightweight event (< 1ms) — no polling, pure event-driven.
3. Event is queued in a local Redis stream to prevent any I/O blocking.
4. L2 (Ingestion Worker) picks up event, cleans text, chunks it, embeds via Gemini.
5. L3 (Store) writes vector + metadata to PostgreSQL + pgvector.
6. L5 (MCP Server) receives a tool call from Cursor/Claude Code/Copilot.
7. L4 (Query Engine) performs hybrid retrieval (vector + recency + file-path filter).
8. MCP returns enriched context chunk — AI tool uses it transparently.

> **Design Decision:** Redis stream as the capture buffer is critical. It decouples the VS Code extension (which must never block the UI thread) from the embedding pipeline (which can be slow). Even if the ingestion worker is down, events queue safely and process on restart.

---

## 03. Layer 1 — Capture Layer

### VS Code Extension (TypeScript)

The extension is the primary capture surface. It hooks into VS Code's native event APIs — no process injection, no filesystem polling. All hooks are passive listeners that fire and forget into the Redis queue.

#### Events Captured

| Event | VS Code API | Payload Captured | Frequency |
|-------|------------|-----------------|-----------|
| File opened | `workspace.onDidOpenTextDocument` | filepath, language, git branch | On open |
| File edited | `workspace.onDidChangeTextDocument` | changed line range + surrounding 5 lines | Debounced 5s |
| Terminal command | `window.onDidWriteTerminalData` | command text (stripped of secrets) | On enter |
| Terminal output | `window.onDidWriteTerminalData` | last 10 lines of output | Debounced 3s |
| Git branch change | `GitExtension API` | branch name, last commit message | On change |
| Debug session | `debug.onDidStartDebugSession` | config name, file being debugged | On start |
| AI chat opened | `vscode.lm API events` | model used, prompt prefix (50 chars) | On open |

#### Secret Scrubbing (Critical)

Before any event is enqueued, a scrubber strips sensitive data. This runs synchronously in < 0.5ms using regex patterns:

- Strips strings matching: API keys, tokens, passwords, connection strings, JWTs
- Replaces with placeholder: `[REDACTED_SECRET]`
- Pattern library is user-extensible via `settings.json`
- No network call is made during scrubbing — purely local regex

#### Performance Budget

> **Hard Constraint:** The VS Code extension must consume < 5MB RAM and < 0.5% CPU at idle. Every event handler must complete in under 2ms. Anything heavier goes to the FastAPI worker via Redis. This is non-negotiable — one laggy extension causes immediate uninstall.

### Browser Extension (Manifest V3)

A minimal Chrome/Firefox extension that captures browsing context relevant to development. It does NOT capture page content by default — only metadata.

| Data Captured | How | Default |
|--------------|-----|---------|
| Active tab URL + title | `tabs.onActivated` listener | ON |
| Time spent on tab (> 30s) | Focus timer per tab | ON |
| Highlighted text (user-initiated) | Context menu "Save to ContextPilot" | OFF until enabled |
| Page content | Not captured | NEVER |

The browser extension communicates with the local FastAPI agent via `localhost:7723` (configurable). No cloud relay — direct local HTTP only.

---

## 04. Layer 2 — Ingestion Pipeline

The ingestion pipeline is a FastAPI background worker that continuously drains the Redis capture queue, processes events, and writes to the vector store. It is the most computationally intensive component — but it runs fully async and never blocks the editor.

### Pipeline Stages

#### Stage 1 — Event Normalization

Raw events arrive in different shapes from the VS Code extension vs. the browser extension. Normalization converts them into a unified `ContextEvent` schema:

```python
ContextEvent(id, timestamp, source, event_type, filepath, content, git_branch, session_id)
```

#### Stage 2 — Chunking Strategy

Standard RAG chunking performs poorly on developer context because code, terminal output, and prose have different optimal chunk sizes. ContextPilot uses a type-aware chunker:

| Content Type | Chunk Strategy | Chunk Size | Overlap |
|-------------|---------------|-----------|---------|
| Source code | Function/class boundary detection (Tree-sitter) | 200–400 tokens | 1 function boundary |
| Terminal output | Command + output as atomic unit | 150–300 tokens | None |
| Docs page / URL | Sentence boundary chunking | 300–512 tokens | 50 tokens |
| Highlighted text | No chunking (preserve as-is) | < 512 tokens | N/A |
| Git commit message | No chunking | < 100 tokens | N/A |

#### Stage 3 — Embedding

Embeddings are generated using the Gemini Embedding API (`text-embedding-004`, 768 dimensions). This is the only external API call in the entire pipeline, and it is optional — a local Ollama fallback (`nomic-embed-text`) is supported for fully offline operation.

> **Embedding Consistency Rule:** All chunks must use the same model and dimension throughout the lifecycle of an index. If the user switches from Gemini to Ollama embeddings, the index must be rebuilt. ContextPilot handles this automatically with a `model_fingerprint` check on startup.

#### Stage 4 — Metadata Tagging

Each embedded chunk is tagged with structured metadata for hybrid filtering at query time:

- `file_path` — enables "only show context relevant to this file" queries
- `git_branch` — enables "what was I doing on feature/auth?" queries
- `session_id` — groups related events into reconstructable work sessions
- `event_type` — filters by code vs. terminal vs. browser context
- `project_id` — enables multi-project isolation
- `timestamp` — enables recency weighting in retrieval scoring

---

## 05. Layer 3 — Context Store

The context store is the persistence backbone. It uses PostgreSQL + pgvector as the primary store — the same stack used in EduIntel and BizMind — which means zero new infrastructure learning. Redis serves as the write-through cache and capture queue.

### PostgreSQL Schema (Core Tables)

#### `context_events`

```sql
id                UUID PRIMARY KEY
session_id        UUID NOT NULL
project_id        UUID NOT NULL
event_type        VARCHAR(50) NOT NULL  -- file_open | terminal | browser | git
source            VARCHAR(20) NOT NULL  -- vscode | browser
filepath          TEXT
git_branch        VARCHAR(255)
content           TEXT NOT NULL
embedding         vector(768)
created_at        TIMESTAMPTZ DEFAULT NOW()
model_fingerprint VARCHAR(64)           -- embedding model version hash
```

#### `work_sessions`

```sql
id          UUID PRIMARY KEY
project_id  UUID NOT NULL
git_branch  VARCHAR(255)
started_at  TIMESTAMPTZ
ended_at    TIMESTAMPTZ
summary     TEXT          -- LLM-generated, populated lazily
event_count INT
```

#### `projects`

```sql
id         UUID PRIMARY KEY
name       VARCHAR(255)
root_path  TEXT NOT NULL UNIQUE
created_at TIMESTAMPTZ
```

### pgvector Index Strategy

| Index | Type | Use Case | Parameters |
|-------|------|---------|-----------|
| `idx_embedding_cosine` | IVFFlat (cosine) | Semantic similarity queries | lists=100 |
| `idx_created_at` | BTREE | Recency filtering | DESC |
| `idx_filepath` | BTREE | File-scoped queries | Standard |
| `idx_session_id` | BTREE | Session reconstruction | Standard |

### Redis Usage

- `cp:events` (Stream) — capture queue from VS Code/browser extensions
- `cp:session:{id}` (String) — active session metadata, TTL 4h
- `cp:recent:{project_id}` (String) — last 20 context chunks (hot cache for MCP)
- `cp:summary:{session_id}` (String) — cached session summary, TTL 7d

### Retention Policy

By default, context events older than 90 days are soft-deleted (`deleted_at` set, not physically removed). Physical purge runs weekly. Pro users get unlimited history. Free users get a 30-day rolling window. A background `pg_cron` job handles both.

---

## 06. Layer 4 — Query & Reasoning Engine

This layer is the heart of ContextPilot's intelligence. It transforms raw stored events into coherent, useful context that makes AI tools dramatically more effective. It uses LangGraph for agent orchestration — your existing skill set from EduIntel LK applies directly.

### Retrieval Strategy — Hybrid Search

Pure vector search alone produces poor results for developer context because recency and file proximity matter as much as semantic similarity. ContextPilot uses a four-signal scoring function:

| Signal | Weight | Rationale |
|--------|--------|-----------|
| Vector cosine similarity | 40% | Semantic relevance to the current query |
| Recency decay | 30% | Events from last 2h scored higher than last 2 weeks |
| File path proximity | 20% | Events from same file/directory scored higher |
| Session continuity | 10% | Events from same work session scored higher |

**Final scoring formula:**

```
score = 0.4 * cosine + 0.3 * recency_decay(t) + 0.2 * path_sim + 0.1 * session_match
```

### LangGraph Agent — Session Reconstruction

When a developer opens a project after a gap, ContextPilot's reconstruction agent builds a "where you left off" summary. This runs lazily (on-demand, not at capture time) using a 4-node LangGraph graph:

| Node | Input | Action | Output |
|------|-------|--------|--------|
| `fetch_recent_events` | project_id, lookback window | Query PostgreSQL for last N events in session | Raw event list |
| `cluster_by_task` | Raw event list | Group events by file clusters + time gaps | Task clusters |
| `summarize_clusters` | Task clusters | Gemini Flash call per cluster (cheap, fast) | Cluster summaries |
| `synthesize_summary` | Cluster summaries | Single Gemini Flash call to unify into narrative | Final session summary |
| `cache_result` | Final summary | Write to Redis + `sessions.summary` | Done |

> **Cost Note:** Session reconstruction uses Gemini Flash (not Pro) — each reconstruction costs approximately $0.0008–0.002 per session depending on event count. At 10 reconstructions per active user per day, this is < $0.02/user/day. Easily absorbed in the $11/mo Pro price.

### Query API Endpoints (FastAPI)

| Endpoint | Method | Purpose | Latency Target |
|----------|--------|---------|---------------|
| `/query/context` | POST | Main RAG query for MCP tool calls | < 150ms |
| `/session/reconstruct/{project_id}` | GET | Trigger session reconstruction | < 3s (cached < 50ms) |
| `/session/recent/{project_id}` | GET | Last 20 events (hot path) | < 20ms (Redis) |
| `/event/ingest` | POST | Direct ingest from extensions (bypass queue) | < 10ms |
| `/health` | GET | Health check for VS Code extension watchdog | < 5ms |

---

## 07. Layer 5 — Injection Layer (MCP Server)

The injection layer is what makes ContextPilot feel like magic to the developer. It is a standards-compliant MCP server that all major AI coding tools (Cursor, Claude Code, VS Code Copilot Chat, Windsurf, Continue.dev) auto-discover and use without any configuration.

### MCP Tool Definitions

#### Tool 1: `get_recent_context`

```json
{
  "description": "Returns the developer's recent work context for the current project",
  "input": { "project_id": "string", "limit": "number (default 10)" },
  "output": { "events": "ContextChunk[]", "session_summary": "string" },
  "when_to_use": "At the start of any new coding conversation"
}
```

#### Tool 2: `query_context`

```json
{
  "description": "Semantic search over developer's entire work history",
  "input": { "query": "string", "filepath": "string?", "lookback_days": "number?" },
  "output": { "chunks": "RankedContextChunk[]", "confidence": "number" },
  "when_to_use": "When developer references something they 'did before' or 'read somewhere'"
}
```

#### Tool 3: `get_session_summary`

```json
{
  "description": "Returns a narrative summary of the last work session",
  "input": { "project_id": "string" },
  "output": { "summary": "string", "key_files": "string[]", "last_task": "string" },
  "when_to_use": "When developer asks 'where was I?' or opens project after > 4h gap"
}
```

### MCP Registration — Zero Config

The VS Code extension registers the MCP server programmatically using the VS Code Language Model API. The developer never touches a config file:

```typescript
vscode.lm.registerMcpServerDefinitionProvider("contextpilot", {
  provideMcpServerDefinitions: () => [{
    label: "ContextPilot",
    command: { command: "node", args: [agentPath, "--mcp"] }
  }]
})
```

Once registered, the MCP server appears in Cursor's tool panel, Claude Code's tool list, and Copilot Chat's context menu automatically within 2–3 seconds.

### Compatibility Matrix

| AI Tool | Integration Method | Auto-Discovered? | Manual Step Required? |
|---------|-------------------|-----------------|----------------------|
| Cursor | MCP server via VS Code LM API | Yes | None |
| Claude Code | MCP server (stdio) | Yes | None |
| VS Code Copilot Chat | MCP server via VS Code LM API | Yes | None |
| Windsurf | MCP server (HTTP) | Yes | None |
| Continue.dev | MCP + context provider API | Yes | None |
| Aider (terminal) | MCP stdio + --context flag | Partial | Add `--mcp` flag once |
| JetBrains AI | HTTP MCP endpoint | No | Paste localhost URL once |

---

## 08. Data Privacy & Security Design

Privacy is a first-class feature, not an afterthought. A developer context tool that leaks data would be dead on arrival. Every design decision in this section exists to make "your data never leaves your machine" a technical truth, not a marketing claim.

### Data Residency

- All PostgreSQL data lives in `~/.contextpilot/db/` on the local machine
- All Redis data is in-memory only (no AOF persistence by default)
- The MCP server binds exclusively to `127.0.0.1` — no LAN/WAN exposure
- The browser extension communicates only to `localhost:7723`
- No analytics, no crash reporting, no telemetry unless explicitly opted in

### Sync Architecture (Pro Tier)

Pro users can sync their context index across machines. The sync model is end-to-end encrypted — ContextPilot's servers never see plaintext data:

1. User generates a sync key (32-byte random, stored only on their devices)
2. Before upload, the local index is AES-256-GCM encrypted with the sync key
3. Encrypted blob is pushed to ContextPilot's S3-compatible storage
4. Second machine downloads the blob and decrypts locally with the same sync key
5. ContextPilot infrastructure sees only an opaque encrypted blob — never content

> **Trust Model:** Even if ContextPilot's sync servers were compromised, the attacker would only obtain AES-256 encrypted blobs without the user's sync key. The sync key is never transmitted to or stored on ContextPilot infrastructure.

### Secret Scrubbing Patterns (Default)

| Pattern Type | Example Match | Action |
|-------------|-------------|--------|
| AWS credentials | `AKIA[0-9A-Z]{16}` | Replace with `[REDACTED_AWS_KEY]` |
| Generic API keys | `sk-[a-zA-Z0-9]{32,}` | Replace with `[REDACTED_API_KEY]` |
| JWTs | `eyJ[A-Za-z0-9+/]{20,}` | Replace with `[REDACTED_JWT]` |
| Connection strings | `postgresql://user:pass@host` | Replace with `[REDACTED_CONN_STR]` |
| Private IPs in context | `192.168.x.x`, `10.x.x.x` | Optionally redact (user setting) |

---

## 09. Monetization & Pricing Architecture

### Tier Structure

| Feature | Free | Pro ($11/mo) | Team ($29/user/mo) |
|---------|------|-------------|-------------------|
| Context history | 30 days | Unlimited | Unlimited |
| MCP injection | ✅ | ✅ | ✅ |
| Session reconstruction | 3/day | Unlimited | Unlimited |
| Multi-machine sync | ❌ | ✅ E2E encrypted | ✅ |
| Project Memory snapshots | ❌ | ✅ Unlimited | ✅ |
| Team context sharing | ❌ | ❌ | ✅ |
| Shared project index | ❌ | ❌ | ✅ |
| Admin dashboard | ❌ | ❌ | ✅ |
| SSO / SAML | ❌ | ❌ | ✅ |

### Revenue Model

The monetization flywheel is designed around compounding retention — a developer's context index becomes more valuable every day. Switching cost grows naturally.

- Free tier converts at 8–12% (industry norm for dev tools with genuine free value)
- Pro retention target: > 85% monthly because the tool is embedded in daily workflow
- Team tier unlocks via natural land-and-expand: one Pro dev on a team → shares context → teammates want it
- Lifetime early-bird at $149 (first 300 users) — converts fence-sitters and funds early infra

### Conservative 12-Month Projection

| Month | Total Installs | Paying Users | MRR |
|-------|--------------|-------------|-----|
| Month 1 | 800 | 40 | $440 |
| Month 2 | 1,800 | 120 | $1,320 |
| Month 3 | 3,200 | 280 | $3,080 |
| Month 4 | 5,000 | 480 | $5,280 |
| Month 6 | 9,000 | 900 | $9,900 |
| Month 9 | 16,000 | 1,600 | $17,600 |
| Month 12 | 24,000 | 2,400 | $26,400 |

> **Assumption Note:** These projections assume zero paid marketing. Growth driver is word-of-mouth from developers who experience a genuine "aha" moment, plus a Product Hunt launch (target top 3 Product of the Day) and targeted posts on r/devtools, Hacker News Show HN, and relevant Discord servers.

---

## 10. 6-Week Build Roadmap

### Week 1–2: Core Pipeline (No UI)

**Goal:** Events flowing from VS Code → Redis → PostgreSQL → MCP. Nothing else.

- Day 1–2: VS Code extension scaffold + file/terminal event hooks (TypeScript)
- Day 3: Redis stream integration + secret scrubber
- Day 4–5: FastAPI ingestion worker — normalization, chunking, Gemini embedding
- Day 6–7: PostgreSQL schema + pgvector setup + IVFFlat index
- Day 8–9: Basic RAG query endpoint (`POST /query/context`)
- Day 10: MCP server scaffold — `get_recent_context` tool only
- Day 11–12: End-to-end smoke test: open VS Code → ask Cursor a question → verify context injected
- Day 13–14: Secret scrubbing hardening + basic error handling + logging

### Week 3: Browser Extension + Session Reconstruction

- Day 15–16: Chrome/Firefox Manifest V3 extension — tab capture → localhost HTTP
- Day 17–18: LangGraph session reconstruction graph (4 nodes)
- Day 19–20: `get_session_summary` MCP tool + Redis caching
- Day 21: Hybrid scoring (recency + path proximity signals added to query)

### Week 4: VS Code Sidebar UI + Polish

- Day 22–24: VS Code WebView panel — timeline view of recent context events
- Day 25–26: "Where was I?" command (triggers reconstruction, shows in sidebar)
- Day 27–28: Ollama local embedding fallback + model fingerprint check

### Week 5: Pro Tier Infrastructure

- Day 29–30: Auth (Supabase Auth — minimal setup, handles JWTs)
- Day 31–32: E2E encrypted sync — AES-256-GCM + S3-compatible storage (Cloudflare R2)
- Day 33: History limit enforcement for free tier (30-day purge job)
- Day 34–35: Stripe billing integration — Pro subscription + lifetime tier

### Week 6: Beta Launch Prep

- Day 36–37: Project Memory snapshots feature (named checkpoints)
- Day 38–39: Onboarding flow — first-run wizard in VS Code sidebar
- Day 40: Performance audit — confirm < 5MB RAM, < 0.5% CPU on idle
- Day 41: Beta recruitment — 30 developers from target communities
- Day 42: Product Hunt draft + landing page (contextpilot.dev)

---

## 11. Risks & Mitigations

| Risk | Severity | Likelihood | Mitigation |
|------|----------|-----------|-----------|
| Extension causes VS Code lag | Critical | Medium | Hard 2ms event handler budget. All heavy work in FastAPI worker via Redis. Load test at 10k events/day. |
| Gemini API price increase | Medium | Low | Ollama local fallback already designed in. Users can switch without data loss. |
| Cursor/MCP API breaking changes | Medium | Medium | MCP is now an open standard (not Cursor-proprietary). Fallback to `.cursor/rules` file write already built. |
| Low conversion rate on free tier | Medium | Medium | Free tier is deliberately limited (30 days). The value cliff at day 31 is the conversion trigger. |
| Privacy concerns block adoption | High | Low | Full local-first architecture. Open source the capture + ingestion layers for inspection. Never touch page content. |
| Solo dev burnout on 6-week sprint | Medium | High | Week 1–2 pipeline is the real MVP. Weeks 3–6 are iterative additions. Ship beta at week 2 end if needed. |

---

## 12. Complete Technology Stack

| Component | Technology | Why This Choice |
|-----------|-----------|----------------|
| VS Code Extension | TypeScript + VS Code Extension API | Only way to access editor events natively. No performance risk. |
| Browser Extension | Manifest V3 (Chrome/Firefox) | Standard, future-proof, supports both browsers from one codebase. |
| Local Agent / API | Python + FastAPI | Existing stack. Async-native. Fast enough for local use. |
| Task Queue | Redis Streams | Decouples capture from processing. Zero data loss on crash. Tiny footprint. |
| Vector Store | PostgreSQL + pgvector | Existing stack. No new infra. Handles 10M+ vectors on laptop easily. |
| Cache | Redis | Sub-millisecond hot path for recent context. Already in stack. |
| Agent Orchestration | LangGraph | Existing skill from EduIntel. Session reconstruction is a natural graph. |
| LLM Inference | Gemini Flash (summaries) | Preferred provider. Flash is cheap enough for background jobs. |
| Embeddings | Gemini text-embedding-004 | Consistent quality. Ollama nomic-embed-text as offline fallback. |
| MCP Server | Node.js MCP SDK (stdio) | Official SDK. Minimal overhead. TypeScript reuse from extension. |
| Auth | Supabase Auth | Zero ops. Handles JWT, OAuth, email — done in one day. |
| Billing | Stripe | Industry standard. Handles subscriptions + lifetime tiers cleanly. |
| Sync Storage | Cloudflare R2 | S3-compatible. Generous free tier. No egress fees. |
| Framework detection | Tree-sitter (in extension) | Fast, accurate, runs synchronously in < 1ms. |

---

*— End of ContextPilot System Design v1.0 —*
