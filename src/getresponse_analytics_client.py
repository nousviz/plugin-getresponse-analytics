"""
src/getresponse_analytics_client.py — GetResponse v3 REST API client.

Thin requests-based wrapper. Slug-prefixed filename to avoid Python
sys.modules collisions across plugins (G-1).

Auth: every request carries `X-Auth-Token: api-key <KEY>`.
Base:  https://api.getresponse.com/v3 (fixed; no override).

Reference: https://apireference.getresponse.com
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator
import re
import time

import requests


BASE_URL = "https://api.getresponse.com/v3"
DEFAULT_TIMEOUT = 30
DEFAULT_PER_PAGE = 100
MAX_RATE_LIMIT_RETRIES = 3


def _read_plugin_version() -> str:
    """Single source of truth for the version is plugin.yaml; regex keeps
    this file free of a YAML-parser dependency."""
    try:
        manifest = (Path(__file__).resolve().parents[1] / "plugin.yaml").read_text()
        m = re.search(r"^version:\s*([0-9][0-9a-zA-Z.\-]*)\s*$", manifest, re.MULTILINE)
        return m.group(1) if m else "0.0.0"
    except OSError:
        return "0.0.0"


PLUGIN_VERSION = _read_plugin_version()


class GetResponseError(RuntimeError):
    """Raised on non-2xx responses, parse failures, or auth issues."""

    def __init__(self, message: str, status_code: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class GetResponseClient:
    """Single-purpose client. One instance per sync run."""

    def __init__(self, api_key: str, base_url: str = BASE_URL, timeout: int = DEFAULT_TIMEOUT):
        if not api_key:
            raise GetResponseError("api_key is required")
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({
            "X-Auth-Token": f"api-key {api_key}",
            "Accept": "application/json",
            "User-Agent": f"nousviz-plugin-getresponse-analytics/{PLUGIN_VERSION}",
        })

    # ── Low-level ────────────────────────────────────────────────────────

    def _get(self, path: str, params: dict[str, Any] | None = None) -> requests.Response:
        url = f"{self._base_url}{path}"

        # Rate-limit aware retries — GetResponse returns 429 with a
        # Retry-After header on throttle. Honor it, with backoff growth
        # for servers that keep saying 429 without a usable header.
        attempt = 0
        while True:
            try:
                r = self._session.get(url, params=params, timeout=self._timeout)
            except requests.RequestException as e:
                raise GetResponseError(f"Network error calling {path}: {e}") from e

            if r.status_code != 429:
                break
            attempt += 1
            if attempt > MAX_RATE_LIMIT_RETRIES:
                raise GetResponseError(
                    f"Rate limited on {path} after {MAX_RATE_LIMIT_RETRIES} retries",
                    status_code=429,
                    body=r.text[:500],
                )
            try:
                wait_s = int(r.headers.get("Retry-After", "0"))
            except ValueError:
                wait_s = 0
            if wait_s <= 0:
                wait_s = 5 * attempt  # 5s, 10s, 15s
            time.sleep(min(wait_s, 60))

        if r.status_code >= 400:
            raise GetResponseError(
                f"HTTP {r.status_code} from {path}: {r.text[:300]}",
                status_code=r.status_code,
                body=r.text[:1000],
            )
        return r

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        r = self._get(path, params=params)
        try:
            return r.json()
        except ValueError as e:
            raise GetResponseError(f"Non-JSON response from {path}: {r.text[:200]}") from e

    def _paginate(self, path: str, params: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
        """Iterate through all pages. GetResponse uses `?page=N&perPage=M`
        with a `TotalPages` header on each response."""
        page = 1
        params = dict(params or {})
        params.setdefault("perPage", DEFAULT_PER_PAGE)
        while True:
            params["page"] = page
            r = self._get(path, params=params)
            try:
                items = r.json()
            except ValueError:
                raise GetResponseError(f"Non-JSON page response from {path}")
            if not isinstance(items, list):
                raise GetResponseError(f"Unexpected non-list response from {path}: {type(items).__name__}")
            for item in items:
                yield item
            total_pages = int(r.headers.get("TotalPages", "1"))
            if page >= total_pages or not items:
                return
            page += 1

    # ── Public ───────────────────────────────────────────────────────────

    def probe(self) -> dict[str, Any]:
        """Hit /accounts as the cheapest auth probe. Returns the account
        record (accountId, login, email, etc.)."""
        return self._get_json("/accounts")

    def list_campaigns(self) -> list[dict[str, Any]]:
        """Subscriber lists. GetResponse calls them campaigns."""
        return list(self._paginate("/campaigns"))

    def campaign_subscriber_count(self, campaign_id: str) -> int:
        """Active subscriber count for a campaign.

        Uses `GET /v3/campaigns/statistics/list-size` with
        `query[groupBy]=total` — returns one element with the cumulative
        `totalSubscribers` for the campaign.

        v0.3.4 fix (post-OpenAPI-spec read): the path is
        `/campaigns/statistics/list-size` (collection endpoint;
        campaignId in query) — NOT `/campaigns/{id}/statistics/list-size`
        (which doesn't exist). v0.3.3 had the same wrong path bug as
        v0.1.0–0.3.2's `/contacts/count`, just shifted by one
        directory.
        """
        data = self._get_json(
            "/campaigns/statistics/list-size",
            params={
                "query[campaignId]": campaign_id,
                "query[groupBy]":    "total",
            },
        )
        rows = data if isinstance(data, list) else (data.get("data") if isinstance(data, dict) else [])
        if not rows:
            return 0
        # `total` grouping returns one row; take the latest if multiple.
        return int(rows[-1].get("totalSubscribers") or 0)

    def campaign_list_size_history(
        self, campaign_id: str, days: int = 90,
    ) -> list[dict[str, Any]]:
        """Daily subscriber-count series for a campaign over the last N days.

        Endpoint: GET /v3/campaigns/statistics/list-size with
        `query[campaignId]={id}&query[groupBy]=day&query[createdOn][from]=...
        &query[createdOn][to]=...`.

        Returns a list of records, each with:
          - `totalSubscribers` (int)
          - `addedSubscribers` (int)
          - `removedSubscribers` (int)
          - `createdOn` (str — `YYYY-MM-DD` when groupBy=day)

        Field is `createdOn`, NOT `date` — v0.3.3 mistakenly looked
        for `date`. The OpenAPI spec at
        https://apireference.getresponse.com/open-api.json is the
        source of truth.
        """
        import datetime as _dt
        today = _dt.date.today()
        from_date = today - _dt.timedelta(days=days)
        data = self._get_json(
            "/campaigns/statistics/list-size",
            params={
                "query[campaignId]":          campaign_id,
                "query[groupBy]":             "day",
                "query[createdOn][from]":     from_date.isoformat(),
                "query[createdOn][to]":       today.isoformat(),
            },
        )
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            return data["data"]
        return []

    def list_newsletters(self) -> Iterator[dict[str, Any]]:
        """Sent broadcasts. Sorted by sendOn descending so we see the
        most recent first."""
        yield from self._paginate("/newsletters", params={"sort[sendOn]": "desc"})

    def newsletter_statistics(self, newsletter_id: str) -> dict[str, Any]:
        """Per-newsletter detailed stats (sent, opens, clicks, etc.)."""
        data = self._get_json(f"/newsletters/{newsletter_id}/statistics")
        # GR sometimes returns a list of one element keyed by a date
        # range; sometimes a single dict. Normalize to dict.
        if isinstance(data, list) and data:
            return data[0] if isinstance(data[0], dict) else {}
        if isinstance(data, dict):
            return data
        return {}
