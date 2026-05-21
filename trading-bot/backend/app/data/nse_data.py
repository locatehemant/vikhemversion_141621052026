"""
NSE market data adapter using jugaad-data.

FALLBACK data source for Indian equities and indices.
Dhan is the primary source — this adapter is used only when:
  - Dhan is not configured or unavailable
  - India VIX is needed (no Dhan equivalent)
  - Market breadth (advance/decline) is needed (no Dhan equivalent)

No API key required — fetches directly from NSE website.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

try:
    from jugaad_data.nse import NSELive, stock_df, index_df
except ImportError:
    NSELive = None  # type: ignore[assignment,misc]
    stock_df = None  # type: ignore[assignment]
    index_df = None  # type: ignore[assignment]

try:
    from jugaad_data.nse import derivatives_df
except ImportError:
    derivatives_df = None  # type: ignore[assignment]


# ── Symbol mapping ────────────────────────────────────────────────────────────
# Maps internal instrument names to NSE names for different API calls
_INDEX_MAP: dict[str, str] = {
    "NIFTY": "NIFTY 50",
    "BANKNIFTY": "NIFTY BANK",
    "NIFTYIT": "NIFTY IT",
    "FINNIFTY": "NIFTY FIN SERVICE",
    "SENSEX": "SENSEX",
}

# Maps internal names → NSE option chain symbol names
# "index" entries use NSELive.index_option_chain()
# "equity" entries use NSELive.equities_option_chain()
_OPTION_CHAIN_MAP: dict[str, tuple[str, str]] = {
    # Indices
    "NIFTY": ("NIFTY", "index"),
    "BANKNIFTY": ("BANKNIFTY", "index"),
    "FINNIFTY": ("FINNIFTY", "index"),
    "MIDCPNIFTY": ("MIDCPNIFTY", "index"),
    "NIFTYNXT50": ("NIFTY NEXT 50", "index"),
    # F&O Equities
    "RELIANCE": ("RELIANCE", "equity"),
    "TCS": ("TCS", "equity"),
    "HDFCBANK": ("HDFCBANK", "equity"),
    "INFY": ("INFY", "equity"),
    "ICICIBANK": ("ICICIBANK", "equity"),
    "HINDUNILVR": ("HINDUNILVR", "equity"),
    "ITC": ("ITC", "equity"),
    "SBIN": ("SBIN", "equity"),
    "BHARTIARTL": ("BHARTIARTL", "equity"),
    "KOTAKBANK": ("KOTAKBANK", "equity"),
    "LT": ("LT", "equity"),
    "AXISBANK": ("AXISBANK", "equity"),
    "TATAMOTORS": ("TATAMOTORS", "equity"),
    "MARUTI": ("MARUTI", "equity"),
    "SUNPHARMA": ("SUNPHARMA", "equity"),
    "TITAN": ("TITAN", "equity"),
    "BAJFINANCE": ("BAJFINANCE", "equity"),
    "WIPRO": ("WIPRO", "equity"),
    "HCLTECH": ("HCLTECH", "equity"),
    "ASIANPAINT": ("ASIANPAINT", "equity"),
    "ADANIENT": ("ADANIENT", "equity"),
    "ADANIPORTS": ("ADANIPORTS", "equity"),
    "POWERGRID": ("POWERGRID", "equity"),
    "NTPC": ("NTPC", "equity"),
    "TATASTEEL": ("TATASTEEL", "equity"),
    "ONGC": ("ONGC", "equity"),
    "COALINDIA": ("COALINDIA", "equity"),
    "BAJAJFINSV": ("BAJAJFINSV", "equity"),
    "JSWSTEEL": ("JSWSTEEL", "equity"),
    "TECHM": ("TECHM", "equity"),
    "HDFCLIFE": ("HDFCLIFE", "equity"),
    "ULTRACEMCO": ("ULTRACEMCO", "equity"),
    "NESTLEIND": ("NESTLEIND", "equity"),
    "DIVISLAB": ("DIVISLAB", "equity"),
    "DRREDDY": ("DRREDDY", "equity"),
    "CIPLA": ("CIPLA", "equity"),
    "EICHERMOT": ("EICHERMOT", "equity"),
    "APOLLOHOSP": ("APOLLOHOSP", "equity"),
    "SBILIFE": ("SBILIFE", "equity"),
    "GRASIM": ("GRASIM", "equity"),
    "INDUSINDBK": ("INDUSINDBK", "equity"),
    "M&M": ("M%26M", "equity"),
    "TATACONSUM": ("TATACONSUM", "equity"),
}

# In-memory cache with TTL
_cache: dict[str, tuple[float, Any]] = {}
_LIVE_TTL = 5       # 5 seconds for live data
_HIST_TTL = 86400   # 24 hours for historical data

# Rate limiting — 1 request per second to avoid NSE blocks
_last_request_time: float = 0.0
_MIN_INTERVAL = 1.0

# Cached NSELive instance — avoids creating a new session per call
# (new sessions hit NSE's main page each time → rate-limited / broken after fork)
_nse_live_instance: Any = None
_nse_live_created: float = 0.0
_NSE_SESSION_TTL = 300  # Re-create session every 5 minutes


def _get_nse_live():
    """Get or create a cached NSELive instance."""
    global _nse_live_instance, _nse_live_created
    now = time.monotonic()
    if _nse_live_instance is None or (now - _nse_live_created) > _NSE_SESSION_TTL:
        _nse_live_instance = NSELive()
        _nse_live_created = now
    return _nse_live_instance


def _rate_limit() -> None:
    """Enforce minimum interval between NSE requests."""
    global _last_request_time
    elapsed = time.monotonic() - _last_request_time
    if elapsed < _MIN_INTERVAL:
        time.sleep(_MIN_INTERVAL - elapsed)
    _last_request_time = time.monotonic()


def _cache_get(key: str) -> Any | None:
    entry = _cache.get(key)
    if entry is None:
        return None
    expiry, data = entry
    if time.time() > expiry:
        del _cache[key]
        return None
    return data


def _cache_set(key: str, data: Any, ttl: int = _LIVE_TTL) -> None:
    _cache[key] = (time.time() + ttl, data)


def _resolve_index(instrument: str) -> str | None:
    """Return NSE index name if instrument is an index, else None."""
    return _INDEX_MAP.get(instrument.upper())


def get_realtime_price(instrument: str) -> dict[str, Any] | None:
    """
    Fetch real-time price for an instrument from NSE.

    For indices: uses NSELive.live_index()
    For stocks: uses NSELive.stock_quote()
    """
    if NSELive is None:
        logger.error("jugaad-data not installed")
        return None

    cache_key = f"nse:rt:{instrument}"
    cached = _cache_get(cache_key)
    if cached is not None:
        cached["from_cache"] = True
        return cached

    try:
        _rate_limit()
        n = _get_nse_live()
        upper = instrument.upper()
        index_name = _resolve_index(upper)

        if index_name:
            data = n.live_index(index_name)
            if not data or "data" not in data:
                return None
            # Find the main index row
            for row in data["data"]:
                if row.get("symbol") == index_name or row.get("identifier") == index_name:
                    result = {
                        "instrument": instrument,
                        "open": float(row.get("open", 0)),
                        "high": float(row.get("dayHigh", 0)),
                        "low": float(row.get("dayLow", 0)),
                        "close": float(row.get("lastPrice", 0)),
                        "prev_close": float(row.get("previousClose", 0)),
                        "volume": int(row.get("totalTradedVolume", 0)),
                        "last_price": float(row.get("lastPrice", 0)),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "source": "nse_live",
                    }
                    _cache_set(cache_key, result)
                    return result
            return None
        else:
            data = n.stock_quote(upper)
            if not data or "priceInfo" not in data:
                return None
            pi = data["priceInfo"]
            result = {
                "instrument": instrument,
                "open": float(pi.get("open", 0)),
                "high": float(pi.get("intraDayHighLow", {}).get("max", 0)),
                "low": float(pi.get("intraDayHighLow", {}).get("min", 0)),
                "close": float(pi.get("lastPrice", 0)),
                "prev_close": float(pi.get("previousClose", 0)),
                "volume": int(data.get("securityWiseDP", {}).get("quantityTraded", 0)),
                "last_price": float(pi.get("lastPrice", 0)),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "source": "nse_live",
            }
            _cache_set(cache_key, result)
            return result

    except Exception as exc:
        logger.error("NSE realtime price fetch failed for %s: %s", instrument, exc)
        return None


def get_historical_data(
    instrument: str,
    from_date: date | None = None,
    to_date: date | None = None,
    period: str = "1mo",
) -> list[dict[str, Any]]:
    """
    Fetch historical OHLCV data from NSE via jugaad-data.

    For indices: uses index_df()
    For stocks: uses stock_df()
    """
    if stock_df is None or index_df is None:
        logger.error("jugaad-data not installed")
        return []

    # Resolve date range from period if not explicitly given
    if to_date is None:
        to_date = date.today()
    if from_date is None:
        period_days = {
            "1d": 1, "5d": 5, "1mo": 30, "3mo": 90,
            "6mo": 180, "1y": 365, "2y": 730, "5y": 1825,
        }
        from_date = to_date - timedelta(days=period_days.get(period, 30))

    cache_key = f"nse:hist:{instrument}:{from_date}:{to_date}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        _rate_limit()
        upper = instrument.upper()
        index_name = _resolve_index(upper)

        import concurrent.futures
        def _fetch_df():
            if index_name:
                return index_df(symbol=index_name, from_date=from_date, to_date=to_date)
            else:
                return stock_df(symbol=upper, from_date=from_date, to_date=to_date)

        # Timeout to prevent hanging on NSE rate-limit/block
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            df = pool.submit(_fetch_df).result(timeout=30)

        if df is None or df.empty:
            logger.warning("NSE returned empty history for %s", instrument)
            return []

        bars = []
        for _, row in df.iterrows():
            bars.append({
                "datetime": row.get("Date", row.name).isoformat()
                if hasattr(row.get("Date", row.name), "isoformat")
                else str(row.get("Date", row.name)),
                "open": float(row.get("Open", 0)),
                "high": float(row.get("High", 0)),
                "low": float(row.get("Low", 0)),
                "close": float(row.get("Close", 0)),
                "volume": int(row.get("Volume", 0)),
                "source": "nse_live",
            })

        _cache_set(cache_key, bars, ttl=_HIST_TTL)
        return bars

    except Exception as exc:
        logger.error("NSE historical fetch failed for %s: %s", instrument, exc)
        return []


def get_option_chain(underlying: str, expiry: str | None = None) -> dict[str, Any] | None:
    """
    Fetch live option chain from NSE for an underlying index.
    Returns raw chain data with OI, IV, LTP, Greeks placeholders.

    Args:
        underlying: instrument symbol (e.g. 'NIFTY')
        expiry: optional expiry date string to filter (e.g. '25-May-2026').
                If None, returns the nearest expiry.
    """
    if NSELive is None:
        logger.error("jugaad-data not installed")
        return None

    cache_key = f"nse:oc:{underlying}:{expiry or 'nearest'}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        _rate_limit()
        entry = _OPTION_CHAIN_MAP.get(underlying.upper())
        if entry:
            nse_symbol, chain_type = entry
        else:
            # Default: try as equity option chain
            nse_symbol = underlying.upper()
            chain_type = "equity"
        n = _get_nse_live()
        if chain_type == "index":
            data = n.index_option_chain(nse_symbol)
        else:
            data = n.equities_option_chain(nse_symbol)

        if not data or "records" not in data:
            return None

        records = data["records"]
        spot = records.get("underlyingValue", 0)
        expiry_dates: list[str] = records.get("expiryDates", [])

        # Filter by expiry — default to nearest (first) expiry
        target_expiry = expiry if expiry else (expiry_dates[0] if expiry_dates else None)

        chain = []

        for rec in records.get("data", []):
            # Filter to the selected expiry
            rec_expiry = rec.get("expiryDate", "")
            if target_expiry and rec_expiry != target_expiry:
                continue

            strike = rec.get("strikePrice", 0)
            # CE side
            ce = rec.get("CE")
            if ce:
                chain.append({
                    "strike_price": strike,
                    "option_type": "CE",
                    "underlying_price": spot,
                    "expiry_date": rec_expiry,
                    "ltp": ce.get("lastPrice", 0),
                    "oi": ce.get("openInterest", 0),
                    "volume": ce.get("totalTradedVolume", 0),
                    "iv": ce.get("impliedVolatility", 0),
                    "change_oi": ce.get("changeinOpenInterest", 0),
                    "bid": ce.get("bidprice", 0),
                    "ask": ce.get("askPrice", 0),
                })
            # PE side
            pe = rec.get("PE")
            if pe:
                chain.append({
                    "strike_price": strike,
                    "option_type": "PE",
                    "underlying_price": spot,
                    "expiry_date": rec_expiry,
                    "ltp": pe.get("lastPrice", 0),
                    "oi": pe.get("openInterest", 0),
                    "volume": pe.get("totalTradedVolume", 0),
                    "iv": pe.get("impliedVolatility", 0),
                    "change_oi": pe.get("changeinOpenInterest", 0),
                    "bid": pe.get("bidprice", 0),
                    "ask": pe.get("askPrice", 0),
                })

        result = {
            "underlying": underlying,
            "spot": spot,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "chain": chain,
            "expiry_dates": expiry_dates,
            "selected_expiry": target_expiry,
        }
        _cache_set(cache_key, result)
        return result

    except Exception as exc:
        logger.error("NSE option chain fetch failed for %s: %s", underlying, exc)
        return None


def get_fno_data(symbol: str) -> dict[str, Any] | None:
    """Fetch F&O quote data for a stock/index."""
    if NSELive is None:
        return None

    try:
        _rate_limit()
        n = NSELive()
        return n.stock_quote_fno(symbol.upper())
    except Exception as exc:
        logger.error("NSE FnO fetch failed for %s: %s", symbol, exc)
        return None


def get_india_vix() -> float | None:
    """Fetch the current India VIX value."""
    if NSELive is None:
        return None

    cache_key = "nse:indiavix"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        _rate_limit()
        n = NSELive()
        data = n.live_index("INDIA VIX")
        if data and "data" in data:
            for row in data["data"]:
                if row.get("index") == "INDIA VIX":
                    vix = float(row.get("last", 0))
                    _cache_set(cache_key, vix, ttl=30)
                    return vix
    except Exception as exc:
        logger.error("India VIX fetch failed: %s", exc)
    return None


def get_market_breadth() -> dict[str, Any] | None:
    """Fetch market breadth (advance/decline) from NIFTY 50."""
    if NSELive is None:
        return None

    try:
        _rate_limit()
        n = NSELive()
        data = n.live_index("NIFTY 50")
        if data and "advance" in data:
            return {
                "advances": data["advance"].get("advances", 0),
                "declines": data["advance"].get("declines", 0),
                "unchanged": data["advance"].get("unchanged", 0),
            }
    except Exception as exc:
        logger.error("Market breadth fetch failed: %s", exc)
    return None


def get_derivatives_history(
    symbol: str,
    from_date: date,
    to_date: date,
    expiry_date: date,
    instrument_type: str = "OPTIDX",
    strike_price: float | None = None,
    option_type: str | None = None,
) -> list[dict[str, Any]]:
    """
    Fetch derivatives historical data from NSE via jugaad-data.
    """
    if derivatives_df is None:
        logger.error("jugaad-data derivatives module not available")
        return []

    try:
        _rate_limit()
        kwargs: dict[str, Any] = {
            "symbol": symbol.upper(),
            "from_date": from_date,
            "to_date": to_date,
            "expiry_date": expiry_date,
            "instrument_type": instrument_type,
        }
        if strike_price is not None:
            kwargs["strike_price"] = strike_price
        if option_type is not None:
            kwargs["option_type"] = option_type

        df = derivatives_df(**kwargs)
        if df is None or df.empty:
            return []

        return df.to_dict("records")

    except Exception as exc:
        logger.error("NSE derivatives history fetch failed for %s: %s", symbol, exc)
        return []


# Supported instruments for the UI
SUPPORTED_INSTRUMENTS = [
    "NIFTY", "BANKNIFTY", "FINNIFTY",
    "RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK",
    "SBIN", "TATAMOTORS", "ITC", "SENSEX",
]
