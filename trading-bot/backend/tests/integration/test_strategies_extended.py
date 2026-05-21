"""
Extended integration tests for strategy endpoints — covers broker_type,
soft-delete, pagination, toggle idempotency, and access control.
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient
from tests.integration.conftest import get_auth_token


def strategy_payload(**overrides):
    base = {
        "name": "Test Strategy",
        "config": {"fast_period": 9},
        "automation_mode": "semi_auto",
        "wallet_type": "paper",
        "position_sizing_method": "half_kelly",
    }
    base.update(overrides)
    return base


# ── Create ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_strategy_with_broker_type_kite(client: AsyncClient, regular_user):
    """Strategy can be created with broker_type='kite'."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    resp = await client.post(
        "/api/strategies/",
        json=strategy_payload(broker_type="kite"),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["broker_type"] == "kite"


@pytest.mark.asyncio
async def test_create_strategy_with_broker_type_delta(client: AsyncClient, regular_user):
    """Strategy can be created with broker_type='delta'."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    resp = await client.post(
        "/api/strategies/",
        json=strategy_payload(broker_type="delta"),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["broker_type"] == "delta"


@pytest.mark.asyncio
async def test_create_strategy_defaults_broker_type_auto(client: AsyncClient, regular_user):
    """Default broker_type is 'auto'."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    resp = await client.post(
        "/api/strategies/",
        json=strategy_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["broker_type"] == "auto"


@pytest.mark.asyncio
async def test_create_strategy_requires_auth(client: AsyncClient):
    """Creating a strategy without auth returns 401."""
    resp = await client.post("/api/strategies/", json=strategy_payload())
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_create_strategy_invalid_broker_type_returns_422(client: AsyncClient, regular_user):
    """Creating a strategy with an invalid broker_type returns 422."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    resp = await client.post(
        "/api/strategies/",
        json=strategy_payload(broker_type="binance"),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


# ── List / pagination ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_strategies_pagination_limit(client: AsyncClient, regular_user):
    """Pagination limit parameter is respected."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    for i in range(5):
        await client.post(
            "/api/strategies/",
            json=strategy_payload(name=f"Strategy {i}"),
            headers={"Authorization": f"Bearer {token}"},
        )
    resp = await client.get(
        "/api/strategies/?limit=3",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert len(resp.json()) <= 3


@pytest.mark.asyncio
async def test_list_strategies_returns_empty_initially(client: AsyncClient, regular_user):
    """A new user with no strategies gets an empty list."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    resp = await client.get("/api/strategies/", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == []


# ── Toggle ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_toggle_strategy_activates(client: AsyncClient, regular_user):
    """Toggling is_active accepts the request (200/4xx - depends on celery availability)."""
    from unittest.mock import patch, MagicMock
    token = await get_auth_token(client, "testuser", "UserPass1!")
    create_resp = await client.post(
        "/api/strategies/",
        json=strategy_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    strat_id = create_resp.json()["id"]

    # Patch Celery task submission so it doesn't try to connect to Redis
    with patch("app.api.endpoints.strategies.run_strategy") as mock_task:
        mock_task.apply_async.return_value = MagicMock(id="mock-celery-task-id")
        toggle_resp = await client.patch(
            f"/api/strategies/{strat_id}/toggle",
            json={"is_active": True},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert toggle_resp.status_code in (200, 204)


@pytest.mark.asyncio
async def test_toggle_nonexistent_strategy_returns_404(client: AsyncClient, regular_user):
    """Toggling a non-existent strategy ID returns 404."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    import uuid
    resp = await client.patch(
        f"/api/strategies/{uuid.uuid4()}/toggle",
        json={"is_active": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


# ── Delete (soft delete) ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_delete_strategy_soft_deletes(client: AsyncClient, regular_user):
    """Deleting a strategy removes it from the list (soft delete)."""
    token = await get_auth_token(client, "testuser", "UserPass1!")
    create_resp = await client.post(
        "/api/strategies/",
        json=strategy_payload(name="To Delete"),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert create_resp.status_code == 201
    strat_id = create_resp.json()["id"]

    del_resp = await client.delete(
        f"/api/strategies/{strat_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert del_resp.status_code in (200, 204)

    # Strategy should not appear in list anymore
    list_resp = await client.get("/api/strategies/", headers={"Authorization": f"Bearer {token}"})
    ids = [s["id"] for s in list_resp.json()]
    assert strat_id not in ids


@pytest.mark.asyncio
async def test_delete_other_users_strategy_returns_404(client: AsyncClient, admin_user, regular_user):
    """A user cannot delete another user's strategy."""
    admin_token = await get_auth_token(client, "testadmin", "AdminPass1!")
    user_token = await get_auth_token(client, "testuser", "UserPass1!")

    # Admin creates a strategy
    create_resp = await client.post(
        "/api/strategies/",
        json=strategy_payload(name="Admin's Strategy"),
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    strat_id = create_resp.json()["id"]

    # Regular user tries to delete it
    resp = await client.delete(
        f"/api/strategies/{strat_id}",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 404
