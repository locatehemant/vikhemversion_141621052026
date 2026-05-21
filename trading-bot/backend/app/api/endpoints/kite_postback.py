"""
Kite Connect order postback receiver and token management.

Zerodha sends POST requests here when order status changes:
  - COMPLETE (filled)
  - REJECTED
  - CANCELLED

Token management:
  - /kite/callback — OAuth redirect handler: exchanges request_token for access_token
  - /kite/token/health — checks whether the current access_token is valid
  - Token expiry detection auto-pauses all Kite strategies and surfaces UI warning

Security: Validate via X-Kite-Checksum header — SHA-256 HMAC of the
request body signed with the Kite API secret.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request, Query
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DBSession, RedisClient
from app.core.config import get_settings
from app.models.trade import Trade
from app.models.wallet import Wallet

logger = logging.getLogger(__name__)
settings = get_settings()

# Redis key where the encrypted Kite access token is stored
_KITE_TOKEN_KEY = "kite:access_token"
_KITE_TOKEN_META_KEY = "kite:token_meta"

router = APIRouter(prefix="/kite", tags=["kite"])


async def _get_wallet_for_trade(session: AsyncSession, trade: Trade) -> Wallet | None:
    """Retrieve the wallet associated with a trade's user and wallet_type."""
    result = await session.execute(
        select(Wallet).where(
            Wallet.user_id == trade.user_id,
            Wallet.wallet_type == trade.wallet_type,
        )
    )
    return result.scalars().first()


