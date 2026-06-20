"""POST /hubspot/contact-sync — Echtzeit-Sync von HubSpot.

Signatur synchron prüfen → SOFORT 200 → Enrichment + Upsert im Background, damit
HubSpot keine Retries auslöst.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import get_settings
from app.db import get_db_sessionmaker
from app.hubspot_client import HubSpotClient
from app.logging_conf import get_logger
from app.schemas import HubSpotEvent
from app.security import verify_hubspot_signature_v3
from app.sync_service import process_events

router = APIRouter(tags=["hubspot"])
logger = get_logger("hubspot")


def get_hubspot_client() -> HubSpotClient:
    """FastAPI-Dependency: HubSpot-Client (in Tests überschreibbar)."""
    return HubSpotClient()


def _reconstruct_uri(request: Request) -> str:
    """Volle URL, wie HubSpot sie beim Signieren benutzt hat.

    Hinter dem Railway-Proxy ist die intern gesehene URL falsch — daher bevorzugt
    die konfigurierte Basis-URL, sonst X-Forwarded-Header.
    """
    settings = get_settings()
    path = request.url.path
    query = request.url.query
    if settings.hubspot_webhook_base_url:
        uri = settings.hubspot_webhook_base_url.rstrip("/") + path
    else:
        proto = request.headers.get("X-Forwarded-Proto", request.url.scheme)
        host = request.headers.get("X-Forwarded-Host", request.url.netloc)
        uri = f"{proto}://{host}{path}"
    if query:
        uri = f"{uri}?{query}"
    return uri


@router.post("/hubspot/contact-sync")
async def contact_sync(
    request: Request,
    background_tasks: BackgroundTasks,
    sessionmaker: async_sessionmaker[AsyncSession] = Depends(get_db_sessionmaker),
    client: HubSpotClient = Depends(get_hubspot_client),
) -> JSONResponse:
    raw_body = await request.body()
    uri = _reconstruct_uri(request)
    if not verify_hubspot_signature_v3(
        "POST",
        uri,
        raw_body,
        request.headers.get("X-HubSpot-Request-Timestamp"),
        request.headers.get("X-HubSpot-Signature-v3"),
    ):
        logger.warning("hubspot sync rejected: invalid signature")
        return JSONResponse(status_code=401, content={"detail": "invalid signature"})

    try:
        payload = json.loads(raw_body or b"[]")
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": "invalid body"})
    if not isinstance(payload, list):
        payload = [payload]

    events: list[HubSpotEvent] = []
    for item in payload:
        try:
            events.append(HubSpotEvent.model_validate(item))
        except Exception:  # noqa: BLE001
            logger.warning("hubspot event unparsebar — übersprungen")

    # Schnelles 200; Verarbeitung nicht-blockierend.
    background_tasks.add_task(process_events, events, sessionmaker, client)
    return JSONResponse(status_code=200, content={"status": "accepted"})
