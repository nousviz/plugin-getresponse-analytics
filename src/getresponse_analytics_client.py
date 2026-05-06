"""
src/getresponse_analytics_client.py — GetResponse v3 REST API client.

Thin requests-based wrapper. Slug-prefixed filename to avoid Python
sys.modules collisions across plugins (G-1).

Auth: every request carries `X-Auth-Token: api-key <KEY>`.
Base:  https://api.getresponse.com/v3 (fixed; no override).

Reference: https://apireference.getresponse.com
"""

from __future__ import annotations

from typing import Any, Iterator
import time

import requests


BASE_URL = "https://api.getresponse.com/v3"
DEFAULT_TIMEOUT = 30
DEFAULT_PER_PAGE = 100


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
            "User-Agent": "nousviz-plugin-getresponse-analytics/0.2.0",
        })

    # ── Low-level ────────────────────────────────────────────────────────

    def _get(self, path: str, params: dict[str, Any] | None = None) -> requests.Response:
        url = f"{self._base_url}{path}"
        try:
            r = self._session.get(url, params=params, timeout=self._timeout)
        except requests.RequestException as e:
            raise GetResponseError(f"Network error calling {path}: {e}") from e

        # Rate-limit aware retry — GetResponse returns 429 with a
        # Retry-After header on throttle.
        if r.status_code == 429:
            wait_s = int(r.headers.get("Retry-After", "5"))
            time.sleep(min(wait_s, 60))
            try:
                r = self._session.get(url, params=params, timeout=self._timeout)
            except requests.RequestException as e:
                raise GetResponseError(f"Network error after retry on {path}: {e}") from e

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
        """Active subscriber count for a campaign."""
        data = self._get_json(f"/campaigns/{campaign_id}/contacts/count")
        if isinstance(data, dict) and "totalCount" in data:
            return int(data["totalCount"])
        if isinstance(data, dict) and "count" in data:
            return int(data["count"])
        return 0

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
