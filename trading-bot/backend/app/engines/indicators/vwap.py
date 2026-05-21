"""
VWAP (Volume-Weighted Average Price) indicator.

Computes session VWAP from intraday OHLCV candles:
  VWAP = Σ(typical_price × volume) / Σ(volume)
  typical_price = (high + low + close) / 3

Also provides VWAP bands (±1σ, ±2σ) for support/resistance identification.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class VWAPResult:
    """VWAP computation result."""

    vwap: float
    upper_band_1: float  # +1 std dev
    lower_band_1: float  # -1 std dev
    upper_band_2: float  # +2 std dev
    lower_band_2: float  # -2 std dev


def compute_vwap(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
) -> VWAPResult | None:
    """
    Compute session VWAP with standard deviation bands.

    All lists must be the same length and represent intraday candles
    for a single session (reset at session open).

    Returns None if inputs are empty or volumes sum to zero.
    """
    n = len(closes)
    if n == 0 or len(highs) != n or len(lows) != n or len(volumes) != n:
        return None

    cum_vol = 0.0
    cum_tp_vol = 0.0
    cum_tp2_vol = 0.0

    for i in range(n):
        tp = (highs[i] + lows[i] + closes[i]) / 3.0
        v = volumes[i]
        cum_vol += v
        cum_tp_vol += tp * v
        cum_tp2_vol += tp * tp * v

    if cum_vol <= 0:
        return None

    vwap = cum_tp_vol / cum_vol
    # Variance = E[X²] - E[X]²
    variance = max(cum_tp2_vol / cum_vol - vwap * vwap, 0.0)
    std = variance ** 0.5

    return VWAPResult(
        vwap=round(vwap, 4),
        upper_band_1=round(vwap + std, 4),
        lower_band_1=round(vwap - std, 4),
        upper_band_2=round(vwap + 2 * std, 4),
        lower_band_2=round(vwap - 2 * std, 4),
    )


def compute_vwap_simple(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
) -> float | None:
    """Compute plain VWAP value (no bands). Returns None on empty/zero-volume input."""
    n = len(closes)
    if n == 0 or len(highs) != n or len(lows) != n or len(volumes) != n:
        return None

    cum_vol = 0.0
    cum_tp_vol = 0.0
    for i in range(n):
        tp = (highs[i] + lows[i] + closes[i]) / 3.0
        cum_vol += volumes[i]
        cum_tp_vol += tp * volumes[i]

    if cum_vol <= 0:
        return None
    return cum_tp_vol / cum_vol
