# Trading Bot — Combined Plan & Execution Plan (20 May 2026)

## Origin
Code-level review of the entire application (not documentation) revealed ARCHITECTURE.md is heavily outdated, and the application has critical functional gaps: NIFTY price data failures due to a broken fallback chain, non-functional backtesting due to dual-engine confusion, incomplete options chain display, missing lot-size in signals, no screener, and mixed-market UX.

---

# PART A — PLAN (What & Why)

## Phase 1: Fix NIFTY Price Data Error — CRITICAL (user concern #12)

### Root Cause (from code)
- `strategy_worker.py` ~line 360 reads `price:NIFTY:latest` from Redis → returns None → error.
- `data_worker.py` `refresh_price_cache()` calls `source_manager.get_realtime_price(instrument)`.
- `source_manager.py` `get_realtime_price()` fallback order: Dhan → Kite → NSE Live (jugaad-data).
- **Bug**: `_kite_realtime()` in `source_manager.py` calls `KiteAdapter().get_quotes([instrument])` — **`KiteAdapter` has NO `get_quotes()` method** (only `get_ltp(instrument)`). The Kite fallback silently crashes.
- If Dhan is not configured (`dhan_client_id` empty → `_dhan_available = False`), AND Kite fallback crashes, only NSE Live remains.
- NSE Live `get_realtime_price()` is rate-limited at 1 req/sec, caches for 5s, and can fail if NSE blocks requests.
- **Net result**: if Dhan not configured and Kite creds missing → NIFTY price never populates in Redis → every strategy on NIFTY errors out.

### Steps
| # | Action | File |
|---|--------|------|
| 1 | Fix `_kite_realtime()` → call `get_ltp(instrument)` instead of non-existent `get_quotes()` | `backend/app/data/source_manager.py` |
| 2 | Verify `refresh_price_cache()` exception handling doesn't swallow the NSE Live fallback | `backend/app/workers/data_worker.py` |
| 3 | Add pre-flight check on strategy activation — verify at least one source can serve the instrument | `backend/app/workers/strategy_worker.py` |
| 4 | Improve error message to include which sources were tried and why each failed | `backend/app/workers/strategy_worker.py` |

---

## Phase 2: Backtrader Removal & Backtesting Fix (user concerns #4, #6)

### Current State (from code)
- `backtesting_engine.py` (~550 lines): imports `backtrader as bt`, 6 strategies as bt.Strategy subclasses.
- `vectorbt_engine.py` (~610 lines): pure numpy/pandas, same 6 strategies, same `BacktestResult` dataclass, same `run()` signature — verified drop-in replacement.
- `strategies.py` endpoint: `BacktestRequest.backtest_engine` defaults to `"backtrader"` → always selects the old engine.
- `engines/__init__.py`: lazy-imports BacktestEngine with try/except.
- `requirements.txt`: both `backtrader==1.9.78.123` AND `vectorbt==0.26.2` present.
- VectorbtEngine imports `BacktestResult` FROM `backtesting_engine.py` — circular dependency if deleted naively.

### Steps
| # | Action | File |
|---|--------|------|
| 5 | Move `BacktestResult` dataclass to `engines/__init__.py` or new `engines/types.py` | `backend/app/engines/` |
| 6 | Delete `backtesting_engine.py` | `backend/app/engines/backtesting_engine.py` (DELETE) |
| 7 | Remove `backtrader==1.9.78.123` from requirements | `backend/requirements.txt` |
| 8 | Remove BacktestEngine lazy import, export only VectorbtEngine | `backend/app/engines/__init__.py` |
| 9 | Remove engine selection logic, always use VectorbtEngine; change schema default | `backend/app/api/endpoints/strategies.py` |
| 10 | Change BacktestRequest.backtest_engine default to `"vectorbt"` | `backend/app/schemas/__init__.py` |
| 11 | Delete backtrader test files (vectorbt equivalents exist) | `backend/tests/unit/test_backtesting_engine.py`, `test_phase3_backtest_engine.py` (DELETE) |
| 12 | End-to-end verification — backtest via UI with default settings | — |

---

## Phase 3: ARCHITECTURE.md Update (user concerns #1, #2, #3)

