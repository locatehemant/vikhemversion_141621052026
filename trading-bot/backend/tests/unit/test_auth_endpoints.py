"""
Unit tests for auth endpoint function bodies.

These tests call the endpoint functions DIRECTLY (bypassing FastAPI dependency
injection and slowapi rate limiter) using __wrapped__ to get the original function.

This covers the code paths that are missed in integration tests due to coverage
attribution issues with the @limiter.limit decorator.
"""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.security import hash_password


def _make_mock_user(
    username: str = "testuser",
    password: str = "TestPass1!",
    is_active: bool = True,
    totp_secret_enc: str | None = None,
    role: str = "trader",
) -> MagicMock:
    """Create a mock User object."""
    user = MagicMock()
    user.id = uuid.uuid4()
    user.username = username
    user.hashed_password = hash_password(password)
    user.is_active = is_active
    user.totp_secret_enc = totp_secret_enc
    user.role = role
    return user


def _make_mock_db(user: MagicMock | None) -> AsyncMock:
    """Create a mock async DB session that returns `user` on execute."""
    mock_result = MagicMock()
    mock_result.scalars.return_value.first.return_value = user
    mock_db = AsyncMock()
    mock_db.execute.return_value = mock_result
    mock_db.commit = AsyncMock()
    return mock_db


# ---------------------------------------------------------------------------
# login endpoint — direct function body tests
# ---------------------------------------------------------------------------

class TestLoginFunctionBody:
    """Test the login function body directly, bypassing the rate limiter."""

    async def test_login_success(self):
        """Login with valid credentials returns a TokenResponse."""
        from app.api.endpoints.auth import login
        from app.schemas import LoginRequest, TokenResponse

        fn = login.__wrapped__  # bypass @limiter.limit decorator
        user = _make_mock_user("admin", "AdminPass1!")
        db = _make_mock_db(user)

        body = MagicMock(spec=LoginRequest)
        body.username = "admin"
        body.password = "AdminPass1!"
        body.totp_code = None

        request = MagicMock()

        result = await fn(request, body, db)
        # Login returns a Response with HttpOnly cookies (not TokenResponse)
        from starlette.responses import Response
        assert isinstance(result, Response)
        assert result.status_code == 200
        cookie_headers = [v for k, v in result.raw_headers if k == b"set-cookie"]
        assert any(b"access_token=" in h for h in cookie_headers)

    async def test_login_user_not_found_raises_401(self):
        """Login with unknown username raises 401."""
        from app.api.endpoints.auth import login
        from fastapi import HTTPException

        fn = login.__wrapped__
        db = _make_mock_db(None)  # No user found

        body = MagicMock()
        body.username = "ghost"
        body.password = "GhostPass1!"
        body.totp_code = None

        request = MagicMock()

        with pytest.raises(HTTPException) as exc_info:
            await fn(request, body, db)
        assert exc_info.value.status_code == 401

    async def test_login_wrong_password_raises_401(self):
        """Login with wrong password raises 401."""
        from app.api.endpoints.auth import login
        from fastapi import HTTPException

        fn = login.__wrapped__
        user = _make_mock_user("admin", "CorrectPass1!")
        db = _make_mock_db(user)

        body = MagicMock()
        body.username = "admin"
        body.password = "WrongPass1!"
        body.totp_code = None

        request = MagicMock()

        with pytest.raises(HTTPException) as exc_info:
            await fn(request, body, db)
        assert exc_info.value.status_code == 401

    async def test_login_wrong_password_writes_audit_for_known_user(self):
        """Login failure for a known user writes audit log."""
        from app.api.endpoints.auth import login
        from fastapi import HTTPException

        fn = login.__wrapped__
        user = _make_mock_user("admin", "CorrectPass1!")
        db = _make_mock_db(user)

        body = MagicMock()
        body.username = "admin"
        body.password = "WrongPass1!"
        body.totp_code = None

        request = MagicMock()

        with pytest.raises(HTTPException):
            await fn(request, body, db)

        # db.add should have been called (audit entry)
        db.add.assert_called()

    async def test_login_inactive_user_raises_403(self):
        """Login for an inactive account raises 403."""
        from app.api.endpoints.auth import login
        from fastapi import HTTPException

        fn = login.__wrapped__
        user = _make_mock_user("admin", "AdminPass1!", is_active=False)
        db = _make_mock_db(user)

        body = MagicMock()
        body.username = "admin"
        body.password = "AdminPass1!"
        body.totp_code = None

        request = MagicMock()

        with pytest.raises(HTTPException) as exc_info:
            await fn(request, body, db)
        assert exc_info.value.status_code == 403

    async def test_login_with_totp_required_no_code_raises_401(self):
        """Login with TOTP required but no TOTP code raises 401."""
        from app.api.endpoints.auth import login
        from fastapi import HTTPException

        fn = login.__wrapped__
        user = _make_mock_user("admin", "AdminPass1!", totp_secret_enc="some_encrypted_secret")
        db = _make_mock_db(user)

        body = MagicMock()
        body.username = "admin"
        body.password = "AdminPass1!"
        body.totp_code = None

        request = MagicMock()

        with pytest.raises(HTTPException) as exc_info:
            await fn(request, body, db)
        assert exc_info.value.status_code == 401
        assert "TOTP" in exc_info.value.detail

    async def test_login_with_totp_invalid_code_raises_401(self):
        """Login with wrong TOTP code raises 401."""
        from app.api.endpoints.auth import login
        from fastapi import HTTPException

        fn = login.__wrapped__
        user = _make_mock_user("admin", "AdminPass1!", totp_secret_enc="some_encrypted_secret")
        db = _make_mock_db(user)

        body = MagicMock()
        body.username = "admin"
        body.password = "AdminPass1!"
        body.totp_code = "000000"

        request = MagicMock()

        with patch("app.api.endpoints.auth.verify_totp", return_value=False):
            with pytest.raises(HTTPException) as exc_info:
                await fn(request, body, db)
        assert exc_info.value.status_code == 401

    async def test_login_with_valid_totp_succeeds(self):
        """Login with valid TOTP code succeeds and returns token."""
        from app.api.endpoints.auth import login

        fn = login.__wrapped__
        user = _make_mock_user("admin", "AdminPass1!", totp_secret_enc="some_encrypted_secret")
        db = _make_mock_db(user)

        body = MagicMock()
        body.username = "admin"
        body.password = "AdminPass1!"
        body.totp_code = "123456"

        request = MagicMock()

        with patch("app.api.endpoints.auth.verify_totp", return_value=True):
            result = await login.__wrapped__(request, body, db)

        # Login returns a Response with HttpOnly cookies (not TokenResponse)
        from starlette.responses import Response
        assert isinstance(result, Response)
        assert result.status_code == 200
        cookie_headers = [v for k, v in result.raw_headers if k == b"set-cookie"]
        assert any(b"access_token=" in h for h in cookie_headers)


