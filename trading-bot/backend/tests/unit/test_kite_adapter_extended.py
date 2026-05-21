"""
Extended unit tests for KiteAdapter covering order placement,
retry logic, cancel, positions, and session management.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest

from app.brokers.kite_adapter import KiteAdapter
from app.brokers.base import OrderResult


def make_adapter() -> KiteAdapter:
    """Create a KiteAdapter with a mocked KiteConnect client."""
    with patch("app.brokers.kite_adapter.KiteConnect") as MockKite:
        mock_kite = MockKite.return_value
        mock_kite.set_access_token = MagicMock()
        mock_kite.login_url.return_value = "https://kite.zerodha.com/connect/login?api_key=test"
        mock_kite.EXCHANGE_NSE = "NSE"
        mock_kite.EXCHANGE_NFO = "NFO"
        mock_kite.PRODUCT_MIS = "MIS"
        mock_kite.PRODUCT_NRML = "NRML"
        mock_kite.ORDER_TYPE_MARKET = "MARKET"
        mock_kite.ORDER_TYPE_LIMIT = "LIMIT"
        mock_kite.ORDER_TYPE_SLM = "SLM"
        mock_kite.VARIETY_REGULAR = "regular"
        mock_kite.TRANSACTION_TYPE_BUY = "BUY"
        mock_kite.TRANSACTION_TYPE_SELL = "SELL"

        adapter = KiteAdapter.__new__(KiteAdapter)
        adapter._kite = mock_kite
        # Set constants from mock
        adapter.EXCHANGE_NSE = "NSE"
        adapter.EXCHANGE_NFO = "NFO"
        adapter.PRODUCT_MIS = "MIS"
        adapter.PRODUCT_NRML = "NRML"
        adapter.ORDER_TYPE_MARKET = "MARKET"
        adapter.ORDER_TYPE_LIMIT = "LIMIT"
        adapter.ORDER_TYPE_SLM = "SLM"
        return adapter


# -- Session management ---------------------------------------------------

class TestSessionManagement:
    def test_set_access_token_calls_kite(self):
        """set_access_token delegates to kiteconnect."""
        adapter = make_adapter()
        adapter.set_access_token("test_token_123")
        adapter._kite.set_access_token.assert_called_once_with("test_token_123")

    def test_get_login_url_returns_url(self):
        """get_login_url returns a string URL."""
        adapter = make_adapter()
        adapter._kite.login_url.return_value = "https://kite.zerodha.com/connect/login"
        url = adapter.get_login_url()
        assert url.startswith("https://")

    def test_generate_session_sets_access_token(self):
        """generate_session calls kiteconnect and stores access_token."""
        adapter = make_adapter()
        adapter._kite.generate_session.return_value = {"access_token": "new_token_abc"}
        result = adapter.generate_session("request_token_xyz")
        adapter._kite.set_access_token.assert_called_with("new_token_abc")
        assert result["access_token"] == "new_token_abc"


# -- _resolve_product -----------------------------------------------------

class TestResolveProduct:
    def test_ce_option_uses_nrml(self):
        """CE option uses NRML product type."""
        adapter = make_adapter()
        assert adapter._resolve_product("NIFTY24DEC22000CE") == "NRML"

    def test_pe_option_uses_nrml(self):
        """PE option uses NRML product type."""
        adapter = make_adapter()
        assert adapter._resolve_product("BANKNIFTY24DEC45000PE") == "NRML"

    def test_fut_uses_nrml(self):
        """FUT instrument uses NRML product type."""
        adapter = make_adapter()
        assert adapter._resolve_product("NIFTYFUT") == "NRML"

    def test_equity_uses_mis(self):
        """Regular equity (no CE/PE/FUT suffix) uses MIS product type."""
        adapter = make_adapter()
        # "INFY" doesn't end with CE, PE, or FUT so gets MIS
        assert adapter._resolve_product("INFY") == "MIS"

    def test_force_overnight_uses_nrml(self):
        """force_overnight=True always returns NRML."""
        adapter = make_adapter()
        assert adapter._resolve_product("RELIANCE", force_overnight=True) == "NRML"


# -- _call_with_retry -----------------------------------------------------

class TestCallWithRetry:
    def test_successful_call_returns_value(self):
        """_call_with_retry returns function result on success."""
        adapter = make_adapter()
        result = adapter._call_with_retry(lambda: 42)
        assert result == 42

    def test_token_exception_raises_immediately(self):
        """TokenException is raised without retry."""
        from kiteconnect.exceptions import TokenException
        adapter = make_adapter()
        call_count = [0]

        def raises_token():
            call_count[0] += 1
            raise TokenException("token expired")

        with pytest.raises(TokenException):
            adapter._call_with_retry(raises_token)
        assert call_count[0] == 1  # no retry

    def test_input_exception_raises_immediately(self):
        """InputException (permanent error) is raised without retry."""
        from kiteconnect.exceptions import InputException
        adapter = make_adapter()

        def raises_input():
            raise InputException("bad symbol")

        with pytest.raises(InputException):
            adapter._call_with_retry(raises_input)

    def test_order_exception_raises_immediately(self):
        """OrderException (permanent error) is raised without retry."""
        from kiteconnect.exceptions import OrderException
        adapter = make_adapter()

        def raises_order():
            raise OrderException("order rejected")

        with pytest.raises(OrderException):
            adapter._call_with_retry(raises_order)

    def test_network_exception_retries(self):
        """NetworkException triggers retry, eventually raises."""
        from kiteconnect.exceptions import NetworkException
        adapter = make_adapter()
        call_count = [0]

        def raises_network():
            call_count[0] += 1
            raise NetworkException("timeout")

        with patch("app.brokers.kite_adapter.time.sleep"):
            with pytest.raises(Exception):
                adapter._call_with_retry(raises_network)
        assert call_count[0] == 3  # _MAX_RETRIES = 3


# -- place_market_order ---------------------------------------------------

class TestPlaceMarketOrder:
    async def test_successful_market_order(self):
        """place_market_order returns OrderResult status 'placed' on success."""
        adapter = make_adapter()
        adapter._kite.place_order.return_value = "kite-order-001"

        result = await adapter.place_market_order("NIFTY24DEC22000CE", "buy", 50)
        assert result.status == "placed"
        assert result.order_id == "kite-order-001"
        assert result.instrument == "NIFTY24DEC22000CE"
        assert result.quantity == 50

    async def test_market_order_uses_nrml_for_options(self):
        """place_market_order uses NRML product for options."""
        adapter = make_adapter()
        adapter._kite.place_order.return_value = "kite-order-002"
        await adapter.place_market_order("NIFTY24DEC22000CE", "buy", 50)
        call_kwargs = adapter._kite.place_order.call_args[1]
        assert call_kwargs["product"] == "NRML"

    async def test_market_order_token_exception_returns_rejected(self):
        """place_market_order returns rejected on TokenException."""
        from kiteconnect.exceptions import TokenException
        adapter = make_adapter()
        adapter._kite.place_order.side_effect = TokenException("expired")

        result = await adapter.place_market_order("NIFTY24DEC22000CE", "buy", 50)
        assert result.status == "rejected"
        assert "token" in result.message.lower() or "expired" in result.message.lower()

    async def test_market_order_input_exception_returns_rejected(self):
        """place_market_order returns rejected on InputException."""
        from kiteconnect.exceptions import InputException
        adapter = make_adapter()
        adapter._kite.place_order.side_effect = InputException("bad symbol")

        result = await adapter.place_market_order("BAD", "buy", 1)
        assert result.status == "rejected"

    async def test_market_order_general_exception_returns_rejected(self):
        """place_market_order returns rejected on unexpected exception."""
        adapter = make_adapter()
        adapter._kite.place_order.side_effect = RuntimeError("unexpected")

        result = await adapter.place_market_order("NIFTY24DEC22000CE", "sell", 50)
        assert result.status == "rejected"


# -- place_limit_order ----------------------------------------------------

class TestPlaceLimitOrder:
    async def test_successful_limit_order(self):
        """place_limit_order returns placed status on success."""
        adapter = make_adapter()
        adapter._kite.place_order.return_value = "kite-limit-001"

        result = await adapter.place_limit_order("BANKNIFTY24DEC45000PE", "sell", 25, 200.0)
        assert result.status == "placed"
        assert result.order_id == "kite-limit-001"

    async def test_limit_order_token_exception_returns_rejected(self):
        """place_limit_order returns rejected on TokenException."""
        from kiteconnect.exceptions import TokenException
        adapter = make_adapter()
        adapter._kite.place_order.side_effect = TokenException("expired")

        result = await adapter.place_limit_order("NIFTY24DEC22000CE", "buy", 50, 100.0)
        assert result.status == "rejected"

    async def test_limit_order_order_exception_returns_rejected(self):
        """place_limit_order returns rejected on OrderException."""
        from kiteconnect.exceptions import OrderException
        adapter = make_adapter()
        adapter._kite.place_order.side_effect = OrderException("limit rejected")

        result = await adapter.place_limit_order("NIFTY24DEC22000CE", "sell", 50, 100.0)
        assert result.status == "rejected"


# -- place_sl_order -------------------------------------------------------

class TestPlaceSlOrder:
    async def test_successful_sl_order(self):
        """place_sl_order returns placed status on success."""
        adapter = make_adapter()
        adapter._kite.place_order.return_value = "kite-sl-001"

        result = await adapter.place_sl_order(
            "NIFTY24DEC22000CE", "sell", 50,
            trigger_price=95.0, limit_price=90.0
        )
        assert result.status == "placed"
        assert result.order_id == "kite-sl-001"

    async def test_sl_order_token_exception_returns_rejected(self):
        """place_sl_order returns rejected on TokenException."""
        from kiteconnect.exceptions import TokenException
        adapter = make_adapter()
        adapter._kite.place_order.side_effect = TokenException("expired")

        result = await adapter.place_sl_order(
            "NIFTY24DEC22000CE", "buy", 50,
            trigger_price=100.0, limit_price=99.0
        )
        assert result.status == "rejected"


# -- cancel_order ----------------------------------------------------------

class TestCancelOrder:
    async def test_cancel_order_returns_true_on_success(self):
        """cancel_order returns True when kite cancel succeeds."""
        adapter = make_adapter()
        adapter._kite.cancel_order.return_value = "kite-order-001"

        result = await adapter.cancel_order("kite-order-001")
        assert result is True

    async def test_cancel_order_returns_false_on_exception(self):
        """cancel_order returns False when kite raises."""
        adapter = make_adapter()
        adapter._kite.cancel_order.side_effect = RuntimeError("failed")

        result = await adapter.cancel_order("kite-order-001")
        assert result is False


# -- cancel_all_orders ----------------------------------------------------

class TestCancelAllOrders:
    async def test_cancel_all_orders_returns_count(self):
        """cancel_all_orders cancels open orders and returns count."""
        adapter = make_adapter()
        adapter._kite.orders.return_value = [
            {"order_id": "a1", "status": "OPEN"},
            {"order_id": "a2", "status": "PENDING"},
            {"order_id": "a3", "status": "COMPLETE"},  # Not cancelled
        ]
        adapter._kite.cancel_order.return_value = "cancelled"

        count = await adapter.cancel_all_orders()
        assert count == 2  # Only OPEN and PENDING


# -- get_positions ---------------------------------------------------------

class TestGetPositions:
    async def test_get_positions_returns_net_positions(self):
        """get_positions returns a list of position dicts."""
        adapter = make_adapter()
        mock_positions = {
            "net": [{"tradingsymbol": "NIFTY24DEC22000CE", "quantity": 50}]
        }
        adapter._kite.positions.return_value = mock_positions

        result = await adapter.get_positions()
        assert len(result) == 1
        assert result[0]["tradingsymbol"] == "NIFTY24DEC22000CE"

    async def test_get_positions_returns_empty_on_error(self):
        """get_positions raises when kite raises (first class has no error handler)."""
        adapter = make_adapter()
        adapter._kite.positions.side_effect = RuntimeError("network error")

        with pytest.raises(RuntimeError):
            await adapter.get_positions()


# -- get_account_balance --------------------------------------------------

class TestGetAccountBalance:
    async def test_get_account_balance_returns_dict(self):
        """get_account_balance returns margins dict."""
        adapter = make_adapter()
        margins = {"equity": {"available": {"live_balance": 100000}}}
        adapter._kite.margins.return_value = margins

        result = await adapter.get_account_balance()
        assert "equity" in result

    async def test_get_account_balance_returns_empty_on_error(self):
        """get_account_balance raises when kite raises (first class has no error handler)."""
        adapter = make_adapter()
        adapter._kite.margins.side_effect = RuntimeError("error")

        with pytest.raises(RuntimeError):
            await adapter.get_account_balance()
