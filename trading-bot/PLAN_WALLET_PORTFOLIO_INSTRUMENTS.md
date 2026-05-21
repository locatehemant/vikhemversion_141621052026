# Implementation Plan: Wallets, Portfolio Overview & Instrument Management

> **Approach:** Clean-slate — wipe DB volumes and rebuild with correct schema from day one. No migrations to preserve.

---

## Current State

| Feature | Backend | Frontend | Gap |
|---------|---------|----------|-----|
| Wallet CRUD | ✅ Full API exists | ⚠️ `WalletManager.tsx` has logic but no top-level nav entry | No dedicated page, delete button buried |
| Portfolio–Strategy–Wallet view | ✅ Assign/unassign + detail endpoints | ❌ No relationship table | Zero visibility |
| Instrument validation | ✅ `GET /data/instruments` returns instrument registry (50+ instruments) | ✅ InstrumentSearch component with validation | Validated against registry |
| Instrument ownership | N/A | Currently on strategy config | Should be on portfolio |

**Existing assets we can leverage:**
- `GET /data/instruments` → returns `INSTRUMENT_REGISTRY` from `instrument_registry.py` (50+ NSE/BSE/Crypto symbols with metadata)
- `walletsApi.delete()` already wired in frontend
- `portfoliosApi.assign/unassign` already wired
- `PortfolioDetail` type already includes `strategies[]` and `wallets[]`

---

## Implementation Steps

### Step 1: Wallets Page in Navigation

**Files to modify:**
| File | Change |
|------|--------|
| `frontend/src/components/Layout.tsx` | Add "Wallets" link to nav bar |
| `frontend/src/App.tsx` | Add `/wallets` route → `WalletsPage` |
| `frontend/src/components/WalletsPage.tsx` | **New** — wraps `WalletManager` as full page with portfolio-link column |
| `frontend/src/components/WalletManager.tsx` | Add "Linked Portfolio" column, ensure delete button visible per row, add edit-balance inline |

**Details:**
- Table columns: Name | Type (paper/real badge) | Currency | Balance | Initial Balance | Linked Portfolio | Actions
- Actions: Edit (inline balance update via PATCH) | Delete (with confirm)
- If wallet has `portfolio_id`, show portfolio name; otherwise show "Unassigned"

---

### Step 2: Portfolio–Strategy–Wallet Overview Table

**Files to modify/create:**
| File | Change |
|------|--------|
| `frontend/src/components/PortfolioOverviewTable.tsx` | **New** — dynamic table component |
| `frontend/src/components/PortfolioPage.tsx` | Add overview table as default tab before performance charts |
| `backend/app/api/endpoints/portfolios.py` | Enrich `GET /portfolios/` to include nested `strategies[{id,name,is_active}]` + `wallets[{id,name,wallet_type,balance}]` via eager-load |

**Table design:**
```
┌──────────────┬────────┬─────────────────────────────┬──────────────────────────┬─────────────────┬─────────┐
│ Portfolio    │ Status │ Strategies                  │ Wallets                  │ Instruments     │ Actions │
├──────────────┼────────┼─────────────────────────────┼──────────────────────────┼─────────────────┼─────────┤
│ Momentum     │ Active │ EMA Cross (✓), RSI Rev (✗)  │ Paper: ₹1,00,000         │ NIFTY, RELIANCE │ Edit    │
│ Crypto       │ Active │ MACD Bot (✓)                │ Paper: ₹50,000           │ BTCUSDT         │ Edit    │
└──────────────┴────────┴─────────────────────────────┴──────────────────────────┴─────────────────┴─────────┘
```

- ✓/✗ = strategy active/inactive
- Quick actions: Assign Strategy | Assign Wallet | Unassign (X button per chip)
- Expandable rows for full strategy config details

---

### Step 3: Instrument Search with Validation

**Backend:**
| File | Change |
|------|--------|
| `backend/app/api/endpoints/instruments.py` | **New** router: `GET /instruments/search?q=...` with fuzzy match against master list |
| `backend/app/api/endpoints/instruments.py` | `GET /instruments/` — full list with metadata (type, exchange) |
| `backend/app/main.py` | Register `/api/instruments` router |
| `backend/app/data/instrument_registry.py` | **New** — expanded master instrument list (50+ NSE/BSE/Crypto symbols with metadata) |

**Master instrument list structure** (static, validated against NSE/Crypto registries):
```python
INSTRUMENT_REGISTRY = [
    {"symbol": "NIFTY", "name": "Nifty 50 Index", "exchange": "NSE", "type": "index"},
    {"symbol": "BANKNIFTY", "name": "Bank Nifty Index", "exchange": "NSE", "type": "index"},
    {"symbol": "RELIANCE", "name": "Reliance Industries", "exchange": "NSE", "type": "equity"},
    {"symbol": "BTCUSDT", "name": "Bitcoin / USD", "exchange": "Crypto", "type": "crypto"},
    # ... 50+ entries
]
```

**Search logic:** Filter by substring match on `symbol` or `name`, optional `type` filter, return top 20.

**Frontend:**
| File | Change |
|------|--------|
| `frontend/src/components/InstrumentSearch.tsx` | **New** — typeahead autocomplete component |
| `frontend/src/api/index.ts` | Add `instrumentsApi.search(q)` and `instrumentsApi.list()` |

