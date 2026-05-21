I'm in Plan mode so I can't write workspace files directly. Let me persist everything in session memory and present the realistic plan. You can use the handoff button to have an implementation agent create the actual `.md` files.

Let me first build the realistic plan based on what Dhan APIs you already have access to: 

Check current Dhan API usage

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/dhan_market_data.py)

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/engines/greeks_engine.py)

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/dhan_websocket.py)

Searched for regex `jugaad|jugaad_data|from jugaad`, 20 results

Searched for regex `oi=True|oi=true|openInterest`, 11 results

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/dhan_market_data.py#150-150), lines 150 to 220

Searched for regex `get_ltp|get_option_chain|get_historical` (`**/backend/app/**/*.py`), 20 results

Searched for regex `historical_daily_data|intraday_minute_data`, 5 results

Searched for regex `request_map|ticker_data|quote_data`, 20 results

Searched for regex `ticker_data|quote_data|option_chain|request_map` (`**/backend/tests/**/*.py`), 18 results

Searched for files matching `**/dhan_adapter.py`, 1 match

Searched for regex `DhanWebSocketFeed|TICKER|QUOTE|FULL|subscribe`, 20 results

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/brokers/dhan_adapter.py#1-1), lines 1 to 250

Searched for regex `DhanWebSocketFeed|subscribe\(|TICKER|QUOTE|FULL` (`**/backend/app/**/*.py`), 20 results

Searched for regex `get_data_worker|data_worker|strategy_worker|price cache` (`**/backend/app/workers/**/*.py`), 20 results

Searched for regex `dhan_websocket|DhanWebSocketFeed|DhanFeed`, 9 results

Searched for regex `delta|theta|gamma|vega|rho|previous` (`**/backend/app/data/dhan_market_data.py`), no results

Searched for regex `nse_data|jugaad|NSELive|from jugaad_data`, 20 results

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/dhan_market_data.py#100-100), lines 100 to 220

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/nse_data.py#1-1), lines 1 to 150

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/nse_data.py#150-150), lines 150 to 400

Searched for regex `def get_realtime_price|def get_option_chain|def get_historical` (`**/backend/app/data/source_manager.py`), 3 results

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/source_manager.py#1-1), lines 1 to 300

