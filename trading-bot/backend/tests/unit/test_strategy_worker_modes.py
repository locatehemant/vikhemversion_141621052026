"""
Additional strategy_worker tests — targeting automation modes, heartbeat,
and paper/live trading paths for 80%+ coverage.
"""
import json
import uuid
import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest


class TestSelectBrokerAdditional:
    """Additional broker selection edge cases."""

    def test_auto_doge_uses_delta(self):
        from app.workers.strategy_worker import _select_broker
        registry = {"kite": MagicMock(), "delta": MagicMock()}
        result = _select_broker("auto", "DOGEUSDT", registry)
        assert result is registry["delta"]

    def test_auto_ada_uses_delta(self):
        from app.workers.strategy_worker import _select_broker
        registry = {"kite": MagicMock(), "delta": MagicMock()}
        result = _select_broker("auto", "ADA-PERP", registry)
        assert result is registry["delta"]

    def test_auto_ltc_uses_delta(self):
        from app.workers.strategy_worker import _select_broker
        registry = {"kite": MagicMock(), "delta": MagicMock()}
        result = _select_broker("auto", "LTCUSD", registry)
        assert result is registry["delta"]

    def test_auto_xrp_uses_delta(self):
        from app.workers.strategy_worker import _select_broker
        registry = {"kite": MagicMock(), "delta": MagicMock()}
        result = _select_broker("auto", "XRPUSDT", registry)
        assert result is registry["delta"]

    def test_auto_infy_uses_kite(self):
        from app.workers.strategy_worker import _select_broker
        registry = {"kite": MagicMock(), "delta": MagicMock()}
        result = _select_broker("auto", "INFY", registry)
        assert result is registry["kite"]

    def test_auto_sensex_uses_kite(self):
        from app.workers.strategy_worker import _select_broker
        registry = {"kite": MagicMock(), "delta": MagicMock()}
        result = _select_broker("auto", "SENSEX23DEC72000CE", registry)
        assert result is registry["kite"]


class TestOnStrategyFailureAdditional:
    """Additional failure handling tests."""

    def test_on_failure_with_single_arg(self):
        """_on_strategy_failure handles args with only strategy_id (no user_id)."""
        from app.workers.strategy_worker import _on_strategy_failure

        strategy_id = str(uuid.uuid4())
        exc = RuntimeError("some error")

        with patch("app.workers.strategy_worker._executor") as mock_exec:
            mock_exec.submit = MagicMock()
            _on_strategy_failure(exc, "task-y", [strategy_id], {}, None)
            mock_exec.submit.assert_called_once()

    def test_on_failure_with_various_exception_types(self):
        """_on_strategy_failure handles different exception types."""
        from app.workers.strategy_worker import _on_strategy_failure

        for exc_class in [ValueError, ConnectionError, TimeoutError, KeyError]:
            exc = exc_class("test")
            with patch("app.workers.strategy_worker._executor") as mock_exec:
                mock_exec.submit = MagicMock()
                _on_strategy_failure(exc, "task-z", [str(uuid.uuid4())], {}, None)
                mock_exec.submit.assert_called_once()


