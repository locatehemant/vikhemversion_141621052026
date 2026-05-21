"""
Instrument registry — master list of tradeable symbols with metadata.

Used by:
  - GET /api/instruments/ (full list)
  - GET /api/instruments/search?q=... (substring match)
  - Strategy engine (instrument resolution)
"""
from __future__ import annotations

from typing import Literal

InstrumentType = Literal["index", "equity", "crypto", "commodity", "currency"]

INSTRUMENT_REGISTRY: list[dict] = [
    # ── NSE Indices ───────────────────────────────────────────────────────────
    {"symbol": "NIFTY", "name": "Nifty 50 Index", "exchange": "NSE", "type": "index", "has_options": True, "lot_size": 25},
    {"symbol": "BANKNIFTY", "name": "Bank Nifty Index", "exchange": "NSE", "type": "index", "has_options": True, "lot_size": 15},
    {"symbol": "FINNIFTY", "name": "Nifty Financial Services", "exchange": "NSE", "type": "index", "has_options": True, "lot_size": 25},
    {"symbol": "MIDCPNIFTY", "name": "Nifty Midcap Select", "exchange": "NSE", "type": "index", "has_options": True, "lot_size": 50},
    {"symbol": "NIFTYNXT50", "name": "Nifty Next 50", "exchange": "NSE", "type": "index", "has_options": True, "lot_size": 25},
    # ── BSE Indices ───────────────────────────────────────────────────────────
    {"symbol": "SENSEX", "name": "S&P BSE Sensex", "exchange": "BSE", "type": "index", "has_options": True, "lot_size": 10},
    {"symbol": "BANKEX", "name": "S&P BSE Bankex", "exchange": "BSE", "type": "index", "has_options": True, "lot_size": 15},
    # ── NSE Equities (Large Cap) ──────────────────────────────────────────────
    {"symbol": "RELIANCE", "name": "Reliance Industries", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 250},
    {"symbol": "TCS", "name": "Tata Consultancy Services", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 150},
    {"symbol": "HDFCBANK", "name": "HDFC Bank", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 550},
    {"symbol": "INFY", "name": "Infosys", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 400},
    {"symbol": "ICICIBANK", "name": "ICICI Bank", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 700},
    {"symbol": "HINDUNILVR", "name": "Hindustan Unilever", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 300},
    {"symbol": "ITC", "name": "ITC Limited", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 1600},
    {"symbol": "SBIN", "name": "State Bank of India", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 1500},
    {"symbol": "BHARTIARTL", "name": "Bharti Airtel", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 475},
    {"symbol": "KOTAKBANK", "name": "Kotak Mahindra Bank", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 400},
    {"symbol": "LT", "name": "Larsen & Toubro", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 150},
    {"symbol": "AXISBANK", "name": "Axis Bank", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 900},
    {"symbol": "TATAMOTORS", "name": "Tata Motors", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 1400},
    {"symbol": "MARUTI", "name": "Maruti Suzuki", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 100},
    {"symbol": "SUNPHARMA", "name": "Sun Pharmaceutical", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 700},
    {"symbol": "TITAN", "name": "Titan Company", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 375},
    {"symbol": "BAJFINANCE", "name": "Bajaj Finance", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 125},
    {"symbol": "WIPRO", "name": "Wipro", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 1500},
    {"symbol": "HCLTECH", "name": "HCL Technologies", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 500},
    {"symbol": "ASIANPAINT", "name": "Asian Paints", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 300},
    {"symbol": "ADANIENT", "name": "Adani Enterprises", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 400},
    {"symbol": "ADANIPORTS", "name": "Adani Ports", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 1250},
    {"symbol": "POWERGRID", "name": "Power Grid Corporation", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 4500},
    {"symbol": "NTPC", "name": "NTPC Limited", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 2250},
    {"symbol": "TATASTEEL", "name": "Tata Steel", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 5500},
    {"symbol": "ONGC", "name": "Oil & Natural Gas Corporation", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 3250},
    {"symbol": "COALINDIA", "name": "Coal India", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 2100},
    {"symbol": "BAJAJFINSV", "name": "Bajaj Finserv", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 500},
    {"symbol": "JSWSTEEL", "name": "JSW Steel", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 1350},
    {"symbol": "TECHM", "name": "Tech Mahindra", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 600},
    {"symbol": "HDFCLIFE", "name": "HDFC Life Insurance", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 1100},
    {"symbol": "ULTRACEMCO", "name": "UltraTech Cement", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 100},
    {"symbol": "NESTLEIND", "name": "Nestle India", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 50},
    {"symbol": "DIVISLAB", "name": "Divi's Laboratories", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 200},
    {"symbol": "DRREDDY", "name": "Dr. Reddy's Laboratories", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 125},
    {"symbol": "CIPLA", "name": "Cipla", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 650},
    {"symbol": "EICHERMOT", "name": "Eicher Motors", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 175},
    {"symbol": "APOLLOHOSP", "name": "Apollo Hospitals", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 125},
    {"symbol": "SBILIFE", "name": "SBI Life Insurance", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 500},
    {"symbol": "GRASIM", "name": "Grasim Industries", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 475},
    {"symbol": "INDUSINDBK", "name": "IndusInd Bank", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 500},
    {"symbol": "M&M", "name": "Mahindra & Mahindra", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 700},
    {"symbol": "TATACONSUM", "name": "Tata Consumer Products", "exchange": "NSE", "type": "equity", "has_options": True, "lot_size": 900},
    # ── Crypto (Delta Exchange) ───────────────────────────────────────────────
    {"symbol": "BTCUSDT", "name": "Bitcoin / USDT", "exchange": "Crypto", "type": "crypto", "has_options": True, "lot_size": 1},
    {"symbol": "ETHUSDT", "name": "Ethereum / USDT", "exchange": "Crypto", "type": "crypto", "has_options": True, "lot_size": 1},
    {"symbol": "SOLUSDT", "name": "Solana / USDT", "exchange": "Crypto", "type": "crypto", "has_options": False, "lot_size": 1},
    {"symbol": "XRPUSDT", "name": "XRP / USDT", "exchange": "Crypto", "type": "crypto", "has_options": False, "lot_size": 1},
    {"symbol": "DOGEUSDT", "name": "Dogecoin / USDT", "exchange": "Crypto", "type": "crypto", "has_options": False, "lot_size": 1},
    {"symbol": "ADAUSDT", "name": "Cardano / USDT", "exchange": "Crypto", "type": "crypto", "has_options": False, "lot_size": 1},
    {"symbol": "LTCUSDT", "name": "Litecoin / USDT", "exchange": "Crypto", "type": "crypto", "has_options": False, "lot_size": 1},
    {"symbol": "AVAXUSDT", "name": "Avalanche / USDT", "exchange": "Crypto", "type": "crypto", "has_options": False, "lot_size": 1},
    {"symbol": "MATICUSDT", "name": "Polygon / USDT", "exchange": "Crypto", "type": "crypto", "has_options": False, "lot_size": 1},
    {"symbol": "DOTUSDT", "name": "Polkadot / USDT", "exchange": "Crypto", "type": "crypto", "has_options": False, "lot_size": 1},
    # ── Commodities ───────────────────────────────────────────────────────────
    {"symbol": "GOLDM", "name": "Gold Mini", "exchange": "MCX", "type": "commodity", "has_options": False, "lot_size": 100},
    {"symbol": "SILVERM", "name": "Silver Mini", "exchange": "MCX", "type": "commodity", "has_options": False, "lot_size": 5},
    {"symbol": "CRUDEOIL", "name": "Crude Oil", "exchange": "MCX", "type": "commodity", "has_options": True, "lot_size": 100},
    {"symbol": "NATURALGAS", "name": "Natural Gas", "exchange": "MCX", "type": "commodity", "has_options": True, "lot_size": 1250},
    {"symbol": "COPPER", "name": "Copper", "exchange": "MCX", "type": "commodity", "has_options": False, "lot_size": 2500},
]


