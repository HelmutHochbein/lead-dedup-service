"""FastAPI-App: Router-Registrierung."""

from __future__ import annotations

from fastapi import FastAPI

from app.logging_conf import configure_logging
from app.routers import daa, health, hubspot

configure_logging()

app = FastAPI(title="Lead Duplicate Check Service", version="0.1.0")
app.include_router(health.router)
app.include_router(daa.router)
app.include_router(hubspot.router)
