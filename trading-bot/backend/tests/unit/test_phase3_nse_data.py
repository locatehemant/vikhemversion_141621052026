"""
Phase 3 tests — nse_data.py adapter (jugaad-data based).

Covers:
  - get_realtime_price: index, stock, cache, error paths
  - get_historical_data: stock, index, period parsing, empty result
  - get_option_chain: chain parsing, cache
  - get_india_vix, get_market_breadth
  - get_derivatives_history
  - _rate_limit, _cache_get, _cache_set
  - Symbol mapping helpers
"""
from __future__ import annotations

import time
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pytest


# ── Cache helpers ─────────────────────────────────────────────────────────────

class TestCaching:
    def setup_method(self):
        import app.data.nse_data as mod
        mod._cache.clear()

    def test_cache_set_get(self):
        from app.data.nse_data import _cache_set, _cache_get
        _cache_set("k1", {"val": 42}, ttl=60)
        assert _cache_get("k1") == {"val": 42}

    def test_cache_miss(self):
        from app.data.nse_data import _cache_get
        assert _cache_get("nonexistent") is None

    def test_cache_expired(self):
        from app.data.nse_data import _cache_set, _cache_get, _cache
        _cache_set("expiring", "data", ttl=0)
        # Force expiry
        _cache["expiring"] = (time.time() - 1, "data")
        assert _cache_get("expiring") is None

    def test_resolve_index(self):
        from app.data.nse_data import _resolve_index
        assert _resolve_index("NIFTY") == "NIFTY 50"
        assert _resolve_index("BANKNIFTY") == "NIFTY BANK"
        assert _resolve_index("TCS") is None
        assert _resolve_index("nifty") == "NIFTY 50"  # case-insensitive


# ── Rate limiting ─────────────────────────────────────────────────────────────

class TestRateLimiting:
    def test_rate_limit_enforces_interval(self):
        import app.data.nse_data as mod
        mod._last_request_time = time.monotonic()  # just requested
        start = time.monotonic()
        mod._rate_limit()
        elapsed = time.monotonic() - start
        assert elapsed >= 0.5  # Should have waited ~1s


# ── get_realtime_price ────────────────────────────────────────────────────────

class TestGetRealtimePrice:
    def setup_method(self):
        import app.data.nse_data as mod
        mod._cache.clear()
        mod._last_request_time = 0.0
        mod._nse_live_instance = None
        mod._nse_live_created = 0.0

    @patch("app.data.nse_data.NSELive", None)
    def test_returns_none_without_jugaad(self):
        from app.data.nse_data import get_realtime_price
        assert get_realtime_price("NIFTY") is None

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_stock_quote(self, MockNSE, mock_rl):
        from app.data.nse_data import get_realtime_price

        mock_nse = MagicMock()
        MockNSE.return_value = mock_nse
        mock_nse.stock_quote.return_value = {
            "priceInfo": {
                "open": 2000,
                "lastPrice": 2050,
                "previousClose": 1990,
                "intraDayHighLow": {"max": 2060, "min": 1980},
            },
            "securityWiseDP": {"quantityTraded": 500000},
        }

        result = get_realtime_price("TCS")
        assert result is not None
        assert result["instrument"] == "TCS"
        assert result["close"] == 2050.0
        assert result["source"] == "nse_live"

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_index_quote(self, MockNSE, mock_rl):
        from app.data.nse_data import get_realtime_price

        mock_nse = MagicMock()
        MockNSE.return_value = mock_nse
        mock_nse.live_index.return_value = {
            "data": [
                {"symbol": "NIFTY 50", "identifier": "NIFTY 50", "open": 22000, "dayHigh": 22100, "dayLow": 21900, "lastPrice": 22050, "previousClose": 21980, "totalTradedVolume": 500000}
            ]
        }

        result = get_realtime_price("NIFTY")
        assert result is not None
        assert result["close"] == 22050.0

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_cache_hit(self, MockNSE, mock_rl):
        from app.data.nse_data import get_realtime_price, _cache_set

        _cache_set("nse:rt:TCS", {"instrument": "TCS", "close": 99})
        result = get_realtime_price("TCS")
        assert result["close"] == 99
        assert result.get("from_cache") is True
        MockNSE.return_value.stock_quote.assert_not_called()

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_exception_returns_none(self, MockNSE, mock_rl):
        from app.data.nse_data import get_realtime_price

        MockNSE.return_value.stock_quote.side_effect = RuntimeError("blocked")
        result = get_realtime_price("TCS")
        assert result is None


