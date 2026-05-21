"""
Unit tests for strategy_rules engine (Phase 5 — Step 5.2).

Tests rule evaluation for entry/exit conditions with configurable parameters.
"""
import pytest
from datetime import datetime, timezone

from app.engines.signal_engine import IndicatorConfig, IndicatorValues
from app.engines.strategy_rules import (
    evaluate_entry_rules,
    evaluate_exit_rules,
    RuleEvaluation,
    _compare,
    _eval_time_filter,
)


class TestEvaluateEntryRulesBasic:
    def test_no_rules_returns_not_triggered(self):
        indicators = IndicatorValues(current_price=100.0)
        config = IndicatorConfig()
        result = evaluate_entry_rules({}, indicators, config)
        assert result.triggered is False
        assert result.reason == "no_rules_defined"

    def test_empty_conditions_returns_not_triggered(self):
        indicators = IndicatorValues(current_price=100.0)
        config = IndicatorConfig()
        result = evaluate_entry_rules({"conditions": []}, indicators, config)
        assert result.triggered is False

    def test_single_ema_cross_bullish(self):
        indicators = IndicatorValues(ema_cross="bullish", current_price=100.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "long"

    def test_single_ema_cross_bearish(self):
        indicators = IndicatorValues(ema_cross="bearish", current_price=100.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bearish"}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "short"

    def test_ema_cross_not_matching(self):
        indicators = IndicatorValues(ema_cross="bearish", current_price=100.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is False


class TestEntryRulesRSI:
    def test_rsi_below_threshold(self):
        indicators = IndicatorValues(rsi=25.0, current_price=100.0)
        config = IndicatorConfig(rsi_oversold=30.0)
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "rsi", "operator": "<", "value": 30}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "long"

    def test_rsi_above_threshold(self):
        indicators = IndicatorValues(rsi=75.0, current_price=100.0)
        config = IndicatorConfig(rsi_overbought=70.0)
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "rsi", "operator": ">", "value": 70}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "short"

    def test_rsi_none_not_triggered(self):
        indicators = IndicatorValues(rsi=None, current_price=100.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "rsi", "operator": "<", "value": 30}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is False


class TestEntryRulesDonchian:
    def test_donchian_upper_break(self):
        indicators = IndicatorValues(
            donchian_high=100.0, donchian_low=80.0, current_price=101.0
        )
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "donchian_break", "direction": "upper"}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "long"

    def test_donchian_lower_break(self):
        indicators = IndicatorValues(
            donchian_high=100.0, donchian_low=80.0, current_price=79.0
        )
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "donchian_break", "direction": "lower"}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "short"

    def test_donchian_no_break(self):
        indicators = IndicatorValues(
            donchian_high=100.0, donchian_low=80.0, current_price=90.0
        )
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "donchian_break", "direction": "upper"}
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is False


class TestEntryRulesTimeFilter:
    def test_within_time_window(self):
        indicators = IndicatorValues(ema_cross="bullish", current_price=100.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"},
                {"time_filter": {"after": "09:00", "before": "15:30"}},
            ],
        }
        # 10:00 AM is within window
        current_time = datetime(2026, 5, 14, 10, 0, 0, tzinfo=timezone.utc)
        result = evaluate_entry_rules(rules, indicators, config, current_time)
        assert result.triggered is True

    def test_outside_time_window(self):
        indicators = IndicatorValues(ema_cross="bullish", current_price=100.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"},
                {"time_filter": {"after": "09:00", "before": "15:30"}},
            ],
        }
        # 16:00 is outside window
        current_time = datetime(2026, 5, 14, 16, 0, 0, tzinfo=timezone.utc)
        result = evaluate_entry_rules(rules, indicators, config, current_time)
        assert result.triggered is False


