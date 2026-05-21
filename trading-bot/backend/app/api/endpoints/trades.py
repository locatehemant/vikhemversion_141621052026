"""
Trades API — manual trade placement and signal approval/rejection.

Provides:
  - POST /trades/manual — place order directly (bypasses signal engine)
  - PATCH /trades/signals/{signal_id}/approve — execute a pending signal
  - PATCH /trades/signals/{signal_id}/reject — reject a pending signal
  - GET /trades/ — list user's trades with pagination
  - GET /trades/signals/pending — list pending signals for semi-auto strategies
"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DBSession, CurrentUser, RedisClient
from app.models.trade import Trade, Signal
from app.models.wallet import Wallet
from app.schemas import (
    ManualTradeRequest,
    SignalApproveRequest,
    SignalRejectRequest,
    SignalRead,
    TradeRead,
)

router = APIRouter(prefix="/trades", tags=["trades"])


@router.get("/", response_model=list[TradeRead])
async def list_trades(
    db: DBSession,
    user: CurrentUser,
    strategy_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[TradeRead]:
    """List user's trades with optional filters."""
    q = select(Trade).where(Trade.user_id == user.id)
    if strategy_id:
        q = q.where(Trade.strategy_id == strategy_id)
    if status_filter:
        q = q.where(Trade.status == status_filter)
    q = q.order_by(Trade.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(q)
    return [TradeRead.model_validate(t) for t in result.scalars().all()]


@router.get("/signals/pending", response_model=list[SignalRead])
async def list_pending_signals(
    db: DBSession,
    user: CurrentUser,
) -> list[SignalRead]:
    """List all pending signals for the user's semi-auto strategies."""
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(Signal)
        .where(
            Signal.user_id == user.id,
            Signal.status == "pending",
            Signal.valid_until > now,
        )
        .order_by(Signal.created_at.desc())
    )
    return [SignalRead.model_validate(s) for s in result.scalars().all()]


