# Changelog

All notable changes to this plugin are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

(Draft your CHANGELOG entry here BEFORE writing code. See `PLAN.md` for the SOP.)

---

## [0.3.5] — Stop failed syncs zeroing subscriber counts; public-repo hygiene

### Fixed

- **A failed list-size fetch no longer overwrites real subscriber counts with 0.** When `GET /campaigns/statistics/list-size` errored for a campaign, the sync still upserted the campaign row with `subscribers_count = 0`, wiping the last good value until the next clean run. The upsert now keeps the existing count when the fetch fails (an empty-but-successful response still honestly writes 0).
- `on_credentials_saved` hook now actually probes GetResponse with the saved key instead of being a scaffold stub — the save toast tells you immediately whether the key works (with a specific message on 401).
- Unauthenticated `/health-check` no longer leaks raw exception text; details go to system logs.
- Removed "Newsletters tab" from the setup copy — the newsletter table lives on the Overview tab since the v0.3.0 consolidation.

### Changed

- Version is read from `plugin.yaml` at runtime (client User-Agent, health-check response) instead of being hardcoded in two places.
- 429 rate-limit handling retries up to 3 times honoring `Retry-After`, with 5s/10s/15s backoff when the header is absent, instead of a single blind retry.
- `repository` in the manifest points at the public HTTPS URL (`https://github.com/nousviz/plugin-getresponse-analytics`).
- Real `README.md` (the scaffold placeholder shipped in every release until now) and an MIT `LICENSE` file matching the manifest's declared license.

### Operator notes

- Update, then run sync once. No schema changes.

---

## [0.3.4] — Correct list-size endpoint shape per OpenAPI spec

### Fixed

- **`Total subscribers` finally reads non-zero.** v0.3.3 attempted to fix the issue but used the wrong endpoint path and the wrong response field, so the bug stayed broken in a new way. After reading the authoritative OpenAPI spec at https://apireference.getresponse.com/open-api.json:
  - **Path** is `/v3/campaigns/statistics/list-size` (collection endpoint; campaignId in query) — NOT `/campaigns/{id}/statistics/list-size` (which doesn't exist; that's what v0.3.3 called).
  - **Required query params**: `query[campaignId]={id}` + `query[groupBy]={total|day|month|hour}`. v0.3.3 used the wrong query-param names (`fromDate` / `toDate` plain, not the `query[createdOn][from/to]` bracket form).
  - **Date field** in response rows is `createdOn` — NOT `date` (which v0.3.3 read).

### Changed

- `campaign_subscriber_count()` calls with `groupBy=total` (returns one row with the cumulative total).
- `campaign_list_size_history()` calls with `groupBy=day` + `query[createdOn][from/to]` for a daily time series.
- Sync reads `createdOn` (with `date` fallback for forward-compat).

### Operator notes

- After Update to v0.3.4, run sync once. First clean run will overwrite the bogus 0-rows from prior versions with real subscriber counts + a 90-day history per campaign.

---

## [0.3.3] — Fix Total subscribers always reading 0; backfill 90-day subscriber history

### Fixed

- **`Total subscribers` KPI no longer reads 0** for every campaign. The v0.1.0/v0.3.x sync called `GET /campaigns/{id}/contacts/count` to fetch each campaign's subscriber count — but that endpoint **doesn't exist in GetResponse v3 API**. The 404 was swallowed by a defensive `return 0` fallback, so every campaign appeared empty regardless of how many real subscribers it had. The Overview's Total Subscribers TrendCard summed 0 + 0 + ... = 0.

### Changed

- `campaign_subscriber_count()` now calls the canonical `GET /campaigns/{id}/statistics/list-size` endpoint, which actually exists and returns daily subscriber counts.
- New `campaign_list_size_history(campaign_id, days=90)` helper returns a 90-day time series of `{date, totalSubscribers, addedSubscribers, removedSubscribers}` records.

### Added

- **Sync now backfills `getresponse_subscribers_history` with 90 days of real time-series data per campaign** instead of just snapshotting today's count. After the next sync runs, the Overview's "Subscriber growth" line chart and the "Total subscribers" TrendCard sparkline will both show actual historical data dating back ~90 days. Future syncs continue to fill in new days incrementally.

