Let me first catalog exactly what's implemented in the codebase for both, then I'll check Dhan's full API surface.   

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/brokers/dhan_adapter.py)

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/dhan_market_data.py)

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/dhan_websocket.py)

Now let me check Dhan's full API documentation to identify what's available but not used:  



Fetched https://dhanhq.co/docs/v2/

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/nse_data.py)

Now let me get the detailed Dhan API docs for the specific endpoints:    









Fetched https://dhanhq.co/docs/v2/market-quote/

Fetched https://dhanhq.co/docs/v2/historical-data/

Fetched https://dhanhq.co/docs/v2/option-chain/

Fetched https://dhanhq.co/docs/v2/live-market-feed/







Fetched https://dhanhq.co/docs/v2/expired-options-data/

Fetched https://dhanhq.co/docs/v2/full-market-depth/

Fetched https://dhanhq.co/docs/v2/instruments/

Now I have the complete picture. Here's the comprehensive comparison:

---

## Dhan API vs jugaad-data (NSE Live) — Full Comparison

### MARKET DATA APIs

| # | Data Capability | Dhan — **Used in App** | Dhan — **Available but NOT Used** | jugaad-data (NSE Live) — **Used in App** | Verdict |
|---|---|---|---|---|---|
| 1 | **LTP (Last Traded Price)** | `ticker_data()` — up to 1000 instruments/call | — | `NSELive.live_index()`, `stock_quote()` — 1 instrument/call, 1 req/s | Dhan far superior (batch + faster) |
| 2 | **OHLC Quote** | `quote_data()` — OHLC + OI + Volume | — | `stock_quote()` — OHLC from `priceInfo` | Dhan wins (batch, includes OI) |
| 3 | **Market Depth (5-level)** | — | **`/marketfeed/quote`** — 5-level bid/ask + OI + circuit limits + VWAP | Not available | Dhan-only capability, unused |
| 4 | **Full Market Depth (20-level)** | — | **WebSocket 20-level depth** — 50 instruments/connection | Not available | Dhan-only, unused |
| 5 | **Full Market Depth (200-level)** | — | **WebSocket 200-level depth** — 1 instrument/connection | Not available | Dhan-only, unused |
| 6 | **WebSocket Live Feed** | `DhanWebSocketFeed` — Ticker/Quote/Full modes, 5000 instruments/connection | — | Not available (HTTP polling only) | Dhan-only, already used |
| 7 | **Daily Historical OHLCV** | `historical_daily_data()` | OI flag available but **not used** (`"oi": false` in your code) | `stock_df()` / `index_df()` | Both work; Dhan has OI option |
| 8 | **Intraday Candles** (1/5/15/25/60 min) | `intraday_minute_data()` | — | Not available | Dhan-only, already used |
| 9 | **Option Chain** (live) | `option_chain()` — LTP, OI, IV, Volume | **Greeks (delta, theta, gamma, vega)**, `previous_oi`, `previous_volume`, `top_bid/ask_price/qty`, `average_price` — all returned but **NOT parsed** in your code | `NSELive.index_option_chain()` — LTP, OI, IV, Volume, change_oi, bid, ask | **Dhan returns Greeks natively** — your code ignores them! |
| 10 | **Expiry List** | `expiry_list()` | — | Embedded in option chain response (`expiryDates` array) | Both work |
| 11 | **Expired Options Data** (historical) | — | **`/charts/rollingoption`** — 5 years of OI, IV, OHLC, Volume, Spot for expired contracts, minute-level | Not available | Dhan-only, unused — huge for backtesting options strategies |
| 12 | **India VIX** | — | **Not available** | `NSELive.live_index("INDIA VIX")` | jugaad-data only |
| 13 | **Market Breadth** (adv/dec) | — | **Not available** | `NSELive.live_index("NIFTY 50")` → advance/decline | jugaad-data only |
| 14 | **F&O Quote** (stock_quote_fno) | — | Not available | `NSELive.stock_quote_fno()` | jugaad-data only (but not actively used) |
| 15 | **Derivatives History** (OI, Volume by strike/expiry) | — | **Expired Options Data** covers this | `derivatives_df()` | Both available, both unused actively |
| 16 | **Instrument Master List** | — | **CSV download** with LOT_SIZE, STRIKE, EXPIRY, SERIES, TICK_SIZE, ASM/GSM flags for ALL instruments | `_OPTION_CHAIN_MAP` hardcoded list | Dhan can dynamically resolve all instruments |

### TRADING / ORDER APIs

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

---

### Key Findings

**1. Your code is throwing away Dhan Option Chain Greeks:**
In dhan_market_data.py, `get_option_chain()` parses only `strikePrice`, `optionType`, `lastPrice`, `openInterest`, `volume`, `iv`, `securityId`. But Dhan returns **delta, theta, gamma, vega, previous_oi, previous_volume, top_bid/ask** — all discarded. Meanwhile your app computes Greeks separately using Black-Scholes in `greeks_engine.py`.

**2. Instrument Master CSV eliminates hardcoded maps:**
Your `_SECURITY_MAP` in both dhan_adapter.py and dhan_market_data.py has ~40 hardcoded entries. Dhan's instrument CSV (`api-scrip-master.csv`) has **every instrument** with security_id, lot_size, strike_price, expiry — downloadable once daily.

**3. Expired Options Data is a goldmine you're not using:**
For options backtesting, Dhan provides 5 years of minute-level expired options data (OI, IV, OHLC, spot) — your `derivatives_df()` from jugaad-data does the same thing but via web scraping.

**4. Historical data with OI is available but not requested:**
Your `get_historical_daily()` in Dhan doesn't pass `"oi": true` — so you never get OI in historical candles even though Dhan supports it.

---

### Bottom Line — Can You Drop jugaad-data?

| What jugaad-data does | Dhan replacement? | Gap? |
|---|---|---|
| Real-time LTP/Quote | Dhan Ticker/OHLC/Quote API + WebSocket | **No gap** — Dhan is better |
| Historical OHLCV | Dhan Historical API | **No gap** |
| Option Chain | Dhan Option Chain API (with MORE data — Greeks!) | **No gap** — Dhan is richer |
| Expiry List | Dhan Expiry List API | **No gap** |
| Derivatives History | Dhan Expired Options Data API | **No gap** — Dhan is richer |
| **India VIX** | **No Dhan equivalent** | **GAP** — keep jugaad-data for this only |
| **Market Breadth** | **No Dhan equivalent** | **GAP** — keep jugaad-data for this only |
| Instrument discovery | Dhan Instrument CSV (with lot_size!) | **No gap** — Dhan is better |

**Recommendation:** Make Dhan the primary and sole source for everything except India VIX and market breadth. This will:
- Eliminate web scraping fragility from the critical path
- Give you native Greeks from the option chain (stop computing them separately)
- Enable batch LTP calls (1000 instruments/request vs 1/sec)
- Unlock 6 unused Dhan capabilities (depth, expired options data, super orders, GTT, postbacks, OI in historical)