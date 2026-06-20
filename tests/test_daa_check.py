"""Tests für POST /daa/check-duplicate (200/409/401, Teilmatch, fehlende Felder)."""

from __future__ import annotations

import json

from app.config import get_settings
from app.normalize import hash_email, hash_phone
from app.repository import upsert_contact
from app.security import compute_daa_signature
from app.sync_service import build_lead_fields

DAA_SECRET = get_settings().daa_webhook_secret

PHONE = "+4917612345678"
EMAIL = "kunde@example.com"


def _signed_post_kwargs(body: dict):
    raw = json.dumps(body).encode("utf-8")
    sig = compute_daa_signature(DAA_SECRET, raw)
    return {"content": raw, "headers": {"X-DAA-Signature": sig}}


async def _seed_lead(db_sessionmaker):
    fields = build_lead_fields(contact_id=1, phone=PHONE, email=EMAIL, source="test")
    assert fields is not None
    async with db_sessionmaker() as s:
        await upsert_contact(s, fields)
        await s.commit()


async def test_both_match_returns_409_with_both_values(client, db_sessionmaker):
    await _seed_lead(db_sessionmaker)
    body = {"phone": hash_phone(PHONE), "email": hash_email(EMAIL)}
    resp = await client.post("/daa/check-duplicate", **_signed_post_kwargs(body))
    assert resp.status_code == 409
    assert resp.json() == {"phone": PHONE, "email": EMAIL}


async def test_only_phone_match_returns_409_phone_only(client, db_sessionmaker):
    await _seed_lead(db_sessionmaker)
    body = {"phone": hash_phone(PHONE), "email": "f" * 40}
    resp = await client.post("/daa/check-duplicate", **_signed_post_kwargs(body))
    assert resp.status_code == 409
    assert resp.json() == {"phone": PHONE}


async def test_only_email_match_returns_409_email_only(client, db_sessionmaker):
    await _seed_lead(db_sessionmaker)
    body = {"phone": "a" * 40, "email": hash_email(EMAIL)}
    resp = await client.post("/daa/check-duplicate", **_signed_post_kwargs(body))
    assert resp.status_code == 409
    assert resp.json() == {"email": EMAIL}


async def test_no_match_returns_200(client, db_sessionmaker):
    await _seed_lead(db_sessionmaker)
    body = {"phone": "a" * 40, "email": "b" * 40}
    resp = await client.post("/daa/check-duplicate", **_signed_post_kwargs(body))
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_invalid_signature_returns_401(client, db_sessionmaker):
    await _seed_lead(db_sessionmaker)
    raw = json.dumps({"phone": hash_phone(PHONE)}).encode("utf-8")
    resp = await client.post(
        "/daa/check-duplicate",
        content=raw,
        headers={"X-DAA-Signature": "deadbeef"},
    )
    assert resp.status_code == 401


async def test_no_secret_configured_skips_signature_check(
    client, db_sessionmaker, monkeypatch
):
    # DAA-Secret ist optional; ohne Secret sendet DAA keine Signatur.
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "daa_webhook_secret", "")
    await _seed_lead(db_sessionmaker)

    raw = json.dumps({"phone": hash_phone(PHONE)}).encode("utf-8")
    # Bewusst KEIN X-DAA-Signature-Header.
    resp = await client.post(
        "/daa/check-duplicate",
        content=raw,
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 409
    assert resp.json() == {"phone": PHONE}


async def test_missing_fields_no_match_returns_200(client, db_sessionmaker):
    await _seed_lead(db_sessionmaker)
    body: dict = {}  # beide Felder fehlen → kein Lookup → 200
    resp = await client.post("/daa/check-duplicate", **_signed_post_kwargs(body))
    assert resp.status_code == 200
