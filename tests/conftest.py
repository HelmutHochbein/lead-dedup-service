"""Pytest-Fixtures.

Setzt vor dem Import von ``app.config`` die nötigen ENV-Variablen und stellt eine
in-memory-SQLite-DB (aiosqlite) + einen httpx-ASGI-Client bereit. Kein Postgres /
Docker nötig.
"""

from __future__ import annotations

import os

from cryptography.fernet import Fernet

# ENV MUSS vor dem ersten Import von app.config gesetzt sein (get_settings cached).
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("DAA_WEBHOOK_SECRET", "test-daa-secret")
os.environ.setdefault("HUBSPOT_CLIENT_SECRET", "test-hubspot-client-secret")
os.environ.setdefault("HUBSPOT_ACCESS_TOKEN", "test-access-token")
os.environ.setdefault("HUBSPOT_WEBHOOK_BASE_URL", "https://svc.example.com")
os.environ.setdefault("FERNET_KEY", Fernet.generate_key().decode())

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.models import Base  # noqa: E402

TEST_BASE_URL = "https://svc.example.com"


@pytest_asyncio.fixture
async def db_sessionmaker():
    """Frische in-memory-SQLite pro Test (StaticPool hält die Connection)."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    yield maker
    await engine.dispose()


@pytest_asyncio.fixture
async def session(db_sessionmaker):
    async with db_sessionmaker() as s:
        yield s


@pytest_asyncio.fixture
async def client(db_sessionmaker):
    """httpx-Client gegen die FastAPI-App mit DB-Override auf die Test-DB.

    Überschreibt sowohl die Request-Session (get_session) als auch den
    Sessionmaker für Background-Tasks (get_db_sessionmaker).
    """
    from app.db import get_db_sessionmaker, get_session
    from app.main import app

    async def override_get_session():
        async with db_sessionmaker() as s:
            yield s

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_db_sessionmaker] = lambda: db_sessionmaker
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url=TEST_BASE_URL) as ac:
        yield ac
    app.dependency_overrides.clear()


class FakeHubSpotClient:
    """Test-Doppel für HubSpotClient (kein HTTP)."""

    def __init__(self, contacts: dict[int, dict | None]):
        self.contacts = contacts

    async def __aenter__(self) -> "FakeHubSpotClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def get_contact(self, contact_id: int | str) -> dict | None:
        return self.contacts.get(int(contact_id))
