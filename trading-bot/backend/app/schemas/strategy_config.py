"""
Pydantic validation model for strategy config (12F.4).

Validates strategy.config JSON fields on create/update,
returning descriptive 422 errors for invalid values.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class StrategyConfig(BaseModel):
    """Validates the JSON `config` dict stored in strategies.config column."""

    model_config = ConfigDict(extra="allow")  # Allow unknown keys for forward compat

    # Instrument / general
    instrument: str = "NIFTY"
    direction: Literal["long", "short"] | None = None
    lot_size: int = Field(default=1, ge=1)
    min_rr_ratio: float = Field(default=2.0, ge=1.0)
    capital_allocated: float = Field(default=100000, ge=1000)
    broker_type: Literal["kite", "delta", "dhan", "auto"] = "auto"

    # Indicators
    ema_fast_period: int = Field(default=9, ge=2, le=100)
    ema_slow_period: int = Field(default=21, ge=5, le=500)
    rsi_period: int = Field(default=14, ge=2, le=50)
    rsi_overbought: int = Field(default=70, ge=50, le=95)
    rsi_oversold: int = Field(default=30, ge=5, le=50)
    donchian_length: int = Field(default=20, ge=5, le=100)
    atr_period: int = Field(default=14, ge=5, le=50)
    atr_sl_multiplier: float = Field(default=1.5, ge=0.5, le=5.0)

    # Position sizing
    historical_win_rate: float = Field(default=0.5, ge=0.0, le=1.0)
    slippage_pct: float = Field(default=0.0005, ge=0.0, le=0.01)
    commission_pct: float = Field(default=0.0005, ge=0.0, le=0.01)
    vix: float = Field(default=14.0, ge=0.0, le=100.0)

    # Rules (optional, validated structurally elsewhere)
    entry_rules: dict[str, Any] | None = None
    exit_rules: dict[str, Any] | None = None
    sl_method: Literal["fixed", "atr", "support"] = "fixed"

    # Schedule
    trading_hours_start: str | None = None  # "09:30"
    trading_hours_end: str | None = None    # "15:00"
