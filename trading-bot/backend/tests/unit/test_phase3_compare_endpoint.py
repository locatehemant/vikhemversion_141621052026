"""
Phase 3 tests — backtest comparison endpoint.

Covers:
  - POST /{strategy_id}/backtest/compare
  - Multi-strategy comparison with mocked engine
  - Per-strategy error isolation
  - Strategy not found (404)
  - History vs period-based data fetch
"""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.schemas import (
    BacktestCompareRequest,
    BacktestCompareResponse,
    BacktestCompareItem,
)


def _mock_backtest_result(**overrides):
    """Create a mock BacktestResult with sensible defaults."""
    from app.engines.types import BacktestResult

    defaults = dict(
        total_trades=10,
        winning_trades=6,
        losing_trades=4,
        win_rate=0.6,
        avg_win=250.0,
        avg_loss=-100.0,
        sharpe_ratio=1.2,
        max_drawdown_pct=5.0,
        profit_factor=1.8,
        total_return_pct=12.5,
        expectancy=150.0,
        avg_trade_duration_bars=4.5,
        equity_curve=[100, 105, 110],
        trade_log=[],
    )
    defaults.update(overrides)
    return BacktestResult(**defaults)


def _mock_strategy(user_id: uuid.UUID) -> MagicMock:
    strat = MagicMock()
    strat.id = uuid.uuid4()
    strat.user_id = user_id
    strat.is_deleted = False
    strat.config = {"instrument": "NIFTY", "instruments": ["NIFTY"]}
    return strat


def _mock_db(strategy=None):
    """Create an async mock DB session."""
    db = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalars.return_value.first.return_value = strategy
    db.execute.return_value = result_mock
    return db


def _mock_user(user_id: uuid.UUID | None = None) -> MagicMock:
    user = MagicMock()
    user.id = user_id or uuid.uuid4()
    return user


# ── Happy path ────────────────────────────────────────────────────────────────

