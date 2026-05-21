# Xform18 Plan: Robust Trading Bot — Complete Fix & Enhancement

**TL;DR**: Fix all broken integrations, replace Yahoo Finance with jugaad-data (free, no auth), build Kite/Dhan adapters using official SDKs (mock-tested), add missing strategy rules (VWAP, ORB, OI, PCR, MTF), ensure all 6 mode+wallet combinations work, and make backtesting fully functional. Zero API keys needed for development.

---

## Data Source Strategy

| Source | Role | Auth | Install |
|--------|------|------|---------|
| `jugaad-data` | Primary NSE data (live + historical) | None | `pip install jugaad-data` |
| `pykiteconnect` | Kite adapter (mock-tested, activate later) | Mock for dev | `pip install kiteconnect` |
| `dhanhq` | Dhan adapter (mock-tested, activate later) | Mock for dev | `pip install dhanhq` |
| Delta Exchange | Crypto data + execution | User has key | Already in requirements |
| Yahoo Finance | **DELETED entirely** | — | Remove from requirements |

---

## Phase 1: Foundation Fixes (Critical Bugs)
*Sequential — must complete first, blocks all other phases.*

### 1.1 Decouple Mode from Wallet in UI
- Separate into two independent selectors: Mode row (Auto/Semi-Auto/Manual) + Wallet row (Paper/Real)
- All 6 combinations become selectable
- File: `frontend/src/components/StrategyCreateModal.tsx` (lines 140-183)

### 1.2 Fix Strategy Type Name Mismatches
- Expand `_STRATEGY_REGISTRY` in backtesting engine to accept template aliases:
  - `"ema_crossover"` → `"ema_cross"`
  - `"rsi_mean_reversion"` → `"rsi"`
  - `"donchian_breakout"` → `"breakout"`
- File: `backend/app/engines/backtesting_engine.py` (line 170, `_STRATEGY_REGISTRY`)

### 1.3 Fix Param Name Mismatches (Templates → Engine)
- Add config translation in backtest endpoint:
  - `ema_fast_period` → `fast_period`
  - `ema_slow_period` → `slow_period`
- File: `backend/app/api/endpoints/strategies.py` (backtest route)
- File: `backend/app/engines/backtesting_engine.py` (EMACrossStrategy params)

### 1.4 Fix Instrument Names in Frontend Templates
- Change `"NIFTY50"` → `"NIFTY"` in all templates (match canonical backend name)
- Fix `instruments` (array) → also set `instrument` (singular) for backtest compat
- File: `frontend/src/components/StrategyTemplates.tsx`

### 1.5 Show strategy_type in Config Editor
- Add strategy_type dropdown field to StrategyConfigEditor
- Populate from: `ema_cross`, `rsi`, `breakout`, `options_selling`, `momentum`, `macd`
- File: `frontend/src/components/StrategyConfigEditor.tsx`

### 1.6 Distinguish Manual from Semi-Auto in Worker
- Manual mode: worker should NOT auto-generate signals (early return before signal computation)
- Semi-auto: worker generates signals, user approves via SignalActionPopup
- Auto: worker generates signals AND executes trades
- File: `backend/app/workers/strategy_worker.py` (add check before signal generation)

### 1.7 Fix Backtest Endpoint Instrument Resolution
- When `config.instrument` is None, fallback to `config.instruments[0]`
- File: `backend/app/api/endpoints/strategies.py` (backtest data fetch section)

**Testing Phase 1:**
- [ ] Unit: Create strategy with each of 6 mode+wallet combos → all accepted by API
- [ ] Unit: Backtest with each of 4 templates → no ValueError, returns results
- [ ] Unit: Config param mapping produces correct backtrader params
- [ ] Unit: Manual mode strategy toggled active → no signals generated
- [ ] Frontend (Vitest): Mode/wallet cards state correctly, templates populate config
- [ ] Integration: End-to-end backtest with EMA template on NIFTY → equity curve returned
- [ ] All 37 existing backend unit tests still pass

