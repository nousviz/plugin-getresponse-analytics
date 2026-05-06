-- 001_getresponse_schema.sql
--
-- Schema for getresponse-analytics v0.1.0.
--
-- GetResponse calls subscriber lists "campaigns". A "newsletter" is one
-- sent broadcast email. We snapshot per-campaign subscriber counts each
-- sync into a history table so the Subscriber Growth line chart has a
-- time series to plot.
--
-- Daily aggregates (Open Rate Trend, Click Rate Trend, Emails Sent per
-- day) are computed in-query from getresponse_newsletters by grouping
-- on sent_at::date. No separate daily_stats table — keeps the sync
-- simple and the schema small.

-- ── Campaigns (subscriber lists) ────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS getresponse_campaigns (
    campaign_id        TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    subscribers_count  INTEGER NOT NULL DEFAULT 0,
    created_on         TIMESTAMPTZ,
    raw_data           JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_synced_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_getresponse_campaigns_subs
    ON getresponse_campaigns (subscribers_count DESC);


-- ── Newsletters (sent broadcasts) ───────────────────────────────────────────

CREATE TABLE IF NOT EXISTS getresponse_newsletters (
    message_id         TEXT PRIMARY KEY,
    campaign_id        TEXT REFERENCES getresponse_campaigns(campaign_id) ON DELETE SET NULL,
    subject            TEXT,
    name               TEXT,
    sent_at            TIMESTAMPTZ,
    status             TEXT,

    -- Statistics (filled from /newsletters/{id}/statistics).
    -- Counts can be NULL when statistics haven't been fetched yet.
    total_sent         INTEGER,
    total_delivered    INTEGER,
    unique_opens       INTEGER,
    total_opens        INTEGER,
    unique_clicks      INTEGER,
    total_clicks       INTEGER,
    total_bounced      INTEGER,
    unsubscribes       INTEGER,
    complaints         INTEGER,

    raw_data           JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_synced_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_getresponse_newsletters_sent_at
    ON getresponse_newsletters (sent_at DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS idx_getresponse_newsletters_campaign
    ON getresponse_newsletters (campaign_id, sent_at DESC NULLS LAST);


-- ── Subscriber-count history ────────────────────────────────────────────────
-- Snapshot per campaign per sync run, so we can plot Subscriber Growth
-- as a time series. One row per (campaign_id, sync_date).

CREATE TABLE IF NOT EXISTS getresponse_subscribers_history (
    snapshot_date  DATE NOT NULL,
    campaign_id    TEXT NOT NULL,
    total_count    INTEGER NOT NULL,
    PRIMARY KEY (snapshot_date, campaign_id)
);

CREATE INDEX IF NOT EXISTS idx_getresponse_subs_history_campaign
    ON getresponse_subscribers_history (campaign_id, snapshot_date DESC);


-- ── Sync state (kv) ─────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS getresponse_sync_state (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
