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

### v0.2.0 — avizo-jira-style design layer (planned, not yet ticketed)

Possible follow-ups once v0.1.0 lands and the data shape is validated:

- Port `_metric_card.tsx` from `plugin-avizo-jira` → use for the 5 KPI strip (sparklines + deltas + arrow + auto-zoomed area chart, color-coded by direction).
- Port `_trend_chart.tsx` (recharts BarChart with bars colored vs trailing-4-bucket average) → use for Open Rate Trend + Click Rate Trend so values pop instead of wiggling along a flat line.
- Replace the engagement bar chart with a recharts `PieChart` (donut) for Unique Opens / Unique Clicks / Bounces / Unsubscribes.
- Port `_ticket_drawer.tsx` → `_newsletter_drawer.tsx`. Click a row in the Recent / All Newsletters tables → side-panel slides in with full per-newsletter detail (rates, raw_data preview, link breakdown if GR exposes it).
- Filter pills at top of Overview: "All Campaigns" + one pill per campaign. Click filters every chart + table on the page (GetResponseOverview becomes a single orchestrator widget owning filter state).
- Settings dashboard styled like the screenshots (currently Settings tab is auto-generated from manifest).

This layer adds `recharts` + `lucide-react` to widget deps (mirrors avizo-jira's package.json).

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