---

## Phase 2: Replace Yahoo with jugaad-data + Build Dhan Adapter
*Parallel with Phase 3 and Phase 5 (Group A). Independent after Phase 1.*

### 2.1 Remove Yahoo Finance Entirely
- Delete `backend/app/data/yahoo_finance.py`
- Remove `yfinance` from `requirements.txt`
- Remove unguarded `import yfinance` in `strategies.py` backtest route
- Remove Yahoo health check and toggle from `data_sources.py`
- Update frontend `DataSource` type: remove `'yahoo_finance'`
- Remove `DataSourcePanel` Yahoo toggle
- Delete/update Yahoo-specific tests

### 2.2 Create jugaad-data Adapter (Primary NSE Data)
- New file: `backend/app/data/nse_data.py`
- Implements:
  - `get_realtime_price(instrument)` → `NSELive().stock_quote()` or `live_index()`
  - `get_historical_data(instrument, from_date, to_date)` → `stock_df()` / `index_df()`
  - `get_option_chain(underlying)` → `NSELive().index_option_chain("NIFTY")`
  - `get_fno_data(symbol)` → `NSELive().stock_quote_fno()`
  - `get_india_vix()` → from `all_indices()`
  - `get_market_breadth()` → from `live_index("NIFTY 50")['advance']`
  - `get_derivatives_history(symbol, from_date, to_date, expiry, instrument_type)` → `derivatives_df()`
- Symbol mapping: `"NIFTY"` → `"NIFTY 50"` for `live_index()`, `"NIFTY"` for `index_option_chain()`
- Caching: Redis with 5s TTL for live data, 24h for historical
- Rate limiting: Built-in delay (1 request/sec to avoid NSE blocks)
- Add `jugaad-data` to `requirements.txt`

### 2.3 Create Dhan Adapter (for future live execution)
- New file: `backend/app/brokers/dhan_adapter.py`
- Use official `dhanhq` SDK (`DhanContext`, `dhanhq` class)
- Implement `BrokerAdapter` interface:
  - `place_market_order()`, `place_limit_order()`, `place_sl_order()`
  - `cancel_order()`, `cancel_all_orders()`
  - `exit_all_positions()`, `get_positions()`, `get_account_balance()`
- Map internal instrument names to Dhan security_ids (use `dhan.fetch_security_list("compact")`)
- Add `dhanhq` to `requirements.txt`

### 2.4 Create Dhan Market Data Service (for future activation)
- New file: `backend/app/data/dhan_market_data.py`
- Methods (using `dhanhq` SDK):
  - `get_ltp(securities)` → `dhan.ticker_data()`
  - `get_quote(securities)` → `dhan.quote_data()` (depth + OI)
  - `get_option_chain(underlying, expiry)` → `dhan.option_chain()`
  - `get_expiry_list(underlying)` → `dhan.expiry_list()`
  - `get_historical_daily(security_id, from_date, to_date)` → `dhan.historical_daily_data()`
  - `get_intraday(security_id, from_date, to_date)` → `dhan.intraday_minute_data()`
- Feature-gated: only activates when `DHAN_CLIENT_ID` + `DHAN_ACCESS_TOKEN` are set

### 2.5 Create Dhan WebSocket Feed (for future activation)
- New file: `backend/app/data/dhan_websocket.py`
- Use `dhanhq.MarketFeed` class (v2 protocol)
- Subscribe modes: Ticker (LTP), Quote (OHLC+OI), Full (depth)
- Auto-reconnect on disconnect
- Push updates to Redis pub/sub

### 2.6 Register Dhan in System
- Add `DHAN_CLIENT_ID`, `DHAN_ACCESS_TOKEN` to `backend/app/core/config.py` (empty defaults)
- Add `"dhan"` to broker_type Literal in `backend/app/schemas/__init__.py`
- Add `"dhan"` to `backend/app/schemas/strategy_config.py`
- Add Dhan to `_select_broker()` in `strategy_worker.py`
- Add Dhan option to frontend broker selector
- Update frontend `DataSource` type: add `'dhan'`, `'nse_live'`

