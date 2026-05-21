"""Unit tests for wallet endpoint schemas and validation."""
import uuid
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.schemas import WalletCreate, WalletRead, WalletUpdate


# ── WalletCreate ──────────────────────────────────────────────────────────────


def test_wallet_create_defaults():
    w = WalletCreate()
    assert w.wallet_type == "paper"
    assert w.currency == "INR"
    assert w.initial_balance == 0
    assert w.portfolio_id is None


def test_wallet_create_real_type():
    w = WalletCreate(wallet_type="real", currency="usd", initial_balance=5000)
    assert w.wallet_type == "real"
    assert w.currency == "USD"  # uppercased
    assert w.initial_balance == 5000


def test_wallet_create_negative_balance():
    with pytest.raises(Exception):
        WalletCreate(initial_balance=-100)


def test_wallet_create_zero_balance():
    w = WalletCreate(initial_balance=0)
    assert w.initial_balance == 0


def test_wallet_create_large_balance():
    w = WalletCreate(initial_balance=Decimal("99999999.9999"))
    assert w.initial_balance == Decimal("99999999.9999")


def test_wallet_create_with_portfolio_id():
    pid = uuid.uuid4()
    w = WalletCreate(portfolio_id=pid)
    assert w.portfolio_id == pid


def test_wallet_create_currency_lowercase():
    w = WalletCreate(currency="eur")
    assert w.currency == "EUR"


# ── WalletRead ────────────────────────────────────────────────────────────────


def test_wallet_read_from_attributes():
    mock = MagicMock()
    mock.id = uuid.uuid4()
    mock.name = "Paper Wallet"
    mock.wallet_type = "paper"
    mock.currency = "INR"
    mock.balance = Decimal("10000.00")
    mock.initial_balance = Decimal("10000.00")
    mock.portfolio_id = None
    r = WalletRead.model_validate(mock)
    assert r.wallet_type == "paper"
    assert r.balance == Decimal("10000.00")
    assert r.portfolio_id is None


def test_wallet_read_with_portfolio():
    mock = MagicMock()
    mock.id = uuid.uuid4()
    mock.name = "Real Wallet"
    mock.wallet_type = "real"
    mock.currency = "USD"
    mock.balance = Decimal("5000.00")
    mock.initial_balance = Decimal("10000.00")
    mock.portfolio_id = uuid.uuid4()
    r = WalletRead.model_validate(mock)
    assert r.portfolio_id is not None


# ── WalletUpdate ──────────────────────────────────────────────────────────────


def test_wallet_update_balance_only():
    u = WalletUpdate(balance=5000)
    assert u.balance == 5000
    assert u.initial_balance is None


def test_wallet_update_initial_balance_only():
    u = WalletUpdate(initial_balance=10000)
    assert u.initial_balance == 10000
    assert u.balance is None


def test_wallet_update_negative_balance():
    with pytest.raises(Exception):
        WalletUpdate(balance=-1)


def test_wallet_update_negative_initial_balance():
    with pytest.raises(Exception):
        WalletUpdate(initial_balance=-1)


def test_wallet_update_zero_balance():
    u = WalletUpdate(balance=0)
    assert u.balance == 0


def test_wallet_update_empty():
    u = WalletUpdate()
    assert u.balance is None
    assert u.initial_balance is None


def test_wallet_update_both():
    u = WalletUpdate(balance=3000, initial_balance=5000)
    assert u.balance == 3000
    assert u.initial_balance == 5000
