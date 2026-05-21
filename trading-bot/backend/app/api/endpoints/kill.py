"""
Kill Switch API endpoint.
POST /kill  — execute global / instrument / trade kill.
Dispatched to the high-priority kill_queue Celery queue.

Security (S-2): restricted to admin role only.
Broker registry (S-3): injected from app.state (populated at startup with both
                        Kite and Delta adapters).
"""
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from app.api.deps import AdminUser, BrokerRegistry, RedisClient
from app.core.kill_switch import KillSwitch, KillResult
from app.core.notifications import notify
from app.schemas import KillRequest, KillResponse

router = APIRouter(prefix="/kill", tags=["kill-switch"])


@router.post("/", response_model=KillResponse)
async def execute_kill(
    body: KillRequest,
    user: AdminUser,          # S-2: admin-only — changed from CurrentUser
    redis: RedisClient,
    broker_registry: BrokerRegistry,  # S-3: injected from app.state
) -> KillResponse:
    """
    Execute a kill switch command.

    Scopes:
      global     — cancel ALL orders + exit ALL positions across all brokers
      instrument — cancel/exit for a specific instrument across all brokers
      trade      — cancel/exit a single trade by ID

    This endpoint bypasses all circuit breakers and approval windows.
    Requires admin role. Notifies via Telegram on execution.
    """
    if not broker_registry:
        raise HTTPException(
            status_code=503,
            detail=(
                "No broker adapters are registered. "
                "Configure KITE_API_KEY and/or DELTA_API_KEY to enable live kill switch."
            ),
        )

    ks = KillSwitch(
        redis_client=redis,
        broker_registry=broker_registry,
        user_id=str(user.id),
    )

    if body.scope == "global":
        result = await ks.execute_global()
    elif body.scope == "instrument":
        if not body.instrument:
            raise HTTPException(status_code=422, detail="instrument required for scope='instrument'")
        result = await ks.execute_instrument(body.instrument)
    else:  # trade
        if not body.trade_id:
            raise HTTPException(status_code=422, detail="trade_id required for scope='trade'")
        result = await ks.execute_trade(
            trade_id=body.trade_id,
            instrument=body.instrument or "",
        )

    # Telegram alert on kill switch execution (O-6)
    brokers_active = list(broker_registry.keys())
    await notify(
        f"⚠️ <b>Kill Switch Executed</b>\n"
        f"Admin: {user.username}\n"
        f"Scope: {result.scope}\n"
        f"Brokers: {', '.join(brokers_active)}\n"
        f"Positions closed: {result.positions_closed}\n"
        f"Orders cancelled: {result.orders_cancelled}\n"
        f"Time: {result.timestamp.isoformat()}"
    )

    return KillResponse(
        scope=result.scope,
        positions_closed=result.positions_closed,
        orders_cancelled=result.orders_cancelled,
        timestamp=result.timestamp,
        instrument=result.instrument,
        trade_id=result.trade_id,
    )
