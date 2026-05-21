"""Portfolio management — CRUD, assignment, and performance aggregation."""
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, status, Response
from sqlalchemy import select, func, case, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DBSession, CurrentUser
from app.data.instrument_registry import validate_instruments
from app.models.custom_instrument import CustomInstrument
from app.models.portfolio import Portfolio
from app.models.strategy import Strategy
from app.models.wallet import Wallet
from app.models.trade import Trade
from app.schemas import (
    PortfolioCreate,
    PortfolioRead,
    PortfolioUpdate,
    PortfolioDetail,
    PortfolioPerformance,
    StrategyRead,
    WalletRead,
    AssignToPortfolio,
)

router = APIRouter(prefix="/portfolios", tags=["portfolios"])


@router.post("/", response_model=PortfolioRead, status_code=status.HTTP_201_CREATED)
async def create_portfolio(
    body: PortfolioCreate, db: DBSession, user: CurrentUser
) -> PortfolioRead:
    # Validate instruments against registry + user custom instruments
    if body.instruments:
        result = await db.execute(
            select(CustomInstrument).where(CustomInstrument.user_id == user.id)
        )
        custom_symbols = {c.symbol for c in result.scalars().all()}
        invalid = validate_instruments(body.instruments, custom_symbols=custom_symbols)
        if invalid:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid instruments: {invalid}",
            )
    portfolio = Portfolio(
        user_id=user.id,
        name=body.name,
        description=body.description,
        instruments=body.instruments,
    )
    db.add(portfolio)
    await db.commit()
    await db.refresh(portfolio)
    return PortfolioRead.model_validate(portfolio)


