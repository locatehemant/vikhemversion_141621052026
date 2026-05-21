# Trading Bot — Troubleshooting & Operations Guide

**Version:** 3.0.0  
**Last Updated:** 2026-05-18

---

## Table of Contents

1. [Data Block](#1-data-block)
2. [Strategy Block](#2-strategy-block)
3. [Execution Block](#3-execution-block)
4. [UI Block](#4-ui-block)
5. [Common Errors Reference](#5-common-errors-reference)
6. [Health Check & Monitoring](#6-health-check--monitoring)

---

## 1. Data Block

### Overview
The data block handles market data ingestion from three data sources: **Dhan** (primary — NSE data + options + WebSocket), **NSE Live (jugaad-data)** (fallback for gaps: India VIX, market breadth; also fallback when Dhan is unavailable), and **Delta Exchange** (crypto perpetuals). Kite is **not** used for market data — it is reserved for trade execution only. A smart `DataSourceManager` routes requests with automatic failover.

### Architecture
```
Celery Beat (15s) → refresh_price_cache → DataSourceManager (Dhan → NSE Live fallback / Delta) → Redis Cache (30s TTL)
Celery Beat (180s) → ingest_options_chain → Dhan → NSE Live fallback → Redis + PostgreSQL
Celery Beat (900s) → ingest_funding_rates → Delta → Redis + PostgreSQL
Celery Beat (3600s) → refresh_event_calendar → NSE + RBI → Redis + PostgreSQL
```

### Common Issues

#### Issue: "No price data available for {instrument}"
**Cause:** All data sources failed to fetch price for the instrument.  
**Diagnosis:**
```bash
# Check Redis cache
redis-cli GET "price:NIFTY:latest"

# Check data logs
curl -s http://localhost:8000/api/data/logs?instrument=NIFTY | python -m json.tool

# Check Celery worker logs
docker compose logs celery_worker --tail=50
```
**Resolution:**
1. Check Dhan credentials first (primary data source): `DHAN_CLIENT_ID` and `DHAN_ACCESS_TOKEN` in `.env`
2. NSE Live (jugaad-data) requires no credentials — verify network access to nseindia.com (fallback)
3. For crypto: verify `DELTA_API_KEY` is set
4. Note: Kite (`KITE_API_KEY`) is for **trade execution only** and does not provide market data
5. Verify network connectivity to external APIs
6. Check DataSourceManager health: `GET /api/data/source-health`

#### Issue: Options chain data is stale
**Cause:** Data source adapters not authenticated, NSE market hours ended, or all sources failing.
**Diagnosis:**
```bash
redis-cli TTL "options_chain:NIFTY"
curl -s http://localhost:8000/api/data/source-health | python -m json.tool
```
**Resolution:**
1. Verify Dhan credentials (primary source for option chains with native Greeks)
2. Options chain updates during NSE market hours (9:15 AM – 3:30 PM IST)
3. jugaad-data provides options chain as fallback (no credentials needed)
4. Note: Kite is not used for option chain data

#### Issue: Funding rates not updating
**Cause:** Delta Exchange API credentials missing or API changes.  
**Diagnosis:**
```bash
redis-cli GET "funding_rate:BTCUSDT"
docker compose logs celery_worker | grep "funding"
```
**Resolution:**
1. Verify `DELTA_API_KEY` and `DELTA_API_SECRET` in `.env`
2. Check Delta Exchange API status: `https://api.delta.exchange`
3. Verify instrument names haven't changed (BTCUSDT, ETHUSDT, SOLUSDT)

---

## 2. Strategy Block

### Overview
Strategies run as long-lived Celery tasks with a 5-second polling loop. Each tick: reads price cache → computes signal → (optionally) auto-executes → publishes to WebSocket.

### Architecture
```
Strategy Toggle ON → Redis Lock (10s) → Celery Task Dispatched
  → Poll Loop (5s):
    1. Check Kill Signal (Redis pub/sub)
    2. Check Circuit Breaker (Redis)
    3. Read Price Cache (Redis)
    4. Compute Signal (signal_engine)
    5. Kelly Sizing (kelly_sizer)
    6. Execute (paper_trading / broker)
    7. Write to DB (within transaction)
    8. Publish to WebSocket (Redis pub/sub)
```

### Common Issues

#### Issue: Strategy shows "Running" but no signals generated
**Cause:** Price cache is empty, circuit breaker halted, or signal engine filtered out.  
**Diagnosis:**
```bash
# Check if price data exists
redis-cli GET "price:NIFTY:latest"

# Check circuit breaker status
redis-cli GET "circuit_breaker:{user_id}:daily_sl"
redis-cli GET "circuit_breaker:{user_id}:halted"

# Check Celery worker logs
docker compose logs celery_worker | grep "strategy_id={your_strategy_id}"
```
**Resolution:**
1. Ensure data worker is populating the price cache
2. Reset circuit breaker if halted: admin override via API
3. Lower `min_rr_ratio` in strategy config if signals are filtered
4. Check that strategy's instrument matches a cached price key

#### Issue: Duplicate strategy workers running
**Cause:** Rapid toggle ON/OFF without Redis lock protection.  
**Resolution:** Fixed in current version with `strategy_lock:{id}` Redis lock (10s TTL).  
If duplicates persist:
```bash
# Check running Celery tasks
celery -A app.workers.celery_app inspect active

# Revoke duplicates
celery -A app.workers.celery_app control revoke {task_id}
```

#### Issue: Strategy toggle fails with timeout
**Cause:** Redis connection issues or Celery broker unavailable.  
**Diagnosis:**
```bash
redis-cli ping
docker compose ps celery_worker
```
**Resolution:**
1. Restart Redis: `docker compose restart redis`
2. Restart Celery workers: `docker compose restart celery_worker`
3. Check Redis URL in `.env` matches the running Redis instance

#### Issue: Circuit breaker halts all strategies
**Cause:** 3 SL hits in one day, 8% weekly drawdown, or 15% monthly drawdown.  
**Resolution:**
```bash
# Check halt status
redis-cli GET "circuit_breaker:{user_id}:halted"

# Admin override for monthly halt
POST /api/strategies/{id}/toggle (admin only after manual review)
```

---

## 3. Execution Block

### Overview
Order execution happens through two paths:
- **Paper Trading:** Simulated execution via `PaperTradingEngine` with 0.05% slippage + 0.05% commission
- **Live Trading:** Via Kite Connect (equity) or Delta Exchange (crypto) broker adapters

### Architecture
```
Signal → Kelly Position Sizing → Wallet Balance Check (SELECT FOR UPDATE)
  → Paper Path: PaperTradingEngine.submit_market_order()
  → Live Path: BrokerAdapter.place_order() → Broker API
  → Record Trade + Update Wallet (atomic transaction)
  → Publish trade_opened event (Redis → WebSocket)
```

### Common Issues

#### Issue: Trade executes but wallet balance unchanged
**Cause:** In previous versions, wallet deduction was not atomic with trade creation. Now fixed with `SELECT FOR UPDATE` and single-transaction commit.  
**Diagnosis:**
```sql
-- Check wallet balance
SELECT balance FROM wallets WHERE user_id = '{user_id}' AND wallet_type = 'paper';

-- Check recent trades
SELECT entry_price, quantity, status FROM trades
WHERE user_id = '{user_id}' ORDER BY created_at DESC LIMIT 5;
```
**Resolution:** This is fixed in the current version. If issue persists, check Celery worker logs for transaction errors.

#### Issue: Kill switch executed but positions still open
**Cause:** Broker API timeout during position close, or kill signal not delivered.  
**Diagnosis:**
```bash
# Check kill signal delivery
redis-cli SUBSCRIBE "kill:{user_id}"

# Check kill switch logs
docker compose logs backend | grep "Kill Switch"
```
**Resolution:**
1. Retry kill switch execution
2. Manually check broker dashboard for open positions
3. Contact broker support if API is unresponsive
4. Kill switch publishes to `kill:{user_id}` Redis channel — all strategy workers listen for this

#### Issue: "Insufficient balance" for live trading
**Cause:** Wallet balance too low for the computed position size.  
**Diagnosis:**
```bash
# Check wallet
curl -s http://localhost:8000/api/wallets/ -H "Authorization: Bearer {token}"
```
**Resolution:**
1. Add funds to wallet via `PATCH /api/wallets/{id}`
2. Reduce position sizing method from `kelly` to `half_kelly` or `fixed`
3. Reduce `max_single_trade_pct` in strategy config

#### Issue: Kite order placement fails
**Cause:** Access token expired (24h TTL), market hours restrictions, or order rejection.  
**Diagnosis:**
```bash
redis-cli TTL "kite_access_token:local"
docker compose logs backend | grep "Kite"
```
**Resolution:**
1. Re-authenticate: `GET /api/auth/kite/login-url` → complete OAuth flow
2. Check market hours (MIS orders only during 9:15 AM - 3:30 PM IST)
3. Verify order parameters (quantity, price, product type)

---

## 4. UI Block

### Overview
React 18 SPA with Zustand state management, Axios HTTP client, and WebSocket real-time updates.

### Architecture
```
React App → Axios (JWT interceptor) → nginx → FastAPI Backend
WebSocket: Browser → ws://host/ws/{user_id}?token=jwt → Redis Pub/Sub
State: Zustand stores (authStore, strategyStore)
Error Handling: ErrorBoundary (catches React errors) + toast notifications
```

### Common Issues

#### Issue: "Invalid credentials" on login despite correct password
**Cause:** Rate limiting (5 req/min), account deactivated, or TOTP required.  
**Diagnosis:**
1. Check if rate limited: wait 60 seconds and retry
2. Check account status in admin panel
3. If TOTP is configured, enter the 2FA code
**Resolution:**
1. Wait for rate limit window to reset (1 minute)
2. Admin can re-activate the account
3. Use authenticator app for TOTP codes

#### Issue: WebSocket disconnects frequently
**Cause:** Network instability, nginx timeout, or JWT expired.  
**Diagnosis:**
1. Open DevTools → Network → WS tab
2. Check for close codes: 1008 = auth failure, 1006 = abnormal
**Resolution:**
1. WebSocket auto-reconnects with 3-second delay (built-in)
2. If 1008: re-login to get fresh JWT
3. Check nginx config: `proxy_read_timeout` should be ≥ 300s

#### Issue: Data not updating in dashboard
**Cause:** WebSocket disconnected, Celery workers stopped, or Redis pub/sub broken.  
**Diagnosis:**
1. Check WS connection status in DevTools
2. Check Celery workers: `docker compose ps celery_worker`
3. Check Redis: `redis-cli SUBSCRIBE "signals:{user_id}"` — send test message
**Resolution:**
1. Refresh the page to re-establish WebSocket
2. Restart Celery: `docker compose restart celery_worker`
3. Restart Redis: `docker compose restart redis`

#### Issue: UI shows error but no details
**Cause:** Previous version lacked ErrorBoundary and log links.  
**Resolution (now fixed):**
1. **ErrorBoundary** catches React crashes and shows:
   - Error message and stack trace
   - "View System Logs" link to `/api/data/logs`
   - "Retry" button to re-render the component
   - "Reload Page" button as last resort
2. **Toast errors** now include correlation IDs from `X-Request-ID` header
3. **API error responses** include log URLs in the detail message
4. Navigate to **Data Sources → View Logs** for data-related errors

#### Issue: Admin deletes user but they still appear in the list
**Cause:** Critical bug in previous version — `db.delete(user)` was not awaited.  
**Resolution (now fixed):**
1. `await db.delete(user)` is now called correctly
2. Post-delete verification: backend confirms deletion before returning 204
3. Frontend re-fetches user list after successful deletion
4. If issue persists: hard-refresh the browser (Ctrl+Shift+R)

---

## 5. Common Errors Reference

| Error | HTTP Code | Cause | Resolution |
|---|---|---|---|
| "Invalid or expired token" | 401 | JWT expired or invalid | Re-login |
| "Admin only" | 403 | Non-admin accessing admin endpoint | Use admin account |
| "Username or email already exists" | 409 | Duplicate user creation | Use unique username/email |
| "TOTP code required" | 401 | 2FA enabled but code not provided | Enter TOTP from authenticator |
| "No broker adapters registered" | 503 | No API keys configured | Set KITE_API_KEY/DELTA_API_KEY/DHAN creds |
| "Strategy not found" | 404 | Deleted or wrong user's strategy | Check strategy ID and ownership |
| "Wallet not found" | 404 | Deleted wallet or wrong owner | Check wallet ID and ownership |
| "Rate limit exceeded" | 429 | Too many requests | Wait 60 seconds |
| "Backtesting engine not available" | 501 | backtrader not installed | Install backtrader package |

---

## 6. Health Check & Monitoring

### Quick Health Check
```bash
curl http://localhost:8000/health
# Expected: {"status":"ok","brokers":["kite","delta"]}
```

### Component Status Check
```bash
# All services running
docker compose ps

# Backend logs
docker compose logs backend --tail=20

# Celery worker health
celery -A app.workers.celery_app inspect ping

# Redis connectivity
redis-cli ping

# Database connectivity
docker compose exec postgres psql -U tradingbot -c "SELECT 1"

# Flower monitoring (Celery dashboard)
# Open: http://localhost:5555
```

### Log Locations
| Component | Log Location |
|---|---|
| Backend (FastAPI) | `docker compose logs backend` |
| Celery Worker | `docker compose logs celery_worker` |
| Celery Beat | `docker compose logs celery_beat` |
| nginx | `docker compose logs nginx` |
| PostgreSQL | `docker compose logs postgres` |
| Redis | `docker compose logs redis` |
| Frontend (dev) | Browser DevTools → Console |

### Monitoring Checklist (Daily)
- [ ] Health endpoint returns `{"status":"ok"}`
- [ ] All Docker services are running (`docker compose ps`)
- [ ] Kite access token is fresh (`redis-cli TTL "kite_access_token:local"`)
- [ ] Price cache is updating (`redis-cli TTL "price:NIFTY:latest"`)
- [ ] No circuit breaker halts (`redis-cli KEYS "circuit_breaker:*:halted"`)
- [ ] Celery workers are responsive (`celery inspect ping`)
- [ ] No errors in the last hour of logs
