"""Konfiguration aus Umgebungsvariablen (pydantic-settings).

Secrets liegen ausschließlich in der ENV — nie in DB, Repo oder Logs.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Datenbank (asyncpg in Prod, aiosqlite in Tests)
    database_url: str

    # DAA-Webhook-HMAC-Secret (SHA1 über Raw Body). Bei DAA OPTIONAL: ist es leer,
    # sendet DAA keine X-DAA-Signature und die Prüfung wird übersprungen (der
    # Endpoint ist dann ungeschützt — siehe README/DSGVO, PII-Leak im 409-Pfad).
    daa_webhook_secret: str = ""

    # Fernet-Key (32 url-safe base64 Bytes). KEY-VERLUST = _enc-Werte unbrauchbar.
    fernet_key: str

    # HubSpot: Access Token für Contact-Reads, Client Secret für v3-Signatur.
    hubspot_access_token: str = ""
    hubspot_client_secret: str = ""
    # Basis-URL des Service für die v3-URL-Rekonstruktion (Railway-Proxy).
    hubspot_webhook_base_url: str | None = None
    # HubSpot CRM API Basis.
    hubspot_api_base_url: str = "https://api.hubapi.com"

    log_level: str = "INFO"

    # DAA-Antwort muss < 40 s sein; ab diesem Wert WARNING loggen.
    daa_latency_timeout_seconds: float = 40.0
    daa_latency_warn_seconds: float = 30.0

    # Replay-Schutz für HubSpot-v3 (Timestamp-Window). HubSpot-Timestamp = ms.
    hubspot_signature_max_age_seconds: int = 300

    @field_validator("database_url")
    @classmethod
    def _ensure_async_driver(cls, v: str) -> str:
        """Railway liefert ``postgres(ql)://`` — auf den asyncpg-Treiber heben.

        SQLite-URLs (Tests) bleiben unverändert.
        """
        if v.startswith("postgres://"):
            return "postgresql+asyncpg://" + v[len("postgres://") :]
        if v.startswith("postgresql://"):
            return "postgresql+asyncpg://" + v[len("postgresql://") :]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
