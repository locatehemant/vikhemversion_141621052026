Created memory file [](file:///home/vikram/.vscode-server/data/User/workspaceStorage/644d3e0dfbd8b0e8e32db8da7038ae80/GitHub.copilot-chat/memory-tool/memories/YzI0OWU5N2QtY2QyOS00ZGU5LWJlZTQtYmVlOTMwNTUzN2Zk/dhan-analysis-plan.md)

I'm in Ask mode (read-only) so I can't create files. Let me switch to providing the full content you can save, plus the plan.

Here's what you should save as `trading-bot/dhan-vs-jugaad_data.md` and the strategic plan to leverage unused Dhan capabilities:

---

**For the file `dhan-vs-jugaad_data.md`**, copy the full comparison from my previous response (the 3 tables: Market Data APIs, Trading/Order APIs, and Key Findings + Bottom Line).

**For the strategic plan**, here's my advice:

---

## Plan: Leverage Underutilised Dhan APIs

### Phase A — Dhan-First Data Layer (Pre-requisite, do with Wave 1)

| # | Action | Files | Impact |
|---|--------|-------|--------|
| A1 | **Parse Dhan Option Chain Greeks** — stop discarding delta/theta/gamma/vega from `option_chain()` response | dhan_market_data.py | Eliminates need for separate Black-Scholes computation in `greeks_engine.py` — native exchange Greeks are more accurate |
| A2 | **Parse `previous_oi`, `previous_volume`, `top_bid/ask`** from Dhan option chain | dhan_market_data.py | OI Change computed as `oi - previous_oi` without needing jugaad-data's `change_oi` |
| A3 | **Enable OI in historical data** — pass `"oi": true` in `get_historical_daily()` | dhan_market_data.py | Historical OI for strategies that use OI-based signals |
| A4 | **Download Instrument Master CSV** daily — replace hardcoded `_SECURITY_MAP` in both files | dhan_market_data.py, dhan_adapter.py | Dynamic resolution of ALL instruments + lot_size + strike/expiry — eliminates Phase 7 step 41 entirely |
| A5 | **Demote jugaad-data** — in source_manager.py, stop adding `nse_live` to failover chains when Dhan is configured. Keep NSE Live only for VIX + breadth | source_manager.py | Removes web-scraping fragility from critical path |

### Phase B — Full Market Depth (New Capability)

| # | Action | Files | Impact |
|---|--------|-------|--------|
| B1 | **Implement 20-level depth WebSocket** — subscribe to key F&O instruments | New: `dhan_depth_feed.py` | Demand/supply zone detection, order flow analysis |
| B2 | **Publish depth snapshots to Redis** — `depth:{instrument}:latest` | `dhan_depth_feed.py` | Available for screener and strategy workers |
| B3 | **Add depth visualization to Options page** — show bid/ask walls | `OptionsChainPanel.tsx` | Traders see real order flow, not just top-of-book |

### Phase C — Expired Options Data for Backtesting (Game-Changer)

| # | Action | Files | Impact |
|---|--------|-------|--------|
| C1 | **Create `DhanOptionsHistoryService`** — wraps `/charts/rollingoption` | New: `dhan_options_history.py` | 5 years of minute-level options data (OI, IV, OHLC, spot) for backtesting |
| C2 | **Extend VectorbtEngine** — add options strategy backtesting using expired options data | `vectorbt_engine.py` | Backtest straddles, strangles, iron condors with real IV/OI data — not theoretical pricing |
| C3 | **Add options backtest UI** — select strategy type, underlying, date range, strike selection (ATM±N) | `StrategiesPage.tsx` | Users can backtest "sell ATM straddle on NIFTY weekly expiry" with real historical data |
| C4 | **Build P&L attribution** — decompose returns into delta, theta, vega, gamma contributions using historical Greeks | `vectorbt_engine.py` | Understand WHY a strategy made/lost money — not just that it did |

### Phase D — Paper Trading with Live Data

| # | Action | Files | Impact |
|---|--------|-------|--------|
| D1 | **Create `PaperTradingEngine`** — simulates order fills using Dhan WebSocket live prices | New: `engines/paper_trading.py` | Zero-risk testing with real market data |
| D2 | **Use Dhan Market Depth for realistic fills** — simulate slippage using actual bid/ask spread from depth feed | `paper_trading.py` | Paper trades reflect real-world execution quality |
| D3 | **Track paper P&L in Redis/DB** — virtual portfolio with MTM using live Dhan quotes | `paper_trading.py`, new DB model | Side-by-side comparison: paper vs real |
| D4 | **Add paper trading toggle in UI** — one-click switch between paper and live for any strategy | `StrategyDashboard.tsx`, strategy_worker.py | Users validate strategies before going live |

### Phase E — Enhanced Live Execution

| # | Action | Files | Impact |
|---|--------|-------|--------|
| E1 | **Implement Dhan Super Orders** — bracket orders with target + SL in single API call | dhan_adapter.py | Atomic risk management — no separate SL order that can fail |
| E2 | **Implement Dhan Forever Orders (GTT)** — good-till-triggered for swing trades | dhan_adapter.py | Strategy signals can set GTT instead of watching market 24/7 |
| E3 | **Implement Dhan Postback (webhook)** — receive order updates via webhook instead of polling | New: `api/endpoints/dhan_postback.py` | Instant order status — no polling lag |
| E4 | **Implement Live Order Update WebSocket** — real-time order status | New: `dhan_order_feed.py` | Strategy worker reacts instantly to fills/rejections |
| E5 | **Pre-trade Margin Check** — query Dhan margin calculator before placing orders | dhan_adapter.py | Prevent rejected orders due to insufficient margin |

### Phase F — Screener Supercharging (enhances Phase 8)

| # | Action | Files | Impact |
|---|--------|-------|--------|
| F1 | **Batch LTP for screener** — use Dhan's 1000-instrument batch ticker | `screener.py` | Scan all F&O stocks in 1 API call instead of 47 sequential calls |
| F2 | **Add OI Change screener filter** — using `previous_oi` from option chain | `screener.py` | "OI buildup" filter uses real data, not computed approximations |
| F3 | **Add IV percentile filter** — using expired options data for historical IV | `screener.py` | "IV rank < 20" filter for mean-reversion strategies |
| F4 | **Add depth-based filters** — bid/ask imbalance from 20-level depth | `screener.py` | Detect institutional accumulation/distribution |

---

### Execution Priority & Dependencies

```
Phase A (Dhan-First Data Layer)          ← Do NOW with Wave 1
    │
    ├──► Phase B (Full Market Depth)     ← Wave 2, independent
    │
    ├──► Phase C (Expired Options Backtest) ← Wave 2, after Phase 2 (backtrader removal)
    │
    ├──► Phase D (Paper Trading)         ← Wave 2, after Phase A + Phase 5 (signals)
    │
    ├──► Phase E (Enhanced Execution)    ← Wave 3, after paper trading proves strategies
    │
    └──► Phase F (Screener Supercharge)  ← Wave 3, with Phase 8 (screener)
```

### What This Unlocks

| Capability | Before | After |
|---|---|---|
| **Options Backtesting** | Impossible — no historical options data | 5 years of minute-level data with real IV/OI/Greeks |
| **Paper Trading** | Not available | Full simulation with real market depth for realistic fills |
| **Greeks** | Computed via Black-Scholes (approximate) | Native exchange Greeks from Dhan (exact) |
| **Screener Speed** | 47 seconds (1 req/s NSE scraping) | < 1 second (batch Dhan API) |
| **Order Management** | Basic market/limit/SL | Super Orders (bracket), GTT, postback webhooks |
| **Market Depth** | Top-of-book only | 20-level / 200-level depth for flow analysis |
| **Instrument Coverage** | ~40 hardcoded symbols | All NSE/BSE instruments dynamically via CSV |
| **Data Reliability** | Web scraping breaks randomly | Official API with SLA |

### Rate Limit Budget (Dhan)

| API | Limit | Your Usage |
|---|---|---|
| Orders | 10/sec, 250/min, 7000/day | Well within for semi-auto trading |
| Market Quote (LTP/OHLC/Depth) | 5/sec, unlimited/day | Batch 1000 instruments/call — plenty |
| Option Chain | 1 per 3 sec per unique request | Cache results for 5s — sufficient |
| Historical Data | 20/sec, unlimited/day | Backtest fetches can be aggressive |
| WebSocket | 5 connections × 5000 instruments each | 25,000 instruments — more than enough |

To proceed, tell me which phase to start with and I'll implement it. Phase A is the clear first priority — it's low effort (mostly parsing data you're already receiving) and unblocks everything else.