# ── get_historical_data ───────────────────────────────────────────────────────

class TestGetHistoricalData:
    def setup_method(self):
        import app.data.nse_data as mod
        mod._cache.clear()
        mod._last_request_time = 0.0
        mod._nse_live_instance = None
        mod._nse_live_created = 0.0

    @patch("app.data.nse_data.stock_df", None)
    @patch("app.data.nse_data.index_df", None)
    def test_returns_empty_without_jugaad(self):
        from app.data.nse_data import get_historical_data
        assert get_historical_data("TCS") == []

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.stock_df")
    def test_stock_historical(self, mock_stock_df, mock_rl):
        import pandas as pd
        from app.data.nse_data import get_historical_data

        mock_stock_df.return_value = pd.DataFrame({
            "Date": pd.date_range("2024-01-01", periods=5),
            "Open": [100, 101, 102, 103, 104],
            "High": [101, 102, 103, 104, 105],
            "Low": [99, 100, 101, 102, 103],
            "Close": [100.5, 101.5, 102.5, 103.5, 104.5],
            "Volume": [1000, 1100, 1200, 1300, 1400],
        })

        result = get_historical_data("TCS", period="1mo")
        assert len(result) == 5
        assert result[0]["close"] == 100.5
        assert result[0]["source"] == "nse_live"

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.index_df")
    def test_index_historical(self, mock_index_df, mock_rl):
        import pandas as pd
        from app.data.nse_data import get_historical_data

        mock_index_df.return_value = pd.DataFrame({
            "Date": pd.date_range("2024-01-01", periods=3),
            "Open": [22000, 22100, 22200],
            "High": [22100, 22200, 22300],
            "Low": [21900, 22000, 22100],
            "Close": [22050, 22150, 22250],
            "Volume": [0, 0, 0],
        })

        result = get_historical_data("NIFTY", period="1mo")
        assert len(result) == 3

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.stock_df")
    def test_empty_df_returns_empty(self, mock_stock_df, mock_rl):
        import pandas as pd
        from app.data.nse_data import get_historical_data

        mock_stock_df.return_value = pd.DataFrame()
        result = get_historical_data("TCS")
        assert result == []

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.stock_df")
    def test_exception_returns_empty(self, mock_stock_df, mock_rl):
        from app.data.nse_data import get_historical_data

        mock_stock_df.side_effect = RuntimeError("NSE down")
        result = get_historical_data("TCS")
        assert result == []

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.stock_df")
    def test_period_6mo_date_range(self, mock_stock_df, mock_rl):
        import pandas as pd
        from app.data.nse_data import get_historical_data

        mock_stock_df.return_value = pd.DataFrame()
        get_historical_data("TCS", period="6mo")
        # Verify from_date is roughly 180 days back
        call_kwargs = mock_stock_df.call_args
        from_date = call_kwargs.kwargs.get("from_date") or call_kwargs[1].get("from_date")
        assert (date.today() - from_date).days >= 170


# ── get_option_chain ──────────────────────────────────────────────────────────

class TestGetOptionChain:
    def setup_method(self):
        import app.data.nse_data as mod
        mod._cache.clear()
        mod._last_request_time = 0.0
        mod._nse_live_instance = None
        mod._nse_live_created = 0.0

    @patch("app.data.nse_data.NSELive", None)
    def test_returns_none_without_jugaad(self):
        from app.data.nse_data import get_option_chain
        assert get_option_chain("NIFTY") is None

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_parses_chain(self, MockNSE, mock_rl):
        from app.data.nse_data import get_option_chain

        mock_nse = MagicMock()
        MockNSE.return_value = mock_nse
        mock_nse.index_option_chain.return_value = {
            "records": {
                "underlyingValue": 22000,
                "data": [
                    {
                        "strikePrice": 22000,
                        "CE": {"lastPrice": 200, "openInterest": 50000, "totalTradedVolume": 10000, "impliedVolatility": 15, "changeinOpenInterest": 1000, "bidprice": 199, "askPrice": 201},
                        "PE": {"lastPrice": 180, "openInterest": 45000, "totalTradedVolume": 9000, "impliedVolatility": 14, "changeinOpenInterest": -500, "bidprice": 179, "askPrice": 181},
                    }
                ],
            }
        }

        result = get_option_chain("NIFTY")
        assert result is not None
        assert result["spot"] == 22000
        assert len(result["chain"]) == 2
        assert result["chain"][0]["option_type"] == "CE"
        assert result["chain"][1]["option_type"] == "PE"

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_exception_returns_none(self, MockNSE, mock_rl):
        from app.data.nse_data import get_option_chain

        MockNSE.return_value.index_option_chain.side_effect = RuntimeError("blocked")
        assert get_option_chain("NIFTY") is None


