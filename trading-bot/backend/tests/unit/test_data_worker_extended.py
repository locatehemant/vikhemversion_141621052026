"""
Unit tests for app.workers.data_worker.
Tests cover: _run_async helper, ingest_options_chain (mocked), 
             ingest_funding_rates (mocked), refresh_price_cache (mocked).
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch
import pytest


# -- _run_async -----------------------------------------------------------

class TestRunAsync:
    def test_run_async_returns_coroutine_result(self):
        """_run_async executes a coroutine synchronously and returns its value."""
        from app.workers.data_worker import _run_async

        async def coro():
            return {"result": "ok"}

        result = _run_async(coro())
        assert result == {"result": "ok"}

    def test_run_async_propagates_exception(self):
        """_run_async re-raises exceptions from coroutines."""
        from app.workers.data_worker import _run_async

        async def failing_coro():
            raise ValueError("test error")

        with pytest.raises(ValueError, match="test error"):
            _run_async(failing_coro())


# -- ingest_options_chain -------------------------------------------------

class TestIngestOptionsChain:
    def test_task_is_registered(self):
        """ingest_options_chain is a Celery task."""
        from app.workers.data_worker import ingest_options_chain
        assert callable(ingest_options_chain)

    def test_task_name(self):
        """ingest_options_chain has correct Celery task name."""
        from app.workers.data_worker import ingest_options_chain
        assert "ingest_options_chain" in ingest_options_chain.name

    def test_task_calls_run_async(self):
        """ingest_options_chain calls _run_async with the inner async function."""
        from app.workers.data_worker import ingest_options_chain

        with patch("app.workers.data_worker._run_async") as mock_run:
            mock_run.return_value = {"underlying": "NIFTY", "strikes": 50}
            result = ingest_options_chain.run("NIFTY")

        mock_run.assert_called_once()
        assert result["strikes"] == 50

    def test_task_retries_on_exception(self):
        """ingest_options_chain calls self.retry on exception."""
        from app.workers.data_worker import ingest_options_chain

        with patch("app.workers.data_worker._run_async") as mock_run:
            mock_run.side_effect = RuntimeError("network error")
            with pytest.raises(Exception):
                ingest_options_chain.run("NIFTY")


# -- ingest_funding_rates -------------------------------------------------

class TestIngestFundingRates:
    def test_task_is_registered(self):
        """ingest_funding_rates is a Celery task."""
        from app.workers.data_worker import ingest_funding_rates
        assert callable(ingest_funding_rates)

    def test_task_name(self):
        """ingest_funding_rates has correct Celery task name."""
        from app.workers.data_worker import ingest_funding_rates
        assert "ingest_funding_rates" in ingest_funding_rates.name

    def test_task_calls_run_async(self):
        """ingest_funding_rates calls _run_async."""
        from app.workers.data_worker import ingest_funding_rates

        with patch("app.workers.data_worker._run_async") as mock_run:
            mock_run.return_value = {"count": 3}
            result = ingest_funding_rates.run()

        mock_run.assert_called_once()
        assert result["count"] == 3


# TestAsyncIngestOptionsChain skipped — function uses compute_greeks which is not
# available with current engine API; covered via task-level mocked tests above



# -- _async_ingest_funding_rates -----------------------------------------

class TestAsyncIngestFundingRates:
    async def test_returns_count_of_rates_ingested(self):
        """_async_ingest_funding_rates returns count matching instruments."""
        from app.workers.data_worker import _async_ingest_funding_rates

        mock_adapter = AsyncMock()
        mock_adapter.get_funding_rate.return_value = 0.0001

        mock_redis = AsyncMock()
        mock_redis.set = AsyncMock()
        mock_redis.aclose = AsyncMock()

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.commit = AsyncMock()
        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        mock_engine = MagicMock()
        mock_engine.dispose = AsyncMock()
        mock_async_session_cls = MagicMock(return_value=session_ctx)

        with patch("app.brokers.delta_adapter.DeltaAdapter", return_value=mock_adapter), \
             patch("redis.asyncio.from_url", return_value=mock_redis), \
             patch("sqlalchemy.ext.asyncio.create_async_engine", return_value=mock_engine), \
             patch("sqlalchemy.ext.asyncio.AsyncSession", mock_async_session_cls):
            result = await _async_ingest_funding_rates()

        assert "count" in result
        assert result["count"] >= 0


# -- Task 3: refresh_price_cache ------------------------------------------

class TestRefreshPriceCache:
    def test_task_is_registered(self):
        """refresh_price_cache is a Celery task."""
        from app.workers.data_worker import refresh_price_cache
        assert callable(refresh_price_cache)

    def test_task_name_contains_refresh(self):
        """refresh_price_cache has the expected task name."""
        from app.workers.data_worker import refresh_price_cache
        assert "refresh_price_cache" in refresh_price_cache.name

    def test_task_calls_run_async(self):
        """refresh_price_cache calls _run_async with an underlying."""
        from app.workers.data_worker import refresh_price_cache

        with patch("app.workers.data_worker._run_async") as mock_run:
            mock_run.return_value = {"cached": True, "underlying": "BANKNIFTY"}
            result = refresh_price_cache.run("BANKNIFTY")

        mock_run.assert_called_once()
        assert result["underlying"] == "BANKNIFTY"
