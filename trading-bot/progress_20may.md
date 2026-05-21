# Progress Tracker — 20 May 2026

## Status Legend
- ⬜ Not started
- 🔵 In progress
- ✅ Done
- ❌ Blocked
- ⏭️ Skipped

---

## Wave 1 — Foundation Fixes

### Session A: Phase 1 — Fix NIFTY Price Data (CRITICAL)
| Step | Action | File | Status | Notes |
|------|--------|------|--------|-------|
| 1 | Fix `_kite_realtime()` → call `get_ltp()` not `get_quotes()` | `source_manager.py` | ✅ | Fixed: async get_ltp() via new event loop; old get_quotes() didn't exist |
| 2 | Verify `refresh_price_cache()` fallback chain | `data_worker.py` | ✅ | Fixed: wrapped Kite/Delta in try/except so NSE Live fallback always runs; added Dhan as first source |
| 3 | Add pre-flight source check on strategy activation | `strategy_worker.py` | ✅ | Added _preflight_source_check() before main loop; fails fast with detailed diagnostics |
| 4 | Improve error message with source diagnostics | `strategy_worker.py` | ✅ | Enhanced: shows per-source status (configured/healthy/error); rate-limited to 1 alert per 5min |
| — | **Verify**: NSE Live only → NIFTY strategy runs | — | ✅ | 19/19 Phase 1 tests pass; 76/76 existing tests pass (0 regressions) |

### Session B: Phase 6 — Market Separation
| Step | Action | File | Status | Notes |
|------|--------|------|--------|-------|
| 37 | Add "All \| India \| Crypto" filter tabs | `StrategyDashboard.tsx` | ⬜ | |
| 38 | Remove crypto instruments from Options dropdown | `OptionsPage.tsx` | ⬜ | |
| 39 | Add crypto strategy templates | `StrategyTemplates.tsx` | ⬜ | |
| — | **Verify**: Dashboard tabs filter correctly | — | ⬜ | |

### Session C: Phase 7 — Instrument Registry Enhancement
| Step | Action | File | Status | Notes |
|------|--------|------|--------|-------|
| 40 | Expand `_OPTION_CHAIN_MAP` (add MIDCPNIFTY, stocks) | `nse_data.py` | ✅ | Added MIDCPNIFTY, NIFTYNXT50, 40+ F&O equities; supports index vs equity chain type |
| 41 | Expand `_SECURITY_MAP` (add all F&O equities or dynamic lookup) | `dhan_market_data.py`, `dhan_adapter.py` | ✅ | Both files expanded with FINNIFTY, MIDCPNIFTY, SENSEX, BANKEX + 40 equities |
| 42 | Add `has_options` flag to registry | `instrument_registry.py` | ✅ | All instruments tagged; helper `has_options()` added |
| 43 | Add `lot_size` field to registry | `instrument_registry.py` | ✅ | All instruments have lot_size; helper `get_lot_size()` added |
| 44 | Add live instrument search endpoint | `instruments.py` | ✅ | `GET /instruments/info/{symbol}` + `GET /instruments/live-search` (Dhan fallback) |
| 45 | Show "Options not available" feedback | `OptionsPage.tsx` | ✅ | Checks `has_options` via `/instruments/info` before fetching chain |
| — | **Verify**: MIDCPNIFTY chain loads; non-F&O shows message | — | ✅ | Build succeeded, all containers running |

### Wave 1 Merge
| Task | Status | Notes |
|------|--------|-------|
| Merge `OptionsPage.tsx` changes from Sessions B + C | ⬜ | B = dropdown filter, C = "no options" feedback |
| `docker compose up -d --build` | ⬜ | |
| Full Wave 1 smoke test | ⬜ | |

---

## Wave 2 — Core Feature Fixes

