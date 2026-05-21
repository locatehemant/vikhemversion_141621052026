"""Unit tests for data source endpoint schemas and logic."""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api.endpoints.data_sources import (
    DataSourceStatus,
    DataSourcesResponse,
    PriceResponse,
    HistoricalDataResponse,
    MultiSourcePriceResponse,
)


# ── Schema tests ──────────────────────────────────────────────────────────────


def test_data_source_status_schema():
    s = DataSourceStatus(name="nse_live", enabled=True, connected=True)
    assert s.name == "nse_live"
    assert s.enabled is True
    assert s.connected is True
    assert s.last_fetch is None
    assert s.error is None


def test_data_source_status_with_error():
    s = DataSourceStatus(
        name="kite", enabled=True, connected=False, error="Token expired"
    )
    assert s.error == "Token expired"
    assert s.connected is False


def test_data_sources_response():
    sources = [
        DataSourceStatus(name="nse_live", enabled=True, connected=True),
        DataSourceStatus(name="kite", enabled=True, connected=False),
    ]
    r = DataSourcesResponse(sources=sources, active_sources=["nse_live"])
    assert len(r.sources) == 2
    assert r.active_sources == ["nse_live"]


def test_price_response_full():
    p = PriceResponse(
        instrument="NIFTY",
        source="nse_live",
        open=100.0,
        high=105.0,
        low=99.0,
        close=103.0,
        volume=1000000,
        last_price=103.0,
        timestamp="2024-01-01T10:00:00",
    )
    assert p.instrument == "NIFTY"
    assert p.close == 103.0
    assert p.volume == 1000000


def test_price_response_minimal():
    p = PriceResponse(instrument="TEST", source="broker_cache")
    assert p.open is None
    assert p.high is None
    assert p.last_price is None


def test_historical_data_response():
    bars = [
        {"date": "2024-01-01", "open": 100, "close": 103},
        {"date": "2024-01-02", "open": 103, "close": 107},
    ]
    r = HistoricalDataResponse(
        instrument="NIFTY", source="nse_live", bars=bars, count=2
    )
    assert r.count == 2
    assert len(r.bars) == 2


def test_multi_source_price_response():
    nse = PriceResponse(
        instrument="NIFTY", source="nse_live", close=103.0
    )
    r = MultiSourcePriceResponse(
        instrument="NIFTY", prices={"nse_live": nse, "broker_cache": None}
    )
    assert r.prices["nse_live"] is not None
    assert r.prices["broker_cache"] is None


def test_multi_source_price_empty():
    r = MultiSourcePriceResponse(instrument="UNKNOWN", prices={})
    assert r.instrument == "UNKNOWN"
    assert r.prices == {}


# ── Price cache parsing ──────────────────────────────────────────────────────


def test_cached_price_json_parse():
    """Verify broker cache JSON can be parsed into PriceResponse."""
    cached = json.dumps(
        {
            "source": "kite",
            "open": 200.0,
            "high": 210.0,
            "low": 198.0,
            "close": 205.0,
            "volume": 5000,
            "fetched_at": "2024-06-15T12:00:00Z",
        }
    )
    price_data = json.loads(cached)
    p = PriceResponse(
        instrument="BANKNIFTY",
        source=price_data.get("source", "broker_cache"),
        open=price_data.get("open"),
        high=price_data.get("high"),
        low=price_data.get("low"),
        close=price_data.get("close"),
        volume=price_data.get("volume"),
        last_price=price_data.get("close"),
        timestamp=price_data.get("fetched_at"),
    )
    assert p.source == "kite"
    assert p.close == 205.0
    assert p.last_price == 205.0


# ── NSE Data module (jugaad-data) ───────────────────────────────────────────────


def test_nse_data_index_resolution():
    from app.data.nse_data import _resolve_index

    assert _resolve_index("NIFTY") == "NIFTY 50"
    assert _resolve_index("BANKNIFTY") == "NIFTY BANK"


def test_nse_data_index_passthrough():
    from app.data.nse_data import _resolve_index

    # Non-index returns None
    assert _resolve_index("RELIANCE") is None


def test_nse_data_get_realtime_price_mocked():
    from app.data.nse_data import get_realtime_price

    mock_nse = MagicMock()
    mock_nse.return_value.stock_quote.return_value = {
        "priceInfo": {
            "open": 100.0,
            "lastPrice": 103.0,
            "previousClose": 99.0,
            "intraDayHighLow": {"max": 105.0, "min": 98.0},
        },
        "securityWiseDP": {"quantityTraded": 1000000},
    }

    with patch("app.data.nse_data.NSELive", mock_nse):
        with patch("app.data.nse_data._cache_get", return_value=None):
            with patch("app.data.nse_data._rate_limit"):
                result = get_realtime_price("RELIANCE")
                assert result is not None
                assert result["close"] == 103.0
                assert result["source"] == "nse_live"


def test_nse_data_get_historical_mocked():
    import pandas as pd
    from app.data.nse_data import get_historical_data

    mock_df = pd.DataFrame({
        "Date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
        "Open": [100, 103],
        "High": [105, 108],
        "Low": [99, 102],
        "Close": [103, 107],
        "Volume": [1000, 1200],
    })

    with patch("app.data.nse_data.stock_df", return_value=mock_df):
        with patch("app.data.nse_data._cache_get", return_value=None):
            with patch("app.data.nse_data._rate_limit"):
                result = get_historical_data("RELIANCE", period="1mo")
                assert isinstance(result, list)
                assert len(result) == 2
                assert result[0]["source"] == "nse_live"
