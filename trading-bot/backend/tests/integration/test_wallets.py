"""Integration tests for wallet endpoints."""
import uuid
import pytest
from httpx import AsyncClient

from tests.integration.conftest import get_auth_token


@pytest.fixture
def wallet_payload():
    return {"wallet_type": "paper", "currency": "INR", "initial_balance": 100000}


# ── CRUD ──────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_wallet(client: AsyncClient, admin_user, wallet_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.post(
        "/api/wallets/",
        json=wallet_payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["wallet_type"] == "paper"
    assert data["currency"] == "INR"
    assert float(data["balance"]) == 100000.0
    assert float(data["initial_balance"]) == 100000.0


@pytest.mark.asyncio
async def test_create_wallet_defaults(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.post(
        "/api/wallets/",
        json={"wallet_type": "paper"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["currency"] == "INR"
    assert float(data["initial_balance"]) == 0.0


@pytest.mark.asyncio
async def test_create_wallet_requires_auth(client: AsyncClient):
    resp = await client.post("/api/wallets/", json={"wallet_type": "paper"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_list_wallets_empty(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get(
        "/api/wallets/",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_wallets(client: AsyncClient, admin_user, wallet_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    await client.post("/api/wallets/", json=wallet_payload, headers=headers)
    await client.post(
        "/api/wallets/",
        json={"wallet_type": "real", "currency": "USD", "initial_balance": 5000},
        headers=headers,
    )
    resp = await client.get("/api/wallets/", headers=headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_list_wallets_pagination(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    for i in range(5):
        await client.post(
            "/api/wallets/",
            json={"wallet_type": "paper", "initial_balance": i * 1000},
            headers=headers,
        )
    resp = await client.get("/api/wallets/?limit=2&offset=0", headers=headers)
    assert len(resp.json()) == 2
    resp2 = await client.get("/api/wallets/?limit=2&offset=3", headers=headers)
    assert len(resp2.json()) == 2


@pytest.mark.asyncio
async def test_get_wallet(client: AsyncClient, admin_user, wallet_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    create_resp = await client.post("/api/wallets/", json=wallet_payload, headers=headers)
    wid = create_resp.json()["id"]
    resp = await client.get(f"/api/wallets/{wid}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == wid


@pytest.mark.asyncio
async def test_get_wallet_not_found(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get(
        f"/api/wallets/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_wallet_balance(client: AsyncClient, admin_user, wallet_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    create_resp = await client.post("/api/wallets/", json=wallet_payload, headers=headers)
    wid = create_resp.json()["id"]
    resp = await client.patch(
        f"/api/wallets/{wid}",
        json={"balance": 50000},
        headers=headers,
    )
    assert resp.status_code == 200
    assert float(resp.json()["balance"]) == 50000.0


@pytest.mark.asyncio
async def test_update_wallet_not_found(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.patch(
        f"/api/wallets/{uuid.uuid4()}",
        json={"balance": 1000},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_wallet(client: AsyncClient, admin_user, wallet_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    create_resp = await client.post("/api/wallets/", json=wallet_payload, headers=headers)
    wid = create_resp.json()["id"]
    resp = await client.delete(f"/api/wallets/{wid}", headers=headers)
    assert resp.status_code == 204
    get_resp = await client.get(f"/api/wallets/{wid}", headers=headers)
    assert get_resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_wallet_not_found(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.delete(
        f"/api/wallets/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


# ── Isolation ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_wallet_isolation_between_users(
    client: AsyncClient, admin_user, regular_user
):
    admin_token = await get_auth_token(client, "testadmin", "AdminPass1!")
    user_token = await get_auth_token(client, "testuser", "UserPass1!")

    # Admin creates a wallet
    resp = await client.post(
        "/api/wallets/",
        json={"wallet_type": "paper", "initial_balance": 50000},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    wid = resp.json()["id"]

    # Regular user cannot see admin's wallet
    resp2 = await client.get(
        f"/api/wallets/{wid}",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp2.status_code == 404

    # Regular user's list doesn't include admin's wallet
    resp3 = await client.get(
        "/api/wallets/",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert len(resp3.json()) == 0


@pytest.mark.asyncio
async def test_user_cannot_update_others_wallet(
    client: AsyncClient, admin_user, regular_user
):
    admin_token = await get_auth_token(client, "testadmin", "AdminPass1!")
    user_token = await get_auth_token(client, "testuser", "UserPass1!")

    resp = await client.post(
        "/api/wallets/",
        json={"wallet_type": "paper", "initial_balance": 50000},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    wid = resp.json()["id"]

    resp2 = await client.patch(
        f"/api/wallets/{wid}",
        json={"balance": 0},
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp2.status_code == 404


@pytest.mark.asyncio
async def test_user_cannot_delete_others_wallet(
    client: AsyncClient, admin_user, regular_user
):
    admin_token = await get_auth_token(client, "testadmin", "AdminPass1!")
    user_token = await get_auth_token(client, "testuser", "UserPass1!")

    resp = await client.post(
        "/api/wallets/",
        json={"wallet_type": "paper", "initial_balance": 50000},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    wid = resp.json()["id"]

    resp2 = await client.delete(
        f"/api/wallets/{wid}",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp2.status_code == 404


# ── Real wallet type ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_real_wallet(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.post(
        "/api/wallets/",
        json={"wallet_type": "real", "currency": "USD", "initial_balance": 25000},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["wallet_type"] == "real"
    assert data["currency"] == "USD"
