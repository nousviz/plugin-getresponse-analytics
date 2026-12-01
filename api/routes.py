"""
api/routes.py — HTTP routes for getresponse-analytics.

Routes:
  GET  /health-check           — version + counts (no auth, diagnostic only)
  POST /test-connection        — probe GetResponse with the saved API key
  POST /sync-now               — enqueue a manual sync run
  GET  /newsletter/{id}        — drill-down detail for one newsletter

Reference: docs/03-data-and-routes.md in the parent SDK guide.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from nousviz_sdk import (
    get_pg_conn,
    DictCursor,
    get_credential,
    log_event,
)


# Make the slug-prefixed sibling client importable without polluting
# the package namespace.
_PLUGIN_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_PLUGIN_SRC) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_SRC))


router = APIRouter()
PLUGIN_SLUG = "getresponse-analytics"
BASE = f"/plugins/{PLUGIN_SLUG}"


# ── Auth helpers ────────────────────────────────────────────────────────────


def _require_analyst(request: Request) -> str:
    identity = getattr(request.state, "user_identity", None)
    if not identity:
        raise HTTPException(status_code=401, detail="Auth required")
    return identity


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record_action_run(
    *, job_id: str, status: str, duration_ms: int, detail: dict[str, Any]
) -> None:
    try:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO job_runs (
                    job_id, status, source, started_at, completed_at,
                    duration_ms, details
                )
                VALUES (%s, %s, 'manual', now(), now(), %s, %s::jsonb)
                """,
                (job_id, status, duration_ms, json.dumps(detail)),
            )
            conn.commit()
    except Exception as exc:
        log_event(
            "warning",
            f"Failed to write job_runs row for {job_id}",
            detail={"error": str(exc)},
        )


# ── Health ──────────────────────────────────────────────────────────────────


@router.get(f"{BASE}/health-check")
def health_check() -> dict[str, Any]:
    """Liveness + version + row counts. No auth — diagnostic only, no
    sensitive data exposed (and no raw exception text: this route is
    unauthenticated, so details go to logs only)."""
    from getresponse_analytics_client import PLUGIN_VERSION

    try:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT count(*) FROM getresponse_campaigns")
            (campaigns_n,) = cur.fetchone()
            cur.execute("SELECT count(*) FROM getresponse_newsletters")
            (newsletters_n,) = cur.fetchone()
        return {
            "plugin": PLUGIN_SLUG,
            "version": PLUGIN_VERSION,
            "ok": True,
            "campaigns_count": campaigns_n,
            "newsletters_count": newsletters_n,
            "as_of": _now_iso(),
        }
    except Exception as e:
        log_event("error", "GetResponse health-check failed", detail={"error": str(e)[:500]})
        raise HTTPException(status_code=500, detail="Health check failed — see system logs.")


# ── Action: Test connection ─────────────────────────────────────────────────


