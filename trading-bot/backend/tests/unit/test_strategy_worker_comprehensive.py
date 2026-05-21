"""Comprehensive unit tests for strategy_worker — targeting 90%+ coverage."""
import json
import uuid
import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest


# ── _execute_strategy_tick ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_tick_halted_by_circuit_breaker():
    """When circuit breaker is halted, tick returns 'skipped'."""
    from app.workers.strategy_worker import _execute_strategy_tick

    mock_redis_sync = MagicMock()
    mock_settings = MagicMock()
    mock_settings.redis_url = "redis://localhost"

    mock_async_redis = AsyncMock()

    with patch("redis.asyncio.from_url", return_value=mock_async_redis):
        with patch("app.core.risk_manager.CircuitBreaker") as MockCB:
            cb_instance = AsyncMock()
            cb_instance.is_halted.return_value = (True, "daily_sl_limit")
            MockCB.return_value = cb_instance

            result = await _execute_strategy_tick(
                redis_sync=mock_redis_sync,
                strategy_id=str(uuid.uuid4()),
                user_id=str(uuid.uuid4()),
                settings=mock_settings,
            )
            assert result == "skipped"


@pytest.mark.asyncio
async def test_tick_no_price_data():
    """When no price data cached, tick returns 'skipped'."""
    from app.workers.strategy_worker import _execute_strategy_tick

    mock_redis_sync = MagicMock()
    mock_redis_sync.get.side_effect = lambda key: (
        json.dumps({"config": {"instrument": "NIFTY"}, "wallet_type": "paper", "sizing": "half_kelly"})
        if "strategy_cfg" in key
        else None
    )
    mock_settings = MagicMock()
    mock_settings.redis_url = "redis://localhost"

    mock_async_redis = AsyncMock()

    with patch("redis.asyncio.from_url", return_value=mock_async_redis):
        with patch("app.core.risk_manager.CircuitBreaker") as MockCB:
            cb = AsyncMock()
            cb.is_halted.return_value = (False, None)
            MockCB.return_value = cb

            result = await _execute_strategy_tick(
                redis_sync=mock_redis_sync,
                strategy_id=str(uuid.uuid4()),
                user_id=str(uuid.uuid4()),
                settings=mock_settings,
            )
            assert result == "skipped"


@pytest.mark.asyncio
async def test_tick_zero_price():
    """When close price is 0, tick returns 'skipped'."""
    from app.workers.strategy_worker import _execute_strategy_tick

    mock_redis_sync = MagicMock()
    mock_redis_sync.get.side_effect = lambda key: (
        json.dumps({"config": {"instrument": "NIFTY"}, "wallet_type": "paper", "sizing": "half_kelly"})
        if "strategy_cfg" in key
        else json.dumps({"close": 0})
        if "price:" in key
        else None
    )
    mock_settings = MagicMock()
    mock_settings.redis_url = "redis://localhost"

    mock_async_redis = AsyncMock()

    with patch("redis.asyncio.from_url", return_value=mock_async_redis):
        with patch("app.core.risk_manager.CircuitBreaker") as MockCB:
            cb = AsyncMock()
            cb.is_halted.return_value = (False, None)
            MockCB.return_value = cb

            result = await _execute_strategy_tick(
                redis_sync=mock_redis_sync,
                strategy_id=str(uuid.uuid4()),
                user_id=str(uuid.uuid4()),
                settings=mock_settings,
            )
            assert result == "skipped"


@pytest.mark.asyncio
async def test_tick_no_signal_generated():
    """When compute_signal returns None, tick returns 'skipped'."""
    from app.workers.strategy_worker import _execute_strategy_tick

    sid = str(uuid.uuid4())
    mock_redis_sync = MagicMock()
    mock_redis_sync.get.side_effect = lambda key: (
        json.dumps({"config": {"instrument": "NIFTY", "direction": "long"}, "wallet_type": "paper", "sizing": "half_kelly"})
        if "strategy_cfg" in key
        else json.dumps({"close": 100.0})
        if "price:" in key
        else None
    )
    mock_settings = MagicMock()
    mock_settings.redis_url = "redis://localhost"

    mock_async_redis = AsyncMock()

    with patch("redis.asyncio.from_url", return_value=mock_async_redis):
        with patch("app.core.risk_manager.CircuitBreaker") as MockCB:
            cb = AsyncMock()
            cb.is_halted.return_value = (False, None)
            MockCB.return_value = cb

            with patch("app.engines.signal_engine.compute_signal", return_value=None):
                result = await _execute_strategy_tick(
                    redis_sync=mock_redis_sync,
                    strategy_id=sid,
                    user_id=str(uuid.uuid4()),
                    settings=mock_settings,
                )
                assert result == "skipped"


