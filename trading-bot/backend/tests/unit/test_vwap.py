"""Unit tests for VWAP indicator computation."""

import pytest

from app.engines.indicators.vwap import compute_vwap, compute_vwap_simple, VWAPResult


class TestComputeVwapSimple:
    def test_basic_calculation(self):
        highs = [105.0, 106.0, 107.0]
        lows = [95.0, 96.0, 97.0]
        closes = [100.0, 101.0, 102.0]
        volumes = [1000, 2000, 3000]

        result = compute_vwap_simple(highs, lows, closes, volumes)
        assert result is not None
        # VWAP = sum(typical_price * volume) / sum(volume)
        tp = [(h + l + c) / 3 for h, l, c in zip(highs, lows, closes)]
        expected = sum(t * v for t, v in zip(tp, volumes)) / sum(volumes)
        assert abs(result - expected) < 1e-6

    def test_empty_data_returns_none(self):
        assert compute_vwap_simple([], [], [], []) is None

    def test_zero_volume_returns_none(self):
        assert compute_vwap_simple([100], [90], [95], [0]) is None

    def test_single_bar(self):
        result = compute_vwap_simple([110], [90], [100], [5000])
        assert result is not None
        assert abs(result - 100.0) < 1e-6  # typical = (110+90+100)/3 = 100

    def test_mismatched_lengths_returns_none(self):
        result = compute_vwap_simple([100, 101], [90], [95], [1000])
        assert result is None


class TestComputeVwap:
    def test_returns_vwap_result(self):
        highs = [105.0, 106.0, 107.0, 108.0, 109.0]
        lows = [95.0, 96.0, 97.0, 98.0, 99.0]
        closes = [100.0, 101.0, 102.0, 103.0, 104.0]
        volumes = [1000, 2000, 3000, 2500, 1500]

        result = compute_vwap(highs, lows, closes, volumes)
        assert result is not None
        assert isinstance(result, VWAPResult)
        assert result.vwap > 0
        # Bands should exist
        assert result.upper_band_1 > result.vwap
        assert result.lower_band_1 < result.vwap
        assert result.upper_band_2 > result.upper_band_1
        assert result.lower_band_2 < result.lower_band_1

    def test_empty_returns_none(self):
        assert compute_vwap([], [], [], []) is None

    def test_single_bar_no_std(self):
        result = compute_vwap([110], [90], [100], [5000])
        assert result is not None
        # With 1 bar, std is 0, so bands collapse to vwap
        assert abs(result.upper_band_1 - result.vwap) < 1e-6
        assert abs(result.lower_band_1 - result.vwap) < 1e-6
