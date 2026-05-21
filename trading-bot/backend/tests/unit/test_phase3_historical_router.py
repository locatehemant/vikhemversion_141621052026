"""
Phase 3 tests — historical_router.py data source routing for backtesting.

Covers:
  - Fallback chain: jugaad-data → Dhan → error
  - Column normalization
  - Error aggregation when all sources fail
  - Source selection logic
"""
from __future__ import annotations

import pandas as pd
import numpy as np
import pytest
from unittest.mock import patch, MagicMock


def _make_df(col_case: str = "lower") -> pd.DataFrame:
    """Create a sample OHLCV DataFrame."""
    n = 50
    close = 100 + np.arange(n, dtype=float)
    if col_case == "upper":
        return pd.DataFrame({
            "Open": close * 0.99, "High": close * 1.01,
            "Low": close * 0.98, "Close": close, "Volume": np.full(n, 1000.0),
        })
    elif col_case == "mixed":
        return pd.DataFrame({
            "OPEN": close * 0.99, "HIGH": close * 1.01,
            "LOW": close * 0.98, "CLOSE": close, "VOLUME": np.full(n, 1000.0),
        })
    return pd.DataFrame({
        "open": close * 0.99, "high": close * 1.01,
        "low": close * 0.98, "close": close, "volume": np.full(n, 1000.0),
    })


# ── _normalize_columns Tests ─────────────────────────────────────────────────

class TestNormalizeColumns:
    def test_lowercase_passthrough(self):
        from app.data.historical_router import _normalize_columns
        df = _make_df("lower")
        result = _normalize_columns(df)
        assert list(result.columns) == ["open", "high", "low", "close", "volume"]

    def test_uppercase_normalized(self):
        from app.data.historical_router import _normalize_columns
        df = _make_df("upper")
        result = _normalize_columns(df)
        assert list(result.columns) == ["open", "high", "low", "close", "volume"]

    def test_all_caps_normalized(self):
        from app.data.historical_router import _normalize_columns
        df = _make_df("mixed")
        result = _normalize_columns(df)
        assert list(result.columns) == ["open", "high", "low", "close", "volume"]

    def test_missing_columns_raises(self):
        from app.data.historical_router import _normalize_columns
        df = pd.DataFrame({"open": [1], "high": [2]})
        with pytest.raises(ValueError, match="missing columns"):
            _normalize_columns(df)


# ── fetch_historical_ohlcv Tests ──────────────────────────────────────────────

class TestFetchHistoricalOHLCV:
    """Test the main fallback chain."""

    @patch("app.data.historical_router._try_dhan", return_value=None)
    @patch("app.data.historical_router._try_jugaad_data")
    def test_returns_jugaad_data_when_available(self, mock_jugaad, mock_dhan):
        from app.data.historical_router import fetch_historical_ohlcv
        mock_jugaad.return_value = _make_df()
        result = fetch_historical_ohlcv("NIFTY")
        assert result is not None
        assert len(result) == 50
        mock_jugaad.assert_called_once()

    @patch("app.data.historical_router._try_jugaad_data", return_value=None)
    @patch("app.data.historical_router._try_dhan")
    def test_falls_back_to_dhan(self, mock_dhan, mock_jugaad):
        from app.data.historical_router import fetch_historical_ohlcv
        mock_dhan.return_value = _make_df()
        result = fetch_historical_ohlcv("NIFTY")
        assert result is not None
        assert len(result) == 50
        mock_dhan.assert_called_once()

    @patch("app.data.historical_router._try_dhan", return_value=None)
    @patch("app.data.historical_router._try_jugaad_data", return_value=None)
    def test_raises_when_all_fail(self, mock_jugaad, mock_dhan):
        from app.data.historical_router import fetch_historical_ohlcv
        with pytest.raises(ValueError, match="No historical data available"):
            fetch_historical_ohlcv("UNKNOWN_INSTRUMENT")

    @patch("app.data.historical_router._try_dhan", return_value=None)
    @patch("app.data.historical_router._try_jugaad_data", return_value=None)
    def test_error_message_includes_instrument(self, mock_jugaad, mock_dhan):
        from app.data.historical_router import fetch_historical_ohlcv
        with pytest.raises(ValueError, match="UNKNOWN"):
            fetch_historical_ohlcv("UNKNOWN")

    @patch("app.data.historical_router._try_dhan", return_value=None)
    @patch("app.data.historical_router._try_jugaad_data")
    def test_skips_empty_dataframe(self, mock_jugaad, mock_dhan):
        from app.data.historical_router import fetch_historical_ohlcv
        mock_jugaad.return_value = pd.DataFrame()
        with pytest.raises(ValueError, match="No historical data"):
            fetch_historical_ohlcv("NIFTY")


# ── _try_jugaad_data Tests ───────────────────────────────────────────────────

class TestTryJugaadData:
    @patch("app.data.nse_data.get_historical_data")
    def test_returns_dataframe(self, mock_nse_hist):
        from app.data.historical_router import _try_jugaad_data
        mock_nse_hist.return_value = _make_df("upper")
        errors: list[str] = []
        result = _try_jugaad_data("NIFTY", "6mo", "1d", errors)
        assert result is not None
        assert "open" in result.columns

    @patch("app.data.nse_data.get_historical_data")
    def test_returns_list_as_dataframe(self, mock_nse_hist):
        from app.data.historical_router import _try_jugaad_data
        mock_nse_hist.return_value = [
            {"open": 100, "high": 101, "low": 99, "close": 100.5, "volume": 1000},
            {"open": 101, "high": 102, "low": 100, "close": 101.5, "volume": 1100},
        ]
        errors: list[str] = []
        result = _try_jugaad_data("TCS", "1mo", "1d", errors)
        assert result is not None
        assert len(result) == 2

    @patch("app.data.nse_data.get_historical_data", side_effect=Exception("NSE blocked"))
    def test_catches_exception(self, mock_nse_hist):
        from app.data.historical_router import _try_jugaad_data
        errors: list[str] = []
        result = _try_jugaad_data("NIFTY", "6mo", "1d", errors)
        assert result is None
        assert any("jugaad-data" in e for e in errors)

    @patch("app.data.nse_data.get_historical_data", return_value=None)
    def test_returns_none_on_empty_result(self, mock_nse_hist):
        from app.data.historical_router import _try_jugaad_data
        errors: list[str] = []
        result = _try_jugaad_data("NIFTY", "6mo", "1d", errors)
        assert result is None


# ── _try_dhan Tests ──────────────────────────────────────────────────────────

class TestTryDhan:
    @patch("app.core.config.get_settings")
    def test_returns_none_when_no_credentials(self, mock_settings):
        from app.data.historical_router import _try_dhan
        mock_settings.return_value = MagicMock(dhan_client_id="", dhan_access_token="")
        errors: list[str] = []
        result = _try_dhan("NIFTY", "6mo", "1d", errors)
        assert result is None