@router.get("/", response_model=list[PortfolioDetail])
async def list_portfolios(
    db: DBSession,
    user: CurrentUser,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[PortfolioDetail]:
    result = await db.execute(
        select(Portfolio)
        .where(Portfolio.user_id == user.id)
        .order_by(Portfolio.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    portfolios = result.scalars().all()

    details = []
    for portfolio in portfolios:
        # Fetch assigned strategies
        strat_result = await db.execute(
            select(Strategy).where(
                Strategy.portfolio_id == portfolio.id,
                Strategy.user_id == user.id,
                Strategy.is_deleted == False,
            )
        )
        strategies = [StrategyRead.model_validate(s) for s in strat_result.scalars().all()]

        # Fetch assigned wallets
        wallet_result = await db.execute(
            select(Wallet).where(
                Wallet.portfolio_id == portfolio.id, Wallet.user_id == user.id
            )
        )
        wallets = [WalletRead.model_validate(w) for w in wallet_result.scalars().all()]

        details.append(PortfolioDetail(
            id=portfolio.id,
            user_id=portfolio.user_id,
            name=portfolio.name,
            description=portfolio.description,
            is_active=portfolio.is_active,
            instruments=portfolio.instruments or [],
            created_at=portfolio.created_at,
            strategies=strategies,
            wallets=wallets,
            performance=None,
        ))

    return details


@router.get("/{portfolio_id}", response_model=PortfolioDetail)
async def get_portfolio(
    portfolio_id: uuid.UUID, db: DBSession, user: CurrentUser
) -> PortfolioDetail:
    """Get portfolio with nested strategies, wallets, and live performance."""
    result = await db.execute(
        select(Portfolio).where(
            Portfolio.id == portfolio_id, Portfolio.user_id == user.id
        )
    )
    portfolio = result.scalars().first()
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    # Fetch assigned strategies
    strat_result = await db.execute(
        select(Strategy).where(
            Strategy.portfolio_id == portfolio_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strategies = [StrategyRead.model_validate(s) for s in strat_result.scalars().all()]

    # Fetch assigned wallets
    wallet_result = await db.execute(
        select(Wallet).where(
            Wallet.portfolio_id == portfolio_id, Wallet.user_id == user.id
        )
    )
    wallets = [WalletRead.model_validate(w) for w in wallet_result.scalars().all()]

    # Compute live performance from trades linked to this portfolio's strategies
    strategy_ids = [s.id for s in strategies]
    performance = await _compute_performance(db, strategy_ids)

    detail = PortfolioDetail(
        id=portfolio.id,
        user_id=portfolio.user_id,
        name=portfolio.name,
        description=portfolio.description,
        is_active=portfolio.is_active,
        instruments=portfolio.instruments or [],
        created_at=portfolio.created_at,
        strategies=strategies,
        wallets=wallets,
        performance=performance,
    )
    return detail


@router.patch("/{portfolio_id}", response_model=PortfolioRead)
async def update_portfolio(
    portfolio_id: uuid.UUID,
    body: PortfolioUpdate,
    db: DBSession,
    user: CurrentUser,
) -> PortfolioRead:
    result = await db.execute(
        select(Portfolio).where(
            Portfolio.id == portfolio_id, Portfolio.user_id == user.id
        )
    )
    portfolio = result.scalars().first()
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    if body.name is not None:
        portfolio.name = body.name
    if body.description is not None:
        portfolio.description = body.description
    if body.is_active is not None:
        portfolio.is_active = body.is_active
    if body.instruments is not None:
        result2 = await db.execute(
            select(CustomInstrument).where(CustomInstrument.user_id == user.id)
        )
        custom_symbols = {c.symbol for c in result2.scalars().all()}
        invalid = validate_instruments(body.instruments, custom_symbols=custom_symbols)
        if invalid:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid instruments: {invalid}",
            )
        portfolio.instruments = body.instruments

    await db.commit()
    await db.refresh(portfolio)
    return PortfolioRead.model_validate(portfolio)


@router.delete("/{portfolio_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_portfolio(
    portfolio_id: uuid.UUID, db: DBSession, user: CurrentUser
) -> Response:
    result = await db.execute(
        select(Portfolio).where(
            Portfolio.id == portfolio_id, Portfolio.user_id == user.id
        )
    )
    portfolio = result.scalars().first()
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    # Unassign strategies and wallets (don't delete them)
    strat_result = await db.execute(
        select(Strategy).where(Strategy.portfolio_id == portfolio_id)
    )
    for s in strat_result.scalars().all():
        s.portfolio_id = None

    wallet_result = await db.execute(
        select(Wallet).where(Wallet.portfolio_id == portfolio_id)
    )
    for w in wallet_result.scalars().all():
        w.portfolio_id = None

    await db.delete(portfolio)
    await db.commit()

    # Verify deletion
    verify = await db.execute(select(Portfolio).where(Portfolio.id == portfolio_id))
    if verify.scalars().first():
        raise HTTPException(status_code=500, detail="Portfolio deletion failed — please retry")

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{portfolio_id}/assign", response_model=PortfolioRead)
async def assign_to_portfolio(
    portfolio_id: uuid.UUID,
    body: AssignToPortfolio,
    db: DBSession,
    user: CurrentUser,
) -> PortfolioRead:
    """Assign strategies and/or wallets to a portfolio."""
    result = await db.execute(
        select(Portfolio).where(
            Portfolio.id == portfolio_id, Portfolio.user_id == user.id
        )
    )
    portfolio = result.scalars().first()
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    # Assign strategies
    if body.strategy_ids:
        strat_result = await db.execute(
            select(Strategy).where(
                Strategy.id.in_(body.strategy_ids),
                Strategy.user_id == user.id,
                Strategy.is_deleted == False,
            )
        )
        found = strat_result.scalars().all()
        found_ids = {s.id for s in found}
        missing = set(body.strategy_ids) - found_ids
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"Strategies not found: {[str(m) for m in missing]}",
            )
        for s in found:
            s.portfolio_id = portfolio_id

    # Assign wallets
    if body.wallet_ids:
        wallet_result = await db.execute(
            select(Wallet).where(
                Wallet.id.in_(body.wallet_ids), Wallet.user_id == user.id
            )
        )
        found = wallet_result.scalars().all()
        found_ids = {w.id for w in found}
        missing = set(body.wallet_ids) - found_ids
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"Wallets not found: {[str(m) for m in missing]}",
            )
        for w in found:
            w.portfolio_id = portfolio_id

    await db.commit()
    await db.refresh(portfolio)
    return PortfolioRead.model_validate(portfolio)


@router.post("/{portfolio_id}/unassign", response_model=PortfolioRead)
async def unassign_from_portfolio(
    portfolio_id: uuid.UUID,
    body: AssignToPortfolio,
    db: DBSession,
    user: CurrentUser,
) -> PortfolioRead:
    """Remove strategies and/or wallets from a portfolio."""
    result = await db.execute(
        select(Portfolio).where(
            Portfolio.id == portfolio_id, Portfolio.user_id == user.id
        )
    )
    portfolio = result.scalars().first()
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    if body.strategy_ids:
        strat_result = await db.execute(
            select(Strategy).where(
                Strategy.id.in_(body.strategy_ids),
                Strategy.portfolio_id == portfolio_id,
                Strategy.user_id == user.id,
            )
        )
        for s in strat_result.scalars().all():
            s.portfolio_id = None

    if body.wallet_ids:
        wallet_result = await db.execute(
            select(Wallet).where(
                Wallet.id.in_(body.wallet_ids),
                Wallet.portfolio_id == portfolio_id,
                Wallet.user_id == user.id,
            )
        )
        for w in wallet_result.scalars().all():
            w.portfolio_id = None

    await db.commit()
    await db.refresh(portfolio)
    return PortfolioRead.model_validate(portfolio)


@router.get("/{portfolio_id}/performance", response_model=PortfolioPerformance)
async def get_portfolio_performance(
    portfolio_id: uuid.UUID, db: DBSession, user: CurrentUser
) -> PortfolioPerformance:
    """Compute live performance metrics from real trade data."""
    result = await db.execute(
        select(Portfolio).where(
            Portfolio.id == portfolio_id, Portfolio.user_id == user.id
        )
    )
    if not result.scalars().first():
        raise HTTPException(status_code=404, detail="Portfolio not found")

    strat_result = await db.execute(
        select(Strategy.id).where(
            Strategy.portfolio_id == portfolio_id,
            Strategy.user_id == user.id,
            Strategy.is_deleted == False,
        )
    )
    strategy_ids = [row[0] for row in strat_result.all()]
    return await _compute_performance(db, strategy_ids)


async def _compute_performance(
    db: AsyncSession, strategy_ids: list[uuid.UUID]
) -> PortfolioPerformance:
    """Aggregate trade P&L, win rate, drawdown from actual closed trades."""
    if not strategy_ids:
        return PortfolioPerformance(
            total_pnl=0.0,
            win_rate=0.0,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            max_drawdown=0.0,
            daily_pnl=[],
            strategy_performance=[],
        )

    # Aggregate stats
    stats_result = await db.execute(
        select(
            func.count(Trade.id).label("total"),
            func.sum(case((Trade.pnl > 0, 1), else_=0)).label("wins"),
            func.sum(case((Trade.pnl <= 0, 1), else_=0)).label("losses"),
            func.coalesce(func.sum(Trade.pnl), 0).label("total_pnl"),
        ).where(
            Trade.strategy_id.in_(strategy_ids),
            Trade.status == "closed",
            Trade.pnl.isnot(None),
        )
    )
    row = stats_result.one()
    total = row.total or 0
    wins = row.wins or 0
    losses = row.losses or 0
    total_pnl = float(row.total_pnl or 0)
    win_rate = (wins / total) if total > 0 else 0.0

    # Daily P&L for chart (aggregate)
    day_col = func.date_trunc(text("'day'"), Trade.closed_at)
    daily_result = await db.execute(
        select(
            day_col.label("day"),
            func.sum(Trade.pnl).label("pnl"),
        )
        .where(
            Trade.strategy_id.in_(strategy_ids),
            Trade.status == "closed",
            Trade.pnl.isnot(None),
            Trade.closed_at.isnot(None),
        )
        .group_by(day_col)
        .order_by(day_col)
    )
    daily_rows = daily_result.all()
    cumulative = 0.0
    peak = 0.0
    max_drawdown = 0.0
    daily_pnl = []
    for dr in daily_rows:
        day_pnl = float(dr.pnl or 0)
        cumulative += day_pnl
        if cumulative > peak:
            peak = cumulative
        dd = (peak - cumulative) / peak if peak > 0 else 0.0
        if dd > max_drawdown:
            max_drawdown = dd
        daily_pnl.append({
            "date": dr.day.strftime("%Y-%m-%d") if dr.day else "",
            "pnl": round(day_pnl, 2),
            "cumulative": round(cumulative, 2),
        })

    # Per-strategy performance breakdown
    per_strategy_result = await db.execute(
        select(
            Trade.strategy_id,
            Strategy.name.label("strategy_name"),
            func.count(Trade.id).label("total"),
            func.sum(case((Trade.pnl > 0, 1), else_=0)).label("wins"),
            func.sum(case((Trade.pnl <= 0, 1), else_=0)).label("losses"),
            func.coalesce(func.sum(Trade.pnl), 0).label("total_pnl"),
        )
        .join(Strategy, Strategy.id == Trade.strategy_id)
        .where(
            Trade.strategy_id.in_(strategy_ids),
            Trade.status == "closed",
            Trade.pnl.isnot(None),
        )
        .group_by(Trade.strategy_id, Strategy.name)
    )
    strategy_perf = []
    for sr in per_strategy_result.all():
        s_total = sr.total or 0
        s_wins = sr.wins or 0
        s_pnl = float(sr.total_pnl or 0)
        strategy_perf.append({
            "strategy_id": str(sr.strategy_id),
            "strategy_name": sr.strategy_name,
            "total_trades": s_total,
            "winning_trades": s_wins,
            "losing_trades": sr.losses or 0,
            "total_pnl": round(s_pnl, 2),
            "win_rate": round(s_wins / s_total, 4) if s_total > 0 else 0.0,
        })

    # Per-strategy daily cumulative P&L (for overlay chart)
    strat_day_col = func.date_trunc(text("'day'"), Trade.closed_at)
    strat_daily_result = await db.execute(
        select(
            Trade.strategy_id,
            Strategy.name.label("strategy_name"),
            strat_day_col.label("day"),
            func.sum(Trade.pnl).label("pnl"),
        )
        .join(Strategy, Strategy.id == Trade.strategy_id)
        .where(
            Trade.strategy_id.in_(strategy_ids),
            Trade.status == "closed",
            Trade.pnl.isnot(None),
            Trade.closed_at.isnot(None),
        )
        .group_by(Trade.strategy_id, Strategy.name, strat_day_col)
        .order_by(strat_day_col)
    )
    # Build cumulative series per strategy
    strat_cumulative: dict[str, list[dict]] = defaultdict(list)
    strat_running: dict[str, float] = defaultdict(float)
    for sdr in strat_daily_result.all():
        sid = str(sdr.strategy_id)
        day_pnl = float(sdr.pnl or 0)
        strat_running[sid] += day_pnl
        strat_cumulative[sid].append({
            "date": sdr.day.strftime("%Y-%m-%d") if sdr.day else "",
            "pnl": round(day_pnl, 2),
            "cumulative": round(strat_running[sid], 2),
        })

    # Merge daily series into strategy_perf
    for sp in strategy_perf:
        sp["daily_pnl"] = strat_cumulative.get(sp["strategy_id"], [])

    return PortfolioPerformance(
        total_pnl=round(total_pnl, 2),
        win_rate=round(win_rate, 4),
        total_trades=total,
        winning_trades=wins,
        losing_trades=losses,
        max_drawdown=round(max_drawdown, 4),
        daily_pnl=daily_pnl,
        strategy_performance=strategy_perf,
    )
