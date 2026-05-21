"""Integration tests for portfolio endpoints."""
import pytest
import pytest_asyncio
from httpx import AsyncClient

from tests.integration.conftest import get_auth_token


@pytest.fixture
def portfolio_payload():
    return {"name": "Growth Portfolio", "description": "Long-term growth"}


# ── CRUD ──────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_portfolio(client: AsyncClient, admin_user, portfolio_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.post(
        "/api/portfolios/",
        json=portfolio_payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Growth Portfolio"
    assert data["description"] == "Long-term growth"
    assert data["is_active"] is True
    assert "id" in data


@pytest.mark.asyncio
async def test_create_portfolio_requires_auth(client: AsyncClient):
    resp = await client.post("/api/portfolios/", json={"name": "x"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_list_portfolios_empty(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get(
        "/api/portfolios/",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_portfolios(client: AsyncClient, admin_user, portfolio_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    await client.post("/api/portfolios/", json=portfolio_payload, headers=headers)
    await client.post(
        "/api/portfolios/",
        json={"name": "Income Fund"},
        headers=headers,
    )
    resp = await client.get("/api/portfolios/", headers=headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_list_portfolios_pagination(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    for i in range(5):
        await client.post("/api/portfolios/", json={"name": f"P{i}"}, headers=headers)
    resp = await client.get("/api/portfolios/?limit=2&offset=0", headers=headers)
    assert len(resp.json()) == 2
    resp2 = await client.get("/api/portfolios/?limit=2&offset=2", headers=headers)
    assert len(resp2.json()) == 2


@pytest.mark.asyncio
async def test_get_portfolio_detail(client: AsyncClient, admin_user, portfolio_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    create_resp = await client.post("/api/portfolios/", json=portfolio_payload, headers=headers)
    pid = create_resp.json()["id"]
    resp = await client.get(f"/api/portfolios/{pid}", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Growth Portfolio"
    assert "strategies" in data
    assert "wallets" in data
    assert "performance" in data


@pytest.mark.asyncio
async def test_get_portfolio_not_found(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    import uuid
    fake_id = str(uuid.uuid4())
    resp = await client.get(
        f"/api/portfolios/{fake_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_portfolio(client: AsyncClient, admin_user, portfolio_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    create_resp = await client.post("/api/portfolios/", json=portfolio_payload, headers=headers)
    pid = create_resp.json()["id"]
    resp = await client.patch(
        f"/api/portfolios/{pid}",
        json={"name": "Updated Name", "is_active": False},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Updated Name"
    assert resp.json()["is_active"] is False


@pytest.mark.asyncio
async def test_update_portfolio_not_found(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    import uuid
    resp = await client.patch(
        f"/api/portfolios/{uuid.uuid4()}",
        json={"name": "x"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_portfolio(client: AsyncClient, admin_user, portfolio_payload):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    create_resp = await client.post("/api/portfolios/", json=portfolio_payload, headers=headers)
    pid = create_resp.json()["id"]
    resp = await client.delete(f"/api/portfolios/{pid}", headers=headers)
    assert resp.status_code == 204
    # Verify it's gone
    get_resp = await client.get(f"/api/portfolios/{pid}", headers=headers)
    assert get_resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_portfolio_not_found(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    import uuid
    resp = await client.delete(
        f"/api/portfolios/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


# ── Isolation ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_portfolio_isolation_between_users(
    client: AsyncClient, admin_user, regular_user
):
    admin_token = await get_auth_token(client, "testadmin", "AdminPass1!")
    user_token = await get_auth_token(client, "testuser", "UserPass1!")

    # Admin creates a portfolio
    resp = await client.post(
        "/api/portfolios/",
        json={"name": "Admin Only"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    pid = resp.json()["id"]

    # Regular user cannot see admin's portfolio
    resp2 = await client.get(
        f"/api/portfolios/{pid}",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp2.status_code == 404

    # Regular user's list doesn't include admin's portfolio
    resp3 = await client.get(
        "/api/portfolios/",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert len(resp3.json()) == 0


# ── Assignment ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_assign_strategy_to_portfolio(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}

    # Create portfolio
    p_resp = await client.post("/api/portfolios/", json={"name": "Test P"}, headers=headers)
    pid = p_resp.json()["id"]

    # Create strategy
    s_resp = await client.post(
        "/api/strategies/",
        json={"name": "EMA Strategy", "config": {}},
        headers=headers,
    )
    sid = s_resp.json()["id"]

    # Assign
    resp = await client.post(
        f"/api/portfolios/{pid}/assign",
        json={"strategy_ids": [sid]},
        headers=headers,
    )
    assert resp.status_code == 200

    # Verify in detail view
    detail = await client.get(f"/api/portfolios/{pid}", headers=headers)
    assert len(detail.json()["strategies"]) == 1
    assert detail.json()["strategies"][0]["id"] == sid


@pytest.mark.asyncio
async def test_assign_wallet_to_portfolio(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}

    p_resp = await client.post("/api/portfolios/", json={"name": "Test P"}, headers=headers)
    pid = p_resp.json()["id"]

    w_resp = await client.post(
        "/api/wallets/",
        json={"wallet_type": "paper", "initial_balance": 100000},
        headers=headers,
    )
    wid = w_resp.json()["id"]

    resp = await client.post(
        f"/api/portfolios/{pid}/assign",
        json={"wallet_ids": [wid]},
        headers=headers,
    )
    assert resp.status_code == 200

    detail = await client.get(f"/api/portfolios/{pid}", headers=headers)
    assert len(detail.json()["wallets"]) == 1


@pytest.mark.asyncio
async def test_assign_nonexistent_strategy(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    p_resp = await client.post("/api/portfolios/", json={"name": "P"}, headers=headers)
    pid = p_resp.json()["id"]
    import uuid
    resp = await client.post(
        f"/api/portfolios/{pid}/assign",
        json={"strategy_ids": [str(uuid.uuid4())]},
        headers=headers,
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_unassign_from_portfolio(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}

    p_resp = await client.post("/api/portfolios/", json={"name": "P"}, headers=headers)
    pid = p_resp.json()["id"]
    s_resp = await client.post(
        "/api/strategies/",
        json={"name": "S1", "config": {}},
        headers=headers,
    )
    sid = s_resp.json()["id"]

    # Assign then unassign
    await client.post(
        f"/api/portfolios/{pid}/assign",
        json={"strategy_ids": [sid]},
        headers=headers,
    )
    resp = await client.post(
        f"/api/portfolios/{pid}/unassign",
        json={"strategy_ids": [sid]},
        headers=headers,
    )
    assert resp.status_code == 200

    detail = await client.get(f"/api/portfolios/{pid}", headers=headers)
    assert len(detail.json()["strategies"]) == 0


# ── Performance ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_performance_empty(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}
    p_resp = await client.post("/api/portfolios/", json={"name": "P"}, headers=headers)
    pid = p_resp.json()["id"]
    resp = await client.get(f"/api/portfolios/{pid}/performance", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_pnl"] == 0.0
    assert data["total_trades"] == 0
    assert data["win_rate"] == 0.0


@pytest.mark.asyncio
async def test_get_performance_not_found(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    import uuid
    resp = await client.get(
        f"/api/portfolios/{uuid.uuid4()}/performance",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


# ── Delete cascade ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_delete_portfolio_unassigns_resources(client: AsyncClient, admin_user):
    """Deleting a portfolio should unassign (not delete) strategies and wallets."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    headers = {"Authorization": f"Bearer {token}"}

    p_resp = await client.post("/api/portfolios/", json={"name": "P"}, headers=headers)
    pid = p_resp.json()["id"]

    s_resp = await client.post(
        "/api/strategies/", json={"name": "S", "config": {}}, headers=headers
    )
    sid = s_resp.json()["id"]

    w_resp = await client.post(
        "/api/wallets/", json={"wallet_type": "paper", "initial_balance": 1000}, headers=headers
    )
    wid = w_resp.json()["id"]

    await client.post(
        f"/api/portfolios/{pid}/assign",
        json={"strategy_ids": [sid], "wallet_ids": [wid]},
        headers=headers,
    )

    # Delete portfolio
    await client.delete(f"/api/portfolios/{pid}", headers=headers)

    # Strategy and wallet still exist but portfolio_id is None
    s_get = await client.get(f"/api/strategies/{sid}", headers=headers)
    assert s_get.status_code == 200
    assert s_get.json()["portfolio_id"] is None

    w_get = await client.get(f"/api/wallets/{wid}", headers=headers)
    assert w_get.status_code == 200
    assert w_get.json()["portfolio_id"] is None
