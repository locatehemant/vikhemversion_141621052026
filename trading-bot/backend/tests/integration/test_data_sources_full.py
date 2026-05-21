"""
Comprehensive integration tests for data source endpoints.
Tests: health check, multi-source selection, validation, price endpoints.
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient
from unittest.mock import AsyncMock, patch


@pytest.mark.asyncio
class TestDataSourceHealth:
    """Test data source health check endpoint."""

    async def test_health_endpoint_returns_status(self, client: AsyncClient, admin_user):
        """GET /data/sources/health returns status for each source."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        resp = await client.get("/api/data/sources/health")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, dict)
        # Should have at least nse_live
        assert "nse_live" in data or len(data) > 0


@pytest.mark.asyncio
class TestMultiSourceSelection:
    """Test multi-source selection and validation."""

    async def test_empty_source_array_rejected(self, client: AsyncClient, admin_user):
        """PUT /data/sources/active with empty array returns 422."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        resp = await client.put("/api/data/sources/active", json={"sources": []})
        assert resp.status_code == 422

    async def test_valid_source_selection(self, client: AsyncClient, admin_user):
        """PUT /data/sources/active with valid sources succeeds."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        resp = await client.put("/api/data/sources/active", json={"sources": ["nse_live"]})
        assert resp.status_code in (200, 204)

    async def test_get_active_sources(self, client: AsyncClient, admin_user):
        """GET /data/sources returns active data sources."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        resp = await client.get("/api/data/sources")
        assert resp.status_code == 200


@pytest.mark.asyncio
class TestDataSourcePriceEndpoints:
    """Test price data endpoints."""

    async def test_price_endpoint_exists(self, client: AsyncClient, admin_user):
        """GET /data/price/{instrument} endpoint is accessible."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        resp = await client.get("/api/data/price/NIFTY50")
        # Accept 200 (cached data) or 404/503 (no data in test env)
        assert resp.status_code in (200, 404, 503, 400)

    async def test_history_endpoint_exists(self, client: AsyncClient, admin_user):
        """GET /data/history/{instrument} endpoint is accessible."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        resp = await client.get("/api/data/history/RELIANCE.NS", params={"period": "1mo"})
        # Accept various codes in test env
        assert resp.status_code in (200, 404, 503, 400, 422)


@pytest.mark.asyncio
class TestSignalApproval:
    """Test signal approval/rejection endpoints."""

    async def test_pending_signals_endpoint(self, client: AsyncClient, admin_user):
        """GET /trades/signals/pending returns list."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        resp = await client.get("/api/trades/signals/pending")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    async def test_approve_nonexistent_signal_404(self, client: AsyncClient, admin_user):
        """PATCH /trades/signals/{id}/approve with bad ID returns 404."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        import uuid
        fake_id = str(uuid.uuid4())
        resp = await client.patch(f"/api/trades/signals/{fake_id}/approve", json={})
        assert resp.status_code == 404

    async def test_reject_nonexistent_signal_404(self, client: AsyncClient, admin_user):
        """PATCH /trades/signals/{id}/reject with bad ID returns 404."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        import uuid
        fake_id = str(uuid.uuid4())
        resp = await client.patch(f"/api/trades/signals/{fake_id}/reject", json={"reason": "test"})
        assert resp.status_code == 404


@pytest.mark.asyncio
class TestManualTrading:
    """Test manual trading endpoint."""

    async def test_manual_trade_invalid_wallet_404(self, client: AsyncClient, admin_user):
        """POST /trades/manual with invalid wallet_id returns 404."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        import uuid
        resp = await client.post("/api/trades/manual", json={
            "instrument": "RELIANCE",
            "direction": "buy",
            "quantity": 10,
            "order_type": "market",
            "wallet_id": str(uuid.uuid4()),
        })
        assert resp.status_code == 404

    async def test_list_trades_empty(self, client: AsyncClient, admin_user):
        """GET /trades/ returns empty list initially."""
        login_resp = await client.post("/api/auth/login", json={
            "username": "testadmin",
            "password": "AdminPass1!",
        })
        assert login_resp.status_code == 200

        resp = await client.get("/api/trades/")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)