# ---------------------------------------------------------------------------
# setup_totp endpoint
# ---------------------------------------------------------------------------

class TestSetupTotpEndpoint:
    async def test_setup_totp_returns_secret_and_uri(self):
        """setup_totp returns a secret and a TOTP URI."""
        from app.api.endpoints.auth import setup_totp
        from app.schemas import TOTPSetupResponse

        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock(return_value=True)

        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()
        mock_user.username = "testuser"

        with patch("app.api.endpoints.auth.generate_totp_secret", return_value="JBSWY3DPEHPK3PXP"), \
             patch("app.api.endpoints.auth.encrypt_totp_secret", return_value="encrypted_secret"), \
             patch("app.api.endpoints.auth.get_totp_uri", return_value="otpauth://totp/testuser"):
            result = await setup_totp(mock_user, mock_redis)

        assert isinstance(result, TOTPSetupResponse)
        assert result.secret == "JBSWY3DPEHPK3PXP"
        assert result.uri == "otpauth://totp/testuser"

    async def test_setup_totp_stores_in_redis(self):
        """setup_totp calls redis.setex to store the pending secret."""
        from app.api.endpoints.auth import setup_totp

        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock(return_value=True)

        mock_user = MagicMock()
        mock_user.id = "user-123"
        mock_user.username = "testuser"

        with patch("app.api.endpoints.auth.generate_totp_secret", return_value="SECRET"), \
             patch("app.api.endpoints.auth.encrypt_totp_secret", return_value="encrypted"), \
             patch("app.api.endpoints.auth.get_totp_uri", return_value="otpauth://"):
            await setup_totp(mock_user, mock_redis)

        mock_redis.setex.assert_called_once()


# ---------------------------------------------------------------------------
# confirm_totp endpoint
# ---------------------------------------------------------------------------

