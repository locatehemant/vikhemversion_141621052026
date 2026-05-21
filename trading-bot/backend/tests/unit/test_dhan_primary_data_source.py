"""
Production-grade tests for Dhan-primary data source architecture.

Validates the core principle: Dhan is the primary data source for all NSE
market data. jugaad-data (NSE Live) is used ONLY as a fallback or for
capabilities that Dhan doesn't support (India VIX, market breadth).

Test matrix:
  1. Source Manager: Dhan → NSE Live failover chain
  2. Options chain endpoint: Redis → Dhan → NSE Live → 404
  3. Expiry endpoint: Dhan → NSE Live
  4. Market ticker: Dhan → NSE Live fallback
  5. Multi-leg chain: Dhan → NSE Live → synthetic
  6. Historical router: Dhan → jugaad-data
  7. Data worker: Dhan → NSE Live for ingestion + price cache
  8. India VIX / market breadth: NSE Live only (Dhan gap)
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.data.source_manager import DataSourceManager


# ── 1. Source Manager Priority Chain ─────────────────────────────────────────


class TestSourceManagerDhanPrimary:
    """DataSourceManager must route Dhan → NSE Live for NSE instruments."""

    def _make_manager(self, dhan=True):
        settings = MagicMock()
        settings.dhan_client_id = "client" if dhan else ""
        settings.dhan_access_token = "token" if dhan else ""
        settings.kite_api_key = ""
        settings.delta_api_key = ""
        return DataSourceManager(settings)

    def test_realtime_dhan_first_when_configured(self):
        """get_realtime_price should try Dhan before NSE Live."""
        manager = self._make_manager(dhan=True)

        mock_dhan = AsyncMock()
        mock_dhan.get_ltp = AsyncMock(return_value={"NIFTY": 23500.0})

        nse_called = []

        def nse_spy(inst):
            nse_called.append(inst)
            return {"close": 23400.0}

        with patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan), \
             patch("app.data.nse_data.get_realtime_price", side_effect=nse_spy):
            result = manager.get_realtime_price("NIFTY")

        assert result is not None
        assert result["close"] == 23500.0
        assert result["source"] == "dhan"
        # NSE Live should NOT be called since Dhan succeeded
        assert nse_called == []

    def test_realtime_nse_fallback_on_dhan_failure(self):
        """NSE Live used when Dhan fails."""
        manager = self._make_manager(dhan=True)

        with patch("app.data.dhan_market_data.DhanMarketData", side_effect=Exception("down")), \
             patch("app.data.nse_data.get_realtime_price", return_value={"close": 23400.0}):
            result = manager.get_realtime_price("NIFTY")

        assert result is not None
        assert result["close"] == 23400.0

    def test_realtime_nse_only_when_dhan_unconfigured(self):
        """Without Dhan creds, only NSE Live is used."""
        manager = self._make_manager(dhan=False)

        with patch("app.data.nse_data.get_realtime_price", return_value={"close": 23300.0}):
            result = manager.get_realtime_price("NIFTY")

        assert result is not None
        assert result["close"] == 23300.0

    def test_option_chain_dhan_first(self):
        """get_option_chain should try Dhan before NSE Live."""
        manager = self._make_manager(dhan=True)

        mock_dhan = AsyncMock()
        mock_dhan.get_expiry_list = AsyncMock(return_value=["29-May-2026"])
        mock_dhan.get_option_chain = AsyncMock(return_value={
            "chain": [{"strike_price": 23000, "option_type": "CE"}],
            "spot": 23100,
        })

        nse_called = []

        def nse_spy(underlying, **kwargs):
            nse_called.append(underlying)
            return {"chain": [], "spot": 0}

        with patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan), \
             patch("app.data.nse_data.get_option_chain", side_effect=nse_spy):
            result = manager.get_option_chain("NIFTY")

        assert result is not None
        assert len(result.get("chain", [])) == 1
        assert nse_called == []

    def test_historical_dhan_first(self):
        """get_historical_data should try Dhan before NSE Live."""
        manager = self._make_manager(dhan=True)

        mock_dhan = AsyncMock()
        mock_dhan.get_historical_daily = AsyncMock(return_value=[
            {"date": "2026-05-20", "open": 100, "close": 105}
        ])

        with patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan), \
             patch("app.data.nse_data.get_historical_data") as nse_hist:
            from datetime import date
            result = manager.get_historical_data("RELIANCE", date(2026, 5, 1), date(2026, 5, 20))

        assert len(result) == 1
        nse_hist.assert_not_called()

    def test_india_vix_nse_only(self):
        """India VIX should come from NSE Live only (Dhan gap)."""
        manager = self._make_manager(dhan=True)

        with patch("app.data.nse_data.get_india_vix", return_value=14.5):
            result = manager.get_india_vix()

        assert result == 14.5

    def test_market_breadth_nse_only(self):
        """Market breadth should come from NSE Live only (Dhan gap)."""
        manager = self._make_manager(dhan=True)

        breadth = {"advances": 1200, "declines": 800}
        with patch("app.data.nse_data.get_market_breadth", return_value=breadth):
            result = manager.get_market_breadth()

        assert result == breadth


# ── 2. Health tracking ───────────────────────────────────────────────────────


class TestHealthTracking:
    """Health monitoring correctly tracks Dhan as primary."""

    def test_active_sources_dhan_first(self):
        """get_active_sources lists Dhan before nse_live."""
        settings = MagicMock()
        settings.dhan_client_id = "client"
        settings.dhan_access_token = "token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)
        sources = manager.get_active_sources()
        assert sources[0] == "dhan"
        assert "nse_live" in sources

    def test_dhan_failure_does_not_block_nse(self):
        """Dhan being unhealthy should not block NSE Live fallback."""
        settings = MagicMock()
        settings.dhan_client_id = "client"
        settings.dhan_access_token = "token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)
        # Make Dhan unhealthy
        for _ in range(5):
            manager._health["dhan"].record_failure("timeout")

        assert not manager._health["dhan"].is_healthy
        assert manager._health["nse_live"].is_healthy

        with patch("app.data.nse_data.get_realtime_price", return_value={"close": 23000.0}):
            result = manager.get_realtime_price("NIFTY")

        assert result is not None
        assert result["close"] == 23000.0

    def test_diagnose_shows_dhan_primary(self):
        """diagnose_sources should show Dhan as configured when available."""
        settings = MagicMock()
        settings.dhan_client_id = "client"
        settings.dhan_access_token = "token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)
        diag = manager.diagnose_sources("NIFTY")

        assert diag["sources"]["dhan"]["configured"] is True
        assert diag["sources"]["nse_live"]["configured"] is True
        assert "Fallback" in diag["sources"]["nse_live"]["reason"]


# ── 3. Historical Router ────────────────────────────────────────────────────


class TestHistoricalRouterDhanPrimary:
    """Historical router must try Dhan before jugaad-data."""

    def test_dhan_tried_first(self):
        """fetch_historical_ohlcv tries Dhan before jugaad-data."""
        import pandas as pd
        from app.data.historical_router import fetch_historical_ohlcv

        dhan_df = pd.DataFrame({
            "open": [100], "high": [105], "low": [98], "close": [103], "volume": [1000]
        })

        with patch("app.data.historical_router._try_dhan", return_value=dhan_df) as mock_dhan, \
             patch("app.data.historical_router._try_jugaad_data") as mock_jugaad:
            result = fetch_historical_ohlcv("RELIANCE")

        mock_dhan.assert_called_once()
        mock_jugaad.assert_not_called()
        assert len(result) == 1

    def test_jugaad_fallback_on_dhan_failure(self):
        """jugaad-data used when Dhan returns empty."""
        import pandas as pd
        from app.data.historical_router import fetch_historical_ohlcv

        jugaad_df = pd.DataFrame({
            "open": [200], "high": [210], "low": [195], "close": [205], "volume": [2000]
        })

        with patch("app.data.historical_router._try_dhan", return_value=None), \
             patch("app.data.historical_router._try_jugaad_data", return_value=jugaad_df):
            result = fetch_historical_ohlcv("RELIANCE")

        assert len(result) == 1

    def test_raises_when_both_fail(self):
        """ValueError raised when both Dhan and jugaad-data fail."""
        from app.data.historical_router import fetch_historical_ohlcv

        with patch("app.data.historical_router._try_dhan", return_value=None), \
             patch("app.data.historical_router._try_jugaad_data", return_value=None):
            with pytest.raises(ValueError, match="No historical data"):
                fetch_historical_ohlcv("RELIANCE")


# ── 4. Data Worker Ingestion ─────────────────────────────────────────────────


class TestDataWorkerDhanPrimary:
    """Data worker must use Dhan as primary for ingestion tasks."""

    @pytest.mark.asyncio
    async def test_options_chain_ingestion_dhan_first(self):
        """_async_ingest_options_chain should try Dhan before NSE."""
        from app.workers.data_worker import _async_ingest_options_chain

        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock()
        mock_redis.aclose = AsyncMock()

        mock_settings = MagicMock()
        mock_settings.redis_url = "redis://localhost"
        mock_settings.database_url = "sqlite+aiosqlite://"
        mock_settings.dhan_client_id = "client"
        mock_settings.dhan_access_token = "token"

        mock_dhan = AsyncMock()
        mock_dhan.get_expiry_list = AsyncMock(return_value=["29-May-2026"])
        mock_dhan.get_option_chain = AsyncMock(return_value={
            "chain": [{
                "strike_price": 23000, "option_type": "CE",
                "underlying_price": 23100, "iv": 18.5,
                "delta": 0.65, "gamma": 0.001,
                "theta": -2.5, "vega": 5.0,
                "premium": 450, "oi": 250000,
                "days_to_expiry": 7,
            }],
            "spot": 23100,
        })

        mock_engine = AsyncMock()
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.commit = AsyncMock()

        with patch("redis.asyncio.from_url", return_value=mock_redis), \
             patch("app.core.config.get_settings", return_value=mock_settings), \
             patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan), \
             patch("sqlalchemy.ext.asyncio.create_async_engine", return_value=mock_engine), \
             patch("sqlalchemy.ext.asyncio.AsyncSession") as MockSession:
            MockSession.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            MockSession.return_value.__aexit__ = AsyncMock(return_value=False)

            result = await _async_ingest_options_chain("NIFTY")

        assert result["strikes"] == 1
        mock_dhan.get_option_chain.assert_called_once()

    @pytest.mark.asyncio
    async def test_price_cache_dhan_first(self):
        """_async_refresh_price_cache should try Dhan before NSE Live."""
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
        mock_settings.dhan_client_id = "client"
        mock_settings.dhan_access_token = "token"

        mock_dhan = AsyncMock()
        mock_dhan.get_ltp = AsyncMock(return_value={"NIFTY": 23500.0})

        with patch("redis.asyncio.from_url", return_value=mock_redis), \
             patch("app.core.config.get_settings", return_value=mock_settings), \
             patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan), \
             patch("app.brokers.delta_adapter.DeltaAdapter"), \
             patch("app.data.nse_data.get_realtime_price") as nse_mock:

            result = await _async_refresh_price_cache(["NIFTY"])

        assert result["updated"] >= 1
        # NSE should NOT be called since Dhan succeeded
        nse_mock.assert_not_called()


# ── 5. Edge Cases ────────────────────────────────────────────────────────────


class TestEdgeCases:
    """Edge cases for Dhan-primary architecture."""

    def test_crypto_bypasses_dhan(self):
        """Crypto instruments should go to Delta, not Dhan."""
        settings = MagicMock()
        settings.dhan_client_id = "client"
        settings.dhan_access_token = "token"
        settings.kite_api_key = ""
        settings.delta_api_key = "delta_key"

        manager = DataSourceManager(settings)

        with patch("app.brokers.delta_adapter.DeltaAdapter") as MockDelta:
            mock_delta = MagicMock()
            mock_delta.get_ticker = AsyncMock(return_value={"close": 67000.0})
            MockDelta.return_value = mock_delta

            result = manager.get_realtime_price("BTCUSDT")

        assert result is not None
        assert result["close"] == 67000.0

    def test_dhan_zero_price_falls_through(self):
        """Dhan returning 0 price should trigger NSE fallback."""
        settings = MagicMock()
        settings.dhan_client_id = "client"
        settings.dhan_access_token = "token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)

        mock_dhan = AsyncMock()
        mock_dhan.get_ltp = AsyncMock(return_value={"NIFTY": 0})

        with patch("app.data.dhan_market_data.DhanMarketData", return_value=mock_dhan), \
             patch("app.data.nse_data.get_realtime_price", return_value={"close": 23400.0}):
            result = manager.get_realtime_price("NIFTY")

        assert result is not None
        assert result["close"] == 23400.0

    def test_all_sources_fail_returns_none(self):
        """When all sources fail, None is returned."""
        settings = MagicMock()
        settings.dhan_client_id = "client"
        settings.dhan_access_token = "token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)

        with patch("app.data.dhan_market_data.DhanMarketData", side_effect=Exception("down")), \
             patch("app.data.nse_data.get_realtime_price", side_effect=Exception("also down")):
            result = manager.get_realtime_price("NIFTY")

        assert result is None


# ── 6. Jugaad-data Only Where Gaps Exist ─────────────────────────────────────


class TestJugaadDataOnlyForGaps:
    """jugaad-data should ONLY be used where Dhan has capability gaps."""

    def test_india_vix_only_from_nse(self):
        """India VIX has no Dhan equivalent — must come from NSE."""
        settings = MagicMock()
        settings.dhan_client_id = "client"
        settings.dhan_access_token = "token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)

        with patch("app.data.nse_data.get_india_vix", return_value=15.2):
            vix = manager.get_india_vix()

        assert vix == 15.2

    def test_market_breadth_only_from_nse(self):
        """Market breadth has no Dhan equivalent — must come from NSE."""
        settings = MagicMock()
        settings.dhan_client_id = "client"
        settings.dhan_access_token = "token"
        settings.kite_api_key = ""
        settings.delta_api_key = ""

        manager = DataSourceManager(settings)

        breadth = {"advances": 1500, "declines": 500, "unchanged": 50}
        with patch("app.data.nse_data.get_market_breadth", return_value=breadth):
            result = manager.get_market_breadth()

        assert result["advances"] == 1500
        assert result["declines"] == 500