# ── get_india_vix ─────────────────────────────────────────────────────────────

class TestGetIndiaVix:
    def setup_method(self):
        import app.data.nse_data as mod
        mod._cache.clear()
        mod._last_request_time = 0.0
        mod._nse_live_instance = None
        mod._nse_live_created = 0.0

    @patch("app.data.nse_data.NSELive", None)
    def test_returns_none_without_jugaad(self):
        from app.data.nse_data import get_india_vix
        assert get_india_vix() is None

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_returns_vix(self, MockNSE, mock_rl):
        from app.data.nse_data import get_india_vix

        MockNSE.return_value.live_index.return_value = {
            "data": [{"index": "INDIA VIX", "last": 14.5}]
        }
        assert get_india_vix() == 14.5


# ── get_market_breadth ────────────────────────────────────────────────────────

class TestGetMarketBreadth:
    def setup_method(self):
        import app.data.nse_data as mod
        mod._cache.clear()
        mod._last_request_time = 0.0
        mod._nse_live_instance = None
        mod._nse_live_created = 0.0

    @patch("app.data.nse_data.NSELive", None)
    def test_returns_none_without_jugaad(self):
        from app.data.nse_data import get_market_breadth
        assert get_market_breadth() is None

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_returns_breadth(self, MockNSE, mock_rl):
        from app.data.nse_data import get_market_breadth

        MockNSE.return_value.live_index.return_value = {
            "advance": {"advances": 35, "declines": 12, "unchanged": 3}
        }
        result = get_market_breadth()
        assert result is not None
        assert result["advances"] == 35


# ── get_fno_data ──────────────────────────────────────────────────────────────

class TestGetFnoData:
    def setup_method(self):
        import app.data.nse_data as mod
        mod._last_request_time = 0.0
        mod._nse_live_instance = None
        mod._nse_live_created = 0.0

    @patch("app.data.nse_data.NSELive", None)
    def test_returns_none_without_jugaad(self):
        from app.data.nse_data import get_fno_data
        assert get_fno_data("NIFTY") is None

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.NSELive")
    def test_returns_data(self, MockNSE, mock_rl):
        from app.data.nse_data import get_fno_data

        MockNSE.return_value.stock_quote_fno.return_value = {"status": "ok"}
        result = get_fno_data("NIFTY")
        assert result == {"status": "ok"}


# ── get_derivatives_history ───────────────────────────────────────────────────

class TestGetDerivativesHistory:
    def setup_method(self):
        import app.data.nse_data as mod
        mod._last_request_time = 0.0
        mod._nse_live_instance = None
        mod._nse_live_created = 0.0

    @patch("app.data.nse_data.derivatives_df", None)
    def test_returns_empty_without_derivatives_module(self):
        from app.data.nse_data import get_derivatives_history
        result = get_derivatives_history(
            "NIFTY", date(2024, 1, 1), date(2024, 1, 31), date(2024, 1, 25)
        )
        assert result == []

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.derivatives_df")
    def test_returns_records(self, mock_deriv, mock_rl):
        import pandas as pd
        from app.data.nse_data import get_derivatives_history

        mock_deriv.return_value = pd.DataFrame({
            "Date": ["2024-01-01"],
            "Close": [100],
            "OI": [50000],
        })

        result = get_derivatives_history(
            "NIFTY", date(2024, 1, 1), date(2024, 1, 31), date(2024, 1, 25)
        )
        assert len(result) == 1

    @patch("app.data.nse_data._rate_limit")
    @patch("app.data.nse_data.derivatives_df")
    def test_exception_returns_empty(self, mock_deriv, mock_rl):
        from app.data.nse_data import get_derivatives_history

        mock_deriv.side_effect = RuntimeError("NSE down")
        result = get_derivatives_history(
            "NIFTY", date(2024, 1, 1), date(2024, 1, 31), date(2024, 1, 25)
        )
        assert result == []
