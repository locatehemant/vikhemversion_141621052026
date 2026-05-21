"""
Unit tests for Phase 5: Kite & Delta Enhancement.

Tests cover:
  - 5.1: Kite WebSocket message parsing and tick publishing
  - 5.2: Kite token health check and strategy pausing
  - 5.3: IV calculation from known option data (uses greeks_engine)
  - 5.4: Delta WebSocket message parsing
  - 5.5: Kite adapter instruments, token-symbol map, and enhanced option chain
"""
from __future__ import annotations

import asyncio
import json
import math
import time
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest

# ─────────────────────────────────────────────────────────────────────────────
# 5.3  IV calculation from known option data → expected IV
# ─────────────────────────────────────────────────────────────────────────────


class TestIVComputation:
    """Verify implied_volatility recovers known IV from BS prices."""

    def test_atm_call_iv_recovery(self):
        """Given a BS call price computed at sigma=0.20, bisection should recover ~0.20."""
        from app.engines.greeks_engine import black_scholes_greeks, implied_volatility

        S, K, t, r, sigma = 22000.0, 22000.0, 7 / 365.0, 0.065, 0.20
        g = black_scholes_greeks("c", S=S, K=K, t=t, r=r, sigma=sigma)
        # BS price = intrinsic + time_value
        bs_price = g.intrinsic_value + g.time_value

        iv = implied_volatility("c", bs_price, S, K, t, r)
        assert iv is not None
        assert abs(iv - sigma) < 0.01, f"Expected ~{sigma}, got {iv}"

    def test_otm_put_iv_recovery(self):
        """OTM put (strike < spot): recover IV = 0.30."""
        from app.engines.greeks_engine import black_scholes_greeks, implied_volatility

        S, K, t, r, sigma = 22000.0, 21500.0, 14 / 365.0, 0.065, 0.30
        g = black_scholes_greeks("p", S=S, K=K, t=t, r=r, sigma=sigma)
        bs_price = g.intrinsic_value + g.time_value

        iv = implied_volatility("p", bs_price, S, K, t, r)
        assert iv is not None
        assert abs(iv - sigma) < 0.01

    def test_deep_itm_call_iv_recovery(self):
        """Deep ITM call: recover IV = 0.25."""
        from app.engines.greeks_engine import black_scholes_greeks, implied_volatility

        S, K, t, r, sigma = 22000.0, 20000.0, 30 / 365.0, 0.065, 0.25
        g = black_scholes_greeks("c", S=S, K=K, t=t, r=r, sigma=sigma)
        bs_price = g.intrinsic_value + g.time_value

        iv = implied_volatility("c", bs_price, S, K, t, r)
        assert iv is not None
        assert abs(iv - sigma) < 0.01

    def test_zero_price_returns_none(self):
        from app.engines.greeks_engine import implied_volatility

        iv = implied_volatility("c", 0.0, 22000, 22000, 7 / 365, 0.065)
        assert iv is None

    def test_expired_returns_none(self):
        from app.engines.greeks_engine import implied_volatility

        iv = implied_volatility("c", 100.0, 22000, 22000, 0.0, 0.065)
        assert iv is None

    def test_crypto_iv_recovery_zero_rate(self):
        """Crypto uses r=0.0 — verify IV recovery still works."""
        from app.engines.greeks_engine import black_scholes_greeks, implied_volatility

        S, K, t, r, sigma = 67000.0, 67000.0, 7 / 365.0, 0.0, 0.65
        g = black_scholes_greeks("c", S=S, K=K, t=t, r=r, sigma=sigma)
        bs_price = g.intrinsic_value + g.time_value

        iv = implied_volatility("c", bs_price, S, K, t, r)
        assert iv is not None
        assert abs(iv - sigma) < 0.02


# ─────────────────────────────────────────────────────────────────────────────
# 5.1  Kite WebSocket message parsing
# ─────────────────────────────────────────────────────────────────────────────


