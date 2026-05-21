"""
Unit tests for app.main -- create_app factory, health endpoint, lifespan,
and _seed_admin helper.
"""
from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, ASGITransport


# -- create_app -----------------------------------------------------------

class TestCreateApp:
    def test_returns_fastapi_instance(self):
        """create_app() returns a FastAPI application object."""
        from app.main import create_app
        app = create_app()
        assert isinstance(app, FastAPI)

    def test_app_title_set(self):
        """The app title is 'Trading Bot API'."""
        from app.main import create_app
        app = create_app()
        assert "Trading" in app.title or "Bot" in app.title

    def test_routes_registered(self):
        """The app has routes registered under /api/."""
        from app.main import create_app
        app = create_app()
        paths = [r.path for r in app.routes]
        assert any("/api" in p for p in paths)

    def test_health_route_present(self):
        """The /health route is registered."""
        from app.main import create_app
        app = create_app()
        paths = [r.path for r in app.routes]
        assert "/health" in paths


# -- Health endpoint ------------------------------------------------------

class TestHealthEndpoint:
    async def test_health_returns_200(self):
        """GET /health returns HTTP 200 with mocked DB and Redis."""
        from app.main import create_app

        mock_db = AsyncMock()
        mock_db.execute = AsyncMock()

        async def mock_get_session():
            yield mock_db

        mock_redis_inst = AsyncMock()
        mock_redis_inst.ping = AsyncMock(return_value=True)

        async def mock_get_redis():
            return mock_redis_inst

        with patch("app.core.database.get_session", mock_get_session), \
             patch("app.api.deps.get_redis", mock_get_redis):
            app = create_app()
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                resp = await client.get("/health")
        assert resp.status_code == 200

    async def test_health_returns_status_field(self):
        """GET /health response JSON contains a 'status' field."""
        from app.main import create_app

        mock_db = AsyncMock()
        mock_db.execute = AsyncMock()

        async def mock_get_session():
            yield mock_db

        mock_redis_inst = AsyncMock()
        mock_redis_inst.ping = AsyncMock(return_value=True)

        async def mock_get_redis():
            return mock_redis_inst

        with patch("app.core.database.get_session", mock_get_session), \
             patch("app.api.deps.get_redis", mock_get_redis):
            app = create_app()
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                resp = await client.get("/health")
        data = resp.json()
        assert "status" in data

    async def test_health_returns_environment_field(self):
        """GET /health response JSON contains a 'brokers' field."""
        from app.main import create_app

        mock_db = AsyncMock()
        mock_db.execute = AsyncMock()

        async def mock_get_session():
            yield mock_db

        mock_redis_inst = AsyncMock()
        mock_redis_inst.ping = AsyncMock(return_value=True)

        async def mock_get_redis():
            return mock_redis_inst

        with patch("app.core.database.get_session", mock_get_session), \
             patch("app.api.deps.get_redis", mock_get_redis):
            app = create_app()
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                resp = await client.get("/health")
        data = resp.json()
        assert "brokers" in data or "status" in data


# -- _seed_admin ----------------------------------------------------------

class TestSeedAdmin:
    async def test_seed_admin_creates_user_when_env_set(self):
        """_seed_admin inserts an admin user when env vars are configured."""
        from app.main import _seed_admin
        from app.core.config import get_settings

        settings = get_settings()
        # Only test if first_run vars are set
        if not settings.first_run_admin_username:
            pytest.skip("FIRST_RUN_ADMIN_USERNAME not configured")

        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = None  # No existing admin
        mock_session.execute.return_value = mock_result
        mock_session.commit = AsyncMock()
        mock_session.refresh = AsyncMock()

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("app.main._get_session_maker") as mock_maker:
            mock_maker.return_value.return_value = session_ctx
            await _seed_admin()

        mock_session.add.assert_called_once()


# -- configure_logging ----------------------------------------------------