### 2.7 Update Data Worker to Use jugaad-data
- Replace Yahoo fallback with jugaad-data in `backend/app/workers/data_worker.py`
- Priority chain: Kite → Dhan → jugaad-data (for NSE), Delta (for crypto)
- Update Redis cache population with real prices from NSE
- Add India VIX periodic fetch

### 2.8 Update Options Chain Endpoint
- Modify `backend/app/api/endpoints/data_sources.py` (options-chain route):
  - Priority: Redis broker cache → Dhan → jugaad-data → 404
  - Return real OI, IV (compute from premium), Greeks (compute via Black-Scholes)
- Compute IV using Newton-Raphson from option premium + spot + strike + time

**Testing Phase 2:**
- [ ] Unit: jugaad-data adapter — mock NSELive responses, verify parsing
- [ ] Unit: Dhan adapter — patch `DhanHTTP.post/get`, verify all order methods
- [ ] Unit: Dhan market data — mock option chain, historical, LTP responses
- [ ] Unit: IV computation from known premiums → expected IV (within 0.01)
- [ ] Integration: Fetch real NIFTY option chain via jugaad-data (live NSE, no key)
- [ ] Integration: Fetch real historical NIFTY data → feed into backtest
- [ ] Integration: Data worker populates Redis with real prices
- [ ] All Yahoo references removed — grep confirms zero occurrences

---

## Phase 3: Backtest Engine Enhancement
*Parallel with Phase 2 and Phase 5 (Group A). Independent after Phase 1.*

### 3.1 Verify vectorbt Engine Path
- Check `backend/app/engines/` for vectorbt implementation
- Ensure it accepts same strategy_type mapping as backtrader path
- Fix if broken

### 3.2 Implement Missing Strategy Types in Backtrader
- Add to `_STRATEGY_REGISTRY`:
  - `"options_selling"` — simulate short straddle/strangle with defined risk
  - `"momentum"` — ADX + volume-based momentum breakout
  - `"macd"` — MACD crossover with signal line + histogram
- Each as a `bt.Strategy` subclass with configurable params
- File: `backend/app/engines/backtesting_engine.py`

### 3.3 Historical Data Source Routing for Backtest
- Replace `yf.Ticker()` calls with jugaad-data (primary) or Dhan (if configured)
- Fallback chain: Dhan → jugaad-data → user-supplied `body.history`
- Support daily candles (jugaad-data `stock_df`/`index_df`) and derivatives (`derivatives_df`)
- File: `backend/app/api/endpoints/strategies.py` (backtest endpoint)

### 3.4 Backtest Results Visualization (Frontend)
- Verify `BacktestPanel.tsx` renders: equity curve, trade log, summary metrics
- Add: max drawdown chart, win/loss distribution, monthly returns table
- File: `frontend/src/components/BacktestPanel.tsx`

### 3.5 Add Backtest Comparison Feature
- Allow running same config across multiple strategy types → comparison table
- File: `backend/app/api/endpoints/strategies.py` (add comparison endpoint or extend existing)

**Testing Phase 3:**
- [ ] Unit: Each new strategy type (momentum, macd, options_selling) with known OHLCV → expected trades
- [ ] Unit: Historical data routing — jugaad-data returns data, backtest completes
- [ ] Unit: All 8 strategy types backtestable without error
- [ ] Integration: Full pipeline — template config → jugaad-data historical → engine → result with metrics
- [ ] Integration: vectorbt vs backtrader same config → similar results (±5%)
- [ ] Frontend (Vitest): BacktestPanel renders equity curve from mock data

---

## Phase 4: Strategy Rules Engine Enhancement
*Depends on Phase 2 (needs real OI data from jugaad-data). Starts after Phase 2 core (2.2) is done.*

