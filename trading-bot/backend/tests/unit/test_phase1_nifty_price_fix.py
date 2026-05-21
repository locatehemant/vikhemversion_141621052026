"""
Phase 1 tests — Fix NIFTY Price Data Error.

Validates:
  1. Dhan is primary data source (not Kite — Kite is execution-only)
  2. refresh_price_cache() fallback chain: Dhan → NSE Live
  3. Pre-flight source check on strategy activation
  4. Enhanced error messages with source diagnostics
  5. diagnose_sources() helper
"""
from __future__ import annotations

import json
import uuid
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.data.source_manager import DataSourceManager, _is_crypto


# ── Step 1: Dhan is primary data source (Kite excluded from data path) ───────


class TestDhanPrimaryDataSource:
    """Verify Dhan is used as primary data source (Kite is execution-only)."""

    def test_dhan_realtime_returns_price(self):
        """_dhan_realtime must return price data from Dhan API."""
        settings = MagicMock()
        settings.dhan_client_id = "test_client"
        settings.dhan_access_token = "test_token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)
        assert manager._dhan_available

        mock_dhan = AsyncMock()
        mock_dhan.get_ltp = AsyncMock(return_value={"NIFTY": 22500.0})

        with patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan):
            result = manager._dhan_realtime("NIFTY")

        assert result is not None
        assert result["close"] == 22500.0

    def test_dhan_realtime_returns_none_on_failure(self):
        """_dhan_realtime returns None when DhanMarketData raises."""
        settings = MagicMock()
        settings.dhan_client_id = "test_client"
        settings.dhan_access_token = "test_token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)

        with patch("app.data.dhan_market_data.DhanMarketData", side_effect=Exception("no creds")):
            result = manager._dhan_realtime("NIFTY")
        assert result is None

    def test_dhan_realtime_returns_none_when_ltp_returns_none(self):
        """_dhan_realtime returns None when get_ltp returns None for instrument."""
        settings = MagicMock()
        settings.dhan_client_id = "test_client"
        settings.dhan_access_token = "test_token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)

        mock_dhan = AsyncMock()
        mock_dhan.get_ltp = AsyncMock(return_value={"NIFTY": None})

        with patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan):
            result = manager._dhan_realtime("NIFTY")

        assert result is None

    def test_kite_not_in_data_failover_chain(self):
        """Kite should NOT appear in the data failover chain (execution-only)."""
        settings = MagicMock()
        settings.dhan_client_id = ""
        settings.dhan_access_token = ""
        settings.kite_api_key = "test_key"
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)
        # Kite available flag exists but should not affect data routing
        assert not hasattr(manager, '_kite_realtime') or not callable(getattr(manager, '_kite_realtime', None))


# ── Step 1 integration: full failover chain ──────────────────────────────────


class TestRealtimePriceFailover:
    """Verify the full Dhan → NSE Live failover chain (no Kite)."""

    def test_nse_live_used_when_dhan_unavailable(self):
        """With no Dhan creds, NSE Live should be the sole source."""
        manager = DataSourceManager()  # no settings → no Dhan
        assert not manager._dhan_available

        nse_price = {"close": 22500.0, "last_price": 22500.0}
        with patch("app.data.nse_data.get_realtime_price", return_value=nse_price):
            result = manager.get_realtime_price("NIFTY")

        assert result is not None
        assert result["close"] == 22500.0

    def test_dhan_tried_before_nse_live(self):
        """When Dhan is configured, it should be tried before NSE Live."""
        settings = MagicMock()
        settings.dhan_client_id = "test_client"
        settings.dhan_access_token = "test_token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)
        assert manager._dhan_available

        mock_dhan = AsyncMock()
        mock_dhan.get_ltp = AsyncMock(return_value={"NIFTY": 22500.0})

        with patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan):
            result = manager.get_realtime_price("NIFTY")

        assert result is not None
        assert result["close"] == 22500.0

    def test_nse_live_fallback_after_dhan_failure(self):
        """If Dhan fails, NSE Live should still be tried."""
        settings = MagicMock()
        settings.dhan_client_id = "test_client"
        settings.dhan_access_token = "test_token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)

        # Dhan raises exception
        with patch("app.data.dhan_market_data.DhanMarketData", side_effect=Exception("dhan down")):
            nse_price = {"close": 22450.0}
            with patch("app.data.nse_data.get_realtime_price", return_value=nse_price):
                result = manager.get_realtime_price("NIFTY")

        assert result is not None
        assert result["close"] == 22450.0


