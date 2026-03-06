-- Week 5: User tier tracking for retention policy enforcement

CREATE TABLE IF NOT EXISTS user_tiers (
    user_id     TEXT PRIMARY KEY,  -- Supabase auth user UUID
    email       TEXT NOT NULL,
    tier        VARCHAR(20) NOT NULL DEFAULT 'free',  -- 'free' | 'pro' | 'team'
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

-- Map user ownership of projects (for per-user retention)
CREATE TABLE IF NOT EXISTS user_projects (
    user_id     TEXT NOT NULL REFERENCES user_tiers(user_id) ON DELETE CASCADE,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, project_id)
);

-- View for retention policy: project_id → tier
CREATE OR REPLACE VIEW user_project_tiers AS
    SELECT up.project_id, ut.tier
    FROM user_projects up
    JOIN user_tiers ut ON ut.user_id = up.user_id;