class TestCompareBacktestsEndpoint:
    async def test_compare_two_strategies(self):
        from app.api.endpoints.strategies import compare_backtests

        user = _mock_user()
        strat = _mock_strategy(user.id)
        db = _mock_db(strat)

        body = BacktestCompareRequest(
            strategy_types=["ema_cross", "rsi"],
            strategy_params={},
            history=[
                {"datetime": "2024-01-01", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000},
                {"datetime": "2024-01-02", "open": 101, "high": 102, "low": 100, "close": 101, "volume": 1100},
                {"datetime": "2024-01-03", "open": 102, "high": 103, "low": 101, "close": 102, "volume": 1200},
            ],
            backtest_engine="vectorbt",
        )

        bt_result = _mock_backtest_result()
        with patch("app.engines.vectorbt_engine.VectorbtEngine") as MockEngine:
            MockEngine.return_value.run.return_value = bt_result
            response = await compare_backtests(strat.id, body, db, user)

        assert isinstance(response, BacktestCompareResponse)
        assert len(response.results) == 2
        assert response.results[0].strategy_type == "ema_cross"
        assert response.results[1].strategy_type == "rsi"
        assert response.results[0].win_rate == 0.6

    async def test_compare_with_vectorbt_engine_momentum_macd(self):
        from app.api.endpoints.strategies import compare_backtests

        user = _mock_user()
        strat = _mock_strategy(user.id)
        db = _mock_db(strat)

        body = BacktestCompareRequest(
            strategy_types=["momentum", "macd"],
            strategy_params={},
            history=[
                {"datetime": "2024-01-01", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000},
                {"datetime": "2024-01-02", "open": 101, "high": 102, "low": 100, "close": 101, "volume": 1100},
            ],
            backtest_engine="vectorbt",
        )

        bt_result = _mock_backtest_result()
        with patch("app.engines.vectorbt_engine.VectorbtEngine") as MockEngine:
            MockEngine.return_value.run.return_value = bt_result
            response = await compare_backtests(strat.id, body, db, user)

        assert len(response.results) == 2
        for item in response.results:
            assert item.error is None

    async def test_compare_isolates_per_strategy_errors(self):
        """If one strategy fails, others still return results."""
        from app.api.endpoints.strategies import compare_backtests

        user = _mock_user()
        strat = _mock_strategy(user.id)
        db = _mock_db(strat)

        body = BacktestCompareRequest(
            strategy_types=["ema_cross", "breakout"],
            strategy_params={},
            history=[
                {"datetime": "2024-01-01", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000},
                {"datetime": "2024-01-02", "open": 101, "high": 102, "low": 100, "close": 101, "volume": 1100},
            ],
            backtest_engine="vectorbt",
        )

        call_count = [0]
        def side_effect(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                raise RuntimeError("boom")
            return _mock_backtest_result()

        with patch("app.engines.vectorbt_engine.VectorbtEngine") as MockEngine:
            MockEngine.return_value.run.side_effect = side_effect
            response = await compare_backtests(strat.id, body, db, user)

        assert len(response.results) == 2
        assert response.results[0].error is not None
        assert "boom" in response.results[0].error
        assert response.results[1].error is None


# ── Error paths ───────────────────────────────────────────────────────────────

class TestCompareBacktestsErrors:
    async def test_strategy_not_found_raises_404(self):
        from app.api.endpoints.strategies import compare_backtests

        user = _mock_user()
        db = _mock_db(strategy=None)

        body = BacktestCompareRequest(
            strategy_types=["ema_cross", "rsi"],
            strategy_params={},
            history=[
                {"datetime": "2024-01-01", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000},
            ],
        )

        with pytest.raises(HTTPException) as exc_info:
            await compare_backtests(uuid.uuid4(), body, db, user)
        assert exc_info.value.status_code == 404

    async def test_data_fetch_failure_raises_400(self):
        from app.api.endpoints.strategies import compare_backtests

        user = _mock_user()
        strat = _mock_strategy(user.id)
        db = _mock_db(strat)

        body = BacktestCompareRequest(
            strategy_types=["ema_cross", "rsi"],
            strategy_params={},
            # No history → must fetch from historical_router
            period="6mo",
            backtest_engine="vectorbt",
        )

        with patch(
            "app.data.historical_router.fetch_historical_ohlcv",
            side_effect=ValueError("No data"),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await compare_backtests(strat.id, body, db, user)
            assert exc_info.value.status_code == 400


# ── Schema validation ─────────────────────────────────────────────────────────

class TestCompareSchemas:
    def test_min_strategy_types_validation(self):
        """Must provide at least 2 strategy types."""
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            BacktestCompareRequest(strategy_types=["ema_cross"])

    def test_max_strategy_types_validation(self):
        """Must provide at most 8 strategy types."""
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            BacktestCompareRequest(
                strategy_types=["ema_cross", "rsi", "breakout", "momentum",
                                "macd", "options_selling", "ema_crossover",
                                "rsi_mean_reversion", "donchian_breakout"]
            )

    def test_valid_compare_request(self):
        req = BacktestCompareRequest(
            strategy_types=["ema_cross", "momentum", "macd"],
            strategy_params={"instrument": "TCS"},
        )
        assert len(req.strategy_types) == 3
        assert req.initial_cash == 1_000_000.0

    def test_compare_item_with_error(self):
        item = BacktestCompareItem(
            strategy_type="ema_cross",
            total_trades=0, win_rate=0, sharpe_ratio=0,
            max_drawdown_pct=0, profit_factor=0, total_return_pct=0,
            expectancy=0, avg_trade_duration_bars=0,
            error="engine failed",
        )
        assert item.error == "engine failed"

    def test_compare_item_without_error(self):
        item = BacktestCompareItem(
            strategy_type="rsi",
            total_trades=10, win_rate=0.6, sharpe_ratio=1.2,
            max_drawdown_pct=5.0, profit_factor=1.8, total_return_pct=12.5,
            expectancy=150.0, avg_trade_duration_bars=4.5,
        )
        assert item.error is None