### Operator notes

- After upgrading to v0.3.3, click **Run sync** once to backfill the 90-day history. Without this, the existing `getresponse_subscribers_history` table only has snapshots from prior failed runs (all with `total_count=0`) — and the new sync will overwrite them with correct values.
- If you've been on v0.1.0–v0.3.2 for a while, the `getresponse_campaigns.subscribers_count` column has been incorrectly storing 0 for the same reason. The first v0.3.3 sync overwrites those too.

---

## [0.3.2] — Fix down migration filename

### Fixed

- **Renamed `storage/migrations/down.sql` → `storage/migrations/001_getresponse_schema_down.sql`** to match NousViz core's load-bearing naming convention (`docs/02-plugin-contract.md:241-249`): every up file pairs with a same-prefix `_down.sql` file. A bare `down.sql` at the root is treated by core's runner as a forward migration that lex-sorts AFTER the up file, dropping its own tables on every install.
- This plugin had been working — but only because operators hadn't yet done a fresh install or "Update with Remove data" since v0.3.1 shipped. The rename prevents a future install from triggering the bug.

---

## [0.3.1] — Add `down.sql` migration (defensive)

### Added

- `storage/migrations/down.sql` — drops `getresponse_newsletters` (FK → campaigns) → `getresponse_subscribers_history` → `getresponse_campaigns` → `getresponse_sync_state`. Required by NousViz core's migration runner per Joe's 2026-05-08 fix; absence of this file caused install-time migration skips on `statsdrone-analytics` and `beehiiv-analytics`. Adding here defensively so this plugin can't hit the same trap on a future Update.

---

## [0.3.0] — One consolidated Overview dashboard

### Changed

- **Single Overview dashboard** replaces the v0.2.0 Overview + Newsletters two-tab split. Sidebar now shows only Overview + Settings. The Newsletters tab is gone.
- **Overview top-to-bottom layout**:
  1. **8 TrendCards** (2 rows of 4): Total subscribers · Newsletters per month · Emails sent per month · Sent this week · Avg open rate · Avg click rate · Avg CTOR · Bounce rate. Each card has a sparkline + MoM delta.
  2. **NewslettersTable** showing the **first 25 newsletters** (sortable, with inline progress bars on the Open rate + CTOR columns).
  3. **6 charts** (3 rows of 2): Open rate trend · Click rate trend · Emails sent (daily) · Subscriber growth · Unsubscribes & bounces · Engagement breakdown.

### Added

- **"Total subscribers" TrendCard** — aggregate subscriber count across all GetResponse campaigns, sourced from the daily snapshots in `getresponse_subscribers_history`. Replaces the "Avg send size" card from v0.2.0.

### Removed

- **Newsletters dashboard** (`dashboards/newsletters.yaml`) — content folded into Overview.
- **5 old stat tiles** at the top of Overview (Total subscribers / Emails sent 30d / Avg open rate / Avg click rate / Bounce rate) — TrendCards strip carries the same numbers with sparklines + deltas.
- **"Recent newsletters (last 10)" table** at the bottom of Overview — superseded by the NewslettersTable above.

### Why

Operator feedback (after v0.2.0): "we just need one big overview for now." Two tabs split the headline KPIs from the trend charts; consolidating gives the full read in one scroll.

### Notes

- Full sortable archive of every newsletter (without `LIMIT 25`) is queued for v0.4.0 as a separate "Archive" tab when there are hundreds of sends to browse.
- Per-newsletter drill-down drawer, recharts trend charts, donut, and campaign filter pills are still queued for v0.4.0+.

---

## [0.2.0] — Newsletters page redesign (cards + progress bars)

### Added

- **8 TrendCards on the Newsletters page**, in 2 rows of 4, replacing the 4 plain stat tiles. Each card has a big tabular number, MoM delta with arrow, and an auto-zoomed sparkline of the underlying time series:
  - VOLUME: Newsletters per month · Emails sent per month · Sent this week
  - ENGAGEMENT: Avg open rate · Avg click rate · Avg CTOR (click-to-open rate)
  - LOSSES: Bounce rate · Unsubscribe rate