### 4.1 Add VWAP Indicator + Rule
- New file: `backend/app/engines/indicators/vwap.py`
- Compute session VWAP from intraday candles (cumulative volume-weighted price)
- New condition type: `vwap_position`
  - Parameters: `condition` = `above` | `below` | `cross_above` | `cross_below`
- Register in: `backend/app/engines/strategy_rules.py`

### 4.2 Add Opening Range Breakout (ORB) Rule
- New condition type: `orb_break`
- Parameters: `orb_minutes` (15/30/60), `direction` (high_break/low_break/any)
- Logic: Track session open, compute high/low for first N minutes, signal on break with volume confirmation
- Register in: `backend/app/engines/strategy_rules.py`

### 4.3 Add OI-Based Rules
- New condition type: `oi_change`
- Parameters: `condition` = `call_writing` | `put_writing` | `short_covering` | `long_unwinding`
- Logic: Compare current OI vs previous snapshot, correlate with price direction
- Data source: jugaad-data `index_option_chain()` → track OI changes at ATM/±1 strikes
- Register in: `backend/app/engines/strategy_rules.py`

### 4.4 Add PCR (Put-Call Ratio) Rule
- New condition type: `pcr_threshold`
- Parameters: `value`, `operator` (>, <, crosses_above, crosses_below)
- Computed from option chain total put OI / total call OI
- Register in: `backend/app/engines/strategy_rules.py`

### 4.5 Add Multi-Timeframe Trend Filter
- New condition type: `mtf_trend`
- Parameters: `higher_tf` (4H/1D), `alignment` (must_align/filter_only)
- Logic: Compute EMA on higher timeframe, only allow entries aligned with that trend
- Register in: `backend/app/engines/strategy_rules.py`

### 4.6 Add India VIX Filter Rule
- New condition type: `vix_filter`
- Parameters: `max_vix`, `min_vix`, `operator`
- Logic: Block entries when VIX is too high (avoid trend days in range strategies)
- Data source: jugaad-data `all_indices()` → extract VIX value
- Register in: `backend/app/engines/strategy_rules.py`

### 4.7 Update Frontend Config Editor + New Templates
- Add UI controls for all new rule types in `StrategyConfigEditor.tsx`
- Add new strategy templates:
  - **"ORB + VWAP + OI"** — highest-probability combo
  - **"Trend Continuation MTF"** — multi-timeframe EMA alignment
  - **"Expiry Day Momentum"** — ORB + volume + OI on Thursday expiry
  - **"VWAP Pullback"** — trend + VWAP retest + confirmation
- File: `frontend/src/components/StrategyConfigEditor.tsx`
- File: `frontend/src/components/StrategyTemplates.tsx`

**Testing Phase 4:**
- [ ] Unit: VWAP calculation with known intraday data → expected VWAP values
- [ ] Unit: ORB detection with known 15-min candles → correct breakout signal
- [ ] Unit: OI rule evaluation — mock chain with OI shift → correct condition
- [ ] Unit: PCR computation from mock chain → correct ratio
- [ ] Unit: MTF filter — 4H bullish + 15m bearish → entry blocked
- [ ] Unit: VIX filter — VIX=25 with max_vix=20 → entry blocked
- [ ] Unit: Combined rules (VWAP + ORB + OI, AND operator) → signal only when ALL align
- [ ] Integration: Full signal generation with jugaad-data live option chain → correct signal
- [ ] Frontend (Vitest): New rule controls render, templates populate correctly

---

## Phase 5: Kite & Delta Enhancement
*Parallel with Phase 2 and Phase 3 (Group A). Independent after Phase 1.*

### 5.1 Kite WebSocket Streaming (using official pykiteconnect)
- New file: `backend/app/data/kite_websocket.py`
- Use `KiteTicker` from `kiteconnect` SDK
- Subscribe to strategy instruments on activation
- Push ticks to Redis pub/sub for worker consumption
- Replace 15s polling with WebSocket push (when Kite key available)
- Feature-gated: only activates when `KITE_API_KEY` is set
- Mock-test: use `FakeTransport` from conftest (pykiteconnect pattern)

