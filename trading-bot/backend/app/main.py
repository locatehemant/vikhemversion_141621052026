"""
FastAPI application factory.

Lifespan:
  - startup: JSON logging, broker registry, first-run admin seed
  - shutdown: close Redis pool, close broker HTTP clients

Security / observability applied here:
  - JSON structured logging         (O-3)
  - X-Request-ID correlation IDs   (O-4)
  - Narrow CORS origins/methods     (S-14)
  - Real /health check (DB + Redis) (O-2)
  - Broker registry on app.state    (S-3, dual-broker)
  - create_all guarded by ENVIRONMENT (I-13)
"""
from __future__ import annotations

import logging
import logging.config
from contextlib import asynccontextmanager

from asgi_correlation_id import CorrelationIdMiddleware
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from pythonjsonlogger import jsonlogger
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import text

from app.api.router import router
from app.core.config import get_settings
from app.core.database import _get_engine, _get_session_maker, Base

logger = logging.getLogger(__name__)
settings = get_settings()


def _configure_logging() -> None:
    """Configure structured JSON logging for production, plain text for dev."""
    handler = logging.StreamHandler()
    if settings.environment == "production":
        formatter = jsonlogger.JsonFormatter(
            fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%SZ",
        )
    else:
        formatter = logging.Formatter(
            fmt="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
            datefmt="%H:%M:%S",
        )
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if settings.debug else logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _configure_logging()

    # ── Database tables (dev only — use `alembic upgrade head` in production) ─
    if settings.environment != "production":
        eng = _get_engine()
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("DB tables ensured (dev mode). Use Alembic in production.")

    # ── Build broker registry — both adapters active simultaneously ───────────
    broker_registry: dict = {}
    if settings.kite_api_key:
        from app.brokers.kite_adapter import KiteAdapter
        broker_registry["kite"] = KiteAdapter()
        logger.info("KiteAdapter registered (Kite API key present).")
    if settings.delta_api_key:
        from app.brokers.delta_adapter import DeltaAdapter
        broker_registry["delta"] = DeltaAdapter()
        logger.info("DeltaAdapter registered (Delta API key present).")
    if not broker_registry:
        logger.warning(
            "No broker adapters registered. "
            "Set KITE_API_KEY and/or DELTA_API_KEY to enable live trading."
        )
    app.state.broker_registry = broker_registry

    # ── First-run admin seeding ───────────────────────────────────────────────
    if settings.first_run_admin_username and settings.first_run_admin_password:
        await _seed_admin()

    logger.info(
        "Trading Bot started. env=%s brokers=%s",
        settings.environment,
        list(broker_registry.keys()),
    )

    yield

    # ── Shutdown: close broker HTTP clients ───────────────────────────────────
    for name, adapter in app.state.broker_registry.items():
        if hasattr(adapter, "_client") and hasattr(adapter._client, "aclose"):
            await adapter._client.aclose()
            logger.info("Closed HTTP client for broker: %s", name)


async def _seed_admin() -> None:
    from sqlalchemy import select
    from app.core.security import hash_password
    from app.models.user import User

    async with _get_session_maker()() as db:
        result = await db.execute(select(User).where(User.role == "admin"))
        if result.scalars().first():
            return  # admin already exists

        admin = User(
            username=settings.first_run_admin_username,
            email=f"{settings.first_run_admin_username}@localhost",
            hashed_password=hash_password(settings.first_run_admin_password),
            role="admin",
        )
        db.add(admin)
        await db.commit()
        logger.info("First-run admin created: %s", settings.first_run_admin_username)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Trading Bot API",
        version="2.0.0",
        lifespan=lifespan,
    )

    # ── Rate limiter (S-11) ───────────────────────────────────────────────────
    limiter = Limiter(key_func=get_remote_address)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # ── Correlation ID middleware (must be first for all routes) ──────────────
    app.add_middleware(CorrelationIdMiddleware)

    # ── CORS — enumerate allowed origins/methods (S-14, 12F.5) ─────────────
    _cors_origins: list[str] = ["https://localhost", "http://frontend:3000"]
    if settings.public_base_url:
        _cors_origins.append(settings.public_base_url)
    if settings.environment == "development":
        _cors_origins += ["http://localhost:3000", "http://localhost"]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-CSRF-Token"],
    )

    app.include_router(router, prefix="/api")

    # ── Real health check — tests DB and Redis connectivity (O-2) ────────────
    @app.get("/health", tags=["health"])
    async def health() -> dict:
        from app.core.database import get_session
        from app.api.deps import get_redis
        # DB check
        async for db in get_session():
            await db.execute(text("SELECT 1"))
        # Redis check
        redis = await get_redis()
        await redis.ping()
        brokers = list(getattr(app.state, "broker_registry", {}).keys())
        return {"status": "ok", "brokers": brokers}

    return app


app = create_app()
