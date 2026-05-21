"""
Unit tests for app.engines.paper_trading:
  - PaperWallet: debit, credit, charge_commission, reset, __post_init__
  - PaperTradingEngine: submit_market_order, close_position, get_open_positions, get_order
"""
from __future__ import annotations

import pytest

from app.engines.paper_trading import (
    DEFAULT_COMMISSION_PCT,
    DEFAULT_SLIPPAGE_PCT,
    PaperOrder,
    PaperTradingEngine,
    PaperWallet,
)


# ── PaperWallet ───────────────────────────────────────────────────────────────

class TestPaperWalletInit:
    def test_balance_defaults_to_initial(self):
        """When no explicit balance is given, balance equals initial_balance."""
        wallet = PaperWallet(user_id="u1", initial_balance=10_000.0)
        assert wallet.balance == 10_000.0

    def test_explicit_balance_zero_is_preserved(self):
        """Providing balance=0.0 explicitly preserves it (not overwritten by sentinel logic)."""
        wallet = PaperWallet(user_id="u1", initial_balance=10_000.0, balance=0.0)
        assert wallet.balance == 0.0

    def test_realized_pnl_starts_at_zero(self):
        """realized_pnl starts at 0.0."""
        wallet = PaperWallet(user_id="u1", initial_balance=5_000.0)
        assert wallet.realized_pnl == 0.0

    def test_total_commission_starts_at_zero(self):
        """total_commission_paid starts at 0.0."""
        wallet = PaperWallet(user_id="u1", initial_balance=5_000.0)
        assert wallet.total_commission_paid == 0.0


class TestPaperWalletDebit:
    def test_debit_reduces_balance(self):
        """Debiting an amount reduces balance by that amount."""
        wallet = PaperWallet(user_id="u1", initial_balance=1_000.0)
        result = wallet.debit(200.0)
        assert result is True
        assert wallet.balance == 800.0

    def test_debit_returns_false_on_insufficient_funds(self):
        """Debiting more than balance returns False and leaves balance unchanged."""
        wallet = PaperWallet(user_id="u1", initial_balance=100.0)
        result = wallet.debit(200.0)
        assert result is False
        assert wallet.balance == 100.0

    def test_debit_exact_balance_succeeds(self):
        """Debiting exactly the full balance returns True and leaves balance=0."""
        wallet = PaperWallet(user_id="u1", initial_balance=500.0)
        result = wallet.debit(500.0)
        assert result is True
        assert wallet.balance == 0.0

    def test_debit_zero_succeeds(self):
        """Debiting zero is valid and does not change balance."""
        wallet = PaperWallet(user_id="u1", initial_balance=500.0)
        result = wallet.debit(0.0)
        assert result is True
        assert wallet.balance == 500.0

    def test_debit_negative_raises(self):
        """Debiting a negative amount raises ValueError."""
        wallet = PaperWallet(user_id="u1", initial_balance=500.0)
        with pytest.raises(ValueError, match="non-negative"):
            wallet.debit(-10.0)


class TestPaperWalletCredit:
    def test_credit_increases_balance(self):
        """Crediting increases balance by the specified amount."""
        wallet = PaperWallet(user_id="u1", initial_balance=500.0)
        wallet.credit(100.0)
        assert wallet.balance == 600.0

    def test_credit_increases_realized_pnl(self):
        """Crediting increases realized_pnl."""
        wallet = PaperWallet(user_id="u1", initial_balance=500.0)
        wallet.credit(50.0)
        assert wallet.realized_pnl == 50.0

    def test_credit_negative_raises(self):
        """Crediting a negative amount raises ValueError."""
        wallet = PaperWallet(user_id="u1", initial_balance=500.0)
        with pytest.raises(ValueError, match="non-negative"):
            wallet.credit(-5.0)


class TestPaperWalletChargeCommission:
    def test_commission_reduces_balance(self):
        """Charging commission reduces balance."""
        wallet = PaperWallet(user_id="u1", initial_balance=1_000.0)
        wallet.charge_commission(10.0)
        assert wallet.balance == 990.0

    def test_commission_tracked_separately(self):
        """Commission is tracked in total_commission_paid (does not affect realized_pnl)."""
        wallet = PaperWallet(user_id="u1", initial_balance=1_000.0)
        wallet.charge_commission(5.0)
        assert wallet.total_commission_paid == 5.0
        assert wallet.realized_pnl == 0.0

    def test_negative_commission_raises(self):
        """Negative commission raises ValueError."""
        wallet = PaperWallet(user_id="u1", initial_balance=1_000.0)
        with pytest.raises(ValueError):
            wallet.charge_commission(-1.0)


