# GetResponse Analytics — NousViz plugin

Newsletter analytics from [GetResponse](https://www.getresponse.com) inside
[NousViz](https://nousviz.com): subscriber counts and 90-day growth history
per list, plus per-newsletter sends, opens, clicks, bounces, unsubscribes
and complaints — synced twice daily into your own Postgres.

Plugin page: https://nousviz.com/plugins/getresponse-analytics/

![GetResponse Analytics Overview tab in NousViz — KPI trend cards and recent-newsletters table](docs/overview-screenshot.jpg)

## What this plugin does

If you run newsletters through GetResponse, your campaign stats live in
GetResponse's own UI, cut off from the rest of your data. This plugin pulls
them into NousViz so newsletter performance sits next to your traffic,
revenue and other sources — queryable with SQL, usable in dashboards,
available to AI agents through the same governed layer.

Each sync does a full refresh:

- **Campaigns** (GetResponse's term for subscriber lists) with their current
  subscriber count.
- **Subscriber history** — a daily snapshot per campaign, backfilled 90 days
  from GetResponse's list-size statistics, so growth trends work from the
  first sync.
- **Newsletters** (sent broadcasts) with per-send statistics: delivered,
  unique/total opens, unique/total clicks, bounces, unsubscribes, complaints.

The Overview tab renders KPI trend cards and a recent-newsletters table from
these tables; open rate, click rate and bounce rate are computed per send.

## Setup

1. **Install** in NousViz via "Install from Git" with this repository's URL.
2. **Configure** on the plugin's Settings tab: paste your GetResponse API key
   (create one under GetResponse → Integrations → API). The key is stored
   encrypted and never echoed to logs.
3. **Test connection** — the toast should confirm which account it
   authenticated as.
4. **Run sync** — the first run pulls everything; a couple of minutes if you
   have hundreds of newsletters.
5. **Trust the plugin** when prompted (it ships two small React widgets),
   then hard-refresh.

Subsequent syncs run automatically twice a day (03:00 and 15:00 UTC).

## Data

Four Postgres tables, prefixed `getresponse_`:

| Table | Contents |
|---|---|
| `getresponse_campaigns` | One row per subscriber list, with current count |
| `getresponse_subscribers_history` | Daily count snapshot per campaign (PK: date + campaign) |
| `getresponse_newsletters` | One row per sent broadcast, with full statistics |
| `getresponse_sync_state` | Sync checkpoint metadata |

Syncs are idempotent — re-running the same day overwrites rather than
duplicates. Schema lives in `storage/migrations/`.

## Operator runbook

| Symptom | Where to look |
|---|---|
| Setup checklist stuck | Each item maps to a predicate in `plugin.yaml`'s `setup_checklist` block |
| Sync fails | `/system/logs?source=sync&plugin_id=getresponse-analytics` |
| Subscriber counts look stale | A failed list-size fetch keeps the last known count rather than zeroing it (v0.3.5+); check sync logs for the warning |
| Action button error toast | Toast includes the exception class; full traceback at `/system/logs?source=plugin_route` |
| Widget shows placeholder card | Trust the plugin, hard-refresh; otherwise the browser console has the error |

## Development

```bash
# Only needed if you change the React widgets
cd widget && npm install && ./build.sh
```

The version in `plugin.yaml` is the single source of truth — the client
User-Agent and the health-check response read it at runtime. Release = bump
`plugin.yaml`, add a `CHANGELOG.md` entry, tag `vX.Y.Z` (tag and manifest
must match), push both.

Operators update by clicking **Update** on the plugin's Settings page;
NousViz pulls the latest `v*` tag and runs migrations. If
`frontend.components` changed, the operator must re-trust the plugin.

## License

[MIT](LICENSE) © StatsDrone
