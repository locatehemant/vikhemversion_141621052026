# Trading Bot — Architecture & Security Guide
## Component Relationships, Data Flows & Default Credentials

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Component Map](#2-component-map)
3. [Service-by-Service Breakdown](#3-service-by-service-breakdown)
4. [How Components Communicate](#4-how-components-communicate)
5. [Data Flow: A Trade End-to-End](#5-data-flow-a-trade-end-to-end)
5½. [DataSourceManager Failover Chain](#5½-datasourcemanager-failover-chain)
6. [Default Credentials — Complete Reference](#6-default-credentials--complete-reference)
7. [Security Hardening Checklist](#7-security-hardening-checklist)
8. [Environment Variables Reference](#8-environment-variables-reference)
9. [Redis Key Naming Patterns](#9-redis-key-naming-patterns)

---

## 1. System Overview

The application is a **microservices stack** running inside Docker containers. Every service is isolated and communicates over an internal Docker network. Only nginx is exposed to your browser.

```
Browser (http://localhost)
       │
       ▼
  ┌─────────┐
  │  nginx  │  ← Port 80 (only public-facing port)
  └────┬────┘
       │ routes /api/* → backend
       │ routes /*     → frontend
       ▼
  ┌──────────┐      ┌────────────────┐
  │ frontend │      │    backend     │ ← Port 8000 (internal only)
  │ (React)  │      │   (FastAPI)    │
  └──────────┘      └───┬────────────┘
                        │
                    ┌─────────┼──────────┬──────────────┐
                    ▼         ▼          ▼              ▼
            ┌────────┐ ┌────────┐ ┌────────────────┐ ┌────────────┐
            │Postgres│ │ Redis  │ │ celery_worker  │ │ celery_beat│
            │  +     │ │(cache/ │ │  (background   │ │ (scheduler)│
            │Timescale│ │queue) │ │   tasks)       │ └────────────┘
            └────────┘ └────────┘ └────────────────┘
                                                                   │
                                                                   ▼
                                                         ┌────────────┐
                                                         │   flower   │
                                                         │ (monitor)  │
                                                         └────────────┘
```

---

## 2. Component Map

```
trading-bot/
├── docker-compose.yml          ← Defines all 9 services
├── docker-compose.prod.yml     ← Production overrides (SSL, scaling)
├── .env                        ← ALL secrets and config (never commit this)
├── start.bat                   ← Windows one-click launcher
├── start.sh                    ← Linux one-click launcher
│
├── backend/                    ← Python FastAPI application
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini             ← Alembic migration config
│   ├── alembic/                ← Database migration scripts
│   │   ├── env.py
│   │   └── versions/
│   └── app/
│       ├── main.py             ← App factory + first-run admin seeding
│       ├── core/
│       │   ├── config.py       ← Reads .env → Settings object (Pydantic v2)
│       │   ├── auth.py         ← JWT token generation/validation
│       │   ├── database.py     ← SQLAlchemy 2.0 async engine (PostgreSQL + TimescaleDB)
│       │   ├── security.py     ← Argon2id password hashing, AES-256-GCM encryption
│       │   ├── risk_manager.py ← Circuit breaker (daily/weekly/monthly halts)
│       │   ├── kill_switch.py  ← Emergency stop logic
│       │   └── notifications.py ← Telegram/email alert dispatch
│       ├── models/             ← Database tables (SQLAlchemy ORM)
│       │   ├── user.py         ← User accounts, roles, TOTP secrets
│       │   ├── strategy.py     ← Trading strategies config
│       │   ├── trade.py        ← Individual trade records + pending signals
│       │   ├── wallet.py       ← Paper/live wallet balances
│       │   ├── portfolio.py    ← Portfolio groupings + allocations
│       │   ├── audit_log.py    ← Security audit trail + market events
│       │   └── custom_instrument.py ← User-defined custom instruments
│       ├── schemas/            ← Pydantic request/response models
│       │   ├── __init__.py     ← Shared schemas (BacktestRequest, etc.)
│       │   ├── strategy_config.py ← Strategy configuration schema
│       │   └── multi_leg.py    ← Multi-leg options strategy schemas
│       ├── api/
│       │   ├── router.py       ← API router aggregation
│       │   ├── deps.py         ← Dependency injection (DBSession, CurrentUser, Redis)
│       │   └── endpoints/
│       │       ├── auth.py          ← Login, register, TOTP setup/verify
│       │       ├── users.py         ← User CRUD (admin only)
│       │       ├── strategies.py    ← Strategy CRUD + backtest + optimize
│       │       ├── trades.py        ← Manual trades, signal approve/reject
│       │       ├── portfolios.py    ← Portfolio CRUD + performance
│       │       ├── wallets.py       ← Wallet management
│       │       ├── instruments.py   ← Instrument search, info, live-search
│       │       ├── data_sources.py  ← Data source status + health + switching
│       │       ├── kill.py          ← Kill switch activate/reset
│       │       ├── kite_postback.py ← Kite OAuth callback + token health
│       │       ├── multi_leg.py     ← Multi-leg strategy endpoints
│       │       └── ws.py           ← WebSocket real-time feed
│       ├── engines/
│       │   ├── types.py             ← BacktestResult dataclass
│       │   ├── signal_engine.py     ← Indicator computation + 2:1 R:R signal generation
│       │   ├── strategy_rules.py    ← Rule evaluation engine
│       │   ├── vectorbt_engine.py   ← Backtesting + optimization (vectorbt)
│       │   ├── greeks_engine.py     ← Black-Scholes Greeks (Δ/Γ/θ/V/ρ)
│       │   ├── kelly_sizer.py       ← Kelly criterion position sizing
│       │   ├── max_pain.py          ← Options max pain + PCR signal
│       │   ├── multi_leg_builder.py ← Multi-leg options strategy builder
│       │   ├── paper_trading.py     ← Simulated trade execution with commission modeling
│       │   └── indicators/
│       │       └── vwap.py          ← Volume-Weighted Average Price indicator
│       ├── brokers/
│       │   ├── base.py         ← Abstract BrokerAdapter interface
│       │   ├── kite_adapter.py ← Zerodha Kite Connect (NSE/BSE equity + F&O)
│       │   ├── delta_adapter.py ← Delta Exchange (crypto perpetuals)
│       │   └── dhan_adapter.py ← Dhan (NSE equities + F&O)
│       ├── data/
│       │   ├── source_manager.py     ← DataSourceManager — smart routing with auto-failover
│       │   ├── dhan_market_data.py   ← Dhan API: LTP, quotes, option chains, historical
│       │   ├── dhan_websocket.py     ← Dhan real-time tick WebSocket
│       │   ├── kite_websocket.py     ← Kite ticker WebSocket → Redis pub/sub
│       │   ├── delta_websocket.py    ← Delta Exchange WebSocket (crypto ticks)
│       │   ├── nse_data.py           ← NSE Live via jugaad-data (free, no auth)
│       │   ├── historical_router.py  ← Routes historical data requests to best source
│       │   ├── instrument_registry.py ← Instrument metadata, lot sizes, has_options flags
│       │   ├── event_calendar.py     ← Market hours, holidays, trading windows
│       │   └── funding_rate.py       ← Crypto perpetual funding rates
│       └── workers/
│           ├── celery_app.py       ← Celery configuration + Redis broker + queue routing
│           ├── strategy_worker.py  ← Full signal loop: price → signal → size → execute → DB → WS
│           ├── data_worker.py      ← options_chain / funding_rates / events / price_cache
│           ├── kite_ticker_worker.py ← Kite WebSocket connection management
│           ├── beat_tasks.py       ← Periodic tasks (signal expiry sweep)
│           └── trade_monitor.py    ← Trade execution monitoring
│
├── frontend/                   ← React 18 + TypeScript + Vite
│   ├── Dockerfile
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   └── src/
│       ├── main.tsx            ← Entry point
│       ├── App.tsx             ← Router: 10 routes (9 protected + login)
│       ├── api/
│       │   ├── client.ts       ← Axios HTTP client (baseURL: /api)
│       │   └── index.ts        ← Typed API call functions
│       ├── stores/
│       │   ├── authStore.ts    ← Zustand: JWT token, user info
│       │   └── strategyStore.ts ← Zustand: strategies state
│       ├── types/
│       │   └── index.ts        ← Shared TypeScript type definitions
│       ├── hooks/
│       │   └── useWebSocket.ts ← WebSocket connection hook
│       ├── pages/
│       │   ├── LoginPage.tsx        ← Public login page
│       │   ├── DashboardPage.tsx    ← Strategy overview + signals
│       │   ├── StrategyDetailPage.tsx ← Individual strategy detail
│       │   ├── OptionsPage.tsx      ← Options chain viewer + Greeks + PCR
│       │   ├── CryptoPage.tsx       ← Crypto perpetuals dashboard
│       │   ├── PortfolioPage.tsx    ← Portfolio analytics
│       │   ├── WalletsPage.tsx      ← Wallet management
│       │   ├── DataSourcesPage.tsx  ← Data source health monitor
│       │   ├── AdminPage.tsx        ← User/system administration
│       │   └── ProtectedRoute.tsx   ← Auth guard wrapper
│       └── components/
│           ├── Layout.tsx               ← App shell + navigation
│           ├── StrategyDashboard.tsx     ← Strategy list + P&L + market filter
│           ├── StrategyCreateModal.tsx   ← New strategy wizard
│           ├── StrategyConfigEditor.tsx  ← Strategy parameter editor
│           ├── StrategyTemplates.tsx     ← Pre-built strategy templates (India + Crypto)
│           ├── StrategyComparisonChart.tsx ← Multi-strategy comparison
│           ├── StrategyAlertBanner.tsx   ← Strategy alert notifications
│           ├── BacktestPanel.tsx         ← Backtest results display
│           ├── OptionsChainPanel.tsx     ← Live options chain (all Greeks, OI, Volume, Bid/Ask)
│           ├── StrikeChainPicker.tsx     ← Strike selection for trades
│           ├── GreeksSummary.tsx         ← Aggregate Greeks summary
│           ├── MultiLegBuilder.tsx       ← Options strategy constructor
│           ├── SignalActionPopup.tsx     ← Signal approval + Kelly sizing details
│           ├── PortfolioDashboard.tsx    ← Portfolio analytics
│           ├── PortfolioOverviewTable.tsx ← Portfolio table view
│           ├── WalletManager.tsx         ← Wallet CRUD
│           ├── WalletSelector.tsx        ← Wallet dropdown picker
│           ├── DataSourcePanel.tsx       ← Per-source status panel
│           ├── DataSourceHealthBar.tsx   ← Source health indicator
│           ├── MarketTicker.tsx          ← Live market ticker strip
│           ├── InstrumentSearch.tsx      ← Live instrument search bar
│           ├── KiteLoginButton.tsx       ← Kite OAuth login flow
│           ├── KillSwitch.tsx           ← Emergency stop button
│           ├── TotpSetupModal.tsx        ← TOTP 2FA setup wizard
│           ├── AddUserModal.tsx          ← Admin user creation dialog
│           ├── AdminPanel.tsx           ← Admin user management panel
│           └── ErrorBoundary.tsx         ← React error boundary
│
└── docker/
    ├── nginx/
    │   └── nginx.conf          ← Reverse proxy rules
    └── postgres/
        └── init.sql            ← Database initialization
```

---

## 3. Service-by-Service Breakdown

### Service 1: nginx (Reverse Proxy)
- **Image**: `nginx:1.25-alpine`
- **Purpose**: Single entry point for all HTTP traffic. Routes requests to the right service.
- **Port exposed**: `80` (the only port the outside world sees)
- **Routing rules**:
  - `GET/POST /api/*` → forwarded to backend:8000 with `/api/` prefix preserved
  - `GET /health` → nginx responds directly (no backend needed)
        - `GET /*` → forwarded to frontend:80
  - `WS /ws/*` → WebSocket upgrade forwarded to backend
- **Config file**: `docker/nginx/nginx.conf`
- **Credentials used**: None

---

### Service 2: frontend (React UI)
- **Image**: Built from `frontend/Dockerfile` using Node 20 (multi-stage build)
- **Framework**: React 18 + TypeScript + Vite
- **State management**: Zustand
- **Charts**: lightweight-charts + Recharts
- **Port**: 80 (internal only — nginx proxies to it)
- **Auth**: Stores JWT token in memory (Zustand store). Token sent as `Authorization: Bearer <token>` header on every API call.
- **Routes** (9 protected + 1 public):
  - `/login` — public login page
  - `/` or `/strategies` — StrategyDashboard (market filter: All / India / Crypto)
  - `/strategies/:id` — Individual strategy detail + backtest
  - `/options` — Options chain viewer (full Greeks, PCR, max pain, expiry selector)
  - `/crypto` — Crypto perpetuals dashboard
  - `/portfolio` — Portfolio analytics + groupings
  - `/wallets` — Wallet management (paper + live)
  - `/data-sources` — Data source health monitor
  - `/admin` — User + system administration
- **Key behaviour**:
  - On login: calls `POST /api/auth/login` → stores returned `access_token`
  - All subsequent API calls include the token
  - If token expires (8-hour default), user is redirected to login
  - WebSocket connection to `ws://localhost/ws/` for real-time updates

---

### Service 3: backend (FastAPI)
- **Image**: Built from `backend/Dockerfile` using Python 3.11
- **Framework**: FastAPI 0.111 + Pydantic v2 + SQLAlchemy 2.0 async
- **Port**: 8000 (internal only — accessed via nginx)
- **Workers**: 4 uvicorn workers (production mode)
- **On startup**:
  1. Creates all database tables (if they don't exist)
  2. Seeds first-run admin user (if `FIRST_RUN_ADMIN_USERNAME` env var set and no admin exists)
- **Auth mechanism**: JWT tokens (PyJWT HS256), 8-hour expiry; `jti` UUID claim included
- **Password storage**: Argon2id (argon2-cffi) — never stored in plaintext
- **Broker API secrets**: AES-256-GCM encrypted before database storage using `ENCRYPTION_KEY`; version byte (`\x01`) prepended to support future key rotation
- **Rate limiting**: SlowAPI (5 req/min per IP on `/auth/login`)
- **Async**: All database and broker calls are non-blocking (asyncpg driver)
- **API Endpoints** (12 route groups):

  | Route prefix | File | Operations |
  |---|---|---|
  | `/auth/` | `auth.py` | Login, register, TOTP setup/verify |
  | `/users/` | `users.py` | User CRUD (admin only) |
  | `/strategies/` | `strategies.py` | Strategy CRUD, toggle, backtest, optimize |
  | `/trades/` | `trades.py` | Manual trades, signal approve/reject |
  | `/portfolios/` | `portfolios.py` | Portfolio CRUD, assignment, performance |
  | `/wallets/` | `wallets.py` | Wallet management + balance tracking |
  | `/instruments/` | `instruments.py` | Search, info, live-search (Dhan fallback) |
  | `/data/` | `data_sources.py` | Source status, health, switching |
  | `/kill/` | `kill.py` | Emergency stop all strategies |
  | `/auth/kite/`, `/kite/` | `kite_postback.py` | OAuth callback, token health |
  | `/multi-leg/` | `multi_leg.py` | Multi-leg options strategy builder |
  | `/ws/` | `ws.py` | WebSocket real-time updates |

- **Broker integrations** (3):

  | Broker | Adapter file | Markets | Purpose |
  |---|---|---|---|
  | **Zerodha Kite** | `brokers/kite_adapter.py` | NSE/BSE equity + F&O | **Trade execution only** + OAuth login |
  | **Delta Exchange** | `brokers/delta_adapter.py` | Crypto perpetuals | Crypto trading |
  | **Dhan** | `brokers/dhan_adapter.py` | NSE equities + F&O | **Primary market data** + live trading |

- **Data sources** (4) — managed by `DataSourceManager` with automatic failover:

  | Source | Role | Files | Auth Required | Provides |
  |---|---|---|---|---|
  | **Dhan** | **Primary** | `data/dhan_market_data.py`, `data/dhan_websocket.py` | Yes (`DHAN_CLIENT_ID` + `DHAN_ACCESS_TOKEN`) | LTP, quotes, option chains (with native Greeks), historical OHLCV, WebSocket ticks |
  | **NSE Live** | **Fallback** | `data/nse_data.py` | No (free via `jugaad-data`) | India VIX, market breadth; fallback for LTP/historical/option chains when Dhan is unavailable |
  | **Delta** | **Crypto only** | `data/delta_websocket.py` | Yes (`DELTA_API_KEY`) | Crypto perpetual ticks, funding rates |

  > **Note:** Kite (`data/kite_websocket.py`) provides WebSocket ticks → Redis pub/sub but is **not** used in the data failover chain. Kite is reserved exclusively for trade execution.

  See [DataSourceManager Failover Chain](#datasourcemanager-failover-chain) below for routing logic.

---

### Service 4: celery_worker (Background Tasks)
- **Image**: Same Docker image as backend (same `requirements.txt`)
- **Framework**: Celery 5.4 + Redis as message broker
- **Concurrency**: 4 worker processes
- **What it runs**:
  - `strategy_worker.py` — per-active-strategy loop: circuit breaker → Redis price cache → `compute_signal()` → confidence scoring → `kelly_sizer` (half-Kelly + VIX multiplier + lot-size rounding) → paper/live execution → DB write → WebSocket push
  - `data_worker.py` — four Celery Beat tasks:
    - `ingest_options_chain` — enriches strikes with Greeks (Δ/Γ/θ/V/ρ), IV, moneyness labels, POP, breakeven%, upserts `options_chain` table
    - `ingest_funding_rates` — upserts `funding_rates` table for BTC/ETH/SOL
    - `refresh_event_calendar` — NSE corporate actions + RBI MPC events
    - `refresh_price_cache` — fetches LTP for all tracked instruments every 15 s via DataSourceManager failover chain, caches in Redis (`price:{instrument}:latest`)
  - `kite_ticker_worker.py` — manages Kite WebSocket connection lifecycle
  - `beat_tasks.py` — periodic signal expiry sweep (publishes `signal_expired` events)
  - `trade_monitor.py` — monitors trade execution status
- **Queue priority**: `kill_queue` has higher priority than `default` — Kill Switch commands are always processed first
- **No port exposed** — only communicates via Redis and PostgreSQL

---

### Service 5: celery_beat (Periodic Scheduler)
- **Image**: Same Docker image as backend/celery_worker
- **Framework**: Celery Beat
- **Purpose**: Schedules recurring tasks for ingestion, cache refresh, signal expiry sweep, and periodic maintenance
- **No port exposed** — publishes scheduled jobs to Redis queues

---

### Service 6: flower (Celery Monitoring)
- **Image**: Same Docker image as backend/celery_worker (with `flower` installed)
- **Purpose**: Queue/task/worker observability for Celery
- **Port**: 5555 (internal-only by default via `expose`)
- **No host port mapping by default**

---

### Service 7: postgres (Database)
- **Image**: `timescale/timescaledb:latest-pg16`
- **Purpose**: Persistent storage for all application data
- **TimescaleDB**: Extension for efficient time-series data (trade history, OHLCV data)
- **Port**: 5432 (internal only — not exposed to host by default in production)
- **Max connections**: 200
- **Tables**:
  - `users` — user accounts, roles, TOTP secrets
  - `strategies` — strategy configurations + status
  - `trades` — trade records (entry/exit/P&L) + pending signals
  - `wallets` — paper and live wallet balances
  - `portfolios` — portfolio groupings + allocations
  - `custom_instruments` — user-defined instruments
  - `audit_logs` — security events (login, kill switch, admin actions)
  - `market_events` — market open/close events
- **Volume**: `postgres_data` (persists across restarts)

---

### Service 8: redis (Cache & Message Queue)
- **Image**: `redis:7.2-alpine`
- **Persistence**: appendonly AOF (password-protected)
- **Three roles**:
  1. **Celery broker**: Celery workers receive task messages via Redis queues
  2. **Price cache**: Real-time LTP and options chain data with TTL
  3. **Circuit breaker state**: Daily SL count, halt flags stored as Redis keys (namespaced by user ID and date)
- **Port**: 6379 (internal only)
- **Volume**: `redis_data` (persists across restarts)
- **Key naming patterns**: See [Redis Key Naming Patterns](#redis-key-naming-patterns) below.

---

### Service 9: cloudflared (Cloudflare Tunnel) — Optional
- **Image**: `cloudflare/cloudflared:latest`
- **Profile**: `tunnel` (only starts when explicitly activated)
- **Purpose**: Secure tunnel to expose the app to the internet without port forwarding
- **Config**: `CLOUDFLARE_TUNNEL_TOKEN` env var
- **No port exposed** — outbound-only connection to Cloudflare edge

---

## 4. How Components Communicate

```
┌─────────────────────────────────────────────────────────────────────┐
│                        BROWSER SESSION                              │
│                                                                      │
│  User logs in → JWT token stored in Zustand (memory only)           │
│  Every API call adds: Authorization: Bearer <token>                 │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ HTTPS (HTTP in dev)
                               ▼
                         ┌──────────┐
                         │  nginx   │  ← Port 80/443
                         └────┬─────┘
              /api/*          │         /*
         ┌────────────────────┤     ┌───────────┐
         ▼                    │     ▼           │
   ┌──────────┐               │ ┌──────────┐   │
   │ backend  │◄──────────────┘ │ frontend │   │
   │ FastAPI  │                 └──────────┘   │
   └────┬─────┘                                │
        │                                      │
   ┌────┼───────────────────────────────┐      │
   │    │    │              │           │      │
   ▼    ▼    ▼              ▼           ▼      │
┌──────┐ ┌────────┐  ┌──────────────────────┐  │
│Redis │ │Postgres│  │  External APIs        │  │
└───┬──┘ └────────┘  │  ┌─────────────────┐ │  │
    │                │  │ Kite Connect    │ │  │
    │ Celery tasks   │  │ Dhan API        │ │  │
    ▼                │  │ Delta Exchange  │ │  │
┌────────────────┐   │  │ NSE Live (free) │ │  │
│ celery_worker  │   │  └─────────────────┘ │  │
│                │──►│  DataSourceManager    │  │
│ • strategy loop│   │  auto-failover       │  │
│ • data fetcher │   └──────────────────────┘  │
│ • kite ticker  │                             │
└────────────────┘◄────────────────────────────┘
                     WebSocket pushes to frontend
```

### Communication protocols

| From → To | Protocol | What's sent |
|---|---|---|
| Browser → nginx | HTTP/WebSocket | All user requests |
| nginx → backend | HTTP proxy | REST API calls |
| nginx → frontend | HTTP proxy | Page and asset requests |
| backend → PostgreSQL | asyncpg (TCP) | SQL queries (async, non-blocking) |
| backend → Redis | redis-py async (TCP) | Cache reads/writes, task publishing |
| celery_worker → Redis | redis-py (TCP) | Task consumption, price cache, pub/sub |
| celery_worker → PostgreSQL | asyncpg (TCP) | Trade writes, signal storage |
| celery_worker → Dhan API | HTTPS | LTP, option chains, historical data, order placement |
| celery_worker → Kite API | HTTPS + WebSocket | Order placement, market data, real-time ticks |
| celery_worker → Delta API | HTTPS + WebSocket | Crypto order placement, perpetual ticks |
| celery_worker → NSE Live | HTTPS | Live quotes, option chains, historical OHLCV (free, no auth) |
| backend → frontend | WebSocket | Real-time price/signal/P&L updates |

---

## 5. Data Flow: A Trade End-to-End

Here is exactly what happens from strategy creation to trade execution:

```
1. USER creates strategy (frontend)
        │
        ▼
2. POST /api/strategies → backend saves to PostgreSQL
        │
        ▼
3. celery_worker picks up the strategy (polls every 5 seconds via POLL_INTERVAL)
        │
        ▼
4. data_worker.refresh_price_cache runs on its own 15-second Beat schedule,
   writing price:{instrument}:latest into Redis.
   strategy_worker reads from this Redis cache each tick — no direct broker calls per tick.
        │
        ▼
5. signal_engine.compute_signal() called:
   - Finds S/R levels from price history
   - Computes SL = min(S/R distance, 1% capital)
   - Validates R:R ≥ 2.0
   - Returns TradeSignal (with suggested_quantity, confidence_score, guiding_factors) or None
        │
        ▼
6. strategy_worker computes position sizing at signal time (before DB insert):
   - Fetches VIX from Redis for volatility adjustment
   - kelly_sizer.get_position_size() — half-Kelly with VIX multiplier
   - Rounds to lot size (from instrument_registry)
   - Applies hard caps (5% single trade, 20% per instrument)
   - Computes confidence score (0–100) from R:R + Kelly edge + VIX + indicator alignment
   - Populates guiding_factors list (ema_cross, rsi_*, vix_*, donchian_*, pcr_*, etc.)
        │
        ▼
7. risk_manager.CircuitBreaker.is_halted() called:
   - Checks Redis for daily SL count, weekly/monthly drawdown
   - Thresholds are configurable per settings (DAILY_SL_LIMIT, WEEKLY_DRAWDOWN_PCT, etc.)
   - Returns halt reason if applicable
        │
   ┌────┴────────────────────────────────────────┐
   │ HALTED?                                      │
   │ Yes → log audit event, notify Telegram       │
   │ No  → continue                               │
   └────┬────────────────────────────────────────┘
        │
        ▼
8. Wallet type check:
   - paper → paper_trading.PaperTradingEngine.submit_market_order()
             charges commission_pct on open and close legs
             writes Trade to DB
   - semi-auto → signal stored in Redis pending_signal:{strategy_id} + WS notification sent;
                 user must approve in StrategyDashboard
   - auto/real  → broker.place_order() → Kite/Delta API (with retry + error classification)
                  writes Trade to DB
        │
        ▼
9. WebSocket pushes trade notification to browser
        │
        ▼
10. If SL hit → risk_manager.record_sl_hit():
    - Increments Redis daily SL counter
    - If counter reaches 3 → sets halt flag → all strategies stop
        │
        ▼
11. Telegram notification sent (if configured)
```

---

## 5½. DataSourceManager Failover Chain

The `DataSourceManager` (`backend/app/data/source_manager.py`) is the central hub for all market data. Dhan is the **primary** source for all NSE data. NSE Live (jugaad-data) serves as a **fallback** and is the sole source for India VIX and market breadth (Dhan gaps). Kite is **not** used for market data — it is reserved exclusively for trade execution.

### Source Priority Chains

| Data Request | Chain (in order) | Notes |
|---|---|---|
| **NSE equity/index live price** | Dhan → NSE Live (jugaad-data) | Kite excluded — execution only |
| **NSE option chain** | Dhan → NSE Live (jugaad-data) | Dhan provides native Greeks (Δ/Γ/θ/V) |
| **NSE historical OHLCV** | Dhan → NSE Live (jugaad-data) | Dhan includes OI data |
| **India VIX** | NSE Live only | No Dhan equivalent (documented gap) |
| **Market breadth (adv/dec)** | NSE Live only | No Dhan equivalent (documented gap) |
| **Crypto perpetuals** | Delta Exchange (sole source) | No failover for crypto |

### Health Tracking

Each source maintains a `SourceHealth` state:
- **Healthy → Unhealthy**: 3 consecutive failures marks a source as unhealthy
- **Unhealthy → Healthy**: Automatic retry after 60-second cooldown
- **Metrics tracked**: `consecutive_failures`, `total_requests`, `total_failures`, `last_success`, `last_failure`

### Pre-flight Source Check

When a strategy is activated, `strategy_worker._preflight_source_check()` verifies at least one data source can serve the instrument before entering the main loop. If all sources fail, the strategy fails fast with detailed per-source diagnostics (configured/healthy/error).

### Source Configuration

| Source | Role | Auth Requirement | Config Variables |
|---|---|---|---|
| **Dhan** | Primary data | `DHAN_CLIENT_ID` + `DHAN_ACCESS_TOKEN` | Always-on if credentials set |
| **NSE Live** | Fallback + VIX/breadth | None (free) | Always available |
| **Kite** | Execution only | OAuth login (browser flow) | `KITE_API_KEY` + `KITE_API_SECRET` — **not used for market data** |
| **Delta** | Crypto only | `DELTA_API_KEY` + `DELTA_API_SECRET` | Crypto perpetuals |

---

## 6. Default Credentials — Complete Reference

> ⚠️ **All defaults below MUST be changed before using the app with real money or on a shared network.**

### 6.1 Application Admin User

| What | Default Value | Where Set | Where Used |
|---|---|---|---|
| Admin username | `admin` | `.env` → `FIRST_RUN_ADMIN_USERNAME` | Login page |
| Admin password | `changeme_strong_password` | `.env` → `FIRST_RUN_ADMIN_PASSWORD` | Login page |

**How to change:**
1. Stop the app: `docker compose down -v` (the `-v` clears the DB so the new password takes effect)
2. Edit `.env`:
   ```
   FIRST_RUN_ADMIN_USERNAME=your_username
   FIRST_RUN_ADMIN_PASSWORD=YourStr0ng!Password
   ```
3. Restart: `docker compose up -d`

Alternatively (without data loss), change it via the Admin panel after login:
**Admin → Users → Edit → New Password → Save**

---

### 6.2 Database Credentials

| What | Example Value | Where Set | Where Used |
|---|---|---|---|
| DB username | `tradingbot` | `.env` → `DB_USER` | PostgreSQL + backend connection string |
| DB password | `MyStr0ngDBPass!` | `.env` → `DB_PASSWORD` | PostgreSQL + backend connection string |
| DB name | `tradingbot` | `.env` → `DB_NAME` | PostgreSQL + backend |

**Where the password appears in config:**
```
# .env
DB_USER=tradingbot
DB_PASSWORD=MyStr0ngDBPass!   ← set your own value
DB_NAME=tradingbot

# Automatically used in docker-compose.yml:
DATABASE_URL: postgresql+asyncpg://${DB_USER}:${DB_PASSWORD}@postgres:5432/${DB_NAME}
```

**How to change:**
```
# .env
DB_PASSWORD=MyStr0ngDBPass!

# Then full restart (volume must be reset OR use pg_password update):
docker compose down -v
docker compose up -d
```

---

### 6.3 JWT Secret Key

| What | Requirement | Where Set | Where Used |
|---|---|---|---|
| JWT Secret | Minimum 32 chars (recommended: `secrets.token_hex(32)`) | `.env` → `SECRET_KEY` | Signs all user tokens |

> If `SECRET_KEY` is predictable, an attacker can forge login tokens for any user.

**How to change:**
```powershell
# Generate a cryptographically random key:
python -c "import secrets; print(secrets.token_hex(32))"
```
Paste the output into `.env` as `SECRET_KEY=<output>`.
All existing user sessions will be invalidated (users must log in again).

---

### 6.4 Encryption Key (Broker API Secrets)

| What | Requirement | Where Set | Where Used |
|---|---|---|---|
| AES-256 key | 64-char hex string (32 bytes) | `.env` → `ENCRYPTION_KEY` | Encrypts Kite/Delta API keys stored in DB |

> Broker API keys are stored encrypted. If this key is leaked, your broker keys can be decrypted.

**How to change:**
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```
Paste into `.env` as `ENCRYPTION_KEY=<output>`.
⚠️ If you change this after broker keys are stored, they must be re-entered (the old encrypted values cannot be decrypted with the new key).

---

### 6.5 Broker API Keys

| What | Default Value | Where Set | Where Used |
|---|---|---|---|
| Kite API Key | `your_kite_api_key` | `.env` → `KITE_API_KEY` | Zerodha live trading |
| Kite API Secret | `your_kite_api_secret` | `.env` → `KITE_API_SECRET` | Zerodha live trading |
| Delta API Key | `your_delta_api_key` | `.env` → `DELTA_API_KEY` | Delta Exchange live trading |
| Delta API Secret | `your_delta_api_secret` | `.env` → `DELTA_API_SECRET` | Delta Exchange live trading |
| Dhan Client ID | `your_dhan_client_id` | `.env` → `DHAN_CLIENT_ID` | Dhan trading + market data |
| Dhan Access Token | `your_dhan_access_token` | `.env` → `DHAN_ACCESS_TOKEN` | Dhan trading + market data |

These are placeholders only. Paper trading works without them. NSE Live data (via jugaad-data) requires no credentials.

---

### 6.6 Where `.env` Values Flow

```
.env file
    │
    ├── SECRET_KEY ──────────────────► backend/app/core/auth.py
    │                                    (JWT signing/verification)
    │
    ├── ENCRYPTION_KEY ──────────────► backend/app/core/security.py
    │                                    (AES-256 encrypt broker secrets)
    │
    ├── DB_USER / DB_PASSWORD ───────► docker-compose.yml
    │                                    → postgres service (env vars)
    │                                    → backend DATABASE_URL
    │
    ├── REDIS_PASSWORD ──────────────► docker-compose.yml
    │                                    (expanded into REDIS_URL for backend/celery)
    │
    ├── KITE_API_KEY / SECRET ───────► backend/app/brokers/kite_adapter.py
    │
    ├── DELTA_API_KEY / SECRET ──────► backend/app/brokers/delta_adapter.py
    │
    ├── DHAN_CLIENT_ID / TOKEN ──────► backend/app/brokers/dhan_adapter.py
    │                                    backend/app/data/dhan_market_data.py
    │
    ├── TELEGRAM_BOT_TOKEN ──────────► backend/app/core/notifications.py
    │
    ├── CLOUDFLARE_TUNNEL_TOKEN ─────► docker-compose.yml → cloudflared service
    │
    ├── FIRST_RUN_ADMIN_USERNAME ────► backend/app/main.py → _seed_admin()
    └── FIRST_RUN_ADMIN_PASSWORD ────► (hashed with Argon2id before storage)
```

---

## 7. Security Hardening Checklist

Use this checklist before going live or sharing the app.

### Credentials (Critical)
- [ ] Set `ENCRYPTION_KEY` to a valid 64-char hex string before storing broker API keys
- [ ] Change `FIRST_RUN_ADMIN_PASSWORD` from `changeme_strong_password` to a strong unique password
- [ ] Set `DB_PASSWORD` to a strong unique password
- [ ] Generate a random `SECRET_KEY` (64 hex chars) — never use the default
- [ ] Generate a random `ENCRYPTION_KEY` (64 hex chars) — never use the default
- [ ] Set real broker API keys (Kite/Delta) — never leave as `your_*_api_key`

### Access Control
- [ ] Enable TOTP 2FA for the admin account (`POST /api/auth/totp/setup`)
- [ ] Create per-user accounts — never share the admin credentials with traders
- [ ] Assign `role: user` to traders (not `admin`)
- [ ] Regularly review the audit log (`GET /api/audit-logs`) for unusual activity

### Network
- [ ] If exposing to the internet: put nginx behind HTTPS (add an SSL certificate)
- [ ] Keep PostgreSQL and Redis internal-only (no host `ports:` mapping)
- [ ] Use a firewall to restrict port 80 to known IP addresses if possible

### File Security
- [ ] Add `.env` to `.gitignore` (already done — **never commit `.env` to git**)
- [ ] Keep `.env` file permissions restricted: `icacls .env /inheritance:r /grant:r "%USERNAME%:F"`
- [ ] Back up `.env` securely (encrypted) — losing `ENCRYPTION_KEY` means losing access to stored broker keys

### Monitoring
- [ ] Set up Telegram alerts so you're notified of all trades and halts
- [ ] Review Portfolio dashboard daily
- [ ] Check circuit breaker status if trading stops unexpectedly

---

## 8. Environment Variables Reference

Complete list of all variables in `.env` with descriptions:

| Variable | Required | Default in Code | Purpose |
|---|---|---|---|
| `DATABASE_URL` | Yes | (constructed) | Full PostgreSQL async URL (`postgresql+asyncpg://...`) |
| `DB_USER` | Yes | `tradingbot` | PostgreSQL username |
| `DB_PASSWORD` | Yes | `tradingbot` | PostgreSQL password — **change this** |
| `DB_NAME` | Yes | `tradingbot` | PostgreSQL database name |
| `REDIS_URL` | Yes | (constructed) | Full Redis URL (`redis://:password@redis:6379/0`) |
| `REDIS_PASSWORD` | Yes (compose) | n/a | Redis auth password used to construct service `REDIS_URL` |
| `SECRET_KEY` | Yes | `CHANGE_ME_IN_PRODUCTION` | JWT signing key (≥32 chars); startup rejects weak/unset values |
| `ENCRYPTION_KEY` | Yes | `CHANGE_ME_32_BYTE_HEX` | 64-char hex key for AES-256 broker-secret encryption |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `480` | JWT token expiry (8 hours default) |
| `DEBUG` | No | `false` | Enable debug logging (set `false` in production) |
| `ENVIRONMENT` | No | `development` | `development` or `production` |
| `KITE_API_KEY` | For live NSE | empty | Zerodha Kite API key |
| `KITE_API_SECRET` | For live NSE | empty | Zerodha Kite API secret |
| `KITE_REDIRECT_URL` | No | `https://localhost/api/auth/kite/callback` | Kite OAuth redirect URL |
| `KITE_POSTBACK_URL` | No | empty | Kite order postback URL |
| `DELTA_API_KEY` | For live crypto | empty | Delta Exchange API key |
| `DELTA_API_SECRET` | For live crypto | empty | Delta Exchange API secret |
| `DELTA_BASE_URL` | No | `https://api.delta.exchange` | Delta Exchange API URL |
| `DHAN_CLIENT_ID` | For Dhan data/trading | empty | Dhan broker client ID |
| `DHAN_ACCESS_TOKEN` | For Dhan data/trading | empty | Dhan broker access token |
| `TELEGRAM_BOT_TOKEN` | No | empty | Telegram notification bot token |
| `TELEGRAM_CHAT_ID` | No | empty | Telegram notification chat ID |
| `PUBLIC_BASE_URL` | No | empty | Public URL for OAuth callbacks (e.g. `https://bot.yourdomain.com`) |
| `CLOUDFLARE_TUNNEL_TOKEN` | No | empty | Cloudflare tunnel token (optional tunnel service) |
| `FIRST_RUN_ADMIN_USERNAME` | Yes (first run) | empty | Admin login username — **change this** |
| `FIRST_RUN_ADMIN_PASSWORD` | Yes (first run) | empty | Admin login password — **change this** |

### Risk parameters (optional overrides)

| Variable | Default | Meaning |
|---|---|---|
| `MAX_SINGLE_TRADE_PCT` | `0.05` | Max 5% of portfolio per trade |
| `MAX_INSTRUMENT_PCT` | `0.20` | Max 20% of portfolio per instrument |
| `DAILY_SL_LIMIT` | `3` | Halt after 3 stop-losses in one day |
| `WEEKLY_DRAWDOWN_PCT` | `0.08` | Halt if 8% rolling 5-day drawdown |
| `MONTHLY_DRAWDOWN_PCT` | `0.15` | Halt if 15% calendar-month drawdown |

### Key dependencies

| Package | Version | Note |
|---|---|---|
| `fastapi` | `0.111.0` | Async web framework |
| `uvicorn` | `0.30.1` | ASGI server (4 workers in production) |
| `sqlalchemy` | `2.0.30` | Async ORM with asyncpg driver |
| `asyncpg` | `0.29.0` | PostgreSQL async driver |
| `alembic` | `1.13.1` | Database migration tool |
| `celery` | `5.4.0` | Distributed task queue |
| `redis` | `5.0.4` | Redis client for cache + pub/sub |
| `argon2-cffi` | `23.1.0` | Argon2id password hashing — replaces abandoned `passlib` + `bcrypt` |
| `PyJWT` | `2.8.0` | JWT signing/verification — replaces `python-jose` (CVE-2024-33663/33664) |
| `cryptography` | `42.0.8` | AES-256-GCM broker secret encryption |
| `slowapi` | `0.1.9` | Rate limiting middleware — 5 req/min per IP on `/auth/login` |
| `vectorbt` | `0.26.2` | Production backtesting + optimization engine |
| `pandas` | `2.2.2` | Required by vectorbt, data workers, signal engine |
| `numpy` | `1.26.4` | Numerical computation |
| `scipy` | `1.13.1` | Black-Scholes Greeks computation |
| `kiteconnect` | `5.0.1` | Zerodha Kite broker SDK |
| `dhanhq` | `≥2.0.0` | Dhan broker SDK |
| `jugaad-data` | `≥0.24` | NSE Live data (free, no auth required) |
| `httpx` | `0.27.0` | Async HTTP client |
| `websockets` | `12.0` | WebSocket client/server |
| `pyotp` | `2.9.0` | TOTP 2FA support |
| `python-json-logger` | `2.0.7` | Structured JSON logging |
| `asgi-correlation-id` | `4.3.1` | Request correlation ID propagation |
| `flower` | `2.0.1` | Celery monitoring UI |

---

## 9. Redis Key Naming Patterns

All Redis keys and pub/sub channels used by the application:

### Cache Keys (SETEX with TTL)

| Key Pattern | TTL | Written By | Read By | Purpose |
|---|---|---|---|---|
| `price:{symbol}:latest` | 30 s | `data_worker.refresh_price_cache` | `strategy_worker`, API endpoints | Latest price for instrument |
| `options_chain:{underlying}:latest` | 4 min | `data_worker.ingest_options_chain` | Options API endpoint | Full enriched options chain JSON |
| `pending_signal:{strategy_id}` | 5 min | `strategy_worker` | Frontend (via WS) | Semi-auto signal awaiting user approval |
| `strategy_cfg:{strategy_id}` | varies | `strategy_worker` | `strategy_worker` | Cached strategy configuration |
| `heartbeat:strategy:{strategy_id}` | 30 s | `strategy_worker` | Health monitoring | Worker heartbeat proof-of-life |

### Circuit Breaker Keys

| Key Pattern | TTL | Purpose |
|---|---|---|
| `cb:daily_sl:{user_id}:{date}` | 24 h | Daily stop-loss hit counter |
| `cb:kill_halt:{user_id}` | until reset | Circuit breaker halt flag |
| `halt:{user_id}:{reason}` | 1 h | Risk halt notification |
| `drawdown:{user_id}:daily` | 24 h | Current drawdown % for dashboard display |

### Pub/Sub Channels

| Channel Pattern | Publisher | Subscriber | Purpose |
|---|---|---|---|
| `tick:{symbol}` | WebSocket workers (Dhan/Kite/Delta) | `strategy_worker`, frontend via WS | Real-time tick updates |
| `kite:ticks` | `kite_ticker_worker` | `data_worker` | Kite WebSocket ticks relay |
| `signal:{strategy_id}` | `strategy_worker` | Frontend via WS | Strategy-level signal alerts |
| `signal_expired` | `beat_tasks` | Frontend via WS | Signal expiry notification |
| `kill:strategy:{strategy_id}` | Kill switch API | `strategy_worker` | Stop signal to worker |
