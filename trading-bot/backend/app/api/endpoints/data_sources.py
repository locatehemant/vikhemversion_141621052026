"""
Data sources API — unified endpoint for fetching market data from multiple sources.

Supports:
  - Dhan — primary source for NSE equities and F&O (when configured)
  - NSE Live (jugaad-data) — fallback for gaps (India VIX, market breadth)
  - Kite Connect — trade execution only, NOT used for market data
  - Delta Exchange — crypto perpetuals

Provides data source status, toggling, and multi-source price comparison.
"""
import json
import logging
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, RedisClient, BrokerRegistry
from app.core.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/data", tags=["data-sources"])

settings = get_settings()


# ── Market Status Helper ─────────────────────────────────────────────────────

def _get_market_status() -> dict[str, Any]:
    """Return NSE market open/closed status with details."""
    from datetime import timedelta

    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(ist)
    weekday = now_ist.weekday()
    day_name = now_ist.strftime("%A")

    market_open_time = now_ist.replace(hour=9, minute=15, second=0, microsecond=0)
    market_close_time = now_ist.replace(hour=15, minute=30, second=0, microsecond=0)

    if weekday >= 5:
        return {
            "is_open": False,
            "exchange": "NSE",
            "reason": f"Weekend ({day_name})",
            "current_time_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "next_open": "Monday 09:15 IST",
            "market_hours": "09:15 - 15:30 IST",
        }
    elif now_ist < market_open_time:
        return {
            "is_open": False,
            "exchange": "NSE",
            "reason": "Pre-market hours",
            "current_time_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "opens_at": "09:15 IST",
            "market_hours": "09:15 - 15:30 IST",
        }
    elif now_ist > market_close_time:
        return {
            "is_open": False,
            "exchange": "NSE",
            "reason": "Market closed for the day",
            "current_time_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "closed_at": "15:30 IST",
            "next_open": "Tomorrow 09:15 IST" if weekday < 4 else "Monday 09:15 IST",
            "market_hours": "09:15 - 15:30 IST",
        }
    else:
        return {
            "is_open": True,
            "exchange": "NSE",
            "current_time_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "closes_at": "15:30 IST",
            "market_hours": "09:15 - 15:30 IST",
        }


# ── Schemas ───────────────────────────────────────────────────────────────────

class DataSourceStatus(BaseModel):
    name: str
    enabled: bool
    connected: bool
    last_fetch: str | None = None
    error: str | None = None


class DataSourcesResponse(BaseModel):
    sources: list[DataSourceStatus]
    active_sources: list[str]


class PriceResponse(BaseModel):
    instrument: str
    source: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: int | None = None
    last_price: float | None = None
    timestamp: str | None = None


class HistoricalDataResponse(BaseModel):
    instrument: str
    source: str
    bars: list[dict[str, Any]]
    count: int


class MultiSourcePriceResponse(BaseModel):
    instrument: str
    prices: dict[str, PriceResponse | None]


class DataSourceHealthResponse(BaseModel):
    nse_live: dict[str, Any] | None = None
    kite: dict[str, Any] | None = None
    delta: dict[str, Any] | None = None
    dhan: dict[str, Any] | None = None
    market_status: dict[str, Any] | None = None


class UpdateActiveSourcesRequest(BaseModel):
    active_sources: list[str] = Field(..., description="List of data source names to activate")


@router.get("/sources/health", response_model=DataSourceHealthResponse)
async def get_data_sources_health(
    _: CurrentUser,
    broker_registry: BrokerRegistry,
) -> DataSourceHealthResponse:
    """
    Health check for all configured data sources.
    Returns latency and connectivity status for each source.
    """
    import time as _time

    result: dict[str, Any] = {}

    # Dhan health (primary data source)
    if settings.dhan_client_id and settings.dhan_access_token:
        try:
            from app.data.dhan_market_data import DhanMarketData
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            t0 = _time.monotonic()
            ltp_map = await dhan.get_ltp(["NIFTY"])
            latency_ms = int((_time.monotonic() - t0) * 1000)
            if ltp_map.get("NIFTY"):
                result["dhan"] = {"status": "ok", "latency_ms": latency_ms, "role": "primary"}
            else:
                result["dhan"] = {"status": "degraded", "message": "No data returned", "latency_ms": latency_ms, "role": "primary"}
        except Exception as exc:
            result["dhan"] = {"status": "error", "message": str(exc), "role": "primary"}
    else:
        result["dhan"] = {"status": "not_configured", "message": "DHAN_CLIENT_ID not set", "role": "primary"}

    # NSE Live health (fallback for India VIX, market breadth)
    try:
        from app.data.nse_data import get_realtime_price
        t0 = _time.monotonic()
        data = get_realtime_price("NIFTY")
        latency_ms = int((_time.monotonic() - t0) * 1000)
        if data:
            result["nse_live"] = {"status": "ok", "latency_ms": latency_ms, "role": "fallback"}
        else:
            result["nse_live"] = {"status": "degraded", "message": "No data returned", "latency_ms": latency_ms, "role": "fallback"}
    except Exception as exc:
        result["nse_live"] = {"status": "error", "message": str(exc), "role": "fallback"}

    # Kite health (execution only — not used for market data)
    if settings.kite_api_key:
        if "kite" in broker_registry:
            result["kite"] = {"status": "ok", "latency_ms": 0, "role": "execution_only"}
        else:
            result["kite"] = {"status": "error", "message": "Broker not connected", "role": "execution_only"}
    else:
        result["kite"] = {"status": "not_configured", "message": "KITE_API_KEY not set", "role": "execution_only"}

    # Delta health
    if settings.delta_api_key:
        if "delta" in broker_registry:
            result["delta"] = {"status": "ok", "latency_ms": 0}
        else:
            result["delta"] = {"status": "error", "message": "Broker not connected"}
    else:
        result["delta"] = {"status": "not_configured", "message": "DELTA_API_KEY not set"}

    # Market status
    result["market_status"] = _get_market_status()

    return DataSourceHealthResponse(**result)


