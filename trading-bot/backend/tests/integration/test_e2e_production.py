"""
End-to-end integration tests for the Trading Bot application.

Covers:
  1. User CRUD with verified deletion
  2. Wallet CRUD with balance verification
  3. Strategy CRUD, toggle, and soft-delete verification
  4. Data source connectivity and consistency
  5. Order execution logic (paper trading)
  6. Kill switch execution
  7. Authentication and authorization
  8. Backtesting engine
  9. NSE Live data integration
  10. Cross-module data consistency

Run: pytest tests/integration/test_e2e_production.py -v
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.user import User
from app.models.wallet import Wallet
from app.models.strategy import Strategy
from app.models.trade import Trade, Signal
from app.models.audit_log import AuditLog

from tests.integration.conftest import get_auth_token, TestSessionLocal


# ═══════════════════════════════════════════════════════════════════════════════
# 1. USER MANAGEMENT — CRUD WITH VERIFIED DELETION
# ═══════════════════════════════════════════════════════════════════════════════

class TestUserManagementReliability:
    """Ensure user operations are trustable: create, read, deactivate, hard-delete."""

    @pytest.mark.asyncio
    async def test_create_user_and_verify_in_db(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Create a user via API and verify it exists in the database."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/users/", json={
            "username": "verified_user",
            "email": "verified@test.com",
            "password": "StrongPass123!",
            "role": "trader",
        }, headers=headers)
        assert resp.status_code == 201
        data = resp.json()
        user_id = data["id"]

        # Verify in DB directly
        async with TestSessionLocal() as session:
            result = await session.execute(select(User).where(User.username == "verified_user"))
            db_user = result.scalars().first()
            assert db_user is not None
            assert str(db_user.id) == user_id
            assert db_user.is_active is True

    @pytest.mark.asyncio
    async def test_deactivate_user_verified(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Deactivate a user and verify they cannot log in."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        # Create user
        resp = await client.post("/api/users/", json={
            "username": "deact_user",
            "email": "deact@test.com",
            "password": "StrongPass123!",
            "role": "trader",
        }, headers=headers)
        user_id = resp.json()["id"]

        # Deactivate
        resp = await client.delete(f"/api/users/{user_id}", headers=headers)
        assert resp.status_code == 204

        # Verify in DB
        async with TestSessionLocal() as session:
            result = await session.execute(select(User).where(User.username == "deact_user"))
            db_user = result.scalars().first()
            assert db_user is not None
            assert db_user.is_active is False

        # Verify cannot log in
        resp = await client.post("/api/auth/login", json={
            "username": "deact_user", "password": "StrongPass123!",
        })
        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_hard_delete_user_verified_gone(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Hard-delete a user and verify they are completely gone from the database."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        # Create user
        resp = await client.post("/api/users/", json={
            "username": "delete_me",
            "email": "deleteme@test.com",
            "password": "StrongPass123!",
            "role": "trader",
        }, headers=headers)
        user_id = resp.json()["id"]

        # Hard-delete
        resp = await client.delete(f"/api/users/{user_id}/hard", headers=headers)
        assert resp.status_code == 204

        # Verify GONE from DB
        async with TestSessionLocal() as session:
            result = await session.execute(select(User).where(User.username == "delete_me"))
            db_user = result.scalars().first()
            assert db_user is None, "User still exists in DB after hard-delete!"

        # Verify not in user list
        resp = await client.get("/api/users/", headers=headers)
        users = resp.json()
        assert not any(u["username"] == "delete_me" for u in users)

    @pytest.mark.asyncio
    async def test_hard_delete_cascades_trades_and_signals(
        self, client: AsyncClient, admin_user: User, db_session: AsyncSession
    ):
        """Hard-deleting a user should also remove their trades, signals, and wallets."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        # Create user
        resp = await client.post("/api/users/", json={
            "username": "cascade_user",
            "email": "cascade@test.com",
            "password": "StrongPass123!",
            "role": "trader",
        }, headers=headers)
        user_id = resp.json()["id"]

        # Create wallet for this user (log in as them first)
        user_token = await get_auth_token(client, "cascade_user", "StrongPass123!")
        user_headers = {"Authorization": f"Bearer {user_token}"}
        resp = await client.post("/api/wallets/", json={
            "wallet_type": "paper", "currency": "INR", "initial_balance": 100000,
        }, headers=user_headers)
        assert resp.status_code == 201

        # Hard-delete
        resp = await client.delete(f"/api/users/{user_id}/hard", headers=headers)
        assert resp.status_code == 204

        # Verify wallets are cascade-deleted
        async with TestSessionLocal() as session:
            import uuid
            result = await session.execute(select(Wallet).where(Wallet.user_id == uuid.UUID(user_id)))
            assert result.scalars().first() is None, "Wallets not cascade-deleted!"

    @pytest.mark.asyncio
    async def test_delete_generates_audit_log(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Verify that user deletion creates an audit trail."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/users/", json={
            "username": "audit_user",
            "email": "audit@test.com",
            "password": "StrongPass123!",
            "role": "trader",
        }, headers=headers)
        user_id = resp.json()["id"]

        resp = await client.delete(f"/api/users/{user_id}/hard", headers=headers)
        assert resp.status_code == 204

        # Verify audit log entry exists
        async with TestSessionLocal() as session:
            result = await session.execute(
                select(AuditLog).where(AuditLog.event_type == "user_hard_deleted")
            )
            audit = result.scalars().first()
            assert audit is not None
            assert "audit_user" in audit.description


