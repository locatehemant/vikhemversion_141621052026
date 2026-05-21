# Dhan Primary Data Source — Test Report (21 May 2026)

## Live Data Testing Results

| Feature | Status | Source | Notes |
|---------|--------|--------|-------|
| **Equity LTP** (RELIANCE) | ✅ Working | Dhan | `1353.2` via `ticker_data` |
| **Index LTP** (NIFTY) | ✅ Working | Dhan | `23707.45` via option_chain spot |
| **Option chain** (NIFTY) | ✅ Working | Dhan | 548 items, Greeks, IV, spot price |
| **Expiry list** | ✅ Working | Dhan | 18 expiries returned |
| **Historical daily** (equity) | ✅ Working | Dhan | 120 bars for 6-month RELIANCE |
| **Backtesting** (equity) | ✅ Working | Dhan | Full OHLCV DataFrame via `historical_router` |
| **Backtesting** (index) | ✅ Working | jugaad-data fallback | Dhan doesn't support index charts |
| **Paper trading** | ✅ Fixed | Dhan → NSE fallback | Price lookup now tries Dhan first |
| **Market status** | ✅ New | — | `GET /api/data/market-status` shows open/closed/reason |

## Critical Bugs Fixed

1. **`ticker_data` wrong format** — security IDs must be integers, not strings
2. **`historical_daily_data` wrong params** — was missing `instrument_type`, had invalid `oi` param
3. **`intraday_minute_data` wrong params** — same `instrument_type` issue
4. **Response parsing** — Dhan returns **columnar arrays** (`{open: [...], close: [...]}`) not row-based; LTP returns **3-level nested** dict
5. **Index LTP** — `ticker_data` doesn't work for indices; added fallback to option_chain spot
6. **Async-in-sync conflict** — `historical_router` called async Dhan methods from sync context within a running event loop; fixed with `ThreadPoolExecutor`
7. **jugaad-data hangs** — NSE calls had no timeout; added 30s timeout
8. **Trade entry price** — manual trades fell back to NSE directly; now tries Dhan first

## Frontend Improvements

- `DataSourceHealthBar` now shows **NSE OPEN/CLOSED** badge with reason
- Source badges show role labels (Primary/Fallback/Crypto/Execution)
- `DataSourcePanel` descriptions updated to clarify Dhan=primary, NSE=fallback

## Test Suite

**918 tests passing, 0 failures.**

## Dhan SDK (dhanhq v2.0.1) Key Learnings

- `ticker_data`: security IDs must be integers `{"NSE_EQ": [2885]}` not strings
- `ticker_data`: doesn't work for indices (NSE_FNO) — use option_chain spot for index LTP
- `historical_daily_data`: requires `instrument_type` param (EQUITY, INDEX), returns columnar arrays `{open: [...], close: [...], timestamp: [...]}`
- `intraday_minute_data`: same columnar format, requires `instrument_type`
- `option_chain`: works perfectly, returns nested `{oc: {strike: {ce, pe}}}` with greeks
- Index historical: DH-905 error for NSE_FNO/INDEX — falls back to jugaad-data

## Data Source Routing (Final State)

| Instrument Type | Primary | Fallback | Notes |
|----------------|---------|----------|-------|
| NSE Equity LTP | Dhan `ticker_data` | NSE Live | |
| NSE Index LTP | Dhan `option_chain` spot | NSE Live | ticker_data doesn't support indices |
| Option Chain | Dhan `option_chain` | NSE Live | Full Greeks + IV from Dhan |
| Historical (equity) | Dhan `historical_daily_data` | jugaad-data | |
| Historical (index) | jugaad-data | — | Dhan doesn't support index charts |
| India VIX | NSE Live (sole) | — | No Dhan equivalent |
| Market Breadth | NSE Live (sole) | — | No Dhan equivalent |
| Crypto | Delta Exchange (sole) | — | BTC, ETH, SOL options + perpetuals |
| Trade Execution | Kite / Dhan | — | Not used for market data |

## Files Modified

- `backend/app/data/dhan_market_data.py` — fixed SDK response parsing (columnar data, nested ticker response, int IDs, instrument_type)
- `backend/app/data/source_manager.py` — failover chains: Dhan → NSE Live, Delta for crypto, async fixes
- `backend/app/data/historical_router.py` — Dhan first (ThreadPoolExecutor for async-in-sync), jugaad-data fallback
- `backend/app/data/nse_data.py` — 30s timeout on jugaad-data calls (NSE can hang)
- `backend/app/api/endpoints/data_sources.py` — market_status endpoint, Delta crypto routing, Dhan-first pricing
- `backend/app/api/endpoints/trades.py` — paper trade price lookup tries Dhan before NSE
- `frontend/src/components/DataSourceHealthBar.tsx` — market status badge + source roles
- `frontend/src/components/DataSourcePanel.tsx` — updated descriptions (Dhan=primary, NSE=fallback)