@router.post(f"{BASE}/test-connection")
def test_connection(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Probe GetResponse with the saved API key. Hits /accounts."""
    started = time.monotonic()

    api_key = get_credential(PLUGIN_SLUG, "api_key") or ""
    if not api_key:
        return {
            "ok": False,
            "level": "warning",
            "toast": "No API key saved. Paste one above and click Save.",
        }

    # Lazy import — keeps the module load cheap and avoids requiring
    # `requests` to be importable at plugin-load time.
    try:
        from getresponse_analytics_client import GetResponseClient, GetResponseError
    except Exception as e:
        log_event("error", f"Client import failed: {e}")
        raise HTTPException(status_code=500, detail=f"Client import failed: {e}")

    try:
        client = GetResponseClient(api_key=api_key)
        account = client.probe()
    except GetResponseError as e:
        duration_ms = int((time.monotonic() - started) * 1000)
        _record_action_run(
            job_id=f"hook:{PLUGIN_SLUG}:test_connection",
            status="error",
            duration_ms=duration_ms,
            detail={"stage": "probe", "error": str(e)[:500]},
        )
        log_event("warning", "GetResponse test_connection failed", detail={"error": str(e)})
        # Surface common cases with a clearer toast.
        if e.status_code == 401:
            msg = "API key rejected (401). Double-check it in GetResponse → Integrations → API."
        elif e.status_code == 403:
            msg = "API key authenticated but lacks permission (403)."
        else:
            msg = f"Connection failed: {str(e)[:200]}"
        return {"ok": False, "level": "error", "toast": msg}
    except Exception as e:
        duration_ms = int((time.monotonic() - started) * 1000)
        tb = traceback.format_exc()[-1500:]
        _record_action_run(
            job_id=f"hook:{PLUGIN_SLUG}:test_connection",
            status="error",
            duration_ms=duration_ms,
            detail={"stage": "probe", "error": str(e)[:500], "traceback_tail": tb},
        )
        log_event("error", "GetResponse test_connection crashed", detail={"error": str(e), "traceback_tail": tb})
        return {"ok": False, "level": "error", "toast": f"Unexpected error: {str(e)[:200]}"}

    duration_ms = int((time.monotonic() - started) * 1000)
    _record_action_run(
        job_id=f"hook:{PLUGIN_SLUG}:test_connection",
        status="success",
        duration_ms=duration_ms,
        detail={"stage": "probe", "ok": True, "account_id": account.get("accountId")},
    )
    who = account.get("email") or account.get("login") or account.get("accountId") or "(unknown)"
    return {
        "ok": True,
        "level": "info",
        "toast": f"Connection OK — authenticated as {who}",
        "duration_ms": duration_ms,
    }


# ── Action: Run sync ────────────────────────────────────────────────────────


@router.post(f"{BASE}/sync-now")
def sync_now(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Enqueue a sync. execution_mode: async, so this just inserts a
    queued job_runs row; the jobs-worker claims it."""
    job_id = f"sync:{PLUGIN_SLUG}"

    try:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM job_runs
                    WHERE job_id = %s
                      AND status IN ('queued', 'running', 'cancelling', 'paused')
                )
                """,
                (job_id,),
            )
            (active,) = cur.fetchone()
            if active:
                return {
                    "level": "warning",
                    "toast": "A sync is already running.",
                    "navigate": f"/plugin/{PLUGIN_SLUG}/overview",
                }

            cur.execute(
                """
                INSERT INTO job_runs (job_id, status, source, started_at, details)
                VALUES (%s, 'queued', 'manual', now(), %s::jsonb)
                RETURNING id
                """,
                (job_id, json.dumps({"via": "plugin_action"})),
            )
            row = cur.fetchone()
            if row is None:
                conn.rollback()
                raise RuntimeError("INSERT into job_runs returned no row")
            run_id = row[0]
            conn.commit()

        return {
            "level": "info",
            "toast": f"Sync queued (job #{run_id}). Initial sync may take a few minutes.",
            "navigate": f"/plugin/{PLUGIN_SLUG}/overview",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not enqueue sync: {e}")


# ── Newsletter drill-down ───────────────────────────────────────────────────


@router.get(f"{BASE}/newsletter/{{message_id}}")
def newsletter_detail(message_id: str, _: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Per-newsletter detail for the click-row drawer in v0.2.0+.

    Returns the full row plus the campaign name and computed rates.
    Read-only; the source of truth is whatever the last sync wrote.
    """
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())
        cur.execute(
            """
            SELECT n.message_id, n.campaign_id, c.name AS campaign_name,
                   n.subject, n.name, n.sent_at, n.status,
                   n.total_sent, n.total_delivered,
                   n.unique_opens, n.total_opens,
                   n.unique_clicks, n.total_clicks,
                   n.total_bounced, n.unsubscribes, n.complaints,
                   n.raw_data, n.last_synced_at
            FROM getresponse_newsletters n
            LEFT JOIN getresponse_campaigns c ON c.campaign_id = n.campaign_id
            WHERE n.message_id = %s
            """,
            (message_id,),
        )
        row = cur.fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail=f"Newsletter {message_id} not found")

    record = dict(row)
    # JSON-safe timestamps
    for k in ("sent_at", "last_synced_at"):
        if record.get(k) and hasattr(record[k], "isoformat"):
            record[k] = record[k].isoformat()

    # Compute rates client-friendly. Avoid div-by-zero.
    sent = record.get("total_sent") or 0
    delivered = record.get("total_delivered") or sent
    record["open_rate"] = round((record["unique_opens"] / delivered) * 100, 2) if delivered and record.get("unique_opens") else None
    record["click_rate"] = round((record["unique_clicks"] / delivered) * 100, 2) if delivered and record.get("unique_clicks") else None
    record["bounce_rate"] = round((record["total_bounced"] / sent) * 100, 2) if sent and record.get("total_bounced") else None
    record["unsubscribe_rate"] = round((record["unsubscribes"] / delivered) * 100, 2) if delivered and record.get("unsubscribes") else None

    return record
