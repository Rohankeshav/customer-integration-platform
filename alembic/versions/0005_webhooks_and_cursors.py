"""Create processed_events and sync_cursors.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "processed_events",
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
        sa.Column("event_id", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "connection_id", "event_id", name="uq_processed_events_connection_event"
        ),
    )
    op.create_index("ix_processed_events_tenant_id", "processed_events", ["tenant_id"])
    op.create_index("ix_processed_events_connection_id", "processed_events", ["connection_id"])

    op.create_table(
        "sync_cursors",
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
        sa.Column("cursor", sa.String(length=255), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("connection_id", name="uq_sync_cursors_connection_id"),
    )
    op.create_index("ix_sync_cursors_tenant_id", "sync_cursors", ["tenant_id"])
    op.create_index("ix_sync_cursors_connection_id", "sync_cursors", ["connection_id"])


def downgrade() -> None:
    op.drop_index("ix_sync_cursors_connection_id", table_name="sync_cursors")
    op.drop_index("ix_sync_cursors_tenant_id", table_name="sync_cursors")
    op.drop_table("sync_cursors")
    op.drop_index("ix_processed_events_connection_id", table_name="processed_events")
    op.drop_index("ix_processed_events_tenant_id", table_name="processed_events")
    op.drop_table("processed_events")
