"""
Unit tests for app.workers.beat_tasks -- expunge_stale_signals.
All DB and Redis calls are mocked.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest


# -- _do_expunge_stale_signals --------------------------------------------

class TestDoExpungeStaleSignals:
    async def test_returns_zero_when_no_stale_signals(self):
        """Returns expired_count=0 when there are no stale signals."""
        from app.workers.beat_tasks import _do_expunge_stale_signals

        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.all.return_value = []       # No signals to expire
        mock_session.execute.return_value = mock_result
        mock_session.commit = AsyncMock()

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("app.core.database._get_session_maker") as mock_maker:
            mock_maker.return_value.return_value = session_ctx
            result = await _do_expunge_stale_signals()

        assert result["expired_count"] == 0
        assert "checked_at" in result

    async def test_expires_stale_signals_and_publishes_events(self):
        """Marks stale signals expired and publishes Redis events."""
        from app.workers.beat_tasks import _do_expunge_stale_signals

        signal_id = uuid.uuid4()
        user_id = uuid.uuid4()
        mock_row = MagicMock()
        mock_row.id = signal_id
        mock_row.user_id = user_id

        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.all.return_value = [mock_row]
        mock_session.execute.return_value = mock_result
        mock_session.commit = AsyncMock()

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        mock_redis = AsyncMock()
        mock_redis.publish = AsyncMock(return_value=0)
        mock_redis.aclose = AsyncMock()

        with patch("app.core.database._get_session_maker") as mock_maker, \
             patch("redis.asyncio.from_url", return_value=mock_redis):
            mock_maker.return_value.return_value = session_ctx
            result = await _do_expunge_stale_signals()

        assert result["expired_count"] == 1
        mock_redis.publish.assert_called_once()

    async def test_checked_at_is_recent_timestamp(self):
        """checked_at in the result is a recent ISO timestamp."""
        from app.workers.beat_tasks import _do_expunge_stale_signals

        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.all.return_value = []
        mock_session.execute.return_value = mock_result

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("app.core.database._get_session_maker") as mock_maker:
            mock_maker.return_value.return_value = session_ctx
            result = await _do_expunge_stale_signals()

        # Should be a valid ISO-format timestamp
        ts = datetime.fromisoformat(result["checked_at"])
        now = datetime.now(timezone.utc)
        diff = abs((now - ts).total_seconds())
        assert diff < 5  # within 5 seconds of now


# -- expunge_stale_signals (Celery task) ----------------------------------

class TestExpungeStaleSignalsTask:
    def test_task_is_registered(self):
        """expunge_stale_signals is a registered Celery task."""
        from app.workers.beat_tasks import expunge_stale_signals
        assert callable(expunge_stale_signals)

    def test_task_name(self):
        """expunge_stale_signals has correct Celery task name."""
        from app.workers.beat_tasks import expunge_stale_signals
        assert expunge_stale_signals.name == "app.workers.beat_tasks.expunge_stale_signals"


# -- _run_async helper ----------------------------------------------------

class TestRunAsync:
    def test_run_async_executes_coroutine(self):
        """_run_async runs an async coroutine synchronously and returns result."""
        from app.workers.beat_tasks import _run_async

        async def simple_coro():
            return 42

        result = _run_async(simple_coro())
        assert result == 42
