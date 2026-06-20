"""Test für den Backfill (Pagination, Filterung, Idempotenz) gegen gemockten HTTP."""

from __future__ import annotations

import httpx

from app.hubspot_client import HubSpotClient
from app.normalize import hash_email, hash_phone
from app.repository import get_by_hubspot_id
from scripts.backfill import run_backfill


def _mock_handler(request: httpx.Request) -> httpx.Response:
    after = request.url.params.get("after")
    if after is None:
        # Seite 1 → Cursor auf Seite 2.
        return httpx.Response(
            200,
            json={
                "results": [
                    {"id": "1", "properties": {"phone": "017612345678", "email": "a@b.de"}},
                    {"id": "2", "properties": {"phone": None, "email": "C@D.de "}},
                ],
                "paging": {"next": {"after": "CURSOR2"}},
            },
        )
    # Seite 2 → kein paging mehr.
    return httpx.Response(
        200,
        json={
            "results": [
                {"id": "3", "properties": {"phone": "+49 176 11112222", "email": None}},
                {"id": "4", "properties": {"phone": None, "email": None}},  # wird übersprungen
            ]
        },
    )


def _make_client() -> tuple[HubSpotClient, httpx.AsyncClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_handler))
    return HubSpotClient(token="t", client=http), http


async def test_backfill_paginates_filters_and_upserts(db_sessionmaker):
    client, http = _make_client()
    try:
        processed = await run_backfill(client, db_sessionmaker, batch_size=2)
    finally:
        await http.aclose()

    assert processed == 4  # alle 4 gesehen

    async with db_sessionmaker() as s:
        r1 = await get_by_hubspot_id(s, "1")
        r2 = await get_by_hubspot_id(s, "2")
        r3 = await get_by_hubspot_id(s, "3")
        r4 = await get_by_hubspot_id(s, "4")

    assert r1 is not None and r1.phone_hash == hash_phone("+4917612345678")
    assert r2 is not None and r2.phone_hash is None and r2.email_hash == hash_email("c@d.de")
    assert r3 is not None and r3.phone_hash == hash_phone("+4917611112222")
    assert r4 is None  # weder phone noch email → nicht gespeichert
    assert r1.source == "hubspot_backfill"


async def test_backfill_is_idempotent(db_sessionmaker):
    # Zweimaliger Lauf erzeugt keine Dubletten.
    for _ in range(2):
        client, http = _make_client()
        try:
            await run_backfill(client, db_sessionmaker, batch_size=10)
        finally:
            await http.aclose()

    from sqlalchemy import func, select

    from app.models import LeadHash

    async with db_sessionmaker() as s:
        count = await s.scalar(select(func.count()).select_from(LeadHash))
    assert count == 3  # id 1,2,3 (id4 gefiltert), keine Dubletten