class TestPaperWalletReset:
    def test_reset_restores_initial_balance(self):
        """reset() restores balance to initial_balance."""
        wallet = PaperWallet(user_id="u1", initial_balance=1_000.0)
        wallet.debit(300.0)
        wallet.reset()
        assert wallet.balance == 1_000.0

    def test_reset_clears_realized_pnl(self):
        """reset() clears realized_pnl to 0.0."""
        wallet = PaperWallet(user_id="u1", initial_balance=1_000.0)
        wallet.credit(200.0)
        wallet.reset()
        assert wallet.realized_pnl == 0.0

    def test_reset_clears_commission(self):
        """reset() clears total_commission_paid to 0.0."""
        wallet = PaperWallet(user_id="u1", initial_balance=1_000.0)
        wallet.charge_commission(15.0)
        wallet.reset()
        assert wallet.total_commission_paid == 0.0


# ── PaperTradingEngine ────────────────────────────────────────────────────────

def make_engine(initial_balance: float = 100_000.0) -> PaperTradingEngine:
    wallet = PaperWallet(user_id="test-user", initial_balance=initial_balance)
    return PaperTradingEngine(wallet)


class TestPaperTradingEngineMarketOrder:
    def test_long_order_filled(self):
        """Market buy order returns a filled PaperOrder."""
        # 10 units * 22_000 = 220_000 cost; use 500_000 balance
        engine = make_engine(initial_balance=500_000.0)
        order = engine.submit_market_order("NIFTY", "long", 10, 22_000.0)
        assert order.status == "filled"
        assert order.direction == "long"
        assert order.quantity == 10

    def test_short_order_filled(self):
        """Market sell/short order returns a filled PaperOrder."""
        # 5 units * 22_000 = 110_000 cost; use 200_000 balance
        engine = make_engine(initial_balance=200_000.0)
        order = engine.submit_market_order("NIFTY", "short", 5, 22_000.0)
        assert order.status == "filled"
        assert order.direction == "short"

    def test_fill_price_includes_slippage_for_long(self):
        """Long fill price is above the current price (slippage)."""
        engine = make_engine()
        price = 1000.0
        order = engine.submit_market_order("NIFTY", "long", 1, price)
        assert order.fill_price > price

    def test_fill_price_below_market_for_short(self):
        """Short fill price is below the current price (slippage)."""
        engine = make_engine()
        price = 1000.0
        order = engine.submit_market_order("NIFTY", "short", 1, price)
        assert order.fill_price < price

    def test_order_rejected_on_insufficient_funds(self):
        """Order is rejected when wallet balance is insufficient."""
        engine = make_engine(initial_balance=100.0)
        order = engine.submit_market_order("NIFTY", "long", 1000, 22_000.0)
        assert order.status == "rejected"

    def test_wallet_debited_on_fill(self):
        """Wallet balance decreases after a filled order."""
        engine = make_engine(initial_balance=100_000.0)
        before = engine._wallet.balance
        engine.submit_market_order("NIFTY", "long", 1, 1000.0)
        assert engine._wallet.balance < before

    def test_order_stored_in_engine(self):
        """Filled order is retrievable via get_order."""
        engine = make_engine()
        order = engine.submit_market_order("NIFTY", "long", 10, 22_000.0)
        retrieved = engine.get_order(order.id)
        assert retrieved is not None
        assert retrieved.id == order.id

    def test_slippage_field_set(self):
        """PaperOrder.slippage is set to a positive value for long orders."""
        engine = make_engine()
        order = engine.submit_market_order("NIFTY", "long", 1, 1000.0)
        assert order.slippage > 0


class TestPaperTradingEngineClosePosition:
    def test_close_long_position_returns_order(self):
        """Closing a long position returns a filled order."""
        engine = make_engine(initial_balance=500_000.0)
        engine.submit_market_order("NIFTY", "long", 10, 22_000.0)
        close_order = engine.close_position("NIFTY", 22_500.0)
        assert close_order is not None
        assert close_order.status == "filled"

    def test_close_nonexistent_position_returns_none(self):
        """Closing a position that was never opened returns None."""
        engine = make_engine()
        result = engine.close_position("UNKNOWN", 1000.0)
        assert result is None

    def test_profitable_long_credits_wallet(self):
        """Closing a profitable long position credits the wallet."""
        engine = make_engine(initial_balance=500_000.0)
        entry_price = 1_000.0
        engine.submit_market_order("NIFTY", "long", 10, entry_price)
        balance_after_buy = engine._wallet.balance
        engine.close_position("NIFTY", 1_100.0)  # Exit 10% higher
        # After profitable close, wallet should be higher than after buy
        assert engine._wallet.balance > balance_after_buy

    def test_get_open_positions_empty_initially(self):
        """No open positions initially."""
        engine = make_engine()
        positions = engine.get_open_positions()
        assert positions == {}

    def test_get_open_positions_populated_after_buy(self):
        """An open position appears after submitting a market order."""
        engine = make_engine()
        engine.submit_market_order("BTCUSDT", "long", 1, 50_000.0)
        positions = engine.get_open_positions()
        assert "BTCUSDT" in positions

    def test_get_order_returns_none_for_unknown_id(self):
        """get_order returns None for an unknown order id."""
        engine = make_engine()
        assert engine.get_order("nonexistent-id") is None