### Key Discrepancies (code vs doc)
| Area | Code | ARCHITECTURE.md |
|------|------|-----------------|
| Brokers | 3: Kite, Delta, **Dhan** | Only Kite + Delta |
| Data sources | 4: Dhan, Kite, NSE Live, Delta | Not documented |
| NSE Live | `nse_data.py` via `jugaad-data`, shown as "NSE Live" in frontend | Not mentioned |
| Backtrader | In `requirements.txt`, installed in Docker | "Local test env only — not in Docker" |
| Component Map | Missing 15+ files | Stale tree |
| Frontend pages | 10 routes | Lists 5 |
| Env vars | Missing DHAN_CLIENT_ID, DHAN_ACCESS_TOKEN, etc. | Incomplete |

### Steps
| # | Action | File |
|---|--------|------|
| 13 | Rewrite Section 2 (Component Map) to match actual file tree | `ARCHITECTURE.md` |
| 14 | Add Dhan as broker + data source, document NSE Live in Section 3 | `ARCHITECTURE.md` |
| 15 | Update Section 4 communication diagram — add Dhan and NSE Live | `ARCHITECTURE.md` |
| 16 | Add DataSourceManager failover chain documentation | `ARCHITECTURE.md` |
| 17 | Update Section 8 env vars — add all missing variables | `ARCHITECTURE.md` |
| 18 | Remove backtrader from dependency table, update vectorbt entry | `ARCHITECTURE.md` |
| 19 | Update Redis key naming patterns | `ARCHITECTURE.md` |

---

## Phase 4: Options Chain Completeness (user concerns #7, #8)

### What's computed but hidden in the frontend
| Data | Backend | Frontend |
|------|---------|----------|
| Gamma | ✅ Computed | ❌ Hidden |
| Vega | ✅ Computed | ❌ Hidden |
| Rho | ✅ Computed | ❌ Hidden |
| IV | ✅ Computed | ❌ Hidden |
| Volume | ✅ From NSE Live | ❌ Hidden |
| OI Change | ✅ From NSE Live (`change_oi`) | ❌ Hidden |
| Bid/Ask | ✅ From NSE Live | ❌ Hidden |
| Intrinsic/Time Value | ✅ Computed | ❌ Hidden |
| Expiry selector | ✅ `DhanMarketData.get_expiry_list()` exists | ❌ No UI |
| ITM/OTM labels | ATM identified only | ❌ Not labeled |
| PCR | ✅ `pcr_signal()` in `max_pain.py` | ❌ Hidden |

### Steps
| # | Action | File |
|---|--------|------|
| 20 | Add Gamma, Vega, IV, Volume, OI Chg, Bid, Ask columns to frontend | `frontend/src/components/OptionsChainPanel.tsx` |
| 21 | Create expiry list API endpoint; add expiry dropdown to frontend | Options API endpoint + `frontend/src/pages/OptionsPage.tsx` |
| 22 | Add ITM/OTM/ATM `moneyness` field in API response per strike | Options API endpoint |
| 23 | Pass through `change_oi` from NSE Live; store previous OI for Dhan | Options API endpoint |
| 24 | Pass through `volume`, `bid`, `ask` from data sources | Options API endpoint |
| 25 | Display IV, Intrinsic Value, Time Value, LTP in frontend | `frontend/src/components/OptionsChainPanel.tsx` |
| 26 | Compute and display aggregate PCR in options page header | `frontend/src/pages/OptionsPage.tsx` |
| 27 | Compute Breakeven % per option: `(premium / strike) × 100` | Options API endpoint |
| 28 | Add OI in Lots column (OI ÷ lot_size from registry) — needs Phase 7 `lot_size` | `frontend/src/components/OptionsChainPanel.tsx` |
| 29 | Verify max pain calculation accuracy vs real NSE data | `backend/app/engines/max_pain.py` |
| 30 | Add POP for single-leg options (delta approximation) | Options API endpoint |

---

## Phase 5: Signal Enhancement & Lot Size (user concern #10)

### Current State (from code)
- `TradeSignal` dataclass has NO quantity field.
- `Signal` DB model has `confidence_score` and `guiding_factors` — always NULL, never populated.
- Quantity computed ONLY at execution time in `strategy_worker.py`.
- `SignalActionPopup.tsx` lot size defaults to 1; confidence meter always empty.

