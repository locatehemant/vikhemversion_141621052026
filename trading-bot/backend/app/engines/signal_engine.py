"""
Signal Engine — core trade signal computation with configurable indicators.

Rules (Plan-1.md):
  - Entry/target enforces minimum 2:1 reward-to-risk ratio.
  - SL = min(nearest S/R level distance, 1% of capital per unit).
    'min' means the TIGHTER stop (smaller distance = less capital at risk).
  - Returns None if a valid signal cannot be constructed.

Configurable indicator parameters (read from strategy.config):
  - ema_fast_period (default: 9)
  - ema_slow_period (default: 21)
  - rsi_period (default: 14)
  - rsi_overbought (default: 70)
  - rsi_oversold (default: 30)
  - donchian_length (default: 20)
  - atr_period (default: 14)
  - atr_sl_multiplier (default: 1.5)
  - custom_support_levels (optional: list of prices)
  - custom_resistance_levels (optional: list of prices)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Direction = Literal["long", "short"]
MIN_RR_RATIO = 2.0

# ── Default indicator parameters ──────────────────────────────────────────────

DEFAULT_INDICATOR_PARAMS = {
    "ema_fast_period": 9,
    "ema_slow_period": 21,
    "rsi_period": 14,
    "rsi_overbought": 70,
    "rsi_oversold": 30,
    "donchian_length": 20,
    "atr_period": 14,
    "atr_sl_multiplier": 1.5,
    "vwap_enabled": False,
}


@dataclass
class IndicatorConfig:
    """Resolved indicator parameters from strategy config with defaults."""

    ema_fast_period: int = 9
    ema_slow_period: int = 21
    rsi_period: int = 14
    rsi_overbought: float = 70.0
    rsi_oversold: float = 30.0
    donchian_length: int = 20
    atr_period: int = 14
    atr_sl_multiplier: float = 1.5
    vwap_enabled: bool = False
    custom_support_levels: list[float] = field(default_factory=list)
    custom_resistance_levels: list[float] = field(default_factory=list)
    # ORB parameters
    orb_minutes: int = 15
    # MTF parameters
    mtf_higher_tf: str = "1D"  # "4H" or "1D"
    mtf_ema_period: int = 21
    # VIX filter parameters
    max_vix: float = 25.0
    min_vix: float = 0.0

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> "IndicatorConfig":
        """Build indicator config from strategy config dict, applying defaults."""
        return cls(
            ema_fast_period=int(config.get("ema_fast_period", 9)),
            ema_slow_period=int(config.get("ema_slow_period", 21)),
            rsi_period=int(config.get("rsi_period", 14)),
            rsi_overbought=float(config.get("rsi_overbought", 70)),
            rsi_oversold=float(config.get("rsi_oversold", 30)),
            donchian_length=int(config.get("donchian_length", 20)),
            atr_period=int(config.get("atr_period", 14)),
            atr_sl_multiplier=float(config.get("atr_sl_multiplier", 1.5)),
            vwap_enabled=bool(config.get("vwap_enabled", False)),
            custom_support_levels=list(config.get("custom_support_levels", [])),
            custom_resistance_levels=list(config.get("custom_resistance_levels", [])),
            orb_minutes=int(config.get("orb_minutes", 15)),
            mtf_higher_tf=str(config.get("mtf_higher_tf", "1D")),
            mtf_ema_period=int(config.get("mtf_ema_period", 21)),
            max_vix=float(config.get("max_vix", 25.0)),
            min_vix=float(config.get("min_vix", 0.0)),
        )


# ── Indicator computation functions ───────────────────────────────────────────

@dataclass
class IndicatorValues:
    """Computed indicator values from price history."""

    ema_fast: float | None = None
    ema_slow: float | None = None
    ema_cross: str | None = None  # "bullish", "bearish", or None
    rsi: float | None = None
    donchian_high: float | None = None
    donchian_low: float | None = None
    atr: float | None = None
    vwap: float | None = None
    current_price: float = 0.0
    # ORB (Opening Range Breakout) fields
    orb_high: float | None = None
    orb_low: float | None = None
    # OI (Open Interest) fields
    call_oi_change: float | None = None  # change in call OI at ATM
    put_oi_change: float | None = None  # change in put OI at ATM
    price_change_pct: float | None = None  # % price change for OI interpretation
    # PCR (Put-Call Ratio)
    pcr: float | None = None
    prev_pcr: float | None = None  # previous PCR for crosses
    # MTF (Multi-Timeframe)
    mtf_ema: float | None = None  # EMA on higher timeframe
    mtf_price: float | None = None  # higher-TF close
    # India VIX
    india_vix: float | None = None


def compute_ema(prices: list[float], period: int) -> float | None:
    """Compute Exponential Moving Average for the given period."""
    if len(prices) < period:
        return None
    multiplier = 2.0 / (period + 1)
    ema = sum(prices[:period]) / period  # SMA seed
    for price in prices[period:]:
        ema = (price - ema) * multiplier + ema
    return ema


def compute_rsi(prices: list[float], period: int) -> float | None:
    """Compute Relative Strength Index."""
    if len(prices) < period + 1:
        return None
    gains = []
    losses = []
    for i in range(1, len(prices)):
        change = prices[i] - prices[i - 1]
        if change > 0:
            gains.append(change)
            losses.append(0.0)
        else:
            gains.append(0.0)
            losses.append(abs(change))

    # Use exponential (Wilder's) smoothing
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def compute_donchian(highs: list[float], lows: list[float], length: int) -> tuple[float | None, float | None]:
    """Compute Donchian channel high/low over the given length."""
    if len(highs) < length or len(lows) < length:
        return None, None
    return max(highs[-length:]), min(lows[-length:])


def compute_atr(highs: list[float], lows: list[float], closes: list[float], period: int) -> float | None:
    """Compute Average True Range."""
    if len(highs) < period + 1 or len(lows) < period + 1 or len(closes) < period + 1:
        return None
    true_ranges = []
    for i in range(1, len(highs)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        true_ranges.append(tr)
    if len(true_ranges) < period:
        return None
    # Wilder's smoothing
    atr = sum(true_ranges[:period]) / period
    for tr in true_ranges[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def compute_vwap(prices: list[float], volumes: list[float]) -> float | None:
    """Compute Volume-Weighted Average Price."""
    if not prices or not volumes or len(prices) != len(volumes):
        return None
    total_pv = sum(p * v for p, v in zip(prices, volumes))
    total_vol = sum(volumes)
    if total_vol == 0:
        return None
    return total_pv / total_vol


def compute_indicators(
    closes: list[float],
    highs: list[float] | None = None,
    lows: list[float] | None = None,
    volumes: list[float] | None = None,
    config: IndicatorConfig | None = None,
) -> IndicatorValues:
    """
    Compute all configured indicators from price history.

    Args:
        closes: List of closing prices (oldest first).
        highs: List of high prices.
        lows: List of low prices.
        volumes: List of volume values.
        config: Indicator configuration parameters.

    Returns:
        IndicatorValues with all computed indicator values.
    """
    if config is None:
        config = IndicatorConfig()

    result = IndicatorValues()
    if not closes:
        return result

    result.current_price = closes[-1]

    # EMA
    result.ema_fast = compute_ema(closes, config.ema_fast_period)
    result.ema_slow = compute_ema(closes, config.ema_slow_period)

    # EMA cross detection (requires at least 2 recent values)
    if len(closes) > max(config.ema_fast_period, config.ema_slow_period) + 1:
        prev_closes = closes[:-1]
        prev_fast = compute_ema(prev_closes, config.ema_fast_period)
        prev_slow = compute_ema(prev_closes, config.ema_slow_period)
        if result.ema_fast is not None and result.ema_slow is not None and prev_fast is not None and prev_slow is not None:
            if prev_fast <= prev_slow and result.ema_fast > result.ema_slow:
                result.ema_cross = "bullish"
            elif prev_fast >= prev_slow and result.ema_fast < result.ema_slow:
                result.ema_cross = "bearish"

    # RSI
    result.rsi = compute_rsi(closes, config.rsi_period)

    # Donchian
    if highs and lows:
        result.donchian_high, result.donchian_low = compute_donchian(
            highs, lows, config.donchian_length
        )

    # ATR
    if highs and lows:
        result.atr = compute_atr(highs, lows, closes, config.atr_period)

    # VWAP
    if config.vwap_enabled and volumes:
        result.vwap = compute_vwap(closes, volumes)

    return result


def compute_signal_with_indicators(
    instrument: str,
    indicators: IndicatorValues,
    sr_levels: list[float],
    capital_allocated: float,
    quantity: int = 1,
    min_rr_ratio: float = MIN_RR_RATIO,
    indicator_config: IndicatorConfig | None = None,
    atr_based_sl: bool = False,
    override_direction: Direction | None = None,
) -> "TradeSignal | None":
    """
    Compute a trade signal using indicator values to determine direction.

    If indicators suggest a trade, computes SL/target using the standard
    compute_signal() logic with optional ATR-based stop loss.

    Args:
        override_direction: If provided (from evaluate_entry_rules), use this
            direction instead of re-deriving from raw indicators.
    """
    if indicator_config is None:
        indicator_config = IndicatorConfig()

    # Use override direction (from rules engine) or derive from indicators
    if override_direction is not None:
        direction = override_direction
    else:
        direction = _determine_direction_from_indicators(indicators, indicator_config)
        if direction is None:
            return None

    entry_price = indicators.current_price

    # Merge custom S/R levels from config
    combined_sr = list(sr_levels)
    combined_sr.extend(indicator_config.custom_support_levels)
    combined_sr.extend(indicator_config.custom_resistance_levels)

    # If ATR-based SL is enabled and ATR is available, use it
    if atr_based_sl and indicators.atr is not None:
        return _compute_signal_with_atr_sl(
            instrument=instrument,
            direction=direction,
            entry_price=entry_price,
            atr=indicators.atr,
            atr_multiplier=indicator_config.atr_sl_multiplier,
            capital_allocated=capital_allocated,
            quantity=quantity,
            min_rr_ratio=min_rr_ratio,
        )

    return compute_signal(
        instrument=instrument,
        direction=direction,
        entry_price=entry_price,
        sr_levels=combined_sr,
        capital_allocated=capital_allocated,
        quantity=quantity,
        min_rr_ratio=min_rr_ratio,
    )


def _determine_direction_from_indicators(
    indicators: IndicatorValues,
    config: IndicatorConfig,
) -> Direction | None:
    """Determine trade direction from indicator values. Returns None if no clear signal."""
    # EMA crossover takes priority
    if indicators.ema_cross == "bullish":
        return "long"
    if indicators.ema_cross == "bearish":
        return "short"

    # RSI extremes
    if indicators.rsi is not None:
        if indicators.rsi < config.rsi_oversold:
            return "long"
        if indicators.rsi > config.rsi_overbought:
            return "short"

    # Donchian breakout
    if indicators.donchian_high is not None and indicators.donchian_low is not None:
        if indicators.current_price >= indicators.donchian_high:
            return "long"
        if indicators.current_price <= indicators.donchian_low:
            return "short"

    return None


def _compute_signal_with_atr_sl(
    instrument: str,
    direction: Direction,
    entry_price: float,
    atr: float,
    atr_multiplier: float,
    capital_allocated: float,
    quantity: int,
    min_rr_ratio: float,
) -> "TradeSignal | None":
    """Compute signal using ATR-based stop loss distance."""
    if entry_price <= 0 or capital_allocated <= 0 or quantity <= 0 or atr <= 0:
        return None

    sl_distance = atr * atr_multiplier

    # Cap SL at 1% of capital per unit
    max_loss_per_unit = (capital_allocated * 0.01) / quantity
    sl_distance = min(sl_distance, max_loss_per_unit)

    if sl_distance <= 0:
        return None

    if direction == "long":
        stop_loss = entry_price - sl_distance
        target = entry_price + (min_rr_ratio * sl_distance)
    else:
        stop_loss = entry_price + sl_distance
        target = entry_price - (min_rr_ratio * sl_distance)

    reward = abs(target - entry_price)
    rr_ratio = reward / sl_distance
    if rr_ratio < min_rr_ratio:
        return None

    return TradeSignal(
        instrument=instrument,
        direction=direction,
        entry=round(entry_price, 4),
        stop_loss=round(stop_loss, 4),
        target=round(target, 4),
        risk_per_unit=round(sl_distance, 4),
        rr_ratio=round(rr_ratio, 4),
        capital_at_risk=round(sl_distance * quantity, 4),
    )


@dataclass
class TradeSignal:
    instrument: str
    direction: Direction
    entry: float
    stop_loss: float
    target: float
    risk_per_unit: float   # distance from entry to SL
    rr_ratio: float        # actual R:R (always >= MIN_RR_RATIO)
    capital_at_risk: float # total monetary risk for this trade
    # Phase 5: position sizing & confidence fields
    suggested_quantity: int = 1          # Kelly-derived lot count
    position_value: float = 0.0         # suggested_quantity * entry
    kelly_fraction: float = 0.0         # half-Kelly fraction used
    vix_multiplier: float = 1.0         # VIX scaling factor applied
    confidence_score: int | None = None # 0–100 composite confidence
    guiding_factors: list[str] = field(default_factory=list)


def _nearest_support(price: float, sr_levels: list[float]) -> float | None:
    """Return the closest S/R level strictly below price."""
    candidates = [lvl for lvl in sr_levels if lvl < price]
    return max(candidates) if candidates else None


def _nearest_resistance(price: float, sr_levels: list[float]) -> float | None:
    """Return the closest S/R level strictly above price."""
    candidates = [lvl for lvl in sr_levels if lvl > price]
    return min(candidates) if candidates else None


def compute_signal(
    instrument: str,
    direction: Direction,
    entry_price: float,
    sr_levels: list[float],
    capital_allocated: float,   # total INR/USD allocated to this trade
    quantity: int = 1,          # lot size or number of units
    min_rr_ratio: float = MIN_RR_RATIO,
) -> TradeSignal | None:
    """
    Compute a trade signal with enforced 2:1 R:R and dual-cap stop loss.

    Stop loss selection:
      sr_distance     = distance from entry to nearest S/R level
      capital_1pct    = 1% of capital_allocated / quantity  (max loss per unit)
      sl_distance     = min(sr_distance, capital_1pct)  — tighter stop wins

    Returns None when:
      - No valid S/R level exists AND capital-1% distance is zero/negative
      - Computed R:R < min_rr_ratio after applying SL
    """
    if entry_price <= 0 or capital_allocated <= 0 or quantity <= 0:
        return None

    # ── Compute the two candidate SL distances ────────────────────────────────
    max_loss_per_unit = (capital_allocated * 0.01) / quantity  # 1% of capital

    if direction == "long":
        sr_level = _nearest_support(entry_price, sr_levels)
        sr_distance = (entry_price - sr_level) if sr_level is not None else None
    else:
        sr_level = _nearest_resistance(entry_price, sr_levels)
        sr_distance = (sr_level - entry_price) if sr_level is not None else None

    # Choose the tighter (smaller) stop distance
    if sr_distance is not None and sr_distance > 0:
        sl_distance = min(sr_distance, max_loss_per_unit)
    elif max_loss_per_unit > 0:
        sl_distance = max_loss_per_unit
    else:
        return None  # cannot compute a valid stop

    if sl_distance <= 0:
        return None

    # ── Compute SL price and target ───────────────────────────────────────────
    if direction == "long":
        stop_loss = entry_price - sl_distance
        target = entry_price + (min_rr_ratio * sl_distance)
    else:
        stop_loss = entry_price + sl_distance
        target = entry_price - (min_rr_ratio * sl_distance)

    # ── Verify R:R ────────────────────────────────────────────────────────────
    reward = abs(target - entry_price)
    rr_ratio = reward / sl_distance

    if rr_ratio < min_rr_ratio:
        return None

    return TradeSignal(
        instrument=instrument,
        direction=direction,
        entry=round(entry_price, 4),
        stop_loss=round(stop_loss, 4),
        target=round(target, 4),
        risk_per_unit=round(sl_distance, 4),
        rr_ratio=round(rr_ratio, 4),
        capital_at_risk=round(sl_distance * quantity, 4),
    )