@router.get("/market-status")
async def get_market_status() -> dict:
    """
    Get current NSE market open/closed status.
    No authentication required — useful for landing page.
    """
    return _get_market_status()


@router.put("/sources/active", response_model=DataSourcesResponse)
async def update_active_sources(
    request: UpdateActiveSourcesRequest,
    user: CurrentUser,
    redis: RedisClient,
    broker_registry: BrokerRegistry,
) -> DataSourcesResponse:
    """Update the active data sources for the current user."""
    # Reject empty array
    if not request.active_sources:
        raise HTTPException(
            status_code=422,
            detail="At least one data source required"
        )

    # Validate that requested sources are available
    available_sources = {"nse_live", "kite", "delta", "dhan"}
    invalid_sources = set(request.active_sources) - available_sources
    if invalid_sources:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid data sources: {', '.join(invalid_sources)}. Available: {', '.join(available_sources)}"
        )

    # Store user's active sources preference in Redis
    user_key = f"user:{user.id}:active_data_sources"
    await redis.set(user_key, json.dumps(request.active_sources))

    # Return updated status (same logic as get_data_sources)
    return await get_data_sources(user, redis, broker_registry)

@router.get("/sources", response_model=DataSourcesResponse)
async def get_data_sources(
    user: CurrentUser,
    redis: RedisClient,
    broker_registry: BrokerRegistry,
) -> DataSourcesResponse:
    """Get status of all configured data sources."""
    sources: list[DataSourceStatus] = []

    # Get user's active sources preference from Redis
    user_key = f"user:{user.id}:active_data_sources"
    user_active_raw = await redis.get(user_key)
    first_load = user_active_raw is None

    user_active_sources = set()
    if user_active_raw:
        try:
            user_active_sources = set(json.loads(user_active_raw))
        except json.JSONDecodeError:
            pass

    # NSE Live (jugaad-data — always available, no auth)
    nse_enabled = first_load or "nse_live" in user_active_sources
    nse_connected = False
    nse_error = None
    if nse_enabled:
        try:
            from app.data.nse_data import get_realtime_price
            test = get_realtime_price("NIFTY")
            nse_connected = test is not None
        except Exception as exc:
            nse_error = str(exc)
    nse_last = await redis.get("datasource:nse_live:last_fetch")
    sources.append(DataSourceStatus(
        name="nse_live",
        enabled=nse_enabled,
        connected=nse_connected,
        last_fetch=nse_last,
        error=nse_error,
    ))

    # Kite Connect
    kite_enabled = bool(settings.kite_api_key) and (first_load or "kite" in user_active_sources)
    kite_connected = "kite" in broker_registry
    kite_last = await redis.get("datasource:kite:last_fetch")
    sources.append(DataSourceStatus(
        name="kite",
        enabled=kite_enabled,
        connected=kite_connected,
        last_fetch=kite_last,
    ))

    # Delta Exchange
    delta_enabled = bool(settings.delta_api_key) and (first_load or "delta" in user_active_sources)
    delta_connected = "delta" in broker_registry
    delta_last = await redis.get("datasource:delta:last_fetch")
    sources.append(DataSourceStatus(
        name="delta",
        enabled=delta_enabled,
        connected=delta_connected,
        last_fetch=delta_last,
    ))

    # Dhan
    dhan_enabled = bool(settings.dhan_client_id and settings.dhan_access_token) and (first_load or "dhan" in user_active_sources)
    dhan_connected = "dhan" in broker_registry
    dhan_last = await redis.get("datasource:dhan:last_fetch")
    sources.append(DataSourceStatus(
        name="dhan",
        enabled=dhan_enabled,
        connected=dhan_connected,
        last_fetch=dhan_last,
    ))

    # Return user's selected sources, or all enabled sources on first load
    if first_load:
        active_sources = [s.name for s in sources if s.enabled]
    else:
        active_sources = [s.name for s in sources if s.enabled and s.name in user_active_sources]

    return DataSourcesResponse(sources=sources, active_sources=active_sources)


