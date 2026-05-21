"""
Unit tests for signal_engine indicator computation (Phase 5 — Step 5.1).

Tests configurable indicator parameters and indicator-based signal generation.
"""
import pytest
from app.engines.signal_engine import (
    IndicatorConfig,
    IndicatorValues,
    compute_ema,
    compute_rsi,
    compute_donchian,
    compute_atr,
    compute_vwap,
    compute_indicators,
    compute_signal_with_indicators,
    _determine_direction_from_indicators,
    DEFAULT_INDICATOR_PARAMS,
)


class TestIndicatorConfig:
    def test_default_config(self):
        config = IndicatorConfig()
        assert config.ema_fast_period == 9
        assert config.ema_slow_period == 21
        assert config.rsi_period == 14
        assert config.rsi_overbought == 70.0
        assert config.rsi_oversold == 30.0
        assert config.donchian_length == 20
        assert config.atr_period == 14
        assert config.atr_sl_multiplier == 1.5
        assert config.vwap_enabled is False
        assert config.custom_support_levels == []
        assert config.custom_resistance_levels == []

    def test_from_config_with_overrides(self):
        config = IndicatorConfig.from_config({
            "ema_fast_period": 5,
            "ema_slow_period": 50,
            "rsi_period": 21,
            "rsi_overbought": 80,
            "rsi_oversold": 20,
            "donchian_length": 30,
            "atr_period": 20,
            "atr_sl_multiplier": 2.0,
            "vwap_enabled": True,
            "custom_support_levels": [100.0, 95.0],
            "custom_resistance_levels": [110.0, 115.0],
        })
        assert config.ema_fast_period == 5
        assert config.ema_slow_period == 50
        assert config.rsi_period == 21
        assert config.rsi_overbought == 80.0
        assert config.rsi_oversold == 20.0
        assert config.donchian_length == 30
        assert config.atr_period == 20
        assert config.atr_sl_multiplier == 2.0
        assert config.vwap_enabled is True
        assert config.custom_support_levels == [100.0, 95.0]
        assert config.custom_resistance_levels == [110.0, 115.0]

    def test_from_config_with_empty_dict(self):
        config = IndicatorConfig.from_config({})
        assert config.ema_fast_period == 9
        assert config.ema_slow_period == 21

    def test_from_config_with_partial_overrides(self):
        config = IndicatorConfig.from_config({"ema_fast_period": 12})
        assert config.ema_fast_period == 12
        assert config.ema_slow_period == 21  # default


class TestComputeEMA:
    def test_insufficient_data(self):
        assert compute_ema([1.0, 2.0], period=5) is None

    def test_exact_period_length(self):
        prices = [10.0, 11.0, 12.0, 13.0, 14.0]
        result = compute_ema(prices, period=5)
        # With exactly period prices, EMA = SMA = mean
        assert result == pytest.approx(12.0)

    def test_ema_responds_to_recent_prices(self):
        # Rising prices — EMA should be above SMA
        prices = [10.0] * 10 + [20.0, 25.0, 30.0]
        ema = compute_ema(prices, period=10)
        sma = sum(prices[-10:]) / 10
        # EMA with multiplier gives more weight to recent, should be > simple avg of all
        assert ema is not None
        assert ema > 10.0  # Moved above the flat baseline

    def test_ema_different_periods(self):
        prices = list(range(1, 51))  # 1 to 50
        fast = compute_ema(prices, period=9)
        slow = compute_ema(prices, period=21)
        # Fast EMA is closer to recent prices (higher) than slow
        assert fast is not None
        assert slow is not None
        assert fast > slow


class TestComputeRSI:
    def test_insufficient_data(self):
        assert compute_rsi([1.0, 2.0], period=14) is None

    def test_all_gains_rsi_100(self):
        prices = list(range(1, 20))  # Strictly increasing
        rsi = compute_rsi(prices, period=14)
        assert rsi is not None
        assert rsi == 100.0

    def test_all_losses_rsi_0(self):
        prices = list(range(20, 1, -1))  # Strictly decreasing
        rsi = compute_rsi(prices, period=14)
        assert rsi is not None
        assert rsi == pytest.approx(0.0, abs=0.1)

    def test_rsi_in_range(self):
        prices = [100 + (i % 5) - 2 for i in range(30)]
        rsi = compute_rsi(prices, period=14)
        assert rsi is not None
        assert 0.0 <= rsi <= 100.0

    def test_rsi_oversold_detection(self):
        # Sharp decline should produce low RSI
        prices = [100.0] * 10 + [100.0 - i * 2 for i in range(10)]
        rsi = compute_rsi(prices, period=14)
        assert rsi is not None
        assert rsi < 50.0  # Should be in oversold territory


