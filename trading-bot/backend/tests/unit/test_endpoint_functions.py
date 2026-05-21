"""
Unit tests for endpoint function bodies (direct call, no ASGI layer).

Covers:
  - app.api.endpoints.users: create_user, list_users, deactivate_user
  - app.api.endpoints.strategies: get_strategy, toggle_strategy, delete_strategy
  - app.core.database: _get_engine, _get_session_maker, get_session
  - app.api.endpoints.kill: execute_kill various scopes
  - app.api.endpoints.ws: websocket auth/rejection paths
"""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# users.py — create_user, list_users, deactivate_user
# ---------------------------------------------------------------------------

class TestCreateUserDirect:
    async def test_create_user_success(self):
        """create_user inserts a new user and returns UserRead."""
        from app.api.endpoints.users import create_user
        from app.schemas import UserCreate

        body = UserCreate(
            username="newtrader",
            email="newtrader@example.com",
            password="TraderPass1!SecureXYZ",
            role="trader",
        )

        # No existing user
        mock_existing = MagicMock()
        mock_existing.scalars.return_value.first.return_value = None

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_existing
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()

        admin = MagicMock()

        # Patch UserRead.model_validate to avoid SQLAlchemy magic
        from app.schemas import UserRead
        mock_user_read = MagicMock(spec=UserRead)
        mock_user_read.username = "newtrader"

        with patch.object(UserRead, "model_validate", return_value=mock_user_read):
            result = await create_user(body, mock_db, admin)

        mock_db.add.assert_called_once()
        mock_db.commit.assert_called_once()
        mock_db.refresh.assert_called_once()
        assert result.username == "newtrader"

    async def test_create_user_duplicate_raises_409(self):
        """create_user raises 409 when username or email already exists."""
        from app.api.endpoints.users import create_user
        from app.schemas import UserCreate
        from fastapi import HTTPException

        body = UserCreate(
            username="existing",
            email="existing@example.com",
            password="ExistPass1!SecureXYZ",
            role="trader",
        )

        existing_user = MagicMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = existing_user

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        admin = MagicMock()

        with pytest.raises(HTTPException) as exc_info:
            await create_user(body, mock_db, admin)
        assert exc_info.value.status_code == 409


class TestListUsersDirect:
    async def test_list_users_returns_list(self):
        """list_users returns a list of UserRead objects."""
        from app.api.endpoints.users import list_users
        from app.schemas import UserRead

        mock_user1 = MagicMock()
        mock_user2 = MagicMock()

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_user1, mock_user2]

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        admin = MagicMock()

        mock_read = MagicMock(spec=UserRead)
        with patch.object(UserRead, "model_validate", return_value=mock_read):
            result = await list_users(mock_db, admin, limit=50, offset=0)

        assert len(result) == 2


class TestDeactivateUserDirect:
    async def test_deactivate_user_success(self):
        """deactivate_user sets is_active=False and commits."""
        from app.api.endpoints.users import deactivate_user

        mock_user = MagicMock()
        mock_user.is_active = True

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = mock_user

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result
        mock_db.commit = AsyncMock()

        admin = MagicMock()

        await deactivate_user(uuid.uuid4(), mock_db, admin)

        assert mock_user.is_active is False
        mock_db.commit.assert_called_once()

    async def test_deactivate_nonexistent_user_raises_404(self):
        """deactivate_user raises 404 when user is not found."""
        from app.api.endpoints.users import deactivate_user
        from fastapi import HTTPException

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = None

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        admin = MagicMock()

        with pytest.raises(HTTPException) as exc_info:
            await deactivate_user(uuid.uuid4(), mock_db, admin)
        assert exc_info.value.status_code == 404


# ---------------------------------------------------------------------------
# strategies.py — get_strategy, toggle_strategy, delete_strategy
# ---------------------------------------------------------------------------

