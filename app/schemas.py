"""Pydantic-v2-Modelle für Requests/Responses."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class DaaCheckRequest(BaseModel):
    """DAA sendet SHA1-Hashes (nicht Klartext). Felder einzeln optional."""

    phone: str | None = None  # SHA1-hex des normalisierten Telefons
    email: str | None = None  # SHA1-hex der normalisierten E-Mail


class DaaDuplicateResponse(BaseModel):
    """409-Body: entschlüsselte Originalwerte der matchenden Felder."""

    model_config = ConfigDict(extra="forbid")

    phone: str | None = None
    email: str | None = None


class HubSpotEvent(BaseModel):
    """Ein einzelnes HubSpot-Webhook-Event (Payload ist eine Liste davon)."""

    model_config = ConfigDict(extra="ignore")

    subscription_type: str = Field(alias="subscriptionType")
    object_id: int | None = Field(default=None, alias="objectId")
    property_name: str | None = Field(default=None, alias="propertyName")
