# Trading Bot — Full Rebuild & Test Report

**Date:** 20 May 2026  
**Scope:** Stop all containers → remove volumes → rebuild all images (no cache) → start fresh → comprehensive testing

---

## 1. Build Results

| Image | Status |
|-------|--------|
| `trading-bot-backend` | ✅ Built |
| `trading-bot-celery_worker` | ✅ Built |
| `trading-bot-celery_beat` | ✅ Built |
| `trading-bot-flower` | ✅ Built |
| `trading-bot-frontend` | ✅ Built |
| `timescale/timescaledb:latest-pg16` | ✅ Pulled |
| `redis:7.2-alpine` | ✅ Pulled |
| `nginx:1.25-alpine` | ✅ Pulled |

**All 5 custom images rebuilt from scratch with `--no-cache`. No build errors.**

---

## 2. Container Health (Post-Startup)

| Container | Status | Health |
|-----------|--------|--------|
| `postgres` | ✅ Running | Healthy |
| `redis` | ✅ Running | Healthy |
| `backend` | ✅ Running | Healthy (4 workers) |
| `celery_worker` | ✅ Running | Healthy |
| `celery_beat` | ✅ Running | Healthy |
| `flower` | ✅ Running | Healthy (port 5555) |
| `frontend` | ✅ Running | Serving on port 80 |
| `nginx` | ✅ Running | Proxying on 80/443 |

**All 8 containers operational.**

---

## 3. Unit Test Results

```
898 tests collected
896 passed ✅
2 failed ❌
16 warnings ⚠️
Duration: 7.68s
```

### Failed Tests

#### ❌ FAIL 1: `test_start_without_credentials` (test_phase5_kite_delta.py:213)

```
RuntimeError: There is no current event loop in thread 'MainThread'.
```

**Root Cause:** Test uses deprecated `asyncio.get_event_loop().run_until_complete()` which fails in Python 3.10+ when no event loop exists in the current thread.  
**Severity:** Low — test-only bug, production code unaffected.  
**Fix:** Replace with `asyncio.run(mgr.start([]))` or mark test as `@pytest.mark.asyncio` and use `await`.

#### ❌ FAIL 2: `test_tick_signal_semi_auto` (test_strategy_worker_comprehensive.py:141)

```
AttributeError: 'coroutine' object has no attribute 'first'
```

**Root Cause:** In `strategy_worker.py` line 601, the code calls `_w_result.scalars().first()` inside an async context. The test mock for `session.execute()` returns an `AsyncMock` whose `.scalars()` method returns a coroutine instead of a `ScalarResult`. This also indicates a potential production issue: if `_get_session_maker()` returns an async session in a sync Celery task without proper event loop wrapping, this path may fail at runtime.  
**Severity:** Medium — could affect position sizing for semi-auto strategies in production.  
**Fix:** Ensure the mock correctly returns a sync `.scalars()` result, AND verify that the async session usage inside the Celery worker is properly wrapped with `asyncio.run()` or `loop.run_until_complete()`.

### Warnings (16 total)

All 16 warnings are `RuntimeWarning: coroutine ... was never awaited` from test mocks using `AsyncMockMixin` with sync `db.add()` calls. These are test hygiene issues, not production bugs.

---

## 4. API Endpoint Testing

### Health & Infrastructure

| Endpoint | Method | Status | Response |
|----------|--------|--------|----------|
| `/health` | GET | ✅ 200 | `{"status":"ok","brokers":["delta"]}` |
| `/docs` | GET | ✅ 200 | OpenAPI Swagger UI served |

### Auth

| Endpoint | Method | Status | Notes |
|----------|--------|--------|-------|
| `/api/auth/login` | POST | ✅ 200 | JWT cookie set (HttpOnly, Secure), CSRF token set |
| `/api/auth/register` | POST | ❌ 404 | **Endpoint does not exist** — registration not implemented |
| `/api/auth/me` | GET | ❌ 404 | **Endpoint does not exist** — no "current user" endpoint |

### Core API (Authenticated)

| Endpoint | Method | Status | Response |
|----------|--------|--------|----------|
| `/api/strategies/` | GET | ✅ 200 | `[]` (empty — correct for fresh DB) |
| `/api/instruments/` | GET | ✅ 200 | 63 instruments returned (NSE + crypto + MCX) |
| `/api/trades/` | GET | ✅ 200 | `[]` (empty) |
| `/api/wallets/` | GET | ✅ 200 | `[]` (empty) |
| `/api/portfolios/` | GET | ✅ 200 | `[]` (empty) |

### Data Sources

| Endpoint | Method | Status | Notes |
|----------|--------|--------|-------|
| `/api/data/sources/health` | GET | ✅ 200 | Available (prefix is `/api/data/`, not `/api/data-sources/`) |
| `/api/data/market-ticker` | GET | ✅ 200 | Returns live prices |
| `/api/data/crypto/dashboard` | GET | ✅ 200 | Returns crypto data |

### Nginx Proxy

| Test | Result |
|------|--------|
| nginx → backend health | ✅ Proxied successfully |
| Frontend serving | ✅ Login page served with HTTP 200 |

---

## 5. Runtime Errors (From Live Logs)

### 🔴 BUG: Admin Seed Race Condition (backend startup)

```
sqlalchemy.exc.IntegrityError: duplicate key value violates unique constraint "users_username_key"
DETAIL: Key (username)=(admin) already exists.
ERROR: Application startup failed. Exiting.
```

