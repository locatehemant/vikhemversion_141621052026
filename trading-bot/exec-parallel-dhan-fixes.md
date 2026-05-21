# Parallel Execution Plan — Dhan Bug Fixes & Data Parsing

> **Goal:** Fix 3 critical Dhan bugs (Batch 1) + parse ignored Dhan response data (Batch 2) using 2 parallel Copilot sessions.
>
> **Time constraint:** Batch 1 MUST merge first — Dhan currently silently fails on every call. Batch 2 can be coded in parallel but only verified after Batch 1 lands.

---

## Architecture at a Glance

```
                       ┌─────────────────────────────┐
                       │     source_manager.py        │
                       │  (smart failover router)     │
                       │                              │
                       │  _dhan_realtime()   ← BUG1  │
                       │  _dhan_option_chain()← BUG1  │
                       │  _dhan_historical() ← BUG1  │
                       └──────────┬───────────────────┘
                                  │ calls
                       ┌──────────▼───────────────────┐
                       │   dhan_market_data.py         │
                       │                               │
                       │  get_ltp()       ← BUG2      │
                       │  get_quote()     ← BUG2      │
                       │  get_option_chain() ← BUG3   │
                       │  get_historical_daily()← BUG4│
                       └───────────────────────────────┘

BUG1: DhanMarketData() instantiated without credentials + async not awaited
BUG2: Dict key overwrite — only last instrument per exchange segment survives
BUG3: Only 7 of 16 fields parsed from Dhan option chain response
BUG4: oi=True never passed, historical OI always zero
```

---

## File Ownership per Session

| File | Session A (Batch 1) | Session B (Batch 2) |
|------|:-------------------:|:-------------------:|
| `backend/app/data/source_manager.py` | ✅ OWNS | ❌ |
| `backend/app/data/dhan_market_data.py` | ✅ `get_ltp()` + `get_quote()` | ✅ `get_option_chain()` + `get_historical_daily()` |
| `backend/app/workers/data_worker.py` | ❌ | ✅ Greeks fallback logic |
| `backend/app/api/endpoints/data_sources.py` | ❌ | ✅ Greeks preference logic |

> **Conflict zone:** Both sessions touch `dhan_market_data.py` but different methods. No overlapping lines.

---

## SESSION A — Batch 1: Critical Bug Fixes

### Scope
3 bugs that make Dhan silently fail on every API call. After this, Dhan becomes the actual primary data source.

### Task A1: Fix `source_manager.py` Dhan adapter methods

**File:** `backend/app/data/source_manager.py`
**Lines:** 306–338

**Current code (broken):**
```python
# Line 308
def _dhan_realtime(instrument: str) -> dict[str, Any] | None:
    try:
        from app.data.dhan_market_data import DhanMarketData
        dhan = DhanMarketData()                    # ← No credentials
        return dhan.get_ltp(instrument)            # ← String, not list; async not awaited
    except Exception:
        return None

# Line 317
def _dhan_option_chain(underlying: str) -> dict[str, Any] | None:
    try:
        from app.data.dhan_market_data import DhanMarketData
        dhan = DhanMarketData()                    # ← No credentials
        return dhan.get_option_chain(underlying)   # ← Async not awaited; missing expiry param
    except Exception:
        return None

# Line 326
def _dhan_historical(instrument, from_date, to_date) -> list[dict] | None:
    try:
        from app.data.dhan_market_data import DhanMarketData
        dhan = DhanMarketData()                    # ← No credentials
        return dhan.get_historical_daily(instrument, from_date, to_date)  # ← Async not awaited
    except Exception:
        return None
```

**Required fix:**
1. Pass `settings.dhan_client_id` and `settings.dhan_access_token` to `DhanMarketData()`
2. Get settings from `app.core.config.get_settings`
3. `get_ltp()` expects `list[str]` → wrap instrument: `[instrument]`, then extract single result
4. All three Dhan methods are `async` → use `asyncio.new_event_loop()` pattern (same as `_kite_realtime()` does at line 340)
5. `get_option_chain()` requires `(underlying, expiry)` — pass a default expiry or get nearest