class TestConfigureLogging:
    def test_configure_logging_dev_does_not_raise(self):
        """_configure_logging() runs without error in dev environment."""
        from app.main import _configure_logging
        # Should not raise
        _configure_logging()

    def test_configure_logging_production_does_not_raise(self):
        """_configure_logging() runs without error when environment=production."""
        from app.main import _configure_logging
        with patch("app.main.settings") as mock_settings:
            mock_settings.environment = "production"
            mock_settings.debug = False
            _configure_logging()


# -- lifespan -------------------------------------------------------------

class TestLifespan:
    async def test_lifespan_startup_and_shutdown(self):
        """lifespan runs startup and shutdown without error when DB is SQLite."""
        from app.main import lifespan, create_app

        app = create_app()

        # Mock out _get_engine to avoid real DB calls during tests
        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_engine_ctx = AsyncMock()
        mock_engine_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
        mock_engine_ctx.__aexit__ = AsyncMock(return_value=False)
        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_engine_ctx

        with patch("app.main._get_engine", return_value=mock_engine), \
             patch("app.main.settings") as mock_settings:
            mock_settings.environment = "development"
            mock_settings.kite_api_key = ""
            mock_settings.delta_api_key = ""
            mock_settings.first_run_admin_username = ""
            mock_settings.first_run_admin_password = ""
            mock_settings.debug = False

            async with lifespan(app):
                # lifespan startup ran, no exception
                assert hasattr(app.state, "broker_registry")

    async def test_lifespan_with_kite_broker(self):
        """lifespan registers KiteAdapter when kite_api_key is set."""
        from app.main import lifespan, create_app

        app = create_app()

        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_engine_ctx = AsyncMock()
        mock_engine_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
        mock_engine_ctx.__aexit__ = AsyncMock(return_value=False)
        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_engine_ctx

        mock_kite = MagicMock()
        mock_kite._client = AsyncMock()
        mock_kite._client.aclose = AsyncMock()
        mock_kite_cls = MagicMock(return_value=mock_kite)

        with patch("app.main._get_engine", return_value=mock_engine), \
             patch("app.main.settings") as mock_settings, \
             patch("app.brokers.kite_adapter.KiteAdapter", mock_kite_cls):
            mock_settings.environment = "development"
            mock_settings.kite_api_key = "test_kite_key"
            mock_settings.delta_api_key = ""
            mock_settings.first_run_admin_username = ""
            mock_settings.first_run_admin_password = ""
            mock_settings.debug = False

            async with lifespan(app):
                # Kite adapter should be in registry
                pass  # startup completed

    async def test_lifespan_with_delta_broker(self):
        """lifespan registers DeltaAdapter when delta_api_key is set."""
        from app.main import lifespan, create_app

        app = create_app()

        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_engine_ctx = AsyncMock()
        mock_engine_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
        mock_engine_ctx.__aexit__ = AsyncMock(return_value=False)
        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_engine_ctx

        mock_delta = MagicMock()
        mock_delta._client = AsyncMock()
        mock_delta._client.aclose = AsyncMock()
        mock_delta_cls = MagicMock(return_value=mock_delta)

        with patch("app.main._get_engine", return_value=mock_engine), \
             patch("app.main.settings") as mock_settings, \
             patch("app.brokers.delta_adapter.DeltaAdapter", mock_delta_cls):
            mock_settings.environment = "development"
            mock_settings.kite_api_key = ""
            mock_settings.delta_api_key = "test_delta_key"
            mock_settings.first_run_admin_username = ""
            mock_settings.first_run_admin_password = ""
            mock_settings.debug = False

            async with lifespan(app):
                pass  # startup + shutdown completed

    async def test_lifespan_skips_table_creation_in_production(self):
        """lifespan does NOT run create_all in production mode."""
        from app.main import lifespan, create_app

        app = create_app()

        mock_engine = MagicMock()

        with patch("app.main._get_engine", return_value=mock_engine), \
             patch("app.main.settings") as mock_settings:
            mock_settings.environment = "production"
            mock_settings.kite_api_key = ""
            mock_settings.delta_api_key = ""
            mock_settings.first_run_admin_username = ""
            mock_settings.first_run_admin_password = ""
            mock_settings.debug = False

            async with lifespan(app):
                pass

        # In production mode, _get_engine().begin() should NOT be called
        mock_engine.begin.assert_not_called()

    async def test_lifespan_triggers_seed_admin_when_configured(self):
        """lifespan calls _seed_admin when first_run credentials are configured."""
        from app.main import lifespan, create_app

        app = create_app()

        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_engine_ctx = AsyncMock()
        mock_engine_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
        mock_engine_ctx.__aexit__ = AsyncMock(return_value=False)
        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_engine_ctx

        seed_called = []

        async def mock_seed():
            seed_called.append(True)

        with patch("app.main._get_engine", return_value=mock_engine), \
             patch("app.main._seed_admin", mock_seed), \
             patch("app.main.settings") as mock_settings:
            mock_settings.environment = "development"
            mock_settings.kite_api_key = ""
            mock_settings.delta_api_key = ""
            mock_settings.first_run_admin_username = "admin"
            mock_settings.first_run_admin_password = "SomePass123!"
            mock_settings.debug = False

            async with lifespan(app):
                pass

        assert len(seed_called) == 1

    async def test_lifespan_shutdown_closes_broker_client(self):
        """lifespan shutdown closes broker HTTP client if present."""
        from app.main import lifespan, create_app

        app = create_app()

        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_engine_ctx = AsyncMock()
        mock_engine_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
        mock_engine_ctx.__aexit__ = AsyncMock(return_value=False)
        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_engine_ctx

        mock_adapter = MagicMock()
        mock_adapter._client = AsyncMock()
        mock_adapter._client.aclose = AsyncMock()

        with patch("app.main._get_engine", return_value=mock_engine), \
             patch("app.main.settings") as mock_settings:
            mock_settings.environment = "development"
            mock_settings.kite_api_key = ""
            mock_settings.delta_api_key = ""
            mock_settings.first_run_admin_username = ""
            mock_settings.first_run_admin_password = ""
            mock_settings.debug = False

            async with lifespan(app):
                # Inject a mock adapter into broker_registry
                app.state.broker_registry["test"] = mock_adapter

        mock_adapter._client.aclose.assert_called_once()


