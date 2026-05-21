"""
India Market Screener engine.

Scans F&O instruments from the registry, fetches live quotes via DataSourceManager,
applies user-selected filters, and returns a ranked list with composite scores.

Filters:
  - volume_spike:  today's volume > N× average volume
  - oi_buildup:    OI change > threshold (bullish/bearish buildup)
  - rsi_extreme:   RSI < 30 (oversold) or RSI > 70 (overbought)
  - pcr_extreme:   PCR > 1.3 (bullish contrarian) or PCR < 0.7 (bearish contrarian)
  - near_support_resistance: price within N% of recent high/low
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from app.data.instrument_registry import INSTRUMENT_REGISTRY, get_lot_size
from app.data.source_manager import get_source_manager
from app.engines.signal_engine import compute_rsi, compute_ema, compute_atr
from app.engines.max_pain import pcr_signal

logger = logging.getLogger(__name__)

FilterName = Literal[
    "volume_spike", "oi_buildup", "rsi_extreme", "pcr_extreme", "near_support_resistance"
]


@dataclass
class ScreenerResult:
    """A single screener row for one instrument."""
    symbol: str
    name: str
    exchange: str
    instrument_type: str
    lot_size: int
    ltp: float = 0.0
    change_pct: float = 0.0
    volume: int = 0
    avg_volume: int = 0
    volume_ratio: float = 0.0
    oi: int = 0
    oi_change: int = 0
    rsi: float | None = None
    pcr: float | None = None
    pcr_signal: str = "neutral"
    near_support: bool = False
    near_resistance: bool = False
    composite_score: float = 0.0
    triggered_filters: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "exchange": self.exchange,
            "type": self.instrument_type,
            "lot_size": self.lot_size,
            "ltp": self.ltp,
            "change_pct": round(self.change_pct, 2),
            "volume": self.volume,
            "avg_volume": self.avg_volume,
            "volume_ratio": round(self.volume_ratio, 2),
            "oi": self.oi,
            "oi_change": self.oi_change,
            "rsi": round(self.rsi, 2) if self.rsi is not None else None,
            "pcr": round(self.pcr, 2) if self.pcr is not None else None,
            "pcr_signal": self.pcr_signal,
            "near_support": self.near_support,
            "near_resistance": self.near_resistance,
            "composite_score": round(self.composite_score, 1),
            "triggered_filters": self.triggered_filters,
        }


def _get_fno_instruments() -> list[dict]:
    """Return only India-market instruments with F&O (has_options=True, non-crypto)."""
    return [
        inst for inst in INSTRUMENT_REGISTRY
        if inst.get("has_options") and inst.get("type") != "crypto"
    ]


def _compute_volume_ratio(current_vol: int, historical: list[dict]) -> float:
    """Compute ratio of current volume to 20-day average volume."""
    if not historical:
        return 0.0
    volumes = [bar.get("volume", 0) for bar in historical[-20:]]
    avg = sum(volumes) / len(volumes) if volumes else 0
    if avg <= 0:
        return 0.0
    return current_vol / avg


def _check_near_support_resistance(
    price: float, historical: list[dict], threshold_pct: float = 2.0
) -> tuple[bool, bool]:
    """Check if price is within threshold_pct of 20-day high (resistance) or low (support)."""
    if not historical or price <= 0:
        return False, False
    recent = historical[-20:]
    highs = [bar.get("high", 0) for bar in recent if bar.get("high")]
    lows = [bar.get("low", float("inf")) for bar in recent if bar.get("low")]
    if not highs or not lows:
        return False, False

    high_20 = max(highs)
    low_20 = min(lows)

    near_support = low_20 > 0 and abs(price - low_20) / low_20 * 100 <= threshold_pct
    near_resistance = high_20 > 0 and abs(price - high_20) / high_20 * 100 <= threshold_pct
    return near_support, near_resistance


def _compute_composite_score(result: ScreenerResult) -> float:
    """
    Compute a composite score 0–100 based on how many filters triggered
    and the strength of each signal.
    """
    score = 0.0

    # Volume spike component (0–25)
    if result.volume_ratio >= 3.0:
        score += 25
    elif result.volume_ratio >= 2.0:
        score += 15
    elif result.volume_ratio >= 1.5:
        score += 8

    # OI buildup component (0–25)
    if result.oi > 0 and result.oi_change != 0:
        oi_change_pct = abs(result.oi_change) / result.oi * 100 if result.oi > 0 else 0
        if oi_change_pct >= 10:
            score += 25
        elif oi_change_pct >= 5:
            score += 15
        elif oi_change_pct >= 2:
            score += 8

    # RSI extreme component (0–20)
    if result.rsi is not None:
        if result.rsi <= 25 or result.rsi >= 75:
            score += 20
        elif result.rsi <= 30 or result.rsi >= 70:
            score += 12

    # PCR extreme component (0–15)
    if result.pcr_signal in ("bullish_extreme", "bearish_extreme"):
        score += 15
    elif result.pcr is not None and (result.pcr > 1.2 or result.pcr < 0.8):
        score += 8

    # Near S/R component (0–15)
    if result.near_support:
        score += 15
    if result.near_resistance:
        score += 10

    return min(score, 100.0)


def scan_instruments(
    filters: list[FilterName] | None = None,
    instrument_type: str | None = None,
    volume_spike_threshold: float = 2.0,
    oi_change_threshold_pct: float = 5.0,
    sr_threshold_pct: float = 2.0,
    max_results: int = 50,
) -> list[dict[str, Any]]:
    """
    Run the screener scan across all F&O instruments.

    Args:
        filters: list of filter names to apply. If None/empty, return all with scores.
        instrument_type: optional filter by 'index' or 'equity'.
        volume_spike_threshold: volume ratio threshold for volume_spike filter.
        oi_change_threshold_pct: OI change % threshold for oi_buildup filter.
        sr_threshold_pct: % proximity to S/R levels.
        max_results: maximum number of results to return.

    Returns:
        list of ScreenerResult dicts, sorted by composite_score descending.
    """
    manager = get_source_manager()
    instruments = _get_fno_instruments()

    if instrument_type:
        instruments = [i for i in instruments if i["type"] == instrument_type]

    active_filters = set(filters) if filters else set()
    results: list[ScreenerResult] = []

    for inst in instruments:
        symbol = inst["symbol"]
        try:
            result = _scan_single_instrument(
                manager, inst, active_filters,
                volume_spike_threshold, oi_change_threshold_pct, sr_threshold_pct,
            )
            if result is not None:
                results.append(result)
        except Exception:
            logger.warning("Screener: failed to scan %s", symbol, exc_info=True)
            continue

    # Sort by composite score descending
    results.sort(key=lambda r: r.composite_score, reverse=True)
    return [r.to_dict() for r in results[:max_results]]


def _scan_single_instrument(
    manager: Any,
    inst: dict,
    active_filters: set[str],
    volume_spike_threshold: float,
    oi_change_threshold_pct: float,
    sr_threshold_pct: float,
) -> ScreenerResult | None:
    """Scan a single instrument and return ScreenerResult or None if no filters match."""
    symbol = inst["symbol"]
    result = ScreenerResult(
        symbol=symbol,
        name=inst.get("name", symbol),
        exchange=inst.get("exchange", "NSE"),
        instrument_type=inst.get("type", "equity"),
        lot_size=get_lot_size(symbol),
    )

    # Fetch real-time price
    price_data = manager.get_realtime_price(symbol)
    if not price_data:
        return None

    result.ltp = price_data.get("close", 0) or price_data.get("last_price", 0) or 0
    if result.ltp <= 0:
        return None

    prev_close = price_data.get("prev_close", 0) or price_data.get("open", 0)
    if prev_close and prev_close > 0:
        result.change_pct = (result.ltp - prev_close) / prev_close * 100
    result.volume = int(price_data.get("volume", 0))

    # Fetch historical data for RSI, volume avg, S/R
    to_dt = date.today()
    from_dt = to_dt - timedelta(days=30)
    historical = manager.get_historical_data(symbol, from_dt, to_dt)

    # Compute RSI from close prices
    if historical and len(historical) >= 15:
        closes = [bar.get("close", 0) for bar in historical if bar.get("close")]
        if len(closes) >= 15:
            result.rsi = compute_rsi(closes, 14)

    # Volume analysis
    if historical:
        result.volume_ratio = _compute_volume_ratio(result.volume, historical)
        volumes = [bar.get("volume", 0) for bar in historical[-20:]]
        result.avg_volume = int(sum(volumes) / len(volumes)) if volumes else 0

    # Support / Resistance proximity
    result.near_support, result.near_resistance = _check_near_support_resistance(
        result.ltp, historical, sr_threshold_pct,
    )

    # Fetch option chain for OI and PCR data
    try:
        chain_data = manager.get_option_chain(symbol)
        if chain_data:
            chain = chain_data if isinstance(chain_data, list) else chain_data.get("data", [])
            if chain:
                total_call_oi = sum(int(r.get("call_oi", 0) or r.get("oi", 0))
                                    for r in chain if r.get("option_type", "CE") == "CE")
                total_put_oi = sum(int(r.get("put_oi", 0) or r.get("oi", 0))
                                   for r in chain if r.get("option_type", "PE") == "PE")

                # Handle grouped chain format (strike → call_oi, put_oi)
                if not total_call_oi and not total_put_oi:
                    total_call_oi = sum(int(r.get("call_oi", 0)) for r in chain)
                    total_put_oi = sum(int(r.get("put_oi", 0)) for r in chain)

                result.oi = total_call_oi + total_put_oi

                # OI change (if available)
                oi_change_calls = sum(int(r.get("call_change_oi", 0) or r.get("change_oi", 0))
                                      for r in chain if r.get("option_type", "CE") == "CE")
                oi_change_puts = sum(int(r.get("put_change_oi", 0) or r.get("change_oi", 0))
                                     for r in chain if r.get("option_type", "PE") == "PE")
                if not oi_change_calls and not oi_change_puts:
                    oi_change_calls = sum(int(r.get("call_change_oi", 0)) for r in chain)
                    oi_change_puts = sum(int(r.get("put_change_oi", 0)) for r in chain)
                result.oi_change = oi_change_calls + oi_change_puts

                # PCR
                if total_call_oi > 0:
                    result.pcr = total_put_oi / total_call_oi
                    result.pcr_signal = pcr_signal(total_put_oi, total_call_oi)
    except Exception:
        logger.debug("Screener: option chain unavailable for %s", symbol, exc_info=True)

    # Determine which filters are triggered
    triggered = []

    if result.volume_ratio >= volume_spike_threshold:
        triggered.append("volume_spike")

    if result.oi > 0 and result.oi_change != 0:
        oi_change_pct = abs(result.oi_change) / result.oi * 100
        if oi_change_pct >= oi_change_threshold_pct:
            triggered.append("oi_buildup")

    if result.rsi is not None and (result.rsi <= 30 or result.rsi >= 70):
        triggered.append("rsi_extreme")

    if result.pcr_signal in ("bullish_extreme", "bearish_extreme"):
        triggered.append("pcr_extreme")

    if result.near_support or result.near_resistance:
        triggered.append("near_support_resistance")

    result.triggered_filters = triggered

    # Compute composite score
    result.composite_score = _compute_composite_score(result)

    # If specific filters requested, only include if at least one matches
    if active_filters and not active_filters.intersection(triggered):
        return None

    return result