### Steps
| # | Action | File |
|---|--------|------|
| 31 | Compute position sizing at signal creation time (before DB insert) | `backend/app/workers/strategy_worker.py` |
| 32 | Add `suggested_quantity`, `position_value`, `kelly_fraction`, `vix_multiplier` to `TradeSignal` | `backend/app/engines/signal_engine.py` |
| 33 | Implement confidence scoring (0–100) from indicator alignment, VIX, R:R | `backend/app/workers/strategy_worker.py` |
| 34 | Populate `guiding_factors` list (e.g. `["ema_bullish_cross", "rsi_oversold_28"]`) | `backend/app/workers/strategy_worker.py` |
| 35 | Pre-populate lot size in SignalActionPopup with `signal.suggested_quantity` | `frontend/src/components/SignalActionPopup.tsx` |
| 36 | Display Kelly details (fraction, VIX multiplier, position value) in popup | `frontend/src/components/SignalActionPopup.tsx` |

---

## Phase 6: Market Separation (user concern #9)

### Steps
| # | Action | File |
|---|--------|------|
| 37 | Add "All \| India Markets \| Crypto" filter tabs to StrategyDashboard | `frontend/src/components/StrategyDashboard.tsx` |
| 38 | Remove crypto instruments (BTCUSDT, ETHUSDT) from Options page dropdown | `frontend/src/pages/OptionsPage.tsx` |
| 39 | Add crypto strategy templates | `frontend/src/components/StrategyTemplates.tsx` |

---

## Phase 7: Instrument Registry Enhancement (user concern #5)

### Why some instruments can't produce option chains (from code)
- `nse_data.py` `_OPTION_CHAIN_MAP` has only 3 entries: NIFTY, BANKNIFTY, FINNIFTY.
- `dhan_market_data.py` `_SECURITY_MAP` has only 8 entries.
- Result: MIDCPNIFTY, SENSEX, RELIANCE, and 40+ other equities cannot produce option chains unless Kite is configured.

### Steps
| # | Action | File |
|---|--------|------|
| 40 | Expand `_OPTION_CHAIN_MAP` — add MIDCPNIFTY, NIFTYNXT50, stock F&O support | `backend/app/data/nse_data.py` |
| 41 | Expand `_SECURITY_MAP` — add all F&O equities, or implement dynamic lookup via `dhan.fetch_security_list('compact')` | `backend/app/data/dhan_market_data.py`, `backend/app/brokers/dhan_adapter.py` |
| 42 | Add `has_options` flag to instrument registry entries | `backend/app/data/instrument_registry.py` |
| 43 | Add `lot_size` field to instrument registry entries | `backend/app/data/instrument_registry.py` |
| 44 | Add live instrument search endpoint (query Dhan API for unlisted instruments) | `backend/app/api/endpoints/instruments.py` |
| 45 | Show "Options not available" feedback when non-F&O instrument selected | `frontend/src/pages/OptionsPage.tsx` |

---

## Phase 8: India Market Screener — New Feature (user concern #11)

No screener code exists. Build from scratch.

### Steps
| # | Action | File |
|---|--------|------|
| 46 | Create screener engine (filters: volume spike, OI buildup, RSI extreme, PCR extreme, near S/R) | `backend/app/engines/screener.py` (NEW) |
| 47 | Create screener API endpoint: `GET /screener/scan` | `backend/app/api/endpoints/screener.py` (NEW) |
| 48 | Create screener frontend page with filter panel + ranked results table | `frontend/src/pages/ScreenerPage.tsx` (NEW) |
| 49 | Register screener in router and App.tsx | `backend/app/api/router.py`, `frontend/src/App.tsx` |

---

## Verification Plan

