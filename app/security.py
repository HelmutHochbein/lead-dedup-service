"""Signaturprüfung für eingehende Webhooks.

WICHTIG: Immer über den ROHEN Request-Body verifizieren (nie über re-serialisiertes
JSON). Beide Verifikationen sind konstant-zeit (``hmac.compare_digest``).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time

from app.config import get_settings


# --- DAA: HMAC-SHA1 über Raw Body ------------------------------------------------


def compute_daa_signature(secret: str, raw_body: bytes) -> str:
    """HMAC-SHA1 (lowercase hex) über den rohen Body."""
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha1).hexdigest()


def verify_daa_signature(
    raw_body: bytes,
    signature_header: str | None,
    *,
    secret: str | None = None,
) -> bool:
    if not signature_header:
        return False
    secret = secret if secret is not None else get_settings().daa_webhook_secret
    expected = compute_daa_signature(secret, raw_body)
    provided = signature_header.strip().lower()
    return hmac.compare_digest(expected, provided)


# --- HubSpot: Signature v3 (HMAC-SHA256, base64) ---------------------------------


def compute_hubspot_v3_signature(
    secret: str,
    method: str,
    uri: str,
    raw_body: bytes,
    timestamp: str,
) -> str:
    """v3 = base64(HMAC-SHA256(secret, method + uri + body + timestamp))."""
    base = method.encode("utf-8") + uri.encode("utf-8") + raw_body + timestamp.encode(
        "utf-8"
    )
    digest = hmac.new(secret.encode("utf-8"), base, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def verify_hubspot_signature_v3(
    method: str,
    uri: str,
    raw_body: bytes,
    timestamp_header: str | None,
    signature_header: str | None,
    *,
    secret: str | None = None,
    now_ms: int | None = None,
    max_age_seconds: int | None = None,
) -> bool:
    if not signature_header or not timestamp_header:
        return False
    settings = get_settings()
    secret = secret if secret is not None else settings.hubspot_client_secret
    max_age = (
        max_age_seconds
        if max_age_seconds is not None
        else settings.hubspot_signature_max_age_seconds
    )
    # Replay-Schutz: HubSpot-Timestamp ist in Millisekunden.
    try:
        ts_ms = int(timestamp_header)
    except (TypeError, ValueError):
        return False
    now = now_ms if now_ms is not None else int(time.time() * 1000)
    if abs(now - ts_ms) > max_age * 1000:
        return False
    expected = compute_hubspot_v3_signature(
        secret, method, uri, raw_body, timestamp_header
    )
    return hmac.compare_digest(expected, signature_header)
