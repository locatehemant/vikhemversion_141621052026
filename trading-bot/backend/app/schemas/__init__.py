from __future__ import annotations
import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from pydantic import BaseModel, EmailStr, Field, field_validator


# ── User ──────────────────────────────────────────────────────────────────────

class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    role: Literal["admin", "trader", "user"] = "trader"

    @field_validator("username")
    @classmethod
    def username_alphanumeric(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z0-9_-]+$", v):
            raise ValueError("Username may only contain letters, digits, hyphens and underscores")
        return v

    @field_validator("password")
    @classmethod
    def password_complexity(cls, v: str) -> str:
        errors = []
        if not re.search(r"[A-Z]", v):
            errors.append("at least one uppercase letter")
        if not re.search(r"[a-z]", v):
            errors.append("at least one lowercase letter")
        if not re.search(r"\d", v):
            errors.append("at least one digit")
        if not re.search(r"[!@#$%^&*(),.?\":{}|<>_\-\[\]\\;'/`~=+]", v):
            errors.append("at least one special character")
        if errors:
            raise ValueError(f"Password must contain: {', '.join(errors)}")
        return v


class UserRead(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Auth ──────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str
    totp_code: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TOTPSetupResponse(BaseModel):
    secret: str
    uri: str


class TOTPConfirmRequest(BaseModel):
    totp_code: str
    current_password: str  # Re-auth required (S-4)


# ── Kite OAuth ────────────────────────────────────────────────────────────────

class KiteCallbackRequest(BaseModel):
    request_token: str


class KiteCallbackResponse(BaseModel):
    access_token: str
    user_type: str
    user_name: str


# ── Strategy ─────────────────────────────────────────────────────────────────

class StrategyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    config: dict = Field(default_factory=dict, max_length=50)  # S-16: max 50 top-level keys
    automation_mode: Literal["auto", "semi_auto", "manual"] = "semi_auto"
    wallet_type: Literal["paper", "real"] = "paper"
    position_sizing_method: Literal["kelly", "half_kelly", "fixed"] = "half_kelly"
    broker_type: Literal["kite", "delta", "dhan", "auto"] = "auto"  # Dual broker routing
    portfolio_id: uuid.UUID | None = None

    @field_validator("config")
    @classmethod
    def config_size_guard(cls, v: dict) -> dict:
        import json
        serialized = json.dumps(v)
        if len(serialized) > 65536:  # 64 KB max
            raise ValueError("Strategy config must not exceed 64 KB")
        return v


class StrategyRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    config: dict
    automation_mode: str
    wallet_type: str
    position_sizing_method: str
    broker_type: str
    is_active: bool
    is_deleted: bool
    portfolio_id: uuid.UUID | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class StrategyToggle(BaseModel):
    is_active: bool


class StrategyUpdate(BaseModel):
    name: str | None = None
    config: dict | None = None
    automation_mode: Literal["auto", "semi_auto", "manual"] | None = None
    wallet_type: Literal["paper", "real"] | None = None
    position_sizing_method: Literal["kelly", "half_kelly", "fixed"] | None = None
    broker_type: Literal["kite", "delta", "dhan", "auto"] | None = None
    portfolio_id: uuid.UUID | None = None

    @field_validator("config")
    @classmethod
    def config_size_guard(cls, v: dict | None) -> dict | None:
        if v is None:
            return v
        import json
        serialized = json.dumps(v)
        if len(serialized) > 65536:  # 64 KB max
            raise ValueError("Strategy config must not exceed 64 KB")
        return v


class OHLCVBar(BaseModel):
    datetime: str | None = None
    open: float
    high: float
    low: float
    close: float
    volume: float


class BacktestRequest(BaseModel):
    strategy_type: Literal["ema_cross", "rsi", "breakout", "ema_crossover", "rsi_mean_reversion", "donchian_breakout", "options_selling", "momentum", "macd"] = "ema_cross"
    strategy_params: dict[str, Any] = Field(default_factory=dict)
    history: list[OHLCVBar] = Field(default_factory=list)
    period: str = "6mo"
    interval: str = "1d"
    initial_cash: float = 1_000_000.0
    commission_pct: float = 0.0005
    risk_free_rate: float = 0.065
    backtest_engine: Literal["vectorbt"] = "vectorbt"


class BacktestResponse(BaseModel):
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_win: float
    avg_loss: float
    expectancy: float
    max_drawdown_pct: float
    sharpe_ratio: float
    profit_factor: float
    total_return_pct: float
    avg_trade_duration_bars: float
    equity_curve: list[dict[str, Any]] = Field(default_factory=list)
    trade_log: list[dict[str, Any]] = Field(default_factory=list)


class OptimizeRequest(BaseModel):
    parameter_ranges: dict[str, list[float]] = Field(
        ...,
        description="Parameter ranges as {param_name: [start, stop, step]}",
    )
    period: str = "6mo"
    initial_capital: float = 100_000.0
    strategy_type: Literal["ema_cross", "rsi", "breakout", "ema_crossover", "rsi_mean_reversion", "donchian_breakout", "options_selling", "momentum", "macd"] = "ema_cross"
    commission_pct: float = 0.0005
    backtest_engine: Literal["vectorbt"] = "vectorbt"

    @field_validator("parameter_ranges")
    @classmethod
    def validate_ranges(cls, v: dict[str, list[float]]) -> dict[str, list[float]]:
        if not v:
            raise ValueError("parameter_ranges must not be empty")
        for name, range_spec in v.items():
            if len(range_spec) != 3:
                raise ValueError(f"Parameter '{name}' must have [start, stop, step] format")
            start, stop, step = range_spec
            if step <= 0:
                raise ValueError(f"Parameter '{name}' step must be positive")
            if start >= stop:
                raise ValueError(f"Parameter '{name}' start must be less than stop")
            # Limit total combinations to prevent abuse
            num_values = int((stop - start) / step) + 1
            if num_values > 50:
                raise ValueError(f"Parameter '{name}' produces too many values ({num_values}). Max 50 per param.")
        # Limit total combinations
        total_combos = 1
        for range_spec in v.values():
            start, stop, step = range_spec
            total_combos *= int((stop - start) / step) + 1
        if total_combos > 500:
            raise ValueError(f"Total parameter combinations ({total_combos}) exceeds maximum of 500")
        return v


class OptimizeResult(BaseModel):
    best_params: dict[str, float]
    best_sharpe: float
    best_win_rate: float
    best_profit_factor: float
    best_total_return_pct: float
    results_grid: list[dict[str, Any]]
    total_combinations: int


class BacktestCompareRequest(BaseModel):
    """Run the same config across multiple strategy types for comparison."""
    strategy_types: list[Literal[
        "ema_cross", "rsi", "breakout", "ema_crossover", "rsi_mean_reversion",
        "donchian_breakout", "options_selling", "momentum", "macd",
    ]] = Field(..., min_length=2, max_length=8)
    strategy_params: dict[str, Any] = Field(default_factory=dict)
    history: list[OHLCVBar] = Field(default_factory=list)
    period: str = "6mo"
    interval: str = "1d"
    initial_cash: float = 1_000_000.0
    commission_pct: float = 0.0005
    backtest_engine: Literal["vectorbt"] = "vectorbt"


class BacktestCompareItem(BaseModel):
    strategy_type: str
    total_trades: int
    win_rate: float
    sharpe_ratio: float
    max_drawdown_pct: float
    profit_factor: float
    total_return_pct: float
    expectancy: float
    avg_trade_duration_bars: float
    error: str | None = None


class BacktestCompareResponse(BaseModel):
    results: list[BacktestCompareItem]


# ── Strategy Performance ──────────────────────────────────────────────────────

class TradeRead(BaseModel):
    id: uuid.UUID
    instrument: str
    direction: str
    entry_price: Decimal
    exit_price: Decimal | None = None
    stop_loss: Decimal
    target: Decimal
    quantity: int
    status: str
    pnl: Decimal | None = None
    wallet_type: str
    created_at: datetime
    closed_at: datetime | None = None

    model_config = {"from_attributes": True}


class StrategyPerformanceResponse(BaseModel):
    strategy_id: str
    strategy_name: str
    is_active: bool
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    avg_pnl: float
    max_drawdown_pct: float
    sharpe_ratio: float
    profit_factor: float
    avg_trade_duration_minutes: float
    open_trades: list[TradeRead] = Field(default_factory=list)
    daily_pnl: list[dict[str, Any]] = Field(default_factory=list)
    recent_trades: list[TradeRead] = Field(default_factory=list)
    last_heartbeat: str | None = None
    worker_status: str = "unknown"


class StrategySummaryResponse(BaseModel):
    id: str
    name: str
    is_active: bool
    automation_mode: str
    wallet_type: str
    today_pnl: float
    total_pnl: float
    open_positions_count: int
    win_rate: float


class WalletCreate(BaseModel):
    name: str = Field(default="My Wallet", min_length=1, max_length=100)
    wallet_type: Literal["paper", "real"] = "paper"
    currency: str = "INR"
    initial_balance: Decimal = Field(default=0)
    portfolio_id: uuid.UUID | None = None

    @field_validator("currency")
    @classmethod
    def currency_upper(cls, v: str) -> str:
        return v.upper()

    @field_validator("initial_balance")
    @classmethod
    def non_negative_balance(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("initial_balance must be 0 or greater")
        return v


class WalletRead(BaseModel):
    id: uuid.UUID
    name: str
    wallet_type: str
    currency: str
    balance: Decimal
    initial_balance: Decimal
    portfolio_id: uuid.UUID | None = None

    model_config = {"from_attributes": True}


# ── Signal ────────────────────────────────────────────────────────────────────

class SignalRead(BaseModel):
    id: uuid.UUID
    strategy_id: uuid.UUID
    instrument: str
    direction: str
    entry: Decimal
    stop_loss: Decimal
    target: Decimal
    rr_ratio: Decimal
    confidence_score: int | None
    valid_until: datetime          # STV-1
    guiding_factors: list[str] | None  # STV-2
    status: str
    block_reason: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Trade ─────────────────────────────────────────────────────────────────────

class TradeRead(BaseModel):
    id: uuid.UUID
    instrument: str
    direction: str
    entry_price: Decimal
    exit_price: Decimal | None
    stop_loss: Decimal
    target: Decimal
    quantity: int
    status: str
    wallet_type: str
    broker_name: str | None
    pnl: Decimal | None
    slippage: Decimal | None
    created_at: datetime
    closed_at: datetime | None

    model_config = {"from_attributes": True}


# ── Kill Switch ───────────────────────────────────────────────────────────────

class KillRequest(BaseModel):
    scope: Literal["global", "instrument", "trade"]
    instrument: str | None = None
    trade_id: str | None = None

    @field_validator("instrument")
    @classmethod
    def instrument_required_for_scope(cls, v: str | None, info) -> str | None:
        if info.data.get("scope") == "instrument" and not v:
            raise ValueError("instrument is required for scope='instrument'")
        return v

    @field_validator("trade_id")
    @classmethod
    def trade_id_required_for_scope(cls, v: str | None, info) -> str | None:
        if info.data.get("scope") == "trade" and not v:
            raise ValueError("trade_id is required for scope='trade'")
        return v


class KillResponse(BaseModel):
    scope: str
    positions_closed: int
    orders_cancelled: int
    timestamp: datetime
    instrument: str | None = None
    trade_id: str | None = None


# ── Wallet Update ────────────────────────────────────────────────────────────

class WalletUpdate(BaseModel):
    """Update wallet balance or metadata."""
    name: str | None = Field(default=None, min_length=1, max_length=100)
    balance: Decimal | None = None
    initial_balance: Decimal | None = None

    @field_validator("balance")
    @classmethod
    def validate_balance(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v < 0:
            raise ValueError("balance must be 0 or greater")
        return v

    @field_validator("initial_balance")
    @classmethod
    def validate_initial_balance(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v < 0:
            raise ValueError("initial_balance must be 0 or greater")
        return v


# ── Portfolio ─────────────────────────────────────────────────────────────────

class PortfolioCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    instruments: list[str] = Field(default_factory=list)


class PortfolioRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    instruments: list[str] = Field(default_factory=list)
    created_at: datetime

    model_config = {"from_attributes": True}


class PortfolioUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    is_active: bool | None = None
    instruments: list[str] | None = None


class PortfolioDetail(PortfolioRead):
    """Portfolio with nested strategies, wallets, and performance metrics."""
    strategies: list[StrategyRead] = []
    wallets: list[WalletRead] = []
    performance: "PortfolioPerformance | None" = None


class PortfolioPerformance(BaseModel):
    total_pnl: float
    win_rate: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    max_drawdown: float
    daily_pnl: list[dict[str, Any]] = []
    strategy_performance: list[dict[str, Any]] = []


class AssignToPortfolio(BaseModel):
    """Assign strategies or wallets to a portfolio."""
    strategy_ids: list[uuid.UUID] = []
    wallet_ids: list[uuid.UUID] = []


# ── Signal Approval ───────────────────────────────────────────────────────────

class SignalApproveRequest(BaseModel):
    """Approve a pending signal for execution."""
    pass


class SignalRejectRequest(BaseModel):
    """Reject a pending signal."""
    reason: str | None = Field(default=None, max_length=500)


# ── Manual Trade ──────────────────────────────────────────────────────────────

class ManualTradeRequest(BaseModel):
    """Place a manual trade directly (bypasses signal engine)."""
    instrument: str = Field(min_length=1, max_length=50)
    direction: Literal["long", "short"]
    quantity: int = Field(gt=0, le=10000)
    order_type: Literal["market", "limit", "sl"] = "market"
    price: float | None = None  # Required for limit/sl orders
    wallet_id: uuid.UUID
    strategy_id: uuid.UUID | None = None  # Optional — associate with existing strategy
    stop_loss: float | None = None
    target: float | None = None

    @field_validator("price")
    @classmethod
    def price_required_for_limit(cls, v: float | None, info) -> float | None:
        if info.data.get("order_type") in ("limit", "sl") and v is None:
            raise ValueError("price is required for limit and sl order types")
        if v is not None and v <= 0:
            raise ValueError("price must be positive")
        return v
