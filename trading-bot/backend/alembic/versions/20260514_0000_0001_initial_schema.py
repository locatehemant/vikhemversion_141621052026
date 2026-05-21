"""Initial schema — baseline from existing init.sql + ORM models.

Revision ID: 0001
Revises: None
Create Date: 2026-05-14 00:00:00.000000+00:00

This migration represents the existing database schema. Since the database
was bootstrapped via docker/postgres/init.sql, run `alembic stamp head` on
existing deployments to mark this as already applied.

For fresh deployments, this migration creates all tables from scratch.
"""
from __future__ import annotations
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Users
    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("username", sa.String(50), unique=True, nullable=False),
        sa.Column("email", sa.String(255), unique=True, nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("totp_secret_enc", sa.String(512), nullable=True),
        sa.Column("role", sa.String(20), nullable=False, server_default="trader"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Portfolios
    op.create_table(
        "portfolios",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Wallets
    op.create_table(
        "wallets",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("portfolio_id", UUID(as_uuid=True), sa.ForeignKey("portfolios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(100), nullable=False, server_default="My Wallet"),
        sa.Column("wallet_type", sa.String(10), nullable=False),
        sa.Column("currency", sa.String(10), nullable=False, server_default="INR"),
        sa.Column("balance", sa.Numeric(20, 4), nullable=False, server_default="0"),
        sa.Column("initial_balance", sa.Numeric(20, 4), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Strategies
    op.create_table(
        "strategies",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("portfolio_id", UUID(as_uuid=True), sa.ForeignKey("portfolios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("config", JSONB, nullable=False, server_default="{}"),
        sa.Column("automation_mode", sa.String(10), nullable=False, server_default="semi"),
        sa.Column("wallet_type", sa.String(10), nullable=False, server_default="paper"),
        sa.Column("position_sizing_method", sa.String(20), nullable=False, server_default="kelly"),
        sa.Column("broker_type", sa.String(10), nullable=False, server_default="auto"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("celery_task_id", sa.String(255), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_strategies_user_id", "strategies", ["user_id"])

    # Signals
    op.create_table(
        "signals",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("strategy_id", UUID(as_uuid=True), sa.ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("instrument", sa.String(50), nullable=False),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("entry", sa.Numeric(20, 4), nullable=False),
        sa.Column("stop_loss", sa.Numeric(20, 4), nullable=False),
        sa.Column("target", sa.Numeric(20, 4), nullable=False),
        sa.Column("rr_ratio", sa.Numeric(6, 2), nullable=False),
        sa.Column("confidence_score", sa.Integer(), nullable=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("guiding_factors", JSONB, nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("block_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_signals_strategy_id", "signals", ["strategy_id"])
    op.create_index("ix_signals_active_expiry", "signals", ["status", "valid_until"])

    # Trades
    op.create_table(
        "trades",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("strategy_id", UUID(as_uuid=True), sa.ForeignKey("strategies.id"), nullable=True),
        sa.Column("signal_id", UUID(as_uuid=True), sa.ForeignKey("signals.id"), nullable=True),
        sa.Column("instrument", sa.String(50), nullable=False),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("entry_price", sa.Numeric(20, 4), nullable=False),
        sa.Column("exit_price", sa.Numeric(20, 4), nullable=True),
        sa.Column("stop_loss", sa.Numeric(20, 4), nullable=False),
        sa.Column("target", sa.Numeric(20, 4), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("wallet_type", sa.String(10), nullable=False),
        sa.Column("broker_order_id", sa.String(100), nullable=True),
        sa.Column("broker_name", sa.String(20), nullable=True),
        sa.Column("pnl", sa.Numeric(20, 4), nullable=True),
        sa.Column("slippage", sa.Numeric(20, 4), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_trades_user_id_status", "trades", ["user_id", "status"])

    # Events (market events)
    op.create_table(
        "events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("impact", sa.String(10), nullable=False, server_default="medium"),
        sa.Column("instrument", sa.String(50), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Audit log
    op.create_table(
        "audit_log",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_audit_log_user_event", "audit_log", ["user_id", "event_type"])


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_table("events")
    op.drop_table("trades")
    op.drop_table("signals")
    op.drop_table("strategies")
    op.drop_table("wallets")
    op.drop_table("portfolios")
    op.drop_table("users")
