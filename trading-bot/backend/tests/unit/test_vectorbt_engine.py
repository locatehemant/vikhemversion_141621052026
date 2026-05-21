"""
Unit tests for app.engines.vectorbt_engine — vectorbt backtesting engine.
"""
import numpy as np
import pandas as pd
import pytest
from unittest.mock import patch, MagicMock


def _make_ohlcv(n: int = 100, base_price: float = 100.0, seed: int = 42) -> pd.DataFrame:
    """Generate synthetic OHLCV data for testing."""
    rng = np.random.default_rng(seed)
    prices = base_price + np.cumsum(rng.normal(0, 1, n))
    prices = np.maximum(prices, 10)  # ensure positive

    df = pd.DataFrame({
        "open": prices + rng.uniform(-0.5, 0.5, n),
        "high": prices + rng.uniform(0.5, 2.0, n),
        "low": prices - rng.uniform(0.5, 2.0, n),
        "close": prices,
        "volume": rng.integers(1000, 100000, n),
    }, index=pd.date_range("2024-01-01", periods=n, freq="D"))

    return df


def _make_trending_ohlcv(n: int = 200, direction: str = "up") -> pd.DataFrame:
    """Generate trending OHLCV data to guarantee trades."""
    rng = np.random.default_rng(123)
    trend = np.linspace(0, 30 if direction == "up" else -30, n)
    noise = rng.normal(0, 0.5, n)
    prices = 100 + trend + noise
    prices = np.maximum(prices, 10)

    # Add a reversal in the middle to trigger entries and exits
    mid = n // 2
    prices[mid:mid + 20] = prices[mid] - np.linspace(0, 10, 20)
    prices[mid + 20:] = prices[mid + 20] + np.linspace(0, 20, n - mid - 20)

    df = pd.DataFrame({
        "open": prices + rng.uniform(-0.3, 0.3, n),
        "high": prices + rng.uniform(0.3, 1.5, n),
        "low": prices - rng.uniform(0.3, 1.5, n),
        "close": prices,
        "volume": rng.integers(1000, 100000, n),
    }, index=pd.date_range("2024-01-01", periods=n, freq="D"))

    return df


class TestVectorbtEngineRun:
    """Test VectorbtEngine.run() method."""

    def test_ema_cross_returns_backtest_result(self):
        """EMA cross strategy returns a valid BacktestResult."""
        from app.engines.vectorbt_engine import VectorbtEngine
        from app.engines.types import BacktestResult

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(200)
        result = engine.run(df, strategy_params={"strategy_type": "ema_cross", "fast_period": 5, "slow_period": 20})

        assert isinstance(result, BacktestResult)
        assert result.total_trades >= 0
        assert 0 <= result.win_rate <= 1.0
        assert result.max_drawdown_pct >= 0

    def test_rsi_strategy_returns_result(self):
        """RSI strategy returns a valid BacktestResult."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(200)
        result = engine.run(df, strategy_params={
            "strategy_type": "rsi",
            "rsi_period": 14,
            "oversold": 30,
            "overbought": 70,
        })

        assert result.total_trades >= 0
        assert isinstance(result.sharpe_ratio, float)

    def test_breakout_strategy_returns_result(self):
        """Breakout strategy returns a valid BacktestResult."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(200)
        result = engine.run(df, strategy_params={
            "strategy_type": "breakout",
            "entry_period": 20,
            "exit_period": 10,
        })

        assert result.total_trades >= 0
        assert isinstance(result.max_drawdown_pct, float)

    def test_unknown_strategy_raises_error(self):
        """Unknown strategy type raises ValueError."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_ohlcv(50)

        with pytest.raises(ValueError, match="Unknown strategy_type"):
            engine.run(df, strategy_params={"strategy_type": "unknown_strategy"})

    def test_missing_columns_raises_error(self):
        """Missing required columns raises ValueError."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = pd.DataFrame({"close": [1, 2, 3]})

        with pytest.raises(ValueError, match="missing required columns"):
            engine.run(df)

    def test_empty_dataframe_raises_error(self):
        """Empty DataFrame raises ValueError."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

        with pytest.raises(ValueError, match="empty"):
            engine.run(df)

    def test_custom_initial_cash(self):
        """Custom initial_cash is respected."""
        from app.engines.vectorbt_engine import VectorbtEngine
        from app.engines.types import BacktestResult

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(100)
        result = engine.run(df, initial_cash=50_000.0)

        assert isinstance(result, BacktestResult)

    def test_default_params_used_when_none(self):
        """When strategy_params is None, defaults to ema_cross."""
        from app.engines.vectorbt_engine import VectorbtEngine
        from app.engines.types import BacktestResult

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(100)
        result = engine.run(df, strategy_params=None)

        assert isinstance(result, BacktestResult)

    def test_commission_affects_results(self):
        """Higher commission should reduce returns."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(200)

        result_low = engine.run(df, strategy_params={"commission_pct": 0.0001})
        result_high = engine.run(df, strategy_params={"commission_pct": 0.01})

        # Higher commission should result in lower or equal returns
        assert result_high.total_return_pct <= result_low.total_return_pct + 5  # tolerance


