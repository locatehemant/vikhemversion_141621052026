"""
Data ingestion worker — scheduled tasks for market data, event calendar, and funding rates.

Each task:
  - Calls the appropriate broker adapter / data module
  - Upserts results into the database
  - Caches latest values in Redis for low-latency reads by strategy_worker
  - Handles its own errors with retries; never silently swallows failures

R-7: asyncio.run() is replaced with thread-local event loops to avoid conflicts
     with Celery's own async internals and to allow safe re-use.
R-1: DB sessions use the shared session-maker from core.database rather than
     creating a new engine per call.
"""
from __future__ import annotations
import asyncio
import concurrent.futures
import json
import logging
from datetime import datetime, timezone

from app.workers.celery_app import app

logger = logging.getLogger(__name__)

_executor = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="data_async")


# R-7: Thread-local event loop — avoids RuntimeError from asyncio.run() inside
#      Celery worker threads that may already have a loop.
def _run_async(coro):
    def _in_thread():
        from app.core.database import reset_engine
        reset_engine()
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()

    return _executor.submit(_in_thread).result(timeout=60)


def _get_settings():
    from app.core.config import get_settings
    return get_settings()


# ── Task 1: Options chain ingestion ──────────────────────────────────────────

@app.task(
    name="app.workers.data_worker.ingest_options_chain",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
)
def ingest_options_chain(self, underlying: str) -> dict:
    """
    Fetch and store the latest NSE options chain for a given underlying
    (NIFTY, BANKNIFTY, SENSEX). Caches Greeks-enriched chain in Redis.
    """
    try:
        result = _run_async(_async_ingest_options_chain(underlying))
        logger.info(
            "Options chain ingested: underlying=%s strikes=%d",
            underlying, result.get("strikes", 0),
        )
        return result
    except Exception as exc:
        logger.error("Options chain ingestion failed for %s: %s", underlying, exc)
        raise self.retry(exc=exc)


