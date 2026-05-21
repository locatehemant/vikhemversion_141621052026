"""
Telegram alert notifications (O-6).

Usage:
    await notify("⚠️ Kill switch activated for user 123")

Requires TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in environment.
Both fields are optional — if unset, notify() is a no-op (safe for dev).
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


async def notify(message: str) -> None:
    """
    Send a message to the configured Telegram chat.
    Safe to call unconditionally — silently skips if credentials are not configured.
    Does not raise exceptions; logs warnings on failure.
    """
    settings = get_settings()
    token = settings.telegram_bot_token
    chat_id = settings.telegram_chat_id

    if not token or not chat_id:
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML",
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code != 200:
                logger.warning(
                    "Telegram notification failed: HTTP %d — %s",
                    resp.status_code,
                    resp.text[:200],
                )
    except Exception as exc:
        logger.warning("Telegram notification error: %s", exc)