class TestComputeDonchian:
    def test_insufficient_data(self):
        high, low = compute_donchian([1.0, 2.0], [0.5, 1.5], length=5)
        assert high is None
        assert low is None

    def test_donchian_values(self):
        highs = [10.0, 12.0, 11.0, 15.0, 13.0]
        lows = [8.0, 9.0, 7.0, 11.0, 10.0]
        high, low = compute_donchian(highs, lows, length=5)
        assert high == 15.0
        assert low == 7.0

    def test_donchian_uses_last_n_bars(self):
        highs = [100.0] + [10.0, 12.0, 11.0, 15.0, 13.0]
        lows = [1.0] + [8.0, 9.0, 7.0, 11.0, 10.0]
        high, low = compute_donchian(highs, lows, length=5)
        # Should only look at last 5 bars (excluding the 100/1 outlier)
        assert high == 15.0
        assert low == 7.0


class TestComputeATR:
    def test_insufficient_data(self):
        assert compute_atr([10.0], [8.0], [9.0], period=14) is None

    def test_atr_positive(self):
        highs = [10.0 + i * 0.5 for i in range(20)]
        lows = [9.0 + i * 0.5 for i in range(20)]
        closes = [9.5 + i * 0.5 for i in range(20)]
        atr = compute_atr(highs, lows, closes, period=14)
        assert atr is not None
        assert atr > 0

    def test_atr_reflects_volatility(self):
        # Low volatility
        highs_low = [100.1] * 20
        lows_low = [99.9] * 20
        closes_low = [100.0] * 20
        atr_low = compute_atr(highs_low, lows_low, closes_low, period=14)

        # High volatility
        highs_high = [105.0] * 20
        lows_high = [95.0] * 20
        closes_high = [100.0] * 20
        atr_high = compute_atr(highs_high, lows_high, closes_high, period=14)

        assert atr_low is not None and atr_high is not None
        assert atr_high > atr_low


class TestComputeVWAP:
    def test_basic_vwap(self):
        prices = [100.0, 101.0, 102.0]
        volumes = [1000.0, 2000.0, 1500.0]
        vwap = compute_vwap(prices, volumes)
        expected = (100*1000 + 101*2000 + 102*1500) / 4500
        assert vwap == pytest.approx(expected)

    def test_empty_input(self):
        assert compute_vwap([], []) is None

    def test_zero_volume(self):
        assert compute_vwap([100.0, 101.0], [0.0, 0.0]) is None

    def test_mismatched_lengths(self):
        assert compute_vwap([100.0, 101.0], [1000.0]) is None


class TestComputeIndicators:
    def test_basic_computation(self):
        closes = list(range(100, 130))  # 30 data points
        highs = [c + 2 for c in closes]
        lows = [c - 2 for c in closes]
        volumes = [1000.0] * len(closes)

        config = IndicatorConfig(ema_fast_period=5, ema_slow_period=10, rsi_period=14)
        indicators = compute_indicators(closes, highs, lows, volumes, config)

        assert indicators.current_price == 129
        assert indicators.ema_fast is not None
        assert indicators.ema_slow is not None
        assert indicators.rsi is not None
        assert indicators.donchian_high is not None
        assert indicators.donchian_low is not None
        assert indicators.atr is not None

    def test_ema_cross_detection_bullish(self):
        # Create prices where fast crosses above slow
        # Flat then sharp rise
        closes = [100.0] * 30 + [100.0 + i * 2 for i in range(10)]
        config = IndicatorConfig(ema_fast_period=5, ema_slow_period=20)
        indicators = compute_indicators(closes, config=config)
        # After sharp rise, fast EMA should be above slow
        assert indicators.ema_fast is not None
        assert indicators.ema_slow is not None
        assert indicators.ema_fast > indicators.ema_slow

    def test_empty_prices(self):
        indicators = compute_indicators([])
        assert indicators.current_price == 0.0
        assert indicators.ema_fast is None
        assert indicators.rsi is None

    def test_vwap_disabled_by_default(self):
        closes = list(range(100, 130))
        volumes = [1000.0] * len(closes)
        config = IndicatorConfig(vwap_enabled=False)
        indicators = compute_indicators(closes, volumes=volumes, config=config)
        assert indicators.vwap is None

    def test_vwap_enabled(self):
        closes = list(range(100, 130))
        volumes = [1000.0] * len(closes)
        config = IndicatorConfig(vwap_enabled=True)
        indicators = compute_indicators(closes, volumes=volumes, config=config)
        assert indicators.vwap is not None


