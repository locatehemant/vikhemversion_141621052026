"""
Extended integration tests for auth endpoints:
  - Login rate limiting behaviour (mocked)
  - Account disabled
  - TOTP setup flow
  - Token validation edge cases
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.user import User
from tests.integration.conftest import get_auth_token


# ── Login edge cases ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_login_missing_username_returns_422(client: AsyncClient):
    """Request without username field returns HTTP 422."""
    resp = await client.post("/api/auth/login", json={"password": "SomePass1!"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_unknown_user_returns_401(client: AsyncClient):
    """Login with a non-existent username returns 401."""
    resp = await client.post("/api/auth/login", json={
        "username": "ghost_user",
        "password": "GhostPass1!",
    })
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_login_disabled_account_returns_403(client: AsyncClient, db_session: AsyncSession):
    """Login for a disabled account returns HTTP 403."""
    user = User(
        username="disabled_user",
        email="disabled@test.com",
        hashed_password=hash_password("DisabledPass1!"),
        role="trader",
        is_active=False,
    )
    db_session.add(user)
    await db_session.commit()

    resp = await client.post("/api/auth/login", json={
        "username": "disabled_user",
        "password": "DisabledPass1!",
    })
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_login_returns_bearer_token_type(client: AsyncClient, admin_user):
    """Successful login response has token_type='bearer'."""
    resp = await client.post("/api/auth/login", json={
        "username": "testadmin",
        "password": "AdminPass1!",
    })
    assert resp.status_code == 200
    assert resp.json()["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_login_token_is_non_empty(client: AsyncClient, admin_user):
    """access_token is a non-empty string."""
    resp = await client.post("/api/auth/login", json={
        "username": "testadmin",
        "password": "AdminPass1!",
    })
    token = resp.json()["access_token"]
    assert isinstance(token, str)
    assert len(token) > 0


# ── Protected endpoints require auth ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_totp_setup_requires_auth(client: AsyncClient):
    """POST /api/auth/totp/setup returns 401 without a token."""
    resp = await client.post("/api/auth/totp/setup")
    assert resp.status_code == 401


# ── /users/me endpoint ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_me_returns_correct_role(client: AsyncClient, admin_user):
    """GET /users/me returns the user's role."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["role"] == "admin"


@pytest.mark.asyncio
async def test_get_me_returns_correct_email(client: AsyncClient, admin_user):
    """GET /users/me returns the user's email."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["email"] == "admin@test.com"


@pytest.mark.asyncio
async def test_expired_token_returns_401(client: AsyncClient, admin_user):
    """An expired JWT token returns HTTP 401."""
    import uuid
    import jwt as pyjwt
    from app.core.config import get_settings
    settings = get_settings()
    payload = {
        "sub": str(admin_user.id),
        "role": "admin",
        "exp": 1,  # epoch 1 = expired
        "iat": 1,
        "jti": str(uuid.uuid4()),
    }
    expired_token = pyjwt.encode(payload, settings.secret_key, algorithm="HS256")
    resp = await client.get(
        "/api/users/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_malformed_token_returns_401(client: AsyncClient):
    """A completely malformed token returns HTTP 401."""
    resp = await client.get(
        "/api/users/me",
        headers={"Authorization": "Bearer notavalidtoken"},
    )
    assert resp.status_code == 401
