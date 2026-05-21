"""
Strategy CRUD and activation toggle.

Fixes:
  - R-3:  Redis lock prevents duplicate Celery workers on rapid toggle
  - D-6:  Soft-delete instead of hard-delete (preserves trade audit trail)
  - S-17: Pagination on list endpoint
  - S-16: broker_type validated on create
  - 12F.4: Strategy config validated via Pydantic model
"""
import uuid
import json
from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, HTTPException, Query, status, Response
from pydantic import ValidationError
from sqlalchemy import select, func, case

from app.api.deps import DBSession, CurrentUser, RedisClient
from app.models.strategy import Strategy
from app.models.trade import Trade
from app.schemas import (
    StrategyCreate,
    StrategyRead,
    StrategyToggle,
    StrategyUpdate,
    BacktestRequest,
    BacktestResponse,
    BacktestCompareRequest,
    BacktestCompareItem,
    BacktestCompareResponse,
    OptimizeRequest,
    OptimizeResult,
    StrategyPerformanceResponse,
    StrategySummaryResponse,
    TradeRead,
)
from app.schemas.strategy_config import StrategyConfig
from app.workers.strategy_worker import run_strategy, stop_strategy

router = APIRouter(prefix="/strategies", tags=["strategies"])

_LOCK_TTL = 10  # seconds — prevents duplicate worker dispatch on rapid toggle


def _validate_strategy_config(config: dict) -> None:
    """Validate strategy config dict against StrategyConfig Pydantic model."""
    if not config:
        return
    try:
        StrategyConfig(**config)
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=e.errors(),
        )


@router.post("/", response_model=StrategyRead, status_code=status.HTTP_201_CREATED)
async def create_strategy(body: StrategyCreate, db: DBSession, user: CurrentUser) -> StrategyRead:
    _validate_strategy_config(body.config)
    strat = Strategy(
        user_id=user.id,
        name=body.name,
        config=body.config,
        automation_mode=body.automation_mode,
        wallet_type=body.wallet_type,
        position_sizing_method=body.position_sizing_method,
        broker_type=body.broker_type,
        portfolio_id=body.portfolio_id,
    )
    db.add(strat)
    await db.commit()
    await db.refresh(strat)
    return StrategyRead.model_validate(strat)


