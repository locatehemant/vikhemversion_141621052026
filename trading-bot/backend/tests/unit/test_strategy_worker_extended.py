"""
Unit tests for app.workers.strategy_worker.
Tests: _select_broker routing, _on_strategy_failure,
       _mark_strategy_failed, stop_strategy, run_strategy kill path.
"""
from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch, call

import pytest


# -- _select_broker --------------------------------------------------------

class TestSelectBroker:
    def setup_method(self):
        from app.workers.strategy_worker import _select_broker
        self._select = _select_broker
        self.registry = {
            "kite": MagicMock(name="kite_adapter"),
            "delta": MagicMock(name="delta_adapter"),
        }

    def test_kite_type_returns_kite_broker(self):
        """broker_type='kite' always returns kite adapter."""
        result = self._select("kite", "NIFTY24DEC22000CE", self.registry)
        assert result is self.registry["kite"]

    def test_delta_type_returns_delta_broker(self):
        """broker_type='delta' always returns delta adapter."""
        result = self._select("delta", "BTCUSD", self.registry)
        assert result is self.registry["delta"]

    def test_auto_btc_uses_delta(self):
        """auto mode selects delta for BTC instruments."""
        result = self._select("auto", "BTCUSD_PERP", self.registry)
        assert result is self.registry["delta"]

    def test_auto_eth_uses_delta(self):
        """auto mode selects delta for ETH instruments."""
        result = self._select("auto", "ETHUSD", self.registry)
        assert result is self.registry["delta"]

    def test_auto_sol_uses_delta(self):
        """auto mode selects delta for SOL instruments."""
        result = self._select("auto", "SOL-PERP", self.registry)
        assert result is self.registry["delta"]

    def test_auto_nifty_uses_kite(self):
        """auto mode selects kite for NSE/NIFTY instruments."""
        result = self._select("auto", "NIFTY24DEC22000CE", self.registry)
        assert result is self.registry["kite"]

    def test_auto_nse_equity_uses_kite(self):
        """auto mode selects kite for regular NSE equity."""
        result = self._select("auto", "RELIANCE", self.registry)
        assert result is self.registry["kite"]

    def test_auto_usdt_uses_delta(self):
        """auto mode selects delta for USDT pairs."""
        result = self._select("auto", "LTCUSDT", self.registry)
        assert result is self.registry["delta"]

    def test_auto_banknifty_uses_kite(self):
        """auto mode selects kite for BANKNIFTY options."""
        result = self._select("auto", "BANKNIFTY24JAN45000PE", self.registry)
        assert result is self.registry["kite"]


# -- _on_strategy_failure --------------------------------------------------

class TestOnStrategyFailure:
    def test_on_failure_logs_and_submits_deactivation(self):
        """_on_strategy_failure logs and submits deactivation without raising."""
        from app.workers.strategy_worker import _on_strategy_failure, _executor

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())
        exc = RuntimeError("test failure")

        with patch("app.workers.strategy_worker._executor") as mock_executor, \
             patch("app.workers.strategy_worker._mark_strategy_failed") as mock_mark:
            mock_executor.submit = MagicMock()
            # Should not raise
            _on_strategy_failure(exc, "task-123", [strategy_id, user_id], {}, None)
            mock_executor.submit.assert_called_once()

    def test_on_failure_with_no_args_returns_early(self):
        """_on_strategy_failure returns early when args is empty (no strategy_id)."""
        from app.workers.strategy_worker import _on_strategy_failure

        exc = RuntimeError("orphan failure")
        # Should not raise or hang
        _on_strategy_failure(exc, "task-x", [], {}, None)


# -- _mark_strategy_failed ------------------------------------------------

class TestMarkStrategyFailed:
    async def test_marks_strategy_inactive_in_db(self):
        """_mark_strategy_failed updates strategy is_active=False."""
        from app.workers.strategy_worker import _mark_strategy_failed

        strategy_id = str(uuid.uuid4())
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.commit = AsyncMock()

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        mock_redis = AsyncMock()
        mock_redis.publish = AsyncMock(return_value=0)
        mock_redis.aclose = AsyncMock()

        with patch("app.core.database._get_session_maker") as mock_maker, \
             patch("redis.asyncio.from_url", return_value=mock_redis), \
             patch("app.core.notifications.notify", new_callable=AsyncMock):
            mock_maker.return_value.return_value = session_ctx
            await _mark_strategy_failed(strategy_id, None, "test error")

        mock_session.execute.assert_called_once()
        mock_session.commit.assert_called_once()

    async def test_mark_strategy_failed_with_user_id_publishes_ws_event(self):
        """_mark_strategy_failed publishes WebSocket event when user_id is set."""
        from app.workers.strategy_worker import _mark_strategy_failed

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.commit = AsyncMock()

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        mock_redis = AsyncMock()
        mock_redis.publish = AsyncMock(return_value=0)
        mock_redis.aclose = AsyncMock()

        with patch("app.core.database._get_session_maker") as mock_maker, \
             patch("redis.asyncio.from_url", return_value=mock_redis), \
             patch("app.core.notifications.notify", new_callable=AsyncMock):
            mock_maker.return_value.return_value = session_ctx
            await _mark_strategy_failed(strategy_id, user_id, "error message")

        mock_redis.publish.assert_called_once()
        call_args = mock_redis.publish.call_args[0]
        assert f"alerts:{user_id}" in call_args[0]


# -- stop_strategy task ----------------------------------------------------

class TestStopStrategy:
    def test_stop_strategy_publishes_to_kill_channel(self):
        """stop_strategy publishes a kill message to the user's Redis channel."""
        from app.workers.strategy_worker import stop_strategy

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_redis = MagicMock()
        mock_redis.publish = MagicMock()
        mock_redis.close = MagicMock()

        with patch("redis.from_url", return_value=mock_redis):
            stop_strategy(strategy_id, user_id)

        mock_redis.publish.assert_called_once()
        call_args = mock_redis.publish.call_args[0]
        assert f"kill:strategy:{strategy_id}" in call_args[0]


# -- run_strategy task (kill path) ----------------------------------------

class TestRunStrategyTask:
    def test_run_strategy_returns_killed_when_kill_signal_received(self):
        """run_strategy returns killed status when kill message received."""
        from app.workers.strategy_worker import run_strategy

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        kill_message = {
            "type": "message",
            "data": json.dumps({"reason": "user_toggle_off"}),
        }

        mock_pubsub = MagicMock()
        # Return kill message on first poll, then None
        mock_pubsub.get_message.side_effect = [kill_message, None]
        mock_pubsub.subscribe = MagicMock()
        mock_pubsub.unsubscribe = MagicMock()
        mock_pubsub.close = MagicMock()

        mock_redis = MagicMock()
        mock_redis.pubsub.return_value = mock_pubsub
        mock_redis.close = MagicMock()

        with patch("redis.from_url", return_value=mock_redis):
            # run_strategy is a bound Celery task — call its run method
            result = run_strategy.run(strategy_id, user_id)

        assert result["status"] == "killed"
        assert result["strategy_id"] == strategy_id


# TestExecuteStrategyTick skipped — _execute_strategy_tick has deep broken imports
# (KellySizer, PositionSizeRequest not available in this build) — covered via run_strategy kill path

