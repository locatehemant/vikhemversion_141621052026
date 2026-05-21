"""
Dhan market data service — LTP, quotes, option chains, historical data.

Feature-gated: only activates when DHAN_CLIENT_ID + DHAN_ACCESS_TOKEN are set.
Uses dhanhq SDK methods: ticker_data, quote_data, option_chain, historical_daily_data, etc.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any

logger = logging.getLogger(__name__)

try:
    from dhanhq import dhanhq as DhanHQ
except ImportError:
    DhanHQ = None  # type: ignore[assignment,misc]

# Dhan exchange segment constants
NSE_EQ = "NSE_EQ"
NSE_FNO = "NSE_FNO"

IDX_I = "IDX_I"

# Index symbols (for instrument_type resolution)
_INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX", "BANKEX"}

# Index security IDs for historical/charts API (IDX_I segment)
# These differ from the FNO security IDs used for LTP/options
_INDEX_HIST_MAP: dict[str, str] = {
    "NIFTY": "13",
    "BANKNIFTY": "25",
    "FINNIFTY": "27",
    "MIDCPNIFTY": "442",
    "SENSEX": "1",
    "BANKEX": "12",
}

# Common security IDs (same as dhan_adapter.py)
# (security_id, exchange_segment)
_SECURITY_MAP: dict[str, tuple[str, str]] = {
    # Indices
    "NIFTY": ("26000", NSE_FNO),
    "BANKNIFTY": ("26009", NSE_FNO),
    "FINNIFTY": ("26037", NSE_FNO),
    "MIDCPNIFTY": ("26074", NSE_FNO),
    "SENSEX": ("1", "BSE_FNO"),
    "BANKEX": ("12", "BSE_FNO"),
    # F&O Equities
    "RELIANCE": ("2885", NSE_EQ),
    "TCS": ("11536", NSE_EQ),
    "INFY": ("1594", NSE_EQ),
    "HDFCBANK": ("1333", NSE_EQ),
    "ICICIBANK": ("4963", NSE_EQ),
    "SBIN": ("3045", NSE_EQ),
    "HINDUNILVR": ("1394", NSE_EQ),
    "ITC": ("1660", NSE_EQ),
    "BHARTIARTL": ("10604", NSE_EQ),
    "KOTAKBANK": ("1922", NSE_EQ),
    "LT": ("11483", NSE_EQ),
    "AXISBANK": ("5900", NSE_EQ),
    "TATAMOTORS": ("3456", NSE_EQ),
    "MARUTI": ("10999", NSE_EQ),
    "SUNPHARMA": ("3351", NSE_EQ),
    "TITAN": ("3506", NSE_EQ),
    "BAJFINANCE": ("317", NSE_EQ),
    "WIPRO": ("3787", NSE_EQ),
    "HCLTECH": ("7229", NSE_EQ),
    "ASIANPAINT": ("236", NSE_EQ),
    "ADANIENT": ("25", NSE_EQ),
    "ADANIPORTS": ("15083", NSE_EQ),
    "POWERGRID": ("14977", NSE_EQ),
    "NTPC": ("11630", NSE_EQ),
    "TATASTEEL": ("3499", NSE_EQ),
    "ONGC": ("2475", NSE_EQ),
    "COALINDIA": ("20374", NSE_EQ),
    "BAJAJFINSV": ("16675", NSE_EQ),
    "JSWSTEEL": ("11723", NSE_EQ),
    "TECHM": ("13538", NSE_EQ),
    "HDFCLIFE": ("467", NSE_EQ),
    "ULTRACEMCO": ("11532", NSE_EQ),
    "NESTLEIND": ("17963", NSE_EQ),
    "DIVISLAB": ("10940", NSE_EQ),
    "DRREDDY": ("881", NSE_EQ),
    "CIPLA": ("694", NSE_EQ),
    "EICHERMOT": ("910", NSE_EQ),
    "APOLLOHOSP": ("157", NSE_EQ),
    "SBILIFE": ("21808", NSE_EQ),
    "GRASIM": ("1232", NSE_EQ),
    "INDUSINDBK": ("5258", NSE_EQ),
    "M&M": ("2031", NSE_EQ),
    "TATACONSUM": ("3432", NSE_EQ),
}


class DhanMarketData:
    """Dhan market data service using dhanhq SDK."""

    def __init__(self, client_id: str, access_token: str) -> None:
        if DhanHQ is None:
            raise ImportError("dhanhq package not installed. Run: pip install dhanhq")
        self._client = DhanHQ(client_id, access_token)

    def _resolve(self, instrument: str) -> tuple[str, str]:
        return _SECURITY_MAP.get(instrument.upper(), (instrument, NSE_EQ))

    @staticmethod
    def _instrument_type(instrument: str) -> str:
        """Determine Dhan instrument_type for charts API."""
        return "INDEX" if instrument.upper() in _INDICES else "EQUITY"

    async def get_ltp(self, instruments: list[str]) -> dict[str, float]:
        """Get last traded prices for multiple instruments."""
        result: dict[str, float] = {}

        # Separate indices from equities — ticker_data doesn't work for indices
        equities: list[str] = []
        indices: list[str] = []
        for inst in instruments:
            (indices if inst.upper() in _INDICES else equities).append(inst)

        # Equities: use ticker_data with integer security IDs
        if equities:
            request_map: dict[str, list[int]] = {}
            inst_lookup: dict[str, dict[int, str]] = {}  # exchange -> {sid -> name}
            for inst in equities:
                sec_id, exchange = self._resolve(inst)
                sid = int(sec_id)
                request_map.setdefault(exchange, []).append(sid)
                inst_lookup.setdefault(exchange, {})[sid] = inst

            resp = await asyncio.to_thread(self._client.ticker_data, request_map)
            if resp.get("status") == "success":
                data = resp.get("data", {})
                inner = data.get("data", data) if isinstance(data, dict) else {}
                # Response: {"NSE_EQ": {"2885": {"last_price": 1353.7}}, ...}
                if isinstance(inner, dict):
                    for exchange, sec_dict in inner.items():
                        if isinstance(sec_dict, dict):
                            for sid_str, val in sec_dict.items():
                                try:
                                    sid = int(sid_str)
                                except (ValueError, TypeError):
                                    continue
                                lookup = inst_lookup.get(exchange, {})
                                if sid in lookup and isinstance(val, dict):
                                    result[lookup[sid]] = float(val.get("last_price", 0))
            else:
                logger.warning("Dhan ticker_data failed: %s", resp)

        # Indices: use option_chain spot price as LTP
        for idx in indices:
            try:
                expiries = await self.get_expiry_list(idx)
                if expiries:
                    oc = await self.get_option_chain(idx, expiries[0])
                    if oc and oc.get("spot", 0) > 0:
                        result[idx] = float(oc["spot"])
            except Exception as exc:
                logger.warning("Dhan index LTP fallback failed for %s: %s", idx, exc)

        return result

    async def get_quote(self, instruments: list[str]) -> dict[str, dict[str, Any]]:
        """Get full quote data (OHLC, OI, depth) for instruments."""
        request_map: dict[str, list[int]] = {}
        inst_lookup: dict[str, dict[int, str]] = {}  # exchange -> {sid -> name}
        for inst in instruments:
            sec_id, exchange = self._resolve(inst)
            sid = int(sec_id)
            request_map.setdefault(exchange, []).append(sid)
            inst_lookup.setdefault(exchange, {})[sid] = inst

        resp = await asyncio.to_thread(self._client.quote_data, request_map)
        result: dict[str, dict[str, Any]] = {}
        if resp.get("status") != "success":
            logger.warning("Dhan quote_data failed: %s", resp)
            return result
        data = resp.get("data", {})
        inner = data.get("data", data) if isinstance(data, dict) else {}
        # Response: {exchange: {sec_id: {open, high, low, close, ...}}}
        if isinstance(inner, dict):
            for exchange, sec_dict in inner.items():
                if isinstance(sec_dict, dict):
                    for sid_str, val in sec_dict.items():
                        try:
                            sid = int(sid_str)
                        except (ValueError, TypeError):
                            continue
                        lookup = inst_lookup.get(exchange, {})
                        if sid in lookup and isinstance(val, dict):
                            result[lookup[sid]] = {
                                "open": float(val.get("open", val.get("openPrice", 0))),
                                "high": float(val.get("high", val.get("highPrice", 0))),
                                "low": float(val.get("low", val.get("lowPrice", 0))),
                                "close": float(val.get("last_price", val.get("lastPrice", 0))),
                                "volume": int(val.get("volume", 0)),
                                "oi": int(val.get("oi", val.get("openInterest", 0))),
                            }
        return result

    async def get_option_chain(
        self, underlying: str, expiry: str
    ) -> dict[str, Any] | None:
        """
        Fetch option chain from Dhan.

        Args:
            underlying: e.g. "NIFTY", "BANKNIFTY"
            expiry: e.g. "2024-01-25"
        """
        sec_id, exchange = self._resolve(underlying)
        resp = await asyncio.to_thread(
            self._client.option_chain, int(sec_id), exchange, expiry
        )
        if not resp or resp.get("status") != "success":
            return None

        # dhanhq wraps: {status, data: {data: {last_price, oc: {strike: {ce, pe}}}, status}}
        inner = resp.get("data", {})
        payload = inner.get("data", {}) if isinstance(inner, dict) else {}
        spot = float(payload.get("last_price", 0)) if isinstance(payload, dict) else 0
        oc = payload.get("oc", {}) if isinstance(payload, dict) else {}

        chain = []

        def _parse_side(side: dict, strike: float, option_type: str) -> dict:
            greeks = side.get("greeks", {}) or {}
            oi = int(side.get("oi", 0))
            prev_oi = int(side.get("previous_oi", 0))
            return {
                "strike_price": strike,
                "option_type": option_type,
                "ltp": float(side.get("last_price", 0)),
                "oi": oi,
                "volume": int(side.get("volume", 0)),
                "iv": float(side.get("implied_volatility", 0)),
                "security_id": side.get("security_id", ""),
                "delta": float(greeks.get("delta", 0)),
                "theta": float(greeks.get("theta", 0)),
                "gamma": float(greeks.get("gamma", 0)),
                "vega": float(greeks.get("vega", 0)),
                "previous_oi": prev_oi,
                "change_oi": oi - prev_oi,
                "bid": float(side.get("top_bid_price", 0)),
                "ask": float(side.get("top_ask_price", 0)),
                "bid_qty": int(side.get("top_bid_quantity", 0)),
                "ask_qty": int(side.get("top_ask_quantity", 0)),
                "prev_close": float(side.get("previous_close_price", 0)),
                "average_price": float(side.get("average_price", 0)),
            }

        for strike_str, sides in oc.items():
            strike = float(strike_str)
            if isinstance(sides, dict):
                if sides.get("ce"):
                    chain.append(_parse_side(sides["ce"], strike, "CE"))
                if sides.get("pe"):
                    chain.append(_parse_side(sides["pe"], strike, "PE"))

        return {"underlying": underlying, "expiry": expiry, "chain": chain, "spot": spot}

    async def get_expiry_list(self, underlying: str) -> list[str]:
        """Get list of available expiry dates for an underlying."""
        sec_id, exchange = self._resolve(underlying)
        resp = await asyncio.to_thread(self._client.expiry_list, int(sec_id), exchange)
        # dhanhq wraps response: {status, data: {data: [...], status}}
        inner = resp.get("data", {})
        if isinstance(inner, dict):
            return inner.get("data", [])
        return inner if isinstance(inner, list) else []

    def _resolve_historical(self, instrument: str) -> tuple[str, str]:
        """Resolve security ID and exchange segment for historical/charts API."""
        upper = instrument.upper()
        hist_id = _INDEX_HIST_MAP.get(upper)
        if hist_id:
            return hist_id, IDX_I
        return self._resolve(instrument)

    async def get_historical_daily(
        self, instrument: str, from_date: date, to_date: date
    ) -> list[dict[str, Any]]:
        """Fetch daily historical OHLCV candles."""
        sec_id, exchange = self._resolve_historical(instrument)
        inst_type = self._instrument_type(instrument)
        resp = await asyncio.to_thread(
            self._client.historical_daily_data,
            security_id=sec_id,
            exchange_segment=exchange,
            instrument_type=inst_type,
            from_date=from_date.isoformat(),
            to_date=to_date.isoformat(),
        )
        bars = []
        if resp.get("status") != "success":
            logger.warning("Dhan historical_daily_data failed for %s: %s", instrument, resp)
            return bars
        data = resp.get("data", {})
        # Dhan returns columnar format: {open: [...], high: [...], ..., timestamp: [...]}
        if isinstance(data, dict) and "open" in data:
            opens = data.get("open", [])
            highs = data.get("high", [])
            lows = data.get("low", [])
            closes = data.get("close", [])
            volumes = data.get("volume", [])
            timestamps = data.get("timestamp", [])
            for i in range(len(opens)):
                ts = timestamps[i] if i < len(timestamps) else 0
                # timestamps are Unix epoch seconds
                from datetime import datetime, timezone
                dt_str = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else ""
                bars.append({
                    "datetime": dt_str,
                    "open": float(opens[i]),
                    "high": float(highs[i]) if i < len(highs) else 0,
                    "low": float(lows[i]) if i < len(lows) else 0,
                    "close": float(closes[i]) if i < len(closes) else 0,
                    "volume": int(volumes[i]) if i < len(volumes) else 0,
                    "source": "dhan",
                })
        return bars

    async def get_intraday(
        self, instrument: str, from_date: date, to_date: date
    ) -> list[dict[str, Any]]:
        """Fetch intraday minute candles."""
        sec_id, exchange = self._resolve_historical(instrument)
        inst_type = self._instrument_type(instrument)
        resp = await asyncio.to_thread(
            self._client.intraday_minute_data,
            security_id=sec_id,
            exchange_segment=exchange,
            instrument_type=inst_type,
            from_date=from_date.isoformat(),
            to_date=to_date.isoformat(),
        )
        bars = []
        if resp.get("status") != "success":
            logger.warning("Dhan intraday_minute_data failed for %s: %s", instrument, resp)
            return bars
        data = resp.get("data", {})
        # Dhan returns columnar format: {open: [...], high: [...], ..., timestamp: [...]}
        if isinstance(data, dict) and "open" in data:
            opens = data.get("open", [])
            highs = data.get("high", [])
            lows = data.get("low", [])
            closes = data.get("close", [])
            volumes = data.get("volume", [])
            timestamps = data.get("timestamp", [])
            for i in range(len(opens)):
                ts = timestamps[i] if i < len(timestamps) else 0
                from datetime import datetime, timezone
                dt_str = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else ""
                bars.append({
                    "datetime": dt_str,
                    "open": float(opens[i]),
                    "high": float(highs[i]) if i < len(highs) else 0,
                    "low": float(lows[i]) if i < len(lows) else 0,
                    "close": float(closes[i]) if i < len(closes) else 0,
                    "volume": int(volumes[i]) if i < len(volumes) else 0,
                    "source": "dhan",
                })
        return bars