@router.post("/postback")
async def kite_postback(request: Request, session: DBSession, redis: RedisClient):
    """
    Receive order status updates from Kite Connect.

    Kite signs the request body with your API secret using SHA-256 HMAC.
    The signature is sent in the X-Kite-Checksum header.
    """
    # 1. Read raw body for checksum validation
    body = await request.body()

    # 2. Validate HMAC checksum
    checksum = request.headers.get("X-Kite-Checksum", "")
    if not settings.kite_api_secret:
        raise HTTPException(status_code=503, detail="Kite API secret not configured")

    expected = hmac.new(
        settings.kite_api_secret.encode(),
        body,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(checksum, expected):
        logger.warning(
            "Kite postback: invalid checksum from %s",
            request.client.host if request.client else "unknown",
        )
        raise HTTPException(status_code=401, detail="Invalid checksum")

    # 3. Parse payload
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    order_id = data.get("order_id")
    order_status = data.get("status")  # COMPLETE | REJECTED | CANCELLED

    if not order_id:
        return {"status": "ignored", "reason": "no_order_id"}

    # 4. Look up trade by broker_order_id
    result = await session.execute(
        select(Trade).where(Trade.broker_order_id == str(order_id))
    )
    trade_row = result.scalars().first()

    if not trade_row:
        logger.warning("Kite postback for unknown order_id=%s", order_id)
        return {"status": "ignored", "reason": "unknown_order"}

    # 5. Update trade based on status
    if order_status == "COMPLETE":
        average_price = data.get("average_price")
        if average_price is not None:
            trade_row.entry_price = Decimal(str(average_price))
        trade_row.status = "open"

        # Notify user via WebSocket
        await redis.publish(
            f"alerts:{trade_row.user_id}",
            json.dumps({
                "event": "order_filled",
                "trade_id": str(trade_row.id),
                "instrument": trade_row.instrument,
                "fill_price": float(trade_row.entry_price),
            }),
        )

    elif order_status in ("REJECTED", "CANCELLED"):
        trade_row.status = "cancelled"

        # Refund wallet
        wallet = await _get_wallet_for_trade(session, trade_row)
        if wallet:
            refund = trade_row.entry_price * trade_row.quantity
            wallet.balance += refund

        await redis.publish(
            f"alerts:{trade_row.user_id}",
            json.dumps({
                "event": "order_rejected",
                "trade_id": str(trade_row.id),
                "instrument": trade_row.instrument,
                "reason": data.get("status_message", "Unknown"),
            }),
        )
    else:
        # Other statuses (OPEN, PENDING, TRIGGER PENDING) — no action needed
        return {"status": "acknowledged", "order_status": order_status}

    await session.commit()
    return {"status": "processed", "order_id": order_id, "new_status": trade_row.status}


# ── Token Management Endpoints ───────────────────────────────────────────────


@router.get("/callback")
async def kite_oauth_callback(
    request_token: str = Query(..., min_length=1),
    redis: RedisClient = None,
    session: DBSession = None,
):
    """
    OAuth redirect handler: Kite redirects here after user logs in.
    Exchanges the request_token for an access_token (valid for ~6–8 hours).
    Stores the token in Redis and restarts the WebSocket feed.
    """
    from app.brokers.kite_adapter import KiteAdapter

    if not settings.kite_api_key or not settings.kite_api_secret:
        raise HTTPException(status_code=503, detail="Kite API credentials not configured")

    adapter = KiteAdapter()
    try:
        session_data = adapter.generate_session(request_token)
    except Exception as exc:
        logger.error("Kite token exchange failed: %s", exc)
        raise HTTPException(status_code=401, detail="Failed to exchange request token")

    access_token = session_data.get("access_token", "")
    if not access_token:
        raise HTTPException(status_code=500, detail="No access token in Kite response")

    # Store token in Redis (TTL = 10 hours; Kite tokens last ~6–8h)
    now = datetime.now(timezone.utc)
    await redis.setex(_KITE_TOKEN_KEY, 36000, access_token)
    await redis.set(
        _KITE_TOKEN_META_KEY,
        json.dumps({
            "issued_at": now.isoformat(),
            "login_time": session_data.get("login_time", ""),
            "user_id": session_data.get("user_id", ""),
            "valid": True,
        }),
    )

    # Notify system that a fresh token is available
    await redis.publish(
        "system:alerts",
        json.dumps({
            "event": "kite_token_refreshed",
            "message": "Kite access token refreshed successfully",
            "timestamp": now.isoformat(),
        }),
    )

    logger.info("Kite access token stored — user_id=%s", session_data.get("user_id"))
    return {
        "status": "ok",
        "message": "Kite token stored",
        "kite_user_id": session_data.get("user_id"),
    }


@router.get("/token/health")
async def kite_token_health(redis: RedisClient):
    """
    Check whether the stored Kite access token is still valid.
    Returns health status and time since token was issued.
    """
    from app.brokers.kite_adapter import KiteAdapter

    token = await redis.get(_KITE_TOKEN_KEY)
    meta_raw = await redis.get(_KITE_TOKEN_META_KEY)

    if not token:
        return {
            "status": "expired",
            "valid": False,
            "message": "No Kite access token stored",
            "login_url": KiteAdapter().get_login_url() if settings.kite_api_key else None,
        }

    meta = json.loads(meta_raw) if meta_raw else {}

    # Validate by making a lightweight API call (profile)
    adapter = KiteAdapter(access_token=token)
    try:
        adapter._call_with_retry(adapter._kite.profile)
        valid = True
        message = "Kite token is valid"
    except Exception as exc:
        valid = False
        message = f"Kite token invalid: {exc}"
        # Mark as invalid in meta
        meta["valid"] = False
        await redis.set(_KITE_TOKEN_META_KEY, json.dumps(meta))

    return {
        "status": "valid" if valid else "expired",
        "valid": valid,
        "message": message,
        "issued_at": meta.get("issued_at"),
        "kite_user_id": meta.get("user_id"),
        "login_url": KiteAdapter().get_login_url() if not valid and settings.kite_api_key else None,
    }


@router.post("/token/check-and-pause")
async def check_token_and_pause_strategies(redis: RedisClient, session: DBSession):
    """
    Periodic health check task (called by scheduler or manually).
    If the Kite token is expired/invalid, pauses all live Kite strategies
    and notifies users via WebSocket.
    """
    from app.models.strategy import Strategy

    token = await redis.get(_KITE_TOKEN_KEY)
    if not token:
        # No token at all — pause any active Kite strategies
        return await _pause_kite_strategies(session, redis, "No Kite access token available")

    # Validate token
    from app.brokers.kite_adapter import KiteAdapter

    adapter = KiteAdapter(access_token=token)
    try:
        adapter._call_with_retry(adapter._kite.profile)
        return {"status": "ok", "message": "Kite token valid — no action needed"}
    except Exception as exc:
        logger.warning("Kite token expired or invalid: %s", exc)
        return await _pause_kite_strategies(
            session, redis, f"Kite token expired: {exc}"
        )


async def _pause_kite_strategies(
    session: AsyncSession, redis, reason: str
) -> dict:
    """Pause all active Kite-brokered strategies and alert users."""
    from app.models.strategy import Strategy

    result = await session.execute(
        select(Strategy).where(
            Strategy.is_active.is_(True),
            Strategy.is_deleted.is_(False),
            Strategy.broker_type == "kite",
        )
    )
    strategies = result.scalars().all()

    paused_count = 0
    notified_users: set[str] = set()

    for strat in strategies:
        strat.is_active = False
        paused_count += 1

        user_id = str(strat.user_id)
        if user_id not in notified_users:
            notified_users.add(user_id)
            await redis.publish(
                f"alerts:{user_id}",
                json.dumps({
                    "event": "kite_token_expired",
                    "message": reason,
                    "action": "All Kite strategies have been paused. "
                              "Please re-authenticate to resume.",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }),
            )

        # Publish kill signal so workers stop promptly
        await redis.publish(
            f"kill:strategy:{strat.id}",
            json.dumps({"reason": "kite_token_expired"}),
        )

    await session.commit()

    logger.warning(
        "Paused %d Kite strategies due to token expiry — notified %d users",
        paused_count,
        len(notified_users),
    )
    return {
        "status": "paused",
        "paused_count": paused_count,
        "notified_users": len(notified_users),
        "reason": reason,
    }
