"""
Unit tests for app.data.event_calendar:
  - is_event_blackout (async, uses DB session)
  - get_rbi_mpc_events
  - fetch_nse_corporate_actions (HTTP mocked)
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.data.event_calendar import (
    BLACKOUT_WINDOW_MINUTES,
    get_rbi_mpc_events,
    is_event_blackout,
)


# ── get_rbi_mpc_events ────────────────────────────────────────────────────────

class TestGetRbiMpcEvents:
    def test_returns_list(self):
        """get_rbi_mpc_events returns a list."""
        events = get_rbi_mpc_events()
        assert isinstance(events, list)

    def test_returns_non_empty(self):
        """At least one RBI MPC event is defined."""
        events = get_rbi_mpc_events()
        assert len(events) > 0

    def test_event_has_required_keys(self):
        """Each event dict has title, event_type, impact, and instrument keys."""
        events = get_rbi_mpc_events()
        required = {"title", "event_type", "impact", "instrument"}
        for ev in events:
            assert required.issubset(ev.keys()), f"Missing keys in event: {ev}"

    def test_all_events_are_high_impact(self):
        """All RBI MPC events have impact='high'."""
        for ev in get_rbi_mpc_events():
            assert ev["impact"] == "high"

    def test_event_type_is_rbi_mpc(self):
        """All events have event_type='rbi_mpc'."""
        for ev in get_rbi_mpc_events():
            assert ev["event_type"] == "rbi_mpc"

    def test_scheduled_at_key_present(self):
        """Each event has a scheduled_at key."""
        for ev in get_rbi_mpc_events():
            assert "scheduled_at" in ev


# ── is_event_blackout ─────────────────────────────────────────────────────────

class TestIsEventBlackout:
    def _make_mock_session(self, event=None):
        """Return an async mock DB session that returns `event` from scalars().first()."""
        scalars_mock = MagicMock()
        scalars_mock.first.return_value = event

        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock

        session = AsyncMock()
        session.execute = AsyncMock(return_value=result_mock)
        return session

    async def test_returns_false_when_no_event(self):
        """Returns (False, '') when there is no high-impact event in the window."""
        session = self._make_mock_session(event=None)
        blacked_out, title = await is_event_blackout(session, "NIFTY")
        assert blacked_out is False
        assert title == ""

    async def test_returns_true_when_event_exists(self):
        """Returns (True, event.title) when a high-impact event is in the window."""
        mock_event = MagicMock()
        mock_event.title = "RBI MPC Policy Decision"

        session = self._make_mock_session(event=mock_event)
        blacked_out, title = await is_event_blackout(session, "NIFTY")
        assert blacked_out is True
        assert title == "RBI MPC Policy Decision"

    async def test_uses_custom_check_time(self):
        """is_event_blackout passes check_time to the query window calculation."""
        session = self._make_mock_session(event=None)
        custom_time = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)
        blacked_out, _ = await is_event_blackout(session, "NIFTY", check_time=custom_time)
        # Just checking it runs without raising
        assert blacked_out is False

    async def test_handles_none_instrument(self):
        """is_event_blackout works with instrument=None (market-wide events)."""
        session = self._make_mock_session(event=None)
        blacked_out, _ = await is_event_blackout(session, instrument=None)
        assert blacked_out is False


# ── fetch_nse_corporate_actions ───────────────────────────────────────────────

class TestFetchNseCorporateActions:
    async def test_returns_empty_list_on_http_error(self):
        """Returns an empty list when the HTTP request fails."""
        from app.data.event_calendar import fetch_nse_corporate_actions
        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(side_effect=Exception("network error"))
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            result = await fetch_nse_corporate_actions()
            assert result == []

    async def test_parses_valid_response(self):
        """Returns parsed events from a successful HTTP response."""
        from app.data.event_calendar import fetch_nse_corporate_actions

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "data": [
                {
                    "symbol": "RELIANCE",
                    "subject": "Dividend",
                    "exDate": "2026-01-15",
                }
            ]
        }

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            result = await fetch_nse_corporate_actions()
            assert len(result) == 1
            assert result[0]["instrument"] == "RELIANCE"
            assert result[0]["event_type"] == "earnings"

    async def test_returns_empty_list_on_empty_data(self):
        """Returns empty list when API response has no 'data' items."""
        from app.data.event_calendar import fetch_nse_corporate_actions

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {"data": []}

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            result = await fetch_nse_corporate_actions()
            assert result == []