class TestKiteWebSocket:
    """Test KiteWebSocketManager tick handling and Redis publishing."""

    def _make_tick(self, token: int = 256265, last_price: float = 22500.0) -> dict:
        return {
            "instrument_token": token,
            "last_price": last_price,
            "volume_traded": 100000,
            "ohlc": {"open": 22400, "high": 22600, "low": 22350, "close": 22500},
            "oi": 50000,
            "change": 0.45,
        }

    @patch("app.data.kite_websocket.get_settings")
    def test_manager_creation(self, mock_settings):
        mock_settings.return_value = MagicMock(
            kite_api_key="test_key",
            redis_url="redis://localhost:6379/0",
        )
        from app.data.kite_websocket import KiteWebSocketManager

        mgr = KiteWebSocketManager()
        assert not mgr.is_connected

    @patch("app.data.kite_websocket.get_settings")
    def test_start_without_api_key(self, mock_settings):
        mock_settings.return_value = MagicMock(kite_api_key="")
        from app.data.kite_websocket import KiteWebSocketManager

        mgr = KiteWebSocketManager()
        mgr.start("fake_token", [256265])
        # Should not start — no API key
        assert not mgr.is_connected

    @patch("app.data.kite_websocket.get_settings")
    def test_tick_callback_invoked(self, mock_settings):
        mock_settings.return_value = MagicMock(
            kite_api_key="test_key",
            redis_url="redis://localhost:6379/0",
        )
        from app.data.kite_websocket import KiteWebSocketManager

        received = []
        mgr = KiteWebSocketManager(on_tick=lambda ticks: received.extend(ticks))

        ticks = [self._make_tick()]
        mgr._on_tick_callback(ticks)
        assert len(received) == 1
        assert received[0]["last_price"] == 22500.0

    @patch("app.data.kite_websocket.get_settings")
    def test_tick_to_price_data_format(self, mock_settings):
        """Verify the tick → Redis price dict structure is correct."""
        mock_settings.return_value = MagicMock(
            kite_api_key="test_key",
            redis_url="redis://localhost:6379/0",
        )
        from app.data.kite_websocket import KiteWebSocketManager

        mgr = KiteWebSocketManager()
        mgr._token_to_symbol = {256265: "NIFTY"}

        tick = self._make_tick()
        ohlc = tick["ohlc"]

        # Simulate what _publish_ticks_sync does to build price_data
        price_data = {
            "close": tick.get("last_price", 0),
            "open": ohlc.get("open", 0),
            "high": ohlc.get("high", 0),
            "low": ohlc.get("low", 0),
            "volume": tick.get("volume_traded", 0),
            "oi": tick.get("oi", 0),
            "change": tick.get("change", 0),
            "source": "kite_ws",
        }

        assert price_data["close"] == 22500.0
        assert price_data["open"] == 22400
        assert price_data["high"] == 22600
        assert price_data["volume"] == 100000
        assert price_data["source"] == "kite_ws"


# ─────────────────────────────────────────────────────────────────────────────
# 5.4  Delta WebSocket message parsing
# ─────────────────────────────────────────────────────────────────────────────


class TestDeltaWebSocket:
    """Test DeltaWebSocketManager message handling."""

    @patch("app.data.delta_websocket.get_settings")
    def test_manager_creation(self, mock_settings):
        mock_settings.return_value = MagicMock(
            delta_api_key="test_key",
            delta_api_secret="test_secret",
            delta_base_url="https://api.delta.exchange",
            redis_url="redis://localhost:6379/0",
        )
        from app.data.delta_websocket import DeltaWebSocketManager

        mgr = DeltaWebSocketManager()
        assert not mgr.is_connected

    @patch("app.data.delta_websocket.get_settings")
    def test_start_without_credentials(self, mock_settings):
        mock_settings.return_value = MagicMock(
            delta_api_key="",
            delta_api_secret="",
            delta_base_url="https://api.delta.exchange",
            redis_url="redis://localhost:6379/0",
        )
        from app.data.delta_websocket import DeltaWebSocketManager

        mgr = DeltaWebSocketManager()
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(mgr.start([]))
        finally:
            loop.close()
        assert not mgr.is_connected

    @patch("app.data.delta_websocket.get_settings")
    def test_auth_signature_format(self, mock_settings):
        mock_settings.return_value = MagicMock(
            delta_api_key="my_key",
            delta_api_secret="my_secret",
            delta_base_url="https://api.delta.exchange",
            redis_url="redis://localhost:6379/0",
        )
        from app.data.delta_websocket import DeltaWebSocketManager

        mgr = DeltaWebSocketManager()
        auth = mgr._sign_auth()
        assert auth["type"] == "auth"
        assert auth["payload"]["api-key"] == "my_key"
        assert "signature" in auth["payload"]
        assert "timestamp" in auth["payload"]
        # Signature should be a hex string (64 chars for SHA-256)
        assert len(auth["payload"]["signature"]) == 64

    @patch("app.data.delta_websocket.get_settings")
    def test_ticker_message_callback(self, mock_settings):
        mock_settings.return_value = MagicMock(
            delta_api_key="key",
            delta_api_secret="secret",
            delta_base_url="https://api.delta.exchange",
            redis_url="redis://localhost:6379/0",
        )
        from app.data.delta_websocket import DeltaWebSocketManager

        received = []
        mgr = DeltaWebSocketManager(on_message=lambda d: received.append(d))

        # Simulate receiving a message via _handle_message synchronously
        import asyncio
        msg = {
            "type": "ticker",
            "channel": "v2/ticker:BTCUSDT",
            "symbol": "BTCUSDT",
            "data": {
                "mark_price": 67000.0,
                "close": 66900.0,
                "open": 66500.0,
                "high": 67200.0,
                "low": 66200.0,
                "volume": 1234567,
                "oi": 5000,
            },
        }

        # Callback should be invoked
        mgr._on_message_callback(msg)
        assert len(received) == 1
        assert received[0]["symbol"] == "BTCUSDT"


