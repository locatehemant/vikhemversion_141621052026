"""
Unit tests for app.schemas — Pydantic validators for UserCreate, StrategyCreate,
KillRequest, and other schema classes.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.schemas import (
    UserCreate,
    UserRead,
    LoginRequest,
    TokenResponse,
    TOTPSetupResponse,
    TOTPConfirmRequest,
    StrategyCreate,
    StrategyToggle,
    KillRequest,
    KiteCallbackRequest,
)


# ── UserCreate validators ─────────────────────────────────────────────────────

class TestUserCreateUsernameValidator:
    def _valid_payload(self, username="alice_01"):
        return {
            "username": username,
            "email": "alice@example.com",
            "password": "SecurePass1!",
        }

    def test_valid_username_accepted(self):
        """Alphanumeric username with underscores/hyphens is accepted."""
        u = UserCreate(**self._valid_payload("alice_01-test"))
        assert u.username == "alice_01-test"

    def test_username_with_special_chars_rejected(self):
        """Username containing spaces or special chars is rejected."""
        with pytest.raises(ValidationError, match="Username may only contain"):
            UserCreate(**self._valid_payload("alice@bad"))

    def test_username_too_short_rejected(self):
        """Username shorter than 3 characters is rejected."""
        with pytest.raises(ValidationError):
            UserCreate(**self._valid_payload("ab"))

    def test_username_too_long_rejected(self):
        """Username longer than 50 characters is rejected."""
        with pytest.raises(ValidationError):
            UserCreate(**self._valid_payload("a" * 51))

    def test_username_with_dot_rejected(self):
        """Username with a period is rejected (not in allowed set)."""
        with pytest.raises(ValidationError, match="Username may only contain"):
            UserCreate(**self._valid_payload("alice.bob"))


class TestUserCreatePasswordValidator:
    def _payload(self, password):
        return {"username": "alice01", "email": "alice@example.com", "password": password}

    def test_strong_password_accepted(self):
        """Password with upper, lower, digit, special is accepted."""
        u = UserCreate(**self._payload("StrongPass1!"))
        assert u.password == "StrongPass1!"

    def test_password_missing_uppercase_rejected(self):
        """Password without uppercase letter is rejected."""
        with pytest.raises(ValidationError, match="uppercase"):
            UserCreate(**self._payload("nouppercase1!"))

    def test_password_missing_lowercase_rejected(self):
        """Password without lowercase letter is rejected."""
        with pytest.raises(ValidationError, match="lowercase"):
            UserCreate(**self._payload("NOLOWERCASE1!"))

    def test_password_missing_digit_rejected(self):
        """Password without a digit is rejected."""
        with pytest.raises(ValidationError, match="digit"):
            UserCreate(**self._payload("NoDigitHere!!"))

    def test_password_missing_special_char_rejected(self):
        """Password without a special character is rejected."""
        with pytest.raises(ValidationError, match="special"):
            UserCreate(**self._payload("NoSpecialChar1"))

    def test_password_too_short_rejected(self):
        """Password shorter than 12 characters is rejected."""
        with pytest.raises(ValidationError):
            UserCreate(**self._payload("Short1!"))

    def test_password_too_long_rejected(self):
        """Password longer than 128 characters is rejected."""
        with pytest.raises(ValidationError):
            UserCreate(**self._payload("A" * 100 + "a1!" + "x" * 30))

    def test_valid_complex_password_accepted(self):
        """A 20-char password meeting all requirements is accepted."""
        u = UserCreate(**self._payload("MyS3cur3P@ssw0rd!2024"))
        assert len(u.password) >= 12


# ── StrategyCreate validators ─────────────────────────────────────────────────

class TestStrategyCreate:
    def _base(self, **kwargs):
        return {"name": "Test Strategy", **kwargs}

    def test_valid_strategy_accepted(self):
        """Valid strategy with all defaults is accepted."""
        s = StrategyCreate(**self._base())
        assert s.name == "Test Strategy"
        assert s.broker_type == "auto"

    def test_broker_type_kite_accepted(self):
        """broker_type='kite' is a valid choice."""
        s = StrategyCreate(**self._base(broker_type="kite"))
        assert s.broker_type == "kite"

    def test_broker_type_delta_accepted(self):
        """broker_type='delta' is a valid choice."""
        s = StrategyCreate(**self._base(broker_type="delta"))
        assert s.broker_type == "delta"

    def test_broker_type_invalid_rejected(self):
        """broker_type='binance' is not a valid Literal choice."""
        with pytest.raises(ValidationError):
            StrategyCreate(**self._base(broker_type="binance"))

    def test_name_empty_rejected(self):
        """Empty strategy name is rejected."""
        with pytest.raises(ValidationError):
            StrategyCreate(name="")

    def test_config_too_large_rejected(self):
        """Config whose JSON serialization exceeds 64 KB is rejected."""
        # StrategyCreate.config has max_length=50 (key limit)
        # To hit the 64KB size guard use a small number of keys with huge values
        huge_config = {f"k{i}": "x" * 14_000 for i in range(5)}  # ~70 KB
        with pytest.raises(ValidationError):
            StrategyCreate(**self._base(config=huge_config))

    def test_valid_config_accepted(self):
        """A small config dict is accepted without error."""
        s = StrategyCreate(**self._base(config={"fast_period": 9, "slow_period": 21}))
        assert s.config["fast_period"] == 9

    def test_automation_mode_defaults_to_semi_auto(self):
        """Default automation_mode is 'semi_auto'."""
        s = StrategyCreate(**self._base())
        assert s.automation_mode == "semi_auto"

    def test_wallet_type_defaults_to_paper(self):
        """Default wallet_type is 'paper'."""
        s = StrategyCreate(**self._base())
        assert s.wallet_type == "paper"


# ── KillRequest validators ────────────────────────────────────────────────────

class TestKillRequest:
    def test_global_scope_no_instrument_required(self):
        """KillRequest with scope='global' does not require instrument."""
        req = KillRequest(scope="global")
        assert req.scope == "global"
        assert req.instrument is None

    def test_instrument_scope_requires_instrument(self):
        """KillRequest scope='instrument' with explicit instrument=None raises."""
        # Pydantic v2 only runs field_validator when the value is explicitly passed
        with pytest.raises(ValidationError, match="instrument"):
            KillRequest(scope="instrument", instrument=None)

    def test_instrument_scope_with_instrument_accepted(self):
        """KillRequest with scope='instrument' and instrument provided is valid."""
        req = KillRequest(scope="instrument", instrument="NIFTY")
        assert req.instrument == "NIFTY"

    def test_trade_scope_requires_trade_id(self):
        """KillRequest scope='trade' with explicit trade_id=None raises."""
        with pytest.raises(ValidationError, match="trade_id"):
            KillRequest(scope="trade", trade_id=None)

    def test_trade_scope_with_string_trade_id_accepted(self):
        """KillRequest with scope='trade' and a string trade_id is valid."""
        trade_id = str(uuid.uuid4())
        req = KillRequest(scope="trade", trade_id=trade_id)
        assert req.trade_id == trade_id

    def test_invalid_scope_rejected(self):
        """KillRequest with an unknown scope value is rejected."""
        with pytest.raises(ValidationError):
            KillRequest(scope="unknown")


# ── LoginRequest ──────────────────────────────────────────────────────────────

class TestLoginRequest:
    def test_valid_login_request(self):
        """LoginRequest accepts username and password."""
        req = LoginRequest(username="alice", password="secret")
        assert req.username == "alice"

    def test_totp_code_optional(self):
        """totp_code defaults to None."""
        req = LoginRequest(username="bob", password="pass")
        assert req.totp_code is None

    def test_totp_code_can_be_set(self):
        """totp_code can be set to a string."""
        req = LoginRequest(username="bob", password="pass", totp_code="123456")
        assert req.totp_code == "123456"


# ── TOTPConfirmRequest ────────────────────────────────────────────────────────

class TestTOTPConfirmRequest:
    def test_valid_request(self):
        """TOTPConfirmRequest accepts totp_code and current_password."""
        req = TOTPConfirmRequest(totp_code="123456", current_password="OldPass1!")
        assert req.totp_code == "123456"
        assert req.current_password == "OldPass1!"


# ── StrategyToggle ────────────────────────────────────────────────────────────

class TestStrategyToggle:
    def test_activate(self):
        """StrategyToggle with is_active=True is valid."""
        t = StrategyToggle(is_active=True)
        assert t.is_active is True

    def test_deactivate(self):
        """StrategyToggle with is_active=False is valid."""
        t = StrategyToggle(is_active=False)
        assert t.is_active is False


# ── KiteCallbackRequest ───────────────────────────────────────────────────────

class TestKiteCallbackRequest:
    def test_valid_request(self):
        """KiteCallbackRequest accepts a request_token string."""
        req = KiteCallbackRequest(request_token="abc123")
        assert req.request_token == "abc123"
