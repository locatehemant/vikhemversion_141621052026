# Execution Plan — 20 May 2026

## How to Start Each Wave

### Wave 1 — Start 3 sessions simultaneously

**Session A** (Phase 1 — Fix NIFTY price data):
```
Execute Phase 1 from plan_20may_combo.md — Fix NIFTY Price Data Error.
Steps 1–4. Files: source_manager.py, data_worker.py, strategy_worker.py.
After changes, rebuild and verify: docker compose up -d --build
Then activate a NIFTY strategy with only NSE Live enabled (no Dhan/Kite creds) and confirm price:NIFTY:latest appears in Redis within 30s.
Track progress in progress_20may.md.
```

**Session B** (Phase 6 — Market separation):
```
Execute Phase 6 from plan_20may_combo.md — Market Separation.
Steps 37–39. Files: StrategyDashboard.tsx, OptionsPage.tsx (dropdown filter only), StrategyTemplates.tsx.
Add "All | India Markets | Crypto" filter tabs to StrategyDashboard.
Remove BTCUSDT/ETHUSDT from Options page instrument dropdown.
Add crypto strategy templates.
Track progress in progress_20may.md.
```

**Session C** (Phase 7 — Instrument registry enhancement):
```
Execute Phase 7 from plan_20may_combo.md — Instrument Registry Enhancement.
Steps 40–45. Files: instrument_registry.py, nse_data.py, dhan_market_data.py, dhan_adapter.py, instruments.py, OptionsPage.tsx ("no options" feedback only).
Expand _OPTION_CHAIN_MAP, expand _SECURITY_MAP, add has_options and lot_size to registry, add live search endpoint, show "no options" feedback.
Track progress in progress_20may.md.
```

---

### Wave 2 — Start after ALL of Wave 1 completes (3 sessions simultaneously)

**Session D** (Phase 2 — Backtrader removal):
```
Execute Phase 2 from plan_20may_combo.md — Backtrader Removal & Backtesting Fix.
Steps 5–12. Move BacktestResult to engines/types.py, delete backtesting_engine.py, remove backtrader from requirements.txt, update engines/__init__.py, simplify strategies.py to VectorbtEngine only, update schema default, delete backtrader test files.
Rebuild: docker compose up -d --build
Verify: pytest backend/tests/unit/test_vectorbt_engine.py backend/tests/unit/test_phase3_vectorbt_engine.py
Verify: run backtest from UI with default settings.
Track progress in progress_20may.md.
```

**Session E** (Phase 4 — Options chain completeness):
```
Execute Phase 4 from plan_20may_combo.md — Options Chain Completeness.
Steps 20–30. Files: OptionsChainPanel.tsx, OptionsPage.tsx, options API endpoint, max_pain.py.
Add all Greek columns (Gamma, Vega, IV, Rho), Volume, OI Change, Bid/Ask, LTP, Intrinsic/Time Value, Breakeven%, OI in Lots.
Add expiry selector API + dropdown. Add ITM/OTM moneyness labels. Add PCR display. Verify max pain. Add single-leg POP.
Note: Step 28 (OI in Lots) uses lot_size added by Phase 7 in Wave 1 — confirm it exists.
Track progress in progress_20may.md.
```

**Session F** (Phase 5 — Signal enhancement):
```
Execute Phase 5 from plan_20may_combo.md — Signal Enhancement & Lot Size.
Steps 31–36. Files: signal_engine.py, kelly_sizer.py, strategy_worker.py, SignalActionPopup.tsx.
Compute position sizing at signal time (before DB insert). Add suggested_quantity, position_value, kelly_fraction, vix_multiplier to TradeSignal. Implement confidence scoring 0–100. Populate guiding_factors. Pre-populate lot size in popup. Show Kelly details.
Note: strategy_worker.py was modified in Phase 1 (error messages ~line 360). Phase 5 changes are in sizing logic (~line 550) — different sections.
Track progress in progress_20may.md.
```

---

### Wave 3 — Start after ALL of Wave 2 completes (2 sessions simultaneously)

**Session G** (Phase 3 — ARCHITECTURE.md update):
```
Execute Phase 3 from plan_20may_combo.md — ARCHITECTURE.md Update.
Steps 13–19. Rewrite Sections 2 (Component Map), 3 (Services — add Dhan + NSE Live), 4 (Communication diagram), 8 (Env vars). Add DataSourceManager failover docs. Remove backtrader from dependency table. Update Redis key patterns.
This must reflect the FINAL state of code after all prior phases.
Track progress in progress_20may.md.
```

**Session H** (Phase 8 — India Market Screener):
```
Execute Phase 8 from plan_20may_combo.md — India Market Screener (New Feature).
Steps 46–49. Create NEW files: backend/app/engines/screener.py, backend/app/api/endpoints/screener.py, frontend/src/pages/ScreenerPage.tsx.
Modify: backend/app/api/router.py (register screener), frontend/src/App.tsx (add /screener route).
Screener engine scans F&O instruments, fetches quotes via source_manager, applies filters (volume spike, OI buildup, RSI extreme, PCR extreme, near S/R), returns ranked list with composite score.
Rebuild: docker compose up -d --build
Track progress in progress_20may.md.
```

---

## Wave Schedule

| Wave | Sessions | Start When | Max Parallel |
|------|----------|------------|-------------|
| **1** | A, B, C | Immediately | 3 |
| **2** | D, E, F | All of Wave 1 done | 3 |
| **3** | G, H | All of Wave 2 done | 2 |

## File Conflict Notes

| File | Touched By | Resolution |
|------|-----------|------------|
| `OptionsPage.tsx` | B (dropdown), C (feedback), E (expiry selector) | B+C in Wave 1 (different sections), E in Wave 2. Sequential by wave. |
| `strategy_worker.py` | A (error msg ~L360), F (sizing ~L550) | A in Wave 1, F in Wave 2. Different sections. |
| `instrument_registry.py` | C (adds fields), E (reads lot_size) | C in Wave 1, E reads in Wave 2. No conflict. |
| `engines/__init__.py` | D only | No conflict. |
