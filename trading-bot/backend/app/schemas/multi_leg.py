"""Schemas for multi-leg options builder endpoints."""
from __future__ import annotations

from pydantic import BaseModel, Field
from typing import Literal


class LegInput(BaseModel):
    action: Literal["buy", "sell"]
    option_type: Literal["call", "put"]
    strike: float
    premium: float
    quantity: int = 1


class LegDetail(BaseModel):
    action: Literal["buy", "sell"]
    option_type: Literal["call", "put"]
    strike: float
    premium: float
    expiry: str
    greeks: dict = Field(default_factory=dict)
    iv: float = 0.0


class GreeksAggregate(BaseModel):
    net_delta: float = 0.0
    net_gamma: float = 0.0
    net_theta: float = 0.0
    net_vega: float = 0.0


# ── Build endpoint ────────────────────────────────────────────────────────────

class MultiLegBuildRequest(BaseModel):
    underlying: str
    template: Literal["bull_call_spread", "bear_put_spread", "iron_condor", "straddle", "strangle"]
    expiry: str | None = None
    atm_offset: int = 0
    wing_width: int = 1
    lot_size: int = 1


class MultiLegBuildResponse(BaseModel):
    strategy_type: str
    legs: list[LegDetail]
    net_premium: float
    max_profit: float
    max_loss: float
    upper_breakeven: float | None
    lower_breakeven: float | None
    lot_size: int
    margin_estimate: float = 0.0
    greeks_aggregate: GreeksAggregate
    payoff_curve: list[dict]


# ── Payoff curve endpoint ─────────────────────────────────────────────────────

class PayoffCurveRequest(BaseModel):
    legs: list[LegInput]
    lot_size: int = 1
    spot: float
    spot_range_pct: float = 10.0
    days_to_expiry: int = 7
    iv: float = 0.18


class PayoffCurveResponse(BaseModel):
    at_expiry: list[dict]
    at_t_minus_3: list[dict] = Field(default_factory=list)
    at_t_minus_7: list[dict] = Field(default_factory=list)
    breakevens: list[float]
    max_profit: float
    max_loss: float
    probability_of_profit: float | None = None


# ── Analyze endpoint ──────────────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    legs: list[LegInput]
    underlying: str
    lot_size: int = 1
    spot: float | None = None


class AnalyzeResponse(BaseModel):
    net_premium: float
    max_profit: float
    max_loss: float
    upper_breakeven: float | None
    lower_breakeven: float | None
    greeks_aggregate: GreeksAggregate
    payoff_curve: list[dict]
