"""
Live strategy worker — runs one Celery task per active strategy.

Key properties:
  - Single task and tick implementation (no duplicate registrations)
  - Async loop is kept per running task to avoid cross-loop DB/Redis issues
  - Uses functional Kelly sizing API from engines.kelly_sizer
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal

from app.workers.celery_app import app

logger = logging.getLogger(__name__)
POLL_INTERVAL = 5

# Thread pool for fire-and-forget async tasks (e.g. marking strategy as failed)
_executor = ThreadPoolExecutor(max_workers=2)

# Crypto symbols that should route to the Delta broker
_CRYPTO_KEYWORDS = ("BTC", "ETH", "SOL", "USDT", "USDC", "PERP", "LTC", "XRP", "DOGE", "ADA")


def _select_broker(broker_type: str, instrument: str, registry: dict):
    """
    Select the appropriate broker adapter from the registry.

    Args:
        broker_type: "kite", "delta", "dhan", or "auto"
        instrument: The trading instrument symbol
        registry: Dict of broker_name → adapter instance

    Returns:
        The selected broker adapter.
    """
    if broker_type == "kite":
        return registry["kite"]
    if broker_type == "delta":
        return registry["delta"]
    if broker_type == "dhan":
        return registry.get("dhan") or registry.get("kite")

    # Auto-select: check if instrument looks like a crypto symbol
    upper = instrument.upper()
    for kw in _CRYPTO_KEYWORDS:
        if kw in upper:
            return registry["delta"]

    # Default: prefer Dhan if available, then Kite for NSE/Indian markets
    if "dhan" in registry:
        return registry["dhan"]
    return registry["kite"]


def _on_strategy_failure(exc, task_id, args, kwargs, einfo):
    """
    Celery task failure callback.
    Submits deactivation to the thread pool executor so it doesn't block.
    """
    if not args:
        return

    strategy_id = args[0]
    user_id = args[1] if len(args) > 1 else None
    error_msg = str(exc)

    logger.error(
        "Strategy task failed: task_id=%s strategy_id=%s error=%s",
        task_id, strategy_id, error_msg,
    )

    _executor.submit(
        _run_mark_strategy_failed, strategy_id, user_id, error_msg
    )


def _run_mark_strategy_failed(strategy_id: str, user_id: str | None, error_msg: str):
    """Sync wrapper to run _mark_strategy_failed in a thread."""
    from app.core.database import reset_engine
    reset_engine()
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_mark_strategy_failed(strategy_id, user_id, error_msg))
    finally:
        loop.close()


async def _mark_strategy_failed(strategy_id: str, user_id: str | None, error_msg: str):
    """
    Mark a strategy as inactive in the database and optionally notify the user.
    """
    from sqlalchemy import update
    from app.core.database import _get_session_maker
    from app.models.strategy import Strategy

    async with _get_session_maker()() as session:
        await session.execute(
            update(Strategy)
            .where(Strategy.id == uuid.UUID(strategy_id))
            .values(is_active=False)
        )
        await session.commit()

    if user_id:
        import redis.asyncio as aioredis
        from app.core.config import get_settings

        settings = get_settings()
        r = aioredis.from_url(settings.redis_url, decode_responses=True)
        try:
            await r.publish(
                f"alerts:{user_id}",
                json.dumps({
                    "event": "strategy_failed",
                    "strategy_id": strategy_id,
                    "error": error_msg,
                }),
            )
        finally:
            await r.aclose()


@app.task(bind=True, name="app.workers.strategy_worker.run_strategy", max_retries=3)
def run_strategy(self, strategy_id: str, user_id: str) -> dict:
    """
    Long-running strategy execution task.
    Subscribes to kill:strategy:{strategy_id} AND kill:user:{user_id} and stops on either.
    """
    import redis as sync_redis
    from app.core.config import get_settings
    from app.core.database import reset_engine

    settings = get_settings()
    reset_engine()
    redis_client = sync_redis.from_url(settings.redis_url, decode_responses=True)
    pubsub = redis_client.pubsub()
    pubsub.subscribe(f"kill:strategy:{strategy_id}", f"kill:user:{user_id}")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    logger.info("Strategy worker started: strategy_id=%s user_id=%s", strategy_id, user_id)

    # ── Pre-flight check: verify at least one data source can serve this strategy ──
    try:
        preflight_result = loop.run_until_complete(
            _preflight_source_check(redis_client, strategy_id, user_id, settings)
        )
        if preflight_result == "no_source":
            return {
                "status": "failed",
                "strategy_id": strategy_id,
                "reason": "No data source available for instrument",
                "signals_generated": 0,
                "trades_placed": 0,
            }
    except Exception as exc:
        logger.warning("Pre-flight check error (continuing): %s", exc)

    signals_generated = 0
    trades_placed = 0
    last_heartbeat = time.monotonic()

    try:
        while True:
            message = pubsub.get_message(ignore_subscribe_messages=True, timeout=0.05)
            if message and message.get("type") == "message":
                payload = message.get("data", "")
                logger.warning(
                    "Kill signal received for user=%s payload=%s — stopping strategy=%s",
                    user_id,
                    payload,
                    strategy_id,
                )
                return {
                    "status": "killed",
                    "strategy_id": strategy_id,
                    "signals_generated": signals_generated,
                    "trades_placed": trades_placed,
                }

            now = time.monotonic()
            if now - last_heartbeat >= 60:
                logger.info(
                    "Strategy heartbeat: strategy_id=%s signals=%d trades=%d",
                    strategy_id,
                    signals_generated,
                    trades_placed,
                )
                # Persist heartbeat to Redis for monitoring
                redis_client.setex(
                    f"strategy_heartbeat:{strategy_id}",
                    120,
                    json.dumps({
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "signals_generated": signals_generated,
                        "trades_placed": trades_placed,
                    }),
                )
                last_heartbeat = now

            result = loop.run_until_complete(
                _execute_strategy_tick(
                    redis_sync=redis_client,
                    strategy_id=strategy_id,
                    user_id=user_id,
                    settings=settings,
                )
            )
            if result == "signal":
                signals_generated += 1
            elif result == "trade":
                signals_generated += 1
                trades_placed += 1

            time.sleep(POLL_INTERVAL)

    except Exception as exc:
        logger.exception("Strategy worker error: strategy_id=%s", strategy_id)
        raise self.retry(exc=exc, countdown=10)
    finally:
        pubsub.close()
        redis_client.close()
        loop.close()


@app.task(name="app.workers.strategy_worker.stop_strategy")
def stop_strategy(strategy_id: str, user_id: str) -> None:
    """Publish a stop signal to the specific strategy worker via Redis."""
    import redis as sync_redis
    from app.core.config import get_settings

    settings = get_settings()
    r = sync_redis.from_url(settings.redis_url, decode_responses=True)
    r.publish(f"kill:strategy:{strategy_id}", json.dumps({"reason": "user_toggle_off", "strategy_id": strategy_id}))
    r.close()


async def _publish_strategy_alert(
    async_redis,
    user_id: str,
    strategy_id: str,
    event: str,
    message: str,
    severity: str = "warning",
) -> None:
    """Publish a strategy-level alert to the user via WebSocket/Redis."""
    try:
        await async_redis.publish(
            f"alerts:{user_id}",
            json.dumps({
                "event": event,
                "strategy_id": strategy_id,
                "message": message,
                "severity": severity,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }),
        )
    except Exception as exc:
        logger.error("Failed to publish alert for strategy=%s: %s", strategy_id, exc)


async def _preflight_source_check(
    redis_sync, strategy_id: str, user_id: str, settings
) -> str:
    """
    Pre-flight check: resolve the strategy's instrument and verify at least
    one data source is configured and healthy for it. Returns 'ok' or 'no_source'.
    """
    import redis.asyncio as aioredis
    from app.core.database import _get_session_maker
    from app.data.source_manager import get_source_manager
    from app.models.strategy import Strategy

    # Resolve instrument from strategy config
    async with _get_session_maker()() as session:
        strat = await session.get(Strategy, uuid.UUID(strategy_id))
        if strat is None or not strat.is_active or strat.is_deleted:
            return "ok"  # let _execute_strategy_tick handle inactive strategies

        config = strat.config or {}
        portfolio_instruments = []
        if strat.portfolio_id:
            from app.models.portfolio import Portfolio
            portfolio = await session.get(Portfolio, strat.portfolio_id)
            if portfolio and portfolio.instruments:
                portfolio_instruments = portfolio.instruments

    if portfolio_instruments:
        instrument = portfolio_instruments[0] if len(portfolio_instruments) == 1 else config.get("instrument", portfolio_instruments[0])
    else:
        instrument = config.get("instrument", "NIFTY")

    manager = get_source_manager(settings)
    diag = manager.diagnose_sources(instrument)

    if diag["any_available"]:
        logger.info(
            "Pre-flight OK for strategy=%s instrument=%s — available sources: %s",
            strategy_id, instrument,
            [s for s, info in diag["sources"].items() if info["configured"] and info["healthy"]],
        )
        return "ok"

    # No sources available — build detailed error message
    reasons = []
    for source_name, info in diag["sources"].items():
        if not info["configured"]:
            reasons.append(f"{source_name}: {info['reason']}")
        elif not info["healthy"]:
            reasons.append(f"{source_name}: unhealthy — {info['last_error']}")

    error_msg = (
        f"No data source can serve {instrument}. "
        f"Sources checked: {'; '.join(reasons)}. "
        f"Configure at least one data source (Dhan, Kite, or ensure NSE Live is reachable)."
    )
    logger.error("Pre-flight FAILED for strategy=%s: %s", strategy_id, error_msg)

    # Notify user
    async_redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    try:
        await _publish_strategy_alert(
            async_redis, user_id, strategy_id,
            event="data_source_unavailable",
            message=error_msg,
            severity="error",
        )
    finally:
        await async_redis.aclose()

    # Mark strategy as failed
    await _mark_strategy_failed(strategy_id, user_id, error_msg)
    return "no_source"


async def _execute_strategy_tick(redis_sync, strategy_id: str, user_id: str, settings) -> str:
    """Single strategy tick: fetch data, build signal, optionally execute."""
    import redis.asyncio as aioredis
    from app.core.database import _get_session_maker
    from app.core.risk_manager import CircuitBreaker
    from app.engines.kelly_sizer import get_position_size
    from app.engines.paper_trading import PaperTradingEngine, PaperWallet
    from app.engines.signal_engine import compute_signal, IndicatorConfig, compute_indicators, compute_signal_with_indicators
    from app.engines.strategy_rules import evaluate_entry_rules
    from app.models.strategy import Strategy
    from app.models.trade import Signal, Trade

    async_redis = aioredis.from_url(settings.redis_url, decode_responses=True)

    try:
        cb = CircuitBreaker(async_redis, user_id, settings=settings)
        halted, reason = await cb.is_halted()
        if halted:
            logger.debug("Strategy %s skipped — circuit breaker: %s", strategy_id, reason)
            # Notify user when circuit breaker first triggers
            halt_key = f"cb_notified:{strategy_id}:{reason}"
            already_notified = redis_sync.get(halt_key)
            if not already_notified:
                reason_messages = {
                    "daily": f"Daily stop-loss limit ({settings.daily_sl_limit} hits) reached. Trading halted until tomorrow.",
                    "weekly": f"Weekly drawdown limit ({settings.weekly_drawdown_pct*100:.0f}%) breached. Trading halted for the week.",
                    "monthly": f"Monthly drawdown limit ({settings.monthly_drawdown_pct*100:.0f}%) breached. Admin override required.",
                    "kill_switch": "Kill switch activated. All trading halted.",
                }
                cb_message = reason_messages.get(reason, f"Circuit breaker triggered: {reason}")
                await _publish_strategy_alert(
                    async_redis, user_id, strategy_id,
                    event="circuit_breaker_triggered",
                    message=cb_message,
                    severity="error",
                )
                from app.core.notifications import notify
                await notify(f"\U0001f6a8 <b>Circuit Breaker</b>\n{cb_message}")
                redis_sync.setex(halt_key, 3600, "1")  # Don't re-notify for 1 hour
            return "skipped"

        cached_key = f"strategy_cfg:{strategy_id}"
        cached_str = redis_sync.get(cached_key)
        if cached_str:
            cached = json.loads(cached_str)
            config = cached["config"]
            wallet_type = cached["wallet_type"]
            sizing_method = cached["sizing"]
            portfolio_instruments = cached.get("portfolio_instruments", [])
            automation_mode = cached.get("automation_mode", "semi_auto")
        else:
            async with _get_session_maker()() as session:
                strat = await session.get(Strategy, uuid.UUID(strategy_id))
                if strat is None or not strat.is_active or strat.is_deleted:
                    return "skipped"
                config = strat.config
                wallet_type = strat.wallet_type
                sizing_method = strat.position_sizing_method
                automation_mode = strat.automation_mode or "semi_auto"

                # Resolve instruments from portfolio if assigned
                portfolio_instruments = []
                if strat.portfolio_id:
                    from app.models.portfolio import Portfolio
                    portfolio = await session.get(Portfolio, strat.portfolio_id)
                    if portfolio and portfolio.instruments:
                        portfolio_instruments = portfolio.instruments

            redis_sync.setex(
                cached_key,
                60,
                json.dumps(
                    {
                        "config": config,
                        "wallet_type": wallet_type,
                        "sizing": sizing_method,
                        "portfolio_instruments": portfolio_instruments,
                        "automation_mode": automation_mode,
                    }
                ),
            )

        # Instrument resolution: portfolio instruments take priority, fallback to strategy config
        if portfolio_instruments:
            instrument = portfolio_instruments[0] if len(portfolio_instruments) == 1 else config.get("instrument", portfolio_instruments[0])
        else:
            instrument = config.get("instrument", "NIFTY")

        # Manual mode: user enters trades themselves, no signal generation
        if automation_mode == "manual":
            return "skipped"

        price_raw = redis_sync.get(f"price:{instrument}:latest")
        if not price_raw:
            # Build diagnostic message with source details
            from app.data.source_manager import get_source_manager
            manager = get_source_manager(settings)
            diag = manager.diagnose_sources(instrument)
            source_details = []
            for src_name, info in diag["sources"].items():
                if not info["configured"]:
                    source_details.append(f"{src_name}: not configured")
                elif not info["healthy"]:
                    source_details.append(f"{src_name}: unhealthy ({info['last_error']})")
                else:
                    source_details.append(f"{src_name}: OK but no data yet")

            diag_msg = (
                f"No price data for {instrument}. "
                f"Sources: {'; '.join(source_details)}."
            )
            # Rate-limit alerts: only notify once per 5 minutes per instrument
            alert_key = f"price_alert_sent:{strategy_id}:{instrument}"
            already_alerted = redis_sync.get(alert_key)
            if not already_alerted:
                await _publish_strategy_alert(
                    async_redis, user_id, strategy_id,
                    event="data_source_unhealthy",
                    message=diag_msg,
                    severity="warning",
                )
                redis_sync.setex(alert_key, 300, "1")
            return "skipped"

        price_data = json.loads(price_raw)
        close_price = float(price_data.get("close", 0))
        if close_price <= 0:
            return "skipped"

        sr_raw = redis_sync.get(f"sr_levels:{instrument}")
        sr_levels = json.loads(sr_raw) if sr_raw else []

        capital_allocated = float(config.get("capital_allocated", 100000.0))

        # Check if strategy has custom rules defined
        entry_rules = config.get("entry_rules")
        indicator_config = IndicatorConfig.from_config(config)

        if entry_rules and entry_rules.get("conditions"):
            # Use rules engine: fetch price history for indicator computation
            history_raw = redis_sync.get(f"price_history:{instrument}")
            if history_raw:
                history = json.loads(history_raw)
                closes = [float(bar.get("close", 0)) for bar in history]
                highs = [float(bar.get("high", 0)) for bar in history]
                lows = [float(bar.get("low", 0)) for bar in history]
                volumes = [float(bar.get("volume", 0)) for bar in history]
            else:
                closes = [close_price]
                highs = [float(price_data.get("high", close_price))]
                lows = [float(price_data.get("low", close_price))]
                volumes = [float(price_data.get("volume", 0))]

            indicators = compute_indicators(
                closes=closes,
                highs=highs,
                lows=lows,
                volumes=volumes,
                config=indicator_config,
            )

            # Wire India VIX into indicators for vix_filter rule
            vix_raw = redis_sync.get("nse:india_vix")
            if vix_raw:
                try:
                    indicators.india_vix = float(vix_raw)
                except (ValueError, TypeError):
                    pass

            # Wire ORB data if available
            orb_raw = redis_sync.get(f"orb:{instrument}")
            if orb_raw:
                try:
                    orb_data = json.loads(orb_raw)
                    indicators.orb_high = float(orb_data.get("high", 0)) or None
                    indicators.orb_low = float(orb_data.get("low", 0)) or None
                except (ValueError, TypeError, json.JSONDecodeError):
                    pass

            # Wire OI / PCR data if available
            oi_raw = redis_sync.get(f"oi:{instrument}")
            if oi_raw:
                try:
                    oi_data = json.loads(oi_raw)
                    indicators.call_oi_change = float(oi_data.get("call_oi_change", 0)) or None
                    indicators.put_oi_change = float(oi_data.get("put_oi_change", 0)) or None
                    indicators.price_change_pct = float(oi_data.get("price_change_pct", 0)) or None
                    indicators.pcr = float(oi_data.get("pcr", 0)) or None
                    indicators.prev_pcr = float(oi_data.get("prev_pcr", 0)) or None
                except (ValueError, TypeError, json.JSONDecodeError):
                    pass

            # Evaluate entry rules
            from datetime import datetime, timezone as tz
            eval_result = evaluate_entry_rules(
                rules=entry_rules,
                indicators=indicators,
                config=indicator_config,
                current_time=datetime.now(tz.utc),
            )

            if not eval_result.triggered or eval_result.direction is None:
                return "skipped"

            # Use ATR-based SL if ATR is available and configured
            atr_based_sl = config.get("sl_method") == "atr" and indicators.atr is not None
            signal = compute_signal_with_indicators(
                instrument=instrument,
                indicators=indicators,
                sr_levels=sr_levels,
                capital_allocated=capital_allocated,
                quantity=int(config.get("lot_size", 1)),
                min_rr_ratio=float(config.get("min_rr_ratio", 2.0)),
                indicator_config=indicator_config,
                atr_based_sl=atr_based_sl,
                override_direction=eval_result.direction,
            )
        else:
            # Legacy mode: use hardcoded direction from config
            signal = compute_signal(
                instrument=instrument,
                direction=config.get("direction", "long"),
                entry_price=close_price,
                sr_levels=sr_levels,
                capital_allocated=capital_allocated,
                quantity=int(config.get("lot_size", 1)),
                min_rr_ratio=float(config.get("min_rr_ratio", 2.0)),
            )

        if signal is None:
            return "skipped"

        # ── Phase 5: Position sizing & confidence at signal creation time ──
        from app.engines.kelly_sizer import kelly_fraction as _kelly_f, vix_multiplier as _vix_m, get_position_size as _get_pos_size

        # Fetch VIX (may already be in indicators for rules path)
        _vix_raw = redis_sync.get("nse:india_vix")
        _current_vix = 14.0  # default
        if _vix_raw:
            try:
                _current_vix = float(_vix_raw)
            except (ValueError, TypeError):
                pass

        # Fetch portfolio value from wallet
        _win_rate = float(config.get("historical_win_rate", 0.5))
        _portfolio_value = float(config.get("capital_allocated", 100000.0))
        async with _get_session_maker()() as session:
            from sqlalchemy import select as _sel
            from app.models.wallet import Wallet as _Wallet
            _w_result = await session.execute(
                _sel(_Wallet).where(
                    _Wallet.user_id == uuid.UUID(user_id),
                    _Wallet.wallet_type == wallet_type,
                ).limit(1)
            )
            _wallet = _w_result.scalars().first()
            if _wallet:
                _portfolio_value = float(_wallet.balance)

        # Compute Kelly sizing
        _kf = _kelly_f(_win_rate, float(signal.rr_ratio)) / 2.0  # half-Kelly
        _vm = _vix_m(_current_vix)
        _pos_size = _get_pos_size(
            win_rate=_win_rate,
            rr_ratio=float(signal.rr_ratio),
            portfolio_value=_portfolio_value,
            vix=_current_vix,
            method=sizing_method,
        )

        # Derive lot-aware quantity
        from app.data.instrument_registry import get_lot_size
        _lot_size = get_lot_size(instrument)
        if _pos_size > 0 and signal.entry > 0:
            _raw_qty = int(_pos_size / signal.entry)
            _suggested_qty = max(_lot_size, (_raw_qty // _lot_size) * _lot_size)
        else:
            _suggested_qty = _lot_size

        signal.suggested_quantity = _suggested_qty
        signal.position_value = round(_suggested_qty * signal.entry, 2)
        signal.kelly_fraction = round(_kf, 6)
        signal.vix_multiplier = round(_vm, 2)

        # ── Confidence scoring (0–100) ──
        _conf = 0.0
        _factors: list[str] = []

        # R:R contribution (0–25 points): 2.0→15, 3.0→25
        _rr = float(signal.rr_ratio)
        _conf += min(25.0, max(0.0, (_rr - 1.0) * 12.5))
        if _rr >= 3.0:
            _factors.append(f"strong_rr_{_rr:.1f}")
        elif _rr >= 2.0:
            _factors.append(f"rr_{_rr:.1f}")

        # Kelly edge contribution (0–25 points)
        _conf += min(25.0, _kf * 100.0)
        if _kf > 0.05:
            _factors.append("positive_kelly_edge")

        # VIX contribution (0–20 points): low VIX = more confidence
        if _current_vix < 13:
            _conf += 20.0
            _factors.append(f"vix_low_{_current_vix:.0f}")
        elif _current_vix < 16:
            _conf += 15.0
            _factors.append(f"vix_moderate_{_current_vix:.0f}")
        elif _current_vix < 20:
            _conf += 8.0
            _factors.append(f"vix_elevated_{_current_vix:.0f}")
        else:
            _factors.append(f"vix_high_{_current_vix:.0f}")

        # Indicator alignment contribution (0–30 points) — only if indicators available
        _ind_score = 0.0
        if entry_rules and entry_rules.get("conditions"):
            # indicators variable is available from rules-engine branch
            if hasattr(indicators, "ema_cross") and indicators.ema_cross:
                _ind_score += 10.0
                _factors.append(f"ema_{indicators.ema_cross}_cross")
            if hasattr(indicators, "rsi") and indicators.rsi is not None:
                if indicators.rsi < 30:
                    _ind_score += 10.0
                    _factors.append(f"rsi_oversold_{indicators.rsi:.0f}")
                elif indicators.rsi > 70:
                    _ind_score += 10.0
                    _factors.append(f"rsi_overbought_{indicators.rsi:.0f}")
                elif 40 <= indicators.rsi <= 60:
                    _ind_score += 5.0
                    _factors.append(f"rsi_neutral_{indicators.rsi:.0f}")
            if hasattr(indicators, "donchian_high") and indicators.donchian_high is not None:
                if indicators.current_price >= indicators.donchian_high:
                    _ind_score += 10.0
                    _factors.append("donchian_breakout_high")
                elif indicators.donchian_low and indicators.current_price <= indicators.donchian_low:
                    _ind_score += 10.0
                    _factors.append("donchian_breakout_low")
            if hasattr(indicators, "pcr") and indicators.pcr is not None:
                if indicators.pcr > 1.5:
                    _factors.append(f"pcr_bullish_{indicators.pcr:.2f}")
                    _ind_score += 5.0
                elif indicators.pcr < 0.7:
                    _factors.append(f"pcr_bearish_{indicators.pcr:.2f}")
                    _ind_score += 5.0
        _conf += min(30.0, _ind_score)

        signal.confidence_score = max(0, min(100, int(round(_conf))))
        signal.guiding_factors = _factors

        # Guard: skip if there's already a pending signal or open trade for this strategy
        async with _get_session_maker()() as session:
            from sqlalchemy import select, and_
            existing_pending = await session.scalar(
                select(Signal.id).where(
                    and_(
                        Signal.strategy_id == uuid.UUID(strategy_id),
                        Signal.status == "pending",
                    )
                ).limit(1)
            )
            if existing_pending:
                return "skipped"

            existing_trade = await session.scalar(
                select(Trade.id).where(
                    and_(
                        Trade.strategy_id == uuid.UUID(strategy_id),
                        Trade.status.in_(["open", "pending_fill"]),
                    )
                ).limit(1)
            )
            if existing_trade:
                return "skipped"

        async with _get_session_maker()() as session:
            signal_row = Signal(
                strategy_id=uuid.UUID(strategy_id),
                user_id=uuid.UUID(user_id),
                instrument=signal.instrument,
                direction=signal.direction,
                entry=Decimal(str(signal.entry)),
                stop_loss=Decimal(str(signal.stop_loss)),
                target=Decimal(str(signal.target)),
                rr_ratio=Decimal(str(signal.rr_ratio)),
                confidence_score=signal.confidence_score,
                guiding_factors=signal.guiding_factors,
                status="pending",
            )
            session.add(signal_row)
            await session.commit()
            await session.refresh(signal_row)

        await async_redis.publish(
            f"signals:{user_id}",
            json.dumps(
                {
                    "event": "signal_generated",
                    "signal_id": str(signal_row.id),
                    "strategy_id": strategy_id,
                    "instrument": signal.instrument,
                    "direction": signal.direction,
                    "entry": signal.entry,
                    "stop_loss": signal.stop_loss,
                    "target": signal.target,
                    "rr_ratio": signal.rr_ratio,
                    "valid_until": signal_row.valid_until.isoformat(),
                    "suggested_quantity": signal.suggested_quantity,
                    "position_value": signal.position_value,
                    "kelly_fraction": signal.kelly_fraction,
                    "vix_multiplier": signal.vix_multiplier,
                    "confidence": signal.confidence_score,
                    "factors": signal.guiding_factors,
                }
            ),
        )

        # Telegram notification for new signal
        from app.core.notifications import notify
        await notify(
            f"\U0001f4e1 <b>Signal Generated</b>\n"
            f"Instrument: {signal.instrument}\n"
            f"Direction: {signal.direction.upper()}\n"
            f"Entry: {signal.entry} | Qty: {signal.suggested_quantity}\n"
            f"SL: {signal.stop_loss} | Target: {signal.target}\n"
            f"R:R = {signal.rr_ratio:.1f} | Confidence: {signal.confidence_score}%\n"
            f"Kelly: {signal.kelly_fraction:.2%} × VIX: {signal.vix_multiplier}"
        )

        if automation_mode != "auto":
            return "signal"

        # R-4: Atomic wallet balance reservation with SELECT FOR UPDATE
        # Prevents double-allocation when multiple workers read the same balance
        async with _get_session_maker()() as session:
            from sqlalchemy import select, text
            from app.models.wallet import Wallet

            wallet_result = await session.execute(
                select(Wallet)
                .where(
                    Wallet.user_id == uuid.UUID(user_id),
                    Wallet.wallet_type == wallet_type,
                )
                .with_for_update()  # Row-level lock
                .limit(1)
            )
            wallet_row = wallet_result.scalars().first()
            portfolio_value = float(wallet_row.balance) if wallet_row else 100000.0

            size_value = get_position_size(
                win_rate=float(config.get("historical_win_rate", 0.5)),
                rr_ratio=float(signal.rr_ratio),
                portfolio_value=portfolio_value,
                vix=float(config.get("vix", 14.0)),
                method=sizing_method,
                current_instrument_exposure=0.0,
                max_single_trade_pct=settings.max_single_trade_pct,
                max_instrument_pct=settings.max_instrument_pct,
            )
            if size_value <= 0:
                return "signal"

            quantity = max(1, int(size_value / max(signal.entry, 0.01)))
            required_capital = Decimal(str(quantity * signal.entry))

            if wallet_type != "paper":
                # Live trading: place order via Kite broker → pending_fill → confirmed via postback
                if wallet_row and Decimal(str(wallet_row.balance)) < required_capital:
                    logger.warning(
                        "Insufficient balance for strategy=%s: need=%s have=%s",
                        strategy_id, required_capital, wallet_row.balance,
                    )
                    await _publish_strategy_alert(
                        async_redis, user_id, strategy_id,
                        event="insufficient_balance",
                        message=f"Insufficient balance for {instrument}: need ₹{required_capital:.2f}, have ₹{wallet_row.balance:.2f}",
                        severity="error",
                    )
                    return "signal"

                # Get Kite access token from Redis
                kite_token = redis_sync.get(f"kite_access_token:{user_id}")
                if not kite_token:
                    logger.warning(
                        "No Kite access token for user=%s — signal only (no live execution)",
                        user_id,
                    )
                    await _publish_strategy_alert(
                        async_redis, user_id, strategy_id,
                        event="broker_token_missing",
                        message="Auto mode active but no broker API token found. Connect your broker to enable live trading.",
                        severity="error",
                    )
                    return "signal"

                # Place order via broker (non-blocking via executor)
                from app.brokers.kite_adapter import KiteAdapter

                broker = KiteAdapter(access_token=kite_token)
                result = await asyncio.get_event_loop().run_in_executor(
                    None,
                    broker._sync_place_market_order,
                    signal.instrument,
                    signal.direction,
                    quantity,
                    False,
                )

                if result.status == "rejected":
                    logger.error(
                        "Live order rejected: strategy=%s instrument=%s msg=%s",
                        strategy_id, signal.instrument, result.message,
                    )
                    return "signal"

                # Debit wallet under lock
                if wallet_row:
                    wallet_row.balance = wallet_row.balance - required_capital
                    session.add(wallet_row)

                # Record trade as pending_fill (confirmed via Kite postback)
                trade = Trade(
                    user_id=uuid.UUID(user_id),
                    strategy_id=uuid.UUID(strategy_id),
                    signal_id=signal_row.id,
                    instrument=signal.instrument,
                    direction=signal.direction,
                    entry_price=Decimal(str(signal.entry)),
                    target=Decimal(str(signal.target)),
                    stop_loss=Decimal(str(signal.stop_loss)),
                    quantity=quantity,
                    status="pending_fill",
                    wallet_type=wallet_type,
                    broker_order_id=result.order_id,
                    broker_name="kite",
                    created_at=datetime.now(timezone.utc),
                )
                session.add(trade)
                db_signal = await session.get(Signal, signal_row.id)
                if db_signal is not None:
                    db_signal.status = "executed"
                await session.commit()

                await async_redis.publish(
                    f"alerts:{user_id}",
                    json.dumps({
                        "event": "order_placed",
                        "strategy_id": strategy_id,
                        "signal_id": str(signal_row.id),
                        "instrument": signal.instrument,
                        "direction": signal.direction,
                        "quantity": quantity,
                        "broker_order_id": result.order_id,
                    }),
                )

                logger.info(
                    "Live order placed: strategy=%s instrument=%s qty=%d order_id=%s",
                    strategy_id, signal.instrument, quantity, result.order_id,
                )
                await notify(
                    f"\U0001f680 <b>Live Order Placed</b>\n"
                    f"Instrument: {signal.instrument}\n"
                    f"Direction: {signal.direction.upper()}\n"
                    f"Qty: {quantity} @ {signal.entry}\n"
                    f"Order ID: {result.order_id}"
                )
                return "trade"

            paper_wallet = PaperWallet(
                user_id=user_id,
                initial_balance=portfolio_value,
                balance=portfolio_value,
            )
            paper_engine = PaperTradingEngine(
                wallet=paper_wallet,
                slippage_pct=float(config.get("slippage_pct", 0.0005)),
                commission_pct=float(config.get("commission_pct", 0.0005)),
            )
            order = paper_engine.submit_market_order(
                instrument=signal.instrument,
                direction=signal.direction,
                quantity=quantity,
                current_price=signal.entry,
            )
            if order.status != "filled":
                return "signal"

            # Atomically deduct balance from wallet (still under FOR UPDATE lock)
            # Use actual cost from paper engine (includes slippage + commission)
            actual_cost = Decimal(str(
                paper_wallet.initial_balance - paper_wallet.balance
            ))
            if wallet_row:
                if Decimal(str(wallet_row.balance)) < actual_cost:
                    logger.warning(
                        "Insufficient balance after slippage for strategy=%s: need=%s have=%s",
                        strategy_id, actual_cost, wallet_row.balance,
                    )
                    await _publish_strategy_alert(
                        async_redis, user_id, strategy_id,
                        event="insufficient_balance",
                        message=f"Insufficient paper balance after slippage: need ₹{actual_cost:.2f}, have ₹{wallet_row.balance:.2f}",
                        severity="error",
                    )
                    return "signal"
                wallet_row.balance = wallet_row.balance - actual_cost
                session.add(wallet_row)

            # Record trade in the SAME transaction as balance deduction (ACID)
            trade = Trade(
                user_id=uuid.UUID(user_id),
                strategy_id=uuid.UUID(strategy_id),
                signal_id=signal_row.id,
                instrument=signal.instrument,
                direction=signal.direction,
                entry_price=Decimal(str(order.fill_price or signal.entry)),
                target=Decimal(str(signal.target)),
                stop_loss=Decimal(str(signal.stop_loss)),
                quantity=quantity,
                status="open",
                wallet_type=wallet_type,
                created_at=datetime.now(timezone.utc),
            )
            session.add(trade)
            db_signal = await session.get(Signal, signal_row.id)
            if db_signal is not None:
                db_signal.status = "executed"
            await session.commit()

        await async_redis.publish(
            f"alerts:{user_id}",
            json.dumps(
                {
                    "event": "trade_opened",
                    "strategy_id": strategy_id,
                    "signal_id": str(signal_row.id),
                    "instrument": signal.instrument,
                    "direction": signal.direction,
                    "quantity": quantity,
                    "entry": float(order.fill_price or signal.entry),
                }
            ),
        )
        await notify(
            f"\U0001f4b0 <b>Paper Trade Opened</b>\n"
            f"Instrument: {signal.instrument}\n"
            f"Direction: {signal.direction.upper()}\n"
            f"Qty: {quantity} @ {order.fill_price or signal.entry}\n"
            f"SL: {signal.stop_loss} | Target: {signal.target}"
        )
        return "trade"

    finally:
        await async_redis.aclose()
