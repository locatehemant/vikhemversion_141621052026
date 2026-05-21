"""
Historical data router for backtesting.

Provides a unified interface to fetch historical OHLCV data with a fallback chain:
  1. Dhan (primary — if DHAN_CLIENT_ID configured)
  2. jugaad-data (NSE — fallback, no auth required)

Used by the backtest and optimize endpoints in strategies.py.
"""
from __future__ import annotations

import logging
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


def fetch_historical_ohlcv(
    instrument: str,
    period: str = "6mo",
    interval: str = "1d",
) -> pd.DataFrame:
    """
    Fetch historical OHLCV data using the best available source.

    Returns a DataFrame with columns: open, high, low, close, volume
    Raises ValueError if no source can provide data.
    """
    errors: list[str] = []

    # Source 1: Dhan (primary — if configured)
    df = _try_dhan(instrument, period, interval, errors)
    if df is not None and not df.empty:
        logger.info("Historical data for %s fetched from Dhan", instrument)
        return df

    # Source 2: jugaad-data (NSE — fallback, no auth)
    df = _try_jugaad_data(instrument, period, interval, errors)
    if df is not None and not df.empty:
        logger.info("Historical data for %s fetched from jugaad-data (fallback)", instrument)
        return df

    raise ValueError(
        f"No historical data available for '{instrument}' from any source. "
        f"Errors: {'; '.join(errors)}"
    )


def _try_jugaad_data(
    instrument: str, period: str, interval: str, errors: list[str]
) -> pd.DataFrame | None:
    """Attempt to fetch from jugaad-data (NSE adapter)."""
    try:
        from app.data.nse_data import get_historical_data as nse_historical

        data = nse_historical(instrument, period=period)
        if data is not None:
            if isinstance(data, pd.DataFrame) and not data.empty:
                return _normalize_columns(data)
            elif isinstance(data, list) and len(data) > 0:
                df = pd.DataFrame(data)
                return _normalize_columns(df)
    except ImportError:
        errors.append("jugaad-data adapter (nse_data) not available")
    except Exception as exc:
        errors.append(f"jugaad-data: {exc}")
    return None


def _try_dhan(
    instrument: str, period: str, interval: str, errors: list[str]
) -> pd.DataFrame | None:
    """Attempt to fetch from Dhan market data adapter."""
    try:
        from datetime import date, timedelta
        from app.core.config import get_settings
        _settings = get_settings()
        if not (_settings.dhan_client_id and _settings.dhan_access_token):
            return None

        import asyncio
        import concurrent.futures
        from app.data.dhan_market_data import DhanMarketData

        # Convert period string to from_date / to_date
        period_days = {
            "1d": 1, "5d": 5, "1mo": 30, "3mo": 90,
            "6mo": 180, "1y": 365, "2y": 730, "5y": 1825,
        }
        to_date = date.today()
        from_date = to_date - timedelta(days=period_days.get(period, 180))

        dhan = DhanMarketData(_settings.dhan_client_id, _settings.dhan_access_token)

        # Run async method in a separate thread to avoid event loop conflicts
        def _run():
            loop = asyncio.new_event_loop()
            try:
                if interval != "1d":
                    return loop.run_until_complete(dhan.get_intraday(instrument, from_date, to_date))
                else:
                    return loop.run_until_complete(dhan.get_historical_daily(instrument, from_date, to_date))
            finally:
                loop.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            data = pool.submit(_run).result(timeout=30)

        if data is not None:
            if isinstance(data, pd.DataFrame) and not data.empty:
                return _normalize_columns(data)
            elif isinstance(data, list) and len(data) > 0:
                df = pd.DataFrame(data)
                return _normalize_columns(df)
    except ImportError:
        errors.append("Dhan adapter not available")
    except Exception as exc:
        errors.append(f"Dhan: {exc}")
    return None


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize column names to lowercase ohlcv standard."""
    col_map = {
        "Open": "open", "High": "high", "Low": "low",
        "Close": "close", "Volume": "volume",
        "OPEN": "open", "HIGH": "high", "LOW": "low",
        "CLOSE": "close", "VOLUME": "volume",
    }
    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

    required = {"open", "high", "low", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Data source returned DataFrame missing columns: {missing}")

    return df[["open", "high", "low", "close", "volume"]]
