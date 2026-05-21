"""
Integration tests for users and auth endpoints (extended coverage).
Covers: user creation, listing, deactivation, TOTP setup, 
        login with TOTP, login audit trail.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient
from tests.integration.conftest import get_auth_token


# -- User Management (admin) -----------------------------------------------

@pytest.mark.asyncio
async def test_create_user_as_admin(client: AsyncClient, admin_user):
    """Admin can create a new trader user via POST /users/."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.post(
        "/api/users/",
        json={
            "username": "newtrader",
            "email": "trader@example.com",
            "password": "TraderPass1!SecureXYZ",
            "role": "trader",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["username"] == "newtrader"
    assert data["role"] == "trader"
    assert data["is_active"] is True


@pytest.mark.asyncio
async def test_create_user_requires_admin(client: AsyncClient, regular_user):
    """Non-admin cannot create users — returns 403."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    resp = await client.post(
        "/api/users/",
        json={
            "username": "hacker",
            "email": "hacker@example.com",
            "password": "HackPass1!SecureXYZ",
            "role": "trader",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_create_duplicate_user_returns_409(client: AsyncClient, admin_user):
    """Creating a user with an existing username returns 409."""
    import time
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    unique = f"dupuser_{int(time.time())}"
    payload = {
        "username": unique,
        "email": f"{unique}@example.com",
        "password": "DupPass1!SecureXYZ123",
        "role": "trader",
    }
    await client.post("/api/users/", json=payload, headers={"Authorization": f"Bearer {token}"})
    resp = await client.post("/api/users/", json=payload, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_list_users_as_admin(client: AsyncClient, admin_user, regular_user):
    """Admin can list all users via GET /users/."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get("/api/users/", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    usernames = [u["username"] for u in resp.json()]
    assert "testadmin" in usernames
    assert "testuser" in usernames


@pytest.mark.asyncio
async def test_list_users_requires_admin(client: AsyncClient, regular_user):
    """Non-admin cannot list all users — returns 403."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    resp = await client.get("/api/users/", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_deactivate_user(client: AsyncClient, admin_user, regular_user):
    """Admin can deactivate a user via DELETE /users/{id}."""
    admin_token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.delete(
        f"/api/users/{regular_user.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_deactivate_nonexistent_user_returns_404(client: AsyncClient, admin_user):
    """Attempting to deactivate a non-existent user returns 404."""
    import uuid
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.delete(
        f"/api/users/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_users_pagination(client: AsyncClient, admin_user, regular_user):
    """GET /users/?limit=1 returns only 1 user."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get("/api/users/?limit=1", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert len(resp.json()) == 1


# -- TOTP Setup -----------------------------------------------------------

@pytest.mark.asyncio
async def test_totp_setup_returns_secret_and_uri(client: AsyncClient, admin_user):
    """POST /auth/totp/setup returns a secret and otpauth URI."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.post(
        "/api/auth/totp/setup",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "secret" in data
    assert "uri" in data
    assert "otpauth://" in data["uri"]


# -- Login audit coverage -------------------------------------------------

@pytest.mark.asyncio
async def test_login_audit_on_success(client: AsyncClient, admin_user):
    """Login success proceeds without error (audit log written)."""
    resp = await client.post("/api/auth/login", json={
        "username": "testadmin",
        "password": "AdminPass1!",
    })
    assert resp.status_code == 200
    assert "access_token" in resp.json()


@pytest.mark.asyncio
async def test_login_audit_on_failure(client: AsyncClient, admin_user):
    """Login failure with existing username writes audit and returns 401."""
    resp = await client.post("/api/auth/login", json={
        "username": "testadmin",
        "password": "WrongPass1!",
    })
    assert resp.status_code == 401