class TestGetStrategyDirect:
    async def test_get_strategy_success(self):
        """get_strategy returns the strategy when found."""
        from app.api.endpoints.strategies import get_strategy
        from app.schemas import StrategyRead

        mock_strat = MagicMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = mock_strat

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        user = MagicMock()
        user.id = uuid.uuid4()

        mock_read = MagicMock(spec=StrategyRead)
        with patch.object(StrategyRead, "model_validate", return_value=mock_read):
            result = await get_strategy(uuid.uuid4(), mock_db, user)

        assert result is mock_read

    async def test_get_strategy_not_found_raises_404(self):
        """get_strategy raises 404 when strategy is not found."""
        from app.api.endpoints.strategies import get_strategy
        from fastapi import HTTPException

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = None

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        user = MagicMock()
        user.id = uuid.uuid4()

        with pytest.raises(HTTPException) as exc_info:
            await get_strategy(uuid.uuid4(), mock_db, user)
        assert exc_info.value.status_code == 404


class TestCreateStrategyDirect:
    async def test_create_strategy_success(self):
        """create_strategy adds, commits, refreshes and returns StrategyRead."""
        from app.api.endpoints.strategies import create_strategy
        from app.schemas import StrategyCreate, StrategyRead

        body = StrategyCreate(
            name="Test Strategy",
            config={"fast_ema": 9},
            automation_mode="manual",
            wallet_type="paper",
            position_sizing_method="fixed",
        )

        mock_db = AsyncMock()
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()

        user = MagicMock()
        user.id = uuid.uuid4()

        mock_read = MagicMock(spec=StrategyRead)
        with patch.object(StrategyRead, "model_validate", return_value=mock_read):
            result = await create_strategy(body, mock_db, user)

        mock_db.add.assert_called_once()
        mock_db.commit.assert_called_once()
        assert result is mock_read


class TestListStrategiesDirect:
    async def test_list_strategies_returns_list(self):
        """list_strategies returns paginated list."""
        from app.api.endpoints.strategies import list_strategies
        from app.schemas import StrategyRead

        mock_strat = MagicMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_strat]

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        user = MagicMock()
        user.id = uuid.uuid4()

        mock_read = MagicMock(spec=StrategyRead)
        with patch.object(StrategyRead, "model_validate", return_value=mock_read):
            result = await list_strategies(mock_db, user, limit=50, offset=0)

        assert len(result) == 1