| Phase | Test |
|-------|------|
| 1 | NSE Live only (no Dhan/Kite) → activate NIFTY strategy → `price:NIFTY:latest` in Redis within 30s → strategy runs |
| 2 | `pytest test_vectorbt_engine.py test_phase3_vectorbt_engine.py` pass. UI backtest completes. `pip show backtrader` → not found |
| 3 | ARCHITECTURE.md mentions all 4 data sources, 10 routes, all env vars |
| 4 | Options page: all Greek columns visible, expiry dropdown, ATM/ITM/OTM labels, max pain correct |
| 5 | Semi-auto signal shows suggested_quantity > 1, confidence 0–100, guiding factors |
| 6 | Dashboard tabs filter India vs Crypto. Options page has no crypto instruments |
| 7 | Non-registry instrument searchable via Dhan. Non-F&O → "no options" message |
| 8 | `/screener` page, OI buildup filter → ranked instruments |

---

## Decisions

- **Backtrader: hard delete** — VectorbtEngine verified as drop-in for all 6 strategies.
- **NSE Live: keep** — free zero-config fallback; fix its reliability.
- **Kite `get_quotes()` bug: fix first** — root cause of NIFTY error.
- **Dhan security maps: expand** — 8–10 hardcoded entries is insufficient for 47+ equities.
- **Confidence scoring: new logic** — weighted formula; calibrate later.
- **Screener: entirely new** — no existing code to build on.

## Excluded from Scope

- Delta Exchange crypto option chains (different product structure)
- Mobile responsive design
- Broker credential management UI changes
- Celery/Redis infrastructure changes
- Alembic migration changes

---
---

# PART B — EXECUTION PLAN (How & When)

## Dependency Graph

```
Phase 1 ─────────────────────────────────┐
  (Fix NIFTY price data)                 │
                                         ├──► Phase 2 (Backtrader removal)
                                         │      Step 12 needs price data working
                                         │
                                         ├──► Phase 5 (Signal lot size)
                                         │      Signals need price data flowing
                                         │
                                         └──► Phase 8 (Screener)
                                                Screener fetches prices via same chain

Phase 2 ─────────────────────────────────┐
  (Backtrader removal)                   │
                                         └──► Phase 3 (ARCHITECTURE.md)
                                                Doc must reflect backtrader removal

Phase 7 ─────────────────────────────────┐
  (Instrument registry enhancement)      │
                                         ├──► Phase 4 step 28 (OI in Lots needs lot_size)
                                         │
                                         └──► Phase 8 (Screener)
                                                Screener scans instruments from registry
                                                needs has_options flag to filter F&O

Phase 4 ─────────────────────────────────┐
  (Options chain completeness)           │
                                         └──► Phase 8 (Screener)
                                                Screener uses OI/volume/Greeks data
                                                from the same chain pipeline

Phase 6 ─────────────────────────────────── (Independent — frontend-only)
  (Market separation)
```

### Concise Dependency Summary

| Phase | Depends On | Reason |
|-------|-----------|--------|
| **1** | — | No dependencies. Root-cause fix. Start here. |
| **2** | **1** | Step 12 (end-to-end backtest verification) needs price data working |
| **3** | **1, 2** | Must document the final state after code fixes (backtrader gone, data sources fixed) |
| **4** | **7** (partial) | Step 28 (OI in Lots) needs `lot_size` from registry. All other steps are independent. |
| **5** | **1** | Signals require price data flowing correctly to generate |
| **6** | — | Pure frontend filtering. No backend dependencies. |
| **7** | — | Backend data layer expansion. No dependencies. |
| **8** | **1, 4, 7** | Screener needs: price data (P1), options/OI data pipeline (P4), F&O instrument list with `has_options` (P7) |

---

## Execution Waves

### Wave 1 — Foundation Fixes (can all start in parallel)

```
┌─────────────────────────────────────────────────────────────────────┐
│  WAVE 1 — Start simultaneously, no interdependencies               │
│                                                                     │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐  │
│  │  Phase 1          │  │  Phase 6          │  │  Phase 7          │ │
│  │  NIFTY price fix  │  │  Market separation│  │  Registry expand  │ │
│  │  (Steps 1–4)      │  │  (Steps 37–39)    │  │  (Steps 40–45)    │ │
│  │                    │  │                    │  │                    ││
│  │  Files:            │  │  Files:            │  │  Files:            ││
│  │  source_manager.py │  │  StrategyDash.tsx  │  │  instrument_reg.py││
│  │  data_worker.py    │  │  OptionsPage.tsx   │  │  nse_data.py      ││
│  │  strategy_worker.py│  │  StrategyTempl.tsx │  │  dhan_market.py   ││
│  │                    │  │                    │  │  dhan_adapter.py   ││
│  │  Est: Backend only │  │  Est: Frontend only│  │  instruments.py   ││
│  │  No file overlap   │  │  No file overlap   │  │  OptionsPage.tsx  ││
│  └──────────────────┘  └──────────────────┘  └──────────────────┘  │
│                                                                     │
│  ⚠ Phase 7 touches OptionsPage.tsx. Phase 6 also touches it.       │
│    Coordinate: Phase 6 changes dropdown filter, Phase 7 adds       │
│    "no options" feedback — different sections, can merge cleanly.   │
└─────────────────────────────────────────────────────────────────────┘
```