class TestEntryRulesOperators:
    def test_and_all_conditions_met(self):
        indicators = IndicatorValues(
            ema_cross="bullish", rsi=25.0, current_price=100.0
        )
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"},
                {"indicator": "rsi", "operator": "<", "value": 30},
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "long"

    def test_and_not_all_conditions_met(self):
        indicators = IndicatorValues(
            ema_cross="bullish", rsi=50.0, current_price=100.0
        )
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"},
                {"indicator": "rsi", "operator": "<", "value": 30},
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is False

    def test_or_one_condition_met(self):
        indicators = IndicatorValues(
            ema_cross=None, rsi=25.0, current_price=100.0
        )
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"},
                {"indicator": "rsi", "operator": "<", "value": 30},
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "long"

    def test_or_no_conditions_met(self):
        indicators = IndicatorValues(
            ema_cross=None, rsi=50.0, current_price=90.0,
            donchian_high=100.0, donchian_low=80.0,
        )
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"},
                {"indicator": "rsi", "operator": "<", "value": 30},
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is False


class TestEvaluateExitRules:
    def test_sl_hit_long(self):
        indicators = IndicatorValues(current_price=95.0)
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "sl_hit"},
            ],
        }
        result = evaluate_exit_rules(
            rules, indicators, config,
            entry_price=100.0, stop_loss=96.0, target=110.0,
        )
        assert result.triggered is True

    def test_sl_not_hit_long(self):
        indicators = IndicatorValues(current_price=99.0)
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "sl_hit"},
            ],
        }
        result = evaluate_exit_rules(
            rules, indicators, config,
            entry_price=100.0, stop_loss=96.0, target=110.0,
        )
        assert result.triggered is False

    def test_target_hit_long(self):
        indicators = IndicatorValues(current_price=111.0)
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "target_hit"},
            ],
        }
        result = evaluate_exit_rules(
            rules, indicators, config,
            entry_price=100.0, stop_loss=96.0, target=110.0,
        )
        assert result.triggered is True

    def test_sl_hit_short(self):
        indicators = IndicatorValues(current_price=106.0)
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "sl_hit"},
            ],
        }
        result = evaluate_exit_rules(
            rules, indicators, config,
            entry_price=100.0, stop_loss=105.0, target=90.0,
        )
        assert result.triggered is True

    def test_target_hit_short(self):
        indicators = IndicatorValues(current_price=89.0)
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "target_hit"},
            ],
        }
        result = evaluate_exit_rules(
            rules, indicators, config,
            entry_price=100.0, stop_loss=105.0, target=90.0,
        )
        assert result.triggered is True

    def test_rsi_overbought_exit(self):
        indicators = IndicatorValues(rsi=82.0, current_price=105.0)
        config = IndicatorConfig(rsi_overbought=80.0)
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "rsi", "operator": ">", "value": 80},
                {"indicator": "sl_hit"},
                {"indicator": "target_hit"},
            ],
        }
        result = evaluate_exit_rules(
            rules, indicators, config,
            entry_price=100.0, stop_loss=96.0, target=110.0,
        )
        assert result.triggered is True

    def test_combined_exit_and_operator(self):
        """AND exit: all conditions must be true."""
        indicators = IndicatorValues(rsi=82.0, current_price=105.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "rsi", "operator": ">", "value": 80},
                {"indicator": "target_hit"},  # Not hit (target=110, price=105)
            ],
        }
        result = evaluate_exit_rules(
            rules, indicators, config,
            entry_price=100.0, stop_loss=96.0, target=110.0,
        )
        assert result.triggered is False

    def test_no_exit_rules(self):
        indicators = IndicatorValues(current_price=100.0)
        config = IndicatorConfig()
        result = evaluate_exit_rules({}, indicators, config)
        assert result.triggered is False


class TestATRDistance:
    def test_atr_distance_triggered(self):
        indicators = IndicatorValues(atr=5.0, current_price=110.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "atr_distance", "multiplier": 1.5, "reference_price": 100.0, "operator": ">"}
            ],
        }
        # Distance = 10, threshold = 5 * 1.5 = 7.5 → 10 > 7.5 = True
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "long"  # Price above reference

    def test_atr_distance_not_triggered(self):
        indicators = IndicatorValues(atr=5.0, current_price=103.0)
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "atr_distance", "multiplier": 1.5, "reference_price": 100.0, "operator": ">"}
            ],
        }
        # Distance = 3, threshold = 7.5 → 3 > 7.5 = False
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is False