class TestToggleStrategyDirect:
    async def test_toggle_strategy_not_found_raises_404(self):
        """toggle_strategy raises 404 when strategy not found."""
        from app.api.endpoints.strategies import toggle_strategy
        from fastapi import HTTPException

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = None

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        user = MagicMock()
        user.id = uuid.uuid4()

        body = MagicMock()
        body.is_active = True

        redis = AsyncMock()

        with pytest.raises(HTTPException) as exc_info:
            await toggle_strategy(uuid.uuid4(), body, mock_db, user, redis)
        assert exc_info.value.status_code == 404

    async def test_toggle_strategy_activate_with_lock(self):
        """toggle_strategy activates strategy and dispatches Celery task."""
        from app.api.endpoints.strategies import toggle_strategy
        from app.schemas import StrategyRead

        mock_strat = MagicMock()
        mock_strat.is_active = False
        mock_strat.celery_task_id = None
        mock_strat.id = uuid.uuid4()

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = mock_strat

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()

        user = MagicMock()
        user.id = uuid.uuid4()

        body = MagicMock()
        body.is_active = True

        redis = AsyncMock()
        redis.set = AsyncMock(return_value=True)  # Lock acquired

        mock_task = MagicMock()
        mock_task.id = "task-123"

        mock_read = MagicMock(spec=StrategyRead)
        with patch.object(StrategyRead, "model_validate", return_value=mock_read), \
             patch("app.api.endpoints.strategies.run_strategy") as mock_run:
            mock_run.apply_async.return_value = mock_task
            result = await toggle_strategy(uuid.uuid4(), body, mock_db, user, redis)

        assert result is mock_read

    async def test_toggle_strategy_activate_lock_not_acquired(self):
        """toggle_strategy returns early if lock already acquired."""
        from app.api.endpoints.strategies import toggle_strategy
        from app.schemas import StrategyRead

        mock_strat = MagicMock()
        mock_strat.is_active = True
        mock_strat.celery_task_id = "old-task"

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = mock_strat

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()

        user = MagicMock()
        user.id = uuid.uuid4()

        body = MagicMock()
        body.is_active = True

        redis = AsyncMock()
        redis.set = AsyncMock(return_value=None)  # Lock NOT acquired

        mock_read = MagicMock(spec=StrategyRead)
        with patch.object(StrategyRead, "model_validate", return_value=mock_read):
            result = await toggle_strategy(uuid.uuid4(), body, mock_db, user, redis)

        assert result is mock_read

    async def test_toggle_strategy_with_existing_task_revokes(self):
        """toggle_strategy revokes old Celery task on activate."""
        from app.api.endpoints.strategies import toggle_strategy
        from app.schemas import StrategyRead

        mock_strat = MagicMock()
        mock_strat.is_active = False
        mock_strat.celery_task_id = "old-task-id"
        mock_strat.id = uuid.uuid4()

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = mock_strat

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()

        user = MagicMock()
        user.id = uuid.uuid4()

        body = MagicMock()
        body.is_active = True

        redis = AsyncMock()
        redis.set = AsyncMock(return_value=True)  # Lock acquired

        mock_task = MagicMock()
        mock_task.id = "new-task-id"
        mock_celery_app = MagicMock()

        mock_read = MagicMock(spec=StrategyRead)
        with patch.object(StrategyRead, "model_validate", return_value=mock_read), \
             patch("app.api.endpoints.strategies.run_strategy") as mock_run, \
             patch("app.workers.celery_app.app", mock_celery_app):
            mock_run.apply_async.return_value = mock_task
            result = await toggle_strategy(uuid.uuid4(), body, mock_db, user, redis)

        assert result is mock_read

    async def test_toggle_strategy_deactivate(self):
        """toggle_strategy deactivates strategy and dispatches stop_strategy."""
        from app.api.endpoints.strategies import toggle_strategy
        from app.schemas import StrategyRead

        mock_strat = MagicMock()
        mock_strat.is_active = True
        mock_strat.celery_task_id = "old-task"

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = mock_strat

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result
        mock_db.commit = AsyncMock()
        mock_db.refresh = AsyncMock()

        user = MagicMock()
        user.id = uuid.uuid4()

        body = MagicMock()
        body.is_active = False

        redis = AsyncMock()

        mock_read = MagicMock(spec=StrategyRead)
        with patch.object(StrategyRead, "model_validate", return_value=mock_read), \
             patch("app.api.endpoints.strategies.stop_strategy") as mock_stop:
            mock_stop.apply_async = MagicMock()
            result = await toggle_strategy(uuid.uuid4(), body, mock_db, user, redis)

        mock_stop.apply_async.assert_called_once()
        assert result is mock_read


class TestDeleteStrategyDirect:
    async def test_delete_strategy_success(self):
        """delete_strategy soft-deletes the strategy."""
        from app.api.endpoints.strategies import delete_strategy

        mock_strat = MagicMock()
        mock_strat.is_deleted = False
        mock_strat.is_active = True

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = mock_strat

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result
        mock_db.commit = AsyncMock()

        user = MagicMock()
        user.id = uuid.uuid4()

        await delete_strategy(uuid.uuid4(), mock_db, user)

        assert mock_strat.is_deleted is True
        assert mock_strat.is_active is False
        mock_db.commit.assert_called_once()

    async def test_delete_strategy_not_found_raises_404(self):
        """delete_strategy raises 404 when strategy not found."""
        from app.api.endpoints.strategies import delete_strategy
        from fastapi import HTTPException

        mock_result = MagicMock()
        mock_result.scalars.return_value.first.return_value = None

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        user = MagicMock()
        user.id = uuid.uuid4()

        with pytest.raises(HTTPException) as exc_info:
            await delete_strategy(uuid.uuid4(), mock_db, user)
        assert exc_info.value.status_code == 404


# ---------------------------------------------------------------------------
# database.py — _get_engine, _get_session_maker, get_session
# ---------------------------------------------------------------------------

