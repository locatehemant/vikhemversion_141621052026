"""
Strategy Rules Engine — evaluates user-defined entry/exit rules from strategy.config.

Supports structured rule definitions:
  {
    "entry_rules": {
      "operator": "AND",
      "conditions": [
        {"indicator": "ema_cross", "direction": "bullish"},
        {"indicator": "rsi", "operator": "<", "value": 70},
        {"time_filter": {"after": "09:30", "before": "15:00"}}
      ]
    },
    "exit_rules": {
      "operator": "OR",
      "conditions": [
        {"indicator": "rsi", "operator": ">", "value": 80},
        {"indicator": "sl_hit"},
        {"indicator": "target_hit"}
      ]
    }
  }

Supported condition types:
  - ema_cross: EMA crossover (bullish/bearish)
  - rsi: RSI threshold comparison
  - price_vs_sr: Price vs support/resistance level
  - time_filter: Trading hours window
  - donchian_break: Donchian channel breakout
  - atr_distance: ATR-based distance from price
  - sl_hit: Stop loss hit (for exit rules)
  - target_hit: Target hit (for exit rules)
  - vwap_position: Price vs VWAP (above/below/cross)
  - orb_break: Opening Range Breakout
  - oi_change: Open Interest change analysis
  - pcr_threshold: Put-Call Ratio threshold
  - mtf_trend: Multi-Timeframe trend filter
  - vix_filter: India VIX range filter
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time as dt_time
from typing import Any, Literal

from app.engines.signal_engine import IndicatorValues, IndicatorConfig


@dataclass
class RuleEvaluation:
    """Result of evaluating a rule set."""

    triggered: bool
    direction: Literal["long", "short"] | None = None
    reason: str = ""
    conditions_met: list[str] | None = None


def evaluate_entry_rules(
    rules: dict[str, Any],
    indicators: IndicatorValues,
    config: IndicatorConfig,
    current_time: datetime | None = None,
) -> RuleEvaluation:
    """
    Evaluate entry rules against current indicator values.

    Args:
        rules: Entry rules dict with "operator" (AND/OR) and "conditions" list.
        indicators: Current computed indicator values.
        config: Indicator configuration for thresholds.
        current_time: Current datetime for time-based filters.

    Returns:
        RuleEvaluation with triggered=True if entry conditions are met.
    """
    if not rules or "conditions" not in rules:
        return RuleEvaluation(triggered=False, reason="no_rules_defined")

    conditions = rules.get("conditions", [])
    if not conditions:
        return RuleEvaluation(triggered=False, reason="empty_conditions")

    operator = rules.get("operator", "AND").upper()
    results = []
    directions: list[str] = []
    met_conditions: list[str] = []

    for condition in conditions:
        result, direction = _evaluate_condition(condition, indicators, config, current_time)
        results.append(result)
        if result:
            met_conditions.append(_condition_description(condition))
        if direction:
            directions.append(direction)

    if operator == "AND":
        triggered = all(results)
    else:  # OR
        triggered = any(results)

    # Determine direction from conditions
    final_direction: Literal["long", "short"] | None = None
    if triggered and directions:
        # Use most recent/dominant direction
        long_count = directions.count("long")
        short_count = directions.count("short")
        if long_count > short_count:
            final_direction = "long"
        elif short_count > long_count:
            final_direction = "short"
        else:
            final_direction = directions[-1]  # type: ignore[assignment]

    return RuleEvaluation(
        triggered=triggered,
        direction=final_direction,
        reason=f"{operator}: {len(met_conditions)}/{len(conditions)} conditions met",
        conditions_met=met_conditions if triggered else None,
    )


def evaluate_exit_rules(
    rules: dict[str, Any],
    indicators: IndicatorValues,
    config: IndicatorConfig,
    entry_price: float | None = None,
    stop_loss: float | None = None,
    target: float | None = None,
    current_time: datetime | None = None,
) -> RuleEvaluation:
    """
    Evaluate exit rules against current indicator values and trade state.

    Args:
        rules: Exit rules dict with "operator" (AND/OR) and "conditions" list.
        indicators: Current computed indicator values.
        config: Indicator configuration for thresholds.
        entry_price: Entry price of current position.
        stop_loss: Stop loss price of current position.
        target: Target price of current position.
        current_time: Current datetime for time-based filters.

    Returns:
        RuleEvaluation with triggered=True if exit conditions are met.
    """
    if not rules or "conditions" not in rules:
        return RuleEvaluation(triggered=False, reason="no_exit_rules")

    conditions = rules.get("conditions", [])
    if not conditions:
        return RuleEvaluation(triggered=False, reason="empty_conditions")

    operator = rules.get("operator", "OR").upper()
    results = []
    met_conditions: list[str] = []

    for condition in conditions:
        indicator_type = condition.get("indicator", "")

        # Handle special exit conditions
        if indicator_type == "sl_hit":
            hit = _check_sl_hit(indicators.current_price, stop_loss, entry_price)
            results.append(hit)
            if hit:
                met_conditions.append("stop_loss_hit")
            continue
        elif indicator_type == "target_hit":
            hit = _check_target_hit(indicators.current_price, target, entry_price)
            results.append(hit)
            if hit:
                met_conditions.append("target_hit")
            continue

        result, _ = _evaluate_condition(condition, indicators, config, current_time)
        results.append(result)
        if result:
            met_conditions.append(_condition_description(condition))

    if operator == "AND":
        triggered = all(results)
    else:  # OR
        triggered = any(results)

    return RuleEvaluation(
        triggered=triggered,
        reason=f"{operator}: {len(met_conditions)}/{len(conditions)} exit conditions met",
        conditions_met=met_conditions if triggered else None,
    )


def _evaluate_condition(
    condition: dict[str, Any],
    indicators: IndicatorValues,
    config: IndicatorConfig,
    current_time: datetime | None = None,
) -> tuple[bool, str | None]:
    """
    Evaluate a single condition. Returns (result, direction_hint).

    direction_hint is "long" or "short" if the condition implies a direction.
    """
    indicator_type = condition.get("indicator", "")

    if indicator_type == "ema_cross":
        return _eval_ema_cross(condition, indicators)

    if indicator_type == "rsi":
        return _eval_rsi(condition, indicators, config)

    if indicator_type == "price_vs_sr":
        return _eval_price_vs_sr(condition, indicators, config)

    if indicator_type == "donchian_break":
        return _eval_donchian_break(condition, indicators)

    if indicator_type == "atr_distance":
        return _eval_atr_distance(condition, indicators)

    if indicator_type == "vwap_position":
        return _eval_vwap_position(condition, indicators)

    if indicator_type == "orb_break":
        return _eval_orb_break(condition, indicators)

    if indicator_type == "oi_change":
        return _eval_oi_change(condition, indicators)

    if indicator_type == "pcr_threshold":
        return _eval_pcr_threshold(condition, indicators)

    if indicator_type == "mtf_trend":
        return _eval_mtf_trend(condition, indicators)

    if indicator_type == "vix_filter":
        return _eval_vix_filter(condition, indicators, config)

    if "time_filter" in condition:
        return _eval_time_filter(condition.get("time_filter", {}), current_time), None

    return False, None


def _eval_ema_cross(condition: dict[str, Any], indicators: IndicatorValues) -> tuple[bool, str | None]:
    """Evaluate EMA crossover condition."""
    required_direction = condition.get("direction")  # "bullish" or "bearish"

    if indicators.ema_cross is None:
        return False, None

    if required_direction:
        result = indicators.ema_cross == required_direction
        direction = "long" if required_direction == "bullish" else "short"
        return result, direction if result else None

    # Any cross
    direction = "long" if indicators.ema_cross == "bullish" else "short"
    return True, direction


def _eval_rsi(
    condition: dict[str, Any],
    indicators: IndicatorValues,
    config: IndicatorConfig,
) -> tuple[bool, str | None]:
    """Evaluate RSI threshold condition."""
    if indicators.rsi is None:
        return False, None

    op = condition.get("operator", "<")
    value = float(condition.get("value", config.rsi_oversold if op == "<" else config.rsi_overbought))

    result = _compare(indicators.rsi, op, value)
    direction: str | None = None
    if result:
        # RSI < threshold → oversold → long; RSI > threshold → overbought → short
        direction = "long" if op in ("<", "<=") else "short"

    return result, direction


def _eval_price_vs_sr(
    condition: dict[str, Any],
    indicators: IndicatorValues,
    config: IndicatorConfig,
) -> tuple[bool, str | None]:
    """Evaluate price vs support/resistance level."""
    level_type = condition.get("level_type", "support")  # "support" or "resistance"
    op = condition.get("operator", ">")

    if level_type == "support" and config.custom_support_levels:
        # Check against nearest support
        supports_below = [s for s in config.custom_support_levels if s < indicators.current_price]
        if not supports_below:
            return False, None
        nearest = max(supports_below)
        result = _compare(indicators.current_price, op, nearest)
        return result, "long" if result else None

    if level_type == "resistance" and config.custom_resistance_levels:
        resistances_above = [r for r in config.custom_resistance_levels if r > indicators.current_price]
        if not resistances_above:
            return False, None
        nearest = min(resistances_above)
        result = _compare(indicators.current_price, op, nearest)
        return result, "short" if result else None

    return False, None


def _eval_donchian_break(condition: dict[str, Any], indicators: IndicatorValues) -> tuple[bool, str | None]:
    """Evaluate Donchian channel breakout."""
    direction = condition.get("direction", "any")  # "upper", "lower", "any"

    if indicators.donchian_high is None or indicators.donchian_low is None:
        return False, None

    if direction in ("upper", "any"):
        if indicators.current_price >= indicators.donchian_high:
            return True, "long"

    if direction in ("lower", "any"):
        if indicators.current_price <= indicators.donchian_low:
            return True, "short"

    return False, None


def _eval_atr_distance(condition: dict[str, Any], indicators: IndicatorValues) -> tuple[bool, str | None]:
    """Evaluate ATR distance condition (e.g., price moved > 2 ATR from reference)."""
    if indicators.atr is None:
        return False, None

    multiplier = float(condition.get("multiplier", 1.5))
    reference = float(condition.get("reference_price", 0))
    op = condition.get("operator", ">")

    if reference <= 0:
        return False, None

    distance = abs(indicators.current_price - reference)
    threshold = indicators.atr * multiplier
    result = _compare(distance, op, threshold)

    direction: str | None = None
    if result:
        direction = "long" if indicators.current_price > reference else "short"

    return result, direction


# ── VWAP position rule ───────────────────────────────────────────────────────


def _eval_vwap_position(
    condition: dict[str, Any], indicators: IndicatorValues
) -> tuple[bool, str | None]:
    """
    Evaluate price position relative to VWAP.

    condition keys:
      - condition: "above" | "below" | "cross_above" | "cross_below"
    """
    if indicators.vwap is None:
        return False, None

    check = condition.get("condition", "above")
    price = indicators.current_price

    if check == "above":
        result = price > indicators.vwap
        return result, "long" if result else None
    if check == "below":
        result = price < indicators.vwap
        return result, "short" if result else None
    if check == "cross_above":
        result = price > indicators.vwap
        return result, "long" if result else None
    if check == "cross_below":
        result = price < indicators.vwap
        return result, "short" if result else None

    return False, None


# ── Opening Range Breakout (ORB) rule ────────────────────────────────────────


def _eval_orb_break(
    condition: dict[str, Any], indicators: IndicatorValues
) -> tuple[bool, str | None]:
    """
    Evaluate Opening Range Breakout.

    Requires orb_high / orb_low to be pre-computed from the first N minutes
    of the session and set on IndicatorValues.

    condition keys:
      - direction: "high_break" | "low_break" | "any"
    """
    if indicators.orb_high is None or indicators.orb_low is None:
        return False, None

    direction = condition.get("direction", "any")
    price = indicators.current_price

    if direction in ("high_break", "any"):
        if price > indicators.orb_high:
            return True, "long"

    if direction in ("low_break", "any"):
        if price < indicators.orb_low:
            return True, "short"

    return False, None


# ── OI (Open Interest) change rule ──────────────────────────────────────────


def _eval_oi_change(
    condition: dict[str, Any], indicators: IndicatorValues
) -> tuple[bool, str | None]:
    """
    Evaluate Open Interest change conditions.

    Uses call_oi_change, put_oi_change, and price_change_pct from IndicatorValues.

    condition keys:
      - condition: "call_writing" | "put_writing" | "short_covering" | "long_unwinding"

    Interpretation (standard OI analysis):
      - call_writing:    Call OI up + Price down  -> bearish
      - put_writing:     Put OI up + Price up     -> bullish
      - short_covering:  Call OI down + Price up  -> bullish
      - long_unwinding:  Put OI down + Price down -> bearish
    """
    if (
        indicators.call_oi_change is None
        or indicators.put_oi_change is None
        or indicators.price_change_pct is None
    ):
        return False, None

    check = condition.get("condition", "put_writing")
    c_oi = indicators.call_oi_change
    p_oi = indicators.put_oi_change
    px = indicators.price_change_pct

    if check == "call_writing":
        result = c_oi > 0 and px < 0
        return result, "short" if result else None

    if check == "put_writing":
        result = p_oi > 0 and px > 0
        return result, "long" if result else None

    if check == "short_covering":
        result = c_oi < 0 and px > 0
        return result, "long" if result else None

    if check == "long_unwinding":
        result = p_oi < 0 and px < 0
        return result, "short" if result else None

    return False, None


# ── PCR (Put-Call Ratio) threshold rule ──────────────────────────────────────


def _eval_pcr_threshold(
    condition: dict[str, Any], indicators: IndicatorValues
) -> tuple[bool, str | None]:
    """
    Evaluate Put-Call Ratio threshold.

    condition keys:
      - value: float threshold (e.g. 1.0)
      - operator: ">" | "<" | ">=" | "<=" | "crosses_above" | "crosses_below"

    High PCR (>1) -> more puts -> bullish (put writers are market makers);
    Low PCR (<0.7) -> more calls -> bearish.
    """
    if indicators.pcr is None:
        return False, None

    op = condition.get("operator", ">")
    value = float(condition.get("value", 1.0))

    if op == "crosses_above":
        if indicators.prev_pcr is not None:
            result = indicators.prev_pcr <= value < indicators.pcr
        else:
            result = indicators.pcr > value
        return result, "long" if result else None

    if op == "crosses_below":
        if indicators.prev_pcr is not None:
            result = indicators.prev_pcr >= value > indicators.pcr
        else:
            result = indicators.pcr < value
        return result, "short" if result else None

    result = _compare(indicators.pcr, op, value)
    direction: str | None = None
    if result:
        direction = "long" if op in (">", ">=") else "short"
    return result, direction


# ── Multi-Timeframe trend filter ─────────────────────────────────────────────


def _eval_mtf_trend(
    condition: dict[str, Any], indicators: IndicatorValues
) -> tuple[bool, str | None]:
    """
    Evaluate multi-timeframe trend alignment.

    Checks whether the higher-timeframe trend (EMA direction) aligns with
    the desired trade direction. Used as a filter — blocks entries that
    go against the higher-TF trend.

    condition keys:
      - alignment: "must_align" | "filter_only" (default: must_align)
      - direction: "long" | "short" (optional — auto-detect from MTF EMA)
    """
    if indicators.mtf_ema is None or indicators.mtf_price is None:
        # No MTF data — pass through (don't block)
        return True, None

    # Determine higher-TF trend direction
    htf_bullish = indicators.mtf_price > indicators.mtf_ema

    required_direction = condition.get("direction")
    if required_direction:
        if required_direction == "long":
            result = htf_bullish
        else:
            result = not htf_bullish
        return result, required_direction if result else None

    # Auto-detect: just report the trend as a filter
    direction = "long" if htf_bullish else "short"
    return True, direction


# ── India VIX filter rule ────────────────────────────────────────────────────


def _eval_vix_filter(
    condition: dict[str, Any],
    indicators: IndicatorValues,
    config: IndicatorConfig,
) -> tuple[bool, str | None]:
    """
    Evaluate India VIX range filter.

    Blocks entries when VIX is outside the acceptable range.
    High VIX -> avoid range strategies; Low VIX -> avoid momentum.

    condition keys:
      - max_vix: float (default from config.max_vix)
      - min_vix: float (default from config.min_vix)
    """
    if indicators.india_vix is None:
        # No VIX data — pass through
        return True, None

    max_vix = float(condition.get("max_vix", config.max_vix))
    min_vix = float(condition.get("min_vix", config.min_vix))

    result = min_vix <= indicators.india_vix <= max_vix
    return result, None


def _eval_time_filter(time_filter: dict[str, Any], current_time: datetime | None) -> bool:
    """Evaluate time window filter."""
    if current_time is None:
        return True  # No time check possible, pass through

    after_str = time_filter.get("after", "00:00")
    before_str = time_filter.get("before", "23:59")

    try:
        after_parts = after_str.split(":")
        before_parts = before_str.split(":")
        after_time = dt_time(int(after_parts[0]), int(after_parts[1]))
        before_time = dt_time(int(before_parts[0]), int(before_parts[1]))
    except (ValueError, IndexError):
        return True  # Invalid time format, pass through

    current = current_time.time()

    if after_time <= before_time:
        return after_time <= current <= before_time
    else:
        # Handles overnight windows (e.g., after=22:00, before=06:00)
        return current >= after_time or current <= before_time


def _check_sl_hit(
    current_price: float,
    stop_loss: float | None,
    entry_price: float | None,
) -> bool:
    """Check if stop loss has been hit."""
    if stop_loss is None or entry_price is None:
        return False
    if entry_price > stop_loss:
        # Long position: SL is below entry
        return current_price <= stop_loss
    else:
        # Short position: SL is above entry
        return current_price >= stop_loss


def _check_target_hit(
    current_price: float,
    target: float | None,
    entry_price: float | None,
) -> bool:
    """Check if target has been hit."""
    if target is None or entry_price is None:
        return False
    if entry_price < target:
        # Long position: target is above entry
        return current_price >= target
    else:
        # Short position: target is below entry
        return current_price <= target


def _compare(value: float, operator: str, threshold: float) -> bool:
    """Generic comparison operator."""
    if operator == ">":
        return value > threshold
    if operator == ">=":
        return value >= threshold
    if operator == "<":
        return value < threshold
    if operator == "<=":
        return value <= threshold
    if operator == "==":
        return abs(value - threshold) < 1e-9
    if operator in ("crosses_above", "crosses_below"):
        # For crosses, we'd need previous values — treated as simple comparison
        if operator == "crosses_above":
            return value > threshold
        return value < threshold
    return False


def _condition_description(condition: dict[str, Any]) -> str:
    """Generate human-readable description of a condition."""
    indicator = condition.get("indicator", "")
    if indicator == "ema_cross":
        return f"ema_cross_{condition.get('direction', 'any')}"
    if indicator == "rsi":
        return f"rsi {condition.get('operator', '')} {condition.get('value', '')}"
    if indicator == "donchian_break":
        return f"donchian_break_{condition.get('direction', 'any')}"
    if indicator == "atr_distance":
        return f"atr_distance_{condition.get('operator', '')}_{condition.get('multiplier', '')}"
    if indicator == "vwap_position":
        return f"vwap_{condition.get('condition', 'above')}"
    if indicator == "orb_break":
        return f"orb_break_{condition.get('direction', 'any')}"
    if indicator == "oi_change":
        return f"oi_{condition.get('condition', 'any')}"
    if indicator == "pcr_threshold":
        return f"pcr {condition.get('operator', '>')} {condition.get('value', '1.0')}"
    if indicator == "mtf_trend":
        return f"mtf_trend_{condition.get('direction', 'auto')}"
    if indicator == "vix_filter":
        return f"vix_range({condition.get('min_vix', '0')}-{condition.get('max_vix', '25')})"
    if "time_filter" in condition:
        tf = condition["time_filter"]
        return f"time_filter({tf.get('after', '')}-{tf.get('before', '')})"
    return indicator or "unknown"
