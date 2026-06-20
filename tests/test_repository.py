"""Tests für das Repository (Upsert-Idempotenz, Lookup, Delete)."""

from __future__ import annotations

from app.repository import (
    LeadFields,
    delete_by_hubspot_id,
    find_by_email_hash,
    find_by_phone_hash,
    get_by_hubspot_id,
    upsert_contact,
)


def _fields(**kw) -> LeadFields:
    base = dict(
        hubspot_contact_id="c-1",
        phone_hash="phash",
        email_hash="ehash",
        phone_enc="penc",
        email_enc="eenc",
    )
    base.update(kw)
    return LeadFields(**base)


async def test_upsert_then_find_by_hash(session):
    await upsert_contact(session, _fields())
    await session.commit()

    by_phone = await find_by_phone_hash(session, "phash")
    by_email = await find_by_email_hash(session, "ehash")
    assert by_phone is not None and by_phone.phone_enc == "penc"
    assert by_email is not None and by_email.email_enc == "eenc"


async def test_upsert_is_idempotent_over_contact_id(session):
    await upsert_contact(session, _fields())
    await session.commit()
    # Gleicher Kontakt, geänderte Werte → Update statt zweite Zeile.
    await upsert_contact(
        session,
        _fields(phone_hash="phash2", email_hash=None, phone_enc="penc2", email_enc=None),
    )
    await session.commit()

    assert await find_by_phone_hash(session, "phash") is None
    updated = await find_by_phone_hash(session, "phash2")
    assert updated is not None
    assert updated.email_hash is None
    # Nur EIN Eintrag für die contact_id.
    assert (await get_by_hubspot_id(session, "c-1")).id == updated.id


async def test_delete_by_hubspot_id(session):
    await upsert_contact(session, _fields())
    await session.commit()

    assert await delete_by_hubspot_id(session, "c-1") is True
    await session.commit()
    assert await delete_by_hubspot_id(session, "c-1") is False
    assert await get_by_hubspot_id(session, "c-1") is None
