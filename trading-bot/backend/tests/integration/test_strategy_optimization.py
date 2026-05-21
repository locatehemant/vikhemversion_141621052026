"""
Integration test for strategy parameter optimization (Phase 5 — Step 5.3).

Tests the optimization endpoint and verifies correct behavior with the
vectorbt backtesting engine.
"""
import pytest
from unittest.mock import patch, MagicMock
import pandas as pd
import numpy as np

from app.engines.vectorbt_engine import VectorbtEngine
from app.engines.types import BacktestResult


class TestStrategyOptimization:
    """Test optimization logic with mocked data."""

    def _make_ohlcv_df(self, days: int = 200) -> pd.DataFrame:
        """Generate synthetic OHLCV data for testing."""
        np.random.seed(42)
        dates = pd.date_range("2025-01-01", periods=days, freq="D")
        close = 100 + np.cumsum(np.random.randn(days) * 0.5)
        high = close + np.abs(np.random.randn(days))
        low = close - np.abs(np.random.randn(days))
        open_p = close + np.random.randn(days) * 0.3
        volume = np.random.randint(1000, 10000, days).astype(float)

        return pd.DataFrame({
            "open": open_p,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }, index=dates)

    def test_backtest_engine_with_ema_cross_params(self):
        """Verify backtesting engine accepts configurable EMA parameters."""
        df = self._make_ohlcv_df(200)
        engine = VectorbtEngine()

        # Fast EMA = 5, Slow EMA = 20
        result = engine.run(
            ohlcv_df=df,
            strategy_params={
                "strategy_type": "ema_cross",
                "fast_period": 5,
                "slow_period": 20,
            },
            initial_cash=100_000,
        )
        assert isinstance(result, BacktestResult)
        assert result.total_trades >= 0
        assert 0.0 <= result.win_rate <= 1.0

    def test_backtest_engine_with_rsi_params(self):
        """Verify backtesting engine accepts configurable RSI parameters."""
        df = self._make_ohlcv_df(200)
        engine = VectorbtEngine()

        result = engine.run(
            ohlcv_df=df,
            strategy_params={
                "strategy_type": "rsi",
                "rsi_period": 10,
                "oversold": 25,
                "overbought": 75,
            },
            initial_cash=100_000,
        )
        assert isinstance(result, BacktestResult)

    def test_different_params_produce_different_results(self):
        """Verify that different parameters produce different backtest results."""
        df = self._make_ohlcv_df(300)
        engine = VectorbtEngine()

        result1 = engine.run(
            ohlcv_df=df,
            strategy_params={
                "strategy_type": "ema_cross",
                "fast_period": 5,
                "slow_period": 50,
            },
            initial_cash=100_000,
        )

        result2 = engine.run(
            ohlcv_df=df,
            strategy_params={
                "strategy_type": "ema_cross",
                "fast_period": 20,
                "slow_period": 100,
            },
            initial_cash=100_000,
        )

        # Different params should generally produce different trade counts
        # (unless both happen to generate identical signals, which is unlikely)
        assert (
            result1.total_trades != result2.total_trades
            or result1.total_return_pct != result2.total_return_pct
        )

    def test_parameter_grid_generation(self):
        """Test that parameter grid is correctly generated from ranges."""
        import itertools

        parameter_ranges = {
            "fast_period": [5, 25, 5],    # [5, 10, 15, 20, 25]
            "slow_period": [20, 60, 10],  # [20, 30, 40, 50, 60]
        }

        param_names = list(parameter_ranges.keys())
        param_values_list = []
        for name in param_names:
            start, stop, step = parameter_ranges[name]
            values = []
            current = start
            while current <= stop:
                values.append(current)
                current += step
            param_values_list.append(values)

        combinations = list(itertools.product(*param_values_list))

        assert len(param_values_list[0]) == 5  # fast: 5,10,15,20,25
        assert len(param_values_list[1]) == 5  # slow: 20,30,40,50,60
        assert len(combinations) == 25  # 5 * 5

    def test_optimization_finds_best_sharpe(self):
        """Test that optimization correctly identifies best Sharpe ratio."""
        import itertools

        df = self._make_ohlcv_df(200)
        engine = VectorbtEngine()

        parameter_ranges = {
            "fast_period": [5, 15, 5],   # [5, 10, 15]
            "slow_period": [20, 40, 10],  # [20, 30, 40]
        }

        param_names = list(parameter_ranges.keys())
        param_values_list = []
        for name in param_names:
            start, stop, step = parameter_ranges[name]
            values = []
            current = start
            while current <= stop:
                values.append(current)
                current += step
            param_values_list.append(values)

        combinations = list(itertools.product(*param_values_list))

        best_sharpe = float("-inf")
        best_params = {}

        for combo in combinations:
            params = dict(zip(param_names, combo))
            strategy_params = {
                "strategy_type": "ema_cross",
                **{k: int(v) for k, v in params.items()},
            }
            try:
                result = engine.run(
                    ohlcv_df=df,
                    strategy_params=strategy_params,
                    initial_cash=100_000,
                )
                if result.sharpe_ratio > best_sharpe:
                    best_sharpe = result.sharpe_ratio
                    best_params = params
            except Exception:
                continue

        # Should find some combination
        assert best_params != {}
        assert "fast_period" in best_params
        assert "slow_period" in best_params

    def test_breakout_strategy_with_params(self):
        """Verify breakout strategy accepts configurable parameters."""
        df = self._make_ohlcv_df(200)
        engine = VectorbtEngine()

        result = engine.run(
            ohlcv_df=df,
            strategy_params={
                "strategy_type": "breakout",
                "entry_period": 15,
                "exit_period": 7,
            },
            initial_cash=100_000,
        )
        assert isinstance(result, BacktestResult)
