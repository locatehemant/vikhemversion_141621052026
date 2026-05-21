"""Unit tests for portfolio endpoint function bodies (bypassing DI)."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas import (
    PortfolioCreate,
    PortfolioRead,
    PortfolioUpdate,
    PortfolioDetail,
    PortfolioPerformance,
    AssignToPortfolio,
)


# ── Schema validation ────────────────────────────────────────────────────────


def test_portfolio_create_valid():
    p = PortfolioCreate(name="Test", description="Desc")
    assert p.name == "Test"
    assert p.description == "Desc"


def test_portfolio_create_empty_name():
    with pytest.raises(Exception):
        PortfolioCreate(name="")


def test_portfolio_create_long_name():
    with pytest.raises(Exception):
        PortfolioCreate(name="A" * 101)


def test_portfolio_create_no_description():
    p = PortfolioCreate(name="Test")
    assert p.description is None


def test_portfolio_update_partial():
    u = PortfolioUpdate(name="New Name")
    assert u.name == "New Name"
    assert u.description is None
    assert u.is_active is None


def test_portfolio_update_is_active():
    u = PortfolioUpdate(is_active=False)
    assert u.is_active is False


def test_portfolio_update_empty_name():
    with pytest.raises(Exception):
        PortfolioUpdate(name="")


def test_portfolio_read_from_attributes():
    mock = MagicMock()
    mock.id = uuid.uuid4()
    mock.user_id = uuid.uuid4()
    mock.name = "Test"
    mock.description = "Desc"
    mock.is_active = True
    mock.created_at = datetime.now(timezone.utc)
    r = PortfolioRead.model_validate(mock)
    assert r.name == "Test"


def test_portfolio_detail_schema():
    d = PortfolioDetail(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        name="Test",
        description=None,
        is_active=True,
        created_at=datetime.now(timezone.utc),
        strategies=[],
        wallets=[],
        performance=None,
    )
    assert d.strategies == []
    assert d.wallets == []
    assert d.performance is None


def test_portfolio_performance_schema():
    p = PortfolioPerformance(
        total_pnl=1500.50,
        win_rate=0.6,
        total_trades=20,
        winning_trades=12,
        losing_trades=8,
        max_drawdown=0.05,
        daily_pnl=[],
    )
    assert p.total_pnl == 1500.50
    assert p.win_rate == 0.6
    assert p.total_trades == 20
    assert p.winning_trades == 12
    assert p.losing_trades == 8


def test_assign_to_portfolio_schema():
    a = AssignToPortfolio(
        strategy_ids=[uuid.uuid4()],
        wallet_ids=[uuid.uuid4(), uuid.uuid4()],
    )
    assert len(a.strategy_ids) == 1
    assert len(a.wallet_ids) == 2


def test_assign_to_portfolio_empty():
    a = AssignToPortfolio()
    assert a.strategy_ids == []
    assert a.wallet_ids == []


# ── _compute_performance ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_compute_performance_no_strategies():
    from app.api.endpoints.portfolios import _compute_performance

    mock_db = AsyncMock()
    result = await _compute_performance(mock_db, [])
    assert result.total_pnl == 0.0
    assert result.total_trades == 0
    assert result.win_rate == 0.0
    assert result.max_drawdown == 0.0
    assert result.daily_pnl == []


@pytest.mark.asyncio
async def test_compute_performance_with_trades():
    from app.api.endpoints.portfolios import _compute_performance

    mock_db = AsyncMock()

    # Mock aggregate stats
    stats_row = MagicMock()
    stats_row.total = 10
    stats_row.wins = 6
    stats_row.losses = 4
    stats_row.total_pnl = Decimal("1500.00")
    mock_stats_result = MagicMock()
    mock_stats_result.one.return_value = stats_row

    # Mock daily P&L (empty for simplicity)
    mock_daily_result = MagicMock()
    mock_daily_result.all.return_value = []

    # Mock per-strategy breakdown (empty)
    mock_per_strategy_result = MagicMock()
    mock_per_strategy_result.all.return_value = []

    # Mock per-strategy daily P&L (empty)
    mock_strat_daily_result = MagicMock()
    mock_strat_daily_result.all.return_value = []

    mock_db.execute = AsyncMock(side_effect=[mock_stats_result, mock_daily_result, mock_per_strategy_result, mock_strat_daily_result])

    result = await _compute_performance(mock_db, [uuid.uuid4()])
    assert result.total_pnl == 1500.00
    assert result.total_trades == 10
    assert result.winning_trades == 6
    assert result.losing_trades == 4
    assert result.win_rate == 0.6


@pytest.mark.asyncio
async def test_compute_performance_all_losers():
    from app.api.endpoints.portfolios import _compute_performance

    mock_db = AsyncMock()
    stats_row = MagicMock()
    stats_row.total = 5
    stats_row.wins = 0
    stats_row.losses = 5
    stats_row.total_pnl = Decimal("-2500.00")
    mock_stats_result = MagicMock()
    mock_stats_result.one.return_value = stats_row
    mock_daily_result = MagicMock()
    mock_daily_result.all.return_value = []
    mock_per_strategy_result = MagicMock()
    mock_per_strategy_result.all.return_value = []
    mock_strat_daily_result = MagicMock()
    mock_strat_daily_result.all.return_value = []
    mock_db.execute = AsyncMock(side_effect=[mock_stats_result, mock_daily_result, mock_per_strategy_result, mock_strat_daily_result])

    result = await _compute_performance(mock_db, [uuid.uuid4()])
    assert result.total_pnl == -2500.00
    assert result.win_rate == 0.0
    assert result.losing_trades == 5


@pytest.mark.asyncio
async def test_compute_performance_with_daily_pnl():
    from app.api.endpoints.portfolios import _compute_performance

    mock_db = AsyncMock()
    stats_row = MagicMock()
    stats_row.total = 3
    stats_row.wins = 2
    stats_row.losses = 1
    stats_row.total_pnl = Decimal("500.00")
    mock_stats_result = MagicMock()
    mock_stats_result.one.return_value = stats_row

    day1 = MagicMock()
    day1.day = datetime(2024, 1, 1, tzinfo=timezone.utc)
    day1.pnl = Decimal("300.00")

    day2 = MagicMock()
    day2.day = datetime(2024, 1, 2, tzinfo=timezone.utc)
    day2.pnl = Decimal("-100.00")

    day3 = MagicMock()
    day3.day = datetime(2024, 1, 3, tzinfo=timezone.utc)
    day3.pnl = Decimal("300.00")

    mock_daily_result = MagicMock()
    mock_daily_result.all.return_value = [day1, day2, day3]
    mock_per_strategy_result = MagicMock()
    mock_per_strategy_result.all.return_value = []
    mock_strat_daily_result = MagicMock()
    mock_strat_daily_result.all.return_value = []
    mock_db.execute = AsyncMock(side_effect=[mock_stats_result, mock_daily_result, mock_per_strategy_result, mock_strat_daily_result])

    result = await _compute_performance(mock_db, [uuid.uuid4()])
    assert result.total_pnl == 500.00
    assert len(result.daily_pnl) == 3
    # Check drawdown: peak after day1 = 300, dip after day2 = 200, dd = 100/300 ≈ 0.3333
    assert result.max_drawdown > 0