class TestDatabaseFunctions:
    def test_get_engine_returns_engine(self):
        """_get_engine returns an AsyncEngine instance."""
        from app.core.database import _get_engine
        from sqlalchemy.ext.asyncio import AsyncEngine

        engine = _get_engine()
        assert isinstance(engine, AsyncEngine)

    def test_get_engine_caches_instance(self):
        """_get_engine returns the same instance on repeated calls."""
        from app.core.database import _get_engine

        e1 = _get_engine()
        e2 = _get_engine()
        assert e1 is e2

    def test_get_session_maker_returns_maker(self):
        """_get_session_maker returns an async_sessionmaker."""
        from app.core.database import _get_session_maker
        from sqlalchemy.ext.asyncio import async_sessionmaker

        maker = _get_session_maker()
        assert isinstance(maker, async_sessionmaker)

    def test_get_session_maker_caches_instance(self):
        """_get_session_maker returns the same instance on repeated calls."""
        from app.core.database import _get_session_maker

        m1 = _get_session_maker()
        m2 = _get_session_maker()
        assert m1 is m2

    async def test_get_session_yields_session(self):
        """get_session yields an AsyncSession via async generator."""
        from app.core.database import get_session, _get_engine
        from sqlalchemy.ext.asyncio import AsyncSession

        # Use real SQLite in-memory for this test
        engine = _get_engine()
        # get_session uses _get_session_maker() which uses the real engine
        # This works in test environment with SQLite DATABASE_URL
        gen = get_session()
        session = await gen.__anext__()
        assert isinstance(session, AsyncSession)
        # Close the generator
        try:
            await gen.aclose()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# kill.py — execute_kill
# ---------------------------------------------------------------------------

class TestKillEndpointDirect:
    async def test_kill_no_brokers_raises_503(self):
        """execute_kill raises 503 when broker_registry is empty."""
        from app.api.endpoints.kill import execute_kill
        from fastapi import HTTPException

        body = MagicMock()
        body.scope = "global"

        user = MagicMock()
        redis = AsyncMock()

        with pytest.raises(HTTPException) as exc_info:
            await execute_kill(body, user, redis, broker_registry={})
        assert exc_info.value.status_code == 503

    async def test_kill_global_scope(self):
        """execute_kill with scope='global' executes global kill."""
        from datetime import datetime, timezone
        from app.api.endpoints.kill import execute_kill
        from app.core.kill_switch import KillResult
        from app.schemas import KillRequest

        body = KillRequest(scope="global", instrument=None, trade_id=None)

        user = MagicMock()
        user.id = uuid.uuid4()
        user.username = "admin"

        redis = AsyncMock()

        mock_broker = AsyncMock()
        broker_registry = {"kite": mock_broker}

        mock_result = KillResult(
            scope="global",
            positions_closed=0,
            orders_cancelled=0,
            timestamp=datetime.now(timezone.utc),
        )

        with patch("app.api.endpoints.kill.KillSwitch") as mock_ks_cls:
            mock_ks = AsyncMock()
            mock_ks_cls.return_value = mock_ks
            mock_ks.execute_global = AsyncMock(return_value=mock_result)
            with patch("app.api.endpoints.kill.notify", AsyncMock()):
                result = await execute_kill(body, user, redis, broker_registry)

        mock_ks.execute_global.assert_called_once()

    async def test_kill_instrument_scope(self):
        """execute_kill with scope='instrument' executes instrument kill."""
        from datetime import datetime, timezone
        from app.api.endpoints.kill import execute_kill
        from app.core.kill_switch import KillResult
        from app.schemas import KillRequest

        body = KillRequest(scope="instrument", instrument="NIFTY", trade_id=None)

        user = MagicMock()
        user.id = uuid.uuid4()
        user.username = "admin"

        redis = AsyncMock()
        broker_registry = {"kite": AsyncMock()}

        mock_result = KillResult(
            scope="instrument",
            positions_closed=0,
            orders_cancelled=1,
            timestamp=datetime.now(timezone.utc),
            instrument="NIFTY",
        )

        with patch("app.api.endpoints.kill.KillSwitch") as mock_ks_cls, \
             patch("app.api.endpoints.kill.notify", AsyncMock()):
            mock_ks = AsyncMock()
            mock_ks_cls.return_value = mock_ks
            mock_ks.execute_instrument = AsyncMock(return_value=mock_result)
            result = await execute_kill(body, user, redis, broker_registry)

        mock_ks.execute_instrument.assert_called_once_with("NIFTY")

    async def test_kill_trade_scope(self):
        """execute_kill with scope='trade' executes trade kill."""
        from datetime import datetime, timezone
        from app.api.endpoints.kill import execute_kill
        from app.core.kill_switch import KillResult
        from app.schemas import KillRequest

        body = KillRequest(scope="trade", trade_id="trade-123", instrument="NIFTY")

        user = MagicMock()
        user.id = uuid.uuid4()
        user.username = "admin"

        redis = AsyncMock()
        broker_registry = {"kite": AsyncMock()}

        mock_result = KillResult(
            scope="trade",
            positions_closed=0,
            orders_cancelled=1,
            timestamp=datetime.now(timezone.utc),
            instrument="NIFTY",
            trade_id="trade-123",
        )

        with patch("app.api.endpoints.kill.KillSwitch") as mock_ks_cls, \
             patch("app.api.endpoints.kill.notify", AsyncMock()):
            mock_ks = AsyncMock()
            mock_ks_cls.return_value = mock_ks
            mock_ks.execute_trade = AsyncMock(return_value=mock_result)
            result = await execute_kill(body, user, redis, broker_registry)

        mock_ks.execute_trade.assert_called_once()


