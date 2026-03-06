# ContextPilot — Pre-Build Critical Scenarios
## Everything You Need to Decide Before Writing a Single Line of Code

> This document covers every critical architectural, infrastructure, and UX decision
> surfaced during the design phase. Read this fully before starting Week 1.

---

## Table of Contents

1. [Hosting & Infrastructure — What You Actually Need](#1-hosting--infrastructure--what-you-actually-need)
2. [Local Storage — Why Not PostgreSQL + Redis](#2-local-storage--why-not-postgresql--redis)
3. [LLM Strategy — Gemini vs Ollama](#3-llm-strategy--gemini-vs-ollama)
4. [First-Run Experience — What the Developer Sees](#4-first-run-experience--what-the-developer-sees)
5. [Data Storage — Local vs Cloud Boundaries](#5-data-storage--local-vs-cloud-boundaries)
6. [MCP Compatibility — What Happens if It Breaks](#6-mcp-compatibility--what-happens-if-it-breaks)
7. [Performance Contract — The Non-Negotiables](#7-performance-contract--the-non-negotiables)
8. [Secret Scrubbing — What Gets Captured and What Doesn't](#8-secret-scrubbing--what-gets-captured-and-what-doesnt)
9. [Free vs Pro Boundary — Where the Wall Is](#9-free-vs-pro-boundary--where-the-wall-is)
10. [Embedding Consistency — The Silent Killer](#10-embedding-consistency--the-silent-killer)
11. [Distribution Strategy — How the First 500 Users Find You](#11-distribution-strategy--how-the-first-500-users-find-you)

---

## 1. Hosting & Infrastructure — What You Actually Need

### The short answer

**You need zero cloud hosting to launch and validate ContextPilot.**

Everything in the free tier runs entirely on the developer's local machine. You only touch cloud infrastructure when a Pro user needs multi-machine sync — and even then, the services involved have free tiers that cover your first few hundred paying users comfortably.

---

### Free Tier — Fully Local, Zero Servers

Every component runs on the developer's own machine:

| Component | Where it runs | Developer installs? |
|-----------|-------------|-------------------|
| VS Code extension | Inside VS Code | Auto — via Marketplace |
| FastAPI agent | Background process at `localhost:7723` | Auto — bundled with extension |
| LanceDB (vector store) | `~/.contextpilot/data/` (file-based) | Nothing — pure Python, bundled |
| diskcache (cache layer) | `~/.contextpilot/cache/` (file-based) | Nothing — pure Python, bundled |
| asyncio.Queue (capture buffer) | In-process memory | Nothing — built into Python |
| MCP server | Spawned by extension (stdio) | Nothing — auto-started |

**What you ship:** A VS Code Marketplace extension + a small local agent binary (packaged via PyInstaller or similar). The extension installs the agent on first run. The developer never opens a terminal to set anything up.

**Your monthly infra cost for the entire free tier: $0.**

---

### Pro Tier — Minimal Cloud, Maximum Simplicity

The only Pro feature requiring cloud is **multi-machine sync**. The architecture is designed so your servers never see the developer's actual data:

```
Developer Machine A
  └── Encrypts index with AES-256-GCM (sync key never leaves device)
  └── Uploads opaque encrypted blob → Cloudflare R2

Developer Machine B
  └── Downloads same blob from Cloudflare R2
  └── Decrypts locally with sync key
  └── ContextPilot infrastructure sees: encrypted bytes only. Nothing else.
```

Services needed for Pro:

| Service | Purpose | Free Tier | Paid kicks in at |
|---------|---------|-----------|-----------------|
| Cloudflare R2 | Encrypted sync blob storage | 10 GB free | ~600 active Pro users |
| Supabase | Auth (email, OAuth, JWT) | 50,000 MAU free | Well beyond launch |
| Stripe | Billing & subscriptions | 2.9% + 30¢ per charge | Only on revenue |
| Cloudflare Workers | Team index relay (Team tier only) | 100k req/day free | Team tier launch |

**Your infra cost at launch with 0–200 Pro users: ~$0/month.**
**Your infra cost at 500 Pro users: ~$8–15/month (R2 storage only).**

---

### What You Never Need

- No VPS or app server for the free tier
- No PostgreSQL server (replaced by embedded LanceDB)
- No Redis server (replaced by asyncio.Queue + diskcache)
- No LLM inference server (developer uses their own API key)
- No Docker in production (all dependencies are pure Python, bundled in the agent)

---

### The Infrastructure Scaling Path

```
Launch (0–200 users)    → Cloudflare R2 + Supabase free tiers. Cost: $0/mo
Growth (200–2,000)      → R2 paid (~$5–15/mo). Supabase still free. Cost: ~$15/mo
Scale (2,000–10,000)    → R2 + Supabase Pro ($25/mo). Cost: ~$40/mo
Enterprise (10,000+)    → Evaluate dedicated infra. By now MRR is $100k+.
```

**The infra cost curve is essentially flat until you have serious revenue. This is intentional.**

---

## 2. Local Storage — Why Not PostgreSQL + Redis

This is the most important infrastructure decision in the entire product. The original system design assumed PostgreSQL + pgvector + Redis for local storage. **This was wrong for a local-first developer tool.** Here is the full reasoning and the correct replacement.

---

### The Problem with PostgreSQL + Redis Locally

A typical developer's machine has neither PostgreSQL nor Redis installed. If ContextPilot required either, here is what would happen:

```
Developer installs extension
  → Extension tries to connect to postgres://localhost:5432
  → Connection refused
  → Extension shows error or silently fails
  → Developer has no context capture
  → Developer uninstalls within 60 seconds
```

Even if you bundle an installer, running PostgreSQL as a background system service on a developer's laptop is heavyweight, requires elevated permissions, conflicts with existing Postgres installs, and is simply not acceptable UX for a VS Code extension. Redis has the same problem.

Look at how every successful local-first developer tool handles this:

| Tool | Local storage approach | Developer installs? |
|------|----------------------|-------------------|
| Obsidian | Bundled SQLite | Nothing |
| VS Code itself | Bundled SQLite + JSON files | Nothing |
| Cursor | Bundled SQLite | Nothing |
| Docker Desktop | Bundled VM runtime | Nothing |
| Continue.dev | LanceDB (embedded) | Nothing |

**The pattern is universal: bundle the dependency, never ask the developer to install it.**

---

### The Correct Replacement Stack

Each original component has a drop-in embedded replacement that requires zero installation:

| Original | Problem | Replacement | Install required? |
|----------|---------|-------------|-----------------|
| PostgreSQL + pgvector | System service, port 5432, elevated permissions | **LanceDB** | No — `pip install lancedb`, bundled |
| Redis (capture queue) | System service, port 6379 | **`asyncio.Queue`** | No — built into Python stdlib |
| Redis (cache layer) | System service, port 6379 | **`diskcache`** | No — `pip install diskcache`, bundled |

---

### LanceDB — The Core Replacement

LanceDB is a purpose-built embedded vector database. It is the right tool here for every reason that matters:

**Zero infrastructure.** It is a Python library, not a server. `import lancedb` and it works. Data is stored as files in a directory you choose. No port, no service, no permissions.

**Native vector search.** Cosine similarity, L2, dot product — all built in. Replaces pgvector entirely with a simpler API.

**Production-proven for this exact use case.** Continue.dev, Cursor, and many other AI coding tools use LanceDB locally for the same reason. It handles 10M+ vectors on a laptop with sub-100ms queries.

**File-based storage = trivially syncable.** For Pro sync, you zip `~/.contextpilot/data/`, encrypt it, push to R2. With Postgres you'd need `pg_dump` and restore logic — fragile and complex. With LanceDB files you just copy a folder.

```python
import lancedb
import pyarrow as pa

# Connect — creates directory if not exists, no server needed
db = lancedb.connect("~/.contextpilot/data")

# Create table with schema
schema = pa.schema([
    pa.field("id", pa.string()),
    pa.field("content", pa.string()),
    pa.field("filepath", pa.string()),
    pa.field("git_branch", pa.string()),
    pa.field("event_type", pa.string()),
    pa.field("session_id", pa.string()),
    pa.field("project_id", pa.string()),
    pa.field("timestamp", pa.float64()),
    pa.field("model_fingerprint", pa.string()),
    pa.field("vector", pa.list_(pa.float32(), 768)),  # Gemini embedding dims
])
table = db.create_table("context_events", schema=schema, exist_ok=True)

# Insert event
table.add([{
    "id": str(uuid4()),
    "content": "opened auth/middleware.py",
    "filepath": "auth/middleware.py",
    "git_branch": "feature/auth",
    "event_type": "file_open",
    "session_id": session_id,
    "project_id": project_id,
    "timestamp": time.time(),
    "model_fingerprint": "gemini:text-embedding-004:768",
    "vector": embedding_vector,
}])

# Query — vector search with metadata filter
results = (
    table.search(query_vector)
    .metric("cosine")
    .where(f"project_id = '{project_id}'")
    .limit(10)
    .to_pandas()
)
```

---

### asyncio.Queue — Replaces Redis Stream (Capture Buffer)

The Redis stream's job was to decouple the VS Code extension (fast, must not block) from the ingestion worker (slow, does embedding). `asyncio.Queue` does exactly the same job inside the FastAPI process:

```python
from asyncio import Queue

# Global capture queue — lives in the FastAPI agent process
capture_queue: Queue = Queue(maxsize=10_000)

# VS Code extension POSTs events here — handler returns in < 1ms
@app.post("/event/capture")
async def capture_event(event: RawEvent):
    await capture_queue.put(event)   # non-blocking, instant
    return {"status": "queued"}

# Background worker drains queue, embeds, writes to LanceDB
async def ingestion_worker():
    while True:
        event = await capture_queue.get()
        embedding = await embed(event.content)    # Gemini or Ollama
        await write_to_lancedb(event, embedding)
        capture_queue.task_done()
```

If the FastAPI agent restarts, the in-memory queue is lost — but those are just the last few seconds of events before shutdown, which is an acceptable tradeoff versus running a Redis server. If you need crash durability, you can add a simple JSON append-log as a write-ahead buffer (50 lines of code, zero dependencies).

---

### diskcache — Replaces Redis Cache Layer

Redis was used for caching session summaries and recent context chunks. `diskcache` provides the same persistent key-value cache backed by SQLite files — zero server, zero config:

```python
import diskcache as dc

cache = dc.Cache("~/.contextpilot/cache")

# Cache session summary with 7-day TTL
cache.set(f"summary:{session_id}", summary_text, expire=7 * 24 * 3600)

# Read — sub-millisecond from disk
summary = cache.get(f"summary:{session_id}")

# Cache recent context chunks — TTL 4 hours
cache.set(f"recent:{project_id}", recent_chunks, expire=4 * 3600)
```

Performance is within acceptable range: `diskcache` reads are ~1–5ms vs Redis's < 1ms. For ContextPilot's access patterns (a few reads per MCP tool call) this difference is invisible to the developer.

---

### Revised Local File Structure

```
~/.contextpilot/
├── data/
│   ├── context_events.lance/       ← LanceDB table (vectors + metadata)
│   ├── work_sessions.lance/        ← LanceDB table (session records)
│   └── projects.lance/             ← LanceDB table (project registry)
├── cache/
│   └── cache.db                    ← diskcache (SQLite-backed)
├── logs/
│   └── agent.log
└── config.json                     ← API keys (encrypted), settings
```

Everything is files. No ports. No services. No permissions. The developer never knows this exists.

---

### When Does Real PostgreSQL + Redis Apply?

Only for the **Team tier** — when multiple developers need a shared, centrally-accessible index. Even then, you ship a single Docker Compose file. The developer runs one command:

```bash
docker compose up -d
```

That brings up Postgres + pgvector + Redis + the ContextPilot agent pre-configured. They never install anything manually. The free and Pro tiers never touch Docker at all.

```yaml
# docker-compose.yml — Team tier only
services:
  postgres:
    image: pgvector/pgvector:pg16
    environment:
      POSTGRES_DB: contextpilot
      POSTGRES_PASSWORD: ${DB_PASSWORD}
    volumes:
      - pgdata:/var/lib/postgresql/data

  redis:
    image: redis:7-alpine
    command: redis-server --maxmemory 256mb

  agent:
    image: contextpilot/agent:latest
    environment:
      STORAGE_BACKEND: postgres      # switches from LanceDB to Postgres
      DATABASE_URL: postgresql://...
      REDIS_URL: redis://redis:6379
    ports:
      - "7723:7723"

volumes:
  pgdata:
```

The agent detects `STORAGE_BACKEND=postgres` and switches its storage adapter. The rest of the codebase is unchanged — LanceDB and Postgres share the same interface via a storage adapter pattern.

---

### Storage Adapter Pattern (Keep the Codebase Clean)

Design the storage layer behind an abstract interface from day 1. This makes the LanceDB → Postgres switch for Team tier trivial:

```python
# storage/base.py
class ContextStore(ABC):
    @abstractmethod
    async def insert(self, event: ContextEvent) -> None: ...

    @abstractmethod
    async def search(self, vector: list[float], filters: dict, limit: int) -> list[ContextEvent]: ...

    @abstractmethod
    async def get_recent(self, project_id: str, limit: int) -> list[ContextEvent]: ...

# storage/lancedb_store.py  ← Free + Pro tier
class LanceDBStore(ContextStore): ...

# storage/postgres_store.py ← Team tier
class PostgresStore(ContextStore): ...

# In agent startup:
store = LanceDBStore() if settings.storage_backend == "lancedb" else PostgresStore()
```

Write `LanceDBStore` first. `PostgresStore` can come later when you build Team tier. The rest of the application never knows the difference.

---

## 3. LLM Strategy — Gemini vs Ollama

### Two separate jobs, two separate answers

ContextPilot uses LLMs for two completely different tasks. They have different performance needs, different cost profiles, and different fallback strategies.

| Job | Frequency | Latency requirement | Who pays the API cost |
|-----|-----------|--------------------|-----------------------|
| Embeddings | Every captured event (~100–500/day) | < 500ms acceptable | Developer (their API key) |
| Summarization | On-demand, ~5–10x/day | < 5s acceptable | Developer (their API key) |

**Critical insight: You never pay for LLM inference. The developer uses their own API key. Your cost is $0 regardless of usage.**

---

### Job 1 — Embeddings

**Default: Gemini `text-embedding-004`**

- 768 dimensions, strong semantic quality
- Cost: $0.00004 per 1,000 tokens
- A full day of heavy coding (~500 events, ~200 tokens each) = **$0.004/day**
- A full month of heavy use = **~$0.12/month** — essentially free
- Developer pastes their Gemini API key once on first run. Never again.
- Gemini free tier (1,500 requests/day) covers most developers entirely at no cost

**Fallback: Ollama `nomic-embed-text`**

- Developer must have Ollama installed + model pulled (274MB one-time download)
- Zero API cost, fully offline forever after
- Slightly lower embedding quality — acceptable for this use case
- ContextPilot auto-detects if Ollama is running and offers it as an alternative
- **Not required. Optional for developers who want zero API dependency.**

**Decision: Ship Gemini as default. Surface Ollama as "Offline Mode" in settings.**

---

### Job 2 — Summarization (Session Reconstruction)

**Default: Gemini Flash (`gemini-2.0-flash`)**

- Fast (2–4s per summary), very cheap
- Cost: ~$0.0001 per summary (input + output combined)
- 10 summaries/day = **$0.001/day** — negligible
- Full month of heavy use = **$0.03/month**
- Uses the same API key as embeddings — zero extra setup

**Fallback: Ollama local model**

- Recommended model: `gemma3:4b` (3.3GB) or `llama3.2:3b` (2GB)
- Fully offline, zero cost
- Slower: 30–90s per summary vs 2–4s via API
- Acceptable for developers who explicitly choose offline mode

**Decision: Gemini Flash as default. Ollama fallback enabled automatically if Gemini key is absent.**

---

### The Decision Tree ContextPilot Follows at Startup

```
On first run:
├── Gemini API key present?
│   ├── YES → Use Gemini for embeddings + summarization (default, best UX)
│   └── NO  → Is Ollama running?
│             ├── YES → Use Ollama for both (offline mode)
│             └── NO  → Show onboarding: "Choose your AI backend"
│                       ├── Option A: Paste Gemini API key (recommended)
│                       └── Option B: Install Ollama (offline mode)

On every subsequent run:
├── Check if configured backend is reachable
├── If Gemini unreachable (no internet) → auto-fallback to Ollama if installed
└── If neither available → pause capture, show status bar warning
```

---

### What the Developer Actually Experiences

**Path A — Gemini (90% of users):**
```
Install extension → "Paste your Gemini API key" → done
Context capture starts immediately. Zero further setup. Ever.
```

**Path B — Ollama (10% of users, offline preference):**
```
Install extension → "Use Offline Mode?" → one click
→ ContextPilot installs Ollama + pulls nomic-embed-text (~274MB)
→ Done. No API key. No internet required after this point.
```

---

### Why Not OpenAI / Anthropic as Default?

| Provider | Issue |
|----------|-------|
| OpenAI | No meaningful free tier for embeddings. Cost adds up for high-frequency capture. |
| Anthropic | No embedding model. Would need OpenAI for embeddings + Anthropic for summaries — two keys, more friction. |
| Gemini | Free tier covers most users entirely. Single key for both jobs. Your existing preferred provider. |

**Gemini wins on UX simplicity + cost for this specific use case.**

---

## 4. First-Run Experience — What the Developer Sees

This is the most important UX surface in the entire product. A confusing first-run kills retention before the user ever experiences value.

### The Ideal First-Run Flow (< 90 seconds total)

```
1. Developer installs from VS Code Marketplace (one click)

2. Extension activates → sidebar panel opens automatically
   → "Welcome to ContextPilot — AI memory for your workflow"

3. Step 1 of 3: Choose AI backend
   [ Use Gemini API (recommended) ]  [ Use Offline Mode (Ollama) ]

4a. If Gemini chosen:
    → "Paste your Gemini API key"
    → Link: "Get a free key at aistudio.google.com"
    → Key stored securely in VS Code SecretStorage (never in plaintext)

4b. If Ollama chosen:
    → "Installing Ollama + embedding model (~274MB)"
    → Progress bar → done

5. Step 2 of 3: Privacy confirmation
   → "All context stays on your machine. Nothing is sent anywhere except
      your own Gemini API (if chosen). No telemetry. No tracking."
   → [ I understand — start capturing ]

6. Step 3 of 3: Done
   → "ContextPilot is active. Just code normally."
   → Status bar icon appears (green dot = capturing)
   → Toast: "MCP server registered — Cursor and Claude Code can now use your context"

Total time: 45–90 seconds.
Developer has done nothing technical.
```

### What NOT to show on first run

- No mention of PostgreSQL, Redis, pgvector, or any infra
- No file paths or config locations
- No "advanced settings" (save for later)
- No request for more than one thing at a time
- No tutorial walkthrough (context capture is passive — there's nothing to learn)

---

## 5. Data Storage — Local vs Cloud Boundaries

Understanding exactly what lives where prevents privacy mistakes and sets correct user expectations.

### Data map

| Data | Location | Encrypted at rest? | Leaves device? |
|------|----------|--------------------|----------------|
| Captured events (raw) | `~/.contextpilot/db/` (Postgres) | No (local OS security) | Never (free tier) |
| Embeddings (vectors) | `~/.contextpilot/db/` (pgvector) | No (local OS security) | Never (free tier) |
| Session summaries | `~/.contextpilot/db/` + Redis cache | No (local OS security) | Never (free tier) |
| Gemini API key | VS Code SecretStorage | Yes (OS keychain) | Only to Gemini API |
| Sync blob (Pro) | Cloudflare R2 | AES-256-GCM always | Yes — but encrypted |
| Auth token (Pro) | VS Code SecretStorage | Yes (OS keychain) | Only to Supabase Auth |
| Billing info | Stripe (never touches your servers) | Stripe handles it | Stripe only |

### The boundary rule

> **If it's dev context data, it never leaves the machine unencrypted. Period.**
> The only exceptions are: the Gemini API receives text chunks for embedding (controlled by developer's own key), and Cloudflare R2 receives encrypted blobs for sync (Pro only, AES-256, key never transmitted).

---

## 6. MCP Compatibility — What Happens if It Breaks

MCP is the backbone of ContextPilot's "zero config" injection promise. But MCP is a relatively new standard (2024) and the API surface can change. You need fallbacks at every level.

### Fallback chain (in order)

```
Primary: MCP server via VS Code LM API
  ↓ (if MCP registration fails or tool unsupported)
Fallback 1: Write .cursor/rules/contextpilot.mdc (Cursor-specific)
  ↓ (if not a Cursor project)
Fallback 2: Write .continue/context/contextpilot.json (Continue.dev)
  ↓ (if neither present)
Fallback 3: Copy context summary to clipboard on demand ("Copy context" button in sidebar)
```

### Handling MCP API changes

- Pin the MCP SDK version in `package.json` — never use `latest`
- Watch the MCP spec repo for breaking changes (subscribe to releases)
- The `.cursor/rules` fallback is always maintained in parallel — it costs nothing and works even if MCP disappears entirely
- Every MCP tool call has a 2s timeout — if the local agent is not running, the AI tool degrades gracefully (no crash, no error spam)

### Testing compatibility across tools

Before any release, test MCP injection manually in: Cursor, Claude Code, VS Code Copilot Chat, Continue.dev. These four cover ~95% of your user base. Windsurf and Aider are nice-to-have.

---

## 7. Performance Contract — The Non-Negotiables

These are hard limits. If any of these are violated, developers uninstall. No exceptions.

| Constraint | Limit | How to enforce |
|-----------|-------|---------------|
| Extension RAM usage (idle) | < 5 MB | VS Code profiler in CI |
| Extension CPU usage (idle) | < 0.5% | VS Code profiler in CI |
| Event handler execution time | < 2ms | Synchronous benchmark test on each handler |
| MCP query response time | < 150ms | FastAPI endpoint benchmark |
| Redis hot-path response | < 20ms | Redis benchmark on target hardware |
| Local Postgres query (with index) | < 100ms | pgbench with 100k rows |
| Session reconstruction (cold) | < 5s | End-to-end timer test |
| Session reconstruction (cached) | < 50ms | Redis get benchmark |
| Agent startup time | < 3s | Timed from extension activation |
| Disk usage (index, 90 days) | < 500 MB | Simulated 90-day event load test |

### The golden rule for the extension

> **The VS Code extension is a thin event relay only.** It captures an event, scrubs secrets, serializes to JSON, writes to Redis stream — and exits the handler. Any logic heavier than that goes to the FastAPI worker. Always.

---

## 8. Secret Scrubbing — What Gets Captured and What Doesn't

This section is critical for trust. A single accidental capture of an API key or database password would destroy the product's reputation.

### Default scrubbing patterns (applied before any event is queued)

```python
SCRUB_PATTERNS = [
    (r'AKIA[0-9A-Z]{16}',               '[REDACTED_AWS_KEY]'),
    (r'sk-[a-zA-Z0-9]{32,}',            '[REDACTED_API_KEY]'),
    (r'eyJ[A-Za-z0-9+/=]{20,}',         '[REDACTED_JWT]'),
    (r'[a-zA-Z0-9+/]{40}',              '[REDACTED_TOKEN]'),  # generic base64 tokens
    (r'postgresql://[^\s]+',             '[REDACTED_CONN_STR]'),
    (r'mongodb://[^\s]+',               '[REDACTED_CONN_STR]'),
    (r'redis://[^\s]+',                 '[REDACTED_CONN_STR]'),
    (r'password\s*[=:]\s*\S+',          'password=[REDACTED]'),
    (r'secret\s*[=:]\s*\S+',            'secret=[REDACTED]'),
    (r'Authorization:\s*Bearer\s+\S+',  'Authorization: Bearer [REDACTED]'),
]
```

### What is never captured (hard blocks, not just scrubbed)

- File content of `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12` files — these file types are permanently blocklisted
- Terminal commands containing `export`, `set`, or assignment patterns with known secret variable names (`API_KEY`, `SECRET`, `TOKEN`, `PASSWORD`, `PRIVATE_KEY`)
- Any file in `.git/` directory
- Browser URLs containing `password=` or `token=` query parameters

### User controls

- Toggle to pause capture entirely (status bar click)
- Per-file blocklist (right-click any file → "Never capture this file")
- Per-directory blocklist (right-click any folder → "Never capture this folder")
- "Review captured data" panel — shows last 50 events before they were embedded, with any redactions highlighted

---

## 9. Free vs Pro Boundary — Where the Wall Is

The free tier must be genuinely useful — not a crippled demo. The Pro tier must add enough value to justify $11/mo. The wall between them must be felt naturally, not as an artificial block.

### The natural conversion moment

The free tier's 30-day history limit creates a natural, non-annoying conversion trigger:

```
Day 31 → Developer asks "where was I on that auth refactor 5 weeks ago?"
       → ContextPilot: "That context is outside your 30-day history.
         Upgrade to Pro to search your full history."
       → Developer has already experienced value. This is a real need. Converts.
```

This is better than capping features from day 1. Let the developer become dependent on the tool first.

### What free users get (must be genuinely useful)

- Full passive context capture
- Full MCP injection into all AI tools
- Session reconstruction (3x/day)
- 30-day searchable history
- Single machine only

### What Pro unlocks ($11/mo)

- Unlimited history (the primary unlock)
- Unlimited session reconstruction
- Multi-machine sync (E2E encrypted)
- Project Memory snapshots (named restore points)
- Priority support

### What Team unlocks ($29/user/mo)

- Everything in Pro
- Shared project index across team
- Admin dashboard
- SSO / SAML

### Hard rule: never cap the quality of free tier captures

Free users get the same quality of context capture, the same embedding model, the same MCP injection. The only limit is history depth and machine count. Capping capture quality creates resentment. Capping history depth creates natural upgrade motivation.

---

## 10. Embedding Consistency — The Silent Killer

This is the most technically dangerous scenario in the entire product and the easiest to miss until it causes mysterious retrieval failures.

### The problem

Every embedding in the vector store must come from the same model with the same dimensions. If a user:

- Switches from Gemini to Ollama mid-use
- Updates Ollama and the model produces different dimensions
- Changes their Gemini API key to a different project that has a different model version

...then new embeddings are incompatible with old ones. Cosine similarity searches return garbage. The developer sees irrelevant context. They think the product is broken.

### The solution: model fingerprinting

Every event in `context_events` stores a `model_fingerprint` — a hash of `{provider}:{model_name}:{dimensions}`:

```python
# Example fingerprints
"gemini:text-embedding-004:768"  → md5 → "a3f9c2..."
"ollama:nomic-embed-text:768"    → md5 → "b7e1d4..."
```

On every ingestion worker startup:

```python
stored_fingerprint = get_stored_fingerprint(project_id)
current_fingerprint = compute_fingerprint(current_model)

if stored_fingerprint != current_fingerprint:
    # Block capture, show warning in VS Code
    show_warning(
        "Your embedding model changed. ContextPilot needs to rebuild your index "
        "to maintain search quality. This takes ~2 minutes. Rebuild now?"
    )
    # On confirm: truncate context_events, drop + recreate IVFFlat index, re-embed from scratch
    # (Old events are gone — this is the correct tradeoff vs silent bad retrieval)
```

### The developer-facing message

Never say "model fingerprint mismatch." Say: *"Your AI backend changed — rebuilding context index for best results."* Present it as maintenance, not an error.

---

## 11. Distribution Strategy — How the First 500 Users Find You

Building the product is the easy part. Getting the first 500 users is the actual challenge. This section is as important as any technical decision.

### The three channels that will actually work

**Channel 1: VS Code Marketplace organic (biggest long-term driver)**

The Marketplace has millions of active developers searching for productivity tools every week. Your keyword targets: `context`, `AI memory`, `developer productivity`, `cursor context`, `AI workflow`. A strong README with a 30-second GIF demo of "where was I?" is worth 10 blog posts.

**Channel 2: Hacker News Show HN post (single biggest spike)**

A well-written Show HN post targeting the "AI context switching" pain point — with a link to a live demo or video — can generate 5,000–15,000 visitors in 48 hours. Time it for a Tuesday or Wednesday 9am ET. The title matters enormously: *"Show HN: ContextPilot – local AI memory layer that injects your dev context into Cursor/Claude Code automatically"*

**Channel 3: Targeted community posts (sustained drip)**

Post in communities where the pain is most acute:
- r/cursor (Cursor subreddit) — "tired of re-explaining your codebase every session?"
- r/ChatGPTCoding
- Continue.dev Discord
- Cursor Discord
- VS Code community Slack

Do not spam. Write a genuine post describing the problem, link the extension. One post per community.

### What NOT to do at launch

- Do not run paid ads (wrong stage — you need qualitative feedback, not volume)
- Do not cold DM people (damages trust, doesn't scale)
- Do not build a waitlist (adds friction before the product is proven)
- Do not launch on Product Hunt before you have 50 beta users with testimonials

### The validation milestone before full launch

**Ship the Week 1–2 MVP (core pipeline only) to 20 developers privately.** Ask them one question after 7 days: *"Did you notice the context injection making your AI tool more useful?"* If 12 of 20 say yes — you have product-market fit signal. Launch publicly. If fewer say yes — understand why before spending time on Pro features.

---

## Quick Reference — Key Decisions Summary

| Decision | Choice | Reason |
|----------|--------|--------|
| Local vector store | LanceDB (embedded) | Zero install, file-based, native vector search, used by Continue.dev + Cursor |
| Local capture buffer | `asyncio.Queue` (in-process) | Built into Python stdlib, zero install, decouples capture from ingestion |
| Local cache layer | `diskcache` (SQLite-backed files) | Zero install, persistent, ~1–5ms reads — acceptable for this use case |
| Team tier storage | PostgreSQL + pgvector via Docker Compose | One command setup, never manual install |
| Default embedding provider | Gemini `text-embedding-004` | Free tier, single key, best quality |
| Fallback embedding provider | Ollama `nomic-embed-text` | Offline mode, zero cost |
| Summarization model | Gemini Flash | Cheap, fast, same key as embeddings |
| Hosting at launch | None | Everything runs locally |
| First cloud service added | Cloudflare R2 (Pro sync) | Only when first Pro user signs up |
| Auth provider | Supabase | Zero ops, generous free tier |
| Billing | Stripe | Industry standard |
| Free tier limit | 30-day history | Creates natural conversion moment |
| MCP fallback | `.cursor/rules` file write | Always maintained in parallel |
| Embedding consistency | Model fingerprint check on startup | Prevents silent retrieval failures |
| Secret scrubbing | Regex patterns before queue write | Runs in < 0.5ms, purely local |
| First 500 users strategy | VS Code Marketplace + Show HN + community posts | Proven dev tool distribution path |

---

*— End of ContextPilot Pre-Build Scenarios v1.1 — Updated: Storage layer revised to LanceDB + asyncio.Queue + diskcache —*