### 5.2 Kite Token Auto-Management
- Kite tokens expire daily — add health monitoring
- On token expiry: pause all live Kite strategies, surface UI warning
- Store encrypted refresh token, auto-regenerate on callback
- File: `backend/app/api/endpoints/kite_postback.py`
- File: `backend/app/brokers/kite_adapter.py`

### 5.3 Fix Kite Options Chain IV Computation
- Current: hardcoded IV=0.20 placeholder in `get_option_chain()`
- Fix: Compute IV via Newton-Raphson from premium + spot + strike + risk-free rate + DTE
- Share IV computation logic with Phase 2.8 (common utility)
- File: `backend/app/brokers/kite_adapter.py` (get_option_chain method)
- Shared file: `backend/app/engines/greeks.py` (if exists, or create)

### 5.4 Delta WebSocket + Crypto Options Chain
- Add WebSocket for real-time orderbook/mark price (using your Delta key)
- Add `get_option_chain()` for BTC/ETH options on Delta
- Wire into data worker for crypto price updates
- File: `backend/app/brokers/delta_adapter.py`

### 5.5 Enhance Kite Adapter with Official SDK
- Refactor `kite_adapter.py` to use `kiteconnect.KiteConnect` class directly
- Use SDK's built-in retry, error classification, and response formatting
- Add `instruments()` call for full instrument list (symbol → token mapping)
- Unit test with `responses` mock library (Zerodha's own test pattern)
- File: `backend/app/brokers/kite_adapter.py`

**Testing Phase 5:**
- [ ] Unit: Kite WebSocket message parsing (use FakeTransport fixture)
- [ ] Unit: Kite adapter all methods — mock HTTP with `responses` library
- [ ] Unit: IV calculation from known option data → expected IV
- [ ] Unit: Delta WebSocket binary message parsing
- [ ] Unit: Delta options chain method with mocked response
- [ ] Integration: Delta WebSocket connects and receives ticks (real key)
- [ ] Integration: Kite token expiry detection → strategies paused

---

## Phase 6: Integration, Production Hardening & Frontend Polish
*Depends on Phases 2, 4, 5. Final integration layer.*

### 6.1 Smart Data Source Router
- New file: `backend/app/data/source_manager.py`
- Routes per instrument class with automatic failover:
  - NSE equity/index live: Dhan WebSocket → Kite WebSocket → jugaad-data polling
  - NSE options chain: Dhan API → jugaad-data → Kite
  - NSE historical: Dhan → jugaad-data
  - Crypto: Delta (sole source)
- Health monitoring per source with auto-failover
- Configurable priority via settings

### 6.2 Eliminate Silent Failures
- Auto mode + missing broker token → WebSocket error event to frontend (not just log)
- Insufficient wallet balance → surface alert with amount needed
- Data source unhealthy → strategy auto-pauses with notification
- File: `backend/app/workers/strategy_worker.py` (all `return "signal"` paths need alerting)
- File: `frontend/src/stores/strategyStore.ts` (handle error events)

### 6.3 India VIX + Market Breadth as Conditions
- Wire VIX from jugaad-data into rules engine (Phase 4.6 makes it a filter)
- Wire advance/decline from jugaad-data `live_index()` response
- Add to pre-trade dashboard display
- File: `backend/app/data/nse_data.py`, `frontend/src/components/MarketTicker.tsx`

### 6.4 Risk Management Hardening
- Fix R-4 gap: Wallet balance race condition with Redis `DECRBY` atomic reservation
- Verify daily SL limit (3 hits → halt) works correctly in strategy_worker
- Verify weekly/monthly drawdown halts trigger and notify user
- Add position-level trailing stop in PaperTradingEngine
- File: `backend/app/workers/strategy_worker.py`
- File: `backend/app/engines/paper_trading.py`

### 6.5 Frontend Polish — Signal Approval UX
- Sound/browser notification for new pending signals (semi-auto mode)
- Signal countdown timer in SignalActionPopup (already exists, verify works)
- Show confidence score, R:R ratio, guiding factors prominently
- File: `frontend/src/components/SignalActionPopup.tsx`

### 6.6 Frontend Polish — Dashboard & Monitoring
- Real-time P&L per strategy (from trade records)
- Live strategy status (active/paused/error) with reason
- Options page: Display live Greeks from jugaad-data chain (replace synthetic)
- Data source health panel: show which sources are active/degraded
- File: `frontend/src/pages/DashboardPage.tsx`
- File: `frontend/src/components/DataSourcePanel.tsx`

### 6.7 Frontend Polish — Strategy Detail Page
- Show signal history with execution status
- Performance metrics: win rate, expectancy, Sharpe, max drawdown
- Equity curve from trade history
- Active position display with live P&L
- File: `frontend/src/pages/StrategyDetailPage.tsx`

**Testing Phase 6:**
- [ ] Integration: Source failover — disable jugaad-data → verify Kite/Dhan takes over
- [ ] Integration: Risk limit hit (3 SL) → strategy auto-pauses → WebSocket notification sent
- [ ] Integration: Silent failure elimination — no broker key + auto mode → error surfaced to UI
- [ ] E2E (Playwright): Create strategy → select auto+paper → generate signal → trade opened → P&L displayed
- [ ] E2E (Playwright): Semi-auto flow → signal popup appears → approve → trade recorded
- [ ] Load test: 10 concurrent paper strategies with jugaad-data feeds → all generate signals
- [ ] Security: No plaintext tokens in API responses or logs

---

## Execution Timeline & Parallel Groups

```
WEEK 1:
  Phase 1 ━━━━━━━━━━━━━━━━━━━━━━━━━━━ (foundation — MUST be sequential)

WEEK 2:
  ┌─ Phase 2 (2.1–2.4) ━━━━━━━━━━━━━━━━ (jugaad-data + Dhan adapter)
  ├─ Phase 3 (3.1–3.5) ━━━━━━━━━━━━━━━━ (backtest engine)           PARALLEL
  └─ Phase 5 (5.1–5.5) ━━━━━━━━━━━━━━━━ (Kite/Delta enhancement)

WEEK 3:
  ┌─ Phase 2 (2.5–2.8) ━━━━━━━━━━━━━━━━ (Dhan WebSocket + data worker)
  └─ Phase 4 (4.1–4.7) ━━━━━━━━━━━━━━━━ (rules engine — needs 2.2 done)  PARALLEL

WEEK 4:
  Phase 6 (6.1–6.7) ━━━━━━━━━━━━━━━━━━━━ (integration + polish)
```

### Dependency Graph
```
Phase 1 ──→ Phase 2 ──→ Phase 4
       ──→ Phase 3       ↓
       ──→ Phase 5 ──→ Phase 6 ←── Phase 4
                   ──→ Phase 6 ←── Phase 2
```

### Parallel Execution Detail

**Group A (after Phase 1 — all independent):**
| Stream | Tasks | Dependencies |
|--------|-------|--------------|
| Stream 1 | Phase 2.1–2.4 (jugaad-data + Dhan core) | None after Phase 1 |
| Stream 2 | Phase 3.1–3.5 (backtest engine) | None after Phase 1 |
| Stream 3 | Phase 5.1–5.5 (Kite/Delta) | None after Phase 1 |

**Group B (after Phase 2 core — needs real data):**
| Stream | Tasks | Dependencies |
|--------|-------|--------------|
| Stream 1 | Phase 2.5–2.8 (Dhan WebSocket, data worker) | Phase 2.1–2.4 |
| Stream 2 | Phase 4.1–4.7 (rules engine) | Phase 2.2 (jugaad-data adapter) |

**Group C (after all above):**
| Stream | Tasks | Dependencies |
|--------|-------|--------------|
| Single | Phase 6.1–6.7 (integration + polish) | Phases 2, 4, 5 all done |

---

## Key Files — Complete Reference

### New Files to Create
| File | Phase | Purpose |
|------|-------|---------|
| `backend/app/data/nse_data.py` | 2.2 | jugaad-data adapter (primary NSE data) |
| `backend/app/data/dhan_market_data.py` | 2.4 | Dhan market data service |
| `backend/app/data/dhan_websocket.py` | 2.5 | Dhan WebSocket live feed |
| `backend/app/data/kite_websocket.py` | 5.1 | Kite WebSocket live feed |
| `backend/app/data/source_manager.py` | 6.1 | Unified data routing with failover |
| `backend/app/brokers/dhan_adapter.py` | 2.3 | Dhan broker (BrokerAdapter impl) |
| `backend/app/engines/indicators/vwap.py` | 4.1 | VWAP computation |
| `backend/tests/unit/test_nse_data.py` | 2.2 | jugaad-data adapter tests |
| `backend/tests/unit/test_dhan_adapter.py` | 2.3 | Dhan adapter tests |
| `backend/tests/unit/test_dhan_market_data.py` | 2.4 | Dhan market data tests |
| `backend/tests/unit/test_vwap.py` | 4.1 | VWAP indicator tests |
| `backend/tests/unit/test_new_rules.py` | 4.2–4.6 | New rule type tests |

### Files to Modify
| File | Phases | Changes |
|------|--------|---------|
| `frontend/src/components/StrategyCreateModal.tsx` | 1.1, 2.6 | Decouple mode/wallet, add Dhan |
| `frontend/src/components/StrategyTemplates.tsx` | 1.4, 4.7 | Fix names, add new templates |
| `frontend/src/components/StrategyConfigEditor.tsx` | 1.5, 4.7 | Show strategy_type, add rule controls |
| `frontend/src/components/BacktestPanel.tsx` | 3.4 | Add drawdown chart, monthly returns |
| `frontend/src/components/SignalActionPopup.tsx` | 6.5 | Sound notification, UX polish |
| `frontend/src/components/DataSourcePanel.tsx` | 2.6, 6.6 | Replace Yahoo with Dhan/NSE |
| `frontend/src/components/MarketTicker.tsx` | 6.3 | India VIX + breadth display |
| `frontend/src/pages/DashboardPage.tsx` | 6.6 | Live P&L, strategy status |
| `frontend/src/pages/StrategyDetailPage.tsx` | 6.7 | Signal history, performance |
| `frontend/src/stores/strategyStore.ts` | 6.2 | Handle error events from WebSocket |
| `frontend/src/types/index.ts` | 2.6 | Update DataSource type |
| `backend/app/engines/backtesting_engine.py` | 1.2, 1.3, 3.2 | Fix registry, add strategies |
| `backend/app/engines/strategy_rules.py` | 4.1–4.6 | Add VWAP, ORB, OI, PCR, MTF, VIX rules |
| `backend/app/engines/paper_trading.py` | 6.4 | Add trailing stop |
| `backend/app/workers/strategy_worker.py` | 1.6, 2.6, 6.2, 6.4 | Manual mode, Dhan routing, error surfacing, risk |
| `backend/app/workers/data_worker.py` | 2.7 | Replace Yahoo with jugaad-data |
| `backend/app/api/endpoints/strategies.py` | 1.3, 1.7, 3.3 | Fix backtest, data routing |
| `backend/app/api/endpoints/data_sources.py` | 2.1, 2.8 | Remove Yahoo, update chain endpoint |
| `backend/app/brokers/kite_adapter.py` | 5.2, 5.3, 5.5 | WebSocket, IV fix, SDK refactor |
| `backend/app/brokers/delta_adapter.py` | 5.4 | WebSocket, crypto options |
| `backend/app/core/config.py` | 2.6 | Add Dhan credentials, remove use_yfinance |
| `backend/app/schemas/__init__.py` | 2.6 | Add "dhan" to broker_type |
| `backend/app/schemas/strategy_config.py` | 2.6 | Add "dhan" to broker_type |
| `backend/requirements.txt` | 2.1, 2.2, 2.3 | Remove yfinance, add jugaad-data, dhanhq |

### Files to Delete
| File | Phase | Reason |
|------|-------|--------|
| `backend/app/data/yahoo_finance.py` | 2.1 | Replaced by jugaad-data |
| `backend/tests/unit/test_yahoo_finance.py` | 2.1 | No longer relevant |
| `backend/tests/integration/test_yahoo_finance_live.py` | 2.1 | No longer relevant |
| `trading-bot/yahoo_finance_synthetic.md` | 2.1 | Document for removed feature |

---

## Verification Checkpoints

### After Phase 1 (end of Week 1):
- [ ] All 6 mode+wallet combos creatable and toggleable
- [ ] Backtest succeeds for all 4 existing templates
- [ ] Manual mode ≠ Semi-auto (no signal generation)
- [ ] 37 existing unit tests pass
- [ ] Frontend renders correctly with no console errors

### After Group A (end of Week 2):
- [ ] Yahoo Finance completely removed (zero references)
- [ ] jugaad-data fetches real NIFTY prices and option chain
- [ ] Backtest works with jugaad-data historical data
- [ ] All 8 strategy types backtestable (3 existing + 3 new + 2 aliases)
- [ ] Dhan adapter fully mock-tested (ready for real key)
- [ ] Kite adapter refactored with official SDK, mock-tested
- [ ] Delta WebSocket connects with real key

### After Group B (end of Week 3):
- [ ] VWAP, ORB, OI, PCR, MTF, VIX rules all functional
- [ ] Combined rule (ORB + VWAP + OI) generates signal only when all align
- [ ] New templates (ORB+VWAP+OI, Trend Continuation, etc.) work end-to-end
- [ ] Data worker serves real NSE prices continuously
- [ ] Dhan WebSocket code ready (activates when key provided)

### After Phase 6 (end of Week 4):
- [ ] Source failover works seamlessly
- [ ] Risk limits halt strategies and notify user
- [ ] Full E2E: auto+paper strategy → signal → trade → P&L
- [ ] Full E2E: semi-auto → signal popup → approve → trade
- [ ] No silent failures anywhere
- [ ] Dashboard shows live strategy performance
- [ ] Options page shows real Greeks from NSE chain

---

## Decisions & Scope

| Decision | Rationale |
|---|---|
| jugaad-data = primary runtime data | Free, no auth, real NSE data, unblocks everything |
| Dhan/Kite adapters built with mocks | Production-ready code, zero-effort activation when keys available |
| Yahoo = deleted entirely | Legal risk, symbol mapping divergence, no NSE F&O support |
| Official SDKs for Kite/Dhan | Well-tested, maintained, MIT licensed, proper error handling |
| Manual mode = no signal generation | Clear differentiation from semi-auto |
| Templates use canonical names ("NIFTY" not "NIFTY50") | Single source of truth for instrument names |
| IV computed from option premium | Both jugaad-data chain and Kite chain lack computed IV |

### In Scope
- All 6 mode+wallet combinations working
- Full backtesting with real historical data
- 8 strategy types (ema_cross, rsi, breakout, options_selling, momentum, macd + aliases)
- 6 new rule types (VWAP, ORB, OI, PCR, MTF, VIX)
- 8 strategy templates (4 existing fixed + 4 new)
- Real NSE option chain with OI (via jugaad-data)
- Dhan + Kite adapters (mock-tested, production-ready)
- Delta enhancement (live key available)
- Signal approval workflow (semi-auto)
- Paper trading in all modes
- Risk management (SL limits, drawdown halts)
- Frontend polish (notifications, P&L, performance)

### Excluded from Scope
- Multi-user concurrent live trading (single-user focus)
- TLS/HTTPS setup (infrastructure, not app code)
- Telegram notification integration (already partial, lower priority)
- Mobile responsive design
- Advanced multi-leg options strategies execution (builder exists, not priority)