Read [](file:///home/vikram/projects/trading/checkdhin/trading-bot/backend/app/data/source_manager.py#300-300), lines 300 to 389

Searched for regex `dhanhq|from dhanhq|import dhanhq|SDK`, 20 results

Read memory

Read memory [](file:///home/vikram/.vscode-server/data/User/workspaceStorage/644d3e0dfbd8b0e8e32db8da7038ae80/GitHub.copilot-chat/memory-tool/memories/repo/trading-bot-options-analysis.md)

Searched for regex `strikePrice|impliedVolatility|openInterest|lastPrice|topBidPrice|topAskPrice|previousOI`, 20 results



Fetched https://dhanhq.co/docs/v2/



Fetched https://dhanhq.co/docs/v2/option-chain/





Fetched https://dhanhq.co/docs/v2/historical-data/

Fetched https://dhanhq.co/docs/v2/market-quote/

Created memory file [](file:///home/vikram/.vscode-server/data/User/workspaceStorage/644d3e0dfbd8b0e8e32db8da7038ae80/GitHub.copilot-chat/memory-tool/memories/YzI0OWU5N2QtY2QyOS00ZGU5LWJlZTQtYmVlOTMwNTUzN2Zk/dhan-sdk-analysis.md)

Excellent -- the subagent found a critical bug too. Let me save everything to session memory now: 

Created memory file [](file:///home/vikram/.vscode-server/data/User/workspaceStorage/644d3e0dfbd8b0e8e32db8da7038ae80/GitHub.copilot-chat/memory-tool/memories/YzI0OWU5N2QtY2QyOS00ZGU5LWJlZTQtYmVlOTMwNTUzN2Zk/dhan-vs-jugaad-data-content.md)

Created memory file [](file:///home/vikram/.vscode-server/data/User/workspaceStorage/644d3e0dfbd8b0e8e32db8da7038ae80/GitHub.copilot-chat/memory-tool/memories/YzI0OWU5N2QtY2QyOS00ZGU5LWJlZTQtYmVlOTMwNTUzN2Zk/dream-plan-content.md)

Now let me build the realistic plan based on currently accessible Dhan APIs: 

Created memory file [](file:///home/vikram/.vscode-server/data/User/workspaceStorage/644d3e0dfbd8b0e8e32db8da7038ae80/GitHub.copilot-chat/memory-tool/memories/YzI0OWU5N2QtY2QyOS00ZGU5LWJlZTQtYmVlOTMwNTUzN2Zk/realistic-plan-content.md)

Now let me save the comprehensive plan to the session plan file: 

Created memory file [](file:///home/vikram/.vscode-server/data/User/workspaceStorage/644d3e0dfbd8b0e8e32db8da7038ae80/GitHub.copilot-chat/memory-tool/memories/YzI0OWU5N2QtY2QyOS00ZGU5LWJlZTQtYmVlOTMwNTUzN2Zk/plan.md)

All three documents are persisted in session memory. Here's the summary and the **Realistic Plan** (the one based on currently accessible Dhan APIs):

---

## Plan: Realistic Dhan API Quick Wins

**TL;DR: Dhan is silently broken due to 3 bugs. Fix them, then parse data we already receive but throw away. Zero new API integrations needed — massive impact.**

### Critical Discovery: Dhan Never Actually Works

The subagent found **3 bugs** that cause every Dhan API call to silently fail, falling through to jugaad-data:

1. **`get_ltp()` dict overwrite** — `request_map[exchange] = sec_id` overwrites when multiple instruments share the same exchange. Only the last instrument per segment is fetched.
2. **`_dhan_realtime()` wrong signature** — passes a `str` but `get_ltp()` expects `list[str]`
3. **`DhanMarketData()` missing credentials** — instantiated with no args, but constructor requires `(client_id, access_token)`

**This means Dhan has never actually worked as a data source in your app.** Everything falls through to jugaad-data web scraping.

---

### Steps

**Batch 1 — Bug Fixes (blocks everything)**
1. Fix `get_ltp()` / `get_quote()` dict key collision → use arrays per exchange segment — dhan_market_data.py
2. Fix `_dhan_realtime()` → `dhan.get_ltp([instrument])` — source_manager.py
3. Fix `DhanMarketData` instantiation → pass credentials from settings — source_manager.py

**Batch 2 — Parse Data We Already Receive (parallel, zero API cost)**
4. Parse Greeks (delta/theta/gamma/vega), previous_oi, previous_volume, top_bid/ask from Dhan option chain response — dhan_market_data.py *(9 fields currently discarded)*
5. Extract `spot` (underlying price) from option chain top-level `last_price` — dhan_market_data.py
6. Enable `oi=True` in `get_historical_daily()` to get historical OI — dhan_market_data.py
7. Use Dhan Greeks when available, fallback to Black-Scholes only for jugaad-data source — options API endpoint

**Batch 3 — Infrastructure (parallel with Batch 2)**
8. Start `DhanWebSocketFeed` in `data_worker.py` when Dhan configured *(code exists, never instantiated)* — dhan_websocket.py, data_worker.py
9. Skip HTTP polling for instruments covered by WebSocket
10. Download Dhan instrument CSV (`api-scrip-master.csv`) on startup, cache in Redis — New: `dhan_instruments.py`
11. Replace hardcoded `_SECURITY_MAP` with CSV lookup fallback — dhan_market_data.py, dhan_adapter.py
12. Auto-populate `lot_size` and `has_options` in instrument_registry from CSV — instrument_registry.py

**Relevant files**
- `backend/app/data/dhan_market_data.py` — Bug fixes + data parsing (steps 1, 4, 5, 6, 11)
- `backend/app/data/source_manager.py` — Bug fixes (steps 2, 3)
- `backend/app/workers/data_worker.py` — WebSocket activation (steps 8, 9)
- `backend/app/data/dhan_instruments.py` (NEW) — CSV download/cache (step 10)
- `backend/app/data/instrument_registry.py` — Auto-populate from CSV (step 12)
- `backend/app/brokers/dhan_adapter.py` — CSV fallback for security map (step 11)
- `backend/app/api/endpoints/data_sources.py` — Prefer Dhan Greeks (step 7)

**Verification**
1. After Batch 1: `GET /api/data/sources/health` shows Dhan as `status: "ok"`; price responses show `source: "dhan"` instead of `source: "nse_live"`
2. After Batch 2: `GET /api/data/options/NIFTY` response includes `delta`, `gamma`, `theta`, `vega` fields; historical bars include `open_interest > 0`
3. After Batch 3: Redis key `price:NIFTY:latest` source shows `dhan_ws`; any F&O symbol resolves via CSV; `lot_size` populated in registry

**Decisions**
- Batch 1 is the highest-priority item across all plans — Dhan has literally never worked
- This plan has zero dependency on dream plan — all changes use existing SDK methods
- This plan replaces Phase 7 steps 41-43 from `plan_20may_combo.md` (instrument CSV does it automatically)
- jugaad-data remains for India VIX and market breadth only

---

### Relationship to Existing Plans

| Existing Plan Step | Realistic Plan Replaces | How |
|---|---|---|
| Phase 1 step 1 (fix Kite fallback) | Still needed | Different bug, keep both |
| Phase 7 step 41 (expand _SECURITY_MAP) | **R4.2** replaces entirely | CSV has all instruments |
| Phase 7 step 42-43 (has_options, lot_size) | **R4.3** replaces entirely | CSV provides lot_size + instrument type |
| Phase 4 step 23 (pass through change_oi) | **R2.1** provides `previous_oi` | `change_oi = oi - previous_oi` |
| Phase 4 step 24 (pass through bid/ask) | **R2.1** provides `top_bid/ask` | From Dhan option chain |
| Phase 4 step 20 (add Greek columns) | **R2.1 + R5.1** provides native Greeks | No Black-Scholes needed |

---

To create the actual files, switch to implementation mode. The 3 bug fixes in Batch 1 should be the very first thing executed — they likely explain why NIFTY price data fails even when Dhan credentials are configured.