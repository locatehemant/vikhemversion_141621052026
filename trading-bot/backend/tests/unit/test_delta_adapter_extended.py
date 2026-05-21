"""
Extended unit tests for DeltaAdapter covering all HTTP methods,
retry logic, order placement, and account balance.
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
import httpx

from app.brokers.delta_adapter import DeltaAdapter, BrokerOrderError


def make_response(status_code: int, body: dict | None = None) -> MagicMock:
    """Create a mock httpx.Response."""
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    body_data = body or {}
    mock_resp.json.return_value = body_data
    mock_resp.text = json.dumps(body_data)
    mock_resp.request = MagicMock()
    return mock_resp


def make_adapter() -> DeltaAdapter:
    """Create a DeltaAdapter with mocked httpx client."""
    adapter = DeltaAdapter.__new__(DeltaAdapter)
    adapter._api_key = "test_api_key"
    adapter._api_secret = "test_api_secret"
    adapter._client = AsyncMock()
    return adapter


# -- _sign ----------------------------------------------------------------

class TestSign:
    def test_sign_returns_required_headers(self):
        """_sign returns dict with api-key, timestamp, signature, Content-Type."""
        adapter = make_adapter()
        headers = adapter._sign("GET", "/v2/products")
        assert "api-key" in headers
        assert "timestamp" in headers
        assert "signature" in headers
        assert headers["Content-Type"] == "application/json"

    def test_sign_timestamp_is_numeric(self):
        """_sign timestamp is a digit string."""
        adapter = make_adapter()
        headers = adapter._sign("POST", "/v2/orders", body="{}")
        assert headers["timestamp"].isdigit()

    def test_sign_produces_different_signatures_for_different_methods(self):
        """GET and POST signatures differ."""
        adapter = make_adapter()
        h1 = adapter._sign("GET", "/v2/orders")
        h2 = adapter._sign("POST", "/v2/orders")
        assert h1["signature"] != h2["signature"]


# -- _request_with_retry --------------------------------------------------

class TestRequestWithRetry:
    async def test_successful_get_returns_response(self):
        """_request_with_retry returns response on success."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": "ok"})
        adapter._client.get = AsyncMock(return_value=mock_resp)

        resp = await adapter._request_with_retry("GET", "/v2/products")
        assert resp.status_code == 200

    async def test_successful_post_returns_response(self):
        """_request_with_retry returns response on POST success."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": {"id": 42}})
        adapter._client.post = AsyncMock(return_value=mock_resp)

        resp = await adapter._request_with_retry("POST", "/v2/orders", body="{}")
        assert resp.status_code == 200

    async def test_successful_delete_returns_response(self):
        """_request_with_retry returns response on DELETE success."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": []})
        adapter._client.delete = AsyncMock(return_value=mock_resp)

        resp = await adapter._request_with_retry("DELETE", "/v2/orders/123")
        assert resp.status_code == 200

    async def test_permanent_error_raises_broker_order_error(self):
        """4xx (not 429) raises BrokerOrderError immediately."""
        adapter = make_adapter()
        mock_resp = make_response(400, {"error": "invalid params"})
        adapter._client.get = AsyncMock(return_value=mock_resp)

        with pytest.raises(BrokerOrderError) as exc_info:
            await adapter._request_with_retry("GET", "/v2/products")
        assert exc_info.value.status_code == 400

    async def test_401_raises_broker_order_error(self):
        """401 (auth error) raises BrokerOrderError."""
        adapter = make_adapter()
        mock_resp = make_response(401, {"error": "unauthorized"})
        adapter._client.post = AsyncMock(return_value=mock_resp)

        with pytest.raises(BrokerOrderError):
            await adapter._request_with_retry("POST", "/v2/orders", body="{}")

    async def test_unsupported_method_raises_value_error(self):
        """Unsupported HTTP method raises ValueError."""
        adapter = make_adapter()
        with pytest.raises(ValueError, match="Unsupported method"):
            await adapter._request_with_retry("PATCH", "/v2/orders")

    async def test_retryable_429_eventually_raises(self):
        """429 retries _MAX_RETRIES times then raises."""
        adapter = make_adapter()
        mock_resp = make_response(429, {"error": "rate limited"})
        adapter._client.get = AsyncMock(return_value=mock_resp)

        with patch("app.brokers.delta_adapter.time.sleep"):  # Skip sleep
            with pytest.raises(Exception):  # httpx.HTTPStatusError or RuntimeError
                await adapter._request_with_retry("GET", "/v2/products")

    async def test_timeout_exception_retries_then_raises(self):
        """httpx.TimeoutException triggers retry and eventual raise."""
        adapter = make_adapter()
        adapter._client.get = AsyncMock(
            side_effect=httpx.TimeoutException("timeout")
        )

        with patch("app.brokers.delta_adapter.time.sleep"):
            with pytest.raises(httpx.TimeoutException):
                await adapter._request_with_retry("GET", "/v2/products")

    async def test_connect_error_retries_then_raises(self):
        """httpx.ConnectError triggers retry and eventual raise."""
        adapter = make_adapter()
        adapter._client.get = AsyncMock(
            side_effect=httpx.ConnectError("connection refused")
        )

        with patch("app.brokers.delta_adapter.time.sleep"):
            with pytest.raises(Exception):
                await adapter._request_with_retry("GET", "/v2/products")

    async def test_retry_succeeds_on_second_attempt(self):
        """Returns response when first attempt fails with 503 but second succeeds."""
        adapter = make_adapter()
        error_resp = make_response(503, {"error": "server busy"})
        success_resp = make_response(200, {"result": "ok"})
        adapter._client.get = AsyncMock(side_effect=[error_resp, success_resp])

        with patch("app.brokers.delta_adapter.time.sleep"):
            resp = await adapter._request_with_retry("GET", "/v2/products")
        assert resp.status_code == 200