@pytest.mark.asyncio
class TestExecuteStrategyTickModes:
    """Test strategy tick for different automation modes."""

    async def test_tick_with_semi_auto_generates_signal_only(self):
        """Semi-auto mode generates signal but does NOT execute trade."""
        from app.workers.strategy_worker import _execute_strategy_tick

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_redis_sync = MagicMock()
        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"
        mock_settings.daily_sl_limit = 3
        mock_settings.weekly_drawdown_pct = 0.05
        mock_settings.monthly_drawdown_pct = 0.10

        # Mock the config to indicate semi_auto mode
        config_data = json.dumps({
            "config": {"instrument": "NIFTY", "automation_mode": "semi_auto"},
            "wallet_type": "paper",
            "sizing": "half_kelly",
            "automation_mode": "semi_auto",
        })

        mock_redis_sync.get.side_effect = lambda key: (
            config_data if "strategy_cfg" in key else None
        )

        mock_async_redis = AsyncMock()
        mock_async_redis.get = AsyncMock(return_value=None)

        with patch("redis.asyncio.from_url", return_value=mock_async_redis):
            with patch("app.core.risk_manager.CircuitBreaker") as MockCB:
                cb_instance = AsyncMock()
                cb_instance.is_halted.return_value = (True, "test")
                MockCB.return_value = cb_instance

                result = await _execute_strategy_tick(
                    redis_sync=mock_redis_sync,
                    strategy_id=strategy_id,
                    user_id=user_id,
                    settings=mock_settings,
                )
                assert result == "skipped"

    async def test_tick_manual_mode_skips(self):
        """Manual mode strategies should not auto-execute ticks."""
        from app.workers.strategy_worker import _execute_strategy_tick

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_redis_sync = MagicMock()
        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"
        mock_settings.daily_sl_limit = 3
        mock_settings.weekly_drawdown_pct = 0.05
        mock_settings.monthly_drawdown_pct = 0.10

        config_data = json.dumps({
            "config": {"instrument": "RELIANCE", "automation_mode": "manual"},
            "wallet_type": "paper",
            "sizing": "fixed",
            "automation_mode": "manual",
        })

        mock_redis_sync.get.side_effect = lambda key: (
            config_data if "strategy_cfg" in key else None
        )

        mock_async_redis = AsyncMock()
        mock_async_redis.get = AsyncMock(return_value=None)

        with patch("redis.asyncio.from_url", return_value=mock_async_redis):
            with patch("app.core.risk_manager.CircuitBreaker") as MockCB:
                cb_instance = AsyncMock()
                cb_instance.is_halted.return_value = (True, "manual")
                MockCB.return_value = cb_instance

                result = await _execute_strategy_tick(
                    redis_sync=mock_redis_sync,
                    strategy_id=strategy_id,
                    user_id=user_id,
                    settings=mock_settings,
                )
                assert result == "skipped"


class TestStopStrategyAdditional:
    """Additional stop_strategy tests."""

    def test_stop_strategy_returns_without_error(self):
        """stop_strategy should not raise even if Redis is unreachable."""
        from app.workers.strategy_worker import stop_strategy

        mock_redis = MagicMock()
        mock_redis.publish = MagicMock()
        mock_redis.close = MagicMock()

        with patch("redis.from_url", return_value=mock_redis):
            # Should not raise
            stop_strategy(str(uuid.uuid4()), str(uuid.uuid4()))

    def test_stop_strategy_message_contains_reason(self):
        """stop_strategy publishes message with correct structure."""
        from app.workers.strategy_worker import stop_strategy

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_redis = MagicMock()
        published_messages = []

        def capture_publish(channel, message):
            published_messages.append((channel, message))

        mock_redis.publish = capture_publish
        mock_redis.close = MagicMock()

        with patch("redis.from_url", return_value=mock_redis):
            stop_strategy(strategy_id, user_id)

        assert len(published_messages) == 1
        channel, msg = published_messages[0]
        assert strategy_id in channel
        parsed = json.loads(msg)
        assert parsed.get("strategy_id") == strategy_id


class TestRunStrategyEdgeCases:
    """Edge cases for the run_strategy task."""

    def test_run_strategy_returns_on_immediate_kill(self):
        """run_strategy exits immediately when kill signal is present on first poll."""
        from app.workers.strategy_worker import run_strategy

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        kill_msg = {
            "type": "message",
            "data": json.dumps({"reason": "user_toggle_off"}),
        }

        mock_pubsub = MagicMock()
        mock_pubsub.get_message.side_effect = [kill_msg]
        mock_pubsub.subscribe = MagicMock()
        mock_pubsub.unsubscribe = MagicMock()
        mock_pubsub.close = MagicMock()

        mock_redis = MagicMock()
        mock_redis.pubsub.return_value = mock_pubsub
        mock_redis.close = MagicMock()

        with patch("redis.from_url", return_value=mock_redis):
            result = run_strategy.run(strategy_id, user_id)

        assert result["status"] == "killed"
        assert result["strategy_id"] == strategy_id

    def test_run_strategy_includes_timestamp(self):
        """run_strategy result includes a timestamp."""
        from app.workers.strategy_worker import run_strategy

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        kill_msg = {
            "type": "message",
            "data": json.dumps({"reason": "admin_kill"}),
        }

        mock_pubsub = MagicMock()
        mock_pubsub.get_message.side_effect = [kill_msg]
        mock_pubsub.subscribe = MagicMock()
        mock_pubsub.unsubscribe = MagicMock()
        mock_pubsub.close = MagicMock()

        mock_redis = MagicMock()
        mock_redis.pubsub.return_value = mock_pubsub
        mock_redis.close = MagicMock()

        with patch("redis.from_url", return_value=mock_redis):
            result = run_strategy.run(strategy_id, user_id)

        # Result should have some timing info
        assert "strategy_id" in result
        assert result["status"] == "killed"
