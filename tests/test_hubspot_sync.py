"""Tests für POST /hubspot/contact-sync (Signatur, create/change/delete, Idempotenz)."""

from __future__ import annotations

import json
import time

from app.config import get_settings
from app.normalize import hash_phone
from app.repository import LeadFields, get_by_hubspot_id, upsert_contact
from app.routers.hubspot import get_hubspot_client
from app.security import compute_hubspot_v3_signature
from tests.conftest import TEST_BASE_URL, FakeHubSpotClient

HS_SECRET = get_settings().hubspot_client_secret
SYNC_URI = f"{TEST_BASE_URL}/hubspot/contact-sync"


def _signed(payload: list) -> dict:
    raw = json.dumps(payload).encode("utf-8")
    ts = str(int(time.time() * 1000))
    sig = compute_hubspot_v3_signature(HS_SECRET, "POST", SYNC_URI, raw, ts)
    return {
        "content": raw,
        "headers": {
            "X-HubSpot-Signature-v3": sig,
            "X-HubSpot-Request-Timestamp": ts,
        },
    }


def _use_fake_client(contacts: dict[int, dict | None]) -> None:
    from app.main import app

    app.dependency_overrides[get_hubspot_client] = lambda: FakeHubSpotClient(contacts)


async def test_creation_event_enriches_and_upserts(client, db_sessionmaker):
    _use_fake_client({101: {"phone": "017612345678", "email": "Neu@Example.de "}})
    payload = [{"subscriptionType": "contact.creation", "objectId": 101}]

    resp = await client.post("/hubspot/contact-sync", **_signed(payload))
    assert resp.status_code == 200

    async with db_sessionmaker() as s:
        row = await get_by_hubspot_id(s, "101")
    assert row is not None
    # E.164-normalisiert + gehasht.
    assert row.phone_hash == hash_phone("+4917612345678")
    assert row.source == "hubspot_sync"


async def test_property_change_updates_existing(client, db_sessionmaker):
    # Vorbestehender Eintrag.
    async with db_sessionmaker() as s:
        await upsert_contact(
            s,
            LeadFields(
                hubspot_contact_id="102",
                phone_hash="old",
                email_hash=None,
                phone_enc="x",
                email_enc=None,
            ),
        )
        await s.commit()

    _use_fake_client({102: {"phone": "+4917699998888", "email": None}})
    payload = [
        {"subscriptionType": "contact.propertyChange", "objectId": 102, "propertyName": "phone"}
    ]
    resp = await client.post("/hubspot/contact-sync", **_signed(payload))
    assert resp.status_code == 200

    async with db_sessionmaker() as s:
        row = await get_by_hubspot_id(s, "102")
    assert row.phone_hash == hash_phone("+4917699998888")


async def test_deletion_event_removes_entry(client, db_sessionmaker):
    async with db_sessionmaker() as s:
        await upsert_contact(
            s,
            LeadFields(
                hubspot_contact_id="103",
                phone_hash="ph",
                email_hash=None,
                phone_enc="pe",
                email_enc=None,
            ),
        )
        await s.commit()

    _use_fake_client({})  # deletion lädt keinen Kontakt nach
    payload = [{"subscriptionType": "contact.deletion", "objectId": 103}]
    resp = await client.post("/hubspot/contact-sync", **_signed(payload))
    assert resp.status_code == 200

    async with db_sessionmaker() as s:
        assert await get_by_hubspot_id(s, "103") is None


async def test_invalid_signature_returns_401_and_no_change(client, db_sessionmaker):
    _use_fake_client({104: {"phone": "017612345678", "email": None}})
    payload = [{"subscriptionType": "contact.creation", "objectId": 104}]
    raw = json.dumps(payload).encode("utf-8")
    resp = await client.post(
        "/hubspot/contact-sync",
        content=raw,
        headers={
            "X-HubSpot-Signature-v3": "wrong",
            "X-HubSpot-Request-Timestamp": str(int(time.time() * 1000)),
        },
    )
    assert resp.status_code == 401
    async with db_sessionmaker() as s:
        assert await get_by_hubspot_id(s, "104") is None


async def test_creation_idempotent_on_redelivery(client, db_sessionmaker):
    _use_fake_client({105: {"phone": "017612345678", "email": None}})
    payload = [{"subscriptionType": "contact.creation", "objectId": 105}]

    for _ in range(2):  # HubSpot kann dasselbe Event mehrfach liefern
        resp = await client.post("/hubspot/contact-sync", **_signed(payload))
        assert resp.status_code == 200

    async with db_sessionmaker() as s:
        from sqlalchemy import func, select

        from app.models import LeadHash

        count = await s.scalar(
            select(func.count()).select_from(LeadHash).where(
                LeadHash.hubspot_contact_id == "105"
            )
        )
    assert count == 1