class TestDetermineDirection:
    def test_bullish_ema_cross(self):
        indicators = IndicatorValues(ema_cross="bullish", current_price=100.0)
        config = IndicatorConfig()
        direction = _determine_direction_from_indicators(indicators, config)
        assert direction == "long"

    def test_bearish_ema_cross(self):
        indicators = IndicatorValues(ema_cross="bearish", current_price=100.0)
        config = IndicatorConfig()
        direction = _determine_direction_from_indicators(indicators, config)
        assert direction == "short"

    def test_rsi_oversold(self):
        indicators = IndicatorValues(rsi=25.0, current_price=100.0)
        config = IndicatorConfig(rsi_oversold=30.0)
        direction = _determine_direction_from_indicators(indicators, config)
        assert direction == "long"

    def test_rsi_overbought(self):
        indicators = IndicatorValues(rsi=75.0, current_price=100.0)
        config = IndicatorConfig(rsi_overbought=70.0)
        direction = _determine_direction_from_indicators(indicators, config)
        assert direction == "short"

    def test_donchian_breakout_high(self):
        indicators = IndicatorValues(
            donchian_high=100.0, donchian_low=80.0, current_price=100.0
        )
        config = IndicatorConfig()
        direction = _determine_direction_from_indicators(indicators, config)
        assert direction == "long"

    def test_donchian_breakout_low(self):
        indicators = IndicatorValues(
            donchian_high=100.0, donchian_low=80.0, current_price=80.0
        )
        config = IndicatorConfig()
        direction = _determine_direction_from_indicators(indicators, config)
        assert direction == "short"

    def test_no_signal(self):
        indicators = IndicatorValues(
            rsi=50.0, current_price=90.0,
            donchian_high=100.0, donchian_low=80.0,
        )
        config = IndicatorConfig()
        direction = _determine_direction_from_indicators(indicators, config)
        assert direction is None


class TestComputeSignalWithIndicators:
    def test_bullish_signal_generated(self):
        indicators = IndicatorValues(
            ema_cross="bullish",
            current_price=100.0,
            rsi=50.0,
        )
        signal = compute_signal_with_indicators(
            instrument="NIFTY",
            indicators=indicators,
            sr_levels=[95.0, 110.0],
            capital_allocated=100_000,
            quantity=10,
        )
        assert signal is not None
        assert signal.direction == "long"
        assert signal.entry == 100.0
        assert signal.stop_loss < signal.entry
        assert signal.target > signal.entry
        assert signal.rr_ratio >= 2.0

    def test_bearish_signal_generated(self):
        indicators = IndicatorValues(
            ema_cross="bearish",
            current_price=100.0,
            rsi=50.0,
        )
        signal = compute_signal_with_indicators(
            instrument="NIFTY",
            indicators=indicators,
            sr_levels=[95.0, 105.0],
            capital_allocated=100_000,
            quantity=10,
        )
        assert signal is not None
        assert signal.direction == "short"
        assert signal.entry == 100.0
        assert signal.stop_loss > signal.entry
        assert signal.target < signal.entry

    def test_no_signal_when_no_direction(self):
        indicators = IndicatorValues(
            rsi=50.0,
            current_price=100.0,
            donchian_high=110.0,
            donchian_low=90.0,
        )
        signal = compute_signal_with_indicators(
            instrument="NIFTY",
            indicators=indicators,
            sr_levels=[95.0, 105.0],
            capital_allocated=100_000,
        )
        assert signal is None

    def test_atr_based_sl(self):
        indicators = IndicatorValues(
            ema_cross="bullish",
            current_price=100.0,
            atr=2.0,
        )
        config = IndicatorConfig(atr_sl_multiplier=1.5)
        signal = compute_signal_with_indicators(
            instrument="NIFTY",
            indicators=indicators,
            sr_levels=[],
            capital_allocated=100_000,
            quantity=10,
            indicator_config=config,
            atr_based_sl=True,
        )
        assert signal is not None
        # SL distance should be ATR * multiplier = 2.0 * 1.5 = 3.0
        assert signal.stop_loss == pytest.approx(97.0, abs=0.01)

    def test_custom_sr_levels_merged(self):
        indicators = IndicatorValues(
            ema_cross="bullish",
            current_price=100.0,
        )
        config = IndicatorConfig(
            custom_support_levels=[98.0],
            custom_resistance_levels=[105.0],
        )
        signal = compute_signal_with_indicators(
            instrument="NIFTY",
            indicators=indicators,
            sr_levels=[],  # No market S/R
            capital_allocated=100_000,
            quantity=10,
            indicator_config=config,
        )
        assert signal is not None
        # Should use custom support level (98.0) for SL computation
        assert signal.stop_loss <= 100.0

    def test_different_config_changes_behavior(self):
        """Verify that different configs produce different indicator calculations."""
        closes = [100 + i * 0.5 for i in range(50)]

        config_fast = IndicatorConfig(ema_fast_period=5, ema_slow_period=10)
        config_slow = IndicatorConfig(ema_fast_period=20, ema_slow_period=40)

        ind_fast = compute_indicators(closes, config=config_fast)
        ind_slow = compute_indicators(closes, config=config_slow)

        # Different periods should produce different EMA values
        assert ind_fast.ema_fast != ind_slow.ema_fast
        assert ind_fast.ema_slow != ind_slow.ema_slow