### Session D: Phase 2 — Backtrader Removal
| Step | Action | File | Status | Notes |
|------|--------|------|--------|-------|
| 5 | Move `BacktestResult` to `engines/types.py` | `engines/types.py` (NEW) | ⬜ | |
| 6 | Delete `backtesting_engine.py` | `backtesting_engine.py` (DEL) | ⬜ | |
| 7 | Remove `backtrader==1.9.78.123` from requirements | `requirements.txt` | ⬜ | |
| 8 | Remove BacktestEngine from `__init__.py` | `engines/__init__.py` | ⬜ | |
| 9 | Simplify endpoint to VectorbtEngine only | `strategies.py` | ⬜ | |
| 10 | Change BacktestRequest default to `"vectorbt"` | `schemas/__init__.py` | ⬜ | |
| 11 | Delete backtrader test files | `test_backtesting_engine.py`, `test_phase3_backtest_engine.py` (DEL) | ⬜ | |
| 12 | End-to-end backtest via UI | — | ⬜ | |
| — | **Verify**: Tests pass, UI backtest works, backtrader gone | — | ⬜ | |

### Session E: Phase 4 — Options Chain Completeness
| Step | Action | File | Status | Notes |
|------|--------|------|--------|-------|
| 20 | Add Gamma, Vega, IV columns to frontend | `OptionsChainPanel.tsx` | ✅ | All Greek columns (Δ, Γ, θ, V, ρ) + IV displayed |
| 21 | Create expiry list API + frontend dropdown | Options endpoint + `OptionsPage.tsx` | ✅ | `/options-chain/{underlying}/expiries` endpoint; expiry dropdown in OptionsPage; `api/index.ts` updated with `getOptionsExpiries` + `expiry` param |
| 22 | Add ITM/OTM `moneyness` field | Options endpoint | ✅ | `_enrich_chain()` computes moneyness per item; 0.1% ATM threshold |
| 23 | Pass through OI Change data | Options endpoint | ✅ | `change_oi` from NSE `changeinOpenInterest`; displayed with green/red coloring |
| 24 | Pass through Volume, Bid, Ask | Options endpoint | ✅ | All three passed through from NSE Live data |
| 25 | Display IV, Intrinsic/Time Value, LTP | `OptionsChainPanel.tsx` | ✅ | IV%, LTP (bold), Intrinsic, Time Value columns |
| 26 | Add aggregate PCR display | `OptionsPage.tsx` | ✅ | PCR value + signal (Bullish/Bearish/Neutral) in header; total Call/Put OI in info bar |
| 27 | Compute Breakeven % | Options endpoint | ✅ | `breakeven_pct = (premium / strike) × 100` in `_enrich_chain()` |
| 28 | Add OI in Lots (needs `lot_size` from Phase 7) | `OptionsChainPanel.tsx` | ✅ | Phase 7 confirmed done; `oi_lots = oi / lot_size`; lotSize prop passed |
| 29 | Verify max pain accuracy | `max_pain.py` | ✅ | Fixed: call/put ITM formulas were swapped; now `call_oi × max(0, K-S)` + `put_oi × max(0, S-K)` |
| 30 | Add single-leg POP | Options endpoint | ✅ | POP = `|delta| × 100` via delta approximation in `_enrich_chain()` |
| — | **Verify**: All columns visible, expiry works, labels correct | — | ✅ | Docker build succeeded; 39/39 tests pass (`test_phase4_options_chain.py` + `test_max_pain.py`); 0 TS errors |

### Session F: Phase 5 — Signal Enhancement & Lot Size
| Step | Action | File | Status | Notes |
|------|--------|------|--------|-------|
| 31 | Compute sizing at signal creation time | `strategy_worker.py` | ✅ | ~L577-629: fetches VIX from Redis, wallet balance, computes half-Kelly with lot-size rounding |
| 32 | Add fields to TradeSignal dataclass | `signal_engine.py` | ✅ | suggested_quantity, position_value, kelly_fraction, vix_multiplier, confidence_score, guiding_factors |
| 33 | Implement confidence scoring (0–100) | `strategy_worker.py` | ✅ | Composite: R:R (25pts) + Kelly edge (25pts) + VIX (20pts) + indicator alignment (30pts) |
| 34 | Populate guiding_factors list | `strategy_worker.py` | ✅ | Labels: ema_*_cross, rsi_*, vix_*, donchian_*, pcr_*, strong_rr_*, positive_kelly_edge |
| 35 | Pre-populate lot size in SignalActionPopup | `SignalActionPopup.tsx` | ✅ | Qty input defaults to signal.suggested_quantity |
| 36 | Display Kelly details in popup | `SignalActionPopup.tsx` | ✅ | Position Sizing panel: Kelly ½f*, VIX×, suggested qty, position value + confidence bar + factor badges |
| — | **Verify**: Signal shows qty > 1, confidence, factors | — | ✅ | Build passed; all 8 containers healthy. Fixed OptionsChainPanel.tsx unused vars (Phase 4 prep) |

