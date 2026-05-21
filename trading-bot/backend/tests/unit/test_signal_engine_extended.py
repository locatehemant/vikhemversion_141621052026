"""
Extended unit tests for app.engines.signal_engine -- covers edge cases
not reached by the existing test_signal_engine.py:
  - _nearest_resistance
  - compute_signal for short direction
  - compute_signal returns None on invalid inputs
"""
from __future__ import annotations

import pytest

from app.engines.signal_engine import compute_signal, _nearest_resistance


# -- _nearest_resistance --------------------------------------------------

class TestNearestResistance:
    def test_returns_closest_level_above_price(self):
        """Returns the smallest S/R level strictly above price."""
        result = _nearest_resistance(18_800, [19_000, 19_500, 20_000])
        assert result == 19_000

    def test_returns_none_when_no_level_above(self):
        """Returns None when all levels are at or below price."""
        result = _nearest_resistance(18_500, [17_000, 17_500, 18_000])
        assert result is None

    def test_returns_none_for_empty_levels(self):
        """Returns None for an empty list."""
        assert _nearest_resistance(18_000, []) is None

    def test_excludes_level_equal_to_price(self):
        """A level exactly equal to price is NOT strictly above it."""
        result = _nearest_resistance(18_000, [18_000, 18_500])
        assert result == 18_500


# -- compute_signal (short direction) -------------------------------------

class TestComputeSignalShort:
    def test_short_signal_computed_correctly(self):
        """compute_signal returns a valid TradeSignal for short direction."""
        signal = compute_signal(
            instrument="NIFTY",
            direction="short",
            entry_price=18_000.0,
            sr_levels=[17_000, 17_500, 18_500, 19_000],
            capital_allocated=100_000.0,
        )
        assert signal is not None
        assert signal.direction == "short"
        assert signal.stop_loss > signal.entry   # SL above entry for short
        assert signal.target < signal.entry      # target below entry for short

    def test_short_signal_rr_at_least_minimum(self):
        """Short signal R:R ratio meets the 2:1 minimum."""
        signal = compute_signal(
            instrument="NIFTY",
            direction="short",
            entry_price=18_000.0,
            sr_levels=[17_000, 17_500, 18_500, 19_000],
            capital_allocated=100_000.0,
        )
        assert signal is not None
        assert signal.rr_ratio >= 2.0


# -- compute_signal None conditions ---------------------------------------

class TestComputeSignalNoneConditions:
    def test_returns_none_for_zero_entry_price(self):
        """Returns None when entry_price is zero."""
        result = compute_signal(
            instrument="NIFTY",
            direction="long",
            entry_price=0.0,
            sr_levels=[17_500],
            capital_allocated=100_000.0,
        )
        assert result is None

    def test_returns_none_for_negative_entry_price(self):
        """Returns None for a negative entry_price."""
        result = compute_signal(
            instrument="NIFTY",
            direction="long",
            entry_price=-100.0,
            sr_levels=[17_500],
            capital_allocated=100_000.0,
        )
        assert result is None

    def test_returns_none_for_zero_capital(self):
        """Returns None when capital_allocated is zero."""
        result = compute_signal(
            instrument="NIFTY",
            direction="long",
            entry_price=18_000.0,
            sr_levels=[17_500],
            capital_allocated=0.0,
        )
        assert result is None

    def test_returns_none_for_zero_quantity(self):
        """Returns None when quantity is zero."""
        result = compute_signal(
            instrument="NIFTY",
            direction="long",
            entry_price=18_000.0,
            sr_levels=[17_500],
            capital_allocated=100_000.0,
            quantity=0,
        )
        assert result is None


# -- compute_signal valid cases -------------------------------------------

class TestComputeSignalValid:
    def test_long_signal_fields_correct(self):
        """Long signal has stop_loss below entry and target above entry."""
        signal = compute_signal(
            instrument="BTCUSDT",
            direction="long",
            entry_price=50_000.0,
            sr_levels=[48_000, 49_000, 51_000, 52_000],
            capital_allocated=500_000.0,
            quantity=1,
        )
        assert signal is not None
        assert signal.stop_loss < signal.entry
        assert signal.target > signal.entry
        assert signal.instrument == "BTCUSDT"

    def test_signal_instrument_name_preserved(self):
        """Instrument name is preserved in the returned signal."""
        signal = compute_signal(
            instrument="SENSEX",
            direction="long",
            entry_price=70_000.0,
            sr_levels=[68_000, 69_000, 71_000],
            capital_allocated=500_000.0,
        )
        if signal is not None:
            assert signal.instrument == "SENSEX"