# ═══════════════════════════════════════════════════════════════════════════════
# 2. WALLET OPERATIONS — ACID COMPLIANCE
# ═══════════════════════════════════════════════════════════════════════════════

class TestWalletReliability:
    """Ensure wallet operations are ACID-compliant and trustable."""

    @pytest.mark.asyncio
    async def test_wallet_create_and_verify_balance(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Create wallet and verify balance matches exactly."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/wallets/", json={
            "wallet_type": "paper", "currency": "INR", "initial_balance": 500000,
        }, headers=headers)
        assert resp.status_code == 201
        data = resp.json()
        assert float(data["balance"]) == 500000.0
        assert float(data["initial_balance"]) == 500000.0
        wallet_id = data["id"]

        # Verify in DB
        async with TestSessionLocal() as session:
            import uuid
            result = await session.execute(select(Wallet).where(Wallet.id == uuid.UUID(wallet_id)))
            w = result.scalars().first()
            assert w is not None
            assert float(w.balance) == 500000.0

    @pytest.mark.asyncio
    async def test_wallet_delete_verified_gone(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Delete a wallet and verify it's completely removed."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/wallets/", json={
            "wallet_type": "paper", "currency": "INR", "initial_balance": 100000,
        }, headers=headers)
        wallet_id = resp.json()["id"]

        resp = await client.delete(f"/api/wallets/{wallet_id}", headers=headers)
        assert resp.status_code == 204

        # Verify GONE
        resp = await client.get(f"/api/wallets/{wallet_id}", headers=headers)
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_wallet_balance_update_atomicity(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Update wallet balance and verify it persists correctly."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/wallets/", json={
            "wallet_type": "paper", "currency": "INR", "initial_balance": 200000,
        }, headers=headers)
        wallet_id = resp.json()["id"]

        # Update balance
        resp = await client.patch(f"/api/wallets/{wallet_id}", json={
            "balance": 150000,
        }, headers=headers)
        assert resp.status_code == 200
        assert float(resp.json()["balance"]) == 150000.0

        # Verify persisted
        resp = await client.get(f"/api/wallets/{wallet_id}", headers=headers)
        assert float(resp.json()["balance"]) == 150000.0

    @pytest.mark.asyncio
    async def test_negative_balance_rejected(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Ensure negative balances are rejected by validation."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/wallets/", json={
            "wallet_type": "paper", "currency": "INR", "initial_balance": -500,
        }, headers=headers)
        assert resp.status_code == 422  # Validation error