**Reference pattern (from same file, line 340–353):**
```python
@staticmethod
def _kite_realtime(instrument: str) -> dict[str, Any] | None:
    try:
        import asyncio
        from app.brokers.kite_adapter import KiteAdapter
        kite = KiteAdapter()
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(kite.get_ltp(instrument))
        finally:
            loop.close()
    except Exception:
        return None
```

---

### Task A2: Fix `get_ltp()` dict key overwrite

**File:** `backend/app/data/dhan_market_data.py`
**Lines:** 93–109

**Current code (broken):**
```python
async def get_ltp(self, instruments: list[str]) -> dict[str, float]:
    request_map: dict[str, str] = {}
    inst_lookup: dict[str, str] = {}
    for inst in instruments:
        sec_id, exchange = self._resolve(inst)
        request_map[exchange] = sec_id              # ← OVERWRITES! Only last sec_id per exchange kept
        inst_lookup[sec_id] = inst

    resp = await asyncio.to_thread(self._client.ticker_data, request_map)
```

**Problem:** `request_map` is `dict[str, str]` — keyed by exchange segment. If you pass `["RELIANCE", "TCS"]`, both map to `NSE_EQ`, so `request_map["NSE_EQ"]` overwrites from `"2885"` to `"11536"`.

**Required fix:** Dhan's `ticker_data()` accepts `{exchange_segment: [sec_id_1, sec_id_2, ...]}`:
```python
request_map: dict[str, list[str]] = {}
for inst in instruments:
    sec_id, exchange = self._resolve(inst)
    request_map.setdefault(exchange, []).append(sec_id)
    inst_lookup[sec_id] = inst
```

---

### Task A3: Fix `get_quote()` dict key overwrite

**File:** `backend/app/data/dhan_market_data.py`
**Lines:** 111–138

**Same pattern as A2.** Change `request_map: dict[str, str]` → `dict[str, list[str]]` and use `.setdefault(exchange, []).append(sec_id)`.

---

### Task A4: Verify Dhan works end-to-end

After A1-A3, verify:
1. Run existing tests: `cd backend && python -m pytest tests/ -x -q`
2. Check source_manager health: Dhan should not throw on instantiation
3. Verify `get_ltp(["RELIANCE", "TCS"])` returns both prices (not just one)

---

## SESSION B — Batch 2: Parse Dhan Response Data

### Scope
Dhan already returns Greeks, bid/ask, previous_oi, spot price in its responses — code just ignores them. Zero new API calls needed.

### Task B1: Parse all 16 fields from Dhan option chain

**File:** `backend/app/data/dhan_market_data.py`
**Method:** `get_option_chain()` — Lines 139–168

**Current code (7 fields):**
```python
chain.append({
    "strike_price": float(item.get("strikePrice", 0)),
    "option_type": item.get("optionType", ""),
    "ltp": float(item.get("lastPrice", 0)),
    "oi": int(item.get("openInterest", 0)),
    "volume": int(item.get("volume", 0)),
    "iv": float(item.get("impliedVolatility", 0)),
    "security_id": item.get("securityId", ""),
})
```

**Required fix — add these 9 fields (Dhan returns them but code discards them):**
```python
chain.append({
    # Existing 7 fields (keep as-is)
    "strike_price": float(item.get("strikePrice", 0)),
    "option_type": item.get("optionType", ""),
    "ltp": float(item.get("lastPrice", 0)),
    "oi": int(item.get("openInterest", 0)),
    "volume": int(item.get("volume", 0)),
    "iv": float(item.get("impliedVolatility", 0)),
    "security_id": item.get("securityId", ""),
    # NEW — Greeks (Dhan computes natively)
    "delta": float(item.get("greeks", {}).get("delta", 0)),
    "theta": float(item.get("greeks", {}).get("theta", 0)),
    "gamma": float(item.get("greeks", {}).get("gamma", 0)),
    "vega": float(item.get("greeks", {}).get("vega", 0)),
    # NEW — OI change
    "previous_oi": int(item.get("previousOpenInterest", 0)),
    "change_oi": int(item.get("openInterest", 0)) - int(item.get("previousOpenInterest", 0)),
    # NEW — Bid/Ask
    "bid": float(item.get("topBidPrice", 0)),
    "ask": float(item.get("topAskPrice", 0)),
    "bid_qty": int(item.get("topBidQuantity", 0)),
    "ask_qty": int(item.get("topAskQuantity", 0)),
    # NEW — Reference prices
    "prev_close": float(item.get("previousClosePrice", 0)),
    "average_price": float(item.get("averagePrice", 0)),
})
```

