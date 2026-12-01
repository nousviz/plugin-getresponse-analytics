"""
src/getresponse_analytics_sync.py — Sync script for getresponse-analytics.

One run = one full refresh of campaigns + newsletters + per-newsletter
statistics, plus a daily snapshot of subscriber counts per campaign.

Pipeline:
  1. Probe /accounts. Fail fast if the API key is bad.
  2. List campaigns (subscriber lists). Upsert getresponse_campaigns.
     For each, fetch the active subscriber count and append a row to
     getresponse_subscribers_history (PK is (snapshot_date, campaign_id)
     so reruns the same day overwrite, not duplicate).
  3. Iterate newsletters paginated. Upsert getresponse_newsletters with
     just the metadata.
  4. For each newsletter, fetch /newsletters/{id}/statistics and update
     the count columns on getresponse_newsletters.
  5. Update sync-state checkpoint.

Reference: docs/06-sync-and-jobs.md in the parent SDK guide.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from nousviz_sdk.sync import BaseSyncScript
from nousviz_sdk.jobs import heartbeat, check_cancelled
from nousviz_sdk import (
    get_pg_conn,
    get_credential,
    log_event,
)

# Slug-prefixed import — avoids G-1 sys.modules collision with sibling plugins.
from getresponse_analytics_client import GetResponseClient, GetResponseError


PLUGIN_SLUG = "getresponse-analytics"


def _parse_dt(value: Any) -> datetime | None:
    """GetResponse returns ISO-8601 timestamps. Tolerate None and trailing Z."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    s = str(value).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _safe_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class GetResponseAnalyticsSync(BaseSyncScript):
    plugin_id = PLUGIN_SLUG

    def run(self, since: str | None = None) -> dict[str, Any]:
        api_key = get_credential(PLUGIN_SLUG, "api_key") or ""
        if not api_key:
            raise RuntimeError(
                "GetResponse api_key is not configured. Save it on the "
                "Settings tab first, then click Run sync."
            )

        client = GetResponseClient(api_key=api_key)

        # 1. Probe — fail fast on bad credentials.
        log_event("info", "GetResponse sync starting — probing /accounts")
        try:
            account = client.probe()
        except GetResponseError as e:
            raise RuntimeError(f"Auth probe failed: {e}") from e
        log_event(
            "info",
            f"Authenticated as {account.get('email') or account.get('login') or account.get('accountId')}",
        )
        heartbeat(progress={"phase": "authenticated"})

        # 2. Campaigns + subscriber-count snapshot.
        if check_cancelled():
            return {"cancelled": True, "phase": "before_campaigns"}

        campaigns = client.list_campaigns()
        log_event("info", f"Fetched {len(campaigns)} campaigns")
        heartbeat(progress={"phase": "campaigns_listed", "campaigns": len(campaigns)})

        # v0.3.3: backfill the full 90-day list-size history per campaign.
        # Single endpoint call returns time-series + current count, so we
        # populate getresponse_campaigns AND getresponse_subscribers_history
        # in one shot per campaign.
        for c in campaigns:
            campaign_id = c.get("campaignId") or c.get("id")
            if not campaign_id:
                continue
            history_failed = False
            try:
                history = client.campaign_list_size_history(campaign_id, days=90)
            except GetResponseError as e:
                log_event(
                    "warning",
                    f"Could not fetch list-size history for campaign {campaign_id}",
                    detail={"error": str(e)},
                )
                history = []
                history_failed = True

            # Walk every day in the response, upsert into history table.
            # Field is `createdOn` per GR OpenAPI spec — NOT `date`.
            # PK is (snapshot_date, campaign_id) so re-syncing the same day
            # overwrites rather than duplicating.
            for entry in history:
                day = entry.get("createdOn") or entry.get("date")  # tolerate both
                if not day:
                    continue
                try:
                    snapshot = datetime.fromisoformat(str(day)).date()
                except ValueError:
                    continue
                total = int(entry.get("totalSubscribers") or 0)
                self._upsert_subscriber_snapshot(
                    snapshot_date=snapshot,
                    campaign_id=campaign_id,
                    total_count=total,
                )

            # Today's count is the "current" value on the campaign row.
            # Fall back to the newest entry's total if today wasn't reported.
            # v0.3.5: when the history fetch FAILED, pass None so the upsert
            # keeps the last known count instead of overwriting it with 0.
            # An empty-but-successful response still writes 0 — that is the
            # API honestly reporting no subscriber data for this campaign.
            current_count: int | None = None if history_failed else 0
            if history:
                today = datetime.now(timezone.utc).date().isoformat()
                today_entry = next(
                    (h for h in history if (h.get("createdOn") or h.get("date")) == today),
                    None,
                )
                latest_entry = history[-1] if not today_entry else today_entry
                current_count = int(latest_entry.get("totalSubscribers") or 0)

            self._upsert_campaign(
                campaign_id=campaign_id,
                name=str(c.get("name") or "(unnamed)"),
                subscribers_count=current_count,
                created_on=_parse_dt(c.get("createdOn")),
                raw=c,
            )
        heartbeat(progress={"phase": "campaigns_done", "count": len(campaigns)})

        # 3. + 4. Newsletters + per-newsletter statistics.
        if check_cancelled():
            return {"cancelled": True, "phase": "before_newsletters"}

        newsletters_seen = 0
        stats_fetched = 0
        for n in client.list_newsletters():
            if check_cancelled():
                log_event("warning", "Sync cancelled mid-newsletter-loop")
                return {
                    "cancelled": True,
                    "phase": "newsletters",
                    "seen": newsletters_seen,
                }

            message_id = n.get("newsletterId") or n.get("id")
            if not message_id:
                continue

            self._upsert_newsletter_metadata(
                message_id=message_id,
                campaign_id=(n.get("campaign") or {}).get("campaignId")
                            or n.get("campaignId"),
                subject=n.get("subject"),
                name=n.get("name"),
                sent_at=_parse_dt(n.get("sendOn")),
                status=str(n.get("status") or "") or None,
                raw=n,
            )
            newsletters_seen += 1

            # Fetch statistics — non-fatal if a single newsletter's
            # stats endpoint hiccups. We've still recorded the metadata.
            try:
                stats = client.newsletter_statistics(message_id)
                self._update_newsletter_stats(message_id, stats)
                stats_fetched += 1
            except GetResponseError as e:
                log_event(
                    "warning",
                    f"Stats unavailable for newsletter {message_id}",
                    detail={"error": str(e)},
                )

            if newsletters_seen % 25 == 0:
                heartbeat(progress={
                    "phase": "newsletters",
                    "seen": newsletters_seen,
                    "stats_fetched": stats_fetched,
                })

        heartbeat(progress={
            "phase": "newsletters_done",
            "seen": newsletters_seen,
            "stats_fetched": stats_fetched,
        })

        # 5. Checkpoint.
        self._update_checkpoint({
            "campaigns": len(campaigns),
            "newsletters_seen": newsletters_seen,
            "stats_fetched": stats_fetched,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })

        log_event(
            "info",
            f"GetResponse sync complete: {len(campaigns)} campaigns, "
            f"{newsletters_seen} newsletters, {stats_fetched} stats",
        )
        return {
            "campaigns": len(campaigns),
            "newsletters_seen": newsletters_seen,
            "stats_fetched": stats_fetched,
        }

    # ── Database ─────────────────────────────────────────────────────────

    def _upsert_campaign(
        self,
        *,
        campaign_id: str,
        name: str,
        subscribers_count: int | None,
        created_on: datetime | None,
        raw: dict[str, Any],
    ) -> None:
        """subscribers_count=None means "count unavailable this run" —
        the existing value is kept (column is NOT NULL, new rows get 0)."""
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO getresponse_campaigns
                    (campaign_id, name, subscribers_count, created_on, raw_data, last_synced_at)
                VALUES (%s, %s, COALESCE(%s, 0), %s, %s::jsonb, now())
                ON CONFLICT (campaign_id) DO UPDATE SET
                    name              = EXCLUDED.name,
                    subscribers_count = COALESCE(%s, getresponse_campaigns.subscribers_count),
                    created_on        = EXCLUDED.created_on,
                    raw_data          = EXCLUDED.raw_data,
                    last_synced_at    = now()
                """,
                (campaign_id, name, subscribers_count, created_on, json.dumps(raw),
                 subscribers_count),
            )
            conn.commit()

    def _upsert_subscriber_snapshot(
        self,
        *,
        snapshot_date,
        campaign_id: str,
        total_count: int,
    ) -> None:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO getresponse_subscribers_history
                    (snapshot_date, campaign_id, total_count)
                VALUES (%s, %s, %s)
                ON CONFLICT (snapshot_date, campaign_id) DO UPDATE SET
                    total_count = EXCLUDED.total_count
                """,
                (snapshot_date, campaign_id, total_count),
            )
            conn.commit()

    def _upsert_newsletter_metadata(
        self,
        *,
        message_id: str,
        campaign_id: str | None,
        subject: str | None,
        name: str | None,
        sent_at: datetime | None,
        status: str | None,
        raw: dict[str, Any],
    ) -> None:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO getresponse_newsletters
                    (message_id, campaign_id, subject, name, sent_at, status,
                     raw_data, last_synced_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, now())
                ON CONFLICT (message_id) DO UPDATE SET
                    campaign_id    = EXCLUDED.campaign_id,
                    subject        = EXCLUDED.subject,
                    name           = EXCLUDED.name,
                    sent_at        = EXCLUDED.sent_at,
                    status         = EXCLUDED.status,
                    raw_data       = EXCLUDED.raw_data,
                    last_synced_at = now()
                """,
                (message_id, campaign_id, subject, name, sent_at, status, json.dumps(raw)),
            )
            conn.commit()

    def _update_newsletter_stats(self, message_id: str, stats: dict[str, Any]) -> None:
        """Fold the /statistics payload into the existing row.

        Field names from GetResponse v3 — using `.get()` defensively
        because the API has shipped variants over time.
        """
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                UPDATE getresponse_newsletters SET
                    total_sent       = %s,
                    total_delivered  = %s,
                    unique_opens     = %s,
                    total_opens      = %s,
                    unique_clicks    = %s,
                    total_clicks     = %s,
                    total_bounced    = %s,
                    unsubscribes     = %s,
                    complaints       = %s,
                    last_synced_at   = now()
                WHERE message_id = %s
                """,
                (
                    _safe_int(stats.get("sent")),
                    _safe_int(stats.get("totalDelivered") or stats.get("delivered")),
                    _safe_int(stats.get("uniqueOpened") or stats.get("uniqueOpens")),
                    _safe_int(stats.get("totalOpened") or stats.get("totalOpens")),
                    _safe_int(stats.get("uniqueClicked") or stats.get("uniqueClicks")),
                    _safe_int(stats.get("totalClicked") or stats.get("totalClicks")),
                    _safe_int(stats.get("totalBounced") or stats.get("bounced")),
                    _safe_int(stats.get("unsubscribed") or stats.get("unsubscribes")),
                    _safe_int(stats.get("complaints") or stats.get("complained")),
                    message_id,
                ),
            )
            conn.commit()

    def _update_checkpoint(self, payload: dict[str, Any]) -> None:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO getresponse_sync_state (key, value, updated_at)
                VALUES ('last_sync', %s::jsonb, now())
                ON CONFLICT (key) DO UPDATE SET
                    value      = EXCLUDED.value,
                    updated_at = now()
                """,
                (json.dumps(payload),),
            )
            conn.commit()


if __name__ == "__main__":
    GetResponseAnalyticsSync().main()