@router.get("/price/{instrument}", response_model=PriceResponse)
async def get_price(
    instrument: str,
    _: CurrentUser,
    redis: RedisClient,
    source: Literal["nse_live", "kite", "delta", "dhan", "auto"] = Query("auto"),
) -> PriceResponse:
    """
    Get current price for an instrument from the specified data source.
    source=auto routing:
      - Crypto → Delta Exchange
      - NSE instruments → Dhan (primary) → NSE Live (fallback) → broker cache
    """
    from app.data.source_manager import _is_crypto

    now_iso = datetime.now(timezone.utc).isoformat()

    # Delta — crypto instruments (auto-detect or explicit)
    if source in ("delta", "auto") and _is_crypto(instrument):
        if settings.delta_api_key:
            try:
                from app.brokers.delta_adapter import DeltaAdapter
                delta = DeltaAdapter()
                ticker = await delta.get_ticker(instrument)
                if ticker and ticker.get("close", 0) > 0:
                    await redis.setex("datasource:delta:last_fetch", 300, now_iso)
                    return PriceResponse(
                        instrument=instrument,
                        source="delta",
                        open=ticker.get("open"),
                        high=ticker.get("high"),
                        low=ticker.get("low"),
                        close=ticker.get("close"),
                        last_price=ticker.get("close"),
                        timestamp=now_iso,
                    )
            except Exception as exc:
                logger.warning("Delta price fetch failed for %s: %s", instrument, exc)
                if source == "delta":
                    raise HTTPException(status_code=502, detail=f"Delta error: {exc}")

    # Dhan — primary source for NSE (try first when auto or explicit)
    if source in ("dhan", "auto"):
        if settings.dhan_client_id and settings.dhan_access_token:
            try:
                from app.data.dhan_market_data import DhanMarketData
                dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
                ltp_map = await dhan.get_ltp([instrument])
                price = ltp_map.get(instrument)
                if price and price > 0:
                    await redis.setex("datasource:dhan:last_fetch", 300, now_iso)
                    return PriceResponse(
                        instrument=instrument,
                        source="dhan",
                        close=price,
                        last_price=price,
                        timestamp=now_iso,
                    )
            except Exception as exc:
                logger.warning("Dhan price fetch failed for %s: %s", instrument, exc)
                if source == "dhan":
                    raise HTTPException(status_code=502, detail=f"Dhan error: {exc}")

    # NSE Live — fallback (or explicit)
    if source in ("nse_live", "auto"):
        try:
            from app.data.nse_data import get_realtime_price
            data = get_realtime_price(instrument)
            if data:
                await redis.setex("datasource:nse_live:last_fetch", 300, now_iso)
                return PriceResponse(
                    instrument=instrument,
                    source="nse_live",
                    open=data.get("open"),
                    high=data.get("high"),
                    low=data.get("low"),
                    close=data.get("close"),
                    volume=data.get("volume"),
                    last_price=data.get("last_price"),
                    timestamp=data.get("timestamp"),
                )
        except Exception as exc:
            logger.warning("NSE Live price fetch failed for %s: %s", instrument, exc)
            if source == "nse_live":
                raise HTTPException(status_code=502, detail=f"NSE Live error: {exc}")

    # Fall through to cached broker data
    cached = await redis.get(f"price:{instrument}:latest")
    if cached:
        price_data = json.loads(cached)
        return PriceResponse(
            instrument=instrument,
            source=price_data.get("source", "broker_cache"),
            open=price_data.get("open"),
            high=price_data.get("high"),
            low=price_data.get("low"),
            close=price_data.get("close"),
            volume=price_data.get("volume"),
            last_price=price_data.get("close"),
            timestamp=price_data.get("fetched_at"),
        )

    raise HTTPException(
        status_code=404,
        detail=f"No price data available for {instrument}. "
        f"Check data source configuration and connectivity. "
        f"Logs: /api/data/logs?instrument={instrument}",
    )


@router.get("/history/{instrument}", response_model=HistoricalDataResponse)
async def get_history(
    instrument: str,
    _: CurrentUser,
    source: Literal["nse_live", "dhan"] = Query("dhan"),
    period: str = Query("1mo", description="1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, max"),
    interval: str = Query("1d", description="1m, 5m, 15m, 30m, 1h, 1d, 1wk, 1mo"),
) -> HistoricalDataResponse:
    """
    Fetch historical OHLCV data for an instrument.
    Primary source: Dhan. Fallback: NSE via jugaad-data.
    """
    if source == "dhan":
        if not (settings.dhan_client_id and settings.dhan_access_token):
            # Dhan not configured — fall through to NSE Live
            logger.warning("Dhan not configured, falling back to NSE Live for %s history", instrument)
        else:
            try:
                from datetime import timedelta
                from app.data.dhan_market_data import DhanMarketData
                from datetime import date as date_type
                dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
                period_days = {"1d": 1, "5d": 5, "1mo": 30, "3mo": 90, "6mo": 180, "1y": 365}
                to_d = date_type.today()
                from_d = to_d - timedelta(days=period_days.get(period, 30))
                bars = await dhan.get_historical_daily(instrument, from_d, to_d)
                return HistoricalDataResponse(
                    instrument=instrument, source="dhan", bars=bars, count=len(bars),
                )
            except Exception as exc:
                logger.warning("Dhan historical data failed for %s: %s, falling back to NSE Live", instrument, exc)

    # NSE Live fallback (or explicit nse_live source)
    try:
        from app.data.nse_data import get_historical_data
        bars = get_historical_data(instrument, period=period)
        return HistoricalDataResponse(
            instrument=instrument,
            source="nse_live",
            bars=bars,
            count=len(bars),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Historical data error: {exc}. "
            f"Logs: /api/data/logs?instrument={instrument}",
        )


