"""
Unit tests for app.core.auth — TOTP generation, URI, verification, and encryption.
"""
from __future__ import annotations

import pyotp
import pytest

from app.core.auth import (
    generate_totp_secret,
    get_totp_uri,
    verify_totp,
    encrypt_totp_secret,
)
from app.core.security import encrypt_secret


# ── generate_totp_secret ──────────────────────────────────────────────────────

class TestGenerateTotpSecret:
    def test_returns_string(self):
        """generate_totp_secret returns a non-empty string."""
        secret = generate_totp_secret()
        assert isinstance(secret, str)
        assert len(secret) > 0

    def test_returns_valid_base32(self):
        """The secret is valid base32 (pyotp-compatible)."""
        secret = generate_totp_secret()
        # pyotp.TOTP should not raise on a valid base32 secret
        totp = pyotp.TOTP(secret)
        assert totp is not None

    def test_two_secrets_are_unique(self):
        """Each call produces a different secret."""
        s1 = generate_totp_secret()
        s2 = generate_totp_secret()
        assert s1 != s2

    def test_secret_minimum_length(self):
        """Base32 TOTP secret should be at least 16 characters."""
        secret = generate_totp_secret()
        assert len(secret) >= 16


# ── get_totp_uri ──────────────────────────────────────────────────────────────

class TestGetTotpUri:
    def test_uri_starts_with_otpauth(self):
        """get_totp_uri returns an otpauth:// URI."""
        secret = generate_totp_secret()
        uri = get_totp_uri(secret, "testuser")
        assert uri.startswith("otpauth://totp/")

    def test_uri_contains_username(self):
        """URI contains the username."""
        secret = generate_totp_secret()
        uri = get_totp_uri(secret, "alice")
        assert "alice" in uri

    def test_uri_contains_default_issuer(self):
        """URI contains the default issuer 'TradingBot'."""
        secret = generate_totp_secret()
        uri = get_totp_uri(secret, "alice")
        assert "TradingBot" in uri

    def test_uri_contains_custom_issuer(self):
        """URI contains a custom issuer when specified."""
        secret = generate_totp_secret()
        uri = get_totp_uri(secret, "bob", issuer="MyApp")
        assert "MyApp" in uri


# ── verify_totp ───────────────────────────────────────────────────────────────

class TestVerifyTotp:
    def test_valid_code_returns_true(self):
        """verify_totp returns True for the current valid code."""
        secret = generate_totp_secret()
        encrypted = encrypt_secret(secret)
        totp = pyotp.TOTP(secret)
        code = totp.now()
        assert verify_totp(encrypted, code) is True

    def test_wrong_code_returns_false(self):
        """verify_totp returns False for an incorrect code."""
        secret = generate_totp_secret()
        encrypted = encrypt_secret(secret)
        assert verify_totp(encrypted, "000000") is False

    def test_empty_code_returns_false(self):
        """verify_totp returns False for an empty code string."""
        secret = generate_totp_secret()
        encrypted = encrypt_secret(secret)
        assert verify_totp(encrypted, "") is False


# ── encrypt_totp_secret ───────────────────────────────────────────────────────

class TestEncryptTotpSecret:
    def test_returns_encrypted_string(self):
        """encrypt_totp_secret returns a non-empty string different from the input."""
        secret = generate_totp_secret()
        encrypted = encrypt_totp_secret(secret)
        assert isinstance(encrypted, str)
        assert encrypted != secret

    def test_encrypted_value_can_be_verified(self):
        """A secret encrypted via encrypt_totp_secret can be verified in verify_totp."""
        secret = generate_totp_secret()
        encrypted = encrypt_totp_secret(secret)
        totp = pyotp.TOTP(secret)
        code = totp.now()
        assert verify_totp(encrypted, code) is True
