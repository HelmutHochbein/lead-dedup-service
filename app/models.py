"""SQLAlchemy-Modell der Lookup-Tabelle ``lead_hashes``."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class LeadHash(Base):
    __tablename__ = "lead_hashes"

    id: Mapped[int] = mapped_column(primary_key=True)

    # Lookup-Spalten (indexiert). SHA1 = 40 hex-Zeichen.
    phone_hash: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    email_hash: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)

    # Fernet-verschlüsselter Klartext (nur für 409-Output). NICHT durchsuchbar.
    phone_enc: Mapped[str | None] = mapped_column(String, nullable=True)
    email_enc: Mapped[str | None] = mapped_column(String, nullable=True)

    # Für gezieltes Upsert/Delete bei Sync-Events; dedupe-Schlüssel.
    hubspot_contact_id: Mapped[str] = mapped_column(
        String, unique=True, index=True, nullable=False
    )

    source: Mapped[str] = mapped_column(String, nullable=False, default="hubspot")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
