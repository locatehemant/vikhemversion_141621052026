"""add custom_instruments table

Revision ID: 20260518_0001
Revises: 20260514_0000_0001
Create Date: 2026-05-18
"""
from alembic import op
import sqlalchemy as sa

revision = "20260518_0001"
down_revision = "20260514_0000_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "custom_instruments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("symbol", sa.String(50), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("exchange", sa.String(50), nullable=False, server_default="CUSTOM"),
        sa.Column("instrument_type", sa.String(20), nullable=False, server_default="equity"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.UniqueConstraint("user_id", "symbol", name="uq_custom_instruments_user_symbol"),
    )
    op.create_index("ix_custom_instruments_user", "custom_instruments", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_custom_instruments_user")
    op.drop_table("custom_instruments")