@router.get("/price/{instrument}/compare", response_model=MultiSourcePriceResponse)
async def compare_prices(
    instrument: str,
    _: CurrentUser,
    redis: RedisClient,
) -> MultiSourcePriceResponse:
    """
    Fetch price from all available sources and return side-by-side for comparison.
    Useful for data consistency verification.
    """
    prices: dict[str, PriceResponse | None] = {}

    # Dhan (primary)
    if settings.dhan_client_id and settings.dhan_access_token:
        try:
            from app.data.dhan_market_data import DhanMarketData
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            ltp_map = await dhan.get_ltp([instrument])
            price = ltp_map.get(instrument)
            if price and price > 0:
                prices["dhan"] = PriceResponse(
                    instrument=instrument, source="dhan",
                    close=price, last_price=price,
                    timestamp=datetime.now(timezone.utc).isoformat(),
                )
            else:
                prices["dhan"] = None
        except Exception:
            prices["dhan"] = None

    # NSE Live
    try:
        from app.data.nse_data import get_realtime_price
        data = get_realtime_price(instrument)
        if data:
            prices["nse_live"] = PriceResponse(
                instrument=instrument, source="nse_live",
                open=data.get("open"), high=data.get("high"),
                low=data.get("low"), close=data.get("close"),
                volume=data.get("volume"), last_price=data.get("last_price"),
                timestamp=data.get("timestamp"),
            )
        else:
            prices["nse_live"] = None
    except Exception:
        prices["nse_live"] = None

    # Broker cache
    cached = await redis.get(f"price:{instrument}:latest")
    if cached:
        price_data = json.loads(cached)
        prices["broker_cache"] = PriceResponse(
            instrument=instrument, source="broker_cache",
            open=price_data.get("open"), high=price_data.get("high"),
            low=price_data.get("low"), close=price_data.get("close"),
            volume=price_data.get("volume"), last_price=price_data.get("close"),
            timestamp=price_data.get("fetched_at"),
        )

    return MultiSourcePriceResponse(instrument=instrument, prices=prices)


@router.get("/instruments")
async def list_instruments(_: CurrentUser) -> dict:
    """List all supported instruments across all data sources."""
    from app.data.nse_data import SUPPORTED_INSTRUMENTS
    instruments = {
        "nse_live": SUPPORTED_INSTRUMENTS,
        "kite": ["NIFTY", "BANKNIFTY", "SENSEX"],
        "delta": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        "dhan": SUPPORTED_INSTRUMENTS,
    }
    return {"instruments": instruments}


# ── Options chain helpers ─────────────────────────────────────────────────────

def _enrich_chain(chain: list[dict], spot: float, lot_size: int) -> list[dict]:
    """Add moneyness, breakeven_pct, pop, oi_lots, intrinsic/time value to each item."""
    for item in chain:
        strike = item.get("strike_price", 0)
        opt_type = item.get("option_type", "")
        ltp = item.get("ltp", 0)
        oi = item.get("oi", 0)

        # Moneyness
        if spot > 0 and strike > 0:
            diff = spot - strike
            threshold = spot * 0.001  # 0.1% tolerance for ATM
            if abs(diff) <= threshold:
                item["moneyness"] = "ATM"
            elif opt_type == "CE":
                item["moneyness"] = "ITM" if diff > 0 else "OTM"
            else:  # PE
                item["moneyness"] = "ITM" if diff < 0 else "OTM"
        else:
            item["moneyness"] = ""

        # Breakeven % = (premium / strike) × 100
        item["breakeven_pct"] = round((ltp / strike) * 100, 4) if strike > 0 and ltp > 0 else 0

        # OI in lots
        item["oi_lots"] = oi // lot_size if lot_size > 0 else oi

        # POP (probability of profit) via delta approximation
        greeks = item.get("greeks", {})
        delta = greeks.get("delta", 0)
        if delta != 0:
            item["pop"] = round(abs(delta) * 100, 1)
        else:
            item["pop"] = 0

        # Ensure intrinsic_value and time_value are present
        if "greeks" in item:
            if "intrinsic_value" not in item["greeks"]:
                if opt_type == "CE":
                    item["greeks"]["intrinsic_value"] = max(0, spot - strike)
                else:
                    item["greeks"]["intrinsic_value"] = max(0, strike - spot)
            if "time_value" not in item["greeks"]:
                iv = item["greeks"].get("intrinsic_value", 0)
                item["greeks"]["time_value"] = max(0, ltp - iv) if ltp > 0 else 0
        else:
            intrinsic = max(0, spot - strike) if opt_type == "CE" else max(0, strike - spot)
            item["greeks"] = {
                "delta": 0, "gamma": 0, "theta": 0, "vega": 0,
                "rho": 0, "iv": item.get("iv", 0),
                "intrinsic_value": intrinsic,
                "time_value": max(0, ltp - intrinsic) if ltp > 0 else 0,
            }

    return chain


def _compute_totals(chain: list[dict]) -> tuple[int, int]:
    """Compute total call OI and total put OI from chain."""
    total_call_oi = sum(item.get("oi", 0) for item in chain if item.get("option_type") == "CE")
    total_put_oi = sum(item.get("oi", 0) for item in chain if item.get("option_type") == "PE")
    return total_call_oi, total_put_oi