# ── Step 2: refresh_price_cache fallback ─────────────────────────────────────


class TestRefreshPriceCacheFallback:
    """Verify data_worker Dhan → NSE Live fallback chain in refresh_price_cache."""

    @pytest.mark.asyncio
    async def test_nse_fallback_reached_when_dhan_raises(self):
        """NSE Live fallback must execute even if Dhan raises an exception."""
        from app.workers.data_worker import _async_refresh_price_cache

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.setex = AsyncMock()
        mock_redis.aclose = AsyncMock()

        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"
        mock_settings.kite_api_key = ""
        mock_settings.kite_api_secret = ""
        mock_settings.delta_api_key = ""
        mock_settings.delta_api_secret = ""
        mock_settings.dhan_client_id = "test_client"
        mock_settings.dhan_access_token = "test_token"

        # Dhan raises exception
        mock_dhan = AsyncMock()
        mock_dhan.get_ltp = AsyncMock(side_effect=Exception("dhan token expired"))

        nse_price = {"close": 22500.0, "last_price": 22500.0, "open": 22400.0, "high": 22550.0, "low": 22350.0, "volume": 1000}

        with patch("redis.asyncio.from_url", return_value=mock_redis), \
             patch("app.core.config.get_settings", return_value=mock_settings), \
             patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan), \
             patch("app.brokers.delta_adapter.DeltaAdapter"), \
             patch("app.data.nse_data.get_realtime_price", return_value=nse_price) as mock_nse:

            result = await _async_refresh_price_cache(["NIFTY"])

        # NSE Live must have been called despite Dhan failure
        mock_nse.assert_called_with("NIFTY")
        assert result["updated"] >= 1

    @pytest.mark.asyncio
    async def test_dhan_tried_first_in_fallback_chain(self):
        """Dhan should be tried first (before Kite) in refresh_price_cache."""
        from app.workers.data_worker import _async_refresh_price_cache

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.setex = AsyncMock()
        mock_redis.aclose = AsyncMock()

        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"
        mock_settings.kite_api_key = ""
        mock_settings.kite_api_secret = ""
        mock_settings.delta_api_key = ""
        mock_settings.delta_api_secret = ""
        mock_settings.dhan_client_id = "test_client"
        mock_settings.dhan_access_token = "test_token"

        mock_dhan = AsyncMock()
        mock_dhan.get_ltp = AsyncMock(return_value={"NIFTY": 22500.0})

        with patch("redis.asyncio.from_url", return_value=mock_redis), \
             patch("app.core.config.get_settings", return_value=mock_settings), \
             patch("app.brokers.kite_adapter.KiteAdapter"), \
             patch("app.brokers.delta_adapter.DeltaAdapter"), \
             patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan):

            result = await _async_refresh_price_cache(["NIFTY"])

        # Dhan should have been called
        mock_dhan.get_ltp.assert_called_once_with(["NIFTY"])
        assert result["updated"] >= 1


# ── Step 3: Pre-flight source check ──────────────────────────────────────────