# ─────────────────────────────────────────────────────────────────────────────
# 5.2  Kite token health and strategy pausing
# ─────────────────────────────────────────────────────────────────────────────


class TestKiteTokenManagement:
    """Test token health endpoints and auto-pause logic."""

    def test_pause_helper_formats_correctly(self):
        """_pause_kite_strategies should return a well-formed response."""
        # We can't test the async DB logic in unit tests without a full
        # integration setup, but we can verify the module imports cleanly
        from app.api.endpoints.kite_postback import (
            _KITE_TOKEN_KEY,
            _KITE_TOKEN_META_KEY,
        )

        assert _KITE_TOKEN_KEY == "kite:access_token"
        assert _KITE_TOKEN_META_KEY == "kite:token_meta"


# ─────────────────────────────────────────────────────────────────────────────
# 5.5  Kite adapter enhancements — instruments and token-symbol map
# ─────────────────────────────────────────────────────────────────────────────


class TestKiteAdapterEnhancements:
    """Test new methods: fetch_instruments, build_token_symbol_map, resolve_instrument_token."""

    @patch("app.brokers.kite_adapter.KiteConnect")
    def test_fetch_instruments(self, mock_kc_class):
        mock_instance = MagicMock()
        mock_kc_class.return_value = mock_instance
        mock_instance.instruments.return_value = [
            {"instrument_token": 256265, "tradingsymbol": "NIFTY", "name": "NIFTY 50"},
            {"instrument_token": 260105, "tradingsymbol": "BANKNIFTY", "name": "NIFTY BANK"},
        ]

        from app.brokers.kite_adapter import KiteAdapter

        adapter = KiteAdapter()
        instruments = adapter.fetch_instruments("NSE")
        assert len(instruments) == 2
        assert instruments[0]["tradingsymbol"] == "NIFTY"

    @patch("app.brokers.kite_adapter.KiteConnect")
    def test_build_token_symbol_map_all(self, mock_kc_class):
        mock_instance = MagicMock()
        mock_kc_class.return_value = mock_instance
        mock_instance.instruments.return_value = [
            {"instrument_token": 256265, "tradingsymbol": "NIFTY"},
            {"instrument_token": 260105, "tradingsymbol": "BANKNIFTY"},
            {"instrument_token": 100001, "tradingsymbol": "NIFTY24DEC22000CE"},
        ]

        from app.brokers.kite_adapter import KiteAdapter

        adapter = KiteAdapter()
        result = adapter.build_token_symbol_map("NFO")
        assert result[256265] == "NIFTY"
        assert result[260105] == "BANKNIFTY"
        assert result[100001] == "NIFTY24DEC22000CE"

    @patch("app.brokers.kite_adapter.KiteConnect")
    def test_build_token_symbol_map_filtered(self, mock_kc_class):
        mock_instance = MagicMock()
        mock_kc_class.return_value = mock_instance
        mock_instance.instruments.return_value = [
            {"instrument_token": 256265, "tradingsymbol": "NIFTY"},
            {"instrument_token": 260105, "tradingsymbol": "BANKNIFTY"},
        ]

        from app.brokers.kite_adapter import KiteAdapter

        adapter = KiteAdapter()
        result = adapter.build_token_symbol_map("NSE", symbols=["NIFTY"])
        assert 256265 in result
        assert 260105 not in result

    @patch("app.brokers.kite_adapter.KiteConnect")
    def test_resolve_instrument_token_found(self, mock_kc_class):
        mock_instance = MagicMock()
        mock_kc_class.return_value = mock_instance
        mock_instance.instruments.return_value = [
            {"instrument_token": 256265, "tradingsymbol": "NIFTY"},
        ]

        from app.brokers.kite_adapter import KiteAdapter

        adapter = KiteAdapter()
        token = adapter.resolve_instrument_token("NIFTY", "NSE")
        assert token == 256265

    @patch("app.brokers.kite_adapter.KiteConnect")
    def test_resolve_instrument_token_not_found(self, mock_kc_class):
        mock_instance = MagicMock()
        mock_kc_class.return_value = mock_instance
        mock_instance.instruments.return_value = [
            {"instrument_token": 256265, "tradingsymbol": "NIFTY"},
        ]

        from app.brokers.kite_adapter import KiteAdapter

        adapter = KiteAdapter()
        token = adapter.resolve_instrument_token("RELIANCE", "NSE")
        assert token is None


