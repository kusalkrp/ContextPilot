-- Week 6: Project Memory Snapshots (Pro feature)
-- Named checkpoints that capture the current state of the context index.

CREATE TABLE IF NOT EXISTS snapshots (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id     TEXT,                         -- NULL for local (free tier) snapshots
    name        VARCHAR(255) NOT NULL,        -- user-defined label e.g. "finished auth module"
    description TEXT,                         -- optional longer note
    summary     TEXT,                         -- LLM-generated summary at snapshot time
    event_count INT NOT NULL DEFAULT 0,
    key_files   JSONB DEFAULT '[]',           -- top files at time of snapshot
    git_branch  VARCHAR(255),
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_snapshots_project_id ON snapshots(project_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_created_at ON snapshots(created_at DESC);