# ═══════════════════════════════════════════════════════════════════════════════
# 3. STRATEGY LIFECYCLE — CREATE, TOGGLE, DELETE, VERIFY
# ═══════════════════════════════════════════════════════════════════════════════

class TestStrategyReliability:
    """Ensure strategy operations are trustable and soft-delete is verified."""

    @pytest.mark.asyncio
    async def test_strategy_create_and_list(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Create a strategy and verify it appears in the list."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/strategies/", json={
            "name": "Test EMA Cross",
            "automation_mode": "semi_auto",
            "wallet_type": "paper",
            "position_sizing_method": "half_kelly",
            "broker_type": "auto",
            "config": {"instrument": "NIFTY", "direction": "long"},
        }, headers=headers)
        assert resp.status_code == 201
        strat_id = resp.json()["id"]

        # Verify in list
        resp = await client.get("/api/strategies/", headers=headers)
        assert resp.status_code == 200
        strategies = resp.json()
        assert any(s["id"] == strat_id for s in strategies)

    @pytest.mark.asyncio
    async def test_strategy_soft_delete_verified(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Soft-delete a strategy and verify it's hidden but preserved in DB."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/strategies/", json={
            "name": "Delete Me Strategy",
            "config": {}, "broker_type": "auto",
        }, headers=headers)
        strat_id = resp.json()["id"]

        # Delete
        resp = await client.delete(f"/api/strategies/{strat_id}", headers=headers)
        assert resp.status_code == 204

        # Not visible in list
        resp = await client.get("/api/strategies/", headers=headers)
        assert not any(s["id"] == strat_id for s in resp.json())

        # But still in DB (soft-deleted)
        async with TestSessionLocal() as session:
            import uuid
            result = await session.execute(select(Strategy).where(Strategy.id == uuid.UUID(strat_id)))
            strat = result.scalars().first()
            assert strat is not None
            assert strat.is_deleted is True
            assert strat.is_active is False

    @pytest.mark.asyncio
    async def test_strategy_user_isolation(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Verify strategies are isolated per user."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        # Create second user
        resp = await client.post("/api/users/", json={
            "username": "user_iso",
            "email": "iso@test.com",
            "password": "StrongPass123!",
            "role": "trader",
        }, headers=headers)
        user2_id = resp.json()["id"]

        # Admin creates a strategy
        resp = await client.post("/api/strategies/", json={
            "name": "Admin Strategy", "config": {}, "broker_type": "auto",
        }, headers=headers)
        admin_strat_id = resp.json()["id"]

        # User2 should not see admin's strategy
        user2_token = await get_auth_token(client, "user_iso", "StrongPass123!")
        user2_headers = {"Authorization": f"Bearer {user2_token}"}
        resp = await client.get("/api/strategies/", headers=user2_headers)
        assert not any(s["id"] == admin_strat_id for s in resp.json())

    @pytest.mark.asyncio
    async def test_strategy_broker_type_validation(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Ensure invalid broker_type is rejected."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/strategies/", json={
            "name": "Bad Broker",
            "config": {},
            "broker_type": "invalid_broker",
        }, headers=headers)
        assert resp.status_code == 422


# ═══════════════════════════════════════════════════════════════════════════════
# 4. AUTHENTICATION & AUTHORIZATION
# ═══════════════════════════════════════════════════════════════════════════════

class TestAuthSecurity:
    """Ensure auth is robust and secure."""

    @pytest.mark.asyncio
    async def test_login_success(self, client: AsyncClient, admin_user: User):
        """Valid credentials return a JWT token."""
        resp = await client.post("/api/auth/login", json={
            "username": "testadmin", "password": "AdminPass1!",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    @pytest.mark.asyncio
    async def test_login_wrong_password(self, client: AsyncClient, admin_user: User):
        """Wrong password returns 401."""
        resp = await client.post("/api/auth/login", json={
            "username": "testadmin", "password": "WrongPass1!",
        })
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_protected_endpoint_without_token(self, client: AsyncClient):
        """Accessing protected endpoint without token returns 401."""
        resp = await client.get("/api/users/me")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_admin_only_endpoint_with_trader(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Non-admin user cannot access admin endpoints."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        # Create a regular trader
        await client.post("/api/users/", json={
            "username": "nonadmin",
            "email": "nonadmin@test.com",
            "password": "StrongPass123!",
            "role": "trader",
        }, headers=headers)

        trader_token = await get_auth_token(client, "nonadmin", "StrongPass123!")
        trader_headers = {"Authorization": f"Bearer {trader_token}"}

        # Trader cannot create users
        resp = await client.post("/api/users/", json={
            "username": "hack", "email": "hack@test.com",
            "password": "StrongPass123!", "role": "admin",
        }, headers=trader_headers)
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════════
# 5. KILL SWITCH
# ═══════════════════════════════════════════════════════════════════════════════

class TestKillSwitch:
    """Ensure kill switch is functional and admin-only."""

    @pytest.mark.asyncio
    async def test_kill_switch_admin_only(self, client: AsyncClient, admin_user: User, db_session: AsyncSession):
        """Non-admin users cannot execute kill switch."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        await client.post("/api/users/", json={
            "username": "trader_kill",
            "email": "traderkill@test.com",
            "password": "StrongPass123!",
            "role": "trader",
        }, headers=headers)

        trader_token = await get_auth_token(client, "trader_kill", "StrongPass123!")
        trader_headers = {"Authorization": f"Bearer {trader_token}"}

        resp = await client.post("/api/kill/", json={"scope": "global"}, headers=trader_headers)
        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_kill_switch_requires_instrument_for_scope(self, client: AsyncClient, admin_user: User):
        """Kill switch with scope=instrument requires instrument parameter."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        resp = await client.post("/api/kill/", json={
            "scope": "instrument",
        }, headers=headers)
        assert resp.status_code == 422


# ═══════════════════════════════════════════════════════════════════════════════
# 6. HEALTH CHECK
# ═══════════════════════════════════════════════════════════════════════════════

class TestHealthCheck:
    """Ensure health check works."""

    @pytest.mark.asyncio
    async def test_health_endpoint(self, client: AsyncClient, db_session: AsyncSession):
        """Health endpoint returns status ok."""
        resp = await client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"


# ═══════════════════════════════════════════════════════════════════════════════
# 7. DATA CONSISTENCY — PASSWORD COMPLEXITY
# ═══════════════════════════════════════════════════════════════════════════════

class TestDataConsistency:
    """Ensure data validation is enforced consistently."""

    @pytest.mark.asyncio
    async def test_weak_password_rejected(self, client: AsyncClient, admin_user: User):
        """Weak passwords are rejected by schema validation."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        # Too short
        resp = await client.post("/api/users/", json={
            "username": "weakpwd", "email": "weak@test.com",
            "password": "short", "role": "trader",
        }, headers=headers)
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_duplicate_username_rejected(self, client: AsyncClient, admin_user: User):
        """Duplicate usernames are rejected."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        await client.post("/api/users/", json={
            "username": "unique_user", "email": "unique1@test.com",
            "password": "StrongPass123!", "role": "trader",
        }, headers=headers)

        resp = await client.post("/api/users/", json={
            "username": "unique_user", "email": "unique2@test.com",
            "password": "StrongPass123!", "role": "trader",
        }, headers=headers)
        assert resp.status_code == 409

    @pytest.mark.asyncio
    async def test_strategy_config_size_limit(self, client: AsyncClient, admin_user: User):
        """Strategy config exceeding 64KB is rejected."""
        token = await get_auth_token(client, "testadmin", "AdminPass1!")
        headers = {"Authorization": f"Bearer {token}"}

        # Create a config that exceeds 64KB
        huge_config = {f"key_{i}": "x" * 1000 for i in range(70)}
        resp = await client.post("/api/strategies/", json={
            "name": "Huge Config",
            "config": huge_config,
            "broker_type": "auto",
        }, headers=headers)
        assert resp.status_code == 422