> **Note:** The exact Dhan field names (`greeks.delta`, `topBidPrice`, etc.) need to be verified against Dhan API docs. The above uses camelCase per Dhan's typical JSON response format. Print `resp` during testing to confirm field names.

---

### Task B2: Extract spot price from Dhan option chain response

**File:** `backend/app/data/dhan_market_data.py`
**Method:** `get_option_chain()` — Line 168

**Current return:**
```python
return {"underlying": underlying, "expiry": expiry, "chain": chain}
```

**Fix — add spot price:**
```python
spot = float(resp.get("data", {}).get("lastPrice", 0)) if isinstance(resp.get("data"), dict) else 0
# If data is a list (chain items), try extracting from response root
if not spot:
    spot = float(resp.get("lastPrice", 0))
return {"underlying": underlying, "expiry": expiry, "chain": chain, "spot": spot}
```

> **Important:** Verify exact location of `lastPrice` (underlying's LTP) in Dhan option chain response. May be at `resp["data"]["lastPrice"]` or `resp["lastPrice"]`. Print the response to check.

---

### Task B3: Enable OI in historical daily data

**File:** `backend/app/data/dhan_market_data.py`
**Method:** `get_historical_daily()` — Lines 169–196

**Current call (no OI):**
```python
resp = await asyncio.to_thread(
    self._client.historical_daily_data,
    security_id=sec_id,
    exchange_segment=exchange,
    from_date=from_date.isoformat(),
    to_date=to_date.isoformat(),
)
```

**Fix — pass `oi=True` and parse it:**
```python
resp = await asyncio.to_thread(
    self._client.historical_daily_data,
    security_id=sec_id,
    exchange_segment=exchange,
    from_date=from_date.isoformat(),
    to_date=to_date.isoformat(),
    oi=True,                           # ← ADD THIS
)
bars = []
for item in resp.get("data", []):
    bars.append({
        "datetime": item.get("start_Time", ""),
        "open": float(item.get("open", 0)),
        "high": float(item.get("high", 0)),
        "low": float(item.get("low", 0)),
        "close": float(item.get("close", 0)),
        "volume": int(item.get("volume", 0)),
        "oi": int(item.get("open_interest", 0)),  # ← ADD THIS
        "source": "dhan",
    })
```

> **Verify:** Check dhanhq SDK — does `historical_daily_data()` accept `oi` as a keyword arg? Check dhanhq source or docs.

---

### Task B4: Use Dhan Greeks when available (skip Black-Scholes)

**File:** `backend/app/workers/data_worker.py`
**Method:** `_async_ingest_options_chain()` — Lines 112–138

**Current code — always computes Black-Scholes:**
```python
# Line 112: Enrich each strike with Black-Scholes Greeks
enriched = []
for strike in chain:
    try:
        ...
        g = compute_greeks(inp)   # ← Always recomputes
        enriched.append({
            **strike,
            "greeks": {"delta": g.delta, "gamma": g.gamma, ...},
        })
```

**Fix — use Dhan Greeks if present, fallback to Black-Scholes:**
```python
for strike in chain:
    try:
        # If source already provides Greeks (Dhan), use them directly
        if strike.get("delta") and strike.get("delta") != 0:
            enriched.append({
                **strike,
                "premium": strike.get("premium") or strike.get("ltp", 0),
                "greeks": {
                    "delta": strike["delta"],
                    "gamma": strike.get("gamma", 0),
                    "theta": strike.get("theta", 0),
                    "vega": strike.get("vega", 0),
                    "iv": strike.get("iv", 0),
                },
            })
            continue

        # Fallback: compute via Black-Scholes (for jugaad-data source)
        raw_iv = float(strike.get("iv", 0.20))
        ...  # existing Black-Scholes computation
```

**Also update:** `backend/app/api/endpoints/data_sources.py` — Lines 571–592
Same pattern: check if `item.get("delta")` exists before calling `compute_greeks()`.

---

## Execution Timeline

```
Time    SESSION A (Batch 1 — Bugs)         SESSION B (Batch 2 — Data Parsing)
─────   ──────────────────────────          ──────────────────────────────────
  0     A1: Fix source_manager.py          B1: Parse all option chain fields
        (3 adapter methods)                B2: Extract spot price from chain
                                           B3: Enable oi=True in historical
  │
  │     A2: Fix get_ltp() dict overwrite   B4: Use Dhan Greeks when available
  │     A3: Fix get_quote() dict overwrite     (data_worker.py + data_sources.py)
  │
  │     A4: Run tests, verify Dhan works   Wait for Session A merge
  │
  ▼     ── MERGE SESSION A ──              ── MERGE SESSION B ──
        
        ── VERIFY TOGETHER ──
        • Option chain returns Greeks from Dhan (not Black-Scholes)
        • get_ltp(["RELIANCE","TCS"]) returns both prices
        • Historical bars include OI field
        • source_manager uses source: "dhan" (not "nse_live")
```

---

## SESSION A — Copy-Paste Prompt

```
Fix 3 critical bugs in the Dhan data integration. Currently ALL Dhan API calls silently fail, falling through to jugaad-data (NSE web scraping).

## Bug 1: source_manager.py — Dhan adapters broken (lines 306-338)

Three static methods `_dhan_realtime()`, `_dhan_option_chain()`, `_dhan_historical()` at lines 308-338 have these bugs:
- `DhanMarketData()` instantiated with NO arguments — constructor requires `(client_id, access_token)`
- All 3 methods call async functions synchronously (not awaited)
- `_dhan_realtime()` passes string to `get_ltp()` which expects `list[str]`
- `_dhan_option_chain()` doesn't pass required `expiry` parameter

Fix by:
1. Import settings: `from app.core.config import get_settings; settings = get_settings()`
2. Pass credentials: `DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)`
3. Use `asyncio.new_event_loop()` pattern (same as `_kite_realtime()` at line 340-353)
4. Wrap instrument in list: `dhan.get_ltp([instrument])` then extract single result
5. For option chain, get nearest expiry first or pass a default

## Bug 2: dhan_market_data.py get_ltp() — dict key overwrite (lines 93-109)

`request_map: dict[str, str] = {}` then `request_map[exchange] = sec_id` in a loop.
When multiple instruments share the same exchange segment (e.g. RELIANCE + TCS both on NSE_EQ),
only the LAST instrument survives. The Dhan `ticker_data()` API accepts arrays per segment.

Fix: Change to `request_map: dict[str, list[str]] = {}` and use `request_map.setdefault(exchange, []).append(sec_id)`

## Bug 3: dhan_market_data.py get_quote() — same dict key overwrite (lines 111-138)

Exact same pattern as Bug 2. Same fix.

## After fixing:
1. Run: cd backend && python -m pytest tests/ -x -q
2. Verify no regressions

DO NOT touch get_option_chain() or get_historical_daily() — those are being fixed in a parallel session.
```

