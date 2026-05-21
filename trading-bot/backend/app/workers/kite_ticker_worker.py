"""
KiteTicker real-time price streaming worker.

Long-running Celery task that maintains a WebSocket connection to Zerodha's
KiteTicker for live price data. Writes tick data to Redis for consumption by
trade_monitor and strategy_worker.

Lifecycle:
  - Starts when a user activates a live strategy
  - Subscribes to instruments from all active strategies for that user
  - Writes price ticks to Redis key `price:{instrument}:latest` with 30s TTL
  - Stops on kill signal via Redis pub/sub `kill_ticker:{user_id}`
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone

from app.workers.celery_app import app

logger = logging.getLogger(__name__)


@app.task(bind=True, name="app.workers.kite_ticker_worker.start_ticker", max_retries=3)
def start_ticker(self, user_id: str) -> dict:
    """
    Long-running task: KiteTicker WebSocket connection.
    Streams real-time prices to Redis for all instruments from user's active strategies.
    """
    import redis as sync_redis
    from app.core.config import get_settings

    settings = get_settings()
    redis_client = sync_redis.from_url(settings.redis_url, decode_responses=True)

    # Get Kite access token from Redis
    access_token = redis_client.get(f"kite_access_token:{user_id}")
    if not access_token:
        logger.error("No Kite access token for user=%s — cannot start ticker", user_id)
        return {"status": "error", "reason": "no_access_token"}

    # Get instruments from active strategies
    instrument_tokens = _get_user_instrument_tokens(user_id, redis_client, settings)
    if not instrument_tokens:
        logger.warning("No instruments to subscribe for user=%s", user_id)
        return {"status": "error", "reason": "no_instruments"}

    try:
        from kiteconnect import KiteTicker as _KiteTicker

        ticker = _KiteTicker(settings.kite_api_key, access_token)

        # Build instrument token → symbol mapping for Redis key names
        token_to_symbol = _build_token_to_symbol_map(instrument_tokens, settings, access_token)

        def on_ticks(ws, ticks):
            """Process incoming ticks and write to Redis."""
            for tick in ticks:
                inst_token = tick.get("instrument_token")
                symbol = token_to_symbol.get(inst_token, str(inst_token))
                ohlc = tick.get("ohlc", {})
                price_data = {
                    "open": ohlc.get("open", 0),
                    "high": ohlc.get("high", 0),
                    "low": ohlc.get("low", 0),
                    "close": tick.get("last_price", 0),
                    "volume": tick.get("volume_traded", 0),
                    "oi": tick.get("oi", 0),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "source": "kite_ws",
                }
                # 30s TTL — stale after 30 seconds if ticker disconnects
                redis_client.setex(
                    f"price:{symbol}:latest",
                    30,
                    json.dumps(price_data),
                )

        def on_connect(ws, response):
            """Subscribe to all instrument tokens on connection."""
            logger.info(
                "KiteTicker connected for user=%s, subscribing to %d instruments",
                user_id, len(instrument_tokens),
            )
            ws.subscribe(instrument_tokens)
            ws.set_mode(ws.MODE_FULL, instrument_tokens)

        def on_close(ws, code, reason):
            logger.warning(
                "KiteTicker closed for user=%s: code=%s reason=%s",
                user_id, code, reason,
            )

        def on_error(ws, code, reason):
            logger.error(
                "KiteTicker error for user=%s: code=%s reason=%s",
                user_id, code, reason,
            )

        ticker.on_ticks = on_ticks
        ticker.on_connect = on_connect
        ticker.on_close = on_close
        ticker.on_error = on_error

        # Start ticker in a background thread
        ticker.connect(threaded=True)

        # Store ticker task info in Redis for monitoring
        redis_client.setex(
            f"ticker_status:{user_id}",
            3600,
            json.dumps({
                "status": "running",
                "started_at": datetime.now(timezone.utc).isoformat(),
                "instruments_count": len(instrument_tokens),
            }),
        )

        # Keep alive until kill signal
        pubsub = redis_client.pubsub()
        pubsub.subscribe(f"kill_ticker:{user_id}")

        logger.info("KiteTicker running for user=%s — waiting for kill signal", user_id)

        while True:
            msg = pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg and msg.get("type") == "message":
                logger.info("Kill signal received for ticker user=%s", user_id)
                break
            time.sleep(1)

        # Cleanup
        ticker.close()
        pubsub.close()

        redis_client.delete(f"ticker_status:{user_id}")
        logger.info("KiteTicker stopped for user=%s", user_id)
        return {"status": "stopped", "user_id": user_id}

    except Exception as exc:
        logger.exception("KiteTicker task failed for user=%s", user_id)
        redis_client.delete(f"ticker_status:{user_id}")
        raise self.retry(exc=exc, countdown=30)
    finally:
        redis_client.close()


@app.task(name="app.workers.kite_ticker_worker.stop_ticker")
def stop_ticker(user_id: str) -> None:
    """Send kill signal to the running ticker task for a user."""
    import redis as sync_redis
    from app.core.config import get_settings

    settings = get_settings()
    r = sync_redis.from_url(settings.redis_url, decode_responses=True)
    r.publish(f"kill_ticker:{user_id}", json.dumps({"reason": "user_request"}))
    r.close()


def _get_user_instrument_tokens(user_id: str, redis_client, settings) -> list[int]:
    """
    Get Kite instrument tokens for all instruments in user's active strategies.
    Falls back to a default set if resolution fails.
    """
    import asyncio
    from sqlalchemy import select
    from app.core.database import _get_session_maker, reset_engine
    from app.models.strategy import Strategy

    reset_engine()
    loop = asyncio.new_event_loop()
    try:
        instruments = loop.run_until_complete(
            _fetch_user_instruments(user_id)
        )
    finally:
        loop.close()

    if not instruments:
        return []

    # Resolve trading symbols to Kite instrument tokens
    # Cache instrument list in Redis for 1 hour
    cached = redis_client.get("kite_instruments_cache")
    if cached:
        all_instruments = json.loads(cached)
    else:
        try:
            from kiteconnect import KiteConnect
            access_token = redis_client.get(f"kite_access_token:{user_id}")
            kite = KiteConnect(api_key=settings.kite_api_key)
            if access_token:
                kite.set_access_token(access_token)
            all_instruments = kite.instruments("NSE") + kite.instruments("NFO")
            redis_client.setex(
                "kite_instruments_cache",
                3600,
                json.dumps(all_instruments, default=str),
            )
        except Exception as e:
            logger.error("Failed to fetch Kite instruments: %s", e)
            return []

    # Map our symbols to instrument tokens
    tokens = []
    for inst in all_instruments:
        if inst.get("tradingsymbol") in instruments or inst.get("name") in instruments:
            token = inst.get("instrument_token")
            if token:
                tokens.append(int(token))

    return list(set(tokens))  # Deduplicate


async def _fetch_user_instruments(user_id: str) -> set[str]:
    """Fetch all unique instruments from user's active strategies."""
    from sqlalchemy import select
    from app.core.database import _get_session_maker
    from app.models.strategy import Strategy

    instruments = set()
    async with _get_session_maker()() as session:
        result = await session.execute(
            select(Strategy)
            .where(
                Strategy.user_id == uuid.UUID(user_id),
                Strategy.is_active == True,
                Strategy.is_deleted == False,
            )
        )
        strategies = result.scalars().all()
        for strat in strategies:
            instrument = strat.config.get("instrument")
            if instrument:
                instruments.add(instrument)

    return instruments


def _build_token_to_symbol_map(
    instrument_tokens: list[int], settings, access_token: str
) -> dict[int, str]:
    """Build a mapping from instrument token to trading symbol."""
    import redis as sync_redis

    redis_client = sync_redis.from_url(settings.redis_url, decode_responses=True)
    try:
        cached = redis_client.get("kite_instruments_cache")
        if cached:
            all_instruments = json.loads(cached)
            token_set = set(instrument_tokens)
            mapping = {}
            for inst in all_instruments:
                token = inst.get("instrument_token")
                if token and int(token) in token_set:
                    # Prefer 'name' (e.g. NIFTY) over tradingsymbol for Redis key
                    symbol = inst.get("name") or inst.get("tradingsymbol", str(token))
                    mapping[int(token)] = symbol
            return mapping
    except Exception as e:
        logger.warning("Failed to build token-to-symbol map: %s", e)
    finally:
        redis_client.close()

    # Fallback: use token as key
    return {t: str(t) for t in instrument_tokens}
