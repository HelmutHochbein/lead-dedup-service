"""initial: lead_hashes

Revision ID: 0001
Revises:
Create Date: 2026-06-02
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lead_hashes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phone_hash", sa.String(length=40), nullable=True),
        sa.Column("email_hash", sa.String(length=40), nullable=True),
        sa.Column("phone_enc", sa.String(), nullable=True),
        sa.Column("email_enc", sa.String(), nullable=True),
        sa.Column("hubspot_contact_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False, server_default="hubspot"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    # Lookup-Indizes (Hash-Spalten) + Dedupe-Constraint auf der HubSpot-ID.
    op.create_index("ix_lead_hashes_phone_hash", "lead_hashes", ["phone_hash"])
    op.create_index("ix_lead_hashes_email_hash", "lead_hashes", ["email_hash"])
    op.create_index(
        "ix_lead_hashes_hubspot_contact_id",
        "lead_hashes",
        ["hubspot_contact_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_lead_hashes_hubspot_contact_id", table_name="lead_hashes")
    op.drop_index("ix_lead_hashes_email_hash", table_name="lead_hashes")
    op.drop_index("ix_lead_hashes_phone_hash", table_name="lead_hashes")
    op.drop_table("lead_hashes")
