"""FastAPI dependency injection — current user, DB session, Redis client, broker registry."""
import uuid
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jwt import InvalidTokenError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.database import get_session
from app.core.security import decode_access_token
from app.core.config import get_settings
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)
settings = get_settings()

# Safe methods exempt from CSRF validation
_CSRF_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# ── Database ──────────────────────────────────────────────────────────────────
DBSession = Annotated[AsyncSession, Depends(get_session)]


# ── Redis ─────────────────────────────────────────────────────────────────────
_redis_pool: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis_pool


RedisClient = Annotated[aioredis.Redis, Depends(get_redis)]


# ── Broker registry (both Kite + Delta adapters, set at startup) ──────────────
def get_broker_registry(request: Request) -> dict:
    """Returns the broker_registry dict from app.state (populated at startup)."""
    return getattr(request.app.state, "broker_registry", {})


BrokerRegistry = Annotated[dict, Depends(get_broker_registry)]


# ── Auth ──────────────────────────────────────────────────────────────────────
async def get_current_user(
    request: Request,
    token: Annotated[str | None, Depends(oauth2_scheme)],
    db: DBSession,
) -> User:
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # Phase 9: Try cookie first, fall back to Authorization header
    jwt_token = request.cookies.get("access_token") or token
    if not jwt_token:
        raise credentials_exc

    # CSRF double-submit validation for cookie-authenticated state-changing requests
    if request.cookies.get("access_token") and request.method not in _CSRF_SAFE_METHODS:
        csrf_cookie = request.cookies.get("csrf_token", "")
        csrf_header = request.headers.get("x-csrf-token", "")
        if not csrf_cookie or not csrf_header or csrf_cookie != csrf_header:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed",
            )

    try:
        payload = decode_access_token(jwt_token)
        user_id: str = payload.get("sub")
        if not user_id:
            raise credentials_exc
    except InvalidTokenError:
        raise credentials_exc

    result = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
    user = result.scalars().first()
    if not user or not user.is_active:
        raise credentials_exc
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_optional_user(
    request: Request,
    token: Annotated[str | None, Depends(oauth2_scheme)],
    db: DBSession,
) -> User | None:
    """Like get_current_user but returns None instead of raising 401."""
    jwt_token = request.cookies.get("access_token") or token
    if not jwt_token:
        return None
    try:
        payload = decode_access_token(jwt_token)
        user_id: str = payload.get("sub")
        if not user_id:
            return None
    except (InvalidTokenError, Exception):
        return None
    result = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
    user = result.scalars().first()
    if not user or not user.is_active:
        return None
    return user


OptionalUser = Annotated[User | None, Depends(get_optional_user)]


async def require_admin(current_user: CurrentUser) -> User:
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin only")
    return current_user


AdminUser = Annotated[User, Depends(require_admin)]
