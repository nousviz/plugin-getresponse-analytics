# PLAN.md

The SOP for this plugin. Every change goes through these gates **before** code is written:

1. **Ticket** — what's broken / what's missing, with specific evidence
2. **Plan** — 3-5 lines of how
3. **Test plan** — what success looks like
4. **CHANGELOG stub** — draft the user-facing entry

Reference: see `docs/08-sop-and-discipline.md` in the parent `nousviz-plugin-authoring` guide.

---

## Implementation phases

### v0.1.0 — Initial release: sync + functional dashboards (stock panels)

**Ticket.** Operator wants newsletter analytics from GetResponse inside NousViz, in the same shape as a previous newsletter plugin's dashboard (KPI strip → trend charts → daily volume / subscriber growth / unsub-bounce / engagement breakdown → recent newsletters table). v0.1.0 ships a working data layer: schema, sync, routes, and two dashboards rendered with stock NousViz declarative panels (`stat`, `bar_chart`, `line_chart`, `table`). The avizo-jira-style custom widget polish (TrendCards strip with sparklines, recharts trend charts, click-row drawer) is held for v0.2.0 — get the data shape right first, then layer design on top.

**Plan.**
1. **Schema** (`storage/migrations/001_getresponse_schema.sql`):
   - `getresponse_campaigns` (PK `campaign_id`) — subscriber lists, with current `subscribers_count`.
   - `getresponse_newsletters` (PK `message_id`, FK `campaign_id`) — every sent broadcast with metadata + 9 stat columns (`total_sent`, `total_delivered`, `unique_opens`, `total_opens`, `unique_clicks`, `total_clicks`, `total_bounced`, `unsubscribes`, `complaints`).
   - `getresponse_subscribers_history` (PK `(snapshot_date, campaign_id)`) — per-day per-campaign subscriber-count snapshot for the Subscriber Growth chart.
   - `getresponse_sync_state` (kv) — checkpoint blob.
2. **API client** (`src/getresponse_analytics_client.py`) — `requests`-based wrapper. Auth header `X-Auth-Token: api-key <KEY>`. Pagination via `?page=N&perPage=100` + `TotalPages` response header. 429 retry-after handling. Slug-prefixed filename for G-1 isolation.
3. **Sync script** (`src/getresponse_analytics_sync.py`, subclass of `BaseSyncScript`): probe `/accounts` → list campaigns + per-campaign subscriber count + history snapshot → iterate newsletters paginated → fetch per-newsletter `/statistics` → folded UPDATE. Heartbeat every 25 newsletters. Cancel-aware between phases.
4. **Routes** (`api/routes.py`): `GET /health-check` (no auth), `POST /test-connection` (analyst, hits `/accounts`), `POST /sync-now` (analyst, enqueues `job_runs`), `GET /newsletter/{message_id}` (analyst, drill-down detail with computed open/click/bounce/unsub rates — drives v0.2.0 drawer).
5. **Dashboards**: `dashboards/overview.yaml` (5 stat KPIs + 6 chart panels + last-10 table) and `dashboards/newsletters.yaml` (4 stat KPIs + per-campaign sends bar + full-history table).
6. **Manifest**: `connections.fields[].api_key` with `type: password` (secret-routes correctly per Rule 1). Sync schedule `0 3,15 * * *`. `frontend:` block omitted in v0.1.0 (no widgets yet — added in v0.2.0).
7. **Hooks** (`hooks/lifecycle.py`): scaffolded `on_credentials_saved` + `on_first_run_success` toasts (kept from skeleton).

**Test plan.**

- [ ] `git ls-remote --tags origin` shows `v0.1.0`
- [ ] `plugin.yaml` `version:` matches the tag
- [ ] `scripts/smoke-test.sh` passes
- [ ] `scripts/preflight.sh` passes
- [ ] Install on nousviz.online completes without 500 errors
- [ ] Settings tab shows the API key field (masked input)
- [ ] **Test connection** with a real GetResponse API key → toast "Connection OK — authenticated as <email>"
- [ ] **Test connection** with a wrong key → toast "API key rejected (401)…"
- [ ] **Run sync** → completes within 5-10 minutes (depending on history depth)
- [ ] After first sync: `/api/plugins/getresponse-analytics/health-check` returns `"version":"0.1.0"`, `campaigns_count > 0`, `newsletters_count > 0`
- [ ] Overview tab: 5 KPI stat tiles populated; 6 charts render real data; "Recent newsletters" table shows last 10 sends with the operator's actual subjects
- [ ] Newsletters tab: full table renders all sends sortable
- [ ] No console errors in browser dev tools

**CHANGELOG stub.** See `CHANGELOG.md` "[0.1.0]".

---

### v0.2.0 — Newsletters page redesign (TrendCards + NewslettersTable + drop bar chart)