**No file conflicts in Wave 1** except `OptionsPage.tsx` shared between Phase 6 (remove crypto from dropdown) and Phase 7 (add "no options" feedback). These touch different code sections and can be merged.

---

### Wave 2 — Depends on Wave 1 completion

```
┌─────────────────────────────────────────────────────────────────────┐
│  WAVE 2 — Start after Wave 1 completes                             │
│  Phase 2 needs Phase 1. Phase 5 needs Phase 1.                     │
│  Phase 4 needs Phase 7 (lot_size). These can run in parallel.      │
│                                                                     │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐  │
│  │  Phase 2          │  │  Phase 4          │  │  Phase 5          │ │
│  │  Backtrader       │  │  Options chain    │  │  Signal lot size  │ │
│  │  removal          │  │  completeness     │  │  & confidence     │ │
│  │  (Steps 5–12)     │  │  (Steps 20–30)    │  │  (Steps 31–36)    │ │
│  │                    │  │                    │  │                    ││
│  │  Files:            │  │  Files:            │  │  Files:            ││
│  │  backtesting_eng.  │  │  OptionsChainPanel │  │  signal_engine.py ││
│  │  vectorbt_engine.  │  │  OptionsPage.tsx   │  │  kelly_sizer.py   ││
│  │  engines/__init__  │  │  options endpoint  │  │  strategy_worker  ││
│  │  strategies.py     │  │  max_pain.py       │  │  SignalAction.tsx ││
│  │  schemas/__init__  │  │  instrument_reg*   │  │                    ││
│  │  requirements.txt  │  │                    │  │                    ││
│  │  test files (DEL)  │  │                    │  │                    ││
│  └──────────────────┘  └──────────────────┘  └──────────────────┘  │
│                                                                     │
│  ⚠ Phase 5 touches strategy_worker.py — Phase 1 also touched it.  │
│    Phase 1 changes error messages. Phase 5 adds sizing logic.      │
│    Different sections — safe to apply sequentially.                 │
│                                                                     │
│  ⚠ Phase 4 step 28 reads lot_size from instrument_registry.py     │
│    which Phase 7 added. Verify registry changes are present.       │
└─────────────────────────────────────────────────────────────────────┘
```

**File conflicts in Wave 2:**
- `strategy_worker.py`: Phase 1 (error message) and Phase 5 (sizing logic) — different sections, sequential application safe.
- `OptionsPage.tsx`: Phase 4 (expiry selector) and Phase 6/7 (dropdown changes) — merged from Wave 1.
- `instrument_registry.py`: Phase 4 (reads lot_size) and Phase 7 (adds lot_size) — Phase 7 must complete first for step 28.

---

### Wave 3 — Final phases

```
┌─────────────────────────────────────────────────────────────────────┐
│  WAVE 3 — After Waves 1 & 2                                        │
│                                                                     │
│  ┌────────────────────────────┐  ┌──────────────────────────────┐  │
│  │  Phase 3                    │  │  Phase 8                      │ │
│  │  ARCHITECTURE.md update     │  │  India Market Screener        │ │
│  │  (Steps 13–19)              │  │  (Steps 46–49)                │ │
│  │                              │  │                                ││
│  │  Depends on: P1, P2          │  │  Depends on: P1, P4, P7       ││
│  │  Must reflect final state    │  │  Needs: price data, options   ││
│  │  of code after all fixes     │  │  pipeline, F&O instrument     ││
│  │                              │  │  list with has_options flag    ││
│  │  Files:                      │  │                                ││
│  │  ARCHITECTURE.md             │  │  Files (NEW):                  ││
│  │                              │  │  screener.py                   ││
│  │                              │  │  screener endpoint             ││
│  │                              │  │  ScreenerPage.tsx              ││
│  │                              │  │                                ││
│  │                              │  │  Files (MODIFY):               ││
│  │                              │  │  router.py, App.tsx            ││
│  └────────────────────────────┘  └──────────────────────────────┘  │
│                                                                     │
│  Phase 3 and Phase 8 have NO file overlap — can run in parallel.   │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Execution Timeline (Sequential within waves, parallel across columns)

```
TIME ──────────────────────────────────────────────────────────────────►

