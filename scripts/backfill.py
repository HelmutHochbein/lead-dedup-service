"""Einmaliger Initial-Load aller bestehenden HubSpot-Kontakte in ``lead_hashes``.

- Paginierung über die HubSpot CRM API (after-Cursor), 429-Backoff (im Client).
- Nur Kontakte mit phone und/oder email (``apply_contact`` überspringt den Rest).
- Dieselbe Normalisierungs-/Hash-/Crypt-Logik wie der Sync (``app.sync_service``).
- Idempotent & wiederaufnehmbar: Upsert über ``hubspot_contact_id``.

Aufruf:  uv run python -m scripts.backfill
"""

from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import get_sessionmaker
from app.hubspot_client import HubSpotClient
from app.logging_conf import get_logger
from app.repository import bulk_upsert
from app.sync_service import build_lead_fields

logger = get_logger("backfill")


async def run_backfill(
    client: HubSpotClient,
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    batch_size: int = 500,
) -> int:
    """Lädt alle Kontakte und upsertet sie gebündelt.

    Nur Kontakte mit Telefon und/oder E-Mail landen in der Tabelle (Rest wird
    übersprungen). Gebündelte Bulk-Upserts pro ``batch_size`` Kontakten →
    wenige DB-Roundtrips. Idempotent über ``hubspot_contact_id``. Gibt die Anzahl
    gesehener Kontakte zurück.
    """
    seen = 0
    upserted = 0
    batch: list = []
    async with client:
        async with sessionmaker() as session:
            async for result in client.iter_contacts():
                contact_id = result.get("id")
                props = result.get("properties", {}) or {}
                if contact_id is None:
                    continue
                seen += 1
                fields = build_lead_fields(
                    contact_id,
                    props.get("phone"),
                    props.get("email"),
                    source="hubspot_backfill",
                )
                if fields is None:
                    continue
                batch.append(fields)
                if len(batch) >= batch_size:
                    upserted += await bulk_upsert(session, batch)
                    await session.commit()
                    batch.clear()
                    logger.info(
                        "backfill progress: %d gesehen, %d gespeichert", seen, upserted
                    )
            if batch:
                upserted += await bulk_upsert(session, batch)
                await session.commit()
    logger.info(
        "backfill abgeschlossen: %d gesehen, %d gespeichert", seen, upserted
    )
    return seen


def main() -> None:
    asyncio.run(run_backfill(HubSpotClient(), get_sessionmaker()))


if __name__ == "__main__":
    main()
