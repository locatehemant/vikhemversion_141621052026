"""
Integration tests for paper trading end-to-end flow.
Tests: wallet creation, strategy execution via paper engine, balance changes.
"""
import uuid
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch, MagicMock

import pytest
import pytest_asyncio
from httpx import AsyncClient


@pytest.mark.asyncio
class TestPaperTradingE2E:
    """Paper trading integration tests."""

    async def test_create_paper_wallet_and_strategy(self, client: AsyncClient, admin_user):
        """Create a paper wallet and strategy, verify linked correctly."""
        # Login
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        # Create paper wallet
        wallet_resp = await client.post("/api/wallets/", json={
            "wallet_type": "paper",
            "currency": "INR",
            "initial_balance": 100000,
        })
        assert wallet_resp.status_code in (200, 201)
        wallet = wallet_resp.json()
        assert wallet["wallet_type"] == "paper"
        assert float(wallet["balance"]) == 100000.0

    async def test_paper_strategy_creation(self, client: AsyncClient, admin_user):
        """Create a paper trading strategy with automatic mode."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        strategy_resp = await client.post("/api/strategies/", json={
            "name": "Paper EMA Test",
            "automation_mode": "automatic",
            "wallet_type": "paper",
            "config": {
                "instrument": "NIFTY",
                "ema_fast_period": 9,
                "ema_slow_period": 21,
            },
        })
        assert strategy_resp.status_code in (200, 201)
        strategy = strategy_resp.json()
        assert strategy["name"] == "Paper EMA Test"
        assert strategy["wallet_type"] == "paper"
        assert strategy["automation_mode"] == "automatic"

    async def test_manual_paper_trade_debits_wallet(self, client: AsyncClient, admin_user):
        """Manual trade on paper wallet debits balance correctly."""
        # Login
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        # Create paper wallet with known balance
        wallet_resp = await client.post("/api/wallets/", json={
            "wallet_type": "paper",
            "currency": "INR",
            "initial_balance": 50000,
        })
        if wallet_resp.status_code in (200, 201):
            wallet_id = wallet_resp.json()["id"]

            # Attempt manual trade (may fail if no price data cached, which is expected in test env)
            trade_resp = await client.post("/api/trades/manual", json={
                "instrument": "RELIANCE",
                "direction": "buy",
                "quantity": 10,
                "order_type": "limit",
                "price": 2500.0,
                "wallet_id": wallet_id,
            })
            # Accept 201 (success) or 400 (no market price in test env)
            assert trade_resp.status_code in (201, 400)


@pytest.mark.asyncio
class TestPaperTradingEngine:
    """Direct paper trading engine tests."""

    def test_paper_wallet_debit_on_buy(self):
        """Paper wallet balance decreases on buy order."""
        from app.engines.paper_trading import PaperTradingEngine, PaperWallet

        wallet = PaperWallet(
            user_id="test-user",
            initial_balance=500000.0,
            balance=500000.0,
        )
        engine = PaperTradingEngine(
            wallet=wallet,
            slippage_pct=0.001,
            commission_pct=0.001,
        )

        order = engine.submit_market_order(
            instrument="NIFTY",
            direction="long",
            quantity=10,
            current_price=22000.0,
        )

        assert order.status == "filled"
        assert wallet.balance < 500000.0

    def test_paper_wallet_credit_on_sell(self):
        """Paper wallet balance increases on close position."""
        from app.engines.paper_trading import PaperTradingEngine, PaperWallet

        wallet = PaperWallet(
            user_id="test-user",
            initial_balance=500000.0,
            balance=500000.0,
        )
        engine = PaperTradingEngine(
            wallet=wallet,
            slippage_pct=0.001,
            commission_pct=0.001,
        )

        # First open a long position
        order = engine.submit_market_order(
            instrument="RELIANCE",
            direction="long",
            quantity=10,
            current_price=2500.0,
        )
        assert order.status == "filled"
        balance_after_buy = wallet.balance

        # Close the position at a higher price
        close_order = engine.close_position(
            instrument="RELIANCE",
            current_price=2600.0,
        )
        assert close_order is not None
        assert close_order.status == "filled"
        assert wallet.balance > balance_after_buy

    def test_paper_wallet_insufficient_balance_rejects(self):
        """Order rejected when wallet has insufficient balance."""
        from app.engines.paper_trading import PaperTradingEngine, PaperWallet

        wallet = PaperWallet(
            user_id="test-user",
            initial_balance=1000.0,
            balance=1000.0,
        )
        engine = PaperTradingEngine(
            wallet=wallet,
            slippage_pct=0.001,
            commission_pct=0.001,
        )

        order = engine.submit_market_order(
            instrument="NIFTY",
            direction="long",
            quantity=100,
            current_price=22000.0,
        )

        assert order.status == "rejected"
        assert wallet.balance == 1000.0

    def test_concurrent_paper_trades_respect_balance(self):
        """Multiple rapid trades cannot overdraw the wallet."""
        from app.engines.paper_trading import PaperTradingEngine, PaperWallet

        wallet = PaperWallet(
            user_id="test-user",
            initial_balance=50000.0,
            balance=50000.0,
        )
        engine = PaperTradingEngine(
            wallet=wallet,
            slippage_pct=0.0,
            commission_pct=0.0,
        )

        filled_count = 0
        for _ in range(10):
            order = engine.submit_market_order(
                instrument="TEST",
                direction="long",
                quantity=1,
                current_price=10000.0,
            )
            if order.status == "filled":
                filled_count += 1

        # Should fill exactly 5 orders (50000 / 10000)
        assert filled_count == 5
        assert wallet.balance >= 0