WAVE 1 (parallel — no interdependencies)
├── Phase 1: Fix NIFTY price data ·········· 3 files, ~50 lines changed
├── Phase 6: Market separation ············· 3 files, ~80 lines changed (frontend)
└── Phase 7: Registry enhancement ·········· 6 files, ~200 lines changed
    │
    ▼ (all Wave 1 complete)
WAVE 2 (parallel — all depend on Wave 1)
├── Phase 2: Backtrader removal ············ 8 files, 2 deleted, ~100 lines changed
├── Phase 4: Options chain completeness ···· 5 files, ~300 lines changed
└── Phase 5: Signal enhancement ············ 4 files, ~150 lines changed
    │
    ▼ (all Wave 2 complete)
WAVE 3 (parallel — depend on Waves 1+2)
├── Phase 3: ARCHITECTURE.md update ········ 1 file, ~400 lines rewritten
└── Phase 8: Screener (new feature) ········ 5 files, ~600 lines new code
```

---

## Execution Checklist

### Wave 1 — Start immediately (parallel)

- [ ] **Phase 1 — Fix NIFTY price data** (CRITICAL — unblocks everything)
  - [ ] Step 1: Fix `source_manager.py` `_kite_realtime()` → `get_ltp()`
  - [ ] Step 2: Verify `data_worker.py` fallback chain
  - [ ] Step 3: Add pre-flight source check on strategy activation
  - [ ] Step 4: Improve error message with source diagnostics
  - [ ] **Verify**: NSE Live only → NIFTY strategy runs without error

- [ ] **Phase 6 — Market separation** (frontend only, no blockers)
  - [ ] Step 37: Add market filter tabs to StrategyDashboard
  - [ ] Step 38: Remove crypto from Options page dropdown
  - [ ] Step 39: Add crypto strategy templates
  - [ ] **Verify**: Dashboard tabs filter correctly

- [ ] **Phase 7 — Instrument registry enhancement** (backend data layer, no blockers)
  - [ ] Step 40: Expand `_OPTION_CHAIN_MAP` in `nse_data.py`
  - [ ] Step 41: Expand `_SECURITY_MAP` in `dhan_market_data.py` and `dhan_adapter.py`
  - [ ] Step 42: Add `has_options` flag to registry
  - [ ] Step 43: Add `lot_size` field to registry
  - [ ] Step 44: Add live instrument search endpoint
  - [ ] Step 45: Show "no options" feedback on Options page
  - [ ] **Verify**: MIDCPNIFTY option chain loads; non-F&O shows message

---

### Wave 2 — After Wave 1 (parallel)

- [ ] **Phase 2 — Backtrader removal** (depends on Phase 1)
  - [ ] Step 5: Extract `BacktestResult` to `engines/types.py`
  - [ ] Step 6: Delete `backtesting_engine.py`
  - [ ] Step 7: Remove `backtrader` from `requirements.txt`
  - [ ] Step 8: Update `engines/__init__.py`
  - [ ] Step 9: Simplify `strategies.py` to VectorbtEngine only
  - [ ] Step 10: Update schema default
  - [ ] Step 11: Delete backtrader test files
  - [ ] Step 12: End-to-end backtest via UI
  - [ ] **Verify**: Tests pass, UI backtest works, `import backtrader` fails in Docker

- [ ] **Phase 4 — Options chain completeness** (depends on Phase 7 for step 28)
  - [ ] Step 20: Add Gamma, Vega, IV columns to OptionsChainPanel
  - [ ] Step 21: Create expiry list API + frontend dropdown
  - [ ] Step 22: Add ITM/OTM `moneyness` field
  - [ ] Step 23: Pass through OI Change data
  - [ ] Step 24: Pass through Volume, Bid, Ask
  - [ ] Step 25: Display IV, Intrinsic/Time Value, LTP
  - [ ] Step 26: Add aggregate PCR display
  - [ ] Step 27: Compute Breakeven %
  - [ ] Step 28: Add OI in Lots (uses `lot_size` from Phase 7)
  - [ ] Step 29: Verify max pain accuracy
  - [ ] Step 30: Add single-leg POP
  - [ ] **Verify**: All columns visible, expiry switch works, labels correct

- [ ] **Phase 5 — Signal enhancement & lot size** (depends on Phase 1)
  - [ ] Step 31: Compute sizing at signal creation time
  - [ ] Step 32: Add fields to TradeSignal dataclass
  - [ ] Step 33: Implement confidence scoring (0–100)
  - [ ] Step 34: Populate guiding_factors list
  - [ ] Step 35: Pre-populate lot size in SignalActionPopup
  - [ ] Step 36: Display Kelly details in popup
  - [ ] **Verify**: Signal shows quantity > 1, confidence score, guiding factors

---

### Wave 3 — After Waves 1+2 (parallel)

- [ ] **Phase 3 — ARCHITECTURE.md update** (depends on Phase 1, 2)
  - [ ] Step 13: Rewrite Component Map
  - [ ] Step 14: Add Dhan + NSE Live to services
  - [ ] Step 15: Update communication diagram
  - [ ] Step 16: Document DataSourceManager failover
  - [ ] Step 17: Update env vars table
  - [ ] Step 18: Remove backtrader from dependency table
  - [ ] Step 19: Update Redis key patterns
  - [ ] **Verify**: Doc matches code reality

- [ ] **Phase 8 — India Market Screener** (depends on Phase 1, 4, 7)
  - [ ] Step 46: Create screener engine
  - [ ] Step 47: Create screener API endpoint
  - [ ] Step 48: Create screener frontend page
  - [ ] Step 49: Register routes
  - [ ] **Verify**: `/screener` loads, OI buildup filter returns results

---

## File Conflict Matrix

Files touched by multiple phases (must be applied sequentially, not in parallel):

| File | Phases | Conflict Risk | Resolution |
|------|--------|---------------|------------|
| `strategy_worker.py` | 1, 5 | Low | Different sections: P1 = error msg (~line 360), P5 = sizing logic (~line 550). Apply P1 first. |
| `OptionsPage.tsx` | 4, 6, 7 | Medium | P6 = dropdown filter, P7 = "no options" msg, P4 = expiry selector. All different sections. Apply P6+P7 in Wave 1, P4 in Wave 2. |
| `instrument_registry.py` | 4, 7 | Low | P7 adds `has_options`+`lot_size` fields (Wave 1). P4 reads them (Wave 2). No conflict — sequential by wave. |
| `engines/__init__.py` | 2 | None | Only Phase 2 modifies. |
| `App.tsx` | 8 | None | Only Phase 8 modifies (adds `/screener` route). |
| `router.py` | 8 | None | Only Phase 8 modifies. |

---

## Risk Register

| Risk | Impact | Mitigation |
|------|--------|------------|
| NSE Live (jugaad-data) blocks requests during market hours | Phase 1 fix incomplete — NIFTY still fails | Ensure Dhan or Kite is configured as primary; NSE Live is last resort |
| Removing backtrader breaks existing saved backtest configs in DB | Users with `backtest_engine: "backtrader"` in saved strategies lose backtest history | API ignores engine field and always uses vectorbt — backward compatible |
| Dhan security map expansion misses some instruments | Option chain still fails for unmapped instruments | Implement dynamic lookup via `dhan.fetch_security_list('compact')` as fallback |
| Screener rate-limits data sources during market hours | Scanning 47+ instruments at 1 req/sec = 47 seconds per scan | Batch Dhan quotes (supports multi-instrument); cache results for 60s |
| Confidence scoring formula produces unintuitive scores | Users don't trust the number | Start conservative (narrow 40–70 range), calibrate with historical data |
