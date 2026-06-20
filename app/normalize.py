"""Zentrale Normalisierungs- und Hash-Logik.

KRITISCH: Diese Funktionen sind die EINZIGE Stelle, an der Telefon/E-Mail
normalisiert und gehasht werden. Sie werden vom HubSpot-Sync, vom Backfill und
(konzeptionell) vom DAA-Check identisch verwendet. Der Hash matcht nur, wenn die
Normalisierung exakt der von DAA entspricht — daher EINE Quelle der Wahrheit.

Annahme über DAA (siehe docs/DSGVO.md): DAA normalisiert Telefon nach E.164
(Region DE) und E-Mail per trim+lowercase, bevor SHA1 gebildet wird.
"""

from __future__ import annotations

import hashlib

import phonenumbers

DEFAULT_REGION = "DE"


def sha1_hex(value: str) -> str:
    """SHA1 als lowercase hex über die UTF-8-Bytes des Strings."""
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def normalize_phone(raw: str | None) -> str | None:
    """Telefonnummer nach E.164 normalisieren (Default-Region DE).

    Gibt den E.164-String zurück (z. B. ``+4917612345678``) oder ``None``, wenn
    der Wert leer oder keine gültige Telefonnummer ist.
    """
    if raw is None:
        return None
    raw = raw.strip()
    if not raw:
        return None
    try:
        parsed = phonenumbers.parse(raw, DEFAULT_REGION)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(parsed):
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def normalize_email(raw: str | None) -> str | None:
    """E-Mail normalisieren: trim + lowercase. ``None`` bei leerem Wert."""
    if raw is None:
        return None
    normalized = raw.strip().lower()
    return normalized or None


def hash_phone(raw: str | None) -> str | None:
    """Normalisierte Telefonnummer als SHA1-hex, oder ``None``."""
    normalized = normalize_phone(raw)
    return sha1_hex(normalized) if normalized is not None else None


def hash_email(raw: str | None) -> str | None:
    """Normalisierte E-Mail als SHA1-hex, oder ``None``."""
    normalized = normalize_email(raw)
    return sha1_hex(normalized) if normalized is not None else None
