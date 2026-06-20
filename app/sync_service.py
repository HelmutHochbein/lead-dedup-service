"""Gemeinsame Logik für HubSpot-Sync und Backfill.

``build_lead_fields`` ist die EINZIGE Stelle, die einen HubSpot-Kontakt in
normalisierte Hashes + verschlüsselten Klartext übersetzt — identisch für
Echtzeit-Sync und Initial-Load.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from app import crypto
from app.logging_conf import get_logger
from app.normalize import normalize_email, normalize_phone, sha1_hex
from app.repository import LeadFields, delete_by_hubspot_id, upsert_contact
from app.schemas import HubSpotEvent

logger = get_logger("sync")

_DELETION = "contact.deletion"


def build_lead_fields(
    contact_id: int | str,
    phone: str | None,
    email: str | None,
    source: str,
) -> LeadFields | None:
    """Kontaktdaten → LeadFields. ``None``, wenn weder Telefon noch E-Mail gültig.

    Zentrale Normalisierung + SHA1 für Lookup, Fernet-Encrypt des normalisierten
    Klartexts für die spätere 409-Ausgabe.
    """
    norm_phone = normalize_phone(phone)
    norm_email = normalize_email(email)
    phone_hash = sha1_hex(norm_phone) if norm_phone else None
    email_hash = sha1_hex(norm_email) if norm_email else None
    if phone_hash is None and email_hash is None:
        return None
    return LeadFields(
        hubspot_contact_id=str(contact_id),
        phone_hash=phone_hash,
        email_hash=email_hash,
        phone_enc=crypto.encrypt(norm_phone) if norm_phone else None,
        email_enc=crypto.encrypt(norm_email) if norm_email else None,
        source=source,
    )


async def apply_contact(
    session: AsyncSession,
    contact_id: int | str,
    phone: str | None,
    email: str | None,
    source: str,
) -> None:
    fields = build_lead_fields(contact_id, phone, email, source)
    if fields is None:
        logger.info("contact %s ohne gültiges Telefon/E-Mail — übersprungen", contact_id)
        return
    await upsert_contact(session, fields)


async def _process_one(session: AsyncSession, client, event: HubSpotEvent) -> None:
    if event.object_id is None:
        logger.warning("hubspot event ohne objectId — übersprungen")
        return

    if event.subscription_type == _DELETION:
        deleted = await delete_by_hubspot_id(session, str(event.object_id))
        logger.info("contact %s deletion (deleted=%s)", event.object_id, deleted)
        return

    # creation / propertyChange: aktuellen Kontakt nachladen (Payload unzuverlässig).
    props = await client.get_contact(event.object_id)
    if props is None:
        logger.info("contact %s nicht (mehr) in HubSpot gefunden", event.object_id)
        return
    await apply_contact(
        session,
        event.object_id,
        props.get("phone"),
        props.get("email"),
        source="hubspot_sync",
    )


async def process_events(
    events: list[HubSpotEvent],
    sessionmaker: async_sessionmaker[AsyncSession],
    client,
) -> None:
    """Background-Verarbeitung der Webhook-Events. Fehler pro Event isoliert."""
    async with client:
        async with sessionmaker() as session:
            for event in events:
                try:
                    await _process_one(session, client, event)
                except Exception:  # noqa: BLE001 - ein Event darf den Rest nicht killen
                    logger.exception(
                        "Fehler beim Verarbeiten von Event type=%s objectId=%s",
                        event.subscription_type,
                        event.object_id,
                    )
            await session.commit()
