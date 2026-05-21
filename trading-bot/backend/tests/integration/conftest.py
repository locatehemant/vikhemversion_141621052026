"""
Pytest fixtures for integration tests.
Uses an in-memory SQLite async database (aiosqlite) for isolation.
Overrides the FastAPI dependency to point to the test database.
"""
import asyncio
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app.main import create_app
from app.core.database import Base, get_session
from app.core.security import hash_password
from app.models.user import User
from app.api.deps import get_redis, get_broker_registry

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"

test_engine = create_async_engine(TEST_DB_URL, echo=False)
TestSessionLocal = async_sessionmaker(test_engine, expire_on_commit=False)


async def override_get_session():
    async with TestSessionLocal() as session:
        yield session


async def override_get_redis():
    """Return an AsyncMock Redis client instead of connecting to real Redis."""
    from unittest.mock import AsyncMock
    mock = AsyncMock()
    mock.get.return_value = None
    mock.set.return_value = True
    mock.setex.return_value = True
    mock.incr.return_value = 1
    mock.expire.return_value = True
    mock.exists.return_value = 0
    mock.delete.return_value = 1
    mock.publish.return_value = 0
    mock.aclose = AsyncMock()
    return mock


def override_get_broker_registry():
    """Return a mock broker registry (no real brokers needed in tests)."""
    from unittest.mock import AsyncMock, MagicMock
    mock_broker = AsyncMock()
    mock_broker.cancel_all_orders = AsyncMock(return_value=[])
    mock_broker.close_all_positions = AsyncMock(return_value=[])
    return {"kite": mock_broker}


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    """Reset the module-level rate limiter storage before each test."""
    try:
        from app.api.endpoints.auth import limiter as _auth_limiter
        if hasattr(_auth_limiter, "_storage") and hasattr(_auth_limiter._storage, "reset"):
            _auth_limiter._storage.reset()
    except Exception:
        pass
    yield


async def override_get_session():
    async with TestSessionLocal() as session:
        yield session


@pytest_asyncio.fixture(scope="function")
async def db_session():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with TestSessionLocal() as session:
        yield session
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture(scope="function")
async def client(db_session):
    app = create_app()
    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_redis] = override_get_redis
    app.dependency_overrides[get_broker_registry] = override_get_broker_registry
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_user(db_session: AsyncSession):
    user = User(
        username="testadmin",
        email="admin@test.com",
        hashed_password=hash_password("AdminPass1!"),
        role="admin",
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def regular_user(db_session: AsyncSession):
    user = User(
        username="testuser",
        email="user@test.com",
        hashed_password=hash_password("UserPass1!"),
        role="user",
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def get_auth_token(client: AsyncClient, username: str, password: str) -> str:
    resp = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return resp.json()["access_token"]