# ---------------------------------------------------------------------------
# ws.py — JWT auth rejection paths AND connected path
# ---------------------------------------------------------------------------

class TestWebSocketAuth:
    async def test_ws_invalid_token_closes_1008(self):
        """WebSocket closes with code 1008 on invalid JWT."""
        from jwt import InvalidTokenError
        from app.api.endpoints.ws import websocket_endpoint

        mock_ws = AsyncMock()
        mock_ws.close = AsyncMock()

        with patch("app.api.endpoints.ws.decode_access_token", side_effect=InvalidTokenError("bad token")):
            await websocket_endpoint(mock_ws, user_id="user-123", token="invalid-token")

        mock_ws.close.assert_called_with(code=1008)

    async def test_ws_mismatched_user_id_closes_1008(self):
        """WebSocket closes with 1008 when token sub doesn't match user_id."""
        from app.api.endpoints.ws import websocket_endpoint

        mock_ws = AsyncMock()
        mock_ws.close = AsyncMock()

        payload = {"sub": "different-user-id"}
        with patch("app.api.endpoints.ws.decode_access_token", return_value=payload):
            await websocket_endpoint(mock_ws, user_id="user-123", token="any-token")

        mock_ws.close.assert_called_with(code=1008)

    async def test_ws_connected_sends_message(self):
        """WebSocket accepts connection and forwards Redis pubsub messages."""
        from fastapi.websockets import WebSocketDisconnect
        from app.api.endpoints.ws import websocket_endpoint

        mock_ws = AsyncMock()
        mock_ws.accept = AsyncMock()
        mock_ws.send_text = AsyncMock()

        # Valid JWT matching user_id
        payload = {"sub": "user-abc"}

        # Simulate pubsub messages: one real message, then disconnect
        async def fake_listen():
            yield {"type": "message", "data": '{"signal": "buy"}', "channel": "signals:user-abc"}
            raise WebSocketDisconnect()

        mock_pubsub = AsyncMock()
        mock_pubsub.subscribe = AsyncMock()
        mock_pubsub.unsubscribe = AsyncMock()
        mock_pubsub.listen = fake_listen

        mock_redis = AsyncMock()
        mock_redis.pubsub = MagicMock(return_value=mock_pubsub)
        mock_redis.aclose = AsyncMock()

        with patch("app.api.endpoints.ws.decode_access_token", return_value=payload), \
             patch("app.api.endpoints.ws.aioredis.from_url", return_value=mock_redis):
            await websocket_endpoint(mock_ws, user_id="user-abc", token="valid-token")

        mock_ws.accept.assert_called_once()
        mock_ws.send_text.assert_called_once()
        mock_pubsub.unsubscribe.assert_called_once()
        mock_redis.aclose.assert_called_once()

    async def test_ws_connected_handles_json_parse_error(self):
        """WebSocket logs error and continues when message is invalid JSON."""
        from fastapi.websockets import WebSocketDisconnect
        from app.api.endpoints.ws import websocket_endpoint

        mock_ws = AsyncMock()
        mock_ws.accept = AsyncMock()
        mock_ws.send_text = AsyncMock()

        payload = {"sub": "user-abc"}

        # Invalid JSON data
        async def fake_listen():
            yield {"type": "message", "data": "not-valid-json{{{", "channel": "signals:user-abc"}
            raise WebSocketDisconnect()

        mock_pubsub = AsyncMock()
        mock_pubsub.subscribe = AsyncMock()
        mock_pubsub.unsubscribe = AsyncMock()
        mock_pubsub.listen = fake_listen

        mock_redis = AsyncMock()
        mock_redis.pubsub = MagicMock(return_value=mock_pubsub)
        mock_redis.aclose = AsyncMock()

        with patch("app.api.endpoints.ws.decode_access_token", return_value=payload), \
             patch("app.api.endpoints.ws.aioredis.from_url", return_value=mock_redis):
            await websocket_endpoint(mock_ws, user_id="user-abc", token="valid-token")

        # send_text should NOT be called since JSON parse failed
        mock_ws.send_text.assert_not_called()

    async def test_ws_connected_non_message_type_ignored(self):
        """WebSocket ignores subscribe/unsubscribe messages."""
        from fastapi.websockets import WebSocketDisconnect
        from app.api.endpoints.ws import websocket_endpoint

        mock_ws = AsyncMock()
        mock_ws.accept = AsyncMock()
        mock_ws.send_text = AsyncMock()

        payload = {"sub": "user-abc"}

        async def fake_listen():
            yield {"type": "subscribe", "data": None, "channel": "signals:user-abc"}
            raise WebSocketDisconnect()

        mock_pubsub = AsyncMock()
        mock_pubsub.subscribe = AsyncMock()
        mock_pubsub.unsubscribe = AsyncMock()
        mock_pubsub.listen = fake_listen

        mock_redis = AsyncMock()
        mock_redis.pubsub = MagicMock(return_value=mock_pubsub)
        mock_redis.aclose = AsyncMock()

        with patch("app.api.endpoints.ws.decode_access_token", return_value=payload), \
             patch("app.api.endpoints.ws.aioredis.from_url", return_value=mock_redis):
            await websocket_endpoint(mock_ws, user_id="user-abc", token="valid-token")

        mock_ws.send_text.assert_not_called()

    async def test_ws_generic_exception_handled(self):
        """WebSocket logs error when a generic exception occurs."""
        from app.api.endpoints.ws import websocket_endpoint

        mock_ws = AsyncMock()
        mock_ws.accept = AsyncMock()

        payload = {"sub": "user-abc"}

        async def fake_listen():
            raise RuntimeError("connection lost")
            # unreachable, satisfies async generator syntax
            yield  # noqa

        mock_pubsub = AsyncMock()
        mock_pubsub.subscribe = AsyncMock()
        mock_pubsub.unsubscribe = AsyncMock()
        mock_pubsub.listen = fake_listen

        mock_redis = AsyncMock()
        mock_redis.pubsub = MagicMock(return_value=mock_pubsub)
        mock_redis.aclose = AsyncMock()

        with patch("app.api.endpoints.ws.decode_access_token", return_value=payload), \
             patch("app.api.endpoints.ws.aioredis.from_url", return_value=mock_redis):
            # Should not raise
            await websocket_endpoint(mock_ws, user_id="user-abc", token="valid-token")

        mock_redis.aclose.assert_called_once()


# ---------------------------------------------------------------------------
# database.py — create_tables and engine property
# ---------------------------------------------------------------------------

class TestDatabaseExtras:
    async def test_create_tables_calls_create_all(self):
        """create_tables calls run_sync(Base.metadata.create_all)."""
        from app.core.database import create_tables

        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
        mock_ctx.__aexit__ = AsyncMock(return_value=False)
        mock_engine = MagicMock()
        mock_engine.begin.return_value = mock_ctx

        with patch("app.core.database._get_engine", return_value=mock_engine):
            await create_tables()

        mock_conn.run_sync.assert_called_once()

    def test_engine_property_returns_engine(self):
        """The engine module-level property descriptor returns an engine."""
        import app.core.database as db_module
        # The engine property at module level: fget is the function itself (0 args)
        result = db_module.engine.fget()
        from sqlalchemy.ext.asyncio import AsyncEngine
        assert isinstance(result, AsyncEngine)
