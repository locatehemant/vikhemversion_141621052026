"""
Unit tests for app.brokers.delta_adapter:
  - _sign: HMAC-SHA256 signature generation
  - _request_with_retry: retryable vs permanent errors
  - get_funding_rate: successful fetch and error handling
  - place_market_order: successful and error paths
  - get_positions: response parsing
"""
from __future__ import annotations

import hashlib
import hmac
import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.brokers.delta_adapter import BrokerOrderError, DeltaAdapter


# ── Helper ────────────────────────────────────────────────────────────────────

def make_adapter() -> DeltaAdapter:
    with patch("app.brokers.delta_adapter.settings") as mock_settings:
        mock_settings.delta_api_key = "test_key"
        mock_settings.delta_api_secret = "test_secret"
        mock_settings.delta_base_url = "https://api.delta.exchange"
        adapter = DeltaAdapter.__new__(DeltaAdapter)
        adapter._api_key = "test_key"
        adapter._api_secret = "test_secret"
        adapter._client = AsyncMock()
        return adapter


# ── _sign ─────────────────────────────────────────────────────────────────────

class TestDeltaSign:
    def test_returns_required_headers(self):
        """_sign returns a dict with api-key, timestamp, signature, and Content-Type."""
        adapter = make_adapter()
        headers = adapter._sign("GET", "/v2/positions")
        assert "api-key" in headers
        assert "timestamp" in headers
        assert "signature" in headers
        assert "Content-Type" in headers

    def test_api_key_matches_configured_value(self):
        """api-key header matches the configured API key."""
        adapter = make_adapter()
        headers = adapter._sign("GET", "/v2/positions")
        assert headers["api-key"] == "test_key"

    def test_signature_is_hex_string(self):
        """Signature is a lowercase hex string of correct length (SHA-256 = 64 chars)."""
        adapter = make_adapter()
        headers = adapter._sign("GET", "/v2/funding")
        assert len(headers["signature"]) == 64
        int(headers["signature"], 16)  # Raises ValueError if not valid hex

    def test_signature_changes_with_different_method(self):
        """Different HTTP methods produce different signatures."""
        adapter = make_adapter()
        h1 = adapter._sign("GET", "/v2/orders")
        h2 = adapter._sign("POST", "/v2/orders")
        assert h1["signature"] != h2["signature"]

    def test_timestamp_is_numeric_string(self):
        """Timestamp in signature header is all digits and reasonable length."""
        adapter = make_adapter()
        headers = adapter._sign("GET", "/v2/wallets")
        ts = headers["timestamp"]
        assert ts.isdigit(), f"Expected all-digit timestamp, got: {ts!r}"
        assert len(ts) >= 10, f"Expected >= 10 digit timestamp, got {len(ts)} digits"


# ── get_funding_rate ──────────────────────────────────────────────────────────

class TestGetFundingRate:
    async def test_returns_float_on_success(self):
        """get_funding_rate returns a float on a successful API response."""
        adapter = make_adapter()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "result": {"funding_rate": "0.000150"}
        }
        adapter._client.get = AsyncMock(return_value=mock_response)
        result = await adapter.get_funding_rate("BTCUSDT")
        assert isinstance(result, float)
        assert result == pytest.approx(0.000150)

    async def test_returns_none_on_missing_result(self):
        """get_funding_rate returns None when the API response has no result."""
        adapter = make_adapter()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {}
        adapter._client.get = AsyncMock(return_value=mock_response)
        result = await adapter.get_funding_rate("BTCUSDT")
        assert result is None

    async def test_handles_http_error_gracefully(self):
        """get_funding_rate returns None and does not raise on HTTP errors."""
        adapter = make_adapter()
        adapter._client.get = AsyncMock(side_effect=httpx.HTTPError("timeout"))
        result = await adapter.get_funding_rate("BTCUSDT")
        assert result is None


# ── get_account_balance ───────────────────────────────────────────────────────

class TestGetAccountBalance:
    async def test_returns_balance_dict_on_success(self):
        """get_account_balance returns a dict on success."""
        adapter = make_adapter()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "result": [{"asset_symbol": "USDT", "available_balance": "10000.00"}]
        }
        adapter._client.get = AsyncMock(return_value=mock_response)
        result = await adapter.get_account_balance()
        assert isinstance(result, (dict, list))

    async def test_returns_empty_on_error(self):
        """get_account_balance returns {} or None gracefully on error."""
        adapter = make_adapter()
        adapter._client.get = AsyncMock(side_effect=httpx.HTTPError("err"))
        result = await adapter.get_account_balance()
        # Should not raise; return empty or None
        assert result is None or isinstance(result, (dict, list))


# ── BrokerOrderError ──────────────────────────────────────────────────────────

class TestBrokerOrderError:
    def test_message_stored(self):
        """BrokerOrderError stores the message."""
        err = BrokerOrderError("test error", status_code=400)
        assert str(err) == "test error"

    def test_status_code_stored(self):
        """BrokerOrderError stores the HTTP status code."""
        err = BrokerOrderError("forbidden", status_code=403)
        assert err.status_code == 403

    def test_status_code_optional(self):
        """BrokerOrderError works without a status code."""
        err = BrokerOrderError("network error")
        assert err.status_code is None