@router.get("/options-chain/{underlying}/expiries")
async def get_options_chain_expiries(
    underlying: str,
    _: CurrentUser,
    redis: RedisClient,
) -> dict:
    """Get available expiry dates for an underlying instrument."""
    # Try Dhan first (primary)
    if settings.dhan_client_id and settings.dhan_access_token:
        try:
            from app.data.dhan_market_data import DhanMarketData
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            expiries = await dhan.get_expiry_list(underlying)
            if expiries:
                return {"underlying": underlying, "expiry_dates": expiries}
        except Exception as exc:
            logger.warning("Dhan expiry fetch failed for %s: %s", underlying, exc)

    # Fallback: NSE Live (jugaad-data)
    try:
        from app.data.nse_data import get_option_chain as nse_get_option_chain
        oc = nse_get_option_chain(underlying)
        if oc and oc.get("expiry_dates"):
            return {"underlying": underlying, "expiry_dates": oc["expiry_dates"]}
    except Exception as exc:
        logger.warning("NSE expiry fetch failed for %s: %s", underlying, exc)

    return {"underlying": underlying, "expiry_dates": []}


@router.get("/options-chain/{underlying}")
async def get_options_chain(
    underlying: str,
    _: CurrentUser,
    redis: RedisClient,
    expiry: str | None = Query(None, description="Expiry date filter (e.g. '25-May-2026')"),
) -> dict:
    """
    Get the options chain for an underlying instrument.
    Crypto: Delta Exchange (sole source)
    NSE: Redis broker cache → Dhan (primary) → NSE Live (jugaad-data fallback) → 404
    """
    from app.data.instrument_registry import get_lot_size
    from app.data.source_manager import _is_crypto
    from app.engines.max_pain import calculate_max_pain, pcr_signal

    lot_size = get_lot_size(underlying)

    # ── Crypto underlyings → Delta Exchange ──
    if _is_crypto(underlying):
        # Strip suffix to get base symbol (e.g. BTCUSDT → BTC)
        base = underlying.upper().replace("USDT", "").replace("USDC", "").replace("-PERP", "")
        if settings.delta_api_key:
            try:
                from app.brokers.delta_adapter import DeltaAdapter
                delta = DeltaAdapter()
                chain = await delta.get_option_chain(base)
                if chain:
                    chain = _enrich_chain(chain, 0, lot_size)
                    total_call_oi, total_put_oi = _compute_totals(chain)
                    pcr_val = round(total_put_oi / total_call_oi, 4) if total_call_oi > 0 else 0
                    return {
                        "underlying": underlying,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "chain": chain,
                        "max_pain_strike": 0,
                        "source": "delta",
                        "lot_size": lot_size,
                        "pcr": pcr_val,
                        "pcr_signal": pcr_signal(total_put_oi, total_call_oi),
                        "total_call_oi": total_call_oi,
                        "total_put_oi": total_put_oi,
                        "expiry_dates": [],
                        "selected_expiry": None,
                    }
            except Exception as exc:
                logger.warning("Delta option chain fetch failed for %s: %s", underlying, exc)
        raise HTTPException(
            status_code=404,
            detail=f"No crypto options chain for {underlying}. Configure DELTA_API_KEY.",
        )

    # Try cached chain first (populated by data_worker or previous Dhan fetch)
    cache_key = f"options_chain:{underlying.upper()}"
    cached = await redis.get(cache_key)
    if cached:
        data = json.loads(cached)
        chain = data.get("chain", [])
        # Handle both data_worker format (strike/call_oi/put_oi) and
        # Dhan format (strike_price/option_type/oi)
        if chain and "strike_price" in chain[0]:
            strike_oi_c: dict[float, dict] = {}
            for item in chain:
                s = item["strike_price"]
                if s not in strike_oi_c:
                    strike_oi_c[s] = {"strike": s, "call_oi": 0, "put_oi": 0}
                if item.get("option_type") == "CE":
                    strike_oi_c[s]["call_oi"] = item.get("oi", 0)
                else:
                    strike_oi_c[s]["put_oi"] = item.get("oi", 0)
            max_pain = calculate_max_pain(list(strike_oi_c.values())) if strike_oi_c else 0
        else:
            max_pain = calculate_max_pain(chain) if chain else 0
        chain = _enrich_chain(chain, data.get("spot", 0), lot_size)
        total_call_oi, total_put_oi = _compute_totals(chain)
        pcr_val = round(total_put_oi / total_call_oi, 4) if total_call_oi > 0 else 0
        return {
            "underlying": underlying,
            "timestamp": data.get("timestamp"),
            "chain": chain,
            "max_pain_strike": max_pain,
            "source": "broker_cache",
            "lot_size": lot_size,
            "pcr": pcr_val,
            "pcr_signal": pcr_signal(total_put_oi, total_call_oi),
            "total_call_oi": total_call_oi,
            "total_put_oi": total_put_oi,
            "expiry_dates": data.get("expiry_dates", []),
            "selected_expiry": data.get("selected_expiry"),
        }

    # Fallback 1: Dhan option chain (primary data source)
    if settings.dhan_client_id and settings.dhan_access_token:
        try:
            from app.data.dhan_market_data import DhanMarketData
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            expiries = await dhan.get_expiry_list(underlying)
            if expiries:
                selected_exp = expiry if expiry and expiry in expiries else expiries[0]
                oc = await dhan.get_option_chain(underlying, selected_exp)
                if oc and oc.get("chain"):
                    chain = oc["chain"]
                    spot = oc.get("spot", 0)

                    # Build max_pain input
                    strike_oi: dict[float, dict] = {}
                    for item in chain:
                        s = item["strike_price"]
                        if s not in strike_oi:
                            strike_oi[s] = {"strike": s, "call_oi": 0, "put_oi": 0}
                        if item["option_type"] == "CE":
                            strike_oi[s]["call_oi"] = item.get("oi", 0)
                        else:
                            strike_oi[s]["put_oi"] = item.get("oi", 0)
                    max_pain = calculate_max_pain(list(strike_oi.values())) if strike_oi else 0

                    # Compute Greeks if not already present
                    try:
                        from app.engines.greeks_engine import compute_greeks, GreeksInput
                        for item in chain:
                            if item.get("delta") and item.get("delta") != 0:
                                item["greeks"] = {
                                    "delta": item["delta"],
                                    "gamma": item.get("gamma", 0),
                                    "theta": item.get("theta", 0),
                                    "vega": item.get("vega", 0),
                                    "iv": item.get("iv", 0),
                                }
                                continue
                            if item.get("iv", 0) > 0 and spot > 0:
                                inp = GreeksInput(
                                    option_type=item["option_type"],
                                    spot=spot,
                                    strike=item["strike_price"],
                                    expiry_days=item.get("days_to_expiry", 7),
                                    iv=item["iv"] / 100 if item["iv"] > 1 else item["iv"],
                                )
                                g = compute_greeks(inp)
                                item["greeks"] = {
                                    "delta": g.delta, "gamma": g.gamma,
                                    "theta": g.theta, "vega": g.vega, "iv": g.iv,
                                    "rho": g.rho,
                                    "intrinsic_value": g.intrinsic_value,
                                    "time_value": g.time_value,
                                }
                    except Exception:
                        pass  # Greeks computation is optional

                    chain = _enrich_chain(chain, spot, lot_size)
                    total_call_oi, total_put_oi = _compute_totals(chain)
                    pcr_val = round(total_put_oi / total_call_oi, 4) if total_call_oi > 0 else 0
                    result = {
                        "underlying": underlying,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "chain": chain,
                        "max_pain_strike": max_pain,
                        "source": "dhan",
                        "lot_size": lot_size,
                        "pcr": pcr_val,
                        "pcr_signal": pcr_signal(total_put_oi, total_call_oi),
                        "total_call_oi": total_call_oi,
                        "total_put_oi": total_put_oi,
                        "expiry_dates": expiries,
                        "selected_expiry": selected_exp,
                    }
                    # Cache in Redis so subsequent calls (e.g. with expiry param)
                    # don't hit Dhan again and risk rate-limiting
                    try:
                        await redis.set(
                            cache_key,
                            json.dumps({
                                "chain": chain, "spot": spot,
                                "timestamp": result["timestamp"],
                                "expiry_dates": expiries,
                                "selected_expiry": selected_exp,
                            }),
                            ex=120,  # 2-minute TTL
                        )
                    except Exception:
                        pass  # caching is best-effort
                    return result
        except Exception as exc:
            logger.warning("Dhan option chain fetch failed for %s: %s", underlying, exc)

    # Fallback 2: NSE Live via jugaad-data (gap filler)
    try:
        from app.data.nse_data import get_option_chain as nse_get_option_chain
        oc = nse_get_option_chain(underlying, expiry=expiry)
        if oc and oc.get("chain"):
            chain = oc["chain"]
            spot = oc.get("spot", 0)
            # Build max_pain input
            strike_oi2: dict[float, dict] = {}
            for item in chain:
                s = item["strike_price"]
                if s not in strike_oi2:
                    strike_oi2[s] = {"strike": s, "call_oi": 0, "put_oi": 0}
                if item["option_type"] == "CE":
                    strike_oi2[s]["call_oi"] = item.get("oi", 0)
                else:
                    strike_oi2[s]["put_oi"] = item.get("oi", 0)
            max_pain = calculate_max_pain(list(strike_oi2.values())) if strike_oi2 else 0

            # Compute Greeks for each strike
            try:
                from app.engines.greeks_engine import compute_greeks, GreeksInput
                for item in chain:
                    if item.get("delta") and item.get("delta") != 0:
                        item["greeks"] = {
                            "delta": item["delta"],
                            "gamma": item.get("gamma", 0),
                            "theta": item.get("theta", 0),
                            "vega": item.get("vega", 0),
                            "iv": item.get("iv", 0),
                        }
                        continue
                    if item.get("iv", 0) > 0 and spot > 0:
                        inp = GreeksInput(
                            option_type=item["option_type"],
                            spot=spot,
                            strike=item["strike_price"],
                            expiry_days=7,
                            iv=item["iv"] / 100 if item["iv"] > 1 else item["iv"],
                        )
                        g = compute_greeks(inp)
                        item["greeks"] = {
                            "delta": g.delta, "gamma": g.gamma,
                            "theta": g.theta, "vega": g.vega, "iv": g.iv,
                            "rho": g.rho,
                            "intrinsic_value": g.intrinsic_value,
                            "time_value": g.time_value,
                        }
            except Exception:
                pass  # Greeks computation is optional

            chain = _enrich_chain(chain, spot, lot_size)
            total_call_oi, total_put_oi = _compute_totals(chain)
            pcr_val = round(total_put_oi / total_call_oi, 4) if total_call_oi > 0 else 0

            return {
                "underlying": underlying,
                "timestamp": oc.get("timestamp"),
                "chain": chain,
                "max_pain_strike": max_pain,
                "source": "nse_live",
                "lot_size": lot_size,
                "pcr": pcr_val,
                "pcr_signal": pcr_signal(total_put_oi, total_call_oi),
                "total_call_oi": total_call_oi,
                "total_put_oi": total_put_oi,
                "expiry_dates": oc.get("expiry_dates", []),
                "selected_expiry": oc.get("selected_expiry"),
            }
    except Exception as exc:
        logger.warning("NSE option chain fetch failed for %s: %s", underlying, exc)

    raise HTTPException(
        status_code=404,
        detail=f"No options chain data available for {underlying}. "
        f"Configure Dhan API (primary) or ensure NSE Live is accessible.",
    )


