"""
Auth endpoints: login (with 2FA), TOTP setup (two-step enrollment), Kite OAuth.

Fixes:
  - S-4/S-5: TOTP 2-step enrollment — pending secret stored in Redis until confirmed
  - S-11:    SlowAPI rate limiting on /login (5 req/min per IP)
  - O-1:     AuditLog writes on login success/failure, TOTP changes
  - Dual broker: Kite OAuth flow for daily access_token exchange
"""
import logging
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import select

from app.api.deps import DBSession, CurrentUser, RedisClient
from app.core.security import verify_password, create_access_token
from app.core.config import get_settings
from app.core.auth import (
    generate_totp_secret, get_totp_uri, verify_totp, encrypt_totp_secret
)
from app.models.user import User
from app.models.audit_log import AuditLog
from app.schemas import (
    LoginRequest, TokenResponse, TOTPSetupResponse, TOTPConfirmRequest,
    KiteCallbackRequest, KiteCallbackResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)
limiter = Limiter(key_func=get_remote_address)

_TOTP_PENDING_PREFIX = "totp_pending:"
_TOTP_PENDING_TTL = 600  # 10 minutes


async def _write_audit(db, user_id, event_type: str, description: str, metadata: dict | None = None):
    """Helper to write an AuditLog entry (O-1)."""
    entry = AuditLog(
        user_id=user_id,
        event_type=event_type,
        description=description,
        metadata_=metadata,
    )
    db.add(entry)
    # Don't await commit here — caller is responsible for committing


@router.post("/login", response_model=TokenResponse)
@limiter.limit("5/minute")   # S-11: brute-force protection
async def login(request: Request, body: LoginRequest, db: DBSession) -> TokenResponse:
    result = await db.execute(select(User).where(User.username == body.username))
    user = result.scalars().first()

    if not user or not verify_password(body.password, user.hashed_password):
        # Write failed login audit (O-1)
        if user:
            await _write_audit(db, user.id, "login_failed", f"Failed login for {body.username}")
            await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    # 2FA check — if user has TOTP configured, code is required
    if user.totp_secret_enc:
        if not body.totp_code:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                                detail="TOTP code required")
        if not verify_totp(user.totp_secret_enc, body.totp_code):
            await _write_audit(db, user.id, "login_failed_totp", "Invalid TOTP code")
            await db.commit()
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                                detail="Invalid TOTP code")

    token = create_access_token(subject=str(user.id), role=user.role)

    # Write successful login audit (O-1)
    await _write_audit(db, user.id, "login_success", f"User {user.username} logged in")
    await db.commit()

    # Phase 9: Set JWT as HttpOnly cookie + CSRF double-submit cookie
    settings = get_settings()
    max_age = settings.access_token_expire_minutes * 60  # seconds
    csrf_token = secrets.token_hex(32)

    response = Response(
        content='{"detail":"Login successful"}',
        media_type="application/json",
    )
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/api",
        max_age=max_age,
    )
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,  # JS must read this to send as header
        secure=True,
        samesite="strict",
        path="/",
        max_age=max_age,
    )
    # ws_token: JS-readable JWT for WebSocket authentication (not httponly)
    response.set_cookie(
        key="ws_token",
        value=token,
        httponly=False,
        secure=True,
        samesite="strict",
        path="/",
        max_age=max_age,
    )
    return response


@router.post("/logout")
async def logout(request: Request) -> Response:
    """Clear the access_token cookie to log out."""
    response = Response(
        content='{"detail":"Logged out"}',
        media_type="application/json",
    )
    response.delete_cookie(key="access_token", path="/api")
    response.delete_cookie(key="csrf_token", path="/")
    response.delete_cookie(key="ws_token", path="/")
    return response


@router.post("/totp/setup", response_model=TOTPSetupResponse)
async def setup_totp(
    current_user: CurrentUser,
    redis: RedisClient,
) -> TOTPSetupResponse:
    """
    Step 1 of 2FA enrollment (S-5).
    Generates a new TOTP secret stored temporarily in Redis (TTL 10 min).
    The secret is NOT saved to the DB until confirmed via POST /totp/confirm.
    """
    secret = generate_totp_secret()
    encrypted = encrypt_totp_secret(secret)
    # Store pending secret in Redis — NOT in DB yet
    pending_key = f"{_TOTP_PENDING_PREFIX}{current_user.id}"
    await redis.setex(pending_key, _TOTP_PENDING_TTL, encrypted)
    uri = get_totp_uri(secret, current_user.username)
    return TOTPSetupResponse(secret=secret, uri=uri)