---

## SESSION B — Copy-Paste Prompt

```
Parse Dhan API response data that's already being returned but ignored by our code. This is about extracting more fields — NO new API calls needed.

IMPORTANT: Do NOT modify get_ltp() or get_quote() methods — those are being fixed in a parallel session.

## Task 1: Parse all option chain fields (dhan_market_data.py, get_option_chain, lines 139-168)

Currently parses only 7 fields from Dhan response. Add these 9 additional fields that Dhan returns:
- Greeks: delta, theta, gamma, vega (from item.get("greeks", {}).get("delta", 0) etc.)
- OI change: previous_oi, change_oi (oi - previous_oi)
- Bid/Ask: bid (topBidPrice), ask (topAskPrice), bid_qty, ask_qty
- Reference: prev_close (previousClosePrice), average_price

Also extract spot price from the option chain response and include in return dict:
Change return to: {"underlying": ..., "expiry": ..., "chain": chain, "spot": spot}

NOTE: Verify exact Dhan field names by checking dhanhq SDK source or printing the raw response. The names above are best guesses from Dhan API docs.

## Task 2: Enable OI in historical data (dhan_market_data.py, get_historical_daily, lines 169-196)

Add `oi=True` parameter to the `self._client.historical_daily_data()` call.
Add `"oi": int(item.get("open_interest", 0))` to each bar dict in the response.

## Task 3: Use Dhan Greeks when available (2 files)

### In backend/app/workers/data_worker.py — _async_ingest_options_chain() (lines 112-138)
Before computing Black-Scholes Greeks, check if the strike already has Greeks from Dhan:
```python
if strike.get("delta") and strike.get("delta") != 0:
    # Use native Dhan Greeks directly
    enriched.append({**strike, "premium": ..., "greeks": {"delta": strike["delta"], ...}})
    continue