# ── Market Ticker ─────────────────────────────────────────────────────────────

TICKER_INSTRUMENTS_NSE = ["NIFTY", "BANKNIFTY", "SENSEX", "RELIANCE"]
TICKER_INSTRUMENTS_CRYPTO = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]


@router.get("/market-ticker")
async def get_market_ticker(
    _: CurrentUser,
    redis: RedisClient,
) -> dict:
    """
    Returns live market data for major indices/instruments with timestamps.
    Used for the scrolling ticker bar in the frontend.
    """
    cache_key = "market_ticker:latest"
    cached = await redis.get(cache_key)
    if cached:
        data = json.loads(cached)
        # Serve from cache if less than 60s old
        cached_at = datetime.fromisoformat(data["fetched_at"])
        age_seconds = (datetime.now(timezone.utc) - cached_at).total_seconds()
        if age_seconds < 60:
            return data

    # Fetch fresh prices — NSE instruments (Dhan primary, NSE Live fallback)
    tickers: list[dict[str, Any]] = []

    # Try Dhan first for NSE ticker instruments
    dhan_fetched: set[str] = set()
    if settings.dhan_client_id and settings.dhan_access_token:
        try:
            from app.data.dhan_market_data import DhanMarketData
            dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
            ltp_map = await dhan.get_ltp(TICKER_INSTRUMENTS_NSE)
            for inst in TICKER_INSTRUMENTS_NSE:
                price = ltp_map.get(inst)
                if price and price > 0:
                    # Get OHLC from cache for change calculation
                    cached_price = await redis.get(f"price:{inst}:latest")
                    prev = price  # default if no cache
                    if cached_price:
                        try:
                            cp = json.loads(cached_price)
                            prev = cp.get("open", price)
                        except json.JSONDecodeError:
                            pass
                    change = round(price - prev, 2)
                    change_pct = round((change / prev) * 100, 2) if prev else 0
                    tickers.append({
                        "instrument": inst,
                        "price": price,
                        "prev_close": prev,
                        "change": change,
                        "change_pct": change_pct,
                        "source": "dhan",
                    })
                    dhan_fetched.add(inst)
        except Exception as exc:
            logger.debug("Dhan ticker batch fetch failed: %s", exc)

    # NSE Live fallback for instruments Dhan couldn't serve
    from app.data.nse_data import get_realtime_price as nse_get_price
    for inst in TICKER_INSTRUMENTS_NSE:
        if inst in dhan_fetched:
            continue
        try:
            price_data = nse_get_price(inst)
            if price_data and price_data.get("close"):
                current = price_data["close"]
                prev = price_data.get("prev_close", price_data.get("open", current))
                change = round(current - prev, 2)
                change_pct = round((change / prev) * 100, 2) if prev else 0
                tickers.append({
                    "instrument": inst,
                    "price": current,
                    "prev_close": prev,
                    "high": price_data.get("high"),
                    "low": price_data.get("low"),
                    "change": change,
                    "change_pct": change_pct,
                    "source": "nse_live",
                })
        except Exception as exc:
            logger.debug("NSE Live ticker fetch failed for %s: %s", inst, exc)

    # Fetch crypto prices from Delta Exchange
    try:
        from app.brokers.delta_adapter import DeltaAdapter
        delta = DeltaAdapter()
        for crypto in TICKER_INSTRUMENTS_CRYPTO:
            try:
                ticker_data = await delta.get_ticker(crypto)
                if ticker_data and ticker_data.get("close"):
                    current = ticker_data["close"]
                    prev = ticker_data.get("open", current)
                    change = round(current - prev, 2)
                    change_pct = round((change / prev) * 100, 2) if prev else 0
                    tickers.append({
                        "instrument": crypto,
                        "price": current,
                        "prev_close": prev,
                        "high": ticker_data.get("high"),
                        "low": ticker_data.get("low"),
                        "change": change,
                        "change_pct": change_pct,
                        "source": "delta",
                    })
            except Exception as exc:
                logger.debug("Crypto ticker fetch failed for %s: %s", crypto, exc)
    except Exception as exc:
        logger.debug("Delta adapter init failed for crypto tickers: %s", exc)

    now = datetime.now(timezone.utc)

    # Fetch India VIX and market breadth
    india_vix: float | None = None
    breadth: dict[str, Any] | None = None
    try:
        from app.data.nse_data import get_india_vix, get_market_breadth
        india_vix = get_india_vix()
        breadth = get_market_breadth()
    except Exception as exc:
        logger.debug("VIX/breadth fetch failed: %s", exc)

    # Persist VIX for strategy worker consumption
    if india_vix is not None:
        await redis.set("nse:india_vix", str(india_vix), ex=60)

    result = {
        "tickers": tickers,
        "india_vix": india_vix,
        "market_breadth": breadth,
        "fetched_at": now.isoformat(),
        "market_date": now.strftime("%a, %d %b %Y"),
        "market_time": now.strftime("%H:%M:%S UTC"),
    }

    # Cache for 60s
    await redis.set(cache_key, json.dumps(result), ex=60)
    return result