def search_instruments(
    query: str = "",
    instrument_type: str | None = None,
    exchange: str | None = None,
    limit: int = 20,
    custom_instruments: list[dict] | None = None,
) -> list[dict]:
    """Search instruments by substring match on symbol or name."""
    results = list(INSTRUMENT_REGISTRY)

    # Include custom instruments if provided
    if custom_instruments:
        results = results + custom_instruments

    if instrument_type:
        results = [i for i in results if i["type"] == instrument_type]

    if exchange:
        results = [i for i in results if i["exchange"].lower() == exchange.lower()]

    if query:
        q = query.lower()
        results = [
            i for i in results
            if q in i["symbol"].lower() or q in i["name"].lower()
        ]

    return results[:limit]


def get_all_instruments() -> list[dict]:
    """Return the full instrument registry."""
    return INSTRUMENT_REGISTRY


def validate_instruments(symbols: list[str], custom_symbols: set[str] | None = None) -> list[str]:
    """Validate that all symbols exist in the registry or custom instruments. Returns list of invalid symbols."""
    valid_symbols = {i["symbol"] for i in INSTRUMENT_REGISTRY}
    if custom_symbols:
        valid_symbols = valid_symbols | custom_symbols
    return [s for s in symbols if s not in valid_symbols]


# Pre-built lookup for fast access to has_options / lot_size
_REGISTRY_LOOKUP: dict[str, dict] = {i["symbol"]: i for i in INSTRUMENT_REGISTRY}


def get_instrument_info(symbol: str) -> dict | None:
    """Return registry entry for a symbol, or None if not found."""
    return _REGISTRY_LOOKUP.get(symbol.upper())


def has_options(symbol: str) -> bool:
    """Check if an instrument supports options trading."""
    info = _REGISTRY_LOOKUP.get(symbol.upper())
    return bool(info and info.get("has_options"))


def get_lot_size(symbol: str) -> int:
    """Return lot size for an instrument (defaults to 1 if unknown)."""
    info = _REGISTRY_LOOKUP.get(symbol.upper())
    return info.get("lot_size", 1) if info else 1