class TestPreflightSourceCheck:
    """Verify pre-flight check detects missing sources before strategy runs."""

    @pytest.mark.asyncio
    async def test_preflight_ok_with_nse_live(self):
        """Pre-flight passes when NSE Live is healthy (always available)."""
        from app.workers.strategy_worker import _preflight_source_check

        mock_redis_sync = MagicMock()
        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"
        mock_settings.dhan_client_id = ""
        mock_settings.dhan_access_token = ""
        mock_settings.kite_api_key = ""
        mock_settings.delta_api_key = ""

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_strat = MagicMock()
        mock_strat.is_active = True
        mock_strat.is_deleted = False
        mock_strat.config = {"instrument": "NIFTY"}
        mock_strat.portfolio_id = None

        mock_session = AsyncMock()
        mock_session.get = AsyncMock(return_value=mock_strat)

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("app.core.database._get_session_maker") as mock_sm, \
             patch("app.data.source_manager.get_source_manager") as mock_gsm:
            mock_sm.return_value.return_value = session_ctx

            # NSE Live is always available and healthy
            mock_manager = MagicMock()
            mock_manager.diagnose_sources.return_value = {
                "instrument": "NIFTY",
                "any_available": True,
                "sources": {
                    "nse_live": {"configured": True, "healthy": True, "last_error": "", "reason": None},
                },
            }
            mock_gsm.return_value = mock_manager

            result = await _preflight_source_check(mock_redis_sync, strategy_id, user_id, mock_settings)

        assert result == "ok"

    @pytest.mark.asyncio
    async def test_preflight_fails_when_no_sources(self):
        """Pre-flight fails when all sources are unavailable."""
        from app.workers.strategy_worker import _preflight_source_check

        mock_redis_sync = MagicMock()
        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"
        mock_settings.dhan_client_id = ""
        mock_settings.dhan_access_token = ""
        mock_settings.kite_api_key = ""
        mock_settings.delta_api_key = ""

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_strat = MagicMock()
        mock_strat.is_active = True
        mock_strat.is_deleted = False
        mock_strat.config = {"instrument": "NIFTY"}
        mock_strat.portfolio_id = None

        mock_session = AsyncMock()
        mock_session.get = AsyncMock(return_value=mock_strat)

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        mock_async_redis = AsyncMock()

        with patch("app.core.database._get_session_maker") as mock_sm, \
             patch("app.data.source_manager.get_source_manager") as mock_gsm, \
             patch("redis.asyncio.from_url", return_value=mock_async_redis), \
             patch("app.workers.strategy_worker._mark_strategy_failed", new_callable=AsyncMock) as mock_mark:
            mock_sm.return_value.return_value = session_ctx

            mock_manager = MagicMock()
            mock_manager.diagnose_sources.return_value = {
                "instrument": "NIFTY",
                "any_available": False,
                "sources": {
                    "nse_live": {"configured": True, "healthy": False, "last_error": "rate limited", "reason": None},
                    "dhan": {"configured": False, "healthy": False, "last_error": "", "reason": "DHAN_CLIENT_ID not set"},
                    "kite": {"configured": False, "healthy": False, "last_error": "", "reason": "KITE_API_KEY not set"},
                },
            }
            mock_gsm.return_value = mock_manager

            result = await _preflight_source_check(mock_redis_sync, strategy_id, user_id, mock_settings)

        assert result == "no_source"
        mock_mark.assert_called_once()

    @pytest.mark.asyncio
    async def test_preflight_ok_for_inactive_strategy(self):
        """Pre-flight returns 'ok' for inactive strategies (let tick handle it)."""
        from app.workers.strategy_worker import _preflight_source_check

        mock_redis_sync = MagicMock()
        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"

        strategy_id = str(uuid.uuid4())

        mock_strat = MagicMock()
        mock_strat.is_active = False
        mock_strat.is_deleted = False

        mock_session = AsyncMock()
        mock_session.get = AsyncMock(return_value=mock_strat)

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("app.core.database._get_session_maker") as mock_sm:
            mock_sm.return_value.return_value = session_ctx
            result = await _preflight_source_check(mock_redis_sync, strategy_id, "user1", mock_settings)

        assert result == "ok"


# ── Step 4: Enhanced error messages ──────────────────────────────────────────