**InstrumentSearch component behavior:**
- Input with debounced API call (300ms)
- Dropdown shows matching instruments: `NIFTY — Nifty 50 Index (NSE, index)`
- Selected instruments render as removable chips/tags
- Props: `value: string[]`, `onChange: (instruments: string[]) => void`

---

### Step 4: Move Instruments to Portfolio Level

**Backend:**
| File | Change |
|------|--------|
| `backend/app/models/portfolio.py` | Add `instruments = Column(ARRAY(String), default=[])` |
| `backend/app/schemas/portfolios.py` | Add `instruments: list[str] = []` to Create/Update schemas |
| `backend/app/api/endpoints/portfolios.py` | Accept + return instruments on CRUD |
| `backend/app/api/endpoints/portfolios.py` | Validate instruments against registry on create/update |
| `backend/app/engines/strategy_engine.py` | When running strategy: use `portfolio.instruments` if strategy is assigned; fallback to `strategy.config.instruments` |
| `docker/postgres/init.sql` | Add `instruments TEXT[] DEFAULT '{}'` to portfolios table |

**Frontend:**
| File | Change |
|------|--------|
| `frontend/src/components/PortfolioCreateModal.tsx` | Add `InstrumentSearch` to portfolio create/edit form |
| `frontend/src/components/StrategyConfigEditor.tsx` | Instruments section: if `portfolioId` is set → show inherited instruments (read-only chips) with "Override" toggle; if standalone → keep current picker using `InstrumentSearch` |
| `frontend/src/types/index.ts` | Add `instruments: string[]` to `Portfolio` type |

**Logic flow:**
```
Portfolio created → user picks instruments via search
Strategy assigned to portfolio → inherits portfolio instruments
Strategy standalone → picks its own instruments (search-validated)
Engine runs → portfolio.instruments > strategy.config.instruments (fallback)
```

---

### Step 5: Rebuild & Seed

```bash
docker compose down -v                    # wipe volumes
# apply all code changes
docker compose up -d --build              # rebuild with new schema
# first-run admin auto-creates from .env
# login → create portfolio with instruments → assign strategy + wallet
```

---

## Execution Order (Sequential)

```
1. Backend: Create instrument_registry.py + instruments router     (~30 min)
2. Backend: Add instruments[] to Portfolio model + schema + API     (~20 min)
3. Backend: Enrich GET /portfolios/ with eager-loaded relations     (~15 min)
4. Backend: Engine fallback logic (portfolio → strategy instruments) (~15 min)
5. Frontend: InstrumentSearch component                             (~25 min)
6. Frontend: Wallets page + nav link + enhanced table               (~20 min)
7. Frontend: PortfolioOverviewTable + wire to PortfolioPage         (~30 min)
8. Frontend: Portfolio create/edit form with instruments             (~20 min)
9. Frontend: StrategyConfigEditor conditional instruments           (~15 min)
10. Docker: Update init.sql, rebuild, test                          (~10 min)
```

---

## File Change Summary

| Action | File |
|--------|------|
| **CREATE** | `backend/app/data/instrument_registry.py` |
| **CREATE** | `backend/app/api/endpoints/instruments.py` |
| **CREATE** | `frontend/src/components/InstrumentSearch.tsx` |
| **CREATE** | `frontend/src/components/PortfolioOverviewTable.tsx` |
| **CREATE** | `frontend/src/components/WalletsPage.tsx` |
| MODIFY | `backend/app/main.py` (register instruments router) |
| MODIFY | `backend/app/models/portfolio.py` (add instruments column) |
| MODIFY | `backend/app/schemas/portfolios.py` (add instruments field) |
| MODIFY | `backend/app/api/endpoints/portfolios.py` (eager-load + validate instruments) |
| MODIFY | `backend/app/engines/strategy_engine.py` (instrument resolution) |
| MODIFY | `docker/postgres/init.sql` (add instruments to portfolios) |
| MODIFY | `frontend/src/App.tsx` (add /wallets route) |
| MODIFY | `frontend/src/components/Layout.tsx` (add Wallets nav link) |
| MODIFY | `frontend/src/components/WalletManager.tsx` (table + portfolio column) |
| MODIFY | `frontend/src/components/PortfolioPage.tsx` (add overview table) |
| MODIFY | `frontend/src/components/StrategyConfigEditor.tsx` (conditional instruments) |
| MODIFY | `frontend/src/api/index.ts` (add instrumentsApi) |
| MODIFY | `frontend/src/types/index.ts` (update Portfolio type) |

---

## Design Decisions

1. **No separate Instrument DB table** — use a static registry file (`instrument_registry.py`). Keeps it simple; can upgrade to DB-backed later if user-defined instruments needed.
2. **Portfolio owns instruments** — strategies inherit. Standalone strategies still self-manage (backward compatible).
3. **Validation = soft** — warn on unknown instruments but allow override (in case user knows a valid symbol not in registry).
4. **Overview table uses existing `GET /portfolios/{id}`** per portfolio (or enriched list endpoint) — avoids new complex endpoint.
5. **Clean-slate rebuild** — no migration chain, schema correct from day one.