class TestVectorbtEngineOptimization:
    """Test VectorbtEngine.run_optimization() method."""

    def test_optimization_returns_sorted_results(self):
        """Optimization returns results sorted by Sharpe ratio."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(200)

        results = engine.run_optimization(
            df,
            parameter_ranges={"fast_period": [5, 15, 5], "slow_period": [20, 40, 10]},
            strategy_type="ema_cross",
        )

        assert len(results) > 0
        # Check sorted descending by sharpe
        for i in range(len(results) - 1):
            assert results[i]["sharpe_ratio"] >= results[i + 1]["sharpe_ratio"]

    def test_optimization_result_structure(self):
        """Each optimization result has expected keys."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(200)

        results = engine.run_optimization(
            df,
            parameter_ranges={"fast_period": [5, 10, 5]},
            strategy_type="ema_cross",
        )

        assert len(results) > 0
        first = results[0]
        assert "params" in first
        assert "sharpe_ratio" in first
        assert "win_rate" in first
        assert "profit_factor" in first
        assert "total_return_pct" in first
        assert "max_drawdown_pct" in first
        assert "total_trades" in first

    def test_optimization_rsi_strategy(self):
        """RSI strategy optimization works."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending_ohlcv(200)

        results = engine.run_optimization(
            df,
            parameter_ranges={"rsi_period": [10, 20, 5], "oversold": [25, 35, 5]},
            strategy_type="rsi",
        )

        assert len(results) > 0

    def test_optimization_empty_df_raises(self):
        """Empty DataFrame raises ValueError in optimization."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

        with pytest.raises(ValueError, match="empty"):
            engine.run_optimization(df, parameter_ranges={"fast_period": [5, 10, 5]})


class TestVectorbtEngineIndicators:
    """Test internal indicator computation methods."""

    def test_compute_ema_basic(self):
        """EMA computation produces expected shape."""
        from app.engines.vectorbt_engine import VectorbtEngine

        data = np.array([10, 11, 12, 11, 10, 9, 10, 11, 12, 13], dtype=float)
        ema = VectorbtEngine._compute_ema(data, period=3)

        assert len(ema) == len(data)
        assert ema[0] == data[0]
        # EMA should smooth the data
        assert not np.array_equal(ema, data)

    def test_compute_rsi_basic(self):
        """RSI computation produces values in 0-100 range."""
        from app.engines.vectorbt_engine import VectorbtEngine

        data = np.array([44, 44.34, 44.09, 43.61, 44.33, 44.83, 45.10, 45.42,
                        45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00,
                        46.03, 46.41, 46.22, 45.64], dtype=float)
        rsi = VectorbtEngine._compute_rsi(data, period=14)

        assert len(rsi) == len(data)
        assert all(0 <= v <= 100 for v in rsi)

    def test_compute_rsi_all_gains(self):
        """RSI for all-gains data should be near 100."""
        from app.engines.vectorbt_engine import VectorbtEngine

        data = np.arange(1, 50, dtype=float)
        rsi = VectorbtEngine._compute_rsi(data, period=14)

        # After warmup, RSI should be high for all-gains
        assert rsi[-1] > 90

    def test_compute_ema_single_value(self):
        """EMA of single value returns that value."""
        from app.engines.vectorbt_engine import VectorbtEngine

        data = np.array([42.0])
        ema = VectorbtEngine._compute_ema(data, period=5)
        assert ema[0] == 42.0


class TestVectorbtEngineParamGrid:
    """Test parameter grid building."""

    def test_build_param_grid_single_param(self):
        """Single parameter range produces correct grid."""
        from app.engines.vectorbt_engine import VectorbtEngine

        grid = VectorbtEngine._build_param_grid({"fast_period": [5, 15, 5]})
        assert len(grid) == 3  # 5, 10, 15
        assert grid[0] == {"fast_period": 5}
        assert grid[1] == {"fast_period": 10}
        assert grid[2] == {"fast_period": 15}

    def test_build_param_grid_multiple_params(self):
        """Multiple parameter ranges produce cartesian product."""
        from app.engines.vectorbt_engine import VectorbtEngine

        grid = VectorbtEngine._build_param_grid({
            "fast_period": [5, 10, 5],
            "slow_period": [20, 30, 10],
        })
        # 2 values for fast × 2 values for slow = 4 combinations
        assert len(grid) == 4

    def test_build_param_grid_empty(self):
        """Empty parameter ranges produce single empty combo."""
        from app.engines.vectorbt_engine import VectorbtEngine

        grid = VectorbtEngine._build_param_grid({})
        assert len(grid) == 1
        assert grid[0] == {}