# Fallback: compute Black-Scholes (for jugaad-data source which doesn't provide Greeks)
```

### In backend/app/api/endpoints/data_sources.py — get_options_chain() (lines 571-592)
Same pattern: if `item.get("delta")` exists and is non-zero, skip `compute_greeks()` call and use the existing values.

## After fixing:
1. Run: cd backend && python -m pytest tests/ -x -q
2. Verify no regressions
```

---

## Post-Merge Verification Script

After both sessions merge, run this to verify everything works:

```python
# Save as backend/scripts/verify_dhan.py and run with: python -m scripts.verify_dhan
import asyncio
from app.core.config import get_settings
from app.data.dhan_market_data import DhanMarketData

async def main():
    settings = get_settings()
    dhan = DhanMarketData(settings.dhan_client_id, settings.dhan_access_token)
    
    # Test 1: Multi-instrument LTP (Bug 2 fix)
    ltp = await dhan.get_ltp(["RELIANCE", "TCS", "INFY"])
    print(f"LTP test: {ltp}")
    assert len(ltp) == 3, f"Expected 3 prices, got {len(ltp)}"
    
    # Test 2: Option chain with Greeks (Task B1)
    from datetime import date
    chain = await dhan.get_option_chain("NIFTY", "2026-06-26")
    if chain and chain.get("chain"):
        first = chain["chain"][0]
        print(f"Option chain fields: {list(first.keys())}")
        assert "delta" in first, "Greeks not parsed from Dhan response"
        assert "bid" in first, "Bid/Ask not parsed from Dhan response"
        assert "spot" in chain, "Spot price not extracted from response"
    
    # Test 3: Historical with OI (Task B3)
    bars = await dhan.get_historical_daily("RELIANCE", date(2026, 5, 1), date(2026, 5, 20))
    if bars:
        print(f"Historical fields: {list(bars[0].keys())}")
        assert "oi" in bars[0], "OI not in historical response"
    
    print("\n✅ All Dhan integration tests passed!")

asyncio.run(main())
```

---

## Files Modified Summary

| File | Session | Changes |
|------|---------|---------|
| `backend/app/data/source_manager.py` | A | Fix 3 Dhan adapter methods: credentials, async, types |
| `backend/app/data/dhan_market_data.py` | A+B | A: Fix get_ltp/get_quote dict bug. B: Parse option chain fields, add oi to historical |
| `backend/app/workers/data_worker.py` | B | Prefer Dhan Greeks over Black-Scholes |
| `backend/app/api/endpoints/data_sources.py` | B | Prefer Dhan Greeks over Black-Scholes |