- **`NewslettersTable` custom widget** — replaces the stock declarative table on the Newsletters page. Open rate and CTOR (click-to-open rate) cells now render with an inline horizontal progress bar alongside the numeric value, so the operator can scan the column and spot under/over-performers at a glance. Columns are sortable — click a header to toggle asc/desc.
- **CTOR column** (click-to-open rate, `unique_clicks / unique_opens * 100`) — better signal of message engagement than raw click rate, which is dragged down by deliverability factors. Click rate column is kept for completeness.

### Changed

- "Sends per campaign (last 12 months)" bar chart **removed**. With a single-campaign account it rendered as one giant blue rectangle, providing no signal. It will return in a later version when the chart has multiple campaigns to compare.
- Newsletters dashboard panel order: TrendCards strip → All newsletters table.

### Notes

- v0.2.0 only updates the Newsletters page. The Overview dashboard is unchanged — it gets the same treatment in v0.3.0 along with the recharts trend charts, donut, drawer drill-down, and filter pills.
- Widget bundles (`TrendCards.js`, `NewslettersTable.js`) ship without `recharts` or `lucide-react` — inline SVG sparklines + `<div>` progress bars only. Keeps the bundle small.

---

## [0.1.0] — Initial release: GetResponse newsletter analytics

### Added

- **GetResponse v3 REST API integration**. Single API key (header `X-Auth-Token: api-key <KEY>`); paste it on the Settings tab. **Test connection** action probes `/accounts` and reports back the authenticated email/login.
- **Schema** — four tables under the `getresponse_` prefix:
  - `getresponse_campaigns` — subscriber lists with current `subscribers_count`.
  - `getresponse_newsletters` — every sent broadcast with metadata + 9 stat columns (sent / delivered / unique opens / total opens / unique clicks / total clicks / bounced / unsubscribes / complaints).
  - `getresponse_subscribers_history` — daily per-campaign subscriber-count snapshot. Drives the Subscriber Growth line chart.
  - `getresponse_sync_state` — kv blob for sync checkpoint metadata.
- **Sync script** — pulls all campaigns, snapshots subscriber counts, iterates every newsletter (paginated, sorted by `sendOn` desc), folds in per-newsletter `/statistics`. Heartbeats every 25 newsletters; cancellable between phases. Slug-prefixed filename for Python module-name isolation.
- **Schedule** — twice a day (3 AM + 3 PM UTC). Manual **Run sync** button on the Settings tab for on-demand refresh.
- **Overview dashboard** — 5 headline KPIs (Total Subscribers / Emails Sent (30d) / Avg Open Rate (30d) / Avg Click Rate (30d) / Bounce Rate (30d)) plus 6 chart panels (Open Rate Trend, Click Rate Trend, Emails Sent Daily, Subscriber Growth, Unsubscribes & Bounces, Engagement Breakdown) and a "Recent newsletters (last 10)" table.
- **Newsletters dashboard** — full sortable table of every send ever pulled, plus 4 stat tiles (newsletters tracked, oldest send, latest send, avg send size) and a per-campaign send-count bar chart.
- **Routes** — `GET /health-check` (diagnostic), `POST /test-connection` (analyst), `POST /sync-now` (analyst), `GET /newsletter/{message_id}` (analyst — drill-down detail with computed open/click/bounce/unsubscribe rates; drives v0.2.0 drawer).

### Operator workflow on first install

1. Install via "Install from Git" with this repo's SSH URL.
2. Settings tab → paste a GetResponse API key (get one at [Integrations → API](https://app.getresponse.com/api)).
3. Click **Test connection** — toast confirms the authenticated account.
4. Click **Run sync** — initial sync may take a few minutes if you have hundreds of newsletters.
5. Open **Overview** to see KPIs + trends; **Newsletters** for the full history.

### Notes

- All data routes auth-gated with `Depends(_require_analyst)` per the security rule (G-11). The middleware is belt; this is braces.
- v0.1.0 ships only stock NousViz declarative panels. The richer avizo-jira-style design layer (TrendCards strip, recharts trends, click-row drawer, donut, filter pills) is the v0.2.0 ticket — see `PLAN.md`.