**Ticket.** Three issues with v0.1.0's Newsletters page surfaced after first install:

1. **"Sends per campaign (last 12 months)" bar chart is useless**: the operator only has one active campaign ("StatsDrone Newsletter"), so the chart renders as one giant blue rectangle filling the panel. Same problem will hit any user with a single-campaign account. The chart will eventually be useful when there are multiple campaigns to compare, but as-is it's noise.
2. **Open rate / click rate are buried as raw percentages** in the All Newsletters table — no visual signal of "is this a good open rate or a bad one." Operator wants the open rate as an inline progress bar so they can scan the column and spot under/over-performers.
3. **No headline summary on the Newsletters page itself** — operators land on the page and see only a 4-tile stat strip (Newsletters tracked / Oldest / Latest / Avg send size) with no engagement or trend signal. Operator referenced the avizo-jira VOLUME / FLOW card layout (8 cards in 3 sections, each with sparkline + delta) as the model.

**Plan.**
1. **Drop** the per-campaign `bar_chart` panel from `dashboards/newsletters.yaml`. Bring it back when the operator has multiple campaigns; pointless noise as a single-bar render.
2. **Port `TrendCards.tsx`** from `plugin-linkedin-employees` (v0.5.1) — same widget, no source changes needed. Drop into `widget/TrendCards.tsx`. Set up `widget/` scaffold (`package.json`, `build.sh`, `tsconfig.json`, `nousviz_widget_types.d.ts`).
3. **Add 8 TrendCards** at the top of the Newsletters dashboard, in 3 sections (matching the avizo-jira VOLUME / FLOW pattern). Each card backed by a `(month, total)` time-series query → headline = latest month, sparkline = full history, delta = vs prior month:
   - VOLUME: Newsletters per month · Emails sent per month · Sent this week
   - ENGAGEMENT: Avg open rate · Avg click rate · Avg CTOR (clicks/opens)
   - LOSSES: Bounce rate · Unsubscribe rate
4. **Build `NewslettersTable.tsx`** — custom widget that replaces the stock `type: table` panel. Renders a sortable HTML table; columns where `display: progress_bar` is set in the dashboard YAML render the value as both a numeric label AND an inline progress bar (`<div>` with width = `value / max * 100%`). Open rate + CTOR get progress bars; everything else stays plain text/number. Sortable column headers; click a header to sort asc/desc. Click-to-drill drawer is held for v0.3.0 — for v0.2.0 row click is a no-op.
5. **Rewrite `dashboards/newsletters.yaml`**: drop the bar chart, replace the 4 stat tiles with 8 TrendCards in 2 rows of 4 (or 3 sections of 3+3+2), and swap the table panel from `type: table` to `type: custom, component: NewslettersTable` with progress-bar columns flagged in the column config.
6. **Manifest**: bump 0.1.0 → 0.2.0; add `frontend.components` for TrendCards + NewslettersTable; `trusted: false`, `needs_consent: true` (avoids the v0.4.2-era ResponseValidationError gotcha that hit linkedin-employees).
7. **Build**: standard widget pipeline. Skip `recharts` / `lucide-react` for v0.2.0 — TrendCards already proven without them, and NewslettersTable can render bars as inline `<div>`s.

**Test plan.**
- [ ] `git ls-remote --tags origin` shows `v0.2.0`
- [ ] `plugin.yaml` `version:` matches the tag
- [ ] `widget/dist/TrendCards.js` and `widget/dist/NewslettersTable.js` are committed
- [ ] `npm run typecheck` passes; `./build.sh` builds both bundles
- [ ] Hygiene checks: 0 ReactCurrentDispatcher, ≥2 widget-runtime imports per file, 0 bare `from "react"`
- [ ] `scripts/smoke-test.sh` passes
- [ ] `scripts/preflight.sh` passes
- [ ] After Update + Trust + hard-refresh on nousviz.online: Newsletters tab shows 8 cards at the top (no longer 4 plain stat tiles).
- [ ] Each card has: label, latest-month value, MoM delta + arrow, auto-zoomed sparkline.
- [ ] Bar chart "Sends per campaign" is gone.
- [ ] All Newsletters table renders below the cards with all the same columns plus a new CTOR column. Open rate and CTOR cells each show a numeric label PLUS a small horizontal progress bar.
- [ ] Clicking a column header sorts the table by that column ascending; clicking again sorts descending.
- [ ] `/api/plugins/getresponse-analytics/health-check` returns `"version": "0.2.0"`.
- [ ] No browser console errors.

**CHANGELOG stub.** See `CHANGELOG.md` "[0.2.0]".

---

### v0.3.0 — Consolidate into one Overview dashboard

**Ticket.** v0.2.0 redesigned the Newsletters page (8 TrendCards + NewslettersTable) and the Overview dashboard kept its stock declarative panels. Operator wants ONE consolidated dashboard with everything on it instead of two separate tabs:

