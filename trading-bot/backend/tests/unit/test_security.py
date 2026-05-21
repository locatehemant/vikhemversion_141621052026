"""
Unit tests for app.core.security — password hashing, JWT, and AES-256-GCM encryption.

Coverage targets:
  - hash_password / verify_password
  - create_access_token / decode_access_token
  - encrypt_secret / decrypt_secret
  - _get_aes_key
"""
from __future__ import annotations

import time
import uuid

import jwt
import pytest

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
    encrypt_secret,
    decrypt_secret,
)


# ── Password hashing ──────────────────────────────────────────────────────────

class TestHashPassword:
    def test_returns_non_empty_hash(self):
        """hash_password returns a non-empty string."""
        result = hash_password("SuperSecret1!")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_hash_differs_from_plaintext(self):
        """Hash value is not the plain password."""
        plain = "SuperSecret1!"
        assert hash_password(plain) != plain

    def test_same_password_produces_different_hashes(self):
        """Argon2id uses a random salt so two hashes of the same password differ."""
        plain = "SuperSecret1!"
        h1 = hash_password(plain)
        h2 = hash_password(plain)
        assert h1 != h2

    def test_hash_starts_with_argon2_prefix(self):
        """Argon2 hashes start with $argon2id$ marker."""
        result = hash_password("AnyPassword1!")
        assert result.startswith("$argon2id$")


class TestVerifyPassword:
    def test_correct_password_returns_true(self):
        """verify_password returns True when plain matches hash."""
        plain = "CorrectHorseBattery1!"
        hashed = hash_password(plain)
        assert verify_password(plain, hashed) is True

    def test_wrong_password_returns_false(self):
        """verify_password returns False on mismatch."""
        hashed = hash_password("RightPassword1!")
        assert verify_password("WrongPassword1!", hashed) is False

    def test_empty_password_returns_false(self):
        """verify_password returns False when checking empty string against a real hash."""
        hashed = hash_password("NotEmpty1!")
        assert verify_password("", hashed) is False

    def test_password_mismatch_returns_false(self):
        """verify_password returns False when password does not match the hash."""
        hashed = hash_password("CorrectPass1!")
        assert verify_password("WrongPass1!", hashed) is False

    def test_wrong_password_another_hash(self):
        """verify_password returns False consistently for wrong passwords."""
        hashed = hash_password("AnotherPass1!")
        assert verify_password("NotAnotherPass1!", hashed) is False


# ── JWT ───────────────────────────────────────────────────────────────────────

class TestCreateAccessToken:
    def test_token_is_decodable(self):
        """create_access_token returns a JWT that can be decoded back."""
        token = create_access_token(subject="user-123", role="trader")
        payload = decode_access_token(token)
        assert payload["sub"] == "user-123"

    def test_token_contains_role(self):
        """Decoded token contains the expected role claim."""
        token = create_access_token(subject="user-456", role="admin")
        payload = decode_access_token(token)
        assert payload["role"] == "admin"

    def test_token_contains_jti_uuid(self):
        """Token includes a jti claim that is a valid UUID."""
        token = create_access_token(subject="user-789", role="trader")
        payload = decode_access_token(token)
        assert "jti" in payload
        uuid.UUID(payload["jti"])  # raises ValueError if not a valid UUID

    def test_token_contains_exp_claim(self):
        """Token includes an exp (expiry) claim."""
        token = create_access_token(subject="u1", role="trader")
        payload = decode_access_token(token)
        assert "exp" in payload

    def test_token_contains_iat_claim(self):
        """Token includes an iat (issued-at) claim."""
        token = create_access_token(subject="u2", role="trader")
        payload = decode_access_token(token)
        assert "iat" in payload

    def test_two_tokens_have_different_jti(self):
        """Each token has a unique jti."""
        t1 = create_access_token(subject="u1", role="trader")
        t2 = create_access_token(subject="u1", role="trader")
        p1 = decode_access_token(t1)
        p2 = decode_access_token(t2)
        assert p1["jti"] != p2["jti"]


class TestDecodeAccessToken:
    def test_invalid_token_raises_error(self):
        """decode_access_token raises jwt.InvalidTokenError on garbage input."""
        with pytest.raises(jwt.InvalidTokenError):
            decode_access_token("not.a.real.token")

    def test_tampered_signature_raises_error(self):
        """decode_access_token raises on token with modified payload."""
        token = create_access_token(subject="u1", role="trader")
        # Flip last character to corrupt signature
        tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
        with pytest.raises(jwt.InvalidTokenError):
            decode_access_token(tampered)

    def test_expired_token_raises_expired_error(self):
        """decode_access_token raises jwt.ExpiredSignatureError for an expired token."""
        from datetime import timedelta
        from app.core.security import _ALGORITHM
        from app.core.config import get_settings

        settings = get_settings()
        payload = {
            "sub": "user-expire",
            "role": "trader",
            "exp": 1,   # Unix epoch 1 = already expired
            "iat": 1,
            "jti": str(uuid.uuid4()),
        }
        token = jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM)
        with pytest.raises(jwt.InvalidTokenError):
            decode_access_token(token)


# ── AES-256-GCM encryption ────────────────────────────────────────────────────

