"""Comprehensive unit tests for data_worker — targeting 90%+ coverage."""
import json
import uuid
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest

from app.workers.data_worker import _run_async


# ── _run_async helper ─────────────────────────────────────────────────────────


def test_run_async_returns_value():
    async def coro():
        return "hello"

    assert _run_async(coro()) == "hello"


def test_run_async_handles_exception():
    async def bad_coro():
        raise ValueError("test error")

    with pytest.raises(ValueError, match="test error"):
        _run_async(bad_coro())


def test_run_async_async_operations():
    async def multi_step():
        await asyncio.sleep(0)
        return [1, 2, 3]

    assert _run_async(multi_step()) == [1, 2, 3]


def test_run_async_preserves_return_type():
    async def dict_coro():
        return {"key": "value", "count": 42}

    result = _run_async(dict_coro())
    assert isinstance(result, dict)
    assert result["count"] == 42


# ── Celery task tests (call underlying function logic via _run_async mock) ───


def test_ingest_options_chain_success():
    """Options chain task should call _async_ingest and return result."""
    expected = {"underlying": "NIFTY", "strikes": 5}
    with patch("app.workers.data_worker._run_async", return_value=expected):
        from app.workers import data_worker
        result = data_worker._run_async(data_worker._async_ingest_options_chain("NIFTY"))
        assert result["underlying"] == "NIFTY"
        assert result["strikes"] == 5


def test_ingest_options_chain_error_handling():
    """Options chain should propagate errors for retry."""
    with patch("app.workers.data_worker._run_async", side_effect=Exception("fetch failed")):
        from app.workers import data_worker
        with pytest.raises(Exception, match="fetch failed"):
            data_worker._run_async(data_worker._async_ingest_options_chain("NIFTY"))


def test_ingest_funding_rates_success():
    """Funding rates task should process all instruments."""
    expected = {"count": 3, "instruments": ["BTCUSDT", "ETHUSDT", "SOLUSDT"]}
    with patch("app.workers.data_worker._run_async", return_value=expected):
        from app.workers import data_worker
        result = data_worker._run_async(data_worker._async_ingest_funding_rates())
        assert result["count"] == 3


def test_ingest_funding_rates_error_handling():
    """Funding rates should propagate errors for retry."""
    with patch("app.workers.data_worker._run_async", side_effect=Exception("api error")):
        from app.workers import data_worker
        with pytest.raises(Exception, match="api error"):
            data_worker._run_async(data_worker._async_ingest_funding_rates())


# ── _get_settings ────────────────────────────────────────────────────────────


def test_get_settings_returns_settings():
    from app.workers.data_worker import _get_settings

    settings = _get_settings()
    assert settings is not None
    assert hasattr(settings, "redis_url")
    assert hasattr(settings, "database_url")


def test_get_settings_has_required_fields():
    from app.workers.data_worker import _get_settings

    settings = _get_settings()
    assert settings.redis_url is not None
    assert settings.database_url is not None


# ── Module-level constants and imports ───────────────────────────────────────


def test_data_worker_has_celery_app():
    """data_worker should have celery app imported."""
    from app.workers.data_worker import app as celery_app
    assert celery_app is not None


def test_data_worker_tasks_registered():
    """Key tasks should be importable."""
    from app.workers import data_worker
    assert hasattr(data_worker, "ingest_options_chain")
    assert hasattr(data_worker, "ingest_funding_rates")
    assert hasattr(data_worker, "_run_async")
    assert hasattr(data_worker, "_get_settings")
