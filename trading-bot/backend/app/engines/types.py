"""Shared types for backtesting engines."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BacktestResult:
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_win: float
    avg_loss: float
    expectancy: float        # avg profit per trade
    max_drawdown_pct: float
    sharpe_ratio: float
    profit_factor: float
    total_return_pct: float
    avg_trade_duration_bars: float
    equity_curve: list = field(default_factory=list)
    trade_log: list = field(default_factory=list)
