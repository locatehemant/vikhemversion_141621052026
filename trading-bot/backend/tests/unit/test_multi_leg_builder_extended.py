"""
Extended unit tests for app.engines.multi_leg_builder -- covering
previously untested paths: bear_put_spread, strangle, payoff_at_expiry,
MultiLegStrategy properties.
"""
from __future__ import annotations

import math

import pytest

from app.engines.multi_leg_builder import (
    bear_put_spread,
    bull_call_spread,
    iron_condor,
    straddle,
    strangle,
    payoff_at_expiry,
    MultiLegStrategy,
    Leg,
)


# -- bear_put_spread -------------------------------------------------------

class TestBearPutSpread:
    def test_max_profit_equals_spread_minus_debit(self):
        """Bear put spread max profit = (high_strike - low_strike) - net_debit."""
        strat = bear_put_spread(
            higher_strike=18_500,
            lower_strike=18_000,
            higher_put_premium=300,
            lower_put_premium=100,
            expiry="2025-01-30",
        )
        # net_debit = 300 - 100 = 200; spread = 500; max_profit = 300
        assert abs(strat.max_profit - 300) < 0.01

    def test_max_loss_equals_net_debit(self):
        """Bear put spread max loss = net debit paid."""
        strat = bear_put_spread(
            higher_strike=18_500,
            lower_strike=18_000,
            higher_put_premium=300,
            lower_put_premium=100,
            expiry="2025-01-30",
        )
        assert abs(strat.max_loss - 200) < 0.01

    def test_has_exactly_two_legs(self):
        """Bear put spread has exactly 2 legs."""
        strat = bear_put_spread(
            higher_strike=18_500,
            lower_strike=18_000,
            higher_put_premium=300,
            lower_put_premium=100,
            expiry="2025-01-30",
        )
        assert len(strat.legs) == 2

    def test_lot_size_applied_to_total(self):
        """total_max_profit applies lot_size multiplier."""
        strat = bear_put_spread(
            higher_strike=18_500,
            lower_strike=18_000,
            higher_put_premium=300,
            lower_put_premium=100,
            expiry="2025-01-30",
            lot_size=50,
        )
        assert abs(strat.total_max_profit() - 300 * 50) < 0.01


# -- strangle -------------------------------------------------------------

class TestStrangle:
    def test_has_exactly_two_legs(self):
        """Long strangle has exactly 2 legs (OTM call + OTM put)."""
        strat = strangle(
            otm_call_strike=18_500,
            otm_put_strike=17_500,
            call_premium=110,
            put_premium=120,
            expiry="2025-03-27",
        )
        assert len(strat.legs) == 2

    def test_strategy_type_is_strangle(self):
        """strategy_type field is 'strangle'."""
        strat = strangle(
            otm_call_strike=18_500,
            otm_put_strike=17_500,
            call_premium=110,
            put_premium=120,
            expiry="2025-03-27",
        )
        assert strat.strategy_type == "strangle"

    def test_net_premium_is_total_debit(self):
        """Long strangle net_premium = call_premium + put_premium (net debit)."""
        strat = strangle(
            otm_call_strike=18_500,
            otm_put_strike=17_500,
            call_premium=110,
            put_premium=120,
            expiry="2025-03-27",
        )
        assert abs(strat.net_premium - 230) < 0.01

    def test_max_profit_is_infinite(self):
        """Long strangle has unlimited max profit."""
        strat = strangle(
            otm_call_strike=18_500,
            otm_put_strike=17_500,
            call_premium=110,
            put_premium=120,
            expiry="2025-03-27",
        )
        assert math.isinf(strat.max_profit)

    def test_max_loss_equals_net_debit(self):
        """Long strangle max loss = net debit (both options expire worthless)."""
        strat = strangle(
            otm_call_strike=18_500,
            otm_put_strike=17_500,
            call_premium=110,
            put_premium=120,
            expiry="2025-03-27",
        )
        assert abs(strat.max_loss - 230) < 0.01


# -- payoff_at_expiry (single float) --------------------------------------

class TestPayoffAtExpiry:
    def _make_iron_condor(self):
        return iron_condor(
            put_long_strike=17_000,
            put_short_strike=17_500,
            call_short_strike=18_500,
            call_long_strike=19_000,
            put_long_premium=50,
            put_short_premium=150,
            call_short_premium=150,
            call_long_premium=50,
            expiry="2025-03-27",
        )

    def test_returns_float(self):
        """payoff_at_expiry returns a float."""
        strat = self._make_iron_condor()
        result = payoff_at_expiry(strat, 18_000.0)
        assert isinstance(result, float)

    def test_payoff_inside_condor_is_positive(self):
        """Spot inside the iron condor wings gives positive P&L at expiry."""
        strat = self._make_iron_condor()
        pnl = payoff_at_expiry(strat, 18_000.0)
        assert pnl > 0

    def test_payoff_at_put_long_strike_is_negative(self):
        """Spot far below lower wing gives negative P&L at expiry."""
        strat = self._make_iron_condor()
        pnl = payoff_at_expiry(strat, 16_000.0)
        assert pnl < 0

    def test_different_spots_give_different_payoffs(self):
        """payoff_at_expiry gives different values for different spot prices."""
        strat = self._make_iron_condor()
        pnl_low = payoff_at_expiry(strat, 16_000.0)
        pnl_mid = payoff_at_expiry(strat, 18_000.0)
        assert pnl_low != pnl_mid


# -- MultiLegStrategy properties ------------------------------------------

class TestMultiLegStrategyProperties:
    def _make_credit_strategy(self) -> MultiLegStrategy:
        """Iron condor is a credit strategy (net_premium < 0)."""
        return iron_condor(
            put_long_strike=17_000,
            put_short_strike=17_500,
            call_short_strike=18_500,
            call_long_strike=19_000,
            put_long_premium=50,
            put_short_premium=150,
            call_short_premium=150,
            call_long_premium=50,
            expiry="2025-03-27",
        )

    def _make_debit_strategy(self) -> MultiLegStrategy:
        """Straddle is a debit strategy (net_premium > 0)."""
        return straddle(
            atm_strike=18_000,
            call_premium=200,
            put_premium=200,
            expiry="2025-03-27",
        )

    def test_is_credit_strategy_true_for_condor(self):
        """iron_condor is a credit strategy."""
        strat = self._make_credit_strategy()
        assert strat.is_credit_strategy is True

    def test_is_credit_strategy_false_for_straddle(self):
        """straddle is NOT a credit strategy."""
        strat = self._make_debit_strategy()
        assert strat.is_credit_strategy is False

    def test_total_max_profit_scales_with_lot_size(self):
        """total_max_profit() returns max_profit * lot_size."""
        strat = iron_condor(
            put_long_strike=17_000,
            put_short_strike=17_500,
            call_short_strike=18_500,
            call_long_strike=19_000,
            put_long_premium=50,
            put_short_premium=150,
            call_short_premium=150,
            call_long_premium=50,
            expiry="2025-03-27",
            lot_size=50,
        )
        assert abs(strat.total_max_profit() - strat.max_profit * 50) < 0.01

    def test_total_max_loss_scales_with_lot_size(self):
        """total_max_loss() returns max_loss * lot_size."""
        strat = iron_condor(
            put_long_strike=17_000,
            put_short_strike=17_500,
            call_short_strike=18_500,
            call_long_strike=19_000,
            put_long_premium=50,
            put_short_premium=150,
            call_short_premium=150,
            call_long_premium=50,
            expiry="2025-03-27",
            lot_size=50,
        )
        assert abs(strat.total_max_loss() - strat.max_loss * 50) < 0.01