@router.post("/totp/confirm", response_model=dict)
async def confirm_totp(
    body: TOTPConfirmRequest,
    current_user: CurrentUser,
    redis: RedisClient,
    db: DBSession,
) -> dict:
    """
    Step 2 of 2FA enrollment (S-5).
    Verifies one TOTP code against the pending secret, then persists it.
    Requires current password for re-authentication (S-4).
    """
    # Re-authentication check (S-4)
    if not verify_password(body.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Current password is incorrect")

    pending_key = f"{_TOTP_PENDING_PREFIX}{current_user.id}"
    encrypted = await redis.get(pending_key)
    if not encrypted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending TOTP setup found or it has expired. Call /totp/setup again.",
        )

    if not verify_totp(encrypted, body.totp_code):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Invalid TOTP code — please try again")

    # Verified — persist the secret
    current_user.totp_secret_enc = encrypted
    await redis.delete(pending_key)

    await _write_audit(db, current_user.id, "totp_enabled", "2FA TOTP enabled")
    await db.commit()

    logger.info("TOTP enabled for user %s", current_user.username)
    return {"detail": "2FA enabled successfully"}


# ── Kite OAuth endpoints (dual broker — daily access_token exchange) ──────────

@router.get("/kite/login-url", response_model=dict, tags=["kite"])
async def kite_login_url(request: Request) -> dict:
    """
    Returns the Kite OAuth login URL. Users visit this URL daily to authenticate.
    After login, Kite redirects to /auth/kite/callback with a request_token.
    """
    broker_registry = getattr(request.app.state, "broker_registry", {})
    kite = broker_registry.get("kite")
    if not kite:
        raise HTTPException(status_code=503, detail="Kite adapter not configured")
    return {"login_url": kite.get_login_url()}


async def _exchange_kite_request_token(
    *,
    request: Request,
    redis: RedisClient,
    request_token: str,
    redis_key_suffix: str,
    username_for_log: str,
) -> KiteCallbackResponse:
    """Shared Kite token exchange flow used by both GET and POST callbacks."""
    broker_registry = getattr(request.app.state, "broker_registry", {})
    kite = broker_registry.get("kite")
    if not kite:
        raise HTTPException(status_code=503, detail="Kite adapter not configured")

    try:
        session_data = kite.generate_session(request_token)
        access_token = session_data["access_token"]
        await redis.setex(
            f"kite_access_token:{redis_key_suffix}",
            86400,  # 24 hours
            access_token,
        )
        logger.info("Kite access token stored for %s", username_for_log)
        return KiteCallbackResponse(
            access_token=access_token,
            user_type=session_data.get("user_type", ""),
            user_name=session_data.get("user_name", ""),
        )
    except Exception as exc:
        logger.error("Kite callback failed for %s: %s", username_for_log, exc)
        raise HTTPException(status_code=400, detail=f"Kite token exchange failed: {exc}")


@router.get("/kite/callback", response_model=KiteCallbackResponse, tags=["kite"])
async def kite_callback_get(
    request: Request,
    redis: RedisClient,
    request_token: str = Query(..., description="Kite OAuth request token"),
    status_text: str | None = Query(None, alias="status"),
    action: str | None = Query(None),
) -> KiteCallbackResponse:
    """
    Browser redirect callback from Kite OAuth.
    Useful for localhost/personal setups where Zerodha redirects directly to this URL.
    """
    if action and action.lower() != "login":
        raise HTTPException(status_code=400, detail="Kite login was cancelled or denied")
    if status_text and status_text.lower() not in ("success", "ok"):
        raise HTTPException(status_code=400, detail=f"Kite login failed with status={status_text}")

    return await _exchange_kite_request_token(
        request=request,
        redis=redis,
        request_token=request_token,
        redis_key_suffix="local",
        username_for_log="local-callback",
    )


@router.post("/kite/callback", response_model=KiteCallbackResponse, tags=["kite"])
async def kite_callback(
    body: KiteCallbackRequest,
    current_user: CurrentUser,
    redis: RedisClient,
    request: Request,
) -> KiteCallbackResponse:
    """
    Exchange a Kite request_token for an access_token after OAuth login.
    The access_token is stored in Redis (TTL 24h) and set on the shared KiteAdapter.
    This allows all strategy workers to use the live Kite session.
    """
    return await _exchange_kite_request_token(
        request=request,
        redis=redis,
        request_token=body.request_token,
        redis_key_suffix=str(current_user.id),
        username_for_log=current_user.username,
    )


@router.get("/kite/status", response_model=dict, tags=["kite"])
async def kite_status(
    current_user: CurrentUser,
    redis: RedisClient,
) -> dict:
    """Check whether the user has an active Kite access token and how long until it expires."""
    redis_key = f"kite_access_token:{current_user.id}"
    ttl = await redis.ttl(redis_key)
    if ttl and ttl > 0:
        return {"connected": True, "expires_in_seconds": ttl}
    return {"connected": False, "expires_in_seconds": 0}