**Root Cause:** With `--workers 4`, uvicorn spawns 4 processes. Each runs the lifespan (including `_seed_admin()`). Worker 1 creates the admin user. Workers 2-4 also check simultaneously, find no admin, and try to INSERT — hitting a unique constraint violation.  
**Impact:** One or more workers crash on first startup. The container restarts and recovers because the admin already exists from the first worker, but this causes ~10s of downtime on every fresh deployment.  
**Severity:** High — causes startup failures and log noise on every deployment.

**Fix (recommended):**
```python
async def _seed_admin() -> None:
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError
    from app.core.security import hash_password
    from app.models.user import User

    async with _get_session_maker()() as db:
        result = await db.execute(select(User).where(User.role == "admin"))
        if result.scalars().first():
            return

        admin = User(
            username=settings.first_run_admin_username,
            email=f"{settings.first_run_admin_username}@localhost",
            hashed_password=hash_password(settings.first_run_admin_password),
            role="admin",
        )
        db.add(admin)
        try:
            await db.commit()
            logger.info("First-run admin created: %s", settings.first_run_admin_username)
        except IntegrityError:
            await db.rollback()
            logger.info("Admin user already exists (created by another worker).")
```

### 🟡 WARNING: Dhan LTP `AttributeError: 'str' object has no attribute 'get'`

```
Dhan LTP failed for NIFTY
Dhan LTP failed for BANKNIFTY
Dhan LTP failed for SENSEX
NSE Live fallback returned None for SENSEX
```

**Root Cause:** `dhan_market_data.py` line 106 calls `resp.get("data", [])` but the Dhan API sometimes returns a plain string (error message) instead of a dict.  
**Impact:** Price cache refresh fails for these instruments via Dhan, falling back to NSE Live (which works for NIFTY/BANKNIFTY but not SENSEX).  
**Severity:** Medium — SENSEX price is unavailable when Dhan fails.

**Fix:** Add type checking before accessing response:
```python
resp = await asyncio.to_thread(self._client.ticker_data, request_map)
result: dict[str, float] = {}
if not isinstance(resp, dict):
    logger.warning("Dhan ticker_data returned non-dict: %s", type(resp).__name__)
    return result
for item in resp.get("data", []):
    ...
```

---

## 6. Missing Features (Found During Testing)

| Feature | Status | Impact |
|---------|--------|--------|
| `POST /api/auth/register` | ❌ Not implemented | No self-registration — admin must create users |
| `GET /api/auth/me` | ❌ Not implemented | Frontend cannot fetch current user profile |
| SSL certificates | ❌ Missing | Nginx config requires SSL certs in `docker/nginx/ssl/` — HTTPS won't work without them |
| Kite broker | ⚠️ Not configured | `KITE_API_KEY` is empty — only Delta broker active |
| Dhan broker | ⚠️ API errors | Dhan returns string errors for ticker data (likely auth issue) |

---

## 7. Summary Scorecard

| Area | Score | Notes |
|------|-------|-------|
| **Build** | 10/10 | All images build cleanly from scratch |
| **Container Health** | 9/10 | All healthy, but startup race condition causes transient failure |
| **Unit Tests** | 9.5/10 | 896/898 passing (99.8%) |
| **API Endpoints** | 8/10 | Core CRUD works, missing auth/me and register |
| **Data Pipeline** | 7/10 | Dhan errors, SENSEX unavailable, NSE Live fallback works |
| **Security** | 8/10 | JWT + Argon2id + TOTP solid; missing SSL certs for HTTPS |
| **Overall** | 8.5/10 | Production-ready core with a few bugs to fix |

---

## 8. Priority Recommendations

### 🔴 P0 — Fix Before Deploy

1. **Fix admin seed race condition** — Wrap the INSERT in a try/except IntegrityError block (code above). This affects every fresh deployment.

2. **Fix Dhan API response handling** — Add `isinstance(resp, dict)` guard in `dhan_market_data.py:106`. The Dhan API returns string errors when auth fails or rate limits hit.

3. **Fix strategy_worker async session bug** — Line 601 of `strategy_worker.py`: verify that the async session inside Celery tasks works correctly. The `_w_result.scalars()` call may fail in production if the mock failure reflects a real issue.

### 🟡 P1 — Fix Soon

4. **Add `GET /api/auth/me` endpoint** — Frontend needs to fetch the current user's profile (role, username, TOTP status). Currently returns 404.

5. **Fix test `test_start_without_credentials`** — Replace `asyncio.get_event_loop()` with `asyncio.run()`.

6. **Fix test `test_tick_signal_semi_auto`** — Update mock to properly handle async session `.scalars()`.

7. **Generate/configure SSL certificates** — Nginx is configured for HTTPS but no certs exist in `docker/nginx/ssl/`. Self-signed for dev, Let's Encrypt for production.

### 🟢 P2 — Nice to Have

8. **Add `POST /api/auth/register` endpoint** — Enable self-registration (or document that admin-only user creation is by design).

9. **Clean up 16 test warnings** — Fix `RuntimeWarning: coroutine was never awaited` in mocked `db.add()` calls across 6 test files.

10. **Add SENSEX to NSE Live fallback** — NSE Live returns None for SENSEX. Consider adding BSE/jugaad-data as a SENSEX-specific source.
