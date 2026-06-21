# Lead Duplicate Check Service

A FastAPI microservice that acts as a **synchronous duplicate-detection endpoint** for an external lead provider. Before selling a lead, the provider sends a webhook containing hashed contact data. This service responds with `200 OK` (unknown lead) or `409 Conflict` (duplicate detected) — within a hard **40-second SLA**.

## Problem → Solution → Result

Lead providers sell the same contact to multiple buyers. This service prevents paying for duplicates by maintaining a lightning-fast local lookup table, kept in sync with HubSpot in real time. Because the check must complete in under 40 seconds or the provider sells the lead anyway, every lookup is a pure local DB hit — no external API calls on the hot path.

## Architecture

```
┌─────────────────┐   POST /check-duplicate        ┌──────────────────────┐
│  Lead Provider  │ ── SHA1(phone), SHA1(email) ──▶ │  FastAPI Service     │
│                 │ ◀── 200 OK / 409 Conflict ────── │                      │
└─────────────────┘                                 │  ┌────────────────┐  │
                                                    │  │  lead_hashes   │  │
┌─────────────────┐   POST /hubspot/contact-sync    │  │  (Postgres)    │  │
│    HubSpot      │ ── create / update / delete ──▶ │  │  phone_hash ◀──┼── lookup
│  (Source of     │                                 │  │  email_hash    │  │
│   Truth)        │                                 │  │  phone_enc  ───┼── decrypt on 409
└─────────────────┘                                 │  └────────────────┘  │
         │                                          └──────────────────────┘
         └── scripts/backfill.py  (one-time initial load) ──────────────────▲
```

**Three data flows:**
1. **Sync check** (latency-critical): `POST /check-duplicate` → hash lookup → 200/409
2. **Initial load** (one-time): `scripts/backfill.py` loads all existing HubSpot contacts
3. **Live sync** (real-time): HubSpot webhook → `POST /hubspot/contact-sync` → update table

**GDPR-compliant storage** — no plaintext persisted. Each row stores:
- `phone_hash`, `email_hash`: SHA1 hex, indexed — used exclusively for lookups
- `phone_enc`, `email_enc`: Fernet-encrypted plaintext — decrypted only to return matching values in the 409 body

## Tech Stack

- **Python 3.12** · **FastAPI** · **SQLAlchemy async** (asyncpg)
- **PostgreSQL** with Alembic migrations
- **Fernet** symmetric encryption (`cryptography` library)
- **HMAC-SHA1** webhook signature verification
- **Docker** · **Railway** deployment
- **HubSpot API** (CRM sync via private app)
- **pytest** with SQLite in-memory for tests (no Docker needed for CI)

## Local Setup

```bash
uv sync
cp .env.example .env   # fill in your values
uv run pytest          # run tests
uv run uvicorn app.main:app --reload
```

`GET /health` must return `200`.

### Generate a Fernet key

```bash
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### Initial HubSpot backfill

```bash
uv run python -m scripts.backfill
```

Idempotent and resumable (upsert on `hubspot_contact_id`).

## Key Design Decisions

- **Hash-only lookup on the hot path** — the 40s timeout makes any external call impossible. The local table exists solely for sub-millisecond hash lookups.
- **Conservative duplicate logic** — phone OR email match → duplicate. Slightly over-blocks, never misses a known contact.
- **Single normalisation source** — `app/normalize.py` is the one place where phone (E.164, region DE) and email (trim + lowercase) normalisation happens. Tested against the lead provider's official example vectors.
- **Fernet is non-deterministic** — encrypted columns cannot be searched; lookups always go through the hash columns.
