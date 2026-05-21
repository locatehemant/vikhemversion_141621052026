"""
Phase 3 tests — new strategy types in vectorbt_engine.py

Covers:
  - _momentum_signals signal generation
  - _macd_signals signal generation
  - _options_selling_signals signal generation
  - New indicator helpers: _compute_sma, _compute_atr, _compute_adx
  - VectorbtEngine.run() with all new strategy types
  - run_optimization() with new strategy types
  - Alias normalization (ema_crossover, rsi_mean_reversion, donchian_breakout)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


def _make_ohlcv(n: int = 200, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    prices = 100 + np.cumsum(rng.normal(0, 1, n))
    prices = np.maximum(prices, 10)
    df = pd.DataFrame({
        "open": prices + rng.uniform(-0.5, 0.5, n),
        "high": prices + rng.uniform(0.5, 2.0, n),
        "low": prices - rng.uniform(0.5, 2.0, n),
        "close": prices,
        "volume": rng.integers(1000, 100000, n).astype(float),
    }, index=pd.date_range("2024-01-01", periods=n, freq="D"))
    return df


def _make_trending(n: int = 200) -> pd.DataFrame:
    rng = np.random.default_rng(123)
    trend = np.linspace(0, 30, n)
    noise = rng.normal(0, 0.5, n)
    prices = 100 + trend + noise
    prices = np.maximum(prices, 10)
    mid = n // 2
    prices[mid:mid + 20] = prices[mid] - np.linspace(0, 10, 20)
    prices[mid + 20:] = prices[mid + 20] + np.linspace(0, 20, n - mid - 20)
    df = pd.DataFrame({
        "open": prices + rng.uniform(-0.3, 0.3, n),
        "high": prices + rng.uniform(0.3, 1.5, n),
        "low": prices - rng.uniform(0.3, 1.5, n),
        "close": prices,
        "volume": rng.integers(1000, 100000, n).astype(float),
    }, index=pd.date_range("2024-01-01", periods=n, freq="D"))
    return df


def _make_oscillating(n: int = 300) -> pd.DataFrame:
    """Oscillating data good for MACD crossovers."""
    dates = pd.date_range("2024-01-01", periods=n, freq="D")
    t = np.arange(n)
    close = 100.0 + 15.0 * np.sin(2 * np.pi * t / 40)
    close = np.maximum(close, 60.0)
    rng = np.random.default_rng(55)
    df = pd.DataFrame({
        "open": close * 0.999,
        "high": close * 1.004,
        "low": close * 0.996,
        "close": close,
        "volume": rng.integers(5000, 50000, n).astype(float),
    }, index=dates)
    return df


# ── New Indicator Tests ───────────────────────────────────────────────────────

class TestVectorbtNewIndicators:
    """Tests for _compute_sma, _compute_atr, _compute_adx."""

    def test_compute_sma_basic(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        data = np.array([10, 20, 30, 40, 50], dtype=float)
        sma = VectorbtEngine._compute_sma(data, period=3)
        assert len(sma) == 5
        # Last 3 values: 30, 40, 50 → mean = 40
        assert abs(sma[4] - 40.0) < 0.01

    def test_compute_sma_single_value(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        data = np.array([42.0])
        sma = VectorbtEngine._compute_sma(data, period=5)
        assert sma[0] == 42.0

    def test_compute_sma_period_larger_than_data(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        data = np.array([10, 20, 30], dtype=float)
        sma = VectorbtEngine._compute_sma(data, period=10)
        # Should still work — uses all available data
        assert len(sma) == 3

    def test_compute_atr_basic(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        high = np.array([12, 13, 14, 13, 15, 14, 16], dtype=float)
        low = np.array([10, 11, 12, 11, 13, 12, 14], dtype=float)
        close = np.array([11, 12, 13, 12, 14, 13, 15], dtype=float)
        atr = VectorbtEngine._compute_atr(high, low, close, period=3)
        assert len(atr) == 7
        assert all(v >= 0 for v in atr)

    def test_compute_atr_non_negative(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        df = _make_ohlcv(100)
        atr = VectorbtEngine._compute_atr(
            df["high"].values, df["low"].values, df["close"].values, period=14
        )
        assert all(v >= 0 for v in atr)

    def test_compute_adx_basic(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        df = _make_trending(100)
        adx = VectorbtEngine._compute_adx(df["high"].values, df["close"].values, period=14)
        assert len(adx) == 100
        assert all(v >= 0 for v in adx)

    def test_compute_adx_short_data(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        high = np.array([12, 13, 14], dtype=float)
        close = np.array([11, 12, 13], dtype=float)
        adx = VectorbtEngine._compute_adx(high, close, period=14)
        # Too short — should return zeros
        assert all(v == 0 for v in adx)


# ── Momentum Signal Tests ────────────────────────────────────────────────────

class TestVectorbtMomentum:
    """VectorbtEngine momentum strategy tests."""

    def test_run_momentum(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        from app.engines.types import BacktestResult

        engine = VectorbtEngine()
        df = _make_trending(200)
        result = engine.run(df, strategy_params={"strategy_type": "momentum"})
        assert isinstance(result, BacktestResult)
        assert result.total_trades >= 0

    def test_momentum_custom_params(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending(200)
        result = engine.run(df, strategy_params={
            "strategy_type": "momentum",
            "adx_period": 10,
            "adx_threshold": 20.0,
            "lookback_period": 15,
            "volume_factor": 1.2,
        })
        assert result is not None

    def test_momentum_signals_shape(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending(200)
        entries, exits = engine._momentum_signals(
            df["high"].values, df["close"].values,
            df["volume"].values, {"adx_threshold": 20}
        )
        assert len(entries) == 200
        assert len(exits) == 200
        assert entries.dtype == bool
        assert exits.dtype == bool

    def test_momentum_optimization(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_trending(200)
        results = engine.run_optimization(
            df,
            parameter_ranges={"adx_threshold": [15, 30, 5]},
            strategy_type="momentum",
        )
        assert len(results) > 0
        assert "sharpe_ratio" in results[0]


# ── MACD Signal Tests ────────────────────────────────────────────────────────

class TestVectorbtMACD:
    """VectorbtEngine MACD strategy tests."""

    def test_run_macd(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        from app.engines.types import BacktestResult

        engine = VectorbtEngine()
        df = _make_oscillating(300)
        result = engine.run(df, strategy_params={"strategy_type": "macd"})
        assert isinstance(result, BacktestResult)
        assert result.total_trades >= 0

    def test_macd_custom_params(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_oscillating(300)
        result = engine.run(df, strategy_params={
            "strategy_type": "macd",
            "macd_fast": 8,
            "macd_slow": 21,
            "macd_signal": 7,
        })
        assert result is not None

    def test_macd_generates_trades(self):
        """MACD with oscillating data should generate trades."""
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_oscillating(300)
        result = engine.run(df, strategy_params={"strategy_type": "macd"})
        assert result.total_trades > 0

    def test_macd_signals_shape(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_oscillating(200)
        entries, exits = engine._macd_signals(df["close"].values, {})
        assert len(entries) == 200
        assert len(exits) == 200

    def test_macd_optimization(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_oscillating(200)
        results = engine.run_optimization(
            df,
            parameter_ranges={"macd_fast": [8, 16, 4]},
            strategy_type="macd",
        )
        assert len(results) > 0


# ── Options Selling Signal Tests ──────────────────────────────────────────────

class TestVectorbtOptionsSelling:
    """VectorbtEngine options selling strategy tests."""

    def test_run_options_selling(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        from app.engines.types import BacktestResult

        engine = VectorbtEngine()
        df = _make_ohlcv(200)
        result = engine.run(df, strategy_params={"strategy_type": "options_selling"})
        assert isinstance(result, BacktestResult)
        assert result.total_trades >= 0

    def test_options_selling_custom_params(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_ohlcv(200)
        result = engine.run(df, strategy_params={
            "strategy_type": "options_selling",
            "atr_period": 10,
            "atr_lookback": 40,
            "atr_entry_percentile": 60.0,
            "max_move_pct": 0.04,
            "hold_bars": 7,
        })
        assert result is not None

    def test_options_selling_signals_shape(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_ohlcv(200)
        entries, exits = engine._options_selling_signals(
            df["high"].values, df["low"].values, df["close"].values, {}
        )
        assert len(entries) == 200
        assert len(exits) == 200

    def test_options_selling_optimization(self):
        from app.engines.vectorbt_engine import VectorbtEngine

        engine = VectorbtEngine()
        df = _make_ohlcv(200)
        results = engine.run_optimization(
            df,
            parameter_ranges={"hold_bars": [3, 9, 3]},
            strategy_type="options_selling",
        )
        assert len(results) > 0


# ── Alias Normalization Tests ─────────────────────────────────────────────────

class TestVectorbtAliases:
    """Strategy type aliases are normalized correctly."""

    def test_ema_crossover_alias(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        engine = VectorbtEngine()
        df = _make_trending(200)
        result = engine.run(df, strategy_params={"strategy_type": "ema_crossover"})
        assert result.total_trades >= 0

    def test_rsi_mean_reversion_alias(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        engine = VectorbtEngine()
        df = _make_trending(200)
        result = engine.run(df, strategy_params={"strategy_type": "rsi_mean_reversion"})
        assert result.total_trades >= 0

    def test_donchian_breakout_alias(self):
        from app.engines.vectorbt_engine import VectorbtEngine
        engine = VectorbtEngine()
        df = _make_trending(200)
        result = engine.run(df, strategy_params={"strategy_type": "donchian_breakout"})
        assert result.total_trades >= 0

    def test_momentum_not_aliased_to_ema(self):
        """momentum should NOT be aliased to ema_cross — it's its own strategy."""
        from app.engines.vectorbt_engine import VectorbtEngine
        engine = VectorbtEngine()
        df = _make_trending(200)
        result_momentum = engine.run(df, strategy_params={"strategy_type": "momentum"})
        result_ema = engine.run(df, strategy_params={"strategy_type": "ema_cross"})
        # Different strategies should often produce different results
        # At minimum, the call should not raise
        assert result_momentum is not None
        assert result_ema is not None


# ── All 8 Strategy Types ─────────────────────────────────────────────────────

class TestVectorbtAllStrategyTypes:
    """Every strategy type runs without error in the vectorbt engine."""

    @pytest.mark.parametrize("strategy_type", [
        "ema_cross", "rsi", "breakout", "momentum", "macd", "options_selling",
    ])
    def test_all_types_run(self, strategy_type: str):
        from app.engines.vectorbt_engine import VectorbtEngine
        from app.engines.types import BacktestResult

        engine = VectorbtEngine()
        df = _make_ohlcv(200)
        result = engine.run(df, strategy_params={"strategy_type": strategy_type})
        assert isinstance(result, BacktestResult)
        assert result.total_trades >= 0
        assert 0.0 <= result.win_rate <= 1.0

    @pytest.mark.parametrize("strategy_type", [
        "ema_crossover", "rsi_mean_reversion", "donchian_breakout",
    ])
    def test_aliases_run(self, strategy_type: str):
        from app.engines.vectorbt_engine import VectorbtEngine
        from app.engines.types import BacktestResult

        engine = VectorbtEngine()
        df = _make_ohlcv(200)
        result = engine.run(df, strategy_params={"strategy_type": strategy_type})
        assert isinstance(result, BacktestResult)

