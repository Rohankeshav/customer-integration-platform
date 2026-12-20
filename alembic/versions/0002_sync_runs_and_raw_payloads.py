"""Create sync_runs and raw_payloads tables.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "sync_runs",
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
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("trigger", sa.String(length=32), nullable=False),
        sa.Column("records_fetched", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sync_runs_tenant_id", "sync_runs", ["tenant_id"])
    op.create_index("ix_sync_runs_connection_id", "sync_runs", ["connection_id"])

    op.create_table(
        "raw_payloads",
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
            "sync_run_id",
            sa.Integer(),
            sa.ForeignKey("sync_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("source_record_id", sa.String(length=255), nullable=True),
        sa.Column("payload", JSON, nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_raw_payloads_tenant_id", "raw_payloads", ["tenant_id"])
    op.create_index("ix_raw_payloads_connection_id", "raw_payloads", ["connection_id"])
    op.create_index("ix_raw_payloads_sync_run_id", "raw_payloads", ["sync_run_id"])
    op.create_index("ix_raw_payloads_entity_type", "raw_payloads", ["entity_type"])
    op.create_index("ix_raw_payloads_source_record_id", "raw_payloads", ["source_record_id"])
    op.create_index("ix_raw_payloads_content_sha256", "raw_payloads", ["content_sha256"])


def downgrade() -> None:
    op.drop_index("ix_raw_payloads_content_sha256", table_name="raw_payloads")
    op.drop_index("ix_raw_payloads_source_record_id", table_name="raw_payloads")
    op.drop_index("ix_raw_payloads_entity_type", table_name="raw_payloads")
    op.drop_index("ix_raw_payloads_sync_run_id", table_name="raw_payloads")
    op.drop_index("ix_raw_payloads_connection_id", table_name="raw_payloads")
    op.drop_index("ix_raw_payloads_tenant_id", table_name="raw_payloads")
    op.drop_table("raw_payloads")
    op.drop_index("ix_sync_runs_connection_id", table_name="sync_runs")
    op.drop_index("ix_sync_runs_tenant_id", table_name="sync_runs")
    op.drop_table("sync_runs")