# -- place_market_order ---------------------------------------------------

class TestPlaceMarketOrder:
    async def test_successful_market_order(self):
        """place_market_order returns OrderResult with status 'placed' on success."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": {"id": 99}})
        adapter._client.post = AsyncMock(return_value=mock_resp)

        result = await adapter.place_market_order("BTCUSD", "buy", 1)
        assert result.status == "placed"
        assert result.order_id == "99"
        assert result.instrument == "BTCUSD"
        assert result.quantity == 1

    async def test_market_order_broker_error_returns_rejected(self):
        """place_market_order returns rejected when broker raises BrokerOrderError."""
        adapter = make_adapter()
        mock_resp = make_response(400, {"error": "invalid symbol"})
        adapter._client.post = AsyncMock(return_value=mock_resp)

        result = await adapter.place_market_order("BAD_SYMBOL", "buy", 1)
        assert result.status == "rejected"

    async def test_market_order_network_error_returns_rejected(self):
        """place_market_order returns rejected on network failure."""
        adapter = make_adapter()
        adapter._client.post = AsyncMock(
            side_effect=httpx.ConnectError("no connection")
        )

        with patch("app.brokers.delta_adapter.time.sleep"):
            result = await adapter.place_market_order("BTCUSD", "sell", 1)
        assert result.status == "rejected"


# -- place_limit_order ----------------------------------------------------

class TestPlaceLimitOrder:
    async def test_successful_limit_order(self):
        """place_limit_order returns OrderResult status 'placed'."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": {"id": 55}})
        adapter._client.post = AsyncMock(return_value=mock_resp)

        result = await adapter.place_limit_order("ETHUSD", "sell", 2, limit_price=3000.0)
        assert result.status == "placed"
        assert result.order_id == "55"

    async def test_limit_order_rejected_on_broker_error(self):
        """place_limit_order returns rejected on BrokerOrderError."""
        adapter = make_adapter()
        mock_resp = make_response(401, {"error": "unauthorized"})
        adapter._client.post = AsyncMock(return_value=mock_resp)

        result = await adapter.place_limit_order("ETHUSD", "buy", 1, limit_price=2000.0)
        assert result.status == "rejected"


# -- place_sl_order -------------------------------------------------------

class TestPlaceSlOrder:
    async def test_successful_sl_order(self):
        """place_sl_order returns OrderResult with status 'placed'."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": {"id": 77}})
        adapter._client.post = AsyncMock(return_value=mock_resp)

        result = await adapter.place_sl_order(
            "BTCUSD", "sell", 1, trigger_price=44000.0, limit_price=43900.0
        )
        assert result.status == "placed"
        assert result.order_id == "77"

    async def test_sl_order_rejected_on_error(self):
        """place_sl_order returns rejected when broker returns 403."""
        adapter = make_adapter()
        mock_resp = make_response(403, {"error": "forbidden"})
        adapter._client.post = AsyncMock(return_value=mock_resp)

        result = await adapter.place_sl_order(
            "BTCUSD", "buy", 1, trigger_price=40000.0, limit_price=39900.0
        )
        assert result.status == "rejected"


# -- cancel_order ---------------------------------------------------------

class TestCancelOrder:
    async def test_cancel_order_returns_true_on_success(self):
        """cancel_order returns True when DELETE succeeds."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": "ok"})
        adapter._client.delete = AsyncMock(return_value=mock_resp)

        result = await adapter.cancel_order("order-123")
        assert result is True

    async def test_cancel_order_returns_false_on_error(self):
        """cancel_order returns False on exception."""
        adapter = make_adapter()
        adapter._client.delete = AsyncMock(
            side_effect=httpx.ConnectError("no connection")
        )

        with patch("app.brokers.delta_adapter.time.sleep"):
            result = await adapter.cancel_order("order-abc")
        assert result is False