@pytest.mark.asyncio
async def test_tick_signal_semi_auto():
    """In semi_auto mode, tick generates signal but does not trade."""
    from app.workers.strategy_worker import _execute_strategy_tick

    sid = str(uuid.uuid4())
    uid = str(uuid.uuid4())
    mock_redis_sync = MagicMock()
    mock_redis_sync.get.side_effect = lambda key: (
        json.dumps({
            "config": {"instrument": "NIFTY", "direction": "long"},
            "wallet_type": "paper",
            "sizing": "half_kelly",
            "automation_mode": "semi_auto",
        })
        if "strategy_cfg" in key
        else json.dumps({"close": 100.0})
        if "price:" in key
        else None
    )
    mock_settings = MagicMock()
    mock_settings.redis_url = "redis://localhost"

    mock_signal = MagicMock()
    mock_signal.instrument = "NIFTY"
    mock_signal.direction = "long"
    mock_signal.entry = 100.0
    mock_signal.stop_loss = 98.0
    mock_signal.target = 104.0
    mock_signal.rr_ratio = 2.0

    with patch("redis.asyncio.from_url") as mock_aioredis_from_url:
        mock_async_redis = AsyncMock()
        mock_aioredis_from_url.return_value = mock_async_redis

        with patch("app.core.risk_manager.CircuitBreaker") as MockCB:
            cb = AsyncMock()
            cb.is_halted.return_value = (False, None)
            MockCB.return_value = cb

            with patch("app.engines.signal_engine.compute_signal", return_value=mock_signal):
                with patch("app.core.database._get_session_maker") as mock_sm:
                    mock_session = AsyncMock()
                    mock_signal_row = MagicMock()
                    mock_signal_row.id = uuid.uuid4()
                    mock_signal_row.valid_until = datetime.now(timezone.utc)

                    # Guard check: no existing pending signals or open trades
                    mock_session.scalar = AsyncMock(return_value=None)

                    # Mock session.execute() to return a Result-like object
                    # with .scalars().first() chain (used by wallet query)
                    mock_scalars = MagicMock()
                    mock_scalars.first.return_value = None  # No wallet found
                    mock_result = MagicMock()
                    mock_result.scalars.return_value = mock_scalars
                    mock_session.execute = AsyncMock(return_value=mock_result)

                    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
                    mock_session.__aexit__ = AsyncMock(return_value=False)

                    async def mock_refresh(obj):
                        obj.id = mock_signal_row.id
                        obj.valid_until = mock_signal_row.valid_until

                    mock_session.refresh = mock_refresh
                    mock_sm.return_value.return_value = mock_session

                    with patch("app.core.notifications.notify", new_callable=AsyncMock):
                        result = await _execute_strategy_tick(
                            redis_sync=mock_redis_sync,
                            strategy_id=sid,
                            user_id=uid,
                            settings=mock_settings,
                        )
                    assert result == "signal"


# ── stop_strategy ────────────────────────────────────────────────────────────


def test_stop_strategy_publishes_kill():
    """stop_strategy should publish kill signal to Redis."""
    mock_r = MagicMock()

    with patch("redis.from_url", return_value=mock_r):
        from app.workers.strategy_worker import stop_strategy

        sid = str(uuid.uuid4())
        uid = str(uuid.uuid4())
        stop_strategy(sid, uid)

        mock_r.publish.assert_called_once()
        call_args = mock_r.publish.call_args
        assert f"kill:strategy:{sid}" in call_args[0][0]


# ── run_strategy kill signal ─────────────────────────────────────────────────


def test_run_strategy_exits_on_kill():
    """run_strategy should exit loop when kill signal received."""
    mock_r = MagicMock()

    mock_pubsub = MagicMock()
    mock_pubsub.get_message.return_value = {
        "type": "message",
        "data": json.dumps({"reason": "user_toggle_off"}),
    }
    mock_r.pubsub.return_value = mock_pubsub

    with patch("redis.from_url", return_value=mock_r):
        with patch("app.core.config.get_settings") as mock_gs:
            mock_gs.return_value = MagicMock(redis_url="redis://localhost")
            # Import the underlying function, not the Celery task proxy
            from app.workers.strategy_worker import run_strategy
            # Use .run() to call the underlying function (bypass Celery task wrapper)
            result = run_strategy.run(str(uuid.uuid4()), str(uuid.uuid4()))
            assert result["status"] == "killed"


# ── _run_async helper ─────────────────────────────────────────────────────────


def test_run_async_data_worker():
    """_run_async should run coroutines in a thread-local event loop."""
    from app.workers.data_worker import _run_async

    async def sample_coro():
        return 42

    result = _run_async(sample_coro())
    assert result == 42


# ── POLL_INTERVAL ─────────────────────────────────────────────────────────────


def test_poll_interval_value():
    from app.workers.strategy_worker import POLL_INTERVAL

    assert POLL_INTERVAL == 5
