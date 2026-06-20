"""GET /health — Health-Check inkl. DB-Connectivity (für Railway)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.logging_conf import get_logger

router = APIRouter(tags=["health"])
logger = get_logger("health")


@router.get("/health")
async def health(session: AsyncSession = Depends(get_session)) -> JSONResponse:
    try:
        await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - bewusst breit für Health-Check
        logger.exception("health check: DB nicht erreichbar")
        return JSONResponse(status_code=503, content={"status": "db_unavailable"})
    return JSONResponse(status_code=200, content={"status": "ok"})
