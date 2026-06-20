"""Datenzugriff auf ``lead_hashes``.

Lookup IMMER über die indexierten Hash-Spalten. Upsert/Delete gezielt über
``hubspot_contact_id`` (idempotent, dedupe).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LeadHash


@dataclass(slots=True)
class LeadFields:
    """Normalisierte + verschlüsselte Felder eines Kontakts für das Upsert."""

    hubspot_contact_id: str
    phone_hash: str | None
    email_hash: str | None
    phone_enc: str | None
    email_enc: str | None
    source: str = "hubspot"


async def find_by_phone_hash(session: AsyncSession, phone_hash: str) -> LeadHash | None:
    stmt = select(LeadHash).where(LeadHash.phone_hash == phone_hash).limit(1)
    return (await session.execute(stmt)).scalars().first()


async def find_by_email_hash(session: AsyncSession, email_hash: str) -> LeadHash | None:
    stmt = select(LeadHash).where(LeadHash.email_hash == email_hash).limit(1)
    return (await session.execute(stmt)).scalars().first()


async def get_by_hubspot_id(
    session: AsyncSession, hubspot_contact_id: str
) -> LeadHash | None:
    stmt = select(LeadHash).where(
        LeadHash.hubspot_contact_id == hubspot_contact_id
    )
    return (await session.execute(stmt)).scalars().first()


async def upsert_contact(session: AsyncSession, fields: LeadFields) -> LeadHash:
    """Idempotentes Upsert über ``hubspot_contact_id``."""
    existing = await get_by_hubspot_id(session, fields.hubspot_contact_id)
    if existing is None:
        existing = LeadHash(hubspot_contact_id=fields.hubspot_contact_id)
        session.add(existing)
    existing.phone_hash = fields.phone_hash
    existing.email_hash = fields.email_hash
    existing.phone_enc = fields.phone_enc
    existing.email_enc = fields.email_enc
    existing.source = fields.source
    await session.flush()
    return existing


async def bulk_upsert(session: AsyncSession, fields_list: list[LeadFields]) -> int:
    """Gebündeltes idempotentes Upsert vieler Kontakte in EINEM Statement.

    Nutzt ``INSERT ... ON CONFLICT (hubspot_contact_id) DO UPDATE`` (PostgreSQL in
    Prod, SQLite in Tests). Drastisch weniger DB-Roundtrips als Einzel-Upserts —
    wichtig für den Backfill (zehntausende Kontakte). Gibt die Anzahl der Zeilen
    im Batch zurück.
    """
    if not fields_list:
        return 0
    rows = [
        {
            "hubspot_contact_id": f.hubspot_contact_id,
            "phone_hash": f.phone_hash,
            "email_hash": f.email_hash,
            "phone_enc": f.phone_enc,
            "email_enc": f.email_enc,
            "source": f.source,
        }
        for f in fields_list
    ]
    dialect = session.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    stmt = insert(LeadHash).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["hubspot_contact_id"],
        set_={
            "phone_hash": stmt.excluded.phone_hash,
            "email_hash": stmt.excluded.email_hash,
            "phone_enc": stmt.excluded.phone_enc,
            "email_enc": stmt.excluded.email_enc,
            "source": stmt.excluded.source,
            "updated_at": func.now(),
        },
    )
    await session.execute(stmt)
    return len(rows)


async def delete_by_hubspot_id(
    session: AsyncSession, hubspot_contact_id: str
) -> bool:
    """Eintrag entfernen. Gibt ``True`` zurück, wenn etwas gelöscht wurde."""
    result = await session.execute(
        delete(LeadHash).where(LeadHash.hubspot_contact_id == hubspot_contact_id)
    )
    return bool(result.rowcount)