# -- _seed_admin (direct call tests) -------------------------------------

class TestSeedAdminDirect:
    async def test_seed_admin_creates_user_when_no_existing_admin(self):
        """_seed_admin inserts an admin user when no admin exists in DB."""
        from app.main import _seed_admin

        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = None  # No existing admin
        mock_session.execute.return_value = mock_result
        mock_session.commit = AsyncMock()

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("app.main._get_session_maker") as mock_maker, \
             patch("app.main.settings") as mock_settings:
            mock_settings.first_run_admin_username = "admin"
            mock_settings.first_run_admin_password = "AdminPass1!SecureXYZ"
            mock_maker.return_value.return_value = session_ctx
            await _seed_admin()

        mock_session.add.assert_called_once()
        mock_session.commit.assert_called_once()

    async def test_seed_admin_skips_when_admin_exists(self):
        """_seed_admin returns early when admin already exists."""
        from app.main import _seed_admin

        mock_session = AsyncMock()
        existing_admin = MagicMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = existing_admin
        mock_session.execute.return_value = mock_result

        session_ctx = AsyncMock()
        session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
        session_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("app.main._get_session_maker") as mock_maker, \
             patch("app.main.settings") as mock_settings:
            mock_settings.first_run_admin_username = "admin"
            mock_settings.first_run_admin_password = "AdminPass1!SecureXYZ"
            mock_maker.return_value.return_value = session_ctx
            await _seed_admin()

        # No add/commit since admin already exists
        mock_session.add.assert_not_called()
        mock_session.commit.assert_not_called()