# -- cancel_all_orders ----------------------------------------------------

class TestCancelAllOrders:
    async def test_cancel_all_orders_returns_count(self):
        """cancel_all_orders returns count of cancelled orders."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": [{"id": 1}, {"id": 2}]})
        adapter._client.delete = AsyncMock(return_value=mock_resp)

        count = await adapter.cancel_all_orders()
        assert count == 2

    async def test_cancel_all_orders_returns_zero_on_error(self):
        """cancel_all_orders returns 0 on exception."""
        adapter = make_adapter()
        adapter._client.delete = AsyncMock(
            side_effect=RuntimeError("network error")
        )

        count = await adapter.cancel_all_orders()
        assert count == 0


# -- get_positions ---------------------------------------------------------

class TestGetPositions:
    async def test_get_positions_returns_list(self):
        """get_positions returns list of position dicts."""
        adapter = make_adapter()
        positions = [{"product_symbol": "BTCUSD", "size": 1}]
        mock_resp = make_response(200, {"result": positions})
        adapter._client.get = AsyncMock(return_value=mock_resp)

        result = await adapter.get_positions()
        assert result == positions

    async def test_get_positions_returns_empty_list_on_error(self):
        """get_positions returns empty list on exception."""
        adapter = make_adapter()
        adapter._client.get = AsyncMock(
            side_effect=httpx.ConnectError("no connection")
        )

        with patch("app.brokers.delta_adapter.time.sleep"):
            result = await adapter.get_positions()
        assert result == []


# -- get_account_balance --------------------------------------------------

class TestGetAccountBalance:
    async def test_get_account_balance_returns_dict(self):
        """get_account_balance returns the wallet balance dict."""
        adapter = make_adapter()
        balance = {"BTC": {"available_balance": "0.5"}}
        mock_resp = make_response(200, {"result": balance})
        adapter._client.get = AsyncMock(return_value=mock_resp)

        result = await adapter.get_account_balance()
        assert result == balance

    async def test_get_account_balance_returns_empty_dict_on_error(self):
        """get_account_balance returns empty dict on exception."""
        adapter = make_adapter()
        adapter._client.get = AsyncMock(
            side_effect=RuntimeError("network error")
        )

        result = await adapter.get_account_balance()
        assert result == {}


# -- get_funding_rate ------------------------------------------------------

class TestGetFundingRate:
    async def test_get_funding_rate_returns_float(self):
        """get_funding_rate returns float when API responds."""
        adapter = make_adapter()
        mock_resp = make_response(200, {"result": {"funding_rate": "0.0001"}})
        adapter._client.get = AsyncMock(return_value=mock_resp)
        mock_resp.raise_for_status = MagicMock()

        result = await adapter.get_funding_rate("BTCUSD")
        assert isinstance(result, float)
        assert result == 0.0001

    async def test_get_funding_rate_returns_none_on_error(self):
        """get_funding_rate returns None on exception."""
        adapter = make_adapter()
        adapter._client.get = AsyncMock(side_effect=RuntimeError("no connection"))

        result = await adapter.get_funding_rate("BTCUSD")
        assert result is None


# -- exit_all_positions ---------------------------------------------------

class TestExitAllPositions:
    async def test_exit_all_positions_closes_open_positions(self):
        """exit_all_positions calls place_market_order for open positions."""
        adapter = make_adapter()
        # Mock get_positions to return one open position
        get_pos_resp = make_response(200, {
            "result": [{"product_symbol": "BTCUSD", "size": 1}]
        })
        # Mock place_market_order (POST /v2/orders)
        place_resp = make_response(200, {"result": {"id": 99}})
        adapter._client.get = AsyncMock(return_value=get_pos_resp)
        adapter._client.post = AsyncMock(return_value=place_resp)

        closed, failed = await adapter.exit_all_positions()
        assert closed == 1
        assert failed == []

    async def test_exit_all_positions_skips_zero_size(self):
        """exit_all_positions skips positions with size == 0."""
        adapter = make_adapter()
        get_pos_resp = make_response(200, {
            "result": [{"product_symbol": "BTCUSD", "size": 0}]
        })
        adapter._client.get = AsyncMock(return_value=get_pos_resp)

        closed, failed = await adapter.exit_all_positions()
        assert closed == 0
        assert failed == []


# -- BrokerOrderError -----------------------------------------------------

class TestBrokerOrderError:
    def test_inherits_from_exception(self):
        """BrokerOrderError inherits from Exception."""
        err = BrokerOrderError("test error", status_code=400)
        assert isinstance(err, Exception)
        assert err.status_code == 400

    def test_message_is_accessible(self):
        """Error message is accessible via str()."""
        err = BrokerOrderError("market closed")
        assert "market closed" in str(err)
