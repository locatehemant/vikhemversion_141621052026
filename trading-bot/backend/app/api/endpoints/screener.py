"""Screener API — scan F&O instruments with configurable filters."""
import logging
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/screener", tags=["screener"])


class ScreenerScanRequest(BaseModel):
    filters: list[str] = Field(default_factory=list, description="Filter names: volume_spike, oi_buildup, rsi_extreme, pcr_extreme, near_support_resistance")
    instrument_type: str | None = Field(None, description="Filter by type: index or equity")
    volume_spike_threshold: float = Field(2.0, ge=1.0, le=10.0)
    oi_change_threshold_pct: float = Field(5.0, ge=1.0, le=50.0)
    sr_threshold_pct: float = Field(2.0, ge=0.5, le=10.0)
    max_results: int = Field(50, ge=1, le=200)


class ScreenerResultItem(BaseModel):
    symbol: str
    name: str
    exchange: str
    type: str
    lot_size: int
    ltp: float
    change_pct: float
    volume: int
    avg_volume: int
    volume_ratio: float
    oi: int
    oi_change: int
    rsi: float | None
    pcr: float | None
    pcr_signal: str
    near_support: bool
    near_resistance: bool
    composite_score: float
    triggered_filters: list[str]


class ScreenerResponse(BaseModel):
    results: list[ScreenerResultItem]
    total: int
    filters_applied: list[str]


@router.get("/scan", response_model=ScreenerResponse)
async def scan_instruments(
    _: CurrentUser,
    filters: str | None = Query(None, description="Comma-separated filter names"),
    instrument_type: str | None = Query(None, alias="type"),
    volume_spike_threshold: float = Query(2.0, ge=1.0, le=10.0),
    oi_change_threshold_pct: float = Query(5.0, ge=1.0, le=50.0),
    sr_threshold_pct: float = Query(2.0, ge=0.5, le=10.0),
    max_results: int = Query(50, ge=1, le=200),
) -> ScreenerResponse:
    """
    Scan F&O instruments and return ranked results.

    Filters (comma-separated):
      - volume_spike: volume > N× 20-day average
      - oi_buildup: OI change > threshold %
      - rsi_extreme: RSI < 30 or > 70
      - pcr_extreme: PCR > 1.3 or < 0.7
      - near_support_resistance: price within N% of 20-day high/low
    """
    from app.engines.screener import scan_instruments as run_scan

    filter_list = [f.strip() for f in filters.split(",") if f.strip()] if filters else []

    results = run_scan(
        filters=filter_list or None,
        instrument_type=instrument_type,
        volume_spike_threshold=volume_spike_threshold,
        oi_change_threshold_pct=oi_change_threshold_pct,
        sr_threshold_pct=sr_threshold_pct,
        max_results=max_results,
    )

    return ScreenerResponse(
        results=results,
        total=len(results),
        filters_applied=filter_list,
    )


@router.get("/filters")
async def get_available_filters(_: CurrentUser) -> dict:
    """Return list of available screener filters with descriptions."""
    return {
        "filters": [
            {
                "name": "volume_spike",
                "label": "Volume Spike",
                "description": "Current volume exceeds N× the 20-day average volume",
            },
            {
                "name": "oi_buildup",
                "label": "OI Buildup",
                "description": "Open Interest change exceeds threshold percentage",
            },
            {
                "name": "rsi_extreme",
                "label": "RSI Extreme",
                "description": "RSI below 30 (oversold) or above 70 (overbought)",
            },
            {
                "name": "pcr_extreme",
                "label": "PCR Extreme",
                "description": "Put-Call Ratio above 1.3 (bullish) or below 0.7 (bearish)",
            },
            {
                "name": "near_support_resistance",
                "label": "Near S/R",
                "description": "Price within threshold % of 20-day high (resistance) or low (support)",
            },
        ]
    }
