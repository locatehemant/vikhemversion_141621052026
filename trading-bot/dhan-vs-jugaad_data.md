# Dhan API vs jugaad-data (NSE Live) — Full Comparison

## What is "NSE Live" (jugaad-data)?

Web-scraping data source using the `jugaad-data` Python library. Fetches data directly from NSE website (nseindia.com). No API key required. Fragile — NSE frequently blocks/throttles automated requests.

---

## MARKET DATA APIs

| # | Data Capability | Dhan — **Used in App** | Dhan — **Available but NOT Used** | jugaad-data (NSE Live) — **Used in App** | Verdict |
|---|---|---|---|---|---|
| 1 | **LTP (Last Traded Price)** | `ticker_data()` — up to 1000 instruments/call | — | `NSELive.live_index()`, `stock_quote()` — 1 instrument/call, 1 req/s | Dhan far superior (batch + faster) |
| 2 | **OHLC Quote** | `quote_data()` — OHLC + OI + Volume | — | `stock_quote()` — OHLC from `priceInfo` | Dhan wins (batch, includes OI) |
| 3 | **Market Depth (5-level)** | — | **`/marketfeed/quote`** — 5-level bid/ask + OI + circuit limits + VWAP | Not available | Dhan-only capability, unused |
| 4 | **Full Market Depth (20-level)** | — | **WebSocket 20-level depth** — 50 instruments/connection | Not available | Dhan-only, unused |
| 5 | **Full Market Depth (200-level)** | — | **WebSocket 200-level depth** — 1 instrument/connection | Not available | Dhan-only, unused |
| 6 | **WebSocket Live Feed** | `DhanWebSocketFeed` — Ticker/Quote/Full modes, 5000 instruments/connection | — | Not available (HTTP polling only) | Dhan-only; code exists but never instantiated |
| 7 | **Daily Historical OHLCV** | `historical_daily_data()` | OI flag available but **not used** (`"oi": false` in code) | `stock_df()` / `index_df()` | Both work; Dhan has OI option |
| 8 | **Intraday Candles** (1/5/15/25/60 min) | `intraday_minute_data()` | — | Not available | Dhan-only, already used |
| 9 | **Option Chain** (live) | `option_chain()` — LTP, OI, IV, Volume | **Greeks (delta, theta, gamma, vega)**, `previous_oi`, `previous_volume`, `top_bid/ask_price/qty`, `average_price` — all returned but **NOT parsed** | `NSELive.index_option_chain()` — LTP, OI, IV, Volume, change_oi, bid, ask | **Dhan returns Greeks natively** — code ignores them |
| 10 | **Expiry List** | `expiry_list()` | — | Embedded in option chain response (`expiryDates` array) | Both work |
| 11 | **Expired Options Data** (historical) | — | **`/charts/rollingoption`** — 5 years of OI, IV, OHLC, Volume, Spot for expired contracts, minute-level | Not available | Dhan-only, unused — huge for backtesting options strategies |
| 12 | **India VIX** | — | **Not available** | `NSELive.live_index("INDIA VIX")` | jugaad-data only |
| 13 | **Market Breadth** (adv/dec) | — | **Not available** | `NSELive.live_index("NIFTY 50")` → advance/decline | jugaad-data only |
| 14 | **F&O Quote** (stock_quote_fno) | — | Not available | `NSELive.stock_quote_fno()` | jugaad-data only (not actively used) |
| 15 | **Derivatives History** (OI, Volume by strike/expiry) | — | **Expired Options Data** covers this | `derivatives_df()` | Both available, both unused actively |
| 16 | **Instrument Master List** | — | **CSV download** with LOT_SIZE, STRIKE, EXPIRY, SERIES, TICK_SIZE, ASM/GSM flags for ALL instruments | `_OPTION_CHAIN_MAP` hardcoded list | Dhan can dynamically resolve all instruments |

## TRADING / ORDER APIs

| # | Capability | Dhan — **Used in App** | Dhan — **Available but NOT Used** |
|---|---|---|---|
| 17 | **Market/Limit/SL Orders** | `place_order()` | — |
| 18 | **Cancel Order** | `cancel_order()` | — |
| 19 | **Order List** | `get_order_list()` | — |
| 20 | **Positions** | `get_positions()` | — |
| 21 | **Fund Limits** | `get_fund_limits()` | — |
| 22 | **Super Orders** (multi-leg) | — | **Available** — bracket + target + SL in one call |
| 23 | **Forever Orders** (GTT/GTC) | — | **Available** — good-till-triggered orders |
| 24 | **Conditional Triggers** | — | **Available** — trigger orders on conditions |
| 25 | **EDIS** (electronic delivery) | — | **Available** — for delivery sell authorization |
| 26 | **Trader's Control** (kill switch) | — | **Available** — emergency kill switch |
| 27 | **Statements** (P&L, trade history) | — | **Available** — ledger, trade history, P&L reports |
| 28 | **Postback** (webhook) | — | **Available** — order update webhooks |
| 29 | **Live Order Update** (WebSocket) | — | **Available** — real-time order status via WebSocket |
| 30 | **Margin Calculator** | — | **Available** — pre-trade margin requirements |

## KEY FINDINGS

### 1. Code is throwing away Dhan Option Chain Greeks
In `dhan_market_data.py`, `get_option_chain()` parses only 7 fields. But Dhan returns **delta, theta, gamma, vega, previous_oi, previous_volume, top_bid/ask** — all discarded. The app then recomputes Greeks via Black-Scholes in `greeks_engine.py`.

### 2. Instrument Master CSV eliminates hardcoded maps
`_SECURITY_MAP` in both `dhan_adapter.py` and `dhan_market_data.py` has ~40 hardcoded entries. Dhan's CSV (`api-scrip-master.csv`) has every instrument with security_id, lot_size, strike_price, expiry.

### 3. Expired Options Data is a goldmine
For options backtesting, Dhan provides 5 years of minute-level expired options data (OI, IV, OHLC, spot). Currently unused.

### 4. Historical data with OI is available but not requested
`get_historical_daily()` doesn't pass `"oi": true` — never gets OI in historical candles.

### 5. Critical Bug: Multi-instrument LTP overwrites
`get_ltp()` uses `request_map[exchange] = sec_id` — when multiple instruments share the same exchange segment, only the last one is kept.

### 6. DhanWebSocketFeed is never instantiated
Code exists for Ticker/Quote/Full WebSocket modes but no component starts it.

## BOTTOM LINE — Can You Drop jugaad-data?

| What jugaad-data does | Dhan replacement? | Gap? |
|---|---|---|
| Real-time LTP/Quote | Dhan Ticker/OHLC/Quote API + WebSocket | **No gap** |
| Historical OHLCV | Dhan Historical API | **No gap** |
| Option Chain | Dhan Option Chain API (richer — has Greeks) | **No gap** |
| Expiry List | Dhan Expiry List API | **No gap** |
| Derivatives History | Dhan Expired Options Data API | **No gap** |
| **India VIX** | **No Dhan equivalent** | **GAP** — keep jugaad-data |
| **Market Breadth** | **No Dhan equivalent** | **GAP** — keep jugaad-data |
| Instrument discovery | Dhan Instrument CSV (with lot_size!) | **No gap** |

## Dhan Rate Limits

| API | Limit |
|---|---|
| Orders | 10/sec, 250/min, 7000/day |
| Market Quote (LTP/OHLC/Depth) | 5/sec, unlimited/day |
| Option Chain | 1 per 3 sec per unique request |
| Historical Data | 20/sec, unlimited/day |
| WebSocket | 5 connections × 5000 instruments each |
