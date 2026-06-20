"""POST /daa/check-duplicate — synchroner, latenzkritischer Dubletten-Check.

Reiner lokaler DB-Lookup über die indexierten Hash-Spalten (keine externen Calls).
"""

from __future__ import annotations

import json
import time

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import crypto
from app.config import get_settings
from app.db import get_session
from app.logging_conf import get_logger
from app.repository import find_by_email_hash, find_by_phone_hash
from app.schemas import DaaCheckRequest
from app.security import verify_daa_signature

router = APIRouter(tags=["daa"])
logger = get_logger("daa")


@router.post("/daa/check-duplicate")
async def check_duplicate(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> Response:
    start = time.perf_counter()
    settings = get_settings()

    # 1. Signatur über den ROHEN Body verifizieren — nur wenn ein Secret konfiguriert
    #    ist. Bei DAA ist das Secret optional; ohne Secret sendet DAA keine Signatur.
    raw_body = await request.body()
    if settings.daa_webhook_secret:
        if not verify_daa_signature(
            raw_body,
            request.headers.get("X-DAA-Signature"),
            secret=settings.daa_webhook_secret,
        ):
            logger.warning("daa check rejected: invalid signature")
            return JSONResponse(
                status_code=401, content={"detail": "invalid signature"}
            )
    else:
        logger.warning(
            "DAA_WEBHOOK_SECRET nicht gesetzt — Signaturprüfung deaktiviert, "
            "Endpoint ungeschützt"
        )

    # 2. Body parsen (Hashes, nicht Klartext). Robust bei fehlenden Feldern.
    try:
        payload = DaaCheckRequest.model_validate_json(raw_body or b"{}")
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": "invalid body"})

    phone_hash = (payload.phone or "").strip() or None
    email_hash = (payload.email or "").strip() or None

    # 3. Lookup nur über die Hash-Spalten.
    phone_match = (
        await find_by_phone_hash(session, phone_hash) if phone_hash else None
    )
    email_match = (
        await find_by_email_hash(session, email_hash) if email_hash else None
    )

    # 4./5. Match-Logik: phone ODER email → Duplikat (konservativ).
    result: dict[str, str] = {}
    matched_fields: list[str] = []
    if phone_match is not None and phone_match.phone_enc:
        result["phone"] = crypto.decrypt(phone_match.phone_enc)
        matched_fields.append("phone")
    if email_match is not None and email_match.email_enc:
        result["email"] = crypto.decrypt(email_match.email_enc)
        matched_fields.append("email")

    is_duplicate = bool(phone_match or email_match)
    status_code = 409 if is_duplicate else 200
    elapsed = time.perf_counter() - start

    _log_latency(
        matched="+".join(matched_fields) if matched_fields else "none",
        is_duplicate=is_duplicate,
        elapsed=elapsed,
        settings=settings,
    )

    if is_duplicate:
        return JSONResponse(status_code=409, content=result)
    return JSONResponse(status_code=200, content={"status": "ok"})


def _log_latency(*, matched: str, is_duplicate: bool, elapsed: float, settings) -> None:
    msg = (
        "daa check result=%s matched=%s latency_ms=%.1f"
        % ("duplicate" if is_duplicate else "unknown", matched, elapsed * 1000)
    )
    if elapsed >= settings.daa_latency_warn_seconds:
        logger.warning("%s (near %ss timeout)", msg, settings.daa_latency_timeout_seconds)
    else:
        logger.info(msg)
