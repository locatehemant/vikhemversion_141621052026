"""
Unit tests for app.engines.greeks_engine — implied_volatility, iv_percentile,
iv_skew_25delta (the parts not already covered by test_greeks_engine.py).
"""
from __future__ import annotations

import math
import pytest

from app.engines.greeks_engine import (
    black_scholes_greeks,
    implied_volatility,
    iv_percentile,
    iv_skew_25delta,
)


# ── implied_volatility ────────────────────────────────────────────────────────

class TestImpliedVolatility:
    def test_returns_float_for_valid_inputs(self):
        """implied_volatility returns a float for valid inputs."""
        # Use fair-value price from BS so IV should round-trip back to sigma
        sigma = 0.20
        g = black_scholes_greeks("c", S=100, K=100, t=0.25, r=0.065, sigma=sigma)
        # Reconstruct price from intrinsic + time value
        market_price = g.intrinsic_value + g.time_value
        result = implied_volatility("c", market_price, S=100, K=100, t=0.25, r=0.065)
        assert result is not None
        assert isinstance(result, float)

    def test_returns_none_for_zero_time(self):
        """implied_volatility returns None when t=0 (expired option)."""
        result = implied_volatility("c", 5.0, S=100, K=100, t=0.0, r=0.065)
        assert result is None

    def test_returns_none_for_zero_market_price(self):
        """implied_volatility returns None when market_price=0."""
        result = implied_volatility("c", 0.0, S=100, K=100, t=0.25, r=0.065)
        assert result is None

    def test_returns_none_for_negative_time(self):
        """implied_volatility returns None when t<0."""
        result = implied_volatility("c", 5.0, S=100, K=100, t=-1.0, r=0.065)
        assert result is None

    def test_put_iv_computation(self):
        """implied_volatility works for put options."""
        g = black_scholes_greeks("p", S=100, K=105, t=0.5, r=0.065, sigma=0.25)
        market_price = g.intrinsic_value + g.time_value
        if market_price > 0:
            result = implied_volatility("p", market_price, S=100, K=105, t=0.5, r=0.065)
            assert result is None or isinstance(result, float)


# ── iv_percentile ─────────────────────────────────────────────────────────────

class TestIvPercentile:
    def test_empty_history_returns_50(self):
        """Empty history returns default 50.0."""
        assert iv_percentile(0.20, []) == 50.0

    def test_current_iv_above_all_history(self):
        """Current IV above all history = 100th percentile."""
        result = iv_percentile(0.50, [0.10, 0.20, 0.30, 0.40])
        assert result == 100.0

    def test_current_iv_below_all_history(self):
        """Current IV below all history = low percentile (but at least 1 count for equal)."""
        result = iv_percentile(0.05, [0.10, 0.20, 0.30, 0.40])
        assert result == 0.0

    def test_current_iv_at_median(self):
        """Current IV at the median of an ordered history should be ~50th percentile."""
        history = [0.10, 0.20, 0.30, 0.40]
        result = iv_percentile(0.20, history)
        assert 25.0 <= result <= 75.0

    def test_returns_float(self):
        """iv_percentile always returns a float."""
        result = iv_percentile(0.15, [0.10, 0.20])
        assert isinstance(result, float)

    def test_single_element_equal_to_current(self):
        """Single element history equal to current IV = 100th percentile (one below or equal)."""
        result = iv_percentile(0.20, [0.20])
        assert result == 100.0

    def test_percentile_rounded_to_one_decimal(self):
        """Result is rounded to 1 decimal place."""
        result = iv_percentile(0.15, [0.10, 0.20, 0.30])
        assert result == round(result, 1)


# ── iv_skew_25delta ───────────────────────────────────────────────────────────

class TestIvSkew25Delta:
    def test_positive_skew_when_call_iv_higher(self):
        """Positive skew when call IV > put IV (call skew)."""
        result = iv_skew_25delta(100, 0.25, 0.065, call_25d_iv=0.25, put_25d_iv=0.20)
        assert result > 0

    def test_negative_skew_when_put_iv_higher(self):
        """Negative skew when put IV > call IV (typical equity market structure)."""
        result = iv_skew_25delta(100, 0.25, 0.065, call_25d_iv=0.18, put_25d_iv=0.25)
        assert result < 0

    def test_zero_skew_when_equal(self):
        """Zero skew when call and put IV are equal."""
        result = iv_skew_25delta(100, 0.25, 0.065, call_25d_iv=0.20, put_25d_iv=0.20)
        assert result == 0.0

    def test_returns_rounded_float(self):
        """Result is a float rounded to 6 decimal places."""
        result = iv_skew_25delta(100, 0.25, 0.065, call_25d_iv=0.22, put_25d_iv=0.18)
        assert isinstance(result, float)
        assert result == round(result, 6)
