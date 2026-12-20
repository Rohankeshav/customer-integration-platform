"""Create mapping_configs, canonical_records, and quarantine_records.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "mapping_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("config", JSON, nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("connection_id", name="uq_mapping_configs_connection_id"),
    )
    op.create_index("ix_mapping_configs_tenant_id", "mapping_configs", ["tenant_id"])
    op.create_index("ix_mapping_configs_connection_id", "mapping_configs", ["connection_id"])

    op.create_table(
        "canonical_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "raw_payload_id",
            sa.Integer(),
            sa.ForeignKey("raw_payloads.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("external_id", sa.String(length=128), nullable=False),
        sa.Column("data", JSON, nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "entity_type",
            "external_id",
            name="uq_canonical_tenant_entity_external",
        ),
    )
    op.create_index("ix_canonical_records_tenant_id", "canonical_records", ["tenant_id"])
    op.create_index("ix_canonical_records_connection_id", "canonical_records", ["connection_id"])
    op.create_index("ix_canonical_records_entity_type", "canonical_records", ["entity_type"])
    op.create_index("ix_canonical_records_external_id", "canonical_records", ["external_id"])

    op.create_table(
        "quarantine_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "raw_payload_id",
            sa.Integer(),
            sa.ForeignKey("raw_payloads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_quarantine_records_tenant_id", "quarantine_records", ["tenant_id"])
    op.create_index("ix_quarantine_records_connection_id", "quarantine_records", ["connection_id"])
    op.create_index(
        "ix_quarantine_records_raw_payload_id", "quarantine_records", ["raw_payload_id"]
    )
    op.create_index("ix_quarantine_records_entity_type", "quarantine_records", ["entity_type"])


def downgrade() -> None:
    op.drop_index("ix_quarantine_records_entity_type", table_name="quarantine_records")
    op.drop_index("ix_quarantine_records_raw_payload_id", table_name="quarantine_records")
    op.drop_index("ix_quarantine_records_connection_id", table_name="quarantine_records")
    op.drop_index("ix_quarantine_records_tenant_id", table_name="quarantine_records")
    op.drop_table("quarantine_records")
    op.drop_index("ix_canonical_records_external_id", table_name="canonical_records")
    op.drop_index("ix_canonical_records_entity_type", table_name="canonical_records")
    op.drop_index("ix_canonical_records_connection_id", table_name="canonical_records")
    op.drop_index("ix_canonical_records_tenant_id", table_name="canonical_records")
    op.drop_table("canonical_records")
    op.drop_index("ix_mapping_configs_connection_id", table_name="mapping_configs")
    op.drop_index("ix_mapping_configs_tenant_id", table_name="mapping_configs")
    op.drop_table("mapping_configs")