- The Newsletters tab's redesigned headline (8 TrendCards + table) is the right "Overview" content.
- The current Overview dashboard's content (stat strip + 6 charts + recent table) should append below it.
- Show only the **first 25 newsletters** in the table — full archive is deferred.
- Drop the separate Newsletters tab entirely.

**Plan.**
1. Drop `dashboards/newsletters.yaml`.
2. Remove Newsletters from manifest `navigation:` + `dashboards:` lists.
3. Rewrite `dashboards/overview.yaml`:
   - `panels: []` — drop the 5 old stat tiles. The 8 TrendCards strip now carries the headline KPIs (and adds Total subscribers + sparklines + deltas).
   - **Row 1-2 (8 TrendCards)**: Total subscribers · Newsletters per month · Emails sent per month · Sent this week · Avg open rate · Avg click rate · Avg CTOR · Bounce rate. Replaces v0.2.0's "Avg send size" card with a Total subscribers card pulled from `getresponse_subscribers_history` daily snapshots.
   - **Row 3 (NewslettersTable, width 4)**: same widget shipped in v0.2.0; SQL gets `LIMIT 25` to cap to first 25 newsletters by sent date desc.
   - **Rows 4-6 (6 charts, 2 per row)**: Open rate trend · Click rate trend · Emails sent (daily) · Subscriber growth · Unsubscribes & bounces · Engagement breakdown. All preserved verbatim from v0.1.0 Overview.
   - Drop "Recent newsletters (last 10)" table — superseded by the NewslettersTable above.
4. Bump version 0.2.0 → 0.3.0 in `plugin.yaml` + `api/routes.py`.

**Test plan.**
- [ ] `git ls-remote --tags origin` shows `v0.3.0`
- [ ] `plugin.yaml` `version:` matches the tag
- [ ] `scripts/smoke-test.sh` passes
- [ ] `scripts/preflight.sh` passes (no widget rebuild needed — widgets unchanged from v0.2.0)
- [ ] After Update on nousviz.online: sidebar shows only **Overview** + **Settings** under getresponse-analytics (no separate Newsletters entry).
- [ ] Overview page renders, top to bottom:
  1. 8 TrendCards in 2 rows of 4 (Total subscribers · Newsletters per month · Emails sent per month · Sent this week · Avg open rate · Avg click rate · Avg CTOR · Bounce rate)
  2. NewslettersTable showing up to 25 newsletters, sortable, with progress bars on Open rate + CTOR columns
  3. Open rate trend + Click rate trend (line charts, side by side)
  4. Emails sent (daily) + Subscriber growth (bar / line, side by side)
  5. Unsubscribes & bounces + Engagement breakdown (line / bar, side by side)
- [ ] No "Recent newsletters (last 10)" table at the bottom (it's gone — table above covers it).
- [ ] No old 5-tile stat strip at the very top.
- [ ] `/api/plugins/getresponse-analytics/health-check` returns `"version": "0.3.0"`.
- [ ] Hitting `/plugin/getresponse-analytics/newsletters` (the now-removed dashboard URL) does not 500 — should redirect or 404 cleanly.

**CHANGELOG stub.** See `CHANGELOG.md` "[0.3.0]".

---

### v0.4.0+ — Future polish (not yet ticketed)

- Bring back a separate **Archive** tab with the full sortable / paginated newsletter history (NewslettersTable without the LIMIT 25). Useful once there are hundreds of sends.
- Port `_trend_chart.tsx` (recharts) for Open Rate Trend + Click Rate Trend — bars colored vs trailing-4-bucket average so trends pop.
- Replace the Engagement Breakdown bar chart with a recharts `PieChart` (donut).
- Port `_ticket_drawer.tsx` → `_newsletter_drawer.tsx`. Click a newsletter row anywhere → side-panel slides in with full per-newsletter detail (uses the existing `GET /newsletter/{message_id}` route).
- Filter pills at the top: "All Campaigns" + one pill per campaign. Click filters every chart + table on the page.
- Click-by-link breakdown if GetResponse exposes it.

These add `recharts` + `lucide-react` to widget deps.

---

<!--
Template for subsequent versions — copy-paste and fill in:

### vX.Y.Z — <one-line summary>

**Ticket.** What's broken / what's missing.

**Plan.**
1. First step.
2. Second step.

**Test plan.**

- [ ] `git ls-remote --tags origin` shows the new tag
- [ ] `plugin.yaml` `version:` matches the tag
- [ ] `scripts/smoke-test.sh` passes
- [ ] `scripts/preflight.sh` passes
- [ ] Operator-visible check 1
- [ ] No regression on X
- [ ] No browser console errors

**CHANGELOG stub.**
\```
### Fixed/Added/Changed — vX.Y.Z: <summary>
- Bullet 1
\```
-->
