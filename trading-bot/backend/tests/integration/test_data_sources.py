"""Integration tests for data source endpoints."""
import pytest
from unittest.mock import patch, MagicMock
from httpx import AsyncClient

from tests.integration.conftest import get_auth_token


@pytest.mark.asyncio
async def test_get_data_sources(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get(
        "/api/data/sources",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "sources" in data
    assert "active_sources" in data
    assert isinstance(data["sources"], list)
    assert len(data["sources"]) >= 2  # kite + delta at minimum


@pytest.mark.asyncio
async def test_get_data_sources_requires_auth(client: AsyncClient):
    resp = await client.get("/api/data/sources")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_get_price_nse_live(client: AsyncClient, admin_user):
    """Price endpoint with nse_live source."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")

    with patch(
        "app.data.nse_data.get_realtime_price",
        return_value={
            "open": 100.0,
            "high": 105.0,
            "low": 99.0,
            "close": 103.0,
            "volume": 1000000,
            "last_price": 103.0,
            "timestamp": "2024-01-01T10:00:00",
            "source": "nse_live",
        },
    ):
        resp = await client.get(
            "/api/data/price/NIFTY?source=nse_live",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["instrument"] == "NIFTY"
        assert data["source"] == "nse_live"
        assert data["close"] == 103.0


@pytest.mark.asyncio
async def test_get_price_not_found(client: AsyncClient, admin_user):
    """When no data source has data, return 404."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")

    with patch(
        "app.data.nse_data.get_realtime_price",
        return_value=None,
    ):
        resp = await client.get(
            "/api/data/price/UNKNOWN",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_history_nse_live(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")

    with patch(
        "app.data.nse_data.get_historical_data",
        return_value=[
            {"date": "2024-01-01", "open": 100, "high": 105, "low": 99, "close": 103, "volume": 1000, "source": "nse_live"},
            {"date": "2024-01-02", "open": 103, "high": 108, "low": 102, "close": 107, "volume": 1200, "source": "nse_live"},
        ],
    ):
        resp = await client.get(
            "/api/data/history/NIFTY?source=nse_live",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["instrument"] == "NIFTY"
        assert data["source"] == "nse_live"
        assert data["count"] == 2
        assert len(data["bars"]) == 2


@pytest.mark.asyncio
async def test_compare_prices(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")

    with patch(
        "app.data.nse_data.get_realtime_price",
        return_value={
            "open": 100.0,
            "high": 105.0,
            "low": 99.0,
            "close": 103.0,
            "volume": 1000000,
            "last_price": 103.0,
            "timestamp": "2024-01-01T10:00:00",
            "source": "nse_live",
        },
    ):
        resp = await client.get(
            "/api/data/price/NIFTY/compare",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["instrument"] == "NIFTY"
        assert "prices" in data
        assert "nse_live" in data["prices"]


@pytest.mark.asyncio
async def test_list_instruments(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")

    resp = await client.get(
        "/api/data/instruments",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "instruments" in data


@pytest.mark.asyncio
async def test_get_data_logs(client: AsyncClient, admin_user):
    token = await get_auth_token(client, "testadmin", "AdminPass1!")
    resp = await client.get(
        "/api/data/logs?limit=10",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_get_price_nse_error_fallback(client: AsyncClient, admin_user):
    """When NSE fails on 'auto' source, should fall through to cache."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")

    with patch(
        "app.data.nse_data.get_realtime_price",
        side_effect=Exception("Network error"),
    ):
        resp = await client.get(
            "/api/data/price/NIFTY?source=auto",
            headers={"Authorization": f"Bearer {token}"},
        )
        # Falls through to cache, which is empty -> 404
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_price_nse_error_explicit(client: AsyncClient, admin_user):
    """When NSE fails and source is explicitly nse_live, return 502."""
    token = await get_auth_token(client, "testadmin", "AdminPass1!")

    with patch(
        "app.data.nse_data.get_realtime_price",
        side_effect=Exception("Network error"),
    ):
        resp = await client.get(
            "/api/data/price/NIFTY?source=nse_live",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 502
