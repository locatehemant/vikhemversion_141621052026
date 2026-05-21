"""Unit tests for the 6 new strategy rule types added in Phase 4."""

import pytest

from app.engines.signal_engine import IndicatorConfig, IndicatorValues
from app.engines.strategy_rules import (
    _eval_vwap_position,
    _eval_orb_break,
    _eval_oi_change,
    _eval_pcr_threshold,
    _eval_mtf_trend,
    _eval_vix_filter,
    evaluate_entry_rules,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────


def _indicators(**overrides) -> IndicatorValues:
    """Build IndicatorValues with defaults + overrides."""
    defaults = dict(
        ema_fast=100.0,
        ema_slow=99.0,
        ema_cross="bullish",
        rsi=50.0,
        donchian_high=110.0,
        donchian_low=90.0,
        atr=2.0,
        vwap=100.0,
        current_price=102.0,
    )
    defaults.update(overrides)
    return IndicatorValues(**defaults)


def _config(**overrides) -> IndicatorConfig:
    return IndicatorConfig(**overrides)


# ═══════════════════════════════════════════════════════════════════════════════
#  VWAP position
# ═══════════════════════════════════════════════════════════════════════════════


class TestVwapPosition:
    def test_above_when_price_above(self):
        iv = _indicators(current_price=105, vwap=100)
        result, direction = _eval_vwap_position({"condition": "above"}, iv)
        assert result is True
        assert direction == "long"

    def test_above_when_price_below(self):
        iv = _indicators(current_price=95, vwap=100)
        result, direction = _eval_vwap_position({"condition": "above"}, iv)
        assert result is False
        assert direction is None

    def test_below_when_price_below(self):
        iv = _indicators(current_price=95, vwap=100)
        result, direction = _eval_vwap_position({"condition": "below"}, iv)
        assert result is True
        assert direction == "short"

    def test_cross_above(self):
        iv = _indicators(current_price=101, vwap=100)
        result, direction = _eval_vwap_position({"condition": "cross_above"}, iv)
        assert result is True
        assert direction == "long"

    def test_cross_below(self):
        iv = _indicators(current_price=99, vwap=100)
        result, direction = _eval_vwap_position({"condition": "cross_below"}, iv)
        assert result is True
        assert direction == "short"

    def test_missing_vwap_returns_false(self):
        iv = _indicators(vwap=None)
        result, _ = _eval_vwap_position({"condition": "above"}, iv)
        assert result is False

    def test_default_condition_is_above(self):
        iv = _indicators(current_price=105, vwap=100)
        result, _ = _eval_vwap_position({}, iv)
        assert result is True


# ═══════════════════════════════════════════════════════════════════════════════
#  ORB (Opening Range Breakout)
# ═══════════════════════════════════════════════════════════════════════════════


class TestOrbBreak:
    def test_high_break(self):
        iv = _indicators(current_price=112, orb_high=110, orb_low=100)
        result, direction = _eval_orb_break({"direction": "high_break"}, iv)
        assert result is True
        assert direction == "long"

    def test_low_break(self):
        iv = _indicators(current_price=98, orb_high=110, orb_low=100)
        result, direction = _eval_orb_break({"direction": "low_break"}, iv)
        assert result is True
        assert direction == "short"

    def test_any_detects_high_break(self):
        iv = _indicators(current_price=112, orb_high=110, orb_low=100)
        result, direction = _eval_orb_break({"direction": "any"}, iv)
        assert result is True
        assert direction == "long"

    def test_any_detects_low_break(self):
        iv = _indicators(current_price=98, orb_high=110, orb_low=100)
        result, direction = _eval_orb_break({"direction": "any"}, iv)
        assert result is True
        assert direction == "short"

    def test_no_break_in_range(self):
        iv = _indicators(current_price=105, orb_high=110, orb_low=100)
        result, _ = _eval_orb_break({"direction": "any"}, iv)
        assert result is False

    def test_missing_orb_returns_false(self):
        iv = _indicators(orb_high=None, orb_low=None)
        result, _ = _eval_orb_break({"direction": "any"}, iv)
        assert result is False

    def test_high_break_no_match_on_low(self):
        iv = _indicators(current_price=98, orb_high=110, orb_low=100)
        result, _ = _eval_orb_break({"direction": "high_break"}, iv)
        assert result is False


# ═══════════════════════════════════════════════════════════════════════════════
#  OI change
# ═══════════════════════════════════════════════════════════════════════════════


class TestOiChange:
    def test_call_writing_bearish(self):
        iv = _indicators(call_oi_change=5000, put_oi_change=1000, price_change_pct=-0.5)
        result, direction = _eval_oi_change({"condition": "call_writing"}, iv)
        assert result is True
        assert direction == "short"

    def test_put_writing_bullish(self):
        iv = _indicators(call_oi_change=1000, put_oi_change=5000, price_change_pct=0.8)
        result, direction = _eval_oi_change({"condition": "put_writing"}, iv)
        assert result is True
        assert direction == "long"

    def test_short_covering_bullish(self):
        iv = _indicators(call_oi_change=-3000, put_oi_change=1000, price_change_pct=1.0)
        result, direction = _eval_oi_change({"condition": "short_covering"}, iv)
        assert result is True
        assert direction == "long"

    def test_long_unwinding_bearish(self):
        iv = _indicators(call_oi_change=1000, put_oi_change=-3000, price_change_pct=-0.5)
        result, direction = _eval_oi_change({"condition": "long_unwinding"}, iv)
        assert result is True
        assert direction == "short"

    def test_no_match(self):
        # Price up, but checking for call_writing (needs price down)
        iv = _indicators(call_oi_change=5000, put_oi_change=1000, price_change_pct=0.5)
        result, _ = _eval_oi_change({"condition": "call_writing"}, iv)
        assert result is False

    def test_missing_oi_data(self):
        iv = _indicators()  # call_oi_change=None by default
        result, _ = _eval_oi_change({"condition": "put_writing"}, iv)
        assert result is False


# ═══════════════════════════════════════════════════════════════════════════════
#  PCR threshold
# ═══════════════════════════════════════════════════════════════════════════════


class TestPcrThreshold:
    def test_pcr_greater_than(self):
        iv = _indicators(pcr=1.2)
        result, direction = _eval_pcr_threshold({"operator": ">", "value": 1.0}, iv)
        assert result is True
        assert direction == "long"

    def test_pcr_less_than(self):
        iv = _indicators(pcr=0.6)
        result, direction = _eval_pcr_threshold({"operator": "<", "value": 0.7}, iv)
        assert result is True
        assert direction == "short"

    def test_pcr_no_match(self):
        iv = _indicators(pcr=0.8)
        result, _ = _eval_pcr_threshold({"operator": ">", "value": 1.0}, iv)
        assert result is False

    def test_crosses_above_with_prev(self):
        iv = _indicators(pcr=1.05, prev_pcr=0.95)
        result, direction = _eval_pcr_threshold({"operator": "crosses_above", "value": 1.0}, iv)
        assert result is True
        assert direction == "long"

    def test_crosses_above_no_prev(self):
        iv = _indicators(pcr=1.05, prev_pcr=None)
        result, direction = _eval_pcr_threshold({"operator": "crosses_above", "value": 1.0}, iv)
        assert result is True
        assert direction == "long"

    def test_crosses_below(self):
        iv = _indicators(pcr=0.65, prev_pcr=0.75)
        result, direction = _eval_pcr_threshold({"operator": "crosses_below", "value": 0.7}, iv)
        assert result is True
        assert direction == "short"

    def test_missing_pcr(self):
        iv = _indicators()  # pcr=None
        result, _ = _eval_pcr_threshold({"operator": ">", "value": 1.0}, iv)
        assert result is False


# ═══════════════════════════════════════════════════════════════════════════════
#  MTF trend
# ═══════════════════════════════════════════════════════════════════════════════


class TestMtfTrend:
    def test_bullish_trend_with_long_direction(self):
        iv = _indicators(mtf_ema=100, mtf_price=105)
        result, direction = _eval_mtf_trend({"direction": "long"}, iv)
        assert result is True
        assert direction == "long"

    def test_bullish_trend_with_short_direction_blocked(self):
        iv = _indicators(mtf_ema=100, mtf_price=105)
        result, direction = _eval_mtf_trend({"direction": "short"}, iv)
        assert result is False
        assert direction is None

    def test_bearish_trend_with_short_direction(self):
        iv = _indicators(mtf_ema=100, mtf_price=95)
        result, direction = _eval_mtf_trend({"direction": "short"}, iv)
        assert result is True
        assert direction == "short"

    def test_auto_detect_bullish(self):
        iv = _indicators(mtf_ema=100, mtf_price=105)
        result, direction = _eval_mtf_trend({}, iv)
        assert result is True
        assert direction == "long"

    def test_auto_detect_bearish(self):
        iv = _indicators(mtf_ema=100, mtf_price=95)
        result, direction = _eval_mtf_trend({}, iv)
        assert result is True
        assert direction == "short"

    def test_missing_mtf_data_passes_through(self):
        iv = _indicators()  # mtf_ema=None
        result, _ = _eval_mtf_trend({}, iv)
        assert result is True


# ═══════════════════════════════════════════════════════════════════════════════
#  India VIX filter
# ═══════════════════════════════════════════════════════════════════════════════


class TestVixFilter:
    def test_vix_in_range(self):
        iv = _indicators(india_vix=15.0)
        cfg = _config(min_vix=10.0, max_vix=25.0)
        result, _ = _eval_vix_filter({}, iv, cfg)
        assert result is True

    def test_vix_too_high(self):
        iv = _indicators(india_vix=30.0)
        cfg = _config(min_vix=10.0, max_vix=25.0)
        result, _ = _eval_vix_filter({}, iv, cfg)
        assert result is False

    def test_vix_too_low(self):
        iv = _indicators(india_vix=5.0)
        cfg = _config(min_vix=10.0, max_vix=25.0)
        result, _ = _eval_vix_filter({}, iv, cfg)
        assert result is False

    def test_vix_condition_overrides_config(self):
        iv = _indicators(india_vix=30.0)
        cfg = _config(min_vix=10.0, max_vix=25.0)
        result, _ = _eval_vix_filter({"max_vix": 35, "min_vix": 5}, iv, cfg)
        assert result is True

    def test_missing_vix_passes_through(self):
        iv = _indicators()  # india_vix=None
        cfg = _config()
        result, _ = _eval_vix_filter({}, iv, cfg)
        assert result is True

    def test_boundary_values(self):
        iv = _indicators(india_vix=25.0)
        cfg = _config(min_vix=10.0, max_vix=25.0)
        result, _ = _eval_vix_filter({}, iv, cfg)
        assert result is True  # inclusive


# ═══════════════════════════════════════════════════════════════════════════════
#  Integration: evaluate_entry_rules with new rule types
# ═══════════════════════════════════════════════════════════════════════════════


class TestNewRulesIntegration:
    def test_combined_vwap_and_orb_entry(self):
        iv = _indicators(
            current_price=112,
            vwap=105,
            orb_high=110,
            orb_low=100,
        )
        cfg = _config()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "vwap_position", "condition": "above"},
                {"indicator": "orb_break", "direction": "high_break"},
            ],
        }
        result = evaluate_entry_rules(rules, iv, cfg)
        assert result.triggered is True
        assert result.direction == "long"

    def test_combined_oi_and_pcr(self):
        iv = _indicators(
            call_oi_change=1000,
            put_oi_change=5000,
            price_change_pct=0.8,
            pcr=1.2,
        )
        cfg = _config()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "oi_change", "condition": "put_writing"},
                {"indicator": "pcr_threshold", "operator": ">", "value": 1.0},
            ],
        }
        result = evaluate_entry_rules(rules, iv, cfg)
        assert result.triggered is True
        assert result.direction == "long"

    def test_vix_blocks_entry(self):
        iv = _indicators(
            current_price=105,
            vwap=100,
            india_vix=30.0,
        )
        cfg = _config(max_vix=25.0)
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "vwap_position", "condition": "above"},
                {"indicator": "vix_filter"},
            ],
        }
        result = evaluate_entry_rules(rules, iv, cfg)
        assert result.triggered is False

    def test_mtf_filter_passes(self):
        iv = _indicators(
            current_price=105,
            vwap=100,
            mtf_ema=98,
            mtf_price=102,
        )
        cfg = _config()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "vwap_position", "condition": "above"},
                {"indicator": "mtf_trend", "direction": "long"},
            ],
        }
        result = evaluate_entry_rules(rules, iv, cfg)
        assert result.triggered is True
        assert result.direction == "long"
