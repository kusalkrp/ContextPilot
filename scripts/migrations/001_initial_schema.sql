-- ContextPilot Initial Schema
-- Run with: psql -d contextpilot -f scripts/migrations/001_initial_schema.sql

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS vector;

-- ── Projects ────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,  -- sha256 hash of root path (first 16 chars)
    name        VARCHAR(255),
    root_path   TEXT NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- ── Work Sessions ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS work_sessions (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    git_branch  VARCHAR(255),
    started_at  TIMESTAMPTZ NOT NULL,
    ended_at    TIMESTAMPTZ,
    summary     TEXT,           -- LLM-generated, populated lazily on demand
    event_count INT DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_work_sessions_project_id ON work_sessions(project_id);
CREATE INDEX IF NOT EXISTS idx_work_sessions_started_at ON work_sessions(started_at DESC);

-- ── Context Events ─────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS context_events (
    id                UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id        UUID NOT NULL REFERENCES work_sessions(id) ON DELETE CASCADE,
    project_id        TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    event_type        VARCHAR(50) NOT NULL,   -- file_open | file_edit | terminal_command | etc.
    source            VARCHAR(20) NOT NULL,   -- vscode | browser
    filepath          TEXT,
    git_branch        VARCHAR(255),
    content           TEXT NOT NULL,
    embedding         vector(768),
    model_fingerprint VARCHAR(64),            -- hash of embedding model + version
    created_at        TIMESTAMPTZ DEFAULT NOW(),
    deleted_at        TIMESTAMPTZ             -- soft delete for retention policy
);

-- Vector index for semantic search (IVFFlat cosine distance)
-- Build after inserting at least 1000 rows for best performance
CREATE INDEX IF NOT EXISTS idx_embedding_cosine
    ON context_events
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

CREATE INDEX IF NOT EXISTS idx_context_events_created_at
    ON context_events (created_at DESC)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_context_events_filepath
    ON context_events (filepath)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_context_events_session_id
    ON context_events (session_id)
    WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_context_events_project_id
    ON context_events (project_id)
    WHERE deleted_at IS NULL;

-- ── Retention Policy (pg_cron job stub) ───────────────────────────────────

-- Soft-delete events older than N days for free tier users:
-- UPDATE context_events SET deleted_at = NOW()
-- WHERE deleted_at IS NULL AND created_at < NOW() - INTERVAL '30 days';

-- Physical purge (run weekly):
-- DELETE FROM context_events WHERE deleted_at < NOW() - INTERVAL '7 days';
