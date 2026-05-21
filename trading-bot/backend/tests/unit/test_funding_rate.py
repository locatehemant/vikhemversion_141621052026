"""
Unit tests for app.data.funding_rate — carry filter logic.
Tests cover should_suppress_long, should_suppress_short, and carry_filter.
"""
from __future__ import annotations

import pytest

from app.data.funding_rate import (
    LONG_SUPPRESS_THRESHOLD,
    SHORT_SUPPRESS_THRESHOLD,
    should_suppress_long,
    should_suppress_short,
    carry_filter,
)


# ── should_suppress_long ──────────────────────────────────────────────────────

class TestShouldSuppressLong:
    def test_rate_above_threshold_suppresses(self):
        """Funding rate above LONG_SUPPRESS_THRESHOLD should suppress long signals."""
        assert should_suppress_long(LONG_SUPPRESS_THRESHOLD + 0.0001) is True

    def test_rate_at_threshold_does_not_suppress(self):
        """Funding rate exactly at threshold is NOT above it, so no suppression."""
        assert should_suppress_long(LONG_SUPPRESS_THRESHOLD) is False

    def test_rate_below_threshold_does_not_suppress(self):
        """Funding rate well below threshold does not suppress."""
        assert should_suppress_long(0.0001) is False

    def test_negative_rate_does_not_suppress(self):
        """Negative funding rate never suppresses long signals."""
        assert should_suppress_long(-0.005) is False

    def test_zero_rate_does_not_suppress(self):
        """Zero funding rate does not suppress long."""
        assert should_suppress_long(0.0) is False


# ── should_suppress_short ─────────────────────────────────────────────────────

class TestShouldSuppressShort:
    def test_rate_below_threshold_suppresses(self):
        """Funding rate below SHORT_SUPPRESS_THRESHOLD should suppress short signals."""
        assert should_suppress_short(SHORT_SUPPRESS_THRESHOLD - 0.0001) is True

    def test_rate_at_threshold_does_not_suppress(self):
        """Funding rate exactly at threshold is not below it."""
        assert should_suppress_short(SHORT_SUPPRESS_THRESHOLD) is False

    def test_rate_above_threshold_does_not_suppress(self):
        """Positive funding rate does not suppress short signals."""
        assert should_suppress_short(0.001) is False

    def test_positive_rate_does_not_suppress(self):
        """High positive rate does not suppress short."""
        assert should_suppress_short(0.01) is False


# ── carry_filter ──────────────────────────────────────────────────────────────

class TestCarryFilter:
    def test_long_with_high_rate_is_suppressed(self):
        """Long signal with rate > threshold returns (True, reason)."""
        suppressed, reason = carry_filter("long", LONG_SUPPRESS_THRESHOLD + 0.0001)
        assert suppressed is True
        assert "longs paying heavy carry" in reason

    def test_long_with_low_rate_not_suppressed(self):
        """Long signal with low funding rate is not suppressed."""
        suppressed, reason = carry_filter("long", 0.0001)
        assert suppressed is False
        assert reason == ""

    def test_short_with_negative_rate_is_suppressed(self):
        """Short signal with rate < threshold returns (True, reason)."""
        suppressed, reason = carry_filter("short", SHORT_SUPPRESS_THRESHOLD - 0.0001)
        assert suppressed is True
        assert "shorts paying carry" in reason

    def test_short_with_positive_rate_not_suppressed(self):
        """Short signal with positive funding rate is not suppressed."""
        suppressed, reason = carry_filter("short", 0.001)
        assert suppressed is False
        assert reason == ""

    def test_reason_includes_rate_percentage(self):
        """Suppression reason string includes the funding rate value."""
        rate = LONG_SUPPRESS_THRESHOLD + 0.0001
        _, reason = carry_filter("long", rate)
        assert "rate=" in reason

    def test_unknown_direction_not_suppressed(self):
        """An unrecognised direction value is never suppressed."""
        suppressed, reason = carry_filter("neutral", 0.999)
        assert suppressed is False
        assert reason == ""

    def test_return_type_is_tuple(self):
        """carry_filter always returns a (bool, str) tuple."""
        result = carry_filter("long", 0.0)
        assert isinstance(result, tuple)
        assert isinstance(result[0], bool)
        assert isinstance(result[1], str)
