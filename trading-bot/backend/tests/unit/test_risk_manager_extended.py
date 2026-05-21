"""
Unit tests for app.core.risk_manager -- CircuitBreaker.
All CircuitBreaker methods are async (use aioredis), so tests use AsyncMock.
Covers: is_halted, clear_kill_halt, admin_override_monthly, manual_reset_daily,
        get_daily_sl_count, check_monthly_drawdown.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.core.risk_manager import CircuitBreaker


def make_cb(user_id: str = "user-123") -> CircuitBreaker:
    """Create a CircuitBreaker with an async-mock Redis client."""
    cb = CircuitBreaker.__new__(CircuitBreaker)
    cb._r = AsyncMock()
    cb._uid = user_id
    cb._daily_sl_limit = 3
    cb._weekly_dd_pct = 0.08
    cb._monthly_dd_pct = 0.15
    return cb


# -- is_halted -----------------------------------------------------------

class TestIsHalted:
    async def test_not_halted_when_no_flags_set(self):
        """is_halted returns (False, 'none') when no halt flags are active."""
        cb = make_cb()
        cb._r.exists.return_value = 0
        halted, reason = await cb.is_halted()
        assert halted is False
        assert reason == "none"

    async def test_halted_by_kill_flag(self):
        """is_halted returns (True, 'kill_switch') when kill halt key exists."""
        cb = make_cb()
        cb._r.exists.return_value = 1   # first exists() call returns truthy
        halted, reason = await cb.is_halted()
        assert halted is True
        assert reason == "kill_switch"

    async def test_halted_by_daily_halt_key(self):
        """is_halted returns (True, 'daily') when daily halt key is set."""
        cb = make_cb()
        # kill_halt -> 0, daily_halt -> 1
        cb._r.exists.side_effect = [0, 1]
        halted, reason = await cb.is_halted()
        assert halted is True
        assert reason == "daily"

    async def test_not_halted_when_all_flags_clear(self):
        """is_halted returns (False, 'none') when all four halt keys absent."""
        cb = make_cb()
        cb._r.exists.return_value = 0
        halted, _ = await cb.is_halted()
        assert halted is False


# -- clear_kill_halt -----------------------------------------------------

class TestClearKillHalt:
    async def test_calls_redis_delete(self):
        """clear_kill_halt calls Redis delete exactly once."""
        cb = make_cb()
        await cb.clear_kill_halt()
        cb._r.delete.assert_called_once()

    async def test_delete_called_with_kill_key(self):
        """clear_kill_halt deletes a key containing 'kill'."""
        cb = make_cb()
        await cb.clear_kill_halt()
        key = str(cb._r.delete.call_args[0])
        assert "kill" in key


# -- admin_override_monthly -----------------------------------------------

class TestAdminOverrideMonthly:
    async def test_calls_redis_delete(self):
        """admin_override_monthly calls Redis delete exactly once."""
        cb = make_cb()
        await cb.admin_override_monthly()
        cb._r.delete.assert_called_once()

    async def test_monthly_key_targeted(self):
        """admin_override_monthly deletes a key containing 'monthly'."""
        cb = make_cb()
        await cb.admin_override_monthly()
        key = str(cb._r.delete.call_args[0])
        assert "monthly" in key


# -- manual_reset_daily --------------------------------------------------

class TestManualResetDaily:
    async def test_deletes_two_keys(self):
        """manual_reset_daily calls Redis delete twice (halt key + sl count key)."""
        cb = make_cb()
        await cb.manual_reset_daily()
        assert cb._r.delete.call_count == 2


# -- get_daily_sl_count --------------------------------------------------

class TestGetDailySlCount:
    async def test_returns_zero_when_no_key(self):
        """get_daily_sl_count returns 0 when Redis returns None."""
        cb = make_cb()
        cb._r.get.return_value = None
        assert await cb.get_daily_sl_count() == 0

    async def test_returns_count_from_redis(self):
        """get_daily_sl_count parses the byte string stored in Redis."""
        cb = make_cb()
        cb._r.get.return_value = b"3"
        assert await cb.get_daily_sl_count() == 3


# -- check_monthly_drawdown -----------------------------------------------

class TestCheckMonthlyDrawdown:
    async def test_no_halt_on_small_drawdown(self):
        """A 5% drawdown does not trigger the monthly halt (limit 15%)."""
        cb = make_cb()
        halted, reason = await cb.check_monthly_drawdown(-0.05)
        assert halted is False
        assert reason == "none"

    async def test_halts_on_large_drawdown(self):
        """A 20% drawdown triggers the monthly halt."""
        cb = make_cb()
        halted, reason = await cb.check_monthly_drawdown(-0.20)
        assert halted is True
        assert reason == "monthly"

    async def test_threshold_boundary_triggers_halt(self):
        """A drawdown exactly equal to -0.15 triggers the monthly halt."""
        cb = make_cb()
        halted, _ = await cb.check_monthly_drawdown(-0.15)
        assert halted is True   # -0.15 <= -abs(0.15) is True
