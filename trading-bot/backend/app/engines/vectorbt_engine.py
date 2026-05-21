"""
Vectorbt-based backtesting engine — drop-in replacement for backtrader engine.

Provides the same BacktestResult interface (from engines/types.py) but uses
vectorized numpy/pandas operations for significantly faster backtesting.
Supports:
  - EMA crossover
  - RSI mean-reversion
  - Donchian breakout
  - Custom parameter grids for optimization

Usage:
    engine = VectorbtEngine()
    result = engine.run(ohlcv_df, strategy_params={"strategy_type": "ema_cross", "fast_period": 9})
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from app.engines.types import BacktestResult


class VectorbtEngine:
    """Vectorized backtesting engine using vectorbt."""

    def run(
        self,
        ohlcv_df: pd.DataFrame,
        strategy_params: dict[str, Any] | None = None,
        initial_cash: float = 1_000_000.0,
        strategy_class: Any = None,  # ignored — kept for interface compat
    ) -> BacktestResult:
        """
        Run a backtest on historical OHLCV data using vectorbt.

        Parameters:
            ohlcv_df: DataFrame with columns: open, high, low, close, volume
            strategy_params: Dict with strategy_type and indicator parameters
            initial_cash: Starting capital
            strategy_class: Ignored (backtrader compat)

        Returns:
            BacktestResult with performance metrics
        """
        required = {"open", "high", "low", "close", "volume"}
        missing = required - set(ohlcv_df.columns)
        if missing:
            raise ValueError(f"ohlcv_df is missing required columns: {missing}")
        if ohlcv_df.empty:
            raise ValueError("ohlcv_df is empty — cannot run backtest")

        params = dict(strategy_params or {})
        strategy_type = params.pop("strategy_type", "ema_cross")
        commission_pct = float(params.pop("commission_pct", 0.0005))
        params.pop("risk_free_rate", None)  # handled internally

        # Normalize strategy_type aliases to engine-known types
        _TYPE_ALIASES = {
            "ema_crossover": "ema_cross",
            "rsi_mean_reversion": "rsi",
            "donchian_breakout": "breakout",
        }
        strategy_type = _TYPE_ALIASES.get(strategy_type, strategy_type)

        close = ohlcv_df["close"].values
        high = ohlcv_df["high"].values
        low = ohlcv_df["low"].values
        volume = ohlcv_df["volume"].values

        if strategy_type == "ema_cross":
            entries, exits = self._ema_cross_signals(close, params)
        elif strategy_type == "rsi":
            entries, exits = self._rsi_signals(close, params)
        elif strategy_type == "breakout":
            entries, exits = self._breakout_signals(high, low, close, params)
        elif strategy_type == "momentum":
            entries, exits = self._momentum_signals(high, close, volume, params)
        elif strategy_type == "macd":
            entries, exits = self._macd_signals(close, params)
        elif strategy_type == "options_selling":
            entries, exits = self._options_selling_signals(high, low, close, params)
        else:
            known = "ema_cross, rsi, breakout, momentum, macd, options_selling"
            raise ValueError(
                f"Unknown strategy_type '{strategy_type}'. Known types: {known}"
            )

        # Run vectorized portfolio simulation
        return self._simulate_portfolio(
            ohlcv_df["close"].values, entries, exits, initial_cash, commission_pct,
            dates=ohlcv_df.index,
        )

    def run_optimization(
        self,
        ohlcv_df: pd.DataFrame,
        parameter_ranges: dict[str, list],
        strategy_type: str = "ema_cross",
        initial_cash: float = 1_000_000.0,
        commission_pct: float = 0.0005,
    ) -> list[dict[str, Any]]:
        """
        Run parameter grid optimization.

        Parameters:
            ohlcv_df: OHLCV DataFrame
            parameter_ranges: Dict of param_name -> [start, stop, step]
            strategy_type: Strategy to optimize
            initial_cash: Starting capital
            commission_pct: Commission per trade

        Returns:
            List of dicts with params and metrics, sorted by sharpe desc
        """
        required = {"open", "high", "low", "close", "volume"}
        missing = required - set(ohlcv_df.columns)
        if missing:
            raise ValueError(f"ohlcv_df is missing required columns: {missing}")
        if ohlcv_df.empty:
            raise ValueError("ohlcv_df is empty — cannot run optimization")

        # Generate parameter grid
        param_grid = self._build_param_grid(parameter_ranges)
        results = []

        close = ohlcv_df["close"].values
        high = ohlcv_df["high"].values
        low = ohlcv_df["low"].values
        volume = ohlcv_df["volume"].values

        for combo in param_grid:
            try:
                if strategy_type == "ema_cross":
                    entries, exits = self._ema_cross_signals(close, combo)
                elif strategy_type == "rsi":
                    entries, exits = self._rsi_signals(close, combo)
                elif strategy_type == "breakout":
                    entries, exits = self._breakout_signals(high, low, close, combo)
                elif strategy_type == "momentum":
                    entries, exits = self._momentum_signals(high, close, volume, combo)
                elif strategy_type == "macd":
                    entries, exits = self._macd_signals(close, combo)
                elif strategy_type == "options_selling":
                    entries, exits = self._options_selling_signals(high, low, close, combo)
                else:
                    continue

                metrics = self._simulate_portfolio(
                    close, entries, exits, initial_cash, commission_pct
                )
                results.append({
                    "params": combo,
                    "sharpe_ratio": metrics.sharpe_ratio,
                    "win_rate": metrics.win_rate,
                    "profit_factor": metrics.profit_factor,
                    "total_return_pct": metrics.total_return_pct,
                    "max_drawdown_pct": metrics.max_drawdown_pct,
                    "total_trades": metrics.total_trades,
                })
            except Exception:
                continue

        # Sort by Sharpe ratio descending
        results.sort(key=lambda x: x["sharpe_ratio"], reverse=True)
        return results

    # ── Signal generators ─────────────────────────────────────────────────────

    def _ema_cross_signals(
        self, close: np.ndarray, params: dict
    ) -> tuple[np.ndarray, np.ndarray]:
        """Generate entry/exit signals for EMA crossover strategy."""
        fast_period = int(params.get("fast_period", params.get("ema_fast", 9)))
        slow_period = int(params.get("slow_period", params.get("ema_slow", 21)))

        fast_ema = self._compute_ema(close, fast_period)
        slow_ema = self._compute_ema(close, slow_period)

        # Entry: fast crosses above slow
        entries = np.zeros(len(close), dtype=bool)
        exits = np.zeros(len(close), dtype=bool)

        for i in range(1, len(close)):
            if fast_ema[i] > slow_ema[i] and fast_ema[i - 1] <= slow_ema[i - 1]:
                entries[i] = True
            elif fast_ema[i] < slow_ema[i] and fast_ema[i - 1] >= slow_ema[i - 1]:
                exits[i] = True

        return entries, exits

    def _rsi_signals(
        self, close: np.ndarray, params: dict
    ) -> tuple[np.ndarray, np.ndarray]:
        """Generate entry/exit signals for RSI mean-reversion strategy."""
        period = int(params.get("rsi_period", 14))
        oversold = float(params.get("oversold", params.get("rsi_oversold", 30)))
        overbought = float(params.get("overbought", params.get("rsi_overbought", 70)))

        rsi = self._compute_rsi(close, period)

        entries = np.zeros(len(close), dtype=bool)
        exits = np.zeros(len(close), dtype=bool)

        for i in range(period, len(close)):
            if rsi[i] < oversold:
                entries[i] = True
            elif rsi[i] > overbought:
                exits[i] = True

        return entries, exits

    def _breakout_signals(
        self, high: np.ndarray, low: np.ndarray, close: np.ndarray, params: dict
    ) -> tuple[np.ndarray, np.ndarray]:
        """Generate entry/exit signals for Donchian breakout strategy."""
        entry_period = int(params.get("entry_period", params.get("donchian_length", 20)))
        exit_period = int(params.get("exit_period", 10))

        entries = np.zeros(len(close), dtype=bool)
        exits = np.zeros(len(close), dtype=bool)

        for i in range(entry_period, len(close)):
            highest = np.max(high[i - entry_period:i])
            if close[i] >= highest:
                entries[i] = True

            if i >= exit_period:
                lowest = np.min(low[i - exit_period:i])
                if close[i] <= lowest:
                    exits[i] = True

        return entries, exits

    def _momentum_signals(
        self, high: np.ndarray, close: np.ndarray, volume: np.ndarray, params: dict
    ) -> tuple[np.ndarray, np.ndarray]:
        """Generate entry/exit signals for ADX + volume momentum breakout."""
        adx_period = int(params.get("adx_period", 14))
        adx_threshold = float(params.get("adx_threshold", 25.0))
        lookback = int(params.get("lookback_period", 20))
        vol_factor = float(params.get("volume_factor", 1.5))

        adx = self._compute_adx(high, close, adx_period)
        vol_avg = self._compute_sma(volume.astype(float), lookback)

        entries = np.zeros(len(close), dtype=bool)
        exits = np.zeros(len(close), dtype=bool)

        for i in range(lookback, len(close)):
            highest = np.max(high[i - lookback:i])
            if (
                adx[i] > adx_threshold
                and close[i] >= highest
                and volume[i] > vol_avg[i] * vol_factor
            ):
                entries[i] = True
            elif adx[i] < adx_threshold:
                exits[i] = True

        return entries, exits

    def _macd_signals(
        self, close: np.ndarray, params: dict
    ) -> tuple[np.ndarray, np.ndarray]:
        """Generate entry/exit signals for MACD crossover strategy."""
        fast_period = int(params.get("macd_fast", 12))
        slow_period = int(params.get("macd_slow", 26))
        signal_period = int(params.get("macd_signal", 9))

        fast_ema = self._compute_ema(close, fast_period)
        slow_ema = self._compute_ema(close, slow_period)
        macd_line = fast_ema - slow_ema
        signal_line = self._compute_ema(macd_line, signal_period)

        entries = np.zeros(len(close), dtype=bool)
        exits = np.zeros(len(close), dtype=bool)

        for i in range(1, len(close)):
            histogram = macd_line[i] - signal_line[i]
            prev_histogram = macd_line[i - 1] - signal_line[i - 1]
            # Entry: MACD crosses above signal (histogram turns positive)
            if histogram > 0 and prev_histogram <= 0:
                entries[i] = True
            # Exit: MACD crosses below signal (histogram turns negative)
            elif histogram < 0 and prev_histogram >= 0:
                exits[i] = True

        return entries, exits

    def _options_selling_signals(
        self, high: np.ndarray, low: np.ndarray, close: np.ndarray, params: dict
    ) -> tuple[np.ndarray, np.ndarray]:
        """
        Simulate short straddle/strangle using ATR as IV proxy.
        Enter when ATR percentile is high (premium-rich) and declining.
        Exit when underlying moves beyond threshold or hold period expires.
        """
        atr_period = int(params.get("atr_period", 14))
        atr_lookback = int(params.get("atr_lookback", 50))
        atr_entry_pct = float(params.get("atr_entry_percentile", 70.0))
        max_move_pct = float(params.get("max_move_pct", 0.03))
        hold_bars = int(params.get("hold_bars", 5))

        atr = self._compute_atr(high, low, close, atr_period)

        entries = np.zeros(len(close), dtype=bool)
        exits = np.zeros(len(close), dtype=bool)

        entry_price = 0.0
        bars_held = 0
        in_position = False

        for i in range(atr_lookback, len(close)):
            if not in_position:
                # ATR percentile rank over lookback window
                window = atr[max(0, i - atr_lookback):i + 1]
                pct_rank = np.sum(window <= atr[i]) / len(window) * 100
                # Enter when ATR is high and declining
                if pct_rank >= atr_entry_pct and atr[i] < atr[i - 1]:
                    entries[i] = True
                    entry_price = close[i]
                    bars_held = 0
                    in_position = True
            else:
                bars_held += 1
                move_pct = abs(close[i] - entry_price) / entry_price if entry_price > 0 else 0
                if move_pct >= max_move_pct or bars_held >= hold_bars:
                    exits[i] = True
                    in_position = False

        return entries, exits

    # ── Indicator computations ────────────────────────────────────────────────

    @staticmethod
    def _compute_ema(data: np.ndarray, period: int) -> np.ndarray:
        """Compute Exponential Moving Average."""
        ema = np.zeros_like(data, dtype=float)
        multiplier = 2.0 / (period + 1)
        ema[0] = data[0]
        for i in range(1, len(data)):
            ema[i] = (data[i] - ema[i - 1]) * multiplier + ema[i - 1]
        return ema

    @staticmethod
    def _compute_rsi(data: np.ndarray, period: int) -> np.ndarray:
        """Compute Relative Strength Index."""
        rsi = np.full(len(data), 50.0)
        if len(data) < period + 1:
            return rsi

        deltas = np.diff(data)
        gains = np.where(deltas > 0, deltas, 0.0)
        losses = np.where(deltas < 0, -deltas, 0.0)

        avg_gain = np.mean(gains[:period])
        avg_loss = np.mean(losses[:period])

        for i in range(period, len(deltas)):
            avg_gain = (avg_gain * (period - 1) + gains[i]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i]) / period

            if avg_loss == 0:
                rsi[i + 1] = 100.0
            else:
                rs = avg_gain / avg_loss
                rsi[i + 1] = 100.0 - (100.0 / (1.0 + rs))

        return rsi

    @staticmethod
    def _compute_sma(data: np.ndarray, period: int) -> np.ndarray:
        """Compute Simple Moving Average."""
        sma = np.zeros_like(data, dtype=float)
        for i in range(len(data)):
            start = max(0, i - period + 1)
            sma[i] = np.mean(data[start:i + 1])
        return sma

    @staticmethod
    def _compute_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int) -> np.ndarray:
        """Compute Average True Range."""
        n = len(close)
        tr = np.zeros(n)
        tr[0] = high[0] - low[0]
        for i in range(1, n):
            tr[i] = max(high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1]))
        atr = np.zeros(n)
        atr[:period] = np.mean(tr[:period]) if period <= n else 0
        for i in range(period, n):
            atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period
        return atr

    @staticmethod
    def _compute_adx(high: np.ndarray, close: np.ndarray, period: int) -> np.ndarray:
        """Compute Average Directional Index (simplified using price momentum)."""
        n = len(close)
        adx = np.zeros(n)
        if n < period * 2:
            return adx
        # Use absolute price change ratio as a simplified directional strength proxy
        for i in range(period, n):
            window = close[i - period:i + 1]
            net_move = abs(window[-1] - window[0])
            total_move = np.sum(np.abs(np.diff(window)))
            adx[i] = (net_move / total_move * 100) if total_move > 0 else 0
        return adx

    # ── Vectorized Portfolio Simulation ───────────────────────────────────────

    def _simulate_portfolio(
        self,
        close: np.ndarray,
        entries: np.ndarray,
        exits: np.ndarray,
        initial_cash: float,
        commission_pct: float,
        dates=None,
    ) -> BacktestResult:
        """
        Simulate a long-only portfolio from entry/exit signals.
        Pure numpy — no external backtesting library needed.
        """
        cash = initial_cash
        position = 0.0
        entry_price = 0.0
        entry_idx = 0

        trades: list[dict] = []
        equity_curve = np.zeros(len(close))
        equity_curve[0] = initial_cash

        in_position = False

        for i in range(len(close)):
            if not in_position and entries[i]:
                # Enter position: buy as many shares as affordable
                cost_per_share = close[i] * (1 + commission_pct)
                position = cash / cost_per_share
                entry_price = close[i]
                entry_idx = i
                cash = 0.0
                in_position = True
            elif in_position and exits[i]:
                # Exit position: sell all
                proceeds = position * close[i] * (1 - commission_pct)
                pnl = proceeds - (position * entry_price * (1 + commission_pct))
                trades.append({
                    "pnl": pnl,
                    "duration": i - entry_idx,
                    "entry_price": entry_price,
                    "exit_price": close[i],
                    "_entry_idx": entry_idx,
                    "_exit_idx": i,
                })
                cash = proceeds
                position = 0.0
                in_position = False

            # Track equity
            if in_position:
                equity_curve[i] = position * close[i]
            else:
                equity_curve[i] = cash

        # Close any open position at last bar
        if in_position:
            proceeds = position * close[-1] * (1 - commission_pct)
            pnl = proceeds - (position * entry_price * (1 + commission_pct))
            trades.append({
                "pnl": pnl,
                "duration": len(close) - 1 - entry_idx,
                "entry_price": entry_price,
                "exit_price": close[-1],
                "_entry_idx": entry_idx,
                "_exit_idx": len(close) - 1,
            })
            cash = proceeds
            position = 0.0

        # Calculate metrics
        total_trades = len(trades)
        winning_trades = sum(1 for t in trades if t["pnl"] > 0)
        losing_trades = sum(1 for t in trades if t["pnl"] <= 0)

        win_rate = winning_trades / total_trades if total_trades > 0 else 0.0

        avg_win = (
            np.mean([t["pnl"] for t in trades if t["pnl"] > 0])
            if winning_trades > 0 else 0.0
        )
        avg_loss = (
            abs(np.mean([t["pnl"] for t in trades if t["pnl"] <= 0]))
            if losing_trades > 0 else 0.0
        )

        gross_profit = sum(t["pnl"] for t in trades if t["pnl"] > 0)
        gross_loss = abs(sum(t["pnl"] for t in trades if t["pnl"] <= 0))
        profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else 999.0

        expectancy = (win_rate * avg_win) - ((1 - win_rate) * avg_loss) if total_trades > 0 else 0.0

        # Max drawdown
        peak = np.maximum.accumulate(equity_curve)
        drawdown = (peak - equity_curve) / np.where(peak > 0, peak, 1)
        max_drawdown_pct = float(np.max(drawdown)) * 100

        # Total return
        final_equity = cash if not in_position else position * close[-1]
        total_return_pct = ((final_equity - initial_cash) / initial_cash) * 100

        # Sharpe ratio (daily returns, annualized)
        returns = np.diff(equity_curve) / np.where(equity_curve[:-1] > 0, equity_curve[:-1], 1)
        if len(returns) > 1 and np.std(returns) > 0:
            sharpe = (np.mean(returns) / np.std(returns)) * np.sqrt(252)
        else:
            sharpe = 0.0

        # Average trade duration
        avg_duration = (
            np.mean([t["duration"] for t in trades]) if total_trades > 0 else 0.0
        )

        return BacktestResult(
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            win_rate=round(win_rate, 4),
            avg_win=round(float(avg_win), 2),
            avg_loss=round(float(avg_loss), 2),
            expectancy=round(float(expectancy), 2),
            max_drawdown_pct=round(max_drawdown_pct, 4),
            sharpe_ratio=round(float(sharpe), 4),
            profit_factor=round(float(profit_factor), 4),
            total_return_pct=round(total_return_pct, 4),
            avg_trade_duration_bars=round(float(avg_duration), 1),
            equity_curve=[
                {
                    "date": str(dates[i]) if dates is not None and i < len(dates) else str(i),
                    "equity": round(float(equity_curve[i]), 2),
                }
                for i in range(0, len(equity_curve), max(1, len(equity_curve) // 100))
            ],
            trade_log=[
                {
                    "entry_date": str(dates[t.get("_entry_idx", 0)]) if dates is not None else "",
                    "exit_date": str(dates[t.get("_exit_idx", 0)]) if dates is not None else "",
                    "instrument": "backtest",
                    "direction": "long",
                    "entry_price": round(float(t["entry_price"]), 2),
                    "exit_price": round(float(t["exit_price"]), 2),
                    "pnl": round(float(t["pnl"]), 2),
                }
                for t in trades
            ],
        )

    # ── Utility ───────────────────────────────────────────────────────────────

    @staticmethod
    def _build_param_grid(parameter_ranges: dict[str, list]) -> list[dict]:
        """Build a list of all parameter combinations from ranges."""
        import itertools

        param_names = list(parameter_ranges.keys())
        param_values = []

        for name in param_names:
            spec = parameter_ranges[name]
            if len(spec) == 3:
                start, stop, step = spec
                values = []
                current = start
                while current <= stop:
                    values.append(current)
                    current += step
                param_values.append(values)
            else:
                param_values.append(spec)

        grid = []
        for combo in itertools.product(*param_values):
            grid.append(dict(zip(param_names, combo)))

        return grid