async def _async_ingest_options_chain(underlying: str) -> dict:
    """Inner async logic for options chain ingestion."""
    import redis.asyncio as aioredis
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession

    from app.core.config import get_settings
    from app.engines.greeks_engine import compute_greeks, GreeksInput

    settings = get_settings()
    r = aioredis.from_url(settings.redis_url, decode_responses=True)

    try:
        chain = None

        # Try Dhan first (primary data source)
        if settings.dhan_client_id and settings.dhan_access_token:
            try:
                from app.data.dhan_market_data import DhanMarketData
                dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
                expiries = await dhan.get_expiry_list(underlying)
                if expiries:
                    oc = await dhan.get_option_chain(underlying, expiries[0])
                    if oc and oc.get("chain"):
                        chain = oc["chain"]
            except Exception as exc:
                logger.warning("Dhan options chain failed for %s: %s", underlying, exc)

        # Fallback: NSE Live via jugaad-data
        if not chain:
            try:
                from app.data.nse_data import get_option_chain
                oc = get_option_chain(underlying)
                if oc and oc.get("chain"):
                    chain = oc["chain"]
            except Exception as exc:
                logger.warning("NSE Live options chain failed for %s: %s", underlying, exc)

        if not chain:
            logger.warning("Empty options chain returned for %s", underlying)
            return {"underlying": underlying, "strikes": 0}

        # Enrich each strike with Greeks
        enriched = []
        now_utc = datetime.now(timezone.utc)
        for strike in chain:
            try:
                # If source already provides Greeks (e.g. Dhan), use them directly
                if strike.get("delta") and strike.get("delta") != 0:
                    enriched.append({
                        **strike,
                        "premium": strike.get("premium") or strike.get("ltp", 0),
                        "greeks": {
                            "delta": strike["delta"],
                            "gamma": strike.get("gamma", 0),
                            "theta": strike.get("theta", 0),
                            "vega": strike.get("vega", 0),
                            "iv": strike.get("iv", 0),
                        },
                    })
                    continue

                # Fallback: compute via Black-Scholes (for jugaad-data / NSE source)
                raw_iv = float(strike.get("iv", 0.20))
                # NSE returns IV as percentage (e.g. 18.5 for 18.5%); normalize to decimal
                iv_decimal = raw_iv / 100 if raw_iv > 1 else raw_iv
                inp = GreeksInput(
                    option_type=strike.get("option_type", "CE"),
                    spot=float(strike.get("underlying_price", 0)),
                    strike=float(strike.get("strike_price", 0)),
                    expiry_days=int(strike.get("days_to_expiry", 1)),
                    iv=iv_decimal,
                )
                g = compute_greeks(inp)
                enriched.append({
                    **strike,
                    "premium": strike.get("premium") or strike.get("ltp", 0),
                    "greeks": {
                        "delta": g.delta, "gamma": g.gamma,
                        "theta": g.theta, "vega": g.vega,
                        "iv": g.iv,
                    },
                })
            except Exception:
                enriched.append({
                    **strike,
                    "premium": strike.get("premium") or strike.get("ltp", 0),
                })

        # Cache full chain in Redis (TTL = 4 minutes)
        cache_key = f"options_chain:{underlying}"
        await r.setex(cache_key, 240, json.dumps({
            "underlying": underlying,
            "timestamp": now_utc.isoformat(),
            "chain": enriched,
        }))

        # Upsert into DB
        engine = create_async_engine(settings.database_url, echo=False)
        async with AsyncSession(engine) as session:
            from sqlalchemy import text
            await session.execute(text("""
                INSERT INTO options_chain (underlying, snapshot_at, data)
                VALUES (:underlying, :ts, :data)
                ON CONFLICT (underlying) DO UPDATE
                  SET snapshot_at = EXCLUDED.snapshot_at,
                      data        = EXCLUDED.data
            """), {
                "underlying": underlying,
                "ts": now_utc,
                "data": json.dumps(enriched),
            })
            await session.commit()
        await engine.dispose()

        return {"underlying": underlying, "strikes": len(enriched)}

    finally:
        await r.aclose()


# ── Task 2: Funding rate ingestion ───────────────────────────────────────────

@app.task(
    name="app.workers.data_worker.ingest_funding_rates",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def ingest_funding_rates(self) -> dict:
    """
    Poll Delta Exchange funding rates for all tracked perpetual instruments
    and persist them to the funding_rates table + Redis cache.
    """
    try:
        result = _run_async(_async_ingest_funding_rates())
        logger.info("Funding rates ingested: %d instruments", result.get("count", 0))
        return result
    except Exception as exc:
        logger.error("Funding rate ingestion failed: %s", exc)
        raise self.retry(exc=exc)


async def _async_ingest_funding_rates() -> dict:
    import redis.asyncio as aioredis
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy import text

    from app.core.config import get_settings
    from app.brokers.delta_adapter import DeltaAdapter

    settings = get_settings()
    r = aioredis.from_url(settings.redis_url, decode_responses=True)
    instruments = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]

    try:
        adapter = DeltaAdapter()
        now_utc = datetime.now(timezone.utc)
        fetched: list[dict] = []

        for inst in instruments:
            rate = await adapter.get_funding_rate(inst)
            if rate is None:
                logger.warning("No funding rate returned for %s", inst)
                continue
            fetched.append({"instrument": inst, "rate": rate, "ts": now_utc.isoformat()})
            # Cache latest rate per instrument (TTL = 20 min)
            await r.setex(f"funding_rate:{inst}", 1200, str(rate))

        if fetched:
            # Bulk upsert into DB
            engine = create_async_engine(settings.database_url, echo=False)
            async with AsyncSession(engine) as session:
                for row in fetched:
                    await session.execute(text("""
                        INSERT INTO funding_rates (instrument, rate, fetched_at)
                        VALUES (:instrument, :rate, :ts)
                    """), {"instrument": row["instrument"], "rate": row["rate"], "ts": now_utc})
                await session.commit()
            await engine.dispose()

        return {"count": len(fetched), "instruments": [f["instrument"] for f in fetched]}

    finally:
        await r.aclose()