@router.get("/source-health")
async def get_source_health(_: CurrentUser) -> dict:
    """
    Returns health status of all configured data sources.
    Used by the DataSourceHealthBar component.
    """
    from app.data.source_manager import get_source_manager
    manager = get_source_manager()
    return {
        "sources": manager.get_health_status(),
        "active": manager.get_active_sources(),
        "market_status": _get_market_status(),
    }


@router.get("/logs")
async def get_data_logs(
    _: CurrentUser,
    redis: RedisClient,
    instrument: str | None = Query(None),
    source: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    """
    Get recent data ingestion logs from Redis.
    Provides error context when data fetching fails.
    """
    log_key_pattern = "datalog:*"
    if instrument:
        log_key_pattern = f"datalog:*:{instrument}:*"

    # Scan for recent log entries
    logs: list[dict] = []
    cursor = 0
    while len(logs) < limit:
        cursor, keys = await redis.scan(cursor, match=log_key_pattern, count=100)
        for key in keys:
            raw = await redis.get(key)
            if raw:
                try:
                    entry = json.loads(raw)
                    if source and entry.get("source") != source:
                        continue
                    logs.append(entry)
                except json.JSONDecodeError:
                    continue
        if cursor == 0:
            break

    logs.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    return {"logs": logs[:limit], "count": len(logs[:limit])}


# ── Crypto Dashboard ──────────────────────────────────────────────────────────

CRYPTO_PERPETUALS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "PAXGUSDT"]


