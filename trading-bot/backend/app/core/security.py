"""
Password hashing, JWT creation/verification, and AES-256 API key encryption.
Credentials are NEVER stored or logged in plaintext.

Security choices:
  - Passwords : Argon2id via argon2-cffi (replaces abandoned passlib+bcrypt)
  - JWTs      : PyJWT HS256 (replaces python-jose which has CVE-2024-33663/33664)
  - Algorithm : hardcoded — NOT configurable via env to prevent "none" downgrade
  - Token IDs : jti UUID claim included for future revocation list support
"""
from __future__ import annotations

import base64
import os
import uuid as _uuid
from datetime import datetime, timedelta, timezone

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

settings = get_settings()

# Algorithm is intentionally hardcoded — never configurable (S-8)
_ALGORITHM = "HS256"

_ph = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)


# ── Passwords ─────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    """Hash password with Argon2id."""
    return _ph.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plain password against an Argon2id hash. Returns False on mismatch."""
    try:
        return _ph.verify(hashed, plain)
    except (VerifyMismatchError, VerificationError):
        return False


# ── JWT ───────────────────────────────────────────────────────────────────────

def create_access_token(subject: str, role: str) -> str:
    """Create a signed JWT with jti for future revocation support."""
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload = {
        "sub": subject,
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "jti": str(_uuid.uuid4()),  # unique token ID — enables revocation
    }
    return jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT. Raises jwt.InvalidTokenError on failure."""
    return jwt.decode(token, settings.secret_key, algorithms=[_ALGORITHM])


# ── AES-256-GCM encryption for broker API secrets ────────────────────────────
#
# Encrypted format (base64-encoded):
#   byte 0       : version (currently 0x01)
#   bytes 1-12   : random 96-bit nonce
#   bytes 13+    : AES-256-GCM ciphertext + 16-byte auth tag
#
# Version byte allows future key rotation: decrypt old blobs with old key,
# re-encrypt with new key, bump version byte.

_CURRENT_VERSION = b"\x01"


def _get_aes_key() -> bytes:
    """
    Derive a 32-byte AES key from the hex-encoded ENCRYPTION_KEY env var.
    Raises ValueError at startup if the key is misconfigured rather than
    silently degrading entropy (e.g. via null-byte padding).
    """
    raw = settings.encryption_key
    if raw in ("CHANGE_ME_32_BYTE_HEX", ""):
        raise ValueError(
            "ENCRYPTION_KEY is not set. Generate one with: "
            "python -c \"import secrets; print(secrets.token_hex(32))\""
        )
    try:
        key_bytes = bytes.fromhex(raw)
    except ValueError:
        raise ValueError(
            "ENCRYPTION_KEY must be a 64-character hex string (32 bytes). "
            "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
        )
    if len(key_bytes) != 32:
        raise ValueError(
            f"ENCRYPTION_KEY decoded to {len(key_bytes)} bytes; exactly 32 required."
        )
    return key_bytes


def encrypt_secret(plaintext: str) -> str:
    """
    Encrypt a broker secret with AES-256-GCM.
    Returns base64-encoded blob: version(1) + nonce(12) + ciphertext+tag.
    """
    key = _get_aes_key()
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, plaintext.encode(), None)
    return base64.b64encode(_CURRENT_VERSION + nonce + ct).decode()


def decrypt_secret(encoded: str) -> str:
    """
    Decrypt a previously encrypted broker secret.
    Validates the version byte to detect key rotation mismatches.
    Raises ValueError if decryption fails (wrong key, corrupted data).
    """
    key = _get_aes_key()
    aesgcm = AESGCM(key)
    try:
        raw = base64.b64decode(encoded)
    except Exception as exc:
        raise ValueError(f"Invalid base64 in encrypted secret: {exc}") from exc

    if len(raw) < 14:  # 1 version + 12 nonce + at least 1 byte ciphertext
        raise ValueError("Encrypted secret is too short — data may be corrupted")

    version, nonce, ct = raw[0:1], raw[1:13], raw[13:]
    if version != _CURRENT_VERSION:
        raise ValueError(
            f"Encrypted secret version {version!r} does not match current version "
            f"{_CURRENT_VERSION!r}. Re-encrypt with the current key."
        )

    try:
        return aesgcm.decrypt(nonce, ct, None).decode()
    except Exception as exc:
        raise ValueError(
            "AES-GCM decryption failed — wrong ENCRYPTION_KEY or corrupted ciphertext"
        ) from exc