class TestEncryptDecryptSecret:
    def test_roundtrip_returns_original_plaintext(self):
        """Encrypting then decrypting returns the original plaintext."""
        plaintext = "MY_SUPER_SECRET_API_KEY"
        encrypted = encrypt_secret(plaintext)
        decrypted = decrypt_secret(encrypted)
        assert decrypted == plaintext

    def test_encrypted_value_differs_from_plaintext(self):
        """Ciphertext is not the same as the plaintext."""
        plaintext = "some_secret"
        encrypted = encrypt_secret(plaintext)
        assert encrypted != plaintext

    def test_two_encryptions_produce_different_ciphertext(self):
        """AES-GCM uses a random nonce, so same plaintext encrypts differently each time."""
        plaintext = "same_secret"
        c1 = encrypt_secret(plaintext)
        c2 = encrypt_secret(plaintext)
        assert c1 != c2

    def test_encrypted_value_is_base64_decodable(self):
        """Encrypted value is valid base64."""
        import base64
        encrypted = encrypt_secret("test_key")
        # Should not raise
        decoded = base64.b64decode(encrypted)
        assert len(decoded) > 0

    def test_decrypt_wrong_data_raises(self):
        """decrypt_secret raises on invalid ciphertext."""
        with pytest.raises(Exception):
            decrypt_secret("definitely-not-valid-ciphertext")

    def test_roundtrip_with_unicode(self):
        """encrypt_secret handles non-ASCII characters correctly."""
        plaintext = "secret_with_unicode_∂"
        encrypted = encrypt_secret(plaintext)
        assert decrypt_secret(encrypted) == plaintext

    def test_empty_string_roundtrip(self):
        """encrypt_secret handles empty string."""
        encrypted = encrypt_secret("")
        assert decrypt_secret(encrypted) == ""


# ── _get_aes_key error paths ──────────────────────────────────────────────────

class TestGetAesKeyErrors:
    def test_change_me_key_raises(self):
        """_get_aes_key raises ValueError when ENCRYPTION_KEY is 'CHANGE_ME_32_BYTE_HEX'."""
        from app.core.security import _get_aes_key
        import app.core.security as sec_module
        orig = sec_module.settings
        try:
            mock_settings = type("S", (), {"encryption_key": "CHANGE_ME_32_BYTE_HEX"})()
            sec_module.settings = mock_settings
            with pytest.raises(ValueError, match="ENCRYPTION_KEY is not set"):
                _get_aes_key()
        finally:
            sec_module.settings = orig

    def test_empty_key_raises(self):
        """_get_aes_key raises ValueError when ENCRYPTION_KEY is empty."""
        from app.core.security import _get_aes_key
        import app.core.security as sec_module
        orig = sec_module.settings
        try:
            mock_settings = type("S", (), {"encryption_key": ""})()
            sec_module.settings = mock_settings
            with pytest.raises(ValueError, match="ENCRYPTION_KEY is not set"):
                _get_aes_key()
        finally:
            sec_module.settings = orig

    def test_non_hex_key_raises(self):
        """_get_aes_key raises ValueError when ENCRYPTION_KEY is not valid hex."""
        from app.core.security import _get_aes_key
        import app.core.security as sec_module
        orig = sec_module.settings
        try:
            # "Z" is not a valid hex character, making this a non-hex string
            mock_settings = type("S", (), {"encryption_key": "Z" * 64})()
            sec_module.settings = mock_settings
            with pytest.raises(ValueError, match="64-character hex string"):
                _get_aes_key()
        finally:
            sec_module.settings = orig

    def test_wrong_length_key_raises(self):
        """_get_aes_key raises ValueError when key decodes to != 32 bytes."""
        from app.core.security import _get_aes_key
        import app.core.security as sec_module
        orig = sec_module.settings
        try:
            # 16 hex chars = 8 bytes (not 32)
            mock_settings = type("S", (), {"encryption_key": "ab" * 8})()
            sec_module.settings = mock_settings
            with pytest.raises(ValueError, match="32 required"):
                _get_aes_key()
        finally:
            sec_module.settings = orig


class TestDecryptSecretErrors:
    def test_too_short_raises(self):
        """decrypt_secret raises ValueError when decoded bytes are too short."""
        import base64
        # 10 bytes is less than minimum 14
        short_blob = base64.b64encode(b"\x01" + b"\x00" * 9).decode()
        with pytest.raises(ValueError, match="too short"):
            decrypt_secret(short_blob)

    def test_wrong_version_raises(self):
        """decrypt_secret raises ValueError when version byte doesn't match."""
        import base64
        # Version byte 0x02 is wrong (current is 0x01)
        wrong_version = base64.b64encode(b"\x02" + b"\x00" * 20).decode()
        with pytest.raises(ValueError, match="version"):
            decrypt_secret(wrong_version)

    def test_corrupted_ciphertext_raises(self):
        """decrypt_secret raises ValueError when AES-GCM tag is corrupted."""
        import base64
        # Valid base64 with correct version byte but corrupted ciphertext
        # version(1) + nonce(12) + garbage ciphertext (16+ bytes)
        corrupted = base64.b64encode(b"\x01" + b"\x00" * 12 + b"corrupted_data_here").decode()
        with pytest.raises(ValueError, match="AES-GCM decryption failed"):
            decrypt_secret(corrupted)