@router.get("/crypto/dashboard")
async def get_crypto_dashboard(
    _: CurrentUser,
    redis: RedisClient,
) -> dict:
    """
    Returns crypto market overview: prices, 24h changes, funding rates,
    and open positions from Delta Exchange.
    """
    cache_key = "crypto_dashboard:latest"
    cached = await redis.get(cache_key)
    if cached:
        data = json.loads(cached)
        cached_at = datetime.fromisoformat(data["fetched_at"])
        age_seconds = (datetime.now(timezone.utc) - cached_at).total_seconds()
        if age_seconds < 30:
            return data

    from app.brokers.delta_adapter import DeltaAdapter
    delta = DeltaAdapter()

    instruments: list[dict[str, Any]] = []
    for symbol in CRYPTO_PERPETUALS:
        try:
            ticker = await delta.get_ticker(symbol)
            if ticker and ticker.get("close"):
                current = ticker["close"]
                open_price = ticker.get("open", current)
                change = round(current - open_price, 2)
                change_pct = round((change / open_price) * 100, 2) if open_price else 0
                instruments.append({
                    "symbol": symbol,
                    "price": current,
                    "open": open_price,
                    "high": ticker.get("high"),
                    "low": ticker.get("low"),
                    "volume": ticker.get("volume"),
                    "mark_price": ticker.get("mark_price"),
                    "change": change,
                    "change_pct": change_pct,
                    "funding_rate": ticker.get("funding_rate"),
                })
        except Exception as exc:
            logger.debug("Crypto dashboard fetch failed for %s: %s", symbol, exc)

    # Fetch open positions
    positions: list[dict[str, Any]] = []
    try:
        raw_positions = await delta.get_positions()
        for pos in raw_positions:
            size = int(pos.get("size", 0))
            if size == 0:
                continue
            positions.append({
                "symbol": pos.get("product_symbol", ""),
                "size": size,
                "side": "long" if size > 0 else "short",
                "entry_price": float(pos.get("entry_price", 0)),
                "mark_price": float(pos.get("mark_price", 0)),
                "unrealized_pnl": float(pos.get("unrealized_pnl", 0)),
                "margin": float(pos.get("margin", 0)),
            })
    except Exception as exc:
        logger.debug("Crypto positions fetch failed: %s", exc)

    # Account balance
    balance: dict[str, Any] = {}
    try:
        balance = await delta.get_account_balance()
    except Exception as exc:
        logger.debug("Crypto balance fetch failed: %s", exc)

    now = datetime.now(timezone.utc)
    result = {
        "instruments": instruments,
        "positions": positions,
        "balance": balance,
        "fetched_at": now.isoformat(),
    }

    await redis.set(cache_key, json.dumps(result), ex=30)
    return result