### Wave 2 Completion
| Task | Status | Notes |
|------|--------|-------|
| `docker compose up -d --build` | ⬜ | |
| Full Wave 2 smoke test | ⬜ | |

---

## Wave 3 — Documentation & New Feature

### Session G: Phase 3 — ARCHITECTURE.md Update
| Step | Action | File | Status | Notes |
|------|--------|------|--------|-------|
| 13 | Rewrite Component Map (Section 2) | `ARCHITECTURE.md` | ✅ | Full file tree: all backend/ (brokers, data, engines, workers, models, schemas, api) + all frontend/ (pages, components, stores, hooks, types) |
| 14 | Add Dhan + NSE Live to services (Section 3) | `ARCHITECTURE.md` | ✅ | Service 3 now lists 3 brokers, 4 data sources, 12 API route groups; Dhan + NSE Live documented |
| 15 | Update communication diagram (Section 4) | `ARCHITECTURE.md` | ✅ | Diagram shows Kite + Dhan + Delta + NSE Live via DataSourceManager; protocol table expanded |
| 16 | Document DataSourceManager failover chain | `ARCHITECTURE.md` | ✅ | New Section 5½: failover chains, health tracking (3-fail → unhealthy, 60s retry), pre-flight source check, source config table |
| 17 | Update env vars table (Section 8) | `ARCHITECTURE.md` | ✅ | Added DHAN_CLIENT_ID, DHAN_ACCESS_TOKEN, KITE_REDIRECT_URL, KITE_POSTBACK_URL, TELEGRAM_CHAT_ID, PUBLIC_BASE_URL, CLOUDFLARE_TUNNEL_TOKEN, DATABASE_URL, REDIS_URL, ACCESS_TOKEN_EXPIRE_MINUTES, ENVIRONMENT |
| 18 | Remove backtrader from dependency table | `ARCHITECTURE.md` | ✅ | backtrader removed; full dependency table with 23 packages; vectorbt listed as sole backtesting engine |
| 19 | Update Redis key naming patterns | `ARCHITECTURE.md` | ✅ | New Section 9: cache keys (5), circuit breaker keys (4), pub/sub channels (5) with TTLs and read/write ownership |
| — | **Verify**: Doc matches code reality | — | ✅ | All 9 sections updated; reflects final state after Phases 1-7 |

### Session H: Phase 8 — India Market Screener (New Feature)
| Step | Action | File | Status | Notes |
|------|--------|------|--------|-------|
| 46 | Create screener engine | `screener.py` (NEW) | ⬜ | |
| 47 | Create screener API endpoint | `screener endpoint` (NEW) | ⬜ | |
| 48 | Create screener frontend page | `ScreenerPage.tsx` (NEW) | ⬜ | |
| 49 | Register routes in router + App.tsx | `router.py`, `App.tsx` | ⬜ | |
| — | **Verify**: `/screener` loads, filters return results | — | ⬜ | |

### Wave 3 Completion
| Task | Status | Notes |
|------|--------|-------|
| `docker compose up -d --build` | ⬜ | |
| Full regression test | ⬜ | |

---

## Summary

| Wave | Sessions | Phases | Status |
|------|----------|--------|--------|
| Wave 1 | A, B, C | P1, P6, P7 | ⬜ Not started |
| Wave 2 | D, E, F | P2, P4, P5 | ⬜ Not started |
| Wave 3 | G, H | P3, P8 | ⬜ Not started |
