-- 001_getr_items.sql
--
-- Demo table populated by the sync. Replace with whatever your plugin
-- actually stores. The `ex_` prefix matches `databases.postgres.table_prefix`
-- in plugin.yaml.
--
-- Migration files run in lexicographic order at install time. Number them
-- 001_, 002_, … to keep ordering predictable. Each migration runs once per
-- install. Don't edit a migration that's already shipped — write a new one.

CREATE TABLE IF NOT EXISTS getr_items (
    id              BIGSERIAL PRIMARY KEY,
    external_id     TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    category        TEXT,
    score           NUMERIC(5, 2),
    is_active       BOOLEAN DEFAULT true,
    raw_data        JSONB DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    synced_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_getr_items_category ON getr_items (category);
CREATE INDEX IF NOT EXISTS idx_getr_items_is_active ON getr_items (is_active);

-- Sync state table — used by the sync to track checkpoints, last successful
-- run, etc. Two columns: a key + a JSON blob. Schema-less by design.

CREATE TABLE IF NOT EXISTS getr_sync_state (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
