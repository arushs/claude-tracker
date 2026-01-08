-- Claude Code Distributed Orchestrator Database Schema
-- File: .claude/schema.sql

-- Sessions: tracks active Claude Code instances
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,                    -- from hook input session_id
    terminal_target TEXT,                   -- tmux target (pane identifier)
    status TEXT DEFAULT 'active'            -- active | dead
        CHECK (status IN ('active', 'dead')),
    cwd TEXT,                               -- working directory
    current_item_id TEXT,                   -- what it's working on
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    last_seen_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (current_item_id) REFERENCES items(id)
);

-- Items: units of work (research, plan, execute)
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,                    -- e.g., "research-001"
    type TEXT NOT NULL                      -- research | plan | execute
        CHECK (type IN ('research', 'plan', 'execute')),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'claimed', 'in_progress', 'blocked', 'completed', 'failed')),

    parent_id TEXT,                         -- what spawned this item

    claimed_by TEXT,                        -- session ID
    claimed_at DATETIME,

    title TEXT NOT NULL,
    description TEXT,
    input_path TEXT,                        -- .claude/items/{id}-input.md
    output_path TEXT,                       -- .claude/items/{id}-output.md

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    completed_at DATETIME,

    FOREIGN KEY (parent_id) REFERENCES items(id),
    FOREIGN KEY (claimed_by) REFERENCES sessions(id)
);

-- Interventions: when agents need human input
CREATE TABLE IF NOT EXISTS interventions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    item_id TEXT,                           -- optional: which item this relates to

    notification_type TEXT,                 -- permission_prompt | idle_prompt
    message TEXT NOT NULL,                  -- what Claude is asking

    response TEXT,                          -- your answer
    response_path TEXT,                     -- .claude/interventions/{id}-response.md
    resolved_at DATETIME,

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (session_id) REFERENCES sessions(id),
    FOREIGN KEY (item_id) REFERENCES items(id)
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_items_status ON items(status);
CREATE INDEX IF NOT EXISTS idx_items_claimed_by ON items(claimed_by);
CREATE INDEX IF NOT EXISTS idx_items_type ON items(type);
CREATE INDEX IF NOT EXISTS idx_interventions_resolved ON interventions(resolved_at);
CREATE INDEX IF NOT EXISTS idx_interventions_session ON interventions(session_id);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions(status);