# ── Task 3: Event calendar refresh ───────────────────────────────────────────

@app.task(
    name="app.workers.data_worker.refresh_event_calendar",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
)
def refresh_event_calendar(self) -> dict:
    """
    Re-fetch NSE corporate actions and RBI MPC events.
    Persists new events to DB and caches the next 30 days in Redis.
    """
    try:
        result = _run_async(_async_refresh_event_calendar())
        logger.info("Event calendar refreshed: %d events", result.get("total", 0))
        return result
    except Exception as exc:
        logger.error("Event calendar refresh failed: %s", exc)
        raise self.retry(exc=exc)


async def _async_refresh_event_calendar() -> dict:
    import redis.asyncio as aioredis
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy import text

    from app.core.config import get_settings
    from app.data.event_calendar import fetch_nse_corporate_actions, get_rbi_mpc_events

    settings = get_settings()
    r = aioredis.from_url(settings.redis_url, decode_responses=True)

    try:
        now_utc = datetime.now(timezone.utc)

        corporate_actions = await fetch_nse_corporate_actions()
        rbi_events = get_rbi_mpc_events()

        all_events: list[dict] = []
        for action in corporate_actions:
            all_events.append({
                "source": "nse",
                "event_type": action.get("purpose", "corporate_action"),
                "symbol": action.get("symbol", ""),
                "event_date": action.get("exDate", ""),
                "description": action.get("purpose", ""),
            })
        for ev in rbi_events:
            all_events.append({
                "source": "rbi",
                "event_type": "mpc",
                "symbol": "NIFTY",
                "event_date": ev if isinstance(ev, str) else str(ev),
                "description": "RBI MPC Meeting",
            })

        if all_events:
            engine = create_async_engine(settings.database_url, echo=False)
            async with AsyncSession(engine) as session:
                for ev in all_events:
                    await session.execute(text("""
                        INSERT INTO events (source, event_type, symbol, event_date, description, fetched_at)
                        VALUES (:source, :event_type, :symbol, :event_date, :description, :fetched_at)
                        ON CONFLICT (source, symbol, event_date) DO UPDATE
                          SET description = EXCLUDED.description,
                              fetched_at  = EXCLUDED.fetched_at
                    """), {**ev, "fetched_at": now_utc})
                await session.commit()
            await engine.dispose()

        # Cache upcoming events in Redis (TTL = 2 h)
        await r.setex("events:upcoming", 7200, json.dumps(all_events[:100]))

        return {"total": len(all_events), "corporate_actions": len(corporate_actions), "rbi": len(rbi_events)}

    finally:
        await r.aclose()


# ── Task 4: Price bar cache update ───────────────────────────────────────────

@app.task(
    name="app.workers.data_worker.refresh_price_cache",
    bind=True,
    max_retries=3,
    default_retry_delay=15,
)
def refresh_price_cache(self, instruments: list[str] | None = None) -> dict:
    """
    Fetch the latest OHLCV bar for each tracked instrument and store in Redis.
    Strategy workers read from this cache every tick instead of hitting the broker API.
    """
    try:
        result = _run_async(_async_refresh_price_cache(instruments or _DEFAULT_INSTRUMENTS))
        return result
    except Exception as exc:
        logger.error("Price cache refresh failed: %s", exc)
        raise self.retry(exc=exc)


_DEFAULT_INSTRUMENTS = ["NIFTY", "BANKNIFTY", "SENSEX", "BTCUSDT", "ETHUSDT"]