class TestCompareFunction:
    def test_greater_than(self):
        assert _compare(10.0, ">", 5.0) is True
        assert _compare(5.0, ">", 10.0) is False

    def test_less_than(self):
        assert _compare(5.0, "<", 10.0) is True
        assert _compare(10.0, "<", 5.0) is False

    def test_greater_equal(self):
        assert _compare(10.0, ">=", 10.0) is True
        assert _compare(9.0, ">=", 10.0) is False

    def test_less_equal(self):
        assert _compare(10.0, "<=", 10.0) is True
        assert _compare(11.0, "<=", 10.0) is False

    def test_equal(self):
        assert _compare(10.0, "==", 10.0) is True
        assert _compare(10.0, "==", 10.1) is False


class TestTimeFilter:
    def test_within_window(self):
        t = datetime(2026, 5, 14, 10, 30, 0)
        assert _eval_time_filter({"after": "09:00", "before": "15:30"}, t) is True

    def test_outside_window(self):
        t = datetime(2026, 5, 14, 16, 0, 0)
        assert _eval_time_filter({"after": "09:00", "before": "15:30"}, t) is False

    def test_no_time_passes(self):
        assert _eval_time_filter({"after": "09:00", "before": "15:30"}, None) is True

    def test_overnight_window(self):
        # 22:00 to 06:00 overnight
        t_late = datetime(2026, 5, 14, 23, 0, 0)
        t_early = datetime(2026, 5, 15, 3, 0, 0)
        t_day = datetime(2026, 5, 14, 12, 0, 0)
        assert _eval_time_filter({"after": "22:00", "before": "06:00"}, t_late) is True
        assert _eval_time_filter({"after": "22:00", "before": "06:00"}, t_early) is True
        assert _eval_time_filter({"after": "22:00", "before": "06:00"}, t_day) is False


class TestComplexRulesCombined:
    """Integration-style tests with multiple conditions matching plan spec."""

    def test_plan_example_entry_rules(self):
        """Test the exact rule structure from the plan."""
        indicators = IndicatorValues(
            ema_cross="bullish",
            rsi=55.0,
            current_price=100.0,
        )
        config = IndicatorConfig()
        rules = {
            "operator": "AND",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"},
                {"indicator": "rsi", "operator": "<", "value": 70},
                {"time_filter": {"after": "09:30", "before": "15:00"}},
            ],
        }
        current_time = datetime(2026, 5, 14, 10, 0, 0, tzinfo=timezone.utc)
        result = evaluate_entry_rules(rules, indicators, config, current_time)
        assert result.triggered is True
        assert result.direction == "long"

    def test_plan_example_exit_rules(self):
        """Test the exact exit rule structure from the plan."""
        indicators = IndicatorValues(rsi=82.0, current_price=105.0)
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "rsi", "operator": ">", "value": 80},
                {"indicator": "sl_hit"},
                {"indicator": "target_hit"},
            ],
        }
        result = evaluate_exit_rules(
            rules, indicators, config,
            entry_price=100.0, stop_loss=96.0, target=110.0,
        )
        assert result.triggered is True
        assert "rsi" in result.conditions_met[0]

    def test_direction_voting_multiple_conditions(self):
        """When multiple conditions suggest direction, majority wins."""
        indicators = IndicatorValues(
            ema_cross="bullish",
            rsi=25.0,  # oversold → long
            donchian_high=100.0,
            donchian_low=80.0,
            current_price=101.0,  # Donchian upper break → long
        )
        config = IndicatorConfig()
        rules = {
            "operator": "OR",
            "conditions": [
                {"indicator": "ema_cross", "direction": "bullish"},
                {"indicator": "rsi", "operator": "<", "value": 30},
                {"indicator": "donchian_break", "direction": "upper"},
            ],
        }
        result = evaluate_entry_rules(rules, indicators, config)
        assert result.triggered is True
        assert result.direction == "long"