@router.get("/", response_model=list[StrategyRead])
async def list_strategies(
    db: DBSession,
    user: CurrentUser,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[StrategyRead]:
    """List active (not soft-deleted) strategies with pagination (S-17)."""
    result = await db.execute(
        select(Strategy)
        .where(Strategy.user_id == user.id, Strategy.is_deleted == False)
        .order_by(Strategy.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [StrategyRead.model_validate(s) for s in result.scalars().all()]


@router.get("/summary", response_model=list[StrategySummaryResponse])
async def list_strategies_summary(
    db: DBSession,
    user: CurrentUser,
) -> list[StrategySummaryResponse]:
    """Return all strategies with quick metrics (today P&L, total P&L, open positions)."""
    result = await db.execute(
        select(Strategy)
        .where(Strategy.user_id == user.id, Strategy.is_deleted == False)
        .order_by(Strategy.created_at.desc())
    )
    strategies = result.scalars().all()

    summaries = []
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)

    for strat in strategies:
        # Total P&L from closed trades
        pnl_result = await db.execute(
            select(
                func.coalesce(func.sum(Trade.pnl), 0),
                func.count(Trade.id),
                func.coalesce(func.sum(case((Trade.pnl > 0, 1), else_=0)), 0),
            ).where(
                Trade.strategy_id == strat.id,
                Trade.status == "closed",
            )
        )
        row = pnl_result.one()
        total_pnl = float(row[0])
        total_trades = int(row[1])
        winning_trades = int(row[2] or 0)
        win_rate = winning_trades / total_trades if total_trades > 0 else 0.0

        # Today's P&L
        today_result = await db.execute(
            select(func.coalesce(func.sum(Trade.pnl), 0)).where(
                Trade.strategy_id == strat.id,
                Trade.status == "closed",
                Trade.closed_at >= today_start,
            )
        )
        today_pnl = float(today_result.scalar())

        # Open positions count
        open_count_result = await db.execute(
            select(func.count(Trade.id)).where(
                Trade.strategy_id == strat.id,
                Trade.status == "open",
            )
        )
        open_positions_count = int(open_count_result.scalar())

        summaries.append(StrategySummaryResponse(
            id=str(strat.id),
            name=strat.name,
            is_active=strat.is_active,
            automation_mode=strat.automation_mode,
            wallet_type=strat.wallet_type,
            today_pnl=round(today_pnl, 2),
            total_pnl=round(total_pnl, 2),
            open_positions_count=open_positions_count,
            win_rate=round(win_rate, 4),
        ))

    return summaries


@router.get("/{strategy_id}", response_model=StrategyRead)
async def get_strategy(strategy_id: uuid.UUID, db: DBSession, user: CurrentUser) -> StrategyRead:
    result = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strat = result.scalars().first()
    if not strat:
        raise HTTPException(status_code=404, detail="Strategy not found")
    return StrategyRead.model_validate(strat)


@router.patch("/{strategy_id}/toggle", response_model=StrategyRead)
async def toggle_strategy(
    strategy_id: uuid.UUID,
    body: StrategyToggle,
    db: DBSession,
    user: CurrentUser,
    redis: RedisClient,
) -> StrategyRead:
    result = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strat = result.scalars().first()
    if not strat:
        raise HTTPException(status_code=404, detail="Strategy not found")

    strat.is_active = body.is_active
    await db.commit()
    await db.refresh(strat)

    if body.is_active:
        # R-3: Acquire Redis lock to prevent duplicate workers on rapid toggle
        lock_key = f"strategy_lock:{strategy_id}"
        acquired = await redis.set(lock_key, "1", nx=True, ex=_LOCK_TTL)
        if not acquired:
            # Already dispatched within the last 10 seconds
            return StrategyRead.model_validate(strat)

        # Revoke any previously running task for this strategy
        if strat.celery_task_id:
            from app.workers.celery_app import app as celery_app
            celery_app.control.revoke(strat.celery_task_id, terminate=False)

        task = run_strategy.apply_async(
            args=[str(strategy_id), str(user.id)], queue="default"
        )
        # Store task ID so we can revoke it on next toggle
        strat.celery_task_id = task.id
        await db.commit()
    else:
        stop_strategy.apply_async(
            args=[str(strategy_id), str(user.id)], queue="default"
        )
        strat.celery_task_id = None
        await db.commit()

    return StrategyRead.model_validate(strat)


@router.patch("/{strategy_id}", response_model=StrategyRead)
async def update_strategy(
    strategy_id: uuid.UUID,
    body: StrategyUpdate,
    db: DBSession,
    user: CurrentUser,
    redis: RedisClient,
) -> StrategyRead:
    result = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strat = result.scalars().first()
    if not strat:
        raise HTTPException(status_code=404, detail="Strategy not found")

    # Changing wallet_type requires strategy to be stopped first
    if body.wallet_type is not None and body.wallet_type != strat.wallet_type:
        if strat.is_active:
            raise HTTPException(
                status_code=409,
                detail="Cannot change wallet type while strategy is active. Stop it first."
            )

    if body.name is not None:
        strat.name = body.name
    if body.config is not None:
        _validate_strategy_config(body.config)
        strat.config = body.config
    if body.automation_mode is not None:
        strat.automation_mode = body.automation_mode
    if body.wallet_type is not None:
        strat.wallet_type = body.wallet_type
    if body.position_sizing_method is not None:
        strat.position_sizing_method = body.position_sizing_method
    if body.broker_type is not None:
        strat.broker_type = body.broker_type
    if body.portfolio_id is not None:
        strat.portfolio_id = body.portfolio_id

    await db.commit()
    await db.refresh(strat)

    # Invalidate Redis config cache so running worker picks up new config on next tick
    await redis.delete(f"strategy_cfg:{strategy_id}")

    return StrategyRead.model_validate(strat)


@router.post("/{strategy_id}/backtest", response_model=BacktestResponse)
async def backtest_strategy(
    strategy_id: uuid.UUID,
    body: BacktestRequest,
    db: DBSession,
    user: CurrentUser,
) -> BacktestResponse:
    result = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strat = result.scalars().first()
    if not strat:
        raise HTTPException(status_code=404, detail="Strategy not found")

    try:
        if body.history:
            df = _build_history_dataframe(body.history)
        else:
            # Auto-fetch history via data source fallback chain
            instrument = (
                body.strategy_params.get("instrument")
                or strat.config.get("instrument")
                or (strat.config.get("instruments", [None]) or [None])[0]
                or "NIFTY"
            )
            from app.data.historical_router import fetch_historical_ohlcv
            df = fetch_historical_ohlcv(instrument, period=body.period, interval=body.interval)

        from app.engines.vectorbt_engine import VectorbtEngine
        engine = VectorbtEngine()

        backtest = engine.run(
            df,
            strategy_params={"strategy_type": body.strategy_type, **body.strategy_params},
            initial_cash=body.initial_cash,
            strategy_class=None,
        )
    except ImportError as e:
        raise HTTPException(
            status_code=501,
            detail=f"Backtesting engine not available: {str(e)}"
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # Build equity curve and trade log from engine results
    equity_curve: list[dict] = []
    trade_log: list[dict] = []
    if hasattr(backtest, "equity_curve") and backtest.equity_curve:
        equity_curve = backtest.equity_curve
    if hasattr(backtest, "trade_log") and backtest.trade_log:
        trade_log = backtest.trade_log

    return BacktestResponse(
        total_trades=backtest.total_trades,
        winning_trades=backtest.winning_trades,
        losing_trades=backtest.losing_trades,
        win_rate=backtest.win_rate,
        avg_win=backtest.avg_win,
        avg_loss=backtest.avg_loss,
        expectancy=backtest.expectancy,
        max_drawdown_pct=backtest.max_drawdown_pct,
        sharpe_ratio=backtest.sharpe_ratio,
        profit_factor=backtest.profit_factor,
        total_return_pct=backtest.total_return_pct,
        avg_trade_duration_bars=backtest.avg_trade_duration_bars,
        equity_curve=equity_curve,
        trade_log=trade_log,
    )


@router.post("/{strategy_id}/backtest/compare", response_model=BacktestCompareResponse)
async def compare_backtests(
    strategy_id: uuid.UUID,
    body: BacktestCompareRequest,
    db: DBSession,
    user: CurrentUser,
) -> BacktestCompareResponse:
    """
    Run the same config across multiple strategy types and return a comparison table.
    Useful for choosing the best strategy for a given instrument/period.
    """
    result = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strat = result.scalars().first()
    if not strat:
        raise HTTPException(status_code=404, detail="Strategy not found")

    # Fetch historical data once for all comparisons
    try:
        if body.history:
            df = _build_history_dataframe(body.history)
        else:
            instrument = (
                body.strategy_params.get("instrument")
                or strat.config.get("instrument")
                or (strat.config.get("instruments", [None]) or [None])[0]
                or "NIFTY"
            )
            from app.data.historical_router import fetch_historical_ohlcv
            df = fetch_historical_ohlcv(instrument, period=body.period, interval=body.interval)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to fetch data: {exc}")

    # Select engine
    from app.engines.vectorbt_engine import VectorbtEngine
    engine = VectorbtEngine()

    # Run backtest for each strategy type
    items: list[BacktestCompareItem] = []
    for stype in body.strategy_types:
        try:
            bt_result = engine.run(
                df,
                strategy_params={"strategy_type": stype, **body.strategy_params},
                initial_cash=body.initial_cash,
            )
            items.append(BacktestCompareItem(
                strategy_type=stype,
                total_trades=bt_result.total_trades,
                win_rate=bt_result.win_rate,
                sharpe_ratio=bt_result.sharpe_ratio,
                max_drawdown_pct=bt_result.max_drawdown_pct,
                profit_factor=bt_result.profit_factor,
                total_return_pct=bt_result.total_return_pct,
                expectancy=bt_result.expectancy,
                avg_trade_duration_bars=bt_result.avg_trade_duration_bars,
            ))
        except Exception as exc:
            items.append(BacktestCompareItem(
                strategy_type=stype,
                total_trades=0,
                win_rate=0,
                sharpe_ratio=0,
                max_drawdown_pct=0,
                profit_factor=0,
                total_return_pct=0,
                expectancy=0,
                avg_trade_duration_bars=0,
                error=str(exc),
            ))

    return BacktestCompareResponse(results=items)


def _build_history_dataframe(history: list) -> "pd.DataFrame":
    import pandas as pd

    rows = [bar.model_dump() if hasattr(bar, "model_dump") else bar for bar in history]
    df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError("Backtest history must contain at least one bar")

    if "datetime" in df.columns and not df["datetime"].isna().all():
        df["datetime"] = pd.to_datetime(df["datetime"])
        df = df.set_index("datetime")

    required = {"open", "high", "low", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Backtest history is missing required fields: {missing}")

    return df


@router.post("/{strategy_id}/optimize", response_model=OptimizeResult)
async def optimize_strategy(
    strategy_id: uuid.UUID,
    body: OptimizeRequest,
    db: DBSession,
    user: CurrentUser,
) -> OptimizeResult:
    """
    Run parameter optimization: backtest across a grid of parameter combinations.

    Returns the best parameters (highest Sharpe ratio) and full results grid.
    """
    result = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strat = result.scalars().first()
    if not strat:
        raise HTTPException(status_code=404, detail="Strategy not found")

    from app.engines.vectorbt_engine import VectorbtEngine

    # Fetch historical data for the optimization period
    instrument = (
        strat.config.get("instrument")
        or (strat.config.get("instruments", [None]) or [None])[0]
        or "NIFTY"
    )
    try:
        from app.data.historical_router import fetch_historical_ohlcv
        ohlcv_df = fetch_historical_ohlcv(instrument, period=body.period)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to fetch historical data for {instrument}: {str(e)}",
        )

    # Generate parameter grid
    import itertools

    param_names = list(body.parameter_ranges.keys())
    param_values_list = []
    for name in param_names:
        start, stop, step = body.parameter_ranges[name]
        values = []
        current = start
        while current <= stop:
            values.append(current)
            current += step
        param_values_list.append(values)

    combinations = list(itertools.product(*param_values_list))

    # Run backtest for each combination
    engine = VectorbtEngine()
    results_grid = []
    best_sharpe = float("-inf")
    best_params: dict[str, float] = {}
    best_result = None

    for combo in combinations:
        params = dict(zip(param_names, combo))
        strategy_params = {
            "strategy_type": body.strategy_type,
            "commission_pct": body.commission_pct,
            **{k: (int(v) if v == int(v) else v) for k, v in params.items()},
        }

        try:
            backtest_result = engine.run(
                ohlcv_df=ohlcv_df,
                strategy_params=strategy_params,
                initial_cash=body.initial_capital,
            )
            entry = {
                "params": params,
                "sharpe_ratio": backtest_result.sharpe_ratio,
                "win_rate": backtest_result.win_rate,
                "profit_factor": backtest_result.profit_factor,
                "total_return_pct": backtest_result.total_return_pct,
                "max_drawdown_pct": backtest_result.max_drawdown_pct,
                "total_trades": backtest_result.total_trades,
            }
            results_grid.append(entry)

            if backtest_result.sharpe_ratio > best_sharpe:
                best_sharpe = backtest_result.sharpe_ratio
                best_params = params
                best_result = backtest_result
        except Exception:
            # Skip failed combinations (e.g., insufficient data for long periods)
            results_grid.append({
                "params": params,
                "sharpe_ratio": 0.0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "total_return_pct": 0.0,
                "max_drawdown_pct": 0.0,
                "total_trades": 0,
                "error": True,
            })

    if best_result is None:
        raise HTTPException(
            status_code=400,
            detail="All parameter combinations failed. Check data quality and parameter ranges.",
        )

    # Sort results by Sharpe ratio descending
    results_grid.sort(key=lambda x: x.get("sharpe_ratio", 0), reverse=True)

    return OptimizeResult(
        best_params=best_params,
        best_sharpe=best_result.sharpe_ratio,
        best_win_rate=best_result.win_rate,
        best_profit_factor=best_result.profit_factor,
        best_total_return_pct=best_result.total_return_pct,
        results_grid=results_grid[:50],  # Limit response size
        total_combinations=len(combinations),
    )


@router.delete("/{strategy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_strategy(strategy_id: uuid.UUID, db: DBSession, user: CurrentUser) -> Response:
    """Soft-delete — preserves trade audit trail (D-6)."""
    result = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strat = result.scalars().first()
    if not strat:
        raise HTTPException(status_code=404, detail="Strategy not found")
    strat.is_deleted = True
    strat.deleted_at = datetime.now(timezone.utc)
    strat.is_active = False
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{strategy_id}/performance", response_model=StrategyPerformanceResponse)
async def get_strategy_performance(
    strategy_id: uuid.UUID,
    db: DBSession,
    user: CurrentUser,
    redis: RedisClient,
) -> StrategyPerformanceResponse:
    """Get performance metrics, open positions, daily P&L, and worker status for a strategy."""
    result = await db.execute(
        select(Strategy).where(
            Strategy.id == strategy_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strat = result.scalars().first()
    if not strat:
        raise HTTPException(status_code=404, detail="Strategy not found")

    # Fetch all closed trades for KPIs
    closed_result = await db.execute(
        select(Trade).where(
            Trade.strategy_id == strategy_id,
            Trade.status == "closed",
        ).order_by(Trade.closed_at.desc())
    )
    closed_trades = closed_result.scalars().all()

    # Fetch open trades
    open_result = await db.execute(
        select(Trade).where(
            Trade.strategy_id == strategy_id,
            Trade.status == "open",
        ).order_by(Trade.created_at.desc())
    )
    open_trades = open_result.scalars().all()

    # Compute KPIs
    total_trades = len(closed_trades)
    winning_trades = sum(1 for t in closed_trades if t.pnl and t.pnl > 0)
    losing_trades = sum(1 for t in closed_trades if t.pnl and t.pnl < 0)
    win_rate = winning_trades / total_trades if total_trades > 0 else 0.0
    total_pnl = float(sum(t.pnl for t in closed_trades if t.pnl)) if closed_trades else 0.0
    avg_pnl = total_pnl / total_trades if total_trades > 0 else 0.0

    # Profit factor
    gross_profit = float(sum(t.pnl for t in closed_trades if t.pnl and t.pnl > 0))
    gross_loss = abs(float(sum(t.pnl for t in closed_trades if t.pnl and t.pnl < 0)))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0.0

    # Avg trade duration
    durations = []
    for t in closed_trades:
        if t.closed_at and t.created_at:
            dur = (t.closed_at - t.created_at).total_seconds() / 60.0
            durations.append(dur)
    avg_trade_duration_minutes = sum(durations) / len(durations) if durations else 0.0

    # Max drawdown (simple sequential approach from P&L)
    max_drawdown_pct = 0.0
    if closed_trades:
        cumulative = 0.0
        peak = 0.0
        for t in reversed(closed_trades):  # oldest first
            cumulative += float(t.pnl) if t.pnl else 0.0
            if cumulative > peak:
                peak = cumulative
            dd = (peak - cumulative) / peak if peak > 0 else 0.0
            if dd > max_drawdown_pct:
                max_drawdown_pct = dd

    # Sharpe ratio (simplified: daily P&L std vs mean)
    sharpe_ratio = 0.0
    pnl_values = [float(t.pnl) for t in closed_trades if t.pnl]
    if len(pnl_values) >= 2:
        import statistics
        mean_pnl = statistics.mean(pnl_values)
        std_pnl = statistics.stdev(pnl_values)
        if std_pnl > 0:
            sharpe_ratio = (mean_pnl / std_pnl) * (252 ** 0.5)

    # Daily P&L series
    daily_pnl: list[dict] = []
    daily_map: dict[str, float] = {}
    for t in closed_trades:
        if t.closed_at and t.pnl:
            day_str = t.closed_at.strftime("%Y-%m-%d")
            daily_map[day_str] = daily_map.get(day_str, 0.0) + float(t.pnl)
    cumulative_pnl = 0.0
    for day in sorted(daily_map.keys()):
        cumulative_pnl += daily_map[day]
        daily_pnl.append({"date": day, "cumulative_pnl": round(cumulative_pnl, 2)})

    # Worker status from Redis heartbeat
    heartbeat_raw = await redis.get(f"strategy_heartbeat:{strategy_id}")
    last_heartbeat = None
    worker_status = "stopped"
    if strat.is_active:
        worker_status = "running" if heartbeat_raw else "unknown"
    if heartbeat_raw:
        try:
            hb_data = json.loads(heartbeat_raw)
            last_heartbeat = hb_data.get("timestamp")
        except (json.JSONDecodeError, TypeError):
            last_heartbeat = heartbeat_raw if isinstance(heartbeat_raw, str) else None

    return StrategyPerformanceResponse(
        strategy_id=str(strat.id),
        strategy_name=strat.name,
        is_active=strat.is_active,
        total_trades=total_trades,
        winning_trades=winning_trades,
        losing_trades=losing_trades,
        win_rate=round(win_rate, 4),
        total_pnl=round(total_pnl, 2),
        avg_pnl=round(avg_pnl, 2),
        max_drawdown_pct=round(max_drawdown_pct, 4),
        sharpe_ratio=round(sharpe_ratio, 2),
        profit_factor=round(profit_factor, 2),
        avg_trade_duration_minutes=round(avg_trade_duration_minutes, 1),
        open_trades=[TradeRead.model_validate(t) for t in open_trades],
        daily_pnl=daily_pnl,
        recent_trades=[TradeRead.model_validate(t) for t in closed_trades[:20]],
        last_heartbeat=last_heartbeat,
        worker_status=worker_status,
    )
