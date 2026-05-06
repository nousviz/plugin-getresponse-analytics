# Changelog

All notable changes to this plugin are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

(Draft your CHANGELOG entry here BEFORE writing code. See `PLAN.md` for the SOP.)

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