class TestEnhancedErrorMessages:
    """Verify error messages include source diagnostics."""

    @pytest.mark.asyncio
    async def test_tick_no_price_includes_source_diagnostics(self):
        """When price is missing, alert should contain per-source status."""
        from app.workers.strategy_worker import _execute_strategy_tick

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_redis_sync = MagicMock()
        mock_redis_sync.get.side_effect = lambda key: (
            json.dumps({
                "config": {"instrument": "NIFTY"},
                "wallet_type": "paper",
                "sizing": "half_kelly",
                "automation_mode": "semi_auto",
            })
            if "strategy_cfg" in key
            else None
        )

        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"

        mock_async_redis = AsyncMock()
        published_alerts = []

        async def capture_publish(channel, data):
            published_alerts.append(json.loads(data))

        mock_async_redis.publish = capture_publish

        with patch("redis.asyncio.from_url", return_value=mock_async_redis), \
             patch("app.core.risk_manager.CircuitBreaker") as MockCB, \
             patch("app.data.source_manager.get_source_manager") as mock_gsm:
            cb = AsyncMock()
            cb.is_halted.return_value = (False, None)
            MockCB.return_value = cb

            mock_manager = MagicMock()
            mock_manager.diagnose_sources.return_value = {
                "instrument": "NIFTY",
                "any_available": False,
                "sources": {
                    "nse_live": {"configured": True, "healthy": False, "last_error": "rate limited", "reason": None},
                    "dhan": {"configured": False, "healthy": False, "last_error": "", "reason": "DHAN_CLIENT_ID not set"},
                    "kite": {"configured": False, "healthy": False, "last_error": "", "reason": "KITE_API_KEY not set"},
                },
            }
            mock_gsm.return_value = mock_manager

            result = await _execute_strategy_tick(
                redis_sync=mock_redis_sync,
                strategy_id=strategy_id,
                user_id=user_id,
                settings=mock_settings,
            )

        assert result == "skipped"
        # Verify alert was published with source diagnostics
        assert len(published_alerts) == 1
        alert = published_alerts[0]
        assert alert["event"] == "data_source_unhealthy"
        assert "nse_live" in alert["message"]
        assert "dhan" in alert["message"]
        assert "kite" in alert["message"]

    @pytest.mark.asyncio
    async def test_tick_no_price_alert_rate_limited(self):
        """Price-missing alerts should be rate-limited (skip if already sent)."""
        from app.workers.strategy_worker import _execute_strategy_tick

        strategy_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        mock_redis_sync = MagicMock()

        def mock_get(key):
            if "strategy_cfg" in key:
                return json.dumps({
                    "config": {"instrument": "NIFTY"},
                    "wallet_type": "paper",
                    "sizing": "half_kelly",
                    "automation_mode": "semi_auto",
                })
            if "price_alert_sent" in key:
                return "1"  # Already sent — should be rate-limited
            return None

        mock_redis_sync.get.side_effect = mock_get

        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"

        mock_async_redis = AsyncMock()
        mock_async_redis.publish = AsyncMock()

        with patch("redis.asyncio.from_url", return_value=mock_async_redis), \
             patch("app.core.risk_manager.CircuitBreaker") as MockCB, \
             patch("app.data.source_manager.get_source_manager") as mock_gsm:
            cb = AsyncMock()
            cb.is_halted.return_value = (False, None)
            MockCB.return_value = cb

            mock_manager = MagicMock()
            mock_manager.diagnose_sources.return_value = {
                "instrument": "NIFTY",
                "any_available": True,
                "sources": {"nse_live": {"configured": True, "healthy": True, "last_error": "", "reason": None}},
            }
            mock_gsm.return_value = mock_manager

            result = await _execute_strategy_tick(
                redis_sync=mock_redis_sync,
                strategy_id=strategy_id,
                user_id=user_id,
                settings=mock_settings,
            )

        assert result == "skipped"
        # publish should NOT have been called (rate limited)
        mock_async_redis.publish.assert_not_called()


# ── diagnose_sources helper ──────────────────────────────────────────────────


class TestDiagnoseSources:
    """Verify DataSourceManager.diagnose_sources() helper."""

    def test_diagnose_nse_instrument_no_creds(self):
        """Without any broker creds, NSE Live should still show as available."""
        manager = DataSourceManager()
        diag = manager.diagnose_sources("NIFTY")

        assert diag["instrument"] == "NIFTY"
        assert "nse_live" in diag["sources"]
        assert diag["sources"]["nse_live"]["configured"] is True
        assert diag["any_available"] is True

    def test_diagnose_crypto_without_delta(self):
        """Crypto instrument without Delta creds → no source available."""
        manager = DataSourceManager()
        diag = manager.diagnose_sources("BTCUSDT")

        assert "delta" in diag["sources"]
        assert diag["sources"]["delta"]["configured"] is False
        assert diag["any_available"] is False
        assert "DELTA_API_KEY" in diag["sources"]["delta"]["reason"]

    def test_diagnose_nse_with_dhan_configured(self):
        """With Dhan configured, both Dhan and NSE Live should show."""
        settings = MagicMock()
        settings.dhan_client_id = "test_client"
        settings.dhan_access_token = "test_token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)
        diag = manager.diagnose_sources("NIFTY")

        assert diag["sources"]["dhan"]["configured"] is True
        assert diag["sources"]["nse_live"]["configured"] is True
        assert diag["any_available"] is True

    def test_diagnose_includes_unhealthy_source(self):
        """Unhealthy sources should show their last error."""
        manager = DataSourceManager()
        # Make NSE Live unhealthy
        for _ in range(3):
            manager._health["nse_live"].record_failure("connection timeout")

        diag = manager.diagnose_sources("NIFTY")
        assert diag["sources"]["nse_live"]["healthy"] is False
        assert diag["sources"]["nse_live"]["last_error"] == "connection timeout"
        assert diag["any_available"] is False  # only source and it's unhealthy

    def test_is_crypto_detection(self):
        """Verify _is_crypto correctly classifies instruments."""
        assert _is_crypto("BTCUSDT") is True
        assert _is_crypto("ETHUSDT") is True
        assert _is_crypto("SOL-PERP") is True
        assert _is_crypto("NIFTY") is False
        assert _is_crypto("RELIANCE") is False
        assert _is_crypto("BANKNIFTY") is False