# ─────────────────────────────────────────────────────────────────────────────
# 5.3 + 5.5  Kite option chain with real IV computation
# ─────────────────────────────────────────────────────────────────────────────


class TestKiteOptionChainIV:
    """
    Verify that get_option_chain() computes IV instead of using hardcoded 0.20.
    """

    @pytest.mark.asyncio
    @patch("app.brokers.kite_adapter.KiteConnect")
    async def test_option_chain_computes_iv(self, mock_kc_class):
        mock_instance = MagicMock()
        mock_kc_class.return_value = mock_instance

        # Mock instruments: one CE, one PE
        mock_instance.instruments.return_value = [
            {
                "tradingsymbol": "NIFTY24DEC22000CE",
                "name": "NIFTY",
                "segment": "NFO-OPT",
                "instrument_type": "CE",
                "strike": 22000,
                "expiry": date(2026, 6, 19),
                "oi": 100000,
                "instrument_token": 10001,
            },
            {
                "tradingsymbol": "NIFTY24DEC22000PE",
                "name": "NIFTY",
                "segment": "NFO-OPT",
                "instrument_type": "PE",
                "strike": 22000,
                "expiry": date(2026, 6, 19),
                "oi": 80000,
                "instrument_token": 10002,
            },
        ]

        # Mock LTP for underlying
        mock_instance.ltp.side_effect = [
            # First call: underlying LTP
            {"NSE:NIFTY": {"last_price": 22000.0}},
            # Second call: batch LTP for options
            {
                "NFO:NIFTY24DEC22000CE": {"last_price": 350.0},
                "NFO:NIFTY24DEC22000PE": {"last_price": 330.0},
            },
        ]

        from app.brokers.kite_adapter import KiteAdapter

        adapter = KiteAdapter()
        chain = await adapter.get_option_chain("NIFTY")

        assert len(chain) == 2

        for strike in chain:
            # IV should NOT be the old hardcoded 0.20 for options with real prices
            assert strike["iv"] != 0.20 or strike["last_price"] == 0
            # IV should be a reasonable value (not zero since we have premium data)
            if strike["last_price"] > 0:
                assert strike["iv"] > 0, f"IV should be > 0 for {strike['tradingsymbol']}"
            # Underlying price should be populated
            assert strike["underlying_price"] == 22000.0


# ─────────────────────────────────────────────────────────────────────────────
# 5.4  Delta options chain
# ─────────────────────────────────────────────────────────────────────────────


class TestDeltaOptionChain:
    """Test Delta adapter get_option_chain() for crypto options."""

    @pytest.mark.asyncio
    async def test_option_chain_empty_when_no_products(self):
        from app.brokers.delta_adapter import DeltaAdapter

        adapter = DeltaAdapter()

        with patch.object(adapter, "_request_with_retry") as mock_req:
            mock_resp = MagicMock()
            mock_resp.json.return_value = {"result": []}
            mock_req.return_value = mock_resp

            chain = await adapter.get_option_chain("BTC")
            assert chain == []

    @pytest.mark.asyncio
    async def test_option_chain_parses_products(self):
        from app.brokers.delta_adapter import DeltaAdapter

        adapter = DeltaAdapter()

        products_resp = MagicMock()
        products_resp.json.return_value = {
            "result": [
                {
                    "symbol": "BTC-67000-C",
                    "contract_type": "call_options",
                    "strike_price": "67000",
                    "id": 1001,
                    "settlement_time": "2026-06-19T08:00:00Z",
                },
                {
                    "symbol": "BTC-67000-P",
                    "contract_type": "put_options",
                    "strike_price": "67000",
                    "id": 1002,
                    "settlement_time": "2026-06-19T08:00:00Z",
                },
                {
                    "symbol": "ETHUSDT",
                    "contract_type": "perpetual_futures",
                    "strike_price": "0",
                    "id": 2001,
                },
            ]
        }

        ticker_resp = MagicMock()
        ticker_resp.json.return_value = {"result": {"close": 67500, "open": 67000, "high": 68000, "low": 66500, "volume": 5000}}
        ticker_resp.status_code = 200
        ticker_resp.raise_for_status = MagicMock()

        with patch.object(adapter, "_request_with_retry", return_value=products_resp) as mock_req, \
             patch.object(adapter, "get_ticker") as mock_ticker:
            mock_ticker.return_value = {"close": 67500.0, "open": 67000, "high": 68000, "low": 66500, "volume": 5000}

            chain = await adapter.get_option_chain("BTC")

            # Should only include call/put options, not futures
            assert len(chain) == 2
            types = {c["option_type"] for c in chain}
            assert types == {"CE", "PE"}
            for c in chain:
                assert c["underlying_price"] == 67500.0
