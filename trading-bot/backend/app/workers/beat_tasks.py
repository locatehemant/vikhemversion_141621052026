"""
Celery Beat periodic tasks.

STV-3 Layer 2: expunge_stale_signals — marks all signals past valid_until as expired
               and pushes a signal_expired WebSocket event per user so the frontend
               removes them immediately.
"""
from __future__ import annotations
import asyncio
import json
import logging

from app.workers.celery_app import app

logger = logging.getLogger(__name__)


def _run_async(coro):
    """Run an async coroutine synchronously. Used by Celery tasks."""
    from app.core.database import reset_engine
    reset_engine()
    return asyncio.run(coro)


@app.task(name="app.workers.beat_tasks.expunge_stale_signals")
def expunge_stale_signals() -> dict:
    """
    Mark all pending signals past their valid_until timestamp as 'expired'.
    Publishes signal_expired events to Redis so connected frontends update immediately.
    Returns a summary of how many signals were expired.
    """
    return _run_async(_do_expunge_stale_signals())


async def _do_expunge_stale_signals() -> dict:
    from datetime import datetime, timezone
    from sqlalchemy import update, select
    import redis.asyncio as aioredis

    from app.core.config import get_settings
    from app.core.database import _get_session_maker
    from app.models.trade import Signal

    settings = get_settings()
    now = datetime.now(timezone.utc)
    count = 0

    async with _get_session_maker()() as session:
        # Fetch IDs + user_ids of signals to expire so we can publish WS events
        result = await session.execute(
            select(Signal.id, Signal.user_id)
            .where(Signal.valid_until < now, Signal.status == "pending")
        )
        rows = result.all()

        if rows:
            signal_ids = [row.id for row in rows]
            await session.execute(
                update(Signal)
                .where(Signal.id.in_(signal_ids))
                .values(status="expired")
            )
            await session.commit()
            count = len(signal_ids)
            logger.info("Expunged %d stale signals", count)

            # Push signal_expired events to each user's WS channel
            redis = aioredis.from_url(settings.redis_url, decode_responses=True)
            try:
                for row in rows:
                    await redis.publish(
                        f"signals:{row.user_id}",
                        json.dumps({
                            "event": "signal_expired",
                            "signal_id": str(row.id),
                        }),
                    )
            finally:
                await redis.aclose()

    return {"expired_count": count, "checked_at": now.isoformat()}