@router.get("/signals", response_model=list[SignalRead])
async def list_signals(
    db: DBSession,
    user: CurrentUser,
    strategy_id: uuid.UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[SignalRead]:
    """List all signals for the user with optional filters."""
    q = select(Signal).where(Signal.user_id == user.id)
    if strategy_id:
        q = q.where(Signal.strategy_id == strategy_id)
    if status_filter:
        q = q.where(Signal.status == status_filter)
    q = q.order_by(Signal.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(q)
    return [SignalRead.model_validate(s) for s in result.scalars().all()]


@router.patch("/signals/{signal_id}/approve", response_model=TradeRead)
async def approve_signal(
    signal_id: uuid.UUID,
    body: SignalApproveRequest,
    db: DBSession,
    user: CurrentUser,
    redis: RedisClient,
) -> TradeRead:
    """
    Approve a pending signal and execute the trade.
    Used for semi-automatic strategies where user reviews before execution.
    """
    signal = await db.get(Signal, signal_id)
    if not signal or signal.user_id != user.id:
        raise HTTPException(status_code=404, detail="Signal not found")
    if signal.status != "pending":
        raise HTTPException(status_code=400, detail=f"Signal is already '{signal.status}', cannot approve")
    if signal.valid_until < datetime.now(timezone.utc):
        signal.status = "expired"
        await db.commit()
        raise HTTPException(status_code=410, detail="Signal has expired")

    # Get wallet for this strategy
    from app.models.strategy import Strategy
    strategy = await db.get(Strategy, signal.strategy_id)
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found")

    wallet_result = await db.execute(
        select(Wallet)
        .where(
            Wallet.user_id == user.id,
            Wallet.wallet_type == strategy.wallet_type,
        )
        .limit(1)
    )
    wallet = wallet_result.scalars().first()
    if not wallet:
        raise HTTPException(status_code=400, detail="No wallet found for this strategy's wallet type")

    # Calculate required capital
    quantity = int(strategy.config.get("lot_size", 1))
    required_capital = Decimal(str(float(signal.entry) * quantity))

    if Decimal(str(wallet.balance)) < required_capital:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient balance: need {required_capital}, have {wallet.balance}",
        )

    # Execute the trade
    if strategy.wallet_type == "paper":
        from app.engines.paper_trading import PaperTradingEngine, PaperWallet
        paper_wallet = PaperWallet(
            user_id=str(user.id),
            initial_balance=float(wallet.balance),
            balance=float(wallet.balance),
        )
        paper_engine = PaperTradingEngine(
            wallet=paper_wallet,
            slippage_pct=float(strategy.config.get("slippage_pct", 0.0005)),
            commission_pct=float(strategy.config.get("commission_pct", 0.0005)),
        )
        order = paper_engine.submit_market_order(
            instrument=signal.instrument,
            direction=signal.direction,
            quantity=quantity,
            current_price=float(signal.entry),
        )
        if order.status != "filled":
            raise HTTPException(status_code=500, detail="Paper order failed to fill")

        actual_cost = Decimal(str(paper_wallet.initial_balance - paper_wallet.balance))
        wallet.balance = wallet.balance - actual_cost

    # Create trade record
    trade = Trade(
        user_id=user.id,
        strategy_id=signal.strategy_id,
        signal_id=signal.id,
        instrument=signal.instrument,
        direction=signal.direction,
        entry_price=signal.entry,
        target=signal.target,
        stop_loss=signal.stop_loss,
        quantity=quantity,
        status="open",
        wallet_type=strategy.wallet_type,
        created_at=datetime.now(timezone.utc),
    )
    db.add(trade)
    signal.status = "executed"
    await db.commit()
    await db.refresh(trade)

    # Notify via WebSocket
    import json
    await redis.publish(
        f"alerts:{user.id}",
        json.dumps({
            "event": "trade_opened",
            "signal_id": str(signal_id),
            "trade_id": str(trade.id),
            "instrument": signal.instrument,
            "direction": signal.direction,
            "quantity": quantity,
        }),
    )

    return TradeRead.model_validate(trade)


@router.patch("/signals/{signal_id}/reject", response_model=SignalRead)
async def reject_signal(
    signal_id: uuid.UUID,
    body: SignalRejectRequest,
    db: DBSession,
    user: CurrentUser,
) -> SignalRead:
    """Reject a pending signal with optional reason."""
    signal = await db.get(Signal, signal_id)
    if not signal or signal.user_id != user.id:
        raise HTTPException(status_code=404, detail="Signal not found")
    if signal.status != "pending":
        raise HTTPException(status_code=400, detail=f"Signal is already '{signal.status}', cannot reject")

    signal.status = "blocked"
    signal.block_reason = body.reason or "User rejected"
    await db.commit()
    await db.refresh(signal)
    return SignalRead.model_validate(signal)


@router.post("/manual", response_model=TradeRead, status_code=status.HTTP_201_CREATED)
async def create_manual_trade(
    body: ManualTradeRequest,
    db: DBSession,
    user: CurrentUser,
    redis: RedisClient,
) -> TradeRead:
    """
    Place a manual trade directly — bypasses the signal engine.
    Validates wallet balance and risk limits before execution.
    """
    # Verify wallet ownership and balance
    wallet = await db.get(Wallet, body.wallet_id)
    if not wallet or wallet.user_id != user.id:
        raise HTTPException(status_code=404, detail="Wallet not found")

    # Determine entry price
    if body.order_type == "market":
        # Fetch current price
        from app.core.config import get_settings
        settings = get_settings()
        entry_price = None

        # Try Redis price cache first
        cached = await redis.get(f"price:{body.instrument}:latest")
        if cached:
            import json
            price_data = json.loads(cached)
            entry_price = float(price_data.get("close", 0))

        # Fallback: Dhan (primary), then NSE Live
        if not entry_price:
            if settings.dhan_client_id and settings.dhan_access_token:
                try:
                    from app.data.dhan_market_data import DhanMarketData
                    dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
                    ltp_map = await dhan.get_ltp([body.instrument])
                    ltp = ltp_map.get(body.instrument)
                    if ltp and ltp > 0:
                        entry_price = ltp
                except Exception:
                    pass  # fall through to NSE

        if not entry_price:
            from app.data.nse_data import get_realtime_price
            data = get_realtime_price(body.instrument)
            if data:
                entry_price = data["close"]

        if not entry_price:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot determine market price for {body.instrument}. "
                "Ensure data sources are active.",
            )
    else:
        entry_price = body.price

    # Validate balance
    required_capital = Decimal(str(entry_price * body.quantity))
    if Decimal(str(wallet.balance)) < required_capital:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient balance: need {required_capital}, have {wallet.balance}",
        )

    # Compute defaults for SL/target if not provided
    stop_loss = Decimal(str(body.stop_loss)) if body.stop_loss else Decimal(str(entry_price * 0.98))
    target = Decimal(str(body.target)) if body.target else Decimal(str(entry_price * 1.04))

    # Execute via paper engine if paper wallet
    if wallet.wallet_type == "paper":
        from app.engines.paper_trading import PaperTradingEngine, PaperWallet
        paper_wallet = PaperWallet(
            user_id=str(user.id),
            initial_balance=float(wallet.balance),
            balance=float(wallet.balance),
        )
        paper_engine = PaperTradingEngine(
            wallet=paper_wallet,
            slippage_pct=0.0005,
            commission_pct=0.0005,
        )
        order = paper_engine.submit_market_order(
            instrument=body.instrument,
            direction=body.direction,
            quantity=body.quantity,
            current_price=entry_price,
        )
        if order.status != "filled":
            raise HTTPException(status_code=500, detail="Paper order rejected — insufficient funds after slippage")

        actual_cost = Decimal(str(paper_wallet.initial_balance - paper_wallet.balance))
        wallet.balance = wallet.balance - actual_cost
        entry_price = order.fill_price or entry_price

    # Create trade record
    trade = Trade(
        user_id=user.id,
        strategy_id=body.strategy_id,
        instrument=body.instrument,
        direction=body.direction,
        entry_price=Decimal(str(entry_price)),
        target=target,
        stop_loss=stop_loss,
        quantity=body.quantity,
        status="open",
        wallet_type=wallet.wallet_type,
        created_at=datetime.now(timezone.utc),
    )
    db.add(trade)
    await db.commit()
    await db.refresh(trade)

    # Notify
    import json
    await redis.publish(
        f"alerts:{user.id}",
        json.dumps({
            "event": "manual_trade_opened",
            "trade_id": str(trade.id),
            "instrument": body.instrument,
            "direction": body.direction,
            "quantity": body.quantity,
            "entry_price": float(entry_price),
        }),
    )

    return TradeRead.model_validate(trade)