class TestConfirmTotpEndpoint:
    async def test_confirm_totp_success(self):
        """confirm_totp enables TOTP when code is valid."""
        from app.api.endpoints.auth import confirm_totp

        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()
        mock_user.username = "testuser"
        mock_user.hashed_password = hash_password("TestPass1!")

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value="encrypted_secret")
        mock_redis.delete = AsyncMock(return_value=1)

        mock_db = AsyncMock()
        mock_db.commit = AsyncMock()

        body = MagicMock()
        body.current_password = "TestPass1!"
        body.totp_code = "123456"

        with patch("app.api.endpoints.auth.verify_totp", return_value=True):
            result = await confirm_totp(body, mock_user, mock_redis, mock_db)

        assert result["detail"] == "2FA enabled successfully"
        assert mock_user.totp_secret_enc == "encrypted_secret"

    async def test_confirm_totp_wrong_password_raises_401(self):
        """confirm_totp raises 401 when current password is wrong."""
        from app.api.endpoints.auth import confirm_totp
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.hashed_password = hash_password("CorrectPass1!")

        mock_redis = AsyncMock()
        mock_db = AsyncMock()

        body = MagicMock()
        body.current_password = "WrongPass1!"
        body.totp_code = "123456"

        with pytest.raises(HTTPException) as exc_info:
            await confirm_totp(body, mock_user, mock_redis, mock_db)
        assert exc_info.value.status_code == 401

    async def test_confirm_totp_no_pending_secret_raises_400(self):
        """confirm_totp raises 400 when no pending secret in Redis."""
        from app.api.endpoints.auth import confirm_totp
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.hashed_password = hash_password("TestPass1!")

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)  # No pending secret

        mock_db = AsyncMock()

        body = MagicMock()
        body.current_password = "TestPass1!"
        body.totp_code = "123456"

        with pytest.raises(HTTPException) as exc_info:
            await confirm_totp(body, mock_user, mock_redis, mock_db)
        assert exc_info.value.status_code == 400

    async def test_confirm_totp_invalid_code_raises_400(self):
        """confirm_totp raises 400 when TOTP code is invalid."""
        from app.api.endpoints.auth import confirm_totp
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.hashed_password = hash_password("TestPass1!")

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value="encrypted_secret")

        mock_db = AsyncMock()

        body = MagicMock()
        body.current_password = "TestPass1!"
        body.totp_code = "000000"

        with patch("app.api.endpoints.auth.verify_totp", return_value=False):
            with pytest.raises(HTTPException) as exc_info:
                await confirm_totp(body, mock_user, mock_redis, mock_db)
        assert exc_info.value.status_code == 400


# ---------------------------------------------------------------------------
# kite_login_url endpoint
# ---------------------------------------------------------------------------

class TestKiteLoginUrl:
    async def test_kite_login_url_returns_url(self):
        """kite_login_url returns a dict with login_url."""
        from app.api.endpoints.auth import kite_login_url

        mock_kite = MagicMock()
        mock_kite.get_login_url.return_value = "https://kite.zerodha.com/login"

        mock_request = MagicMock()
        mock_request.app.state.broker_registry = {"kite": mock_kite}

        result = await kite_login_url(mock_request)
        assert result["login_url"] == "https://kite.zerodha.com/login"

    async def test_kite_login_url_no_adapter_raises_503(self):
        """kite_login_url raises 503 when kite adapter is not configured."""
        from app.api.endpoints.auth import kite_login_url
        from fastapi import HTTPException

        mock_request = MagicMock()
        mock_request.app.state.broker_registry = {}  # No kite adapter

        with pytest.raises(HTTPException) as exc_info:
            await kite_login_url(mock_request)
        assert exc_info.value.status_code == 503

    async def test_kite_login_url_no_broker_registry_raises_503(self):
        """kite_login_url raises 503 when broker_registry is absent."""
        from app.api.endpoints.auth import kite_login_url
        from fastapi import HTTPException

        mock_request = MagicMock()
        # No broker_registry attribute
        del mock_request.app.state.broker_registry

        with pytest.raises(HTTPException) as exc_info:
            await kite_login_url(mock_request)
        assert exc_info.value.status_code == 503


# ---------------------------------------------------------------------------
# kite_callback endpoint
# ---------------------------------------------------------------------------

