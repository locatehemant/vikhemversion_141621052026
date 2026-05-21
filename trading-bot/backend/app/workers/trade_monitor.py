"""
Trade monitor — evaluates open trades against current prices and exit rules.

Celery Beat task running every 5 seconds.

Responsibilities:
  1. Check SL/target for all open trades
  2. Evaluate exit_rules from strategy config
  3. Execute exits (paper or live broker)
  4. Update trade status, P&L, wallet balance
  5. Record SL hits in circuit breaker
  6. Handle stale pending_fill trades (postback missed)
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from app.workers.celery_app import app

logger = logging.getLogger(__name__)


@app.task(name="app.workers.trade_monitor.monitor_open_trades")
def monitor_open_trades() -> dict:
    """Periodic task: check all open trades for exit conditions."""
    from app.core.database import reset_engine
    reset_engine()
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_do_monitor_open_trades())
    finally:
        loop.close()


async def _do_monitor_open_trades() -> dict:
    """Core async logic — fetches open trades and evaluates exit conditions."""
    import redis.asyncio as aioredis
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.core.config import get_settings
    from app.core.database import _get_session_maker
    from app.core.risk_manager import CircuitBreaker
    from app.models.trade import Trade
    from app.models.strategy import Strategy

    settings = get_settings()
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)

    exits_executed = 0
    trades_checked = 0

    try:
        async with _get_session_maker()() as session:
            # Fetch all open/pending_fill trades with strategy eagerly loaded
            result = await session.execute(
                select(Trade)
                .where(Trade.status.in_(["open", "pending_fill"]))
                .options(selectinload(Trade.strategy))
            )
            open_trades = result.scalars().all()

            for trade in open_trades:
                trades_checked += 1

                # Handle stale pending_fill (postback missed — older than 5 min)
                if trade.status == "pending_fill":
                    age = (datetime.now(timezone.utc) - trade.created_at).total_seconds()
                    if age > 300:  # 5 minutes
                        await _handle_stale_pending_fill(session, trade, redis_client)
                    continue

                # Get current price from Redis
                price_raw = await redis_client.get(f"price:{trade.instrument}:latest")
                if not price_raw:
                    continue
                price_data = json.loads(price_raw)
                current_price = float(price_data.get("close", 0))
                if current_price <= 0:
                    continue

                # Check SL / Target
                exit_reason = _check_sl_target(trade, current_price)

                # Check exit rules from strategy config (if strategy has them)
                if not exit_reason and trade.strategy and trade.strategy.config:
                    exit_reason = await _check_exit_rules(
                        trade, trade.strategy.config, redis_client, current_price
                    )

                # Execute exit
                if exit_reason:
                    await _execute_exit(session, trade, current_price, exit_reason, redis_client, settings)
                    exits_executed += 1

            await session.commit()

    finally:
        await redis_client.aclose()

    return {"trades_checked": trades_checked, "exits_executed": exits_executed}


def _check_sl_target(trade: "Trade", current_price: float) -> str | None:
    """Check if current price has hit stop-loss or target."""
    sl = float(trade.stop_loss) if trade.stop_loss else 0
    target = float(trade.target) if trade.target else 0

    if trade.direction == "long":
        if sl > 0 and current_price <= sl:
            return "sl_hit"
        if target > 0 and current_price >= target:
            return "target_hit"
    else:  # short
        if sl > 0 and current_price >= sl:
            return "sl_hit"
        if target > 0 and current_price <= target:
            return "target_hit"

    return None


async def _check_exit_rules(trade, strategy_config: dict, redis_client, current_price: float) -> str | None:
    """Evaluate strategy exit rules if defined."""
    exit_rules = strategy_config.get("exit_rules")
    if not exit_rules or not exit_rules.get("conditions"):
        return None

    try:
        from app.engines.signal_engine import IndicatorConfig, compute_indicators
        from app.engines.strategy_rules import evaluate_exit_rules

        indicator_config = IndicatorConfig.from_config(strategy_config)

        # Fetch price history for indicator computation
        instrument = trade.instrument
        history_raw = await redis_client.get(f"price_history:{instrument}")
        if history_raw:
            history = json.loads(history_raw)
            closes = [float(bar.get("close", 0)) for bar in history]
            highs = [float(bar.get("high", 0)) for bar in history]
            lows = [float(bar.get("low", 0)) for bar in history]
            volumes = [float(bar.get("volume", 0)) for bar in history]
        else:
            closes = [current_price]
            highs = [current_price]
            lows = [current_price]
            volumes = [0.0]

        indicators = compute_indicators(
            closes=closes,
            highs=highs,
            lows=lows,
            volumes=volumes,
            config=indicator_config,
        )

        eval_result = evaluate_exit_rules(
            rules=exit_rules,
            indicators=indicators,
            config=indicator_config,
            current_time=datetime.now(timezone.utc),
        )

        if eval_result.triggered:
            return eval_result.reason or "exit_rule"

    except Exception as e:
        logger.warning("Exit rules evaluation failed for trade=%s: %s", trade.id, e)

    return None


async def _execute_exit(session, trade, exit_price: float, reason: str, redis_client, settings) -> None:
    """Close a trade — paper or live broker."""
    from app.models.wallet import Wallet
    from sqlalchemy import select

    # Calculate P&L
    entry = float(trade.entry_price)
    if trade.direction == "long":
        pnl = (exit_price - entry) * trade.quantity
    else:
        pnl = (entry - exit_price) * trade.quantity

    # Apply slippage for paper trades
    if trade.wallet_type == "paper":
        slippage = exit_price * 0.0005 * trade.quantity
        pnl -= slippage
        trade.slippage = Decimal(str(round(slippage, 4)))
    else:
        # Live: place exit order via broker
        exit_result = await _place_live_exit_order(trade)
        if exit_result is None:
            logger.error("Exit order rejected for trade=%s — will retry next tick", trade.id)
            return

    # Update trade
    trade.status = "closed"
    trade.exit_price = Decimal(str(round(exit_price, 4)))
    trade.pnl = Decimal(str(round(pnl, 4)))
    trade.closed_at = datetime.now(timezone.utc)

    # Credit wallet
    wallet_result = await session.execute(
        select(Wallet)
        .where(
            Wallet.user_id == trade.user_id,
            Wallet.wallet_type == trade.wallet_type,
        )
        .with_for_update()
        .limit(1)
    )
    wallet = wallet_result.scalars().first()
    if wallet:
        credit = Decimal(str(round(exit_price * trade.quantity, 4)))
        wallet.balance = wallet.balance + credit

    # Record SL hit in circuit breaker
    if reason == "sl_hit":
        from app.core.risk_manager import CircuitBreaker
        cb = CircuitBreaker(redis_client, str(trade.user_id), settings=settings)
        await cb.record_sl_hit()

    # Notify via WebSocket
    await redis_client.publish(
        f"alerts:{trade.user_id}",
        json.dumps({
            "event": "trade_closed",
            "trade_id": str(trade.id),
            "instrument": trade.instrument,
            "direction": trade.direction,
            "pnl": float(pnl),
            "reason": reason,
        }),
    )

    # Telegram notification for trade closed
    from app.core.notifications import notify
    pnl_emoji = "\U00002705" if pnl >= 0 else "\U0000274c"
    await notify(
        f"{pnl_emoji} <b>Trade Closed</b>\n"
        f"Instrument: {trade.instrument}\n"
        f"Direction: {trade.direction.upper()}\n"
        f"P&L: {pnl:+.2f}\n"
        f"Reason: {reason}"
    )

    logger.info(
        "Trade closed: id=%s instrument=%s reason=%s pnl=%.2f",
        trade.id, trade.instrument, reason, pnl,
    )


async def _place_live_exit_order(trade) -> "OrderResult | None":
    """Place a live exit order via broker adapter. Returns None if rejected."""
    import asyncio
    from app.brokers.kite_adapter import KiteAdapter
    from app.core.config import get_settings

    settings = get_settings()

    # Get broker access token from Redis
    import redis.asyncio as aioredis
    r = aioredis.from_url(settings.redis_url, decode_responses=True)
    try:
        access_token = await r.get(f"kite_access_token:{trade.user_id}")
        if not access_token:
            logger.error("No Kite access token for user=%s — cannot exit trade=%s", trade.user_id, trade.id)
            return None

        broker = KiteAdapter(access_token=access_token)
        exit_direction = "sell" if trade.direction == "long" else "buy"

        # Run blocking broker call in executor
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            _sync_place_exit_order,
            broker,
            trade.instrument,
            exit_direction,
            trade.quantity,
        )
        if result.status == "rejected":
            logger.error("Live exit order rejected: trade=%s msg=%s", trade.id, result.message)
            return None
        return result
    finally:
        await r.aclose()


def _sync_place_exit_order(broker, instrument: str, direction: str, quantity: int):
    """Synchronous wrapper for broker exit order placement."""
    from kiteconnect import KiteConnect

    try:
        order_id = broker._call_with_retry(
            broker._kite.place_order,
            variety=KiteConnect.VARIETY_REGULAR,
            exchange=KiteConnect.EXCHANGE_NFO,
            tradingsymbol=instrument,
            transaction_type=(
                KiteConnect.TRANSACTION_TYPE_BUY if direction == "buy"
                else KiteConnect.TRANSACTION_TYPE_SELL
            ),
            quantity=quantity,
            product=broker._resolve_product(instrument),
            order_type=KiteConnect.ORDER_TYPE_MARKET,
        )
        from app.brokers.base import OrderResult
        return OrderResult(order_id=str(order_id), status="placed", instrument=instrument, quantity=quantity)
    except Exception as e:
        from app.brokers.base import OrderResult
        return OrderResult(order_id="", status="rejected", instrument=instrument, quantity=quantity, message=str(e))


async def _handle_stale_pending_fill(session, trade, redis_client) -> None:
    """
    Handle a trade stuck in pending_fill for > 5 minutes.
    Attempt to check order status via broker; if unavailable, mark as cancelled.
    """
    try:
        import redis.asyncio as aioredis
        from app.core.config import get_settings

        settings = get_settings()
        access_token = await redis_client.get(f"kite_access_token:{trade.user_id}")

        if access_token and trade.broker_order_id:
            from app.brokers.kite_adapter import KiteAdapter
            broker = KiteAdapter(access_token=access_token)

            loop = asyncio.get_event_loop()
            orders = await loop.run_in_executor(
                None, broker._call_with_retry, broker._kite.orders
            )
            for order in orders:
                if str(order.get("order_id")) == trade.broker_order_id:
                    status = order.get("status", "").upper()
                    if status == "COMPLETE":
                        trade.status = "open"
                        trade.entry_price = Decimal(str(order.get("average_price", float(trade.entry_price))))
                        logger.info("Stale pending_fill resolved as COMPLETE: trade=%s", trade.id)
                    elif status in ("REJECTED", "CANCELLED"):
                        trade.status = "cancelled"
                        logger.info("Stale pending_fill resolved as %s: trade=%s", status, trade.id)
                        # Refund wallet
                        await _refund_wallet(session, trade)
                    return

        # No broker access or order not found — mark as cancelled after timeout
        trade.status = "cancelled"
        logger.warning("Stale pending_fill cancelled (no broker data): trade=%s", trade.id)
        await _refund_wallet(session, trade)

    except Exception as e:
        logger.error("Error handling stale pending_fill for trade=%s: %s", trade.id, e)


async def _refund_wallet(session, trade) -> None:
    """Refund the reserved capital back to the user's wallet."""
    from app.models.wallet import Wallet
    from sqlalchemy import select

    wallet_result = await session.execute(
        select(Wallet)
        .where(
            Wallet.user_id == trade.user_id,
            Wallet.wallet_type == trade.wallet_type,
        )
        .with_for_update()
        .limit(1)
    )
    wallet = wallet_result.scalars().first()
    if wallet:
        refund = Decimal(str(float(trade.entry_price) * trade.quantity))
        wallet.balance = wallet.balance + refund
        logger.info("Refunded %.4f to wallet for cancelled trade=%s", refund, trade.id)
