"""
WebSocket endpoint — real-time signals, alerts, and kill switch events.

Security (S-1): JWT authentication required via ?token= query parameter.
The token user_id must match the path user_id — prevents IDOR.
"""
import asyncio
import json
import logging
import uuid

import redis.asyncio as aioredis
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from jwt import InvalidTokenError

from app.core.config import get_settings
from app.core.security import decode_access_token

router = APIRouter(tags=["websocket"])
settings = get_settings()
logger = logging.getLogger(__name__)


@router.websocket("/ws/{user_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    user_id: str,
    token: str = Query(..., description="JWT access token"),
) -> None:
    """
    Per-user WebSocket connection. Requires a valid JWT matching the user_id path param.

    Subscribes to:
      - signals:{user_id}       — new trade signals (with valid_until metadata)
      - alerts:{user_id}        — SL hits, target reached, circuit breaker events
      - kill:{user_id}          — kill switch confirmations
    """
    # ── Authenticate before accepting the connection (S-1) ────────────────────
    try:
        payload = decode_access_token(token)
        token_subject = payload.get("sub", "")
        # Verify the token's subject matches the requested user_id (IDOR prevention)
        if token_subject != user_id:
            logger.warning(
                "WS auth rejected: token sub=%s != path user_id=%s",
                token_subject, user_id,
            )
            await websocket.close(code=1008)
            return
    except InvalidTokenError as exc:
        logger.warning("WS auth failed for user_id=%s: %s", user_id, exc)
        await websocket.close(code=1008)
        return

    await websocket.accept()
    redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    pubsub = redis.pubsub()
    await pubsub.subscribe(
        f"signals:{user_id}",
        f"alerts:{user_id}",
        f"kill:{user_id}",
    )
    logger.info("WebSocket connected: user_id=%s", user_id)

    try:
        async for message in pubsub.listen():
            if message["type"] == "message":
                # Parse message data — log errors rather than silently dropping (F-9)
                raw_data = message["data"]
                try:
                    data = json.loads(raw_data) if isinstance(raw_data, str) else raw_data
                except json.JSONDecodeError as exc:
                    logger.error(
                        "WS message parse error for user=%s channel=%s: %s | raw=%r",
                        user_id, message["channel"], exc, raw_data[:200],
                    )
                    continue

                await websocket.send_text(json.dumps({
                    "channel": message["channel"],
                    "data": data,
                }))
    except WebSocketDisconnect:
        logger.info("WebSocket disconnected: user_id=%s", user_id)
    except Exception as e:
        logger.error("WebSocket error for user %s: %s", user_id, e)
    finally:
        await pubsub.unsubscribe()
        await redis.aclose()