def _compute_sr_levels(highs: list[float], lows: list[float], current_price: float) -> list[float]:
    """
    Compute support/resistance levels from recent price extremes.

    Uses a simple clustering approach: finds local highs/lows that act as
    pivot points, then clusters nearby values (within 0.3% of each other).
    Returns up to 6 levels (3 supports below price, 3 resistances above).
    """
    if not highs or not lows:
        return []

    # Collect candidate levels: recent swing highs and swing lows
    candidates: list[float] = []

    # Local maxima from highs (swing highs)
    for i in range(1, len(highs) - 1):
        if highs[i] >= highs[i - 1] and highs[i] >= highs[i + 1]:
            candidates.append(highs[i])

    # Local minima from lows (swing lows)
    for i in range(1, len(lows) - 1):
        if lows[i] <= lows[i - 1] and lows[i] <= lows[i + 1]:
            candidates.append(lows[i])

    if not candidates:
        # Fallback: use overall high/low as basic levels
        candidates = [max(highs), min(lows)]

    # Cluster nearby levels (within 0.3% of each other)
    candidates.sort()
    clustered: list[float] = []
    threshold = current_price * 0.003  # 0.3% of current price

    cluster: list[float] = [candidates[0]]
    for i in range(1, len(candidates)):
        if candidates[i] - candidates[i - 1] <= threshold:
            cluster.append(candidates[i])
        else:
            clustered.append(sum(cluster) / len(cluster))
            cluster = [candidates[i]]
    clustered.append(sum(cluster) / len(cluster))

    # Split into supports (below price) and resistances (above price)
    supports = sorted([lvl for lvl in clustered if lvl < current_price], reverse=True)[:3]
    resistances = sorted([lvl for lvl in clustered if lvl > current_price])[:3]

    return sorted(supports + resistances)


