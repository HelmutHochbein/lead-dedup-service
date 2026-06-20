"""HubSpot CRM API-Client (httpx) mit 429-Backoff.

Wird vom laufenden Sync (Kontakt nachladen) und vom Backfill (Pagination) genutzt —
gemeinsamer Code, keine Duplikation.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import httpx

from app.config import get_settings
from app.logging_conf import get_logger

logger = get_logger("hubspot_client")

CONTACT_PROPERTIES = "phone,email"
_MAX_RETRIES = 5


class HubSpotClient:
    """Async-Client. Als ``async with`` verwenden (verwaltet die httpx-Session)."""

    def __init__(
        self,
        token: str | None = None,
        base_url: str | None = None,
        client: httpx.AsyncClient | None = None,
        timeout: float = 30.0,
    ) -> None:
        settings = get_settings()
        self._token = token if token is not None else settings.hubspot_access_token
        self._base_url = (base_url or settings.hubspot_api_base_url).rstrip("/")
        self._client = client
        self._owns_client = client is None
        self._timeout = timeout

    async def __aenter__(self) -> HubSpotClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        assert self._client is not None, "HubSpotClient muss als 'async with' laufen"
        resp = None
        for attempt in range(_MAX_RETRIES):
            resp = await self._client.request(
                method, url, headers=self._headers, **kwargs
            )
            if resp.status_code != 429:
                return resp
            retry_after = float(resp.headers.get("Retry-After", "1"))
            wait = retry_after * (attempt + 1)
            logger.warning("hubspot 429, backoff %.1fs (attempt %d)", wait, attempt + 1)
            await asyncio.sleep(wait)
        return resp  # letzte (immer noch 429) Antwort

    async def get_contact(self, contact_id: int | str) -> dict[str, str] | None:
        """phone/email eines Kontakts laden. ``None``, wenn nicht gefunden (404)."""
        url = f"{self._base_url}/crm/v3/objects/contacts/{contact_id}"
        resp = await self._request("GET", url, params={"properties": CONTACT_PROPERTIES})
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json().get("properties", {})

    async def iter_contacts(
        self, page_size: int = 100
    ) -> AsyncIterator[dict]:
        """Alle Kontakte paginieren (after-Cursor). Liefert rohe Result-Objekte."""
        url = f"{self._base_url}/crm/v3/objects/contacts"
        after: str | None = None
        while True:
            params: dict[str, str | int] = {
                "limit": page_size,
                "properties": CONTACT_PROPERTIES,
            }
            if after:
                params["after"] = after
            resp = await self._request("GET", url, params=params)
            resp.raise_for_status()
            data = resp.json()
            for result in data.get("results", []):
                yield result
            after = data.get("paging", {}).get("next", {}).get("after")
            if not after:
                break