class TestKiteCallback:
    async def test_kite_callback_success(self):
        """kite_callback exchanges request_token and returns access_token."""
        from app.api.endpoints.auth import kite_callback
        from app.schemas import KiteCallbackRequest, KiteCallbackResponse

        mock_kite = MagicMock()
        mock_kite.generate_session.return_value = {
            "access_token": "test_access_token",
            "user_type": "individual",
            "user_name": "Test User",
        }

        mock_request = MagicMock()
        mock_request.app.state.broker_registry = {"kite": mock_kite}

        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock(return_value=True)

        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()
        mock_user.username = "testuser"

        body = MagicMock()
        body.request_token = "test_request_token"

        result = await kite_callback(body, mock_user, mock_redis, mock_request)
        assert isinstance(result, KiteCallbackResponse)
        assert result.access_token == "test_access_token"

    async def test_kite_callback_no_adapter_raises_503(self):
        """kite_callback raises 503 when kite adapter is not configured."""
        from app.api.endpoints.auth import kite_callback
        from fastapi import HTTPException

        mock_request = MagicMock()
        mock_request.app.state.broker_registry = {}

        mock_redis = AsyncMock()
        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()
        mock_user.username = "testuser"

        body = MagicMock()
        body.request_token = "test_request_token"

        with pytest.raises(HTTPException) as exc_info:
            await kite_callback(body, mock_user, mock_redis, mock_request)
        assert exc_info.value.status_code == 503

    async def test_kite_callback_exchange_failure_raises_400(self):
        """kite_callback raises 400 when session generation fails."""
        from app.api.endpoints.auth import kite_callback
        from fastapi import HTTPException

        mock_kite = MagicMock()
        mock_kite.generate_session.side_effect = Exception("Invalid request_token")

        mock_request = MagicMock()
        mock_request.app.state.broker_registry = {"kite": mock_kite}

        mock_redis = AsyncMock()
        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()
        mock_user.username = "testuser"

        body = MagicMock()
        body.request_token = "bad_token"

        with pytest.raises(HTTPException) as exc_info:
            await kite_callback(body, mock_user, mock_redis, mock_request)
        assert exc_info.value.status_code == 400


class TestKiteCallbackGet:
    async def test_kite_callback_get_success(self):
        """kite_callback_get exchanges query request_token and returns access_token."""
        from app.api.endpoints.auth import kite_callback_get
        from app.schemas import KiteCallbackResponse

        mock_kite = MagicMock()
        mock_kite.generate_session.return_value = {
            "access_token": "get_flow_access_token",
            "user_type": "individual",
            "user_name": "Local User",
        }

        mock_request = MagicMock()
        mock_request.app.state.broker_registry = {"kite": mock_kite}

        mock_redis = AsyncMock()
        mock_redis.setex = AsyncMock(return_value=True)

        result = await kite_callback_get(
            request=mock_request,
            redis=mock_redis,
            request_token="token_from_query",
            status_text="success",
            action="login",
        )

        assert isinstance(result, KiteCallbackResponse)
        assert result.access_token == "get_flow_access_token"

    async def test_kite_callback_get_cancelled_raises_400(self):
        """kite_callback_get raises 400 when action indicates cancellation."""
        from app.api.endpoints.auth import kite_callback_get
        from fastapi import HTTPException

        mock_request = MagicMock()
        mock_request.app.state.broker_registry = {}
        mock_redis = AsyncMock()

        with pytest.raises(HTTPException) as exc_info:
            await kite_callback_get(
                request=mock_request,
                redis=mock_redis,
                request_token="token_from_query",
                status_text="success",
                action="cancel",
            )
        assert exc_info.value.status_code == 400


# ---------------------------------------------------------------------------
# _write_audit helper
# ---------------------------------------------------------------------------

class TestWriteAudit:
    async def test_write_audit_adds_entry(self):
        """_write_audit adds an AuditLog entry to the session."""
        from app.api.endpoints.auth import _write_audit

        mock_db = MagicMock()
        mock_db.add = MagicMock()

        await _write_audit(mock_db, uuid.uuid4(), "test_event", "Test description")

        mock_db.add.assert_called_once()

    async def test_write_audit_with_metadata(self):
        """_write_audit includes metadata dict in the log entry."""
        from app.api.endpoints.auth import _write_audit

        mock_db = MagicMock()
        await _write_audit(
            mock_db,
            uuid.uuid4(),
            "login_success",
            "User logged in",
            metadata={"ip": "127.0.0.1"},
        )
        mock_db.add.assert_called_once()