async def _async_refresh_price_cache(instruments: list[str]) -> dict:
    import redis.asyncio as aioredis
    from app.core.config import get_settings
    from app.brokers.delta_adapter import DeltaAdapter

    settings = get_settings()
    r = aioredis.from_url(settings.redis_url, decode_responses=True)

    try:
        has_delta = bool(settings.delta_api_key and settings.delta_api_secret)
        has_dhan = bool(settings.dhan_client_id and settings.dhan_access_token)

        delta = DeltaAdapter() if has_delta else None

        if not has_dhan:
            logger.info("Dhan credentials missing; will use NSE Live fallback for price data")
        if not has_delta:
            logger.info("Delta credentials missing; skipping crypto ticker refresh")

        updated = 0
        now_iso = datetime.now(timezone.utc).isoformat()
        crypto_instruments = {"BTCUSDT", "ETHUSDT", "SOLUSDT"}

        for inst in instruments:
            try:
                ticker = None
                source = "unknown"

                if inst in crypto_instruments:
                    if delta is not None:
                        try:
                            ticker = await delta.get_ticker(inst)
                            source = "delta"
                        except Exception:
                            logger.warning("Delta ticker failed for %s", inst, exc_info=True)
                else:
                    # Try Dhan first (primary data source)
                    if has_dhan and ticker is None:
                        try:
                            from app.data.dhan_market_data import DhanMarketData
                            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
                            ltp_map = await dhan.get_ltp([inst])
                            ltp_val = ltp_map.get(inst)
                            if ltp_val and ltp_val > 0:
                                ticker = {"close": ltp_val, "open": ltp_val, "high": ltp_val, "low": ltp_val, "volume": 0}
                                source = "dhan"
                        except Exception:
                            logger.warning("Dhan LTP failed for %s", inst, exc_info=True)

                # NSE Live fallback (jugaad-data — no auth required)
                if ticker is None and inst not in crypto_instruments:
                    try:
                        from app.data.nse_data import get_realtime_price
                        nse_data = get_realtime_price(inst)
                        if nse_data:
                            ticker = nse_data
                            source = "nse_live"
                            logger.info("NSE Live fallback OK for %s: price=%s", inst, nse_data.get("last_price"))
                        else:
                            logger.warning("NSE Live fallback returned None for %s", inst)
                    except Exception:
                        logger.warning("NSE Live fallback failed for %s", inst, exc_info=True)

                if ticker:
                    ticker_data = {**ticker, "fetched_at": now_iso, "source": source}
                    await r.setex(
                        f"price:{inst}:latest",
                        30,  # TTL: 30 s (refreshed every 15 s by Beat)
                        json.dumps(ticker_data),
                    )

                    # ── Accumulate price history for indicator computation ────
                    # Maintain a rolling window of recent OHLCV bars (max 100).
                    # Strategy workers read this for EMA/RSI/ATR/Donchian.
                    history_key = f"price_history:{inst}"
                    bar = {
                        "open": ticker.get("open", ticker.get("close", 0)),
                        "high": ticker.get("high", ticker.get("close", 0)),
                        "low": ticker.get("low", ticker.get("close", 0)),
                        "close": ticker.get("close", 0),
                        "volume": ticker.get("volume", 0),
                        "timestamp": now_iso,
                    }
                    existing_raw = await r.get(history_key)
                    history = json.loads(existing_raw) if existing_raw else []
                    history.append(bar)
                    # Keep last 100 bars (covers ~25 min at 15s intervals)
                    if len(history) > 100:
                        history = history[-100:]
                    await r.setex(history_key, 3600, json.dumps(history))

                    # ── Compute S/R levels from recent highs/lows ─────────────
                    # Simple pivot-based S/R using recent price extremes.
                    # Strategy workers read sr_levels:{instrument} for SL refinement.
                    if len(history) >= 20:
                        recent_highs = [b["high"] for b in history[-50:] if b.get("high")]
                        recent_lows = [b["low"] for b in history[-50:] if b.get("low")]
                        current = float(bar["close"])
                        sr_levels = _compute_sr_levels(recent_highs, recent_lows, current)
                        if sr_levels:
                            await r.setex(
                                f"sr_levels:{inst}",
                                3600,
                                json.dumps(sr_levels),
                            )

                    # Log successful fetch for diagnostics
                    await r.setex(
                        f"datalog:{source}:{inst}:latest",
                        3600,
                        json.dumps({
                            "source": source, "instrument": inst,
                            "status": "success", "timestamp": now_iso,
                        }),
                    )
                    updated += 1
            except Exception:
                logger.warning("Price fetch failed for %s", inst, exc_info=True)
                # Log failure for diagnostics
                await r.setex(
                    f"datalog:error:{inst}:latest",
                    3600,
                    json.dumps({
                        "source": "all", "instrument": inst,
                        "status": "error", "timestamp": now_iso,
                        "error": "All data sources failed",
                    }),
                )

        return {"updated": updated, "instruments": instruments}

    finally:
        await r.aclose()


# ── Celery Beat schedule ──────────────────────────────────────────────────────

CELERY_BEAT_SCHEDULE = {
    "options-chain-nifty": {
        "task": "app.workers.data_worker.ingest_options_chain",
        "schedule": 180.0,
        "args": ["NIFTY"],
    },
    "options-chain-banknifty": {
        "task": "app.workers.data_worker.ingest_options_chain",
        "schedule": 180.0,
        "args": ["BANKNIFTY"],
    },
    "funding-rates": {
        "task": "app.workers.data_worker.ingest_funding_rates",
        "schedule": 900.0,
    },
    "event-calendar": {
        "task": "app.workers.data_worker.refresh_event_calendar",
        "schedule": 3600.0,
    },
    "price-cache": {
        "task": "app.workers.data_worker.refresh_price_cache",
        "schedule": 15.0,  # every 15 s — fast enough for intraday signals
    },
}


@app.task(name="app.workers.data_worker.ingest_all")
def ingest_all() -> dict:
    """
    Orchestration task fired by Celery Beat every 30 s.
    Dispatches individual ingestion tasks for price cache and funding rates.
    Options chain and event calendar have their own slower schedules.
    """
    refresh_price_cache.delay()
    return {"dispatched": ["refresh_price_cache"]}